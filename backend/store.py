from __future__ import annotations

import ast
import json
import sqlite3
import uuid
from contextlib import contextmanager
from typing import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import DATABASE_PATH


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


class Store:
    def __init__(self, path: Path | str = DATABASE_PATH):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS simulation (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    status TEXT NOT NULL DEFAULT 'idle',
                    scenario TEXT NOT NULL DEFAULT 'Ingreso, analítica y alta',
                    started_at TEXT,
                    finished_at TEXT,
                    current_step TEXT,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS patient_journeys (
                    journey_id TEXT PRIMARY KEY,
                    patient_id TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    visit_type TEXT NOT NULL,
                    current_stage TEXT NOT NULL,
                    location TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued',
                    progress INTEGER NOT NULL DEFAULT 0,
                    source TEXT NOT NULL DEFAULT 'visual_demo',
                    workflow_id TEXT,
                    started_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    completed_at TEXT
                );
                CREATE TABLE IF NOT EXISTS journey_steps (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT, journey_id TEXT, stage TEXT,
                    location TEXT, status TEXT, progress INTEGER, timestamp TEXT
                );
                CREATE INDEX IF NOT EXISTS journey_steps_id ON journey_steps(journey_id);
                CREATE TRIGGER IF NOT EXISTS journey_begin AFTER INSERT ON patient_journeys
                BEGIN
                    INSERT INTO journey_steps(journey_id,stage,location,status,progress,timestamp)
                    VALUES(NEW.journey_id,NEW.current_stage,NEW.location,NEW.status,NEW.progress,NEW.updated_at);
                END;
                CREATE TRIGGER IF NOT EXISTS journey_step AFTER UPDATE ON patient_journeys
                WHEN (NEW.current_stage,NEW.location,NEW.status,NEW.progress) IS NOT
                     (OLD.current_stage,OLD.location,OLD.status,OLD.progress)
                BEGIN
                    INSERT INTO journey_steps(journey_id,stage,location,status,progress,timestamp)
                    VALUES(NEW.journey_id,NEW.current_stage,NEW.location,NEW.status,NEW.progress,NEW.updated_at);
                END;
                CREATE INDEX IF NOT EXISTS idx_patient_journeys_status ON patient_journeys(status, started_at);
                CREATE TABLE IF NOT EXISTS agents (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    role TEXT NOT NULL,
                    department TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'idle',
                    location TEXT NOT NULL,
                    task TEXT NOT NULL DEFAULT '',
                    last_message TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    id TEXT UNIQUE NOT NULL,
                    timestamp TEXT NOT NULL,
                    category TEXT NOT NULL,
                    title TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    agent_id TEXT,
                    severity TEXT NOT NULL DEFAULT 'info',
                    workflow_id TEXT
                );
                CREATE TABLE IF NOT EXISTS messages (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    id TEXT UNIQUE NOT NULL,
                    timestamp TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    message_type TEXT NOT NULL,
                    control_id TEXT NOT NULL,
                    source TEXT NOT NULL,
                    status TEXT NOT NULL,
                    raw TEXT NOT NULL,
                    ack TEXT,
                    validation TEXT,
                    workflow_id TEXT
                );
                CREATE TABLE IF NOT EXISTS resources (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    resource_type TEXT NOT NULL,
                    resource_id TEXT NOT NULL,
                    version INTEGER NOT NULL DEFAULT 1,
                    status TEXT NOT NULL DEFAULT 'valid',
                    resource_json TEXT NOT NULL,
                    source_message_id TEXT,
                    updated_at TEXT NOT NULL,
                    UNIQUE(resource_type, resource_id)
                );
                CREATE TABLE IF NOT EXISTS resource_history (
                    resource_type TEXT NOT NULL,
                    resource_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    resource_json TEXT NOT NULL,
                    source_message_id TEXT,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(resource_type, resource_id, version)
                );
                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS hl7_control_ids (
                    control_id TEXT PRIMARY KEY,
                    message_type TEXT NOT NULL,
                    first_seen TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS approvals (
                    id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    requested_by TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    decision TEXT,
                    comment TEXT,
                    workflow_id TEXT,
                    incident_id TEXT,
                    thread_id TEXT
                );
                CREATE TABLE IF NOT EXISTS agent_memory (
                    agent_id TEXT PRIMARY KEY,
                    memory_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS agent_missions (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    mission_id TEXT UNIQUE NOT NULL,
                    title TEXT NOT NULL,
                    objective TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    participants_json TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending_review',
                    decision TEXT,
                    comment TEXT,
                    task_id TEXT,
                    workflow_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS agent_learning_events (
                    event_id TEXT PRIMARY KEY,
                    agent_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    title TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    workflow_id TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_agent_learning_agent_created
                    ON agent_learning_events(agent_id, created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_agent_missions_status_created ON agent_missions(status, created_at);
                CREATE TABLE IF NOT EXISTS office_visits (
                    visit_id TEXT PRIMARY KEY,
                    mission_id TEXT UNIQUE NOT NULL,
                    agent_id TEXT NOT NULL,
                    agent_name TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    body TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    response TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_office_visits_status_created
                    ON office_visits(status, created_at DESC);
                CREATE TABLE IF NOT EXISTS agent_mission_shared_context (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    context_id TEXT UNIQUE NOT NULL,
                    mission_id TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    department TEXT NOT NULL,
                    source_type TEXT NOT NULL DEFAULT 'mission_specialist_note',
                    source_ref TEXT,
                    note TEXT NOT NULL,
                    evidence_refs_json TEXT NOT NULL DEFAULT '[]',
                    historical INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_mission_shared_context
                    ON agent_mission_shared_context(mission_id, seq);
                CREATE TABLE IF NOT EXISTS incidents (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    incident_id TEXT UNIQUE NOT NULL,
                    incident_type TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'open',
                    assigned_agent TEXT,
                    reviewer_agent TEXT,
                    recommendation TEXT,
                    review_json TEXT,
                    metadata_json TEXT,
                    approval_id TEXT,
                    workflow_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS proactive_signals (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    signal_id TEXT UNIQUE NOT NULL,
                    fingerprint TEXT UNIQUE NOT NULL,
                    signal_type TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    title TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    objective TEXT NOT NULL,
                    evidence_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'open',
                    mission_id TEXT,
                    occurrences INTEGER NOT NULL DEFAULT 1,
                    first_seen TEXT NOT NULL,
                    last_seen TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_proactive_signals_status_last_seen
                    ON proactive_signals(status,last_seen DESC);
                CREATE TABLE IF NOT EXISTS agent_messages (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    id TEXT UNIQUE NOT NULL,
                    timestamp TEXT NOT NULL,
                    sender TEXT NOT NULL,
                    recipient TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    body TEXT NOT NULL,
                    workflow_id TEXT
                );
                CREATE TABLE IF NOT EXISTS mail (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    id TEXT UNIQUE NOT NULL,
                    timestamp TEXT NOT NULL,
                    sender TEXT NOT NULL,
                    recipient TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    body TEXT NOT NULL,
                    read INTEGER NOT NULL DEFAULT 0,
                    approval_id TEXT
                );
                CREATE TABLE IF NOT EXISTS beds (
                    bed_id TEXT PRIMARY KEY,
                    ward_code TEXT NOT NULL,
                    ward_name TEXT NOT NULL,
                    room TEXT NOT NULL,
                    bed_number TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'available',
                    patient_id TEXT,
                    encounter_id TEXT,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS appointments (
                    appointment_id TEXT PRIMARY KEY,
                    patient_id TEXT NOT NULL,
                    practitioner_id TEXT NOT NULL,
                    location_id TEXT NOT NULL,
                    start TEXT NOT NULL,
                    end TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'booked',
                    reason TEXT NOT NULL,
                    source_message_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS work_tasks (
                    task_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    department TEXT NOT NULL,
                    assignee TEXT NOT NULL,
                    priority TEXT NOT NULL DEFAULT 'routine',
                    status TEXT NOT NULL DEFAULT 'queued',
                    patient_id TEXT,
                    encounter_id TEXT,
                    workflow_id TEXT,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    max_attempts INTEGER NOT NULL DEFAULT 3,
                    lease_until TEXT,
                    result_json TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    completed_at TEXT,
                    started_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_work_tasks_status_priority ON work_tasks(status, priority, created_at);
                CREATE TABLE IF NOT EXISTS postmortems (
                    postmortem_id TEXT PRIMARY KEY,
                    incident_id TEXT NOT NULL UNIQUE,
                    title TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    final_status TEXT NOT NULL,
                    timeline_json TEXT NOT NULL,
                    findings_json TEXT NOT NULL,
                    corrective_actions_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            # Additive migrations for databases created by v0.1-v0.4.
            approval_columns = {row[1] for row in conn.execute("PRAGMA table_info(approvals)").fetchall()}
            if "incident_id" not in approval_columns:
                conn.execute("ALTER TABLE approvals ADD COLUMN incident_id TEXT")
            if "thread_id" not in approval_columns:
                conn.execute("ALTER TABLE approvals ADD COLUMN thread_id TEXT")
            task_columns = {row[1] for row in conn.execute("PRAGMA table_info(work_tasks)").fetchall()}
            if "started_at" not in task_columns:
                conn.execute("ALTER TABLE work_tasks ADD COLUMN started_at TEXT")
            office_columns = {row[1] for row in conn.execute("PRAGMA table_info(office_visits)").fetchall()}
            if "agent_response" not in office_columns:
                conn.execute("ALTER TABLE office_visits ADD COLUMN agent_response TEXT")
            shared_context_columns = {row[1] for row in conn.execute("PRAGMA table_info(agent_mission_shared_context)").fetchall()}
            if "historical" not in shared_context_columns:
                conn.execute("ALTER TABLE agent_mission_shared_context ADD COLUMN historical INTEGER NOT NULL DEFAULT 0")
            conn.execute(
                "INSERT OR IGNORE INTO simulation(id, status, updated_at) VALUES (1, 'idle', ?)",
                (utc_now(),),
            )
            default_beds = [
                ("UCI-301","UCI","Cuidados intensivos","301","1"),
                ("UCI-302","UCI","Cuidados intensivos","302","1"),
                ("MED-201", "MED", "Hospitalización médica", "201", "1"),
                ("MED-202", "MED", "Hospitalización médica", "202", "1"),
                ("MED-203", "MED", "Hospitalización médica", "203", "1"),
                ("MED-204", "MED", "Hospitalización médica", "204", "1"),
                ("OBS-101", "OBS", "Observación", "101", "1"),
                ("OBS-102", "OBS", "Observación", "102", "1"),
                ("OBS-103", "OBS", "Observación", "103", "1"),
                ("OBS-104", "OBS", "Observación", "104", "1"),
            ]
            for bed_id, ward_code, ward_name, room, bed_number in default_beds:
                conn.execute(
                    "INSERT OR IGNORE INTO beds(bed_id,ward_code,ward_name,room,bed_number,status,updated_at) VALUES(?,?,?,?,?,'available',?)",
                    (bed_id, ward_code, ward_name, room, bed_number, utc_now()),
                )
            # Backfill one history snapshot for resources created by v0.1.0.
            conn.execute(
                """INSERT OR IGNORE INTO resource_history(resource_type,resource_id,version,status,resource_json,source_message_id,updated_at)
                SELECT resource_type,resource_id,version,status,resource_json,source_message_id,updated_at FROM resources"""
            )

    def reset(self) -> None:
        with self.connect() as conn:
            for table in ("agents", "events", "messages", "resources", "resource_history", "approvals", "agent_messages", "mail", "appointments", "incidents", "work_tasks", "journey_steps", "patient_journeys"):
                conn.execute(f"DELETE FROM {table}")
            conn.execute("UPDATE beds SET status='available',patient_id=NULL,encounter_id=NULL,updated_at=?", (utc_now(),))
            conn.execute(
                "UPDATE simulation SET status='idle', started_at=NULL, finished_at=NULL, current_step=NULL, updated_at=? WHERE id=1",
                (utc_now(),),
            )

    def create_work_task(self, title: str, description: str, department: str, assignee: str,
                         priority: str = "routine", patient_id: str | None = None,
                         encounter_id: str | None = None, workflow_id: str | None = None,
                         max_attempts: int = 3) -> dict[str, Any]:
        if priority not in {"routine", "urgent", "asap", "stat"}:
            raise ValueError("Prioridad no válida.")
        if max_attempts < 1 or max_attempts > 10:
            raise ValueError("max_attempts debe estar entre 1 y 10.")
        now = utc_now()
        item = {
            "task_id": new_id("TASK"), "title": title[:140], "description": description[:800],
            "department": department[:80], "assignee": assignee, "priority": priority,
            "status": "queued", "patient_id": patient_id, "encounter_id": encounter_id,
            "workflow_id": workflow_id, "attempts": 0, "max_attempts": max_attempts,
            "lease_until": None, "result": None, "error": None,
            "created_at": now, "updated_at": now, "completed_at": None,
        }
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO work_tasks(task_id,title,description,department,assignee,priority,status,patient_id,
                encounter_id,workflow_id,attempts,max_attempts,lease_until,result_json,error,created_at,updated_at,completed_at)
                VALUES(:task_id,:title,:description,:department,:assignee,:priority,:status,:patient_id,
                :encounter_id,:workflow_id,:attempts,:max_attempts,:lease_until,:result,:error,:created_at,:updated_at,:completed_at)""",
                {**item, "result": None},
            )
        return item

    def get_work_task(self, task_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM work_tasks WHERE task_id=?", (task_id,)).fetchone()
        return self._decode_work_task(row) if row else None

    def requeue_expired_work_tasks(self) -> list[dict[str, Any]]:
        now = utc_now()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                "SELECT task_id FROM work_tasks WHERE status='in_progress' AND lease_until IS NOT NULL AND lease_until < ?",
                (now,),
            ).fetchall()
            ids = [row["task_id"] for row in rows]
            if ids:
                conn.execute(
                    f"UPDATE work_tasks SET status='queued',lease_until=NULL,started_at=NULL,error='Lease caducado; tarea devuelta a la cola.',updated_at=? WHERE task_id IN ({','.join('?' for _ in ids)})",
                    (now, *ids),
                )
                updated = conn.execute(
                    f"SELECT * FROM work_tasks WHERE task_id IN ({','.join('?' for _ in ids)}) ORDER BY created_at", ids
                ).fetchall()
            else:
                updated = []
        return [self._decode_work_task(row) for row in updated]

    def get_work_tasks(self, limit: int = 200, status: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if status:
                rows = conn.execute("SELECT * FROM work_tasks WHERE status=? ORDER BY "
                                    "CASE priority WHEN 'stat' THEN 0 WHEN 'asap' THEN 1 WHEN 'urgent' THEN 2 ELSE 3 END, created_at LIMIT ?",
                                    (status, limit)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM work_tasks ORDER BY "
                                    "CASE priority WHEN 'stat' THEN 0 WHEN 'asap' THEN 1 WHEN 'urgent' THEN 2 ELSE 3 END, created_at LIMIT ?",
                                    (limit,)).fetchall()
        return [self._decode_work_task(row) for row in rows]

    @staticmethod
    def _decode_work_task(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        raw = item.pop("result_json", None)
        try:
            item["result"] = json.loads(raw) if raw else None
        except (TypeError, json.JSONDecodeError):
            item["result"] = None
        return item

    def claim_work_task(self, task_id: str, agent_id: str, lease_seconds: int = 180) -> dict[str, Any] | None:
        from datetime import timedelta
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat(timespec="seconds")
        lease_until = (now_dt + timedelta(seconds=max(30, min(lease_seconds, 1800)))).isoformat(timespec="seconds")
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM work_tasks WHERE task_id=?", (task_id,)).fetchone()
            if not row:
                return None
            expired = row["status"] == "in_progress" and row["lease_until"] and row["lease_until"] < now
            if row["status"] not in {"queued", "failed"} and not expired:
                raise ValueError("La tarea no está disponible para asignación.")
            if row["assignee"] and row["assignee"] != agent_id:
                raise ValueError("La tarea está asignada a otro agente.")
            if int(row["attempts"]) >= int(row["max_attempts"]):
                raise ValueError("La tarea ha agotado el número máximo de intentos.")
            conn.execute("UPDATE work_tasks SET status='in_progress',attempts=attempts+1,lease_until=?,error=NULL,updated_at=?,started_at=? WHERE task_id=?",
                         (lease_until, now, now, task_id))
            updated = conn.execute("SELECT * FROM work_tasks WHERE task_id=?", (task_id,)).fetchone()
        return self._decode_work_task(updated) if updated else None

    def update_work_task(self, task_id: str, status: str, result: dict[str, Any] | None = None,
                         error: str | None = None) -> dict[str, Any] | None:
        allowed = {"completed", "failed", "cancelled", "queued"}
        if status not in allowed:
            raise ValueError("Transición de tarea no permitida.")
        now = utc_now()
        completed_at = now if status == "completed" else None
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM work_tasks WHERE task_id=?", (task_id,)).fetchone()
            if not row:
                return None
            if row["status"] in {"completed", "cancelled"}:
                raise ValueError("La tarea ya está cerrada.")
            conn.execute("UPDATE work_tasks SET status=?,result_json=?,error=?,lease_until=NULL,updated_at=?,completed_at=? WHERE task_id=?",
                         (status, json.dumps(result, ensure_ascii=False) if result is not None else None,
                          (error or "")[:800] or None, now, completed_at, task_id))
            updated = conn.execute("SELECT * FROM work_tasks WHERE task_id=?", (task_id,)).fetchone()
        return self._decode_work_task(updated) if updated else None

    def retry_work_task(self, task_id: str) -> dict[str, Any] | None:
        now = utc_now()
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM work_tasks WHERE task_id=?", (task_id,)).fetchone()
            if not row:
                return None
            if row["status"] != "failed":
                raise ValueError("Solo se pueden reintentar tareas fallidas.")
            if int(row["attempts"]) >= int(row["max_attempts"]):
                raise ValueError("La tarea ha agotado el número máximo de intentos.")
            conn.execute("UPDATE work_tasks SET status='queued',error=NULL,started_at=NULL,updated_at=? WHERE task_id=?", (now, task_id))
            updated = conn.execute("SELECT * FROM work_tasks WHERE task_id=?", (task_id,)).fetchone()
        return self._decode_work_task(updated) if updated else None

    def transfer_bed(self, encounter_id: str, target_bed_id: str) -> dict[str, Any]:
        """Atomically move an encounter to an available bed; previous bed enters cleaning."""
        now = utc_now()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            current = conn.execute("SELECT * FROM beds WHERE encounter_id=? AND status='occupied' LIMIT 1", (encounter_id,)).fetchone()
            target = conn.execute("SELECT * FROM beds WHERE bed_id=?", (target_bed_id,)).fetchone()
            if not current:
                raise ValueError("El episodio no tiene una cama ocupada asignada.")
            if not target:
                raise ValueError("No existe la cama de destino.")
            if target["status"] != "available":
                raise ValueError("La cama de destino no está disponible.")
            if current["bed_id"] == target_bed_id:
                raise ValueError("El paciente ya ocupa esa cama.")
            conn.execute("UPDATE beds SET status='cleaning',patient_id=NULL,encounter_id=NULL,updated_at=? WHERE bed_id=?",
                         (now, current["bed_id"]))
            conn.execute("UPDATE beds SET status='occupied',patient_id=?,encounter_id=?,updated_at=? WHERE bed_id=? AND status='available'",
                         (current["patient_id"], encounter_id, now, target_bed_id))
            old = dict(conn.execute("SELECT * FROM beds WHERE bed_id=?", (current["bed_id"],)).fetchone())
            new = dict(conn.execute("SELECT * FROM beds WHERE bed_id=?", (target_bed_id,)).fetchone())
        return {"previous": old, "current": new}

    def rollback_bed_transfer(self, encounter_id: str, previous_bed_id: str, current_bed_id: str) -> None:
        now = utc_now()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            current = conn.execute("SELECT patient_id FROM beds WHERE bed_id=? AND encounter_id=?", (current_bed_id, encounter_id)).fetchone()
            previous = conn.execute("SELECT status FROM beds WHERE bed_id=?", (previous_bed_id,)).fetchone()
            if not current or not previous or previous["status"] != "cleaning":
                raise ValueError("No se puede revertir el traslado: el estado de las camas ha cambiado.")
            conn.execute("UPDATE beds SET status='available',patient_id=NULL,encounter_id=NULL,updated_at=? WHERE bed_id=?",
                         (now, current_bed_id))
            conn.execute("UPDATE beds SET status='occupied',patient_id=?,encounter_id=?,updated_at=? WHERE bed_id=?",
                         (current["patient_id"], encounter_id, now, previous_bed_id))

    def create_postmortem(self, incident_id: str, title: str, summary: str, final_status: str,
                          timeline: list[dict[str, Any]], findings: list[str],
                          corrective_actions: list[str]) -> dict[str, Any]:
        item = {"postmortem_id": new_id("PM"), "incident_id": incident_id, "title": title[:160],
                "summary": summary[:2000], "final_status": final_status,
                "timeline": timeline, "findings": findings, "corrective_actions": corrective_actions,
                "created_at": utc_now()}
        with self.connect() as conn:
            existing = conn.execute("SELECT * FROM postmortems WHERE incident_id=?", (incident_id,)).fetchone()
            if existing:
                return self._decode_postmortem(existing)
            conn.execute("""INSERT INTO postmortems(postmortem_id,incident_id,title,summary,final_status,timeline_json,
                findings_json,corrective_actions_json,created_at) VALUES(?,?,?,?,?,?,?,?,?)""",
                (item["postmortem_id"], incident_id, item["title"], item["summary"], final_status,
                 json.dumps(timeline, ensure_ascii=False), json.dumps(findings, ensure_ascii=False),
                 json.dumps(corrective_actions, ensure_ascii=False), item["created_at"]))
        return item

    @staticmethod
    def _decode_postmortem(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        for source, target in (("timeline_json", "timeline"), ("findings_json", "findings"),
                               ("corrective_actions_json", "corrective_actions")):
            try:
                item[target] = json.loads(item.pop(source))
            except (TypeError, json.JSONDecodeError):
                item[target] = []
        return item

    def get_postmortem(self, incident_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM postmortems WHERE incident_id=?", (incident_id,)).fetchone()
        return self._decode_postmortem(row) if row else None

    def get_postmortems(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM postmortems ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [self._decode_postmortem(row) for row in rows]

    def get_beds(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            return [dict(row) for row in conn.execute(
                "SELECT * FROM beds ORDER BY ward_code,room,bed_number"
            ).fetchall()]

    def allocate_bed(self, patient_id: str, encounter_id: str, preferred_bed_id: str | None = None) -> dict[str, Any] | None:
        """Atomically reserve an available bed for an encounter."""
        with self.connect() as conn:
            if preferred_bed_id:
                row = conn.execute(
                    "SELECT * FROM beds WHERE bed_id=? AND status='available'", (preferred_bed_id,)
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM beds WHERE status='available' AND ward_code!='UCI' ORDER BY ward_code,room,bed_number LIMIT 1"
                ).fetchone()
            if not row:
                return None
            cursor = conn.execute(
                "UPDATE beds SET status='occupied',patient_id=?,encounter_id=?,updated_at=? WHERE bed_id=? AND status='available'",
                (patient_id, encounter_id, utc_now(), row['bed_id']),
            )
            if cursor.rowcount != 1:
                return None
            updated = conn.execute("SELECT * FROM beds WHERE bed_id=?", (row['bed_id'],)).fetchone()
            return dict(updated) if updated else None

    def release_beds_for_encounter(self, encounter_id: str, status: str = 'cleaning') -> list[dict[str, Any]]:
        if status not in {'cleaning', 'available'}:
            raise ValueError('Estado de liberación no permitido.')
        with self.connect() as conn:
            rows = conn.execute("SELECT bed_id FROM beds WHERE encounter_id=?", (encounter_id,)).fetchall()
            ids = [row['bed_id'] for row in rows]
            if ids:
                conn.execute(
                    f"UPDATE beds SET status=?,patient_id=NULL,encounter_id=NULL,updated_at=? WHERE bed_id IN ({','.join('?' for _ in ids)})",
                    (status, utc_now(), *ids),
                )
            return [dict(row) for row in conn.execute(
                f"SELECT * FROM beds WHERE bed_id IN ({','.join('?' for _ in ids)}) ORDER BY bed_id", ids
            ).fetchall()] if ids else []

    def set_bed_status(self, bed_id: str, status: str) -> dict[str, Any] | None:
        if status not in {'available', 'cleaning', 'blocked'}:
            raise ValueError('Estado de cama no permitido.')
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM beds WHERE bed_id=?", (bed_id,)).fetchone()
            if not row:
                return None
            if row['status'] == 'occupied':
                raise ValueError('No se puede cambiar manualmente el estado de una cama ocupada.')
            conn.execute("UPDATE beds SET status=?,updated_at=? WHERE bed_id=?", (status, utc_now(), bed_id))
            return dict(conn.execute("SELECT * FROM beds WHERE bed_id=?", (bed_id,)).fetchone())

    def create_appointment(self, appointment: dict[str, Any]) -> dict[str, Any]:
        now = utc_now()
        item = {**appointment, 'created_at': now, 'updated_at': now}
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conflict = conn.execute(
                """SELECT appointment_id FROM appointments
                WHERE status='booked' AND start < ? AND end > ?
                  AND (patient_id=? OR practitioner_id=? OR location_id=?) LIMIT 1""",
                (item['end'], item['start'], item['patient_id'], item['practitioner_id'], item['location_id']),
            ).fetchone()
            if conflict:
                raise ValueError(f"Conflicto de agenda con la cita {conflict['appointment_id']}.")
            conn.execute(
                """INSERT INTO appointments(appointment_id,patient_id,practitioner_id,location_id,start,end,status,reason,source_message_id,created_at,updated_at)
                VALUES(:appointment_id,:patient_id,:practitioner_id,:location_id,:start,:end,:status,:reason,:source_message_id,:created_at,:updated_at)""",
                item,
            )
        return item

    def get_appointments(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as conn:
            return [dict(row) for row in conn.execute(
                "SELECT * FROM appointments ORDER BY start LIMIT ?", (limit,)
            ).fetchall()]

    def get_appointment(self, appointment_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM appointments WHERE appointment_id=?", (appointment_id,)).fetchone()
            return dict(row) if row else None

    def update_appointment(self, appointment_id: str, **fields: Any) -> dict[str, Any] | None:
        allowed = {'start', 'end', 'status', 'source_message_id'}
        values = {key: value for key, value in fields.items() if key in allowed}
        if not values:
            return self.get_appointment(appointment_id)
        values['updated_at'] = utc_now()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            current = conn.execute("SELECT * FROM appointments WHERE appointment_id=?", (appointment_id,)).fetchone()
            if not current:
                return None
            start = values.get('start', current['start'])
            end = values.get('end', current['end'])
            if values.get('status', current['status']) == 'booked':
                conflict = conn.execute(
                    """SELECT appointment_id FROM appointments WHERE appointment_id<>? AND status='booked'
                    AND start < ? AND end > ? AND (patient_id=? OR practitioner_id=? OR location_id=?) LIMIT 1""",
                    (appointment_id, end, start, current['patient_id'], current['practitioner_id'], current['location_id']),
                ).fetchone()
                if conflict:
                    raise ValueError(f"Conflicto de agenda con la cita {conflict['appointment_id']}.")
            assignments = ', '.join(f"{key}=?" for key in values)
            conn.execute(f"UPDATE appointments SET {assignments} WHERE appointment_id=?", (*values.values(), appointment_id))
            return dict(conn.execute("SELECT * FROM appointments WHERE appointment_id=?", (appointment_id,)).fetchone())

    def register_hl7_control_id(self, control_id: str, message_type: str) -> bool:
        """Atomically register an HL7 MSH-10; return False for a duplicate."""
        with self.connect() as conn:
            cursor = conn.execute(
                "INSERT OR IGNORE INTO hl7_control_ids(control_id,message_type,first_seen) VALUES(?,?,?)",
                (control_id, message_type, utc_now()),
            )
            return cursor.rowcount == 1

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
            return str(row["value"]) if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO app_settings(key,value,updated_at) VALUES(?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at",
                (key, value, utc_now()),
            )

    def set_simulation(self, **fields: Any) -> None:
        allowed = {"status", "scenario", "started_at", "finished_at", "current_step"}
        values = {k: v for k, v in fields.items() if k in allowed}
        if not values:
            return
        values["updated_at"] = utc_now()
        sql = ", ".join(f"{key}=?" for key in values)
        with self.connect() as conn:
            conn.execute(f"UPDATE simulation SET {sql} WHERE id=1", tuple(values.values()))

    def get_simulation(self) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM simulation WHERE id=1").fetchone()
            return dict(row) if row else {"status": "idle"}

    def create_patient_journey(self, journey_id: str, patient_id: str, display_name: str,
                               visit_type: str, current_stage: str, location: str,
                               status: str = "queued", progress: int = 0,
                               source: str = "visual_demo", workflow_id: str | None = None) -> dict[str, Any]:
        now = utc_now()
        item = {
            "journey_id": journey_id, "patient_id": patient_id,
            "display_name": display_name[:100], "visit_type": visit_type[:80],
            "current_stage": current_stage[:120], "location": location[:60],
            "status": status, "progress": max(0, min(100, int(progress))),
            "source": source, "workflow_id": workflow_id,
            "started_at": now, "updated_at": now,
            "completed_at": now if status == "completed" else None,
        }
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO patient_journeys
                (journey_id,patient_id,display_name,visit_type,current_stage,location,status,progress,source,workflow_id,started_at,updated_at,completed_at)
                VALUES(:journey_id,:patient_id,:display_name,:visit_type,:current_stage,:location,:status,:progress,:source,:workflow_id,:started_at,:updated_at,:completed_at)
                ON CONFLICT(journey_id) DO UPDATE SET
                patient_id=excluded.patient_id,display_name=excluded.display_name,visit_type=excluded.visit_type,
                current_stage=excluded.current_stage,location=excluded.location,status=excluded.status,
                progress=excluded.progress,source=excluded.source,workflow_id=excluded.workflow_id,updated_at=excluded.updated_at,
                completed_at=excluded.completed_at""", item)
        return item

    def update_patient_journey(self, journey_id: str, **fields: Any) -> dict[str, Any] | None:
        allowed = {"current_stage", "location", "status", "progress"}
        values = {key: value for key, value in fields.items() if key in allowed}
        if "progress" in values:
            values["progress"] = max(0, min(100, int(values["progress"])))
        if "status" in values and values["status"] == "completed":
            values["progress"] = 100
            values["completed_at"] = utc_now()
        values["updated_at"] = utc_now()
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM patient_journeys WHERE journey_id=?", (journey_id,)).fetchone()
            if not row:
                return None
            assignments = ", ".join(f"{key}=?" for key in values)
            conn.execute(f"UPDATE patient_journeys SET {assignments} WHERE journey_id=?", (*values.values(), journey_id))
            updated = conn.execute("SELECT * FROM patient_journeys WHERE journey_id=?", (journey_id,)).fetchone()
        return dict(updated) if updated else None

    def get_patient_journey(self, journey_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM patient_journeys WHERE journey_id=?", (journey_id,)).fetchone()
        return dict(row) if row else None

    def ward_history(self) -> dict[str, Any]:
        """Compact history for the most recent run, including superseded resource versions."""
        with self.connect() as conn:
            def read(sql, *args):
                return [dict(row) for row in conn.execute(sql, args)]
            steps = read("""SELECT * FROM journey_steps WHERE journey_id IN (
                SELECT journey_id FROM patient_journeys ORDER BY rowid DESC LIMIT 30
            ) ORDER BY seq""")
            links = read("""SELECT source_message_id, resource_type, resource_id, version
                FROM resource_history WHERE source_message_id IN (
                SELECT id FROM messages ORDER BY seq DESC LIMIT 300
            ) ORDER BY rowid""")
            entries = read("""SELECT seq,timestamp,title,detail,agent_id,category,workflow_id FROM events
                WHERE category != 'communication' ORDER BY seq DESC LIMIT 400""")
            return dict(steps=steps, links=links, entries=entries)

    def get_patient_journeys(self, limit: int = 30) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM patient_journeys ORDER BY rowid DESC LIMIT ?", (max(1, min(int(limit), 100)),)
            ).fetchall()
        return [dict(row) for row in rows]

    def upsert_agent(self, agent: dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO agents(id,name,role,department,status,location,task,last_message,updated_at)
                VALUES(:id,:name,:role,:department,:status,:location,:task,:last_message,:updated_at)
                ON CONFLICT(id) DO UPDATE SET name=excluded.name, role=excluded.role,
                department=excluded.department, status=excluded.status, location=excluded.location,
                task=excluded.task, last_message=excluded.last_message, updated_at=excluded.updated_at""",
                {**agent, "updated_at": utc_now()},
            )

    def get_agents(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM agents ORDER BY id").fetchall()]

    def add_event(self, category: str, title: str, detail: str, agent_id: str | None = None,
                  severity: str = "info", workflow_id: str | None = None) -> dict[str, Any]:
        event = {"id": new_id("EVT"), "timestamp": utc_now(), "category": category,
                 "title": title, "detail": detail, "agent_id": agent_id,
                 "severity": severity, "workflow_id": workflow_id}
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO events(id,timestamp,category,title,detail,agent_id,severity,workflow_id) VALUES(?,?,?,?,?,?,?,?)",
                tuple(event.values()),
            )
        return event

    def get_events(self, limit: int = 80) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM events ORDER BY seq DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in reversed(rows)]

    def add_message(self, message: dict[str, Any]) -> dict[str, Any]:
        item = {"id": new_id("HL7"), "timestamp": utc_now(), **message}
        if isinstance(item.get("validation"), (dict, list)):
            item["validation"] = json.dumps(item["validation"], ensure_ascii=False)
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO messages(id,timestamp,direction,message_type,control_id,source,status,raw,ack,validation,workflow_id)
                VALUES(:id,:timestamp,:direction,:message_type,:control_id,:source,:status,:raw,:ack,:validation,:workflow_id)""",
                item,
            )
        return item

    def get_messages(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM messages ORDER BY seq DESC LIMIT ?", (limit,)).fetchall()
            result = [dict(r) for r in reversed(rows)]
        for item in result:
            item["validation"] = self._decode_validation(item.get("validation"))
        return result

    @staticmethod
    def _decode_validation(value: Any) -> Any:
        if not value:
            return None
        if isinstance(value, (dict, list)):
            return value
        try:
            return json.loads(value)
        except (TypeError, json.JSONDecodeError):
            try:
                # v0.1.0 persisted Python dict repr via str(dict); literal_eval
                # safely migrates those records without evaluating arbitrary code.
                return ast.literal_eval(value)
            except (ValueError, SyntaxError):
                return {"valid": False, "errors": ["No se pudo interpretar la validación histórica."]}

    def get_message(self, message_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM messages WHERE id=?", (message_id,)).fetchone()
            result = dict(row) if row else None
        if result:
            result["validation"] = self._decode_validation(result.get("validation"))
        return result

    def save_resource(self, resource: dict[str, Any], status: str = "valid",
                      source_message_id: str | None = None) -> dict[str, Any]:
        resource_type = resource.get("resourceType", "Unknown")
        resource_id = resource.get("id", new_id(resource_type.upper()))
        resource["id"] = resource_id
        with self.connect() as conn:
            row = conn.execute(
                "SELECT version FROM resources WHERE resource_type=? AND resource_id=?",
                (resource_type, resource_id),
            ).fetchone()
            version = int(row["version"]) + 1 if row else 1
            updated_at = utc_now()
            resource_json = json.dumps(resource, ensure_ascii=False)
            conn.execute(
                """INSERT INTO resources(resource_type,resource_id,version,status,resource_json,source_message_id,updated_at)
                VALUES(?,?,?,?,?,?,?) ON CONFLICT(resource_type,resource_id) DO UPDATE SET
                version=excluded.version,status=excluded.status,resource_json=excluded.resource_json,
                source_message_id=COALESCE(excluded.source_message_id,resources.source_message_id),updated_at=excluded.updated_at""",
                (resource_type, resource_id, version, status, resource_json, source_message_id, updated_at),
            )
            conn.execute(
                """INSERT OR REPLACE INTO resource_history(resource_type,resource_id,version,status,resource_json,source_message_id,updated_at)
                VALUES(?,?,?,?,?,?,?)""",
                (resource_type, resource_id, version, status, resource_json, source_message_id, updated_at),
            )
        return {"resourceType": resource_type, "id": resource_id, "version": version,
                "status": status, "resource": resource, "source_message_id": source_message_id}

    def get_resources(self, limit: int = 250) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM (SELECT * FROM resources ORDER BY seq DESC LIMIT ?) ORDER BY seq ASC", (limit,)).fetchall()
            return [{"resourceType": r["resource_type"], "id": r["resource_id"],
                     "version": r["version"], "status": r["status"],
                     "resource": json.loads(r["resource_json"]),
                     "source_message_id": r["source_message_id"], "updated_at": r["updated_at"]}
                    for r in rows]

    def get_resource_history(self, resource_type: str, resource_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM resource_history WHERE resource_type=? AND resource_id=? ORDER BY version ASC",
                (resource_type, resource_id),
            ).fetchall()
        return [{"resourceType": row["resource_type"], "id": row["resource_id"],
                 "version": row["version"], "status": row["status"],
                 "resource": json.loads(row["resource_json"]),
                 "source_message_id": row["source_message_id"], "updated_at": row["updated_at"]}
                for row in rows]

    def get_resource(self, resource_type: str, resource_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM resources WHERE resource_type=? AND resource_id=?",
                               (resource_type, resource_id)).fetchone()
            if not row:
                return None
            return {"resourceType": row["resource_type"], "id": row["resource_id"],
                    "version": row["version"], "status": row["status"],
                    "resource": json.loads(row["resource_json"]),
                    "source_message_id": row["source_message_id"], "updated_at": row["updated_at"]}

    def add_approval(self, title: str, description: str, requested_by: str,
                     workflow_id: str | None = None, incident_id: str | None = None,
                     thread_id: str | None = None) -> dict[str, Any]:
        item = {"id": new_id("APR"), "timestamp": utc_now(), "title": title,
                "description": description, "requested_by": requested_by,
                "status": "pending", "decision": None, "comment": None,
                "workflow_id": workflow_id, "incident_id": incident_id,
                "thread_id": thread_id or workflow_id}
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO approvals(id,timestamp,title,description,requested_by,status,decision,comment,workflow_id,incident_id,thread_id)
                VALUES(:id,:timestamp,:title,:description,:requested_by,:status,:decision,:comment,:workflow_id,:incident_id,:thread_id)""",
                item,
            )
        return item

    def get_approval(self, approval_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
            return dict(row) if row else None

    def resolve_approval(self, approval_id: str, decision: str, comment: str = "") -> dict[str, Any] | None:
        status = "approved" if decision == "approve" else "rejected"
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
            if not row or row["status"] != "pending":
                return None
            conn.execute("UPDATE approvals SET status=?,decision=?,comment=? WHERE id=? AND status='pending'",
                         (status, decision, comment, approval_id))
            updated = conn.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
            return dict(updated) if updated else None

    def get_approvals(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM approvals ORDER BY timestamp DESC").fetchall()]

    def add_agent_learning_event(self, event: dict[str, Any]) -> bool:
        """Persist one outcome event; the primary key makes recording idempotent."""
        with self.connect() as conn:
            cursor = conn.execute(
                """INSERT OR IGNORE INTO agent_learning_events
                (event_id,agent_id,event_type,outcome,domain,title,summary,workflow_id,created_at)
                VALUES(?,?,?,?,?,?,?,?,?)""",
                (event["event_id"], event["agent_id"], event["event_type"], event["outcome"],
                 event["domain"], event["title"], event["summary"], event.get("workflow_id"),
                 event["created_at"]),
            )
            return cursor.rowcount == 1

    def get_agent_learning_events(self, limit: int = 10000) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM agent_learning_events ORDER BY created_at ASC LIMIT ?",
                (max(1, min(int(limit), 20000)),),
            ).fetchall()
        return [dict(row) for row in rows]

    def save_agent_memory(self, agent_id: str, memory: dict[str, Any]) -> dict[str, Any]:
        updated_at = utc_now()
        payload = json.dumps(memory, ensure_ascii=False)
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO agent_memory(agent_id,memory_json,updated_at) VALUES(?,?,?)
                ON CONFLICT(agent_id) DO UPDATE SET memory_json=excluded.memory_json,updated_at=excluded.updated_at""",
                (agent_id, payload, updated_at),
            )
        return {"agent_id": agent_id, "memory": memory, "updated_at": updated_at}

    def get_agent_memory(self, agent_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT memory_json,updated_at FROM agent_memory WHERE agent_id=?", (agent_id,)).fetchone()
        if not row:
            return {"agent_id": agent_id, "memory": {}, "updated_at": None}
        try:
            memory = json.loads(row["memory_json"])
        except (TypeError, json.JSONDecodeError):
            memory = {}
        return {"agent_id": agent_id, "memory": memory, "updated_at": row["updated_at"]}

    def get_all_agent_memories(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT agent_id,memory_json,updated_at FROM agent_memory ORDER BY agent_id").fetchall()
        result = []
        for row in rows:
            try:
                memory = json.loads(row["memory_json"])
            except (TypeError, json.JSONDecodeError):
                memory = {}
            result.append({"agent_id": row["agent_id"], "memory": memory, "updated_at": row["updated_at"]})
        return result

    def create_agent_mission_record(self, mission_id: str, title: str, objective: str,
                                    domain: str, participants: list[str],
                                    workflow_id: str | None = None) -> dict[str, Any]:
        now = utc_now()
        result = {"progress": [], "queue_note": "Pendiente de ejecución local."}
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO agent_missions
                (mission_id,title,objective,domain,participants_json,result_json,status,decision,comment,task_id,workflow_id,created_at,updated_at)
                VALUES(?,?,?,?,?,?,'queued',NULL,NULL,NULL,?,?,?)""",
                (mission_id, title[:120], objective[:1200], domain,
                 json.dumps(participants, ensure_ascii=False),
                 json.dumps(result, ensure_ascii=False), workflow_id, now, now),
            )
            row = conn.execute("SELECT * FROM agent_missions WHERE mission_id=?", (mission_id,)).fetchone()
        return self._decode_agent_mission(row) if row else {}

    def update_agent_mission_status(self, mission_id: str, status: str,
                                    result: dict[str, Any] | None = None) -> dict[str, Any] | None:
        allowed = {"queued", "running", "pending_review", "approved", "rejected", "failed"}
        if status not in allowed:
            raise ValueError("Estado de misión no válido.")
        with self.connect() as conn:
            if result is None:
                conn.execute("UPDATE agent_missions SET status=?,updated_at=? WHERE mission_id=?",
                             (status, utc_now(), mission_id))
            else:
                conn.execute("UPDATE agent_missions SET status=?,result_json=?,updated_at=? WHERE mission_id=?",
                             (status, json.dumps(result, ensure_ascii=False), utc_now(), mission_id))
            row = conn.execute("SELECT * FROM agent_missions WHERE mission_id=?", (mission_id,)).fetchone()
        return self._decode_agent_mission(row) if row else None

    def append_agent_mission_progress(self, mission_id: str, event: dict[str, Any]) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT result_json FROM agent_missions WHERE mission_id=?", (mission_id,)).fetchone()
            if not row:
                return None
            try:
                result = json.loads(row["result_json"] or "{}")
            except (TypeError, json.JSONDecodeError):
                result = {}
            progress = list(result.get("progress") or [])
            progress.append({
                "stage": str(event.get("stage") or "working")[:40],
                "agent_id": str(event.get("agent_id") or "supervisor")[:40],
                "summary": str(event.get("summary") or "")[:360],
                "timestamp": utc_now(),
            })
            result["progress"] = progress[-30:]
            conn.execute("UPDATE agent_missions SET result_json=?,updated_at=? WHERE mission_id=?",
                         (json.dumps(result, ensure_ascii=False), utc_now(), mission_id))
        return self.get_agent_mission(mission_id)

    def get_agent_mission_counts(self) -> dict[str, int]:
        with self.connect() as conn:
            rows = conn.execute("SELECT status,COUNT(*) AS total FROM agent_missions GROUP BY status").fetchall()
        counts = {str(row["status"]): int(row["total"]) for row in rows}
        return {key: counts.get(key, 0) for key in
                ("queued", "running", "pending_review", "approved", "rejected", "failed")}

    def add_agent_mission(self, mission_id: str, title: str, objective: str, domain: str,
                          participants: list[str], result: dict[str, Any],
                          workflow_id: str | None = None) -> dict[str, Any]:
        now = utc_now()
        item = {"mission_id": mission_id, "title": title[:120], "objective": objective[:1200],
                "domain": domain, "participants": participants, "result": result,
                "status": "pending_review", "decision": None, "comment": None,
                "task_id": None, "workflow_id": workflow_id, "created_at": now, "updated_at": now}
        with self.connect() as conn:
            conn.execute("""INSERT INTO agent_missions
                (mission_id,title,objective,domain,participants_json,result_json,status,decision,comment,task_id,workflow_id,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,NULL,NULL,NULL,?,?,?)
                ON CONFLICT(mission_id) DO UPDATE SET
                    title=excluded.title, objective=excluded.objective, domain=excluded.domain,
                    participants_json=excluded.participants_json, result_json=excluded.result_json,
                    status='pending_review', decision=NULL, comment=NULL, task_id=NULL,
                    workflow_id=excluded.workflow_id, updated_at=excluded.updated_at""",
                (mission_id, item["title"], item["objective"], domain,
                 json.dumps(participants, ensure_ascii=False), json.dumps(result, ensure_ascii=False),
                 "pending_review", workflow_id, now, now))
        return item

    @staticmethod
    def _decode_agent_mission(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        for source, target, fallback in (("participants_json", "participants", []),
                                         ("result_json", "result", {})):
            raw = item.pop(source, None)
            try:
                item[target] = json.loads(raw) if raw else fallback
            except (TypeError, json.JSONDecodeError):
                item[target] = fallback
        return item

    def get_agent_mission(self, mission_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM agent_missions WHERE mission_id=?", (mission_id,)).fetchone()
        return self._decode_agent_mission(row) if row else None

    def get_agent_missions(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM agent_missions ORDER BY seq DESC LIMIT ?", (max(1, min(limit, 200)),)).fetchall()
        return [self._decode_agent_mission(row) for row in rows]

    def claim_agent_mission_decision(self, mission_id: str, decision: str) -> dict[str, Any] | None:
        if decision not in {"approve", "reject"}:
            raise ValueError("Decisión no válida.")
        claim_status = "approving" if decision == "approve" else "rejecting"
        with self.connect() as conn:
            cursor = conn.execute("UPDATE agent_missions SET status=?,updated_at=? WHERE mission_id=? AND status='pending_review'",
                                  (claim_status, utc_now(), mission_id))
            if cursor.rowcount != 1:
                return None
            row = conn.execute("SELECT * FROM agent_missions WHERE mission_id=?", (mission_id,)).fetchone()
        return self._decode_agent_mission(row) if row else None

    def finalize_agent_mission_decision(self, mission_id: str, decision: str,
                                        comment: str = "", task_id: str | None = None) -> dict[str, Any] | None:
        status = "approved" if decision == "approve" else "rejected"
        with self.connect() as conn:
            conn.execute("UPDATE agent_missions SET status=?,decision=?,comment=?,task_id=?,updated_at=? WHERE mission_id=? AND status IN ('approving','rejecting')",
                         (status, decision, comment[:500], task_id, utc_now(), mission_id))
            row = conn.execute("SELECT * FROM agent_missions WHERE mission_id=?", (mission_id,)).fetchone()
        return self._decode_agent_mission(row) if row else None

    def release_agent_mission_claim(self, mission_id: str) -> None:
        with self.connect() as conn:
            conn.execute("UPDATE agent_missions SET status='pending_review',updated_at=? WHERE mission_id=? AND status='approving'",
                         (utc_now(), mission_id))

    def add_incident(self, incident_type: str, severity: str, title: str, description: str,
                     assigned_agent: str | None = None, reviewer_agent: str | None = None,
                     metadata: dict[str, Any] | None = None, workflow_id: str | None = None) -> dict[str, Any]:
        now = utc_now()
        item = {"incident_id": new_id("INC"), "incident_type": incident_type, "severity": severity,
                "title": title, "description": description, "status": "open",
                "assigned_agent": assigned_agent, "reviewer_agent": reviewer_agent,
                "recommendation": None, "review": None, "metadata": metadata or {},
                "approval_id": None, "workflow_id": workflow_id, "created_at": now, "updated_at": now}
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO incidents(incident_id,incident_type,severity,title,description,status,assigned_agent,reviewer_agent,
                recommendation,review_json,metadata_json,approval_id,workflow_id,created_at,updated_at)
                VALUES(:incident_id,:incident_type,:severity,:title,:description,:status,:assigned_agent,:reviewer_agent,
                :recommendation,:review_json,:metadata_json,:approval_id,:workflow_id,:created_at,:updated_at)""",
                {**item, "review_json": None, "metadata_json": json.dumps(item["metadata"], ensure_ascii=False)},
            )
        return item

    def update_incident(self, incident_id: str, **fields: Any) -> dict[str, Any] | None:
        allowed = {"status", "recommendation", "review", "metadata", "approval_id", "assigned_agent", "reviewer_agent"}
        values = {key: value for key, value in fields.items() if key in allowed}
        if not values:
            return self.get_incident(incident_id)
        values["updated_at"] = utc_now()
        if "review" in values:
            values["review_json"] = json.dumps(values.pop("review"), ensure_ascii=False)
        if "metadata" in values:
            values["metadata_json"] = json.dumps(values.pop("metadata"), ensure_ascii=False)
        assignments = ",".join(f"{key}=?" for key in values)
        with self.connect() as conn:
            conn.execute(f"UPDATE incidents SET {assignments} WHERE incident_id=?", (*values.values(), incident_id))
        return self.get_incident(incident_id)

    def get_incident(self, incident_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM incidents WHERE incident_id=?", (incident_id,)).fetchone()
        return self._decode_incident(row) if row else None

    def get_incidents(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM incidents ORDER BY seq DESC LIMIT ?", (limit,)).fetchall()
        return [self._decode_incident(row) for row in reversed(rows)]

    @staticmethod
    def _decode_incident(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        for source, target in (("review_json", "review"), ("metadata_json", "metadata")):
            raw = item.pop(source, None)
            try:
                item[target] = json.loads(raw) if raw else ({} if target == "metadata" else None)
            except (TypeError, json.JSONDecodeError):
                item[target] = {} if target == "metadata" else None
        return item

    def sync_agent_signals(self, signals: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Upsert current deterministic signals and clear vanished open signals."""
        now = utc_now()
        active = {str(item.get("fingerprint")) for item in (signals or []) if item.get("fingerprint")}
        with self.connect() as conn:
            for signal in signals or []:
                fingerprint = str(signal.get("fingerprint") or "")[:220]
                if not fingerprint:
                    continue
                row = conn.execute("SELECT * FROM proactive_signals WHERE fingerprint=?", (fingerprint,)).fetchone()
                if row:
                    status = row["status"]
                    if status in {"cleared", "resolved"}:
                        status = "open"
                    conn.execute("""
                        UPDATE proactive_signals SET signal_type=?,severity=?,title=?,detail=?,
                        agent_id=?,domain=?,objective=?,evidence_json=?,status=?,occurrences=occurrences+1,
                        last_seen=?,updated_at=? WHERE fingerprint=?
                    """, (str(signal.get("signal_type") or "")[:80], str(signal.get("severity") or "warning")[:20],
                          str(signal.get("title") or "")[:140], str(signal.get("detail") or "")[:420],
                          str(signal.get("agent_id") or "supervisor")[:40], str(signal.get("domain") or "operations")[:40],
                          str(signal.get("objective") or "")[:800],
                          json.dumps(signal.get("evidence") or {}, ensure_ascii=False), status, now, now, fingerprint))
                else:
                    conn.execute("""
                        INSERT INTO proactive_signals
                        (signal_id,fingerprint,signal_type,severity,title,detail,agent_id,domain,objective,
                         evidence_json,status,mission_id,occurrences,first_seen,last_seen,updated_at)
                        VALUES(?,?,?,?,?,?,?,?,?,?,'open',NULL,1,?,?,?)
                    """, (new_id("SIG"), fingerprint, str(signal.get("signal_type") or "")[:80],
                          str(signal.get("severity") or "warning")[:20], str(signal.get("title") or "")[:140],
                          str(signal.get("detail") or "")[:420], str(signal.get("agent_id") or "supervisor")[:40],
                          str(signal.get("domain") or "operations")[:40], str(signal.get("objective") or "")[:800],
                          json.dumps(signal.get("evidence") or {}, ensure_ascii=False), now, now, now))
            if active:
                placeholders = ",".join("?" for _ in active)
                conn.execute(f"""
                    UPDATE proactive_signals SET status='cleared',updated_at=?
                    WHERE status='open' AND fingerprint NOT IN ({placeholders})
                """, (now, *sorted(active)))
            else:
                conn.execute("UPDATE proactive_signals SET status='cleared',updated_at=? WHERE status='open'", (now,))
        return self.get_agent_signals(100)

    @staticmethod
    def _decode_agent_signal(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        raw = item.pop("evidence_json", None)
        try:
            item["evidence"] = json.loads(raw) if raw else {}
        except (TypeError, json.JSONDecodeError):
            item["evidence"] = {}
        return item

    def get_agent_signal(self, signal_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM proactive_signals WHERE signal_id=?", (signal_id,)).fetchone()
        return self._decode_agent_signal(row) if row else None

    def get_agent_signals(self, limit: int = 100, status: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if status:
                rows = conn.execute("""
                    SELECT * FROM proactive_signals WHERE status=?
                    ORDER BY CASE severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'warning' THEN 2 ELSE 3 END,
                    last_seen DESC LIMIT ?
                """, (status, max(1, min(limit, 300)))).fetchall()
            else:
                rows = conn.execute("""
                    SELECT * FROM proactive_signals
                    ORDER BY CASE severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'warning' THEN 2 ELSE 3 END,
                    last_seen DESC LIMIT ?
                """, (max(1, min(limit, 300)),)).fetchall()
        return [self._decode_agent_signal(row) for row in rows]

    def claim_agent_signal(self, signal_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            cursor = conn.execute("""
                UPDATE proactive_signals SET status='investigating',updated_at=?
                WHERE signal_id=? AND status='open'
            """, (utc_now(), signal_id))
            if cursor.rowcount != 1:
                return None
            row = conn.execute("SELECT * FROM proactive_signals WHERE signal_id=?", (signal_id,)).fetchone()
        return self._decode_agent_signal(row) if row else None

    def update_agent_signal(self, signal_id: str, status: str,
                            mission_id: str | None = None) -> dict[str, Any] | None:
        if status not in {"open", "investigating", "mission_created", "resolved", "cleared"}:
            raise ValueError("Estado de señal no válido.")
        with self.connect() as conn:
            conn.execute("""
                UPDATE proactive_signals SET status=?,mission_id=COALESCE(?,mission_id),updated_at=?
                WHERE signal_id=?
            """, (status, mission_id, utc_now(), signal_id))
        return self.get_agent_signal(signal_id)

    def append_agent_mission_shared_context(self, mission_id: str, entry: dict[str, Any]) -> dict[str, Any]:
        agent_id = str(entry.get("source_agent_id") or "supervisor")[:40]
        department = str(entry.get("department") or "Dirección")[:80]
        source_type = str(entry.get("source_type") or "mission_specialist_note")[:40]
        source_ref = str(entry.get("source_ref") or mission_id)[:100]
        note = str(entry.get("note") or "").strip()[:500]
        evidence_refs = entry.get("evidence_refs", [])
        if not note:
            return {}
        now = utc_now()
        item = {"context_id": new_id("CTX"), "mission_id": mission_id,
                "agent_id": agent_id, "department": department,
                "source_type": source_type, "source_ref": source_ref,
                "note": note, "evidence_refs": evidence_refs[:5] if isinstance(evidence_refs, list) else [],
                "historical": int(bool(entry.get("historical", source_type == "department_memory"))),
                "created_at": now}
        with self.connect() as conn:
            # Idempotency: the same agent's same note cannot be inserted twice on a retried progress event.
            existing = conn.execute(
                """SELECT * FROM agent_mission_shared_context
                   WHERE mission_id=? AND agent_id=? AND note=? AND source_type=? AND source_ref=? AND historical=?
                   ORDER BY seq DESC LIMIT 1""",
                (mission_id, agent_id, note, source_type, source_ref, item["historical"]),
            ).fetchone()
            if existing:
                row = existing
            else:
                conn.execute(
                    """INSERT INTO agent_mission_shared_context
                    (context_id,mission_id,agent_id,department,source_type,source_ref,note,evidence_refs_json,historical,created_at)
                    VALUES(:context_id,:mission_id,:agent_id,:department,:source_type,:source_ref,:note,:evidence_refs_json,:historical,:created_at)""",
                    {**item, "evidence_refs_json": json.dumps(item["evidence_refs"], ensure_ascii=False)},
                )
                row = conn.execute("SELECT * FROM agent_mission_shared_context WHERE context_id=?", (item["context_id"],)).fetchone()
        return self._decode_agent_mission_shared_context(row) if row else item

    @staticmethod
    def _decode_agent_mission_shared_context(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        raw = item.pop("evidence_refs_json", "[]")
        try:
            item["evidence_refs"] = json.loads(raw) if raw else []
        except (TypeError, json.JSONDecodeError):
            item["evidence_refs"] = []
        item["historical"] = bool(item.get("historical", 0))
        return item

    def get_agent_mission_shared_context(self, mission_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM agent_mission_shared_context WHERE mission_id=? ORDER BY seq ASC",
                (mission_id,),
            ).fetchall()
        return [self._decode_agent_mission_shared_context(row) for row in rows]

    def get_agent_mission_shared_context_map(self, mission_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
        ids = list(dict.fromkeys(str(item) for item in mission_ids if item))[:200]
        if not ids:
            return {}
        placeholders = ",".join("?" for _ in ids)
        with self.connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM agent_mission_shared_context WHERE mission_id IN ({placeholders}) ORDER BY seq ASC",
                ids,
            ).fetchall()
        grouped: dict[str, list[dict[str, Any]]] = {mission_id: [] for mission_id in ids}
        for row in rows:
            item = self._decode_agent_mission_shared_context(row)
            grouped.setdefault(item["mission_id"], []).append(item)
        return grouped

    def create_office_visit(self, mission_id: str, agent_id: str, agent_name: str,
                            subject: str, body: str) -> dict[str, Any]:
        now = utc_now()
        item = {"visit_id": new_id("VISIT"), "mission_id": mission_id,
                "agent_id": agent_id, "agent_name": agent_name,
                "subject": subject[:180], "body": body[:900], "status": "pending",
                "response": None, "created_at": now, "updated_at": now}
        with self.connect() as conn:
            conn.execute(
                """INSERT OR IGNORE INTO office_visits
                (visit_id,mission_id,agent_id,agent_name,subject,body,status,response,created_at,updated_at)
                VALUES(:visit_id,:mission_id,:agent_id,:agent_name,:subject,:body,:status,:response,:created_at,:updated_at)""",
                item,
            )
            row = conn.execute("SELECT * FROM office_visits WHERE mission_id=?", (mission_id,)).fetchone()
        return dict(row) if row else item

    def get_office_visits(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM office_visits ORDER BY created_at DESC LIMIT ?",
                                (max(1, min(limit, 200)),)).fetchall()
        return [dict(row) for row in rows]

    def get_office_visit(self, visit_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM office_visits WHERE visit_id=?", (visit_id,)).fetchone()
        return dict(row) if row else None

    def reply_office_visit(self, visit_id: str, response: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            cursor = conn.execute(
                """UPDATE office_visits SET status='replied',response=?,updated_at=?
                WHERE visit_id=? AND status IN ('pending','replied')""",
                (response[:700], utc_now(), visit_id),
            )
            if cursor.rowcount != 1:
                return None
            row = conn.execute("SELECT * FROM office_visits WHERE visit_id=?", (visit_id,)).fetchone()
        return dict(row) if row else None

    def record_office_visit_agent_response(self, visit_id: str, response: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            conn.execute("UPDATE office_visits SET agent_response=?,updated_at=? WHERE visit_id=?",
                         (response[:700], utc_now(), visit_id))
            row = conn.execute("SELECT * FROM office_visits WHERE visit_id=?", (visit_id,)).fetchone()
        return dict(row) if row else None

    def resolve_office_visit_for_mission(self, mission_id: str, response: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            conn.execute(
                """UPDATE office_visits SET status='resolved',response=?,updated_at=?
                WHERE mission_id=? AND status IN ('pending','replied')""",
                (response[:700], utc_now(), mission_id),
            )
            row = conn.execute("SELECT * FROM office_visits WHERE mission_id=?", (mission_id,)).fetchone()
        return dict(row) if row else None

    def add_agent_message(self, sender: str, recipient: str, subject: str, body: str,
                          workflow_id: str | None = None) -> dict[str, Any]:
        item = {"id": new_id("AMSG"), "timestamp": utc_now(), "sender": sender,
                "recipient": recipient, "subject": subject, "body": body, "workflow_id": workflow_id}
        with self.connect() as conn:
            conn.execute("INSERT INTO agent_messages(id,timestamp,sender,recipient,subject,body,workflow_id) VALUES(:id,:timestamp,:sender,:recipient,:subject,:body,:workflow_id)", item)
        return item

    def get_agent_messages(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM agent_messages ORDER BY seq DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in reversed(rows)]

    def add_mail(self, sender: str, recipient: str, subject: str, body: str,
                 approval_id: str | None = None) -> dict[str, Any]:
        item = {"id": new_id("MAIL"), "timestamp": utc_now(), "sender": sender,
                "recipient": recipient, "subject": subject, "body": body,
                "read": 0, "approval_id": approval_id}
        with self.connect() as conn:
            conn.execute("INSERT INTO mail(id,timestamp,sender,recipient,subject,body,read,approval_id) VALUES(:id,:timestamp,:sender,:recipient,:subject,:body,:read,:approval_id)", item)
        return item

    def get_mail(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM mail ORDER BY seq DESC LIMIT 50").fetchall()]
