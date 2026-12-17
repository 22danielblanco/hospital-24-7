from __future__ import annotations

"""Deterministic, bounded specialist referral for the local agent council.

The router never asks the LLM to choose arbitrary tools or mutate hospital data.
It can add at most one read-only specialist when the objective or live evidence
shows a clear expertise gap. The original two participants remain unchanged.
"""

import re
from typing import Any

from .graph import AGENT_PROFILES

SPECIALISTS = set(AGENT_PROFILES) - {"supervisor", "auditor"}
DOMAIN_SPECIALIST = {
    "interop": "interop",
    "pharmacy": "pharmacy",
    "continuity": "it",
}

KEYWORD_GROUPS: dict[str, set[str]] = {
    "family":{"primaria","consulta","familia","derivación"},
    "cardio":{"cardiología","cardiologia","ecg","electrocardiograma","trazado"},
    "neuro":{"neurología","neurologia","eeg","electroencefalograma","registro"},
    "surgery":{"cirugía","cirugia","quirófano","quirofano","artroscopia","hernia"},
    "anesthesia":{"anestesia","anestésica","preparación","preoperatorio"},
    "recovery":{"recuperación","posquirúrgica","reanimación","postoperatorio"},
    "xray":{"rayos","radiología","radiologia","imagen","radiografía","imagingstudy"},
    "day":{"hospital","día","sillón","sesión"},
    "icu":{'uci', 'vigilancia', 'vigilancia intensiva'},
    "pulmonary":{'espirometría', 'neumología'},
    "renal":{'nefrología', 'hemodiálisis'},
    "oncology":{'oncologia','oncología','oncológica'},
    "pathology":{'anatomía','patológica','histología','histologia'},
    "hematology":{'frotis', 'hematología', 'frotis sanguíneo'},
    "eyes":{'ojo','oftalmología','oftalmologia'},
    "ent":{'otorrinolaringología', 'audiometría'},
    "skin":{'dermatología', 'dermatoscopia'},
    "rehab":{"rehabilitación","fisioterapia","funcional","movilidad"},
    "lab": {"laboratorio", "muestra", "specimen", "orur01", "resultado", "demora", "retraso", "obr"},
    "pharmacy": {"farmacia", "stock", "existencias", "reserva", "dispensacion", "dispensación", "backorder"},
    "interop": {"hl7", "fhir", "msh10", "msh-10", "ack", "mllp", "interoperabilidad", "referencia", "referencias"},
    "admissions": {"cama", "camas", "ocupacion", "ocupación", "traslado", "admisión", "admisiones", "capacidad"},
    "it": {"ollama", "timeout", "caida", "caída", "disponibilidad", "runtime", "servidor", "servicio"},
}

INCIDENT_SPECIALIST = {
    # Stored incident_type values (without the task_type prefix).
    "duplicate_hl7": "interop",
    "fhir_validation": "interop",
    "lab_delay": "lab",
    "bed_capacity": "admissions",
    "identity_mismatch": "admissions",
    "system_outage": "it",
    "pharmacy_stock": "pharmacy",
    # Also accept prefixed task-style values for imported or test contexts.
    "incident_duplicate_hl7": "interop",
    "incident_fhir_validation": "interop",
    "incident_lab_delay": "lab",
    "incident_bed_capacity": "admissions",
    "incident_identity_mismatch": "admissions",
    "incident_system_outage": "it",
    "incident_pharmacy_stock": "pharmacy",
}


def _add(scores: dict[str, tuple[int, list[str]]], agent_id: str, points: int, reason: str) -> None:
    if agent_id not in SPECIALISTS:
        return
    score, reasons = scores.get(agent_id, (0, []))
    if reason not in reasons:
        reasons.append(reason[:180])
    scores[agent_id] = (score + points, reasons[:3])


def _has_unresolved_local_references(resources: list[dict[str, Any]]) -> bool:
    known = {
        f"{item.get('resourceType')}/{item.get('id')}"
        for item in resources
        if isinstance(item, dict) and item.get("resourceType") and item.get("id")
    }
    references: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            ref = value.get("reference")
            if isinstance(ref, str) and "/" in ref and not ref.startswith("http"):
                references.append(ref)
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    for resource in resources:
        if isinstance(resource, dict):
            walk(resource.get("resource", resource))
    return any(ref not in known and not ref.startswith("urn:") for ref in references)


