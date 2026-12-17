from __future__ import annotations

import json
import math
import sqlite3
import uuid
from datetime import datetime, timezone
from statistics import mean, median
from typing import Any

from .store import Store, utc_now


PHARMACY_CATALOG = [
    {"item_id": "H24-001", "display": "Preparado de simulación H24-001", "category": "Material sintético", "unit": "unidad", "on_hand": 8, "reorder_level": 3},
    {"item_id": "H24-002", "display": "Solución de simulación H24-002", "category": "Material sintético", "unit": "unidad", "on_hand": 5, "reorder_level": 2},
    {"item_id": "H24-003", "display": "Kit de administración H24-003", "category": "Consumible sintético", "unit": "kit", "on_hand": 3, "reorder_level": 1},
]

SCENARIOS = [
    {"scenario_id": "standard", "name": "Turno estándar", "description": "Recorrido completo de admisión, laboratorio, farmacia, interoperabilidad y aprobación de alta.", "incident_type": None, "incident_description": None, "step_delay": 1.1},
    {"scenario_id": "interop_stress", "name": "Estrés de interoperabilidad", "description": "Ejecuta el flujo habitual y después simula la recepción duplicada de un mensaje HL7 para comprobar el control MSH-10 y la respuesta AR.", "incident_type": "duplicate_hl7", "incident_description": "Ejercicio de validación: reenvío deliberado de un mensaje con MSH-10 ya registrado.", "step_delay": 0.8},
    {"scenario_id": "lab_delay", "name": "Demora de laboratorio", "description": "Completa el episodio y genera una incidencia de resultado retrasado para observar la coordinación entre laboratorio y medicina.", "incident_type": "lab_delay", "incident_description": "Ejercicio de continuidad: resultado de laboratorio recibido con demora simulada.", "step_delay": 1.1},
    {"scenario_id": "capacity_review", "name": "Revisión de capacidad", "description": "Completa el flujo y plantea una incidencia de capacidad que exige revisión y autorización de Dirección.", "incident_type": "bed_capacity", "incident_description": "Ejercicio de capacidad: revisar camas, altas pendientes y alternativas antes de aceptar nuevos ingresos.", "step_delay": 1.1},
]


