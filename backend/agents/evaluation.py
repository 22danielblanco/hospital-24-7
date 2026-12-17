from __future__ import annotations

"""Deterministic quality checks for agent mission outputs.

This is a checklist score, not a calibrated probability or an LLM self-rating.
"""

from statistics import mean
from typing import Any


def _source_ids(turns: list[dict[str, Any]], review: dict[str, Any]) -> list[str]:
    sources: list[str] = []
    for turn in turns:
        for source in turn.get("protocol_sources", []) or []:
            value = str(source.get("chunk_id") or source.get("source_ref") or "")
            if value:
                sources.append(value)
        for source in turn.get("memory_sources", []) or []:
            value = str(source.get("memory_id") or source.get("source_ref") or "")
            if value:
                sources.append(value)
        second = turn.get("second_round_response") or {}
        for source in second.get("memory_sources", []) or []:
            value = str(source.get("memory_id") or source.get("source_ref") or "")
            if value:
                sources.append(value)
    for field, key in (("protocol_sources", "chunk_id"), ("memory_sources", "memory_id")):
        for source in review.get(field, []) or []:
            value = str(source.get(key) or source.get("source_ref") or "")
            if value:
                sources.append(value)
    return list(dict.fromkeys(sources))


def evaluate_mission(result: dict[str, Any]) -> dict[str, Any]:
    turns = result.get("turns", []) if isinstance(result.get("turns"), list) else []
    review = result.get("review", {}) if isinstance(result.get("review"), dict) else {}
    synthesis = result.get("synthesis", {}) if isinstance(result.get("synthesis"), dict) else {}

    distinct_agents = {str(turn.get("agent_id")) for turn in turns[:2]}
    two_specialists = len(turns) >= 2 and len(distinct_agents) == 2
    checks: list[dict[str, Any]] = []

    def add(check_id: str, label: str, status: str, points: int, maximum: int, detail: str) -> None:
        checks.append({"id": check_id, "label": label, "status": status,
                       "points": points, "max_points": maximum, "detail": detail})

    add("specialists", "Dos especialistas distintos",
        "pass" if two_specialists else "warning", 15 if two_specialists else 0, 15,
        "Se han registrado dos posiciones especializadas." if two_specialists else
        "No constan dos posiciones de agentes distintas.")

    successful_tool_turns = 0
    specialist_turns = []
    seen_specialists: set[str] = set()
    for turn in turns:
        agent_id = str(turn.get("agent_id") or "")
        if agent_id and agent_id not in seen_specialists:
            seen_specialists.add(agent_id)
            specialist_turns.append(turn)
        if len(specialist_turns) >= 3:
            break
    for turn in specialist_turns:
        calls = turn.get("tool_calls", []) if isinstance(turn.get("tool_calls"), list) else []
        if any(isinstance(call, dict) and not call.get("error") and call.get("output") is not None
               for call in calls):
            successful_tool_turns += 1
    evidence_points = 20 if successful_tool_turns >= 2 else 10 if successful_tool_turns == 1 else 0
    add("evidence", "Consulta de evidencias",
        "pass" if evidence_points == 20 else "warning", evidence_points, 20,
        f"{successful_tool_turns}/{len(specialist_turns)} especialistas realizaron consultas con salida válida.")

    has_recommendation = bool(str(synthesis.get("recommendation") or "").strip())
    add("recommendation", "Recomendación de Dirección",
        "pass" if has_recommendation else "warning", 15 if has_recommendation else 0, 15,
        "La síntesis contiene una recomendación." if has_recommendation else
        "La síntesis no contiene una recomendación explícita.")

    valid_review = review.get("decision") in {"concur", "challenge"}
    add("independent_review", "Revisión independiente",
        "pass" if valid_review else "warning", 15 if valid_review else 0, 15,
        f"Decisión registrada: {review.get('decision') or 'ausente'}.")

    decision = review.get("decision")
    requires_human = bool(review.get("requires_human_review"))
    safe_gate = (decision == "challenge" and requires_human) or (decision == "concur" and not requires_human)
    add("human_gate", "Coherencia de escalado humano",
        "pass" if safe_gate else "warning", 15 if safe_gate else 0, 15,
        "El escalado humano es coherente con el dictamen." if safe_gate else
        "La decisión y el requisito de revisión humana no son coherentes.")

    sources = _source_ids(turns, review)
    if sources:
        searchable_text = " ".join(
            str(turn.get(key) or "")
            for turn in turns
            for key in ("assessment", "recommendation", "question_for_peer")
        )
        searchable_text += " " + " ".join(
            str(turn.get("second_round_response", {}).get(key) or "")
            for turn in turns for key in ("assessment", "recommendation")
        )
        linked_ids = {
            str(source_id)
            for item in [*turns, review]
            for source_id in (item.get("source_citations") or [])
        }
        cited = sum(1 for source_id in sources if source_id in linked_ids or source_id in searchable_text)
        citation_rate = round(cited / len(sources), 2)
        citation_points = round(20 * citation_rate)
        add("citations", "Trazabilidad de fuentes RAG",
            "pass" if citation_rate >= 0.5 else "warning", citation_points, 20,
            f"{cited}/{len(sources)} fuentes recuperadas están enlazadas al turno o citadas en el razonamiento.")
    else:
        citation_rate = None
        add("citations", "Trazabilidad de fuentes RAG", "na", 10, 20,
            "No se recuperaron fuentes aplicables; no se penaliza como cita omitida.")

    score = sum(item["points"] for item in checks)
    return {
        "score": score,
        "label": "Consistente" if score >= 80 else "Requiere revisión",
        "checks": checks,
        "source_citation_rate": citation_rate,
        "rounds": int(review.get("rounds", 1) or 1),
        "second_round_used": int(review.get("rounds", 1) or 1) > 1,
        "consultation_used": bool(review.get("specialist_referral")),
        "consultant_agent": (review.get("specialist_referral") or {}).get("agent_id"),
        "disclaimer": "Lista de comprobación determinista; no es una probabilidad ni una validación clínica.",
    }


def summarize_evaluations(missions: list[dict[str, Any]]) -> dict[str, Any]:
    evaluations = [
        mission.get("result", {}).get("evaluation")
        for mission in missions
        if isinstance(mission.get("result"), dict)
        and isinstance(mission.get("result", {}).get("evaluation"), dict)
    ]
    if not evaluations:
        return {"mission_count": 0, "average_score": None, "second_round_rate": None,
                "citation_rate": None, "check_pass_rates": []}
    rates = []
    check_names = {}
    for evaluation in evaluations:
        for check in evaluation.get("checks", []):
            item = check_names.setdefault(check["id"], {"label": check["label"], "seen": 0, "passed": 0})
            if check.get("status") != "na":
                item["seen"] += 1
                item["passed"] += int(check.get("status") == "pass")
    citation_values = [e["source_citation_rate"] for e in evaluations
                       if isinstance(e.get("source_citation_rate"), (int, float))]
    return {
        "mission_count": len(evaluations),
        "average_score": round(mean(float(e.get("score", 0)) for e in evaluations), 1),
        "second_round_rate": round(sum(bool(e.get("second_round_used")) for e in evaluations) / len(evaluations), 2),
        "citation_rate": round(mean(citation_values), 2) if citation_values else None,
        "check_pass_rates": [
            {"id": key, "label": value["label"],
             "rate": round(value["passed"] / value["seen"], 2) if value["seen"] else None,
             "seen": value["seen"]}
            for key, value in sorted(check_names.items())
        ],
        "disclaimer": "Métricas de control determinista sobre misiones registradas; no son métricas clínicas.",
    }
