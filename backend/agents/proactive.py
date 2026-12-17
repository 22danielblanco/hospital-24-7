from __future__ import annotations

"""Low-cost, deterministic monitoring rules for proactive hospital agents."""

from datetime import datetime, timedelta, timezone
from typing import Any


DOMAIN_BY_AGENT = {
    "admissions": "operations",
    "doctor": "operations",
    "nurse": "operations",
    "lab": "operations",
    "pharmacy": "pharmacy",
    "interop": "interop",
    "it": "continuity",
}
REVIEWER_BY_AGENT = {
    "admissions": "nurse",
    "doctor": "nurse",
    "nurse": "doctor",
    "lab": "interop",
    "pharmacy": "doctor",
    "interop": "lab",
    "it": "interop",
}


def _parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


class ProactiveAgentMonitor:
    """Detects operational signals without invoking the LLM or changing state."""

    def __init__(self, stale_task_minutes: int = 3):
        self.stale_task_minutes = max(1, int(stale_task_minutes))

    @staticmethod
    def _signal(signal_type: str, severity: str, title: str, detail: str,
                agent_id: str, domain: str, objective: str,
                evidence: dict[str, Any]) -> dict[str, Any]:
        return {
            "fingerprint": f"{signal_type}:{evidence.get('entity_id') or signal_type}",
            "signal_type": signal_type,
            "severity": severity,
            "title": title[:140],
            "detail": detail[:420],
            "agent_id": agent_id,
            "domain": domain,
            "objective": objective[:800],
            "evidence": evidence,
        }

    def detect(self, snapshot: dict[str, Any],
               now: datetime | None = None) -> list[dict[str, Any]]:
        now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        signals: list[dict[str, Any]] = []

        # Failed tasks are actionable immediately; old queued tasks are only flagged
        # after a conservative delay to avoid noise during normal simulation steps.
        stale_before = now - timedelta(minutes=self.stale_task_minutes)
        for task in snapshot.get("tasks", []) or []:
            if not isinstance(task, dict):
                continue
            status = str(task.get("status") or "")
            task_id = str(task.get("task_id") or "")
            assignee = str(task.get("assignee") or "supervisor")
            if status == "failed":
                agent = assignee if assignee in DOMAIN_BY_AGENT else "it"
                signals.append(self._signal(
                    "failed_task", "high", f"Tarea fallida · {task.get('title') or task_id}",
                    str(task.get("error") or "La tarea ha terminado en estado failed."),
                    agent, DOMAIN_BY_AGENT[agent],
                    f"Investiga la tarea fallida {task_id}: {task.get('title') or ''}. "
                    "Determina la causa con los datos disponibles, consulta el procedimiento aplicable "
                    "y propone una recuperación segura sin repetir efectos.",
                    {"entity_id": task_id, "task_id": task_id, "status": status,
                     "assignee": assignee, "error": str(task.get("error") or "")[:180]},
                ))
            elif status == "queued":
                created = _parse_time(task.get("created_at"))
                if created and created < stale_before:
                    agent = assignee if assignee in DOMAIN_BY_AGENT else "supervisor"
                    domain = DOMAIN_BY_AGENT.get(agent, "operations")
                    signals.append(self._signal(
                        "stale_task", "warning", f"Tarea en cola · {task.get('title') or task_id}",
                        f"La tarea continúa queued desde hace {(now-created).total_seconds()/60:.0f} minutos.",
                        agent, domain,
                        f"Revisa por qué la tarea {task_id} sigue en cola, comprueba la capacidad del departamento "
                        "y recomienda una reasignación o escalado si procede.",
                        {"entity_id": task_id, "task_id": task_id, "created_at": task.get("created_at"),
                         "assignee": assignee, "age_minutes": round((now-created).total_seconds()/60, 1)},
                    ))

        for item in snapshot.get("pharmacy_inventory", []) or []:
            if not isinstance(item, dict) or not item.get("low_stock"):
                continue
            available = int(item.get("available", 0) or 0)
            item_id = str(item.get("item_id") or "")
            display = str(item.get("display") or item_id)
            signals.append(self._signal(
                "pharmacy_low_stock", "high" if available <= 0 else "warning",
                f"Existencias bajas · {display}",
                f"Disponibles: {available}; físico: {item.get('on_hand', 0)}; reservado: {item.get('reserved', 0)}; "
                f"umbral de reposición: {item.get('reorder_level', 0)}.",
                "pharmacy", "pharmacy",
                f"Comprueba el artículo {display} ({item_id}), valida stock físico y reservas, "
                "y propone una medida de continuidad o reposición. No ajustes el inventario.",
                {"entity_id": item_id, "item_id": item_id, "available": available,
                 "on_hand": item.get("on_hand"), "reserved": item.get("reserved"),
                 "reorder_level": item.get("reorder_level")},
            ))

        invalid_resources = [
            item for item in (snapshot.get("resources", []) or [])
            if isinstance(item, dict) and str(item.get("status") or "").lower() in {"invalid", "error"}
        ]
        for resource in invalid_resources[:5]:
            resource_type = str(resource.get("resourceType") or "Resource")
            resource_id = str(resource.get("id") or "")
            signals.append(self._signal(
                "invalid_fhir_resource", "high",
                f"Recurso FHIR no válido · {resource_type}/{resource_id}",
                f"El repositorio marca {resource_type}/{resource_id} como {resource.get('status')}.",
                "interop", "interop",
                f"Investiga el recurso FHIR {resource_type}/{resource_id}; localiza el origen y la validación "
                "fallida. Propón una corrección trazable sin modificar el recurso.",
                {"entity_id": f"{resource_type}/{resource_id}", "resource_type": resource_type,
                 "resource_id": resource_id, "status": resource.get("status"),
                 "source_message_id": resource.get("source_message_id")},
            ))

        beds = snapshot.get("beds", []) or []
        if len(beds) >= 4:
            available_beds = [bed for bed in beds if isinstance(bed, dict) and bed.get("status") == "available"]
            if len(available_beds) <= 1:
                signals.append(self._signal(
                    "bed_capacity", "warning" if available_beds else "high",
                    "Capacidad de camas limitada",
                    f"Solo hay {len(available_beds)} camas disponibles de {len(beds)}.",
                    "admissions", "operations",
                    "Analiza la ocupación y las camas bloqueadas o en limpieza. Identifica medidas operativas "
                    "reversibles y no propongas altas clínicas.",
                    {"entity_id": "hospital_beds", "available": len(available_beds),
                     "total": len(beds), "statuses": {
                         status: sum(1 for bed in beds if bed.get("status") == status)
                         for status in ("available", "occupied", "cleaning", "blocked")
                     }},
                ))

        mllp = snapshot.get("mllp", {}) or {}
        recent_before = now - timedelta(minutes=10)
        recent_messages = [
            message for message in (snapshot.get("messages", []) or [])
            if isinstance(message, dict)
            and _parse_time(message.get("timestamp"))
            and _parse_time(message.get("timestamp")) >= recent_before
        ]
        rejected_messages = [message for message in recent_messages if message.get("status") == "rejected"]
        if rejected_messages:
            control_ids = [str(message.get("control_id") or "") for message in rejected_messages[:3]]
            signals.append(self._signal(
                "hl7_rejections", "high", "Mensajes HL7 rechazados recientemente",
                f"Se han registrado {len(rejected_messages)} rechazos en los últimos 10 minutos.",
                "interop", "interop",
                "Investiga los rechazos HL7 recientes, comprueba MSH, MSA, ACK y validaciones, "
                "y distingue errores persistentes de mensajes corregidos.",
                {"entity_id": "recent_hl7_rejections", "count": len(rejected_messages),
                 "control_ids": control_ids, "received_count": mllp.get("received_count", 0)},
            ))
        duplicate_messages = [message for message in recent_messages if message.get("status") == "duplicate"]
        if duplicate_messages:
            control_ids = [str(message.get("control_id") or "") for message in duplicate_messages[:3]]
            signals.append(self._signal(
                "hl7_duplicates", "warning", "Mensajes HL7 duplicados recientemente",
                f"Se han detectado {len(duplicate_messages)} duplicados en los últimos 10 minutos.",
                "interop", "interop",
                "Analiza los mensajes HL7 duplicados y sus MSH-10, ACK y efectos de negocio. "
                "Comprueba la idempotencia y evita reprocesar una operación ya aplicada.",
                {"entity_id": "recent_hl7_duplicates", "count": len(duplicate_messages),
                 "control_ids": control_ids, "received_count": mllp.get("received_count", 0)},
            ))

        for incident in snapshot.get("incidents", []) or []:
            if not isinstance(incident, dict):
                continue
            if incident.get("status") == "open" and incident.get("severity") == "critical":
                agent = str(incident.get("assigned_agent") or "admissions")
                if agent not in DOMAIN_BY_AGENT:
                    agent = "admissions"
                incident_id = str(incident.get("incident_id") or "")
                signals.append(self._signal(
                    "critical_incident_open", "critical",
                    f"Incidencia crítica sin cerrar · {incident.get('title') or incident_id}",
                    str(incident.get("description") or "Existe una incidencia crítica abierta.")[:300],
                    agent, DOMAIN_BY_AGENT[agent],
                    f"Revisa la incidencia crítica {incident_id}, contrasta las evidencias y salvaguardas, "
                    "y recomienda escalado humano si procede. No ejecutes cambios.",
                    {"entity_id": incident_id, "incident_id": incident_id,
                     "incident_type": incident.get("incident_type"), "status": "open"},
                ))

        runtime_error = str((snapshot.get("runtime") or {}).get("last_error") or "").strip()
        if runtime_error:
            signals.append(self._signal(
                "local_runtime_error", "warning", "Error del motor local de agentes",
                runtime_error[:300], "it", "continuity",
                "Investiga el error del runtime local, comprueba disponibilidad del servicio y recomienda "
                "una recuperación gradual. Evita reintentos rápidos y no cambies configuración automáticamente.",
                {"entity_id": "local_agent_runtime", "error": runtime_error[:220]},
            ))

        # A stable ordering makes repeated scans and tests deterministic.
        severity_order = {"critical": 0, "high": 1, "warning": 2, "info": 3}
        signals.sort(key=lambda item: (severity_order.get(item["severity"], 4), item["signal_type"], item["fingerprint"]))
        return signals

    @staticmethod
    def reviewer_for(agent_id: str) -> str:
        return REVIEWER_BY_AGENT.get(agent_id, "interop")