def select_specialist_referral(
    *, domain: str, objective: str, context: dict[str, Any],
    turns: list[dict[str, Any]], participants: list[str],
) -> dict[str, Any] | None:
    """Return one clear, explainable referral or None; never returns >1 agent."""
    already = set(participants or [])
    scores: dict[str, tuple[int, list[str]]] = {}

    domain_agent = DOMAIN_SPECIALIST.get(domain)
    if domain_agent and domain_agent not in already:
        _add(scores, domain_agent, 5, f"El dominio {domain} requiere contraste de esa especialidad.")

    text = (objective or "").lower()
    tokens = set(re.findall(r"[a-záéíóúñü0-9-]{3,}", text))
    for agent_id, keywords in KEYWORD_GROUPS.items():
        hits = tokens.intersection(keywords)
        if len(hits) >= 2:
            _add(scores, agent_id, min(6, len(hits) * 2),
                 "El objetivo contiene términos de su especialidad: " + ", ".join(sorted(hits)[:3]) + ".")

    # Strong live evidence takes precedence over broad objective wording.
    inventory = context.get("pharmacy_inventory", []) or []
    if any(isinstance(item, dict) and (item.get("low_stock") or int(item.get("available", 1) or 0) <= 0)
           for item in inventory):
        _add(scores, "pharmacy", 12, "El inventario local muestra artículos sin disponibilidad o bajo mínimo.")

    messages = context.get("messages", []) or []
    recent_hl7 = [item for item in messages if isinstance(item, dict)
                  and item.get("status") in {"rejected", "duplicate"}]
    if recent_hl7:
        _add(scores, "interop", 12, "Hay mensajes HL7 rechazados o duplicados en el contexto local.")

    resources = context.get("resources", []) or []
    if _has_unresolved_local_references(resources):
        _add(scores, "interop", 12, "Se han encontrado referencias FHIR locales no resueltas.")

    tasks = context.get("tasks", []) or []
    for task in tasks:
        if not isinstance(task, dict) or task.get("status") != "failed":
            continue
        assignee = str(task.get("assignee") or "")
        if assignee in SPECIALISTS and assignee not in already:
            _add(scores, assignee, 10, f"Hay una tarea fallida asignada a {assignee}: {str(task.get('title') or '')[:70]}.")

    incidents = context.get("incidents", []) or []
    for incident in incidents:
        if not isinstance(incident, dict) or incident.get("status") not in {"open", "investigating", "waiting_approval"}:
            continue
        candidate = INCIDENT_SPECIALIST.get(str(incident.get("incident_type") or ""))
        if candidate and candidate not in already:
            _add(scores, candidate, 9, f"Incidencia abierta que requiere su especialidad: {str(incident.get('title') or '')[:70]}.")

    beds = context.get("beds", []) or []
    available_beds = sum(1 for bed in beds if isinstance(bed, dict) and bed.get("status") == "available")
    if beds and available_beds <= 1:
        _add(scores, "admissions", 8, "La disponibilidad de camas es igual o inferior a una.")

    runtime = context.get("runtime", {}) or {}
    if runtime.get("last_error"):
        _add(scores, "it", 10, "El runtime local registra un error que requiere diagnóstico técnico.")

    # Tool evidence may expose issues not present in the top-level snapshot.
    for turn in turns or []:
        for call in turn.get("tool_calls", []) or []:
            output = call.get("output", {}) if isinstance(call, dict) else {}
            if not isinstance(output, dict):
                continue
            if output.get("low_stock_items"):
                _add(scores, "pharmacy", 12, "Una herramienta de lectura ha detectado existencias bajo mínimo.")
            if output.get("unresolved_local_references"):
                _add(scores, "interop", 12, "Una herramienta ha detectado referencias FHIR no resueltas.")
            if int(output.get("ack_rejected", 0) or 0) > 0:
                _add(scores, "interop", 10, "La inspección de interoperabilidad detecta ACK rechazados.")

    eligible = [(score, agent_id, reasons) for agent_id, (score, reasons) in scores.items()
                if agent_id not in already and score >= 5]
    if not eligible:
        return None
    eligible.sort(key=lambda item: (-item[0], item[1]))
    score, agent_id, reasons = eligible[0]
    return {
        "agent_id": agent_id,
        "name": AGENT_PROFILES[agent_id]["name"],
        "role": AGENT_PROFILES[agent_id]["role"],
        "score": score,
        "reason": " ".join(reasons)[:360],
        "trigger_count": len(reasons),
        "bounded": True,
    }