class PharmacyInventory:
    """Transactional, synthetic stock ledger for the local hospital simulator."""

    def __init__(self, store: Store):
        self.store = store

    def initialize(self) -> None:
        with self.store.connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS pharmacy_items (
                    item_id TEXT PRIMARY KEY,
                    display TEXT NOT NULL,
                    category TEXT NOT NULL,
                    unit TEXT NOT NULL,
                    on_hand INTEGER NOT NULL CHECK(on_hand >= 0),
                    reserved INTEGER NOT NULL DEFAULT 0 CHECK(reserved >= 0),
                    reorder_level INTEGER NOT NULL DEFAULT 0 CHECK(reorder_level >= 0),
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pharmacy_reservations (
                    reservation_id TEXT PRIMARY KEY,
                    order_id TEXT NOT NULL UNIQUE,
                    patient_id TEXT,
                    encounter_id TEXT,
                    item_id TEXT NOT NULL REFERENCES pharmacy_items(item_id),
                    quantity INTEGER NOT NULL CHECK(quantity > 0),
                    status TEXT NOT NULL DEFAULT 'reserved',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_pharmacy_reservations_status ON pharmacy_reservations(status, created_at);
                CREATE TABLE IF NOT EXISTS pharmacy_movements (
                    movement_id TEXT PRIMARY KEY,
                    item_id TEXT NOT NULL REFERENCES pharmacy_items(item_id),
                    movement_type TEXT NOT NULL,
                    quantity INTEGER NOT NULL,
                    on_hand_after INTEGER NOT NULL,
                    reserved_after INTEGER NOT NULL,
                    reference TEXT,
                    notes TEXT NOT NULL DEFAULT '',
                    actor TEXT NOT NULL DEFAULT 'Dirección',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_pharmacy_movements_item ON pharmacy_movements(item_id, created_at);
            """)
            task_columns = {row[1] for row in conn.execute("PRAGMA table_info(work_tasks)").fetchall()}
            if "started_at" not in task_columns:
                conn.execute("ALTER TABLE work_tasks ADD COLUMN started_at TEXT")
            for item in PHARMACY_CATALOG:
                conn.execute("""INSERT OR IGNORE INTO pharmacy_items
                    (item_id,display,category,unit,on_hand,reserved,reorder_level,updated_at)
                    VALUES(?,?,?,?,?,0,?,?)""", (
                    item["item_id"], item["display"], item["category"], item["unit"],
                    item["on_hand"], item["reorder_level"], utc_now()))

    @staticmethod
    def _item(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["available"] = item["on_hand"] - item["reserved"]
        item["low_stock"] = item["available"] <= item["reorder_level"]
        return item

    def get_inventory(self) -> list[dict[str, Any]]:
        with self.store.connect() as conn:
            rows = conn.execute("SELECT * FROM pharmacy_items ORDER BY item_id").fetchall()
        return [self._item(row) for row in rows]

    def get_reservations(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.store.connect() as conn:
            rows = conn.execute("""SELECT r.*, i.display AS item_display, i.unit AS item_unit
                FROM pharmacy_reservations r JOIN pharmacy_items i ON i.item_id=r.item_id
                ORDER BY r.created_at DESC LIMIT ?""", (max(1, min(limit, 500)),)).fetchall()
        return [dict(row) for row in rows]

    def get_movements(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.store.connect() as conn:
            rows = conn.execute("SELECT * FROM pharmacy_movements ORDER BY created_at DESC LIMIT ?", (max(1, min(limit, 500)),)).fetchall()
        return [dict(row) for row in rows]

    def adjust_stock(self, item_id: str, quantity: int, reason: str, actor: str = "Dirección") -> dict[str, Any]:
        if not isinstance(quantity, int) or quantity == 0 or abs(quantity) > 10000:
            raise ValueError("La cantidad debe ser un entero distinto de cero y no superar 10.000 unidades.")
        reason = (reason or "").strip()[:300]
        if len(reason) < 3:
            raise ValueError("Indica un motivo de al menos 3 caracteres.")
        now = utc_now()
        with self.store.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM pharmacy_items WHERE item_id=?", (item_id,)).fetchone()
            if not row:
                raise KeyError("Artículo de inventario no encontrado.")
            new_stock = int(row["on_hand"]) + quantity
            if new_stock < int(row["reserved"]):
                raise ValueError("El ajuste dejaría el stock físico por debajo de las unidades reservadas.")
            conn.execute("UPDATE pharmacy_items SET on_hand=?,updated_at=? WHERE item_id=?", (new_stock, now, item_id))
            conn.execute("""INSERT INTO pharmacy_movements
                (movement_id,item_id,movement_type,quantity,on_hand_after,reserved_after,reference,notes,actor,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?)""", (
                f"MOV-{uuid.uuid4().hex[:10].upper()}", item_id,
                "receipt" if quantity > 0 else "adjustment", quantity, new_stock, int(row["reserved"]),
                None, reason, (actor or "Dirección")[:80], now))
            updated = conn.execute("SELECT * FROM pharmacy_items WHERE item_id=?", (item_id,)).fetchone()
        return self._item(updated)

    def reserve(self, item_id: str, quantity: int, order_id: str,
                patient_id: str | None = None, encounter_id: str | None = None) -> dict[str, Any]:
        if not isinstance(quantity, int) or not 1 <= quantity <= 1000:
            raise ValueError("La cantidad a reservar debe estar entre 1 y 1.000.")
        order_id = (order_id or "").strip()[:100]
        if len(order_id) < 3:
            raise ValueError("La referencia de orden es obligatoria.")
        now = utc_now()
        with self.store.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("SELECT * FROM pharmacy_reservations WHERE order_id=?", (order_id,)).fetchone()
            if existing:
                same_context = (existing["patient_id"] == patient_id and existing["encounter_id"] == encounter_id)
                if (existing["item_id"] == item_id and int(existing["quantity"]) == quantity
                        and same_context and existing["status"] in {"reserved", "dispensed"}):
                    return dict(existing)
                raise ValueError("La orden ya tiene una reserva o un estado incompatible.")
            item = conn.execute("SELECT * FROM pharmacy_items WHERE item_id=?", (item_id,)).fetchone()
            if not item:
                raise KeyError("Artículo de inventario no encontrado.")
            available = int(item["on_hand"]) - int(item["reserved"])
            if available < quantity:
                raise ValueError(f"Stock insuficiente: disponibles {available}, solicitadas {quantity}.")
            reservation_id = f"RSV-{uuid.uuid4().hex[:10].upper()}"
            conn.execute("UPDATE pharmacy_items SET reserved=reserved+?,updated_at=? WHERE item_id=?", (quantity, now, item_id))
            conn.execute("""INSERT INTO pharmacy_reservations
                (reservation_id,order_id,patient_id,encounter_id,item_id,quantity,status,created_at,updated_at)
                VALUES(?,?,?,?,?,?,'reserved',?,?)""", (
                reservation_id, order_id, patient_id, encounter_id, item_id, quantity, now, now))
            current = conn.execute("SELECT * FROM pharmacy_items WHERE item_id=?", (item_id,)).fetchone()
            conn.execute("""INSERT INTO pharmacy_movements
                (movement_id,item_id,movement_type,quantity,on_hand_after,reserved_after,reference,notes,actor,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?)""", (
                f"MOV-{uuid.uuid4().hex[:10].upper()}", item_id, "reserve", quantity,
                int(current["on_hand"]), int(current["reserved"]), order_id, "Reserva de orden farmacéutica sintética.", "Farmacia", now))
            return dict(conn.execute("SELECT * FROM pharmacy_reservations WHERE reservation_id=?", (reservation_id,)).fetchone())

    def dispense(self, reservation_id: str) -> dict[str, Any]:
        now = utc_now()
        with self.store.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            reservation = conn.execute("SELECT * FROM pharmacy_reservations WHERE reservation_id=?", (reservation_id,)).fetchone()
            if not reservation:
                raise KeyError("Reserva no encontrada.")
            if reservation["status"] == "dispensed":
                return dict(reservation)
            if reservation["status"] != "reserved":
                raise ValueError("Solo se pueden dispensar reservas activas.")
            item = conn.execute("SELECT * FROM pharmacy_items WHERE item_id=?", (reservation["item_id"],)).fetchone()
            quantity = int(reservation["quantity"])
            if int(item["reserved"]) < quantity or int(item["on_hand"]) < quantity:
                raise RuntimeError("Inconsistencia de inventario: la reserva no está respaldada por stock físico.")
            conn.execute("UPDATE pharmacy_items SET on_hand=on_hand-?,reserved=reserved-?,updated_at=? WHERE item_id=?",
                         (quantity, quantity, now, item["item_id"]))
            conn.execute("UPDATE pharmacy_reservations SET status='dispensed',updated_at=? WHERE reservation_id=?", (now, reservation_id))
            current = conn.execute("SELECT * FROM pharmacy_items WHERE item_id=?", (item["item_id"],)).fetchone()
            conn.execute("""INSERT INTO pharmacy_movements
                (movement_id,item_id,movement_type,quantity,on_hand_after,reserved_after,reference,notes,actor,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?)""", (
                f"MOV-{uuid.uuid4().hex[:10].upper()}", item["item_id"], "dispense", -quantity,
                int(current["on_hand"]), int(current["reserved"]), reservation["order_id"],
                "Dispensación confirmada en simulación.", "Farmacia", now))
            return dict(conn.execute("SELECT * FROM pharmacy_reservations WHERE reservation_id=?", (reservation_id,)).fetchone())

    def cancel(self, reservation_id: str) -> dict[str, Any]:
        now = utc_now()
        with self.store.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            reservation = conn.execute("SELECT * FROM pharmacy_reservations WHERE reservation_id=?", (reservation_id,)).fetchone()
            if not reservation:
                raise KeyError("Reserva no encontrada.")
            if reservation["status"] == "cancelled":
                return dict(reservation)
            if reservation["status"] != "reserved":
                raise ValueError("Solo se pueden cancelar reservas todavía no dispensadas.")
            quantity = int(reservation["quantity"])
            item = conn.execute("SELECT * FROM pharmacy_items WHERE item_id=?", (reservation["item_id"],)).fetchone()
            if int(item["reserved"]) < quantity:
                raise RuntimeError("Inconsistencia en el contador de unidades reservadas.")
            conn.execute("UPDATE pharmacy_items SET reserved=reserved-?,updated_at=? WHERE item_id=?", (quantity, now, item["item_id"]))
            conn.execute("UPDATE pharmacy_reservations SET status='cancelled',updated_at=? WHERE reservation_id=?", (now, reservation_id))
            current = conn.execute("SELECT * FROM pharmacy_items WHERE item_id=?", (item["item_id"],)).fetchone()
            conn.execute("""INSERT INTO pharmacy_movements
                (movement_id,item_id,movement_type,quantity,on_hand_after,reserved_after,reference,notes,actor,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?)""", (
                f"MOV-{uuid.uuid4().hex[:10].upper()}", item["item_id"], "release", quantity,
                int(current["on_hand"]), int(current["reserved"]), reservation["order_id"],
                "Liberación de reserva cancelada.", "Farmacia", now))
            return dict(conn.execute("SELECT * FROM pharmacy_reservations WHERE reservation_id=?", (reservation_id,)).fetchone())


class OperationalAnalytics:
    def __init__(self, store: Store, pharmacy: PharmacyInventory):
        self.store = store
        self.pharmacy = pharmacy

    @staticmethod
    def _seconds_between(start: str | None, end: str | None) -> float | None:
        if not start or not end:
            return None
        try:
            a = datetime.fromisoformat(start.replace("Z", "+00:00"))
            b = datetime.fromisoformat(end.replace("Z", "+00:00"))
            if a.tzinfo is None:
                a = a.replace(tzinfo=timezone.utc)
            if b.tzinfo is None:
                b = b.replace(tzinfo=timezone.utc)
            return max(0.0, (b - a).total_seconds())
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _percentile(values: list[float], percentile: float) -> float | None:
        if not values:
            return None
        ordered = sorted(values)
        index = max(0, min(len(ordered) - 1, math.ceil(percentile * len(ordered)) - 1))
        return round(ordered[index], 2)

    def overview(self) -> dict[str, Any]:
        with self.store.connect() as conn:
            tasks = [dict(row) for row in conn.execute("SELECT * FROM work_tasks ORDER BY created_at").fetchall()]
            beds = [dict(row) for row in conn.execute("SELECT * FROM beds").fetchall()]
            messages = [dict(row) for row in conn.execute("SELECT message_type,status FROM messages").fetchall()]
            resources = [dict(row) for row in conn.execute("SELECT resource_type,status FROM resources").fetchall()]
            incidents = [dict(row) for row in conn.execute("SELECT status,severity FROM incidents").fetchall()]
            approvals = [dict(row) for row in conn.execute("SELECT status FROM approvals").fetchall()]
        statuses: dict[str, int] = {}
        by_department: dict[str, dict[str, Any]] = {}
        wait_times: list[float] = []
        processing_times: list[float] = []
        for task in tasks:
            status = task.get("status") or "unknown"
            statuses[status] = statuses.get(status, 0) + 1
            department = task.get("department") or "Sin departamento"
            bucket = by_department.setdefault(department, {"department": department, "total": 0, "queued": 0, "in_progress": 0, "completed": 0, "failed": 0})
            bucket["total"] += 1
            if status in bucket:
                bucket[status] += 1
            wait = self._seconds_between(task.get("created_at"), task.get("started_at"))
            processing = self._seconds_between(task.get("started_at"), task.get("completed_at"))
            if wait is not None:
                wait_times.append(wait)
            if processing is not None:
                processing_times.append(processing)
        bed_counts: dict[str, int] = {}
        for bed in beds:
            status = bed.get("status") or "unknown"
            bed_counts[status] = bed_counts.get(status, 0) + 1
        accepted = sum(1 for msg in messages if msg["status"] == "accepted")
        rejected = sum(1 for msg in messages if msg["status"] == "rejected")
        duplicates = sum(1 for msg in messages if msg["status"] == "duplicate")
        fhir_by_type: dict[str, int] = {}
        invalid_fhir = 0
        for resource in resources:
            fhir_by_type[resource["resource_type"]] = fhir_by_type.get(resource["resource_type"], 0) + 1
            invalid_fhir += resource["status"] != "valid"
        active_incidents = sum(1 for item in incidents if item["status"] in {"open", "investigating", "waiting_approval", "error"})
        return {
            "generated_at": utc_now(),
            "tasks": {"total": len(tasks), "by_status": statuses,
                      "mean_queue_wait_seconds": round(mean(wait_times), 2) if wait_times else None,
                      "median_queue_wait_seconds": round(median(wait_times), 2) if wait_times else None,
                      "p90_queue_wait_seconds": self._percentile(wait_times, 0.90),
                      "mean_processing_seconds": round(mean(processing_times), 2) if processing_times else None,
                      "by_department": sorted(by_department.values(), key=lambda x: x["department"])},
            "beds": {"total": len(beds), "by_status": bed_counts,
                     "occupancy_percent": round(100 * bed_counts.get("occupied", 0) / len(beds), 1) if beds else 0},
            "hl7": {"total": len(messages), "accepted": accepted, "rejected": rejected, "duplicates": duplicates,
                    "ack_success_percent": round(100 * accepted / len(messages), 1) if messages else None},
            "fhir": {"total": len(resources), "invalid": invalid_fhir, "by_type": fhir_by_type},
            "incidents": {"total": len(incidents), "active": active_incidents,
                          "critical": sum(1 for item in incidents if item["severity"] == "critical")},
            "approvals": {"pending": sum(1 for item in approvals if item["status"] == "pending")},
            "pharmacy": {"items": len(self.pharmacy.get_inventory()),
                         "low_stock_items": sum(1 for item in self.pharmacy.get_inventory() if item["low_stock"]),
                         "active_reservations": sum(1 for item in self.pharmacy.get_reservations(500) if item["status"] == "reserved")},
        }
