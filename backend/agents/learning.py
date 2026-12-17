from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


OUTCOMES = {"completed", "failed", "cancelled", "approved", "rejected"}
POSITIVE_OUTCOMES = {"completed", "approved"}
NEGATIVE_OUTCOMES = {"failed", "rejected"}
NEUTRAL_OUTCOMES = {"cancelled"}

DOMAIN_LABELS = {
    "operations": "Operaciones",
    "interop": "HL7 / FHIR",
    "pharmacy": "Farmacia",
    "quality": "Calidad",
    "continuity": "Continuidad",
}


def record_outcome(
    memory: dict[str, Any] | None,
    *,
    event_id: str,
    agent_id: str,
    event_type: str,
    outcome: str,
    domain: str,
    title: str,
    summary: str,
    workflow_id: str | None = None,
    created_at: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any] | None, bool]:
    """Append one idempotent, compact outcome to an agent's persistent memory."""
    if outcome not in OUTCOMES:
        raise ValueError(f"Resultado de aprendizaje no válido: {outcome}")
    updated = dict(memory or {})
    recent = list(updated.get("recent_outcomes") or [])
    if any(item.get("event_id") == event_id for item in recent if isinstance(item, dict)):
        return updated, None, False

    stamp = created_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    event = {
        "event_id": str(event_id)[:140],
        "agent_id": str(agent_id)[:40],
        "event_type": str(event_type)[:50],
        "outcome": outcome,
        "domain": domain if domain in DOMAIN_LABELS else "operations",
        "title": str(title or "Resultado de trabajo")[:180],
        "summary": str(summary or "")[:240],
        "workflow_id": str(workflow_id or "")[:100] or None,
        "created_at": stamp,
    }

    stats = dict(updated.get("outcome_stats") or {})
    stats[outcome] = int(stats.get(outcome, 0) or 0) + 1
    updated["outcome_stats"] = stats

    by_domain = dict(updated.get("experience_by_domain") or {})
    domain_stats = dict(by_domain.get(event["domain"]) or {})
    domain_stats[outcome] = int(domain_stats.get(outcome, 0) or 0) + 1
    domain_stats["last_seen"] = stamp
    by_domain[event["domain"]] = domain_stats
    updated["experience_by_domain"] = by_domain

    recent.append(event)
    updated["recent_outcomes"] = recent[-24:]

    history = list(updated.get("recent_tasks") or [])
    memory_type = f"outcome_{event_type}_{outcome}"[:80]
    memory_summary = f"Resultado {outcome}. {event['summary']}"[:240]
    history.append({
        "task_type": memory_type,
        "task": f"{event['title']} · {DOMAIN_LABELS[event['domain']]}",
        "summary": memory_summary,
        "workflow_id": event["workflow_id"],
        "created_at": stamp,
    })
    updated["recent_tasks"] = history[-12:]
    updated["last_topic"] = event["domain"]
    updated["last_task"] = event["title"]
    updated["last_summary"] = memory_summary
    return updated, event, True


def build_learning_profiles(
    memories: list[dict[str, Any]],
    agent_profiles: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Summarise observed experience without inventing a competence score."""
    memory_by_agent = {
        str(item.get("agent_id")): item.get("memory", {})
        for item in memories or []
        if isinstance(item, dict) and isinstance(item.get("memory"), dict)
    }
    result: list[dict[str, Any]] = []
    for agent_id, profile in agent_profiles.items():
        memory = memory_by_agent.get(agent_id, {})
        stats = memory.get("outcome_stats", {}) if isinstance(memory, dict) else {}
        stats = {key: int(stats.get(key, 0) or 0) for key in OUTCOMES}
        domains = memory.get("experience_by_domain", {}) if isinstance(memory, dict) else {}
        domain_rows = []
        for domain, values in (domains or {}).items():
            if not isinstance(values, dict):
                continue
            domain_counts = {key: int(values.get(key, 0) or 0) for key in OUTCOMES}
            count = sum(domain_counts.values())
            if count:
                domain_rows.append({
                    "domain": domain,
                    "label": DOMAIN_LABELS.get(domain, domain),
                    "count": count,
                    **domain_counts,
                })
        domain_rows.sort(key=lambda item: (item["count"], item["label"]), reverse=True)
        total = sum(stats.values())
        if total == 0:
            level = "Sin historial"
        elif total < 3:
            level = "Muestra inicial"
        elif total < 6:
            level = "Experiencia creciente"
        else:
            level = "Historial recurrente"
        result.append({
            "agent_id": agent_id,
            "name": profile.get("name", agent_id),
            "role": profile.get("role", ""),
            "department": profile.get("department", ""),
            "total_outcomes": total,
            "experience_level": level,
            "outcomes": stats,
            "domains": domain_rows[:4],
            "recent_outcomes": list(memory.get("recent_outcomes") or [])[-3:][::-1],
        })
    result.sort(key=lambda item: (item["total_outcomes"], item["name"]), reverse=True)
    return result
