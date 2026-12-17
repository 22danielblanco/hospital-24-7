from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from typing import Any, Callable, TypedDict

from .graph import AGENT_PROFILES, AgentRuntime, LANGGRAPH_AVAILABLE
from .knowledge import ProtocolKnowledgeBase
from .routing import SPECIALISTS, select_specialist_referral

try:
    from langchain_core.tools import StructuredTool
except Exception:
    StructuredTool = None

try:
    from langgraph.graph import StateGraph, START, END
except Exception:
    StateGraph = START = END = None


AGENT_CAPABILITIES: dict[str, dict[str, Any]] = {
    "supervisor": {"focus": "Coordinación y resolución", "capabilities": ["priorizar", "asignar", "sintetizar", "escalar"], "tools": ["inspect_department_load", "inspect_active_incidents", "inspect_interoperability"]},
    "admissions": {"focus": "Flujo administrativo", "capabilities": ["identidad", "admisión", "camas", "agenda"], "tools": ["inspect_department_load", "inspect_active_incidents"]},
    "doctor": {"focus": "Revisión del episodio sintético", "capabilities": ["revisar contexto", "órdenes", "continuidad del episodio"], "tools": ["inspect_department_load", "inspect_fhir_consistency"]},
    "nurse": {"focus": "Operaciones de enfermería", "capabilities": ["capacidad", "muestras", "traslados", "tareas"], "tools": ["inspect_department_load", "inspect_active_incidents"]},
    "lab": {"focus": "Laboratorio e integración", "capabilities": ["solicitudes", "muestras", "resultados", "tiempos"], "tools": ["inspect_interoperability", "validate_latest_hl7"]},
    "pharmacy": {"focus": "Inventario y dispensación sintéticos", "capabilities": ["existencias", "reservas", "backorders", "dispensación"], "tools": ["inspect_pharmacy_stock", "inspect_department_load"]},
    "interop": {"focus": "Interoperabilidad HL7/FHIR", "capabilities": ["validar HL7", "correlacionar", "mapping", "recursos FHIR"], "tools": ["inspect_interoperability", "validate_latest_hl7", "inspect_fhir_consistency"]},
    "auditor": {"focus": "Revisión independiente", "capabilities": ["contrastar", "detectar riesgos", "trazabilidad", "control de calidad"], "tools": ["inspect_active_incidents", "inspect_interoperability", "inspect_fhir_consistency"]},
    "it": {"focus": "Continuidad tecnológica local", "capabilities": ["runtime", "disponibilidad", "continuidad", "diagnóstico técnico"], "tools": ["inspect_runtime_health", "inspect_department_load"]},
}

AGENT_TOOL_PERMISSIONS: dict[str, set[str]] = {
    "supervisor": {"search_protocols", "inspect_department_load", "inspect_active_incidents", "inspect_interoperability", "inspect_runtime_health"},
    "admissions": {"search_protocols", "inspect_department_load", "inspect_active_incidents"},
    "doctor": {"search_protocols", "inspect_department_load", "inspect_fhir_consistency"},
    "nurse": {"search_protocols", "inspect_department_load", "inspect_active_incidents"},
    "lab": {"search_protocols", "inspect_interoperability", "validate_latest_hl7"},
    "pharmacy": {"search_protocols", "inspect_pharmacy_stock", "inspect_department_load"},
    "interop": {"search_protocols", "inspect_interoperability", "validate_latest_hl7", "inspect_fhir_consistency"},
    "auditor": {"search_protocols", "inspect_active_incidents", "inspect_interoperability", "inspect_fhir_consistency"},
    "it": {"search_protocols", "inspect_runtime_health", "inspect_department_load"},
}

# RAG is deliberately first: each agent gets at most one short protocol retrieval
# plus one live-state tool, keeping the prompt small for 1-2B local models.
AGENT_CAPABILITIES["welcome"] = {'focus': 'Revisa la llegada y solicita una plaza', 'capabilities': ['Revisa la llegada y solicita una plaza'], 'tools': ['inspect_department_load', 'search_protocols']}
AGENT_TOOL_PERMISSIONS["welcome"] = set(AGENT_CAPABILITIES["welcome"]["tools"])
AGENT_CAPABILITIES["capacity"] = {'focus': 'Busca una cama libre y avisa de saturación', 'capabilities': ['Busca una cama libre y avisa de saturación'], 'tools': ['inspect_department_load', 'search_protocols']}
AGENT_TOOL_PERMISSIONS["capacity"] = set(AGENT_CAPABILITIES["capacity"]["tools"])
AGENT_CAPABILITIES["porter"] = {'focus': 'Entrega las muestras al laboratorio', 'capabilities': ['Entrega las muestras al laboratorio'], 'tools': ['inspect_active_incidents', 'search_protocols']}
AGENT_TOOL_PERMISSIONS["porter"] = set(AGENT_CAPABILITIES["porter"]["tools"])
AGENT_CAPABILITIES["records"] = {'focus': 'Prepara la solicitud de cierre para Dirección', 'capabilities': ['Prepara la solicitud de cierre para Dirección'], 'tools': ['inspect_interoperability', 'search_protocols']}
AGENT_TOOL_PERMISSIONS["records"] = set(AGENT_CAPABILITIES["records"]["tools"])

from ..services import SPECIALISTS as CLINICAL_UNITS
for key, (_,role,task) in CLINICAL_UNITS.items():
    AGENT_CAPABILITIES[key]=dict(focus=role,capabilities=[task],tools=['inspect_department_load','search_protocols'])
    AGENT_TOOL_PERMISSIONS[key]=set(AGENT_CAPABILITIES[key]['tools'])

DOMAIN_TOOL_PREFERENCES = {
    "operations": ["search_protocols", "inspect_department_load", "inspect_active_incidents"],
    "interop": ["search_protocols", "inspect_interoperability", "validate_latest_hl7", "inspect_fhir_consistency"],
    "pharmacy": ["search_protocols", "inspect_pharmacy_stock", "inspect_department_load"],
    "quality": ["search_protocols", "inspect_active_incidents", "inspect_interoperability", "inspect_fhir_consistency"],
    "continuity": ["search_protocols", "inspect_runtime_health", "inspect_department_load"],
}

TOOL_DESCRIPTIONS = {
    "search_protocols": "RAG local de solo lectura: recupera hasta dos referencias técnicas o playbooks aplicables y hasta dos experiencias propias breves.",
    "inspect_department_load": "Consulta de solo lectura de la carga de trabajo, tareas y camas.",
    "inspect_interoperability": "Consulta de solo lectura de mensajes HL7, ACK y recursos FHIR.",
    "inspect_pharmacy_stock": "Consulta de solo lectura de existencias y reservas sintéticas.",
    "inspect_active_incidents": "Consulta de solo lectura de incidencias abiertas y su severidad.",
    "validate_latest_hl7": "Valida estructuralmente el último mensaje HL7 disponible en el contexto.",
    "inspect_fhir_consistency": "Revisa referencias y distribución de recursos FHIR en el snapshot local.",
    "inspect_runtime_health": "Consulta estado de Ollama, LangGraph y MLLP en el entorno local.",
}


def _json_context(context_json: str) -> dict[str, Any]:
    try:
        value = json.loads(context_json)
        return value if isinstance(value, dict) else {}
    except (TypeError, json.JSONDecodeError):
        return {}


def _tool_department_load(context_json: str) -> str:
    context = _json_context(context_json)
    tasks = context.get("tasks", []) if isinstance(context.get("tasks"), list) else []
    departments: dict[str, dict[str, int]] = {}
    for task in tasks:
        department = str(task.get("department") or "Sin departamento")
        status = str(task.get("status") or "unknown")
        bucket = departments.setdefault(department, {"queued": 0, "in_progress": 0, "completed": 0, "failed": 0})
        if status in bucket:
            bucket[status] += 1
    beds = context.get("beds", []) if isinstance(context.get("beds"), list) else []
    bed_status: dict[str, int] = {}
    for bed in beds:
        status = str(bed.get("status") or "unknown")
        bed_status[status] = bed_status.get(status, 0) + 1
    return json.dumps({"tool": "inspect_department_load", "tasks_total": len(tasks),
                       "departments": departments, "bed_status": bed_status}, ensure_ascii=False)


def _tool_interoperability(context_json: str) -> str:
    context = _json_context(context_json)
    messages = context.get("messages", []) if isinstance(context.get("messages"), list) else []
    resources = context.get("resources", []) if isinstance(context.get("resources"), list) else []
    by_type: dict[str, int] = {}
    for message in messages:
        message_type = str(message.get("message_type") or "unknown")
        by_type[message_type] = by_type.get(message_type, 0) + 1
    resource_types: dict[str, int] = {}
    for resource in resources:
        resource_type = str(resource.get("resourceType") or "unknown")
        resource_types[resource_type] = resource_types.get(resource_type, 0) + 1
    return json.dumps({"tool": "inspect_interoperability", "hl7_messages": len(messages),
                       "hl7_by_type": by_type,
                       "ack_accepted": sum(1 for m in messages if m.get("status") == "accepted"),
                       "ack_rejected": sum(1 for m in messages if m.get("status") == "rejected"),
                       "fhir_resources": len(resources), "fhir_by_type": resource_types,
                       "mllp": context.get("mllp", {})}, ensure_ascii=False)


def _tool_pharmacy(context_json: str) -> str:
    context = _json_context(context_json)
    items = context.get("pharmacy_inventory", []) if isinstance(context.get("pharmacy_inventory"), list) else []
    reservations = context.get("pharmacy_reservations", []) if isinstance(context.get("pharmacy_reservations"), list) else []
    return json.dumps({"tool": "inspect_pharmacy_stock", "items": [
        {"item_id": i.get("item_id"), "available": i.get("available"),
         "reserved": i.get("reserved"), "low_stock": i.get("low_stock")}
        for i in items],
        "active_reservations": sum(1 for r in reservations if r.get("status") == "reserved"),
        "low_stock_items": [i.get("item_id") for i in items if i.get("low_stock")]}, ensure_ascii=False)


def _tool_incidents(context_json: str) -> str:
    context = _json_context(context_json)
    incidents = context.get("incidents", []) if isinstance(context.get("incidents"), list) else []
    active = [i for i in incidents if i.get("status") in {"open", "investigating", "waiting_approval", "error"}]
    return json.dumps({"tool": "inspect_active_incidents", "active_count": len(active),
                       "critical_count": sum(1 for i in active if i.get("severity") == "critical"),
                       "incidents": [{"type": i.get("incident_type"), "severity": i.get("severity"),
                                      "status": i.get("status"), "title": i.get("title")}
                                     for i in active[:12]]}, ensure_ascii=False)


def _tool_validate_hl7(context_json: str) -> str:
    context = _json_context(context_json)
    messages = context.get("messages", []) if isinstance(context.get("messages"), list) else []
    latest = next((item for item in reversed(messages) if item.get("raw")), None)
    if not latest:
        return json.dumps({"tool": "validate_latest_hl7", "available": False,
                           "message": "No hay mensaje HL7 disponible para validar."}, ensure_ascii=False)
    from ..interop.hl7 import validate_message
    validation = validate_message(str(latest.get("raw", "")))
    return json.dumps({"tool": "validate_latest_hl7", "available": True,
                       "message_type": latest.get("message_type"), "control_id": latest.get("control_id"),
                       "validation": validation}, ensure_ascii=False)


def _tool_fhir_consistency(context_json: str) -> str:
    context = _json_context(context_json)
    resources = context.get("resources", []) if isinstance(context.get("resources"), list) else []
    known = {f"{r.get('resourceType')}/{r.get('id')}" for r in resources if r.get("resourceType") and r.get("id")}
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
    for item in resources:
        walk(item.get("resource", item))
    unresolved = sorted({ref for ref in references if ref not in known and not ref.startswith("urn:")})
    return json.dumps({"tool": "inspect_fhir_consistency", "resources": len(resources),
                       "references_checked": len(references), "unresolved_local_references": unresolved[:20]}, ensure_ascii=False)


def _tool_runtime(context_json: str) -> str:
    context = _json_context(context_json)
    return json.dumps({"tool": "inspect_runtime_health", "runtime": context.get("runtime", {}),
                       "mllp": context.get("mllp", {})}, ensure_ascii=False)


_TOOL_FUNCTIONS: dict[str, Callable[[str], str]] = {
    "inspect_department_load": _tool_department_load,
    "inspect_interoperability": _tool_interoperability,
    "inspect_pharmacy_stock": _tool_pharmacy,
    "inspect_active_incidents": _tool_incidents,
    "validate_latest_hl7": _tool_validate_hl7,
    "inspect_fhir_consistency": _tool_fhir_consistency,
    "inspect_runtime_health": _tool_runtime,
}


class AgentToolbox:
    """Read-only, role-scoped tools plus a tiny embedded operational RAG index."""
    def __init__(self, knowledge_base: ProtocolKnowledgeBase | None = None) -> None:
        self.knowledge_base = knowledge_base or ProtocolKnowledgeBase()
        self.tools: dict[str, Any] = {}
        for name, function in _TOOL_FUNCTIONS.items():
            if StructuredTool is not None:
                try:
                    self.tools[name] = StructuredTool.from_function(
                        func=function, name=name, description=TOOL_DESCRIPTIONS[name])
                    continue
                except Exception:
                    pass
            self.tools[name] = function
        if StructuredTool is not None:
            try:
                self.tools["search_protocols"] = StructuredTool.from_function(
                    func=self._search_protocols,
                    name="search_protocols",
                    description=TOOL_DESCRIPTIONS["search_protocols"],
                )
            except Exception:
                self.tools["search_protocols"] = self._search_protocols
        else:
            self.tools["search_protocols"] = self._search_protocols

    def _search_protocols(self, context_json: str) -> str:
        context = _json_context(context_json)
        agent_id = str(context.get("agent_id") or "")
        domain = str(context.get("domain") or "")
        query = str(context.get("objective") or context.get("query") or "")[:500]
        results = self.knowledge_base.search(query, agent_id=agent_id, domain=domain, limit=2)
        memories = self.knowledge_base.search_agent_memory(query, agent_id=agent_id, limit=2)
        return json.dumps({
            "tool": "search_protocols",
            "retrieval": self.knowledge_base.stats().get("retrieval"),
            "query": query[:160],
            "results": results,
            "memory_results": memories,
            "note": "Los resultados distinguen referencias técnicas externas, playbooks sintéticos y documentos aportados no verificados. No sustituyen protocolos clínicos locales aprobados.",
        }, ensure_ascii=False)

    def allowed_for(self, agent_id: str, domain: str) -> list[str]:
        allowed = AGENT_TOOL_PERMISSIONS.get(agent_id, set())
        preferred = DOMAIN_TOOL_PREFERENCES.get(domain, DOMAIN_TOOL_PREFERENCES["operations"])
        role_tools = AGENT_CAPABILITIES.get(agent_id, {}).get("tools", [])
        ordered = ["search_protocols", *role_tools, *preferred]
        selected = []
        for name in ordered:
            if name in allowed and name in self.tools and name not in selected:
                selected.append(name)
            if len(selected) == 2:
                break
        return selected

    def execute(self, agent_id: str, tool_name: str, context: dict[str, Any]) -> dict[str, Any]:
        if tool_name not in AGENT_TOOL_PERMISSIONS.get(agent_id, set()):
            raise PermissionError(f"El agente {agent_id} no tiene permiso para usar {tool_name}.")
        if tool_name not in self.tools:
            raise KeyError(f"Herramienta no disponible: {tool_name}.")
        payload = json.dumps(context, ensure_ascii=False, default=str)[:24000]
        if StructuredTool is not None and hasattr(self.tools[tool_name], "invoke"):
            output = self.tools[tool_name].invoke({"context_json": payload})
        else:
            output = self.tools[tool_name](payload)
        try:
            parsed = json.loads(output) if isinstance(output, str) else output
        except json.JSONDecodeError:
            parsed = {"output": str(output)[:1000]}
        return {"tool": tool_name, "description": TOOL_DESCRIPTIONS[tool_name], "output": parsed}

    def catalog(self) -> dict[str, Any]:
        return {name: {"description": TOOL_DESCRIPTIONS[name]}
                for name in [*_TOOL_FUNCTIONS.keys(), "search_protocols"]}


class CouncilState(TypedDict, total=False):
    mission_id: str
    title: str
    objective: str
    domain: str
    participants: list[str]
    context: dict[str, Any]
    turns: list[dict[str, Any]]
    review: dict[str, Any]
    synthesis: dict[str, Any]
    trace: list[dict[str, Any]]
    mode: str
    graph_backend: str
    collaboration: dict[str, Any]
    shared_context: list[dict[str, Any]]
    dialogue: dict[str, Any]


class AgentCouncilGraph:
    """A bounded, explainable council: two specialists -> optional referral -> independent critic -> director synthesis."""
    def __init__(self, runtime: AgentRuntime, knowledge_base: ProtocolKnowledgeBase | None = None):
        self.runtime = runtime
        self.toolbox = AgentToolbox(knowledge_base=knowledge_base)
        self._thread_context = threading.local()
        self.graph = self._compile() if LANGGRAPH_AVAILABLE and StateGraph is not None else None

    def _notify(self, event: dict[str, Any]) -> None:
        callback = getattr(self._thread_context, "callback", None)
        if callback:
            try:
                callback(event)
            except Exception:
                pass

    @staticmethod
    def _retrieve_relevant_memory(memory: dict[str, Any], objective: str) -> dict[str, Any]:
        """Tiny lexical episodic-memory retrieval; avoids embedding models and extra RAM."""
        tokens = {token for token in re.findall(r"[a-záéíóúñ0-9]{4,}", objective.lower())}
        history = memory.get("recent_tasks", []) if isinstance(memory.get("recent_tasks"), list) else []
        ranked = []
        for item in history:
            text = " ".join(str(item.get(key, "")) for key in ("task_type", "task", "summary")).lower()
            overlap = len(tokens.intersection(re.findall(r"[a-záéíóúñ0-9]{4,}", text)))
            if overlap:
                ranked.append((overlap, item))
        ranked.sort(key=lambda pair: pair[0], reverse=True)
        relevant = [{"task": str(item.get("task", ""))[:120],
                     "summary": str(item.get("summary", ""))[:180]}
                    for _, item in ranked[:2]]
        return {"tasks_completed": int(memory.get("tasks_completed", 0) or 0),
                "last_topic": memory.get("last_topic"),
                "last_summary": str(memory.get("last_summary", ""))[:220],
                "relevant_experience": relevant}

    @staticmethod
    def _retrieve_cross_department_context(agent_memories: dict[str, Any], objective: str,
                                           current_agent: str, limit: int = 3) -> list[dict[str, Any]]:
        """Retrieve a few relevant, explicitly attributed memories from other departments."""
        tokens = {token for token in re.findall(r"[a-záéíóúñ0-9]{4,}", objective.lower())}
        ranked: list[tuple[int, str, dict[str, Any]]] = []
        for source_agent, memory in (agent_memories or {}).items():
            if source_agent == current_agent or source_agent not in AGENT_PROFILES or not isinstance(memory, dict):
                continue
            profile = AGENT_PROFILES[source_agent]
            current_department = AGENT_PROFILES.get(current_agent, {}).get("department")
            if profile.get("department") == current_department:
                continue
            history = memory.get("recent_tasks", []) if isinstance(memory.get("recent_tasks"), list) else []
            recent_history = history[-8:]
            for recency_index, item in enumerate(recent_history):
                if not isinstance(item, dict):
                    continue
                task = str(item.get("task") or item.get("task_type") or "")[:140]
                summary = str(item.get("summary") or "")[:220]
                text = f"{task} {summary}".lower()
                overlap = len(tokens.intersection(re.findall(r"[a-záéíóúñ0-9]{4,}", text)))
                if overlap:
                    ranked.append((overlap, recency_index, source_agent, {
                        "source_type": "department_memory",
                        "source_agent_id": source_agent,
                        "department": profile.get("department", "Otro departamento"),
                        "source_ref": str(item.get("workflow_id") or item.get("task_type") or "historical_memory")[:80],
                        "note": f"{task}: {summary}"[:300],
                        "historical": True,
                    }))
        ranked.sort(key=lambda entry: (entry[0], entry[1], entry[2]), reverse=True)
        return [entry[3] for entry in ranked[:max(0, min(limit, 5))]]

    @staticmethod
    def _merge_shared_context(existing: list[dict[str, Any]], incoming: list[dict[str, Any]],
                              limit: int = 8) -> list[dict[str, Any]]:
        merged: list[dict[str, Any]] = []
        seen: set[tuple[str, str, str]] = set()
        for item in [*(existing or []), *(incoming or [])]:
            if not isinstance(item, dict):
                continue
            key = (str(item.get("source_agent_id") or ""),
                   str(item.get("source_ref") or ""),
                   str(item.get("note") or "")[:120])
            if key in seen:
                continue
            seen.add(key)
            merged.append(item)
        return merged[-limit:]

    def _turn(self, state: CouncilState, index: int) -> dict[str, Any]:
        agent_id = state["participants"][index]
        context = dict(state.get("context", {}))
        context.update({"objective": state.get("objective", ""),
                        "domain": state.get("domain", "operations"),
                        "agent_id": agent_id})
        self._notify({"stage": "agent_started", "agent_id": agent_id,
                      "summary": f"{AGENT_PROFILES[agent_id]['name']} consulta sus herramientas autorizadas."})
        tool_calls = []
        for tool_name in self.toolbox.allowed_for(agent_id, state.get("domain", "operations")):
            try:
                tool_calls.append(self.toolbox.execute(agent_id, tool_name, context))
            except Exception as exc:
                tool_calls.append({"tool": tool_name, "error": str(exc)[:180]})
        memories = context.get("agent_memories", {})
        memory = memories.get(agent_id, {}) if isinstance(memories, dict) else {}
        memory = self._retrieve_relevant_memory(memory, state.get("objective", ""))
        shared_context = self._merge_shared_context(
            list(state.get("shared_context", [])),
            self._retrieve_cross_department_context(
                memories if isinstance(memories, dict) else {},
                state.get("objective", ""), agent_id, limit=3),
        )
        memory_sources = [
            source for call in tool_calls if call.get("tool") == "search_protocols"
            for source in (call.get("output") or {}).get("memory_results", [])
        ][:2]
        if memory_sources:
            memory["relevant_experience"] = memory_sources
        previous_turns = state.get("turns", [])
        decision = self.runtime.deliberate(
            agent_id=agent_id, objective=state.get("objective", ""),
            domain=state.get("domain", "operations"), evidence=tool_calls,
            previous_turns=previous_turns, memory=memory,
            shared_context=shared_context)
        protocol_sources = []
        for call in tool_calls:
            if call.get("tool") == "search_protocols":
                output = call.get("output") or {}
                protocol_sources.extend(output.get("results", []) if isinstance(output, dict) else [])
        for historical_entry in shared_context:
            if historical_entry.get("source_type") == "department_memory":
                self._notify({"stage": "shared_context", "agent_id": agent_id,
                              "summary": str(historical_entry.get("note") or "")[:360],
                              "shared_context_entry": historical_entry})
        shared_note = (f"Valoración: {str(decision.get('assessment') or '')[:180]} "
                       f"Recomendación: {str(decision.get('recommendation') or '')[:150]} "
                       f"Riesgos: {'; '.join((decision.get('risks') or [])[:2])[:100]}").strip()[:420]
        shared_entry = {
            "source_type": "mission_specialist_note",
            "source_agent_id": agent_id,
            "department": AGENT_PROFILES[agent_id]["department"],
            "source_ref": str(state.get("mission_id") or "mission"),
            "note": shared_note,
            "evidence_refs": list(decision.get("evidence") or [])[:3],
            "historical": False,
        }
        turn = {"agent_id": agent_id, "name": AGENT_PROFILES[agent_id]["name"],
                "role": AGENT_PROFILES[agent_id]["role"], **decision,
                "shared_note": shared_note,
                "shared_context_refs": [str(item.get("source_ref") or "") for item in shared_context[-4:]],
                "tool_calls": tool_calls, "protocol_sources": protocol_sources[:2],
                "memory_sources": memory_sources[:2],
                "source_citations": list(dict.fromkeys(
                    [str(item.get("chunk_id") or item.get("source_ref")) for item in protocol_sources if item.get("chunk_id") or item.get("source_ref")] +
                    [str(item.get("memory_id") or item.get("source_ref")) for item in memory_sources if item.get("memory_id") or item.get("source_ref")]
                ))[:4],
                "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        turns = list(previous_turns) + [turn]
        if previous_turns:
            peer = previous_turns[-1]
            peer_question = str(peer.get("question_for_peer") or "").strip()
            if peer_question:
                self._notify({"stage": "peer_message", "agent_id": agent_id,
                              "summary": f"Responde a {AGENT_PROFILES.get(peer.get('agent_id'), {}).get('name', peer.get('agent_id'))}: {str(decision.get('peer_response') or decision.get('assessment') or '')[:260]}"})
        trace = list(state.get("trace", [])) + [{"stage": "deliberation", "agent_id": agent_id,
                                                  "summary": decision.get("assessment", ""),
                                                  "tool_count": len(tool_calls)}]
        self._notify({"stage": "deliberation", "agent_id": agent_id,
                      "summary": decision.get("assessment", "")})
        self._notify({"stage": "shared_context", "agent_id": agent_id,
                      "summary": shared_note, "shared_context_entry": shared_entry})
        return {"turns": turns, "trace": trace,
                "shared_context": self._merge_shared_context(shared_context, [shared_entry])}

    def _dialogue(self, state: CouncilState) -> dict[str, Any]:
        """Allow at most two additional peer replies; repeated questions terminate the exchange."""
        turns = list(state.get("turns", []))
        participants = list(state.get("participants", []))
        shared_context = list(state.get("shared_context", []))
        trace = list(state.get("trace", []))
        max_follow_ups = 2
        asked: set[str] = set()
        for turn in turns[:-1]:
            question = re.sub(r"\W+", " ", str(turn.get("question_for_peer") or "").lower()).strip()
            if question:
                asked.add(question)
        follow_up_turns = 0
        stop_reason = "sin_pregunta_adicional"
        while follow_up_turns < max_follow_ups and turns:
            last = turns[-1]
            question = str(last.get("question_for_peer") or "").strip()
            normalized = re.sub(r"\W+", " ", question.lower()).strip()
            if not normalized:
                stop_reason = "sin_pregunta_adicional"
                break
            if normalized in asked:
                stop_reason = "pregunta_repetida"
                break
            asked.add(normalized)
            source_agent = str(last.get("agent_id") or "")
            target_agent = participants[1] if source_agent == participants[0] else participants[0]
            if target_agent not in participants:
                stop_reason = "destinatario_no_disponible"
                break
            target_index = participants.index(target_agent)
            dialogue_state = dict(state)
            dialogue_state["turns"] = turns
            dialogue_state["shared_context"] = shared_context
            self._notify({"stage": "dialogue_round", "agent_id": target_agent,
                          "summary": f"{AGENT_PROFILES[target_agent]['name']} responde a {AGENT_PROFILES[source_agent]['name']}: {question[:180]}"})
            update = self._turn(dialogue_state, target_index)
            turns = list(update.get("turns", turns))
            shared_context = list(update.get("shared_context", shared_context))
            turns[-1]["dialogue_round"] = follow_up_turns + 1
            turns[-1]["reply_to_agent"] = source_agent
            trace.extend(update.get("trace", [])[-1:])
            follow_up_turns += 1
            stop_reason = "limite_de_intercambios" if follow_up_turns >= max_follow_ups else "respuesta_recibida"
        dialogue = {
            "initial_specialists": participants[:2],
            "follow_up_turns": follow_up_turns,
            "max_follow_up_turns": max_follow_ups,
            "stop_reason": stop_reason,
            "agent_sequence": [turn.get("agent_id") for turn in turns],
        }
        return {"turns": turns, "trace": trace,
                "shared_context": shared_context, "dialogue": dialogue}

    def _referral(self, state: CouncilState) -> dict[str, Any]:
        """Explicit LangGraph node for one deterministic, bounded expert referral."""
        context = dict(state.get("context", {}))
        base_turns = list(state.get("turns", []))
        referral = select_specialist_referral(
            domain=state.get("domain", "operations"),
            objective=state.get("objective", ""),
            context=context,
            turns=base_turns,
            participants=list(state.get("participants", [])),
        )
        trace = list(state.get("trace", []))
        turns = base_turns

        if referral:
            referred_agent = referral["agent_id"]
            self._notify({"stage": "agent_referral", "agent_id": referred_agent,
                          "summary": f"{referral['name']} se incorpora para una consulta especializada: {referral['reason']}"})
            referred_state = dict(state)
            referred_state["participants"] = [*state.get("participants", []), referred_agent]
            referred_state["objective"] = (
                str(state.get("objective", "")) + " Consulta especializada: " + referral["reason"]
            )[:900]
            referred_state["turns"] = base_turns
            referral_update = self._turn(referred_state, 2)
            turns = list(referral_update["turns"])
            turns[-1]["collaboration"] = {
                "kind": "specialist_referral",
                "reason": referral["reason"],
                "requested_by": "coordinator",
                "bounded": True,
            }
            trace.append({"stage": "agent_referral", "agent_id": referred_agent,
                          "summary": referral["reason"], "tool_count": 0})
            trace.extend(referral_update.get("trace", [])[-1:])

        collaboration = {
            "referral_used": bool(referral),
            "referral": referral,
            "agent_sequence": [turn.get("agent_id") for turn in turns],
            "max_additional_specialists": 1,
        }
        return {"turns": turns, "trace": trace,
                "shared_context": list(referral_update.get("shared_context", state.get("shared_context", []))) if referral else list(state.get("shared_context", [])),
                "collaboration": collaboration}

    def _critic(self, state: CouncilState) -> dict[str, Any]:
        context = dict(state.get("context", {}))
        referral = (state.get("collaboration") or {}).get("referral")
        review_turns = list(state.get("turns", []))
        trace = list(state.get("trace", []))
        context.update({"objective": state.get("objective", ""),
                        "domain": state.get("domain", "quality"),
                        "agent_id": "auditor"})
        evidence = []
        for turn in review_turns:
            evidence.extend(turn.get("tool_calls", []))
        auditor_tools = []
        for tool_name in self.toolbox.allowed_for("auditor", state.get("domain", "quality")):
            try:
                auditor_tools.append(self.toolbox.execute("auditor", tool_name, context))
            except Exception as exc:
                auditor_tools.append({"tool": tool_name, "error": str(exc)[:180]})
        evidence.extend(auditor_tools)
        review = self.runtime.review_deliberation(
            objective=state.get("objective", ""), turns=review_turns,
            evidence=evidence, force_disagreement=bool(context.get("force_disagreement")))
        review["reviewer"] = "auditor"
        review["tool_calls"] = auditor_tools
        review["specialist_referral"] = referral
        review["protocol_sources"] = [
            source
            for call in auditor_tools if call.get("tool") == "search_protocols"
            for source in (call.get("output") or {}).get("results", [])
        ][:2]
        review["memory_sources"] = [
            source for call in auditor_tools if call.get("tool") == "search_protocols"
            for source in (call.get("output") or {}).get("memory_results", [])
        ][:2]
        review["source_citations"] = list(dict.fromkeys(
            [str(item.get("chunk_id") or item.get("source_ref")) for item in review["protocol_sources"] if item.get("chunk_id") or item.get("source_ref")] +
            [str(item.get("memory_id") or item.get("source_ref")) for item in review["memory_sources"] if item.get("memory_id") or item.get("source_ref")]
        ))[:4]

        # One bounded response round only when the auditor challenges the proposal.
        if review.get("decision") == "challenge" and review_turns:
            lead_agent = str(state["participants"][0])
            lead_turn_index = next((index for index in range(len(review_turns) - 1, -1, -1)
                                    if review_turns[index].get("agent_id") == lead_agent), 0)
            lead_turn = dict(review_turns[lead_turn_index])
            self._notify({"stage": "second_round", "agent_id": lead_agent,
                          "summary": "El especialista responde una vez a las objeciones del auditor."})
            lead_memory = context.get("agent_memories", {}).get(lead_agent, {})
            lead_memory = self._retrieve_relevant_memory(lead_memory, state.get("objective", ""))
            lead_memory_sources = self.toolbox.knowledge_base.search_agent_memory(
                state.get("objective", ""), agent_id=lead_agent, limit=2)
            if lead_memory_sources:
                lead_memory["relevant_experience"] = lead_memory_sources
            second_evidence = [
                {"reviewer_rationale": str(review.get("rationale") or "")[:260]},
                {"reviewer_risks": (review.get("risks") or [])[:2]},
                {"previous_recommendation": str(lead_turn.get("recommendation") or "")[:220]},
                {"protocol_sources": lead_turn.get("protocol_sources", [])[:2]},
            ]
            response = self.runtime.deliberate(
                agent_id=lead_agent,
                objective=("Segunda ronda. Responde a la revisión: " + state.get("objective", ""))[:500],
                domain=state.get("domain", "operations"),
                evidence=second_evidence,
                previous_turns=[lead_turn],
                memory=lead_memory,
            )
            second_round = {
                "agent_id": lead_agent,
                "assessment": response.get("assessment", "")[:420],
                "recommendation": response.get("recommendation", "")[:320],
                "risks": (response.get("risks") or [])[:2],
                "memory_sources": lead_memory_sources[:2],
                "round": 2,
            }
            lead_turn["second_round_response"] = second_round
            updated_turns = list(review_turns)
            updated_turns[lead_turn_index] = lead_turn
            live_evidence = [item for item in evidence
                             if isinstance(item, dict) and item.get("tool") != "search_protocols"][:3]
            final_evidence = [
                *live_evidence,
                {"first_review": {"decision": review.get("decision"),
                                  "rationale": review.get("rationale"), "risks": review.get("risks", [])[:2]}},
                {"specialist_second_round": second_round},
                {"protocol_sources": lead_turn.get("protocol_sources", [])[:2]},
            ][:5]
            final_review = self.runtime.review_deliberation(
                objective=state.get("objective", ""),
                turns=updated_turns[-5:],
                evidence=final_evidence,
                force_disagreement=bool(context.get("force_disagreement")),
            )
            final_review.update({
                "reviewer": "auditor",
                "tool_calls": auditor_tools,
                "specialist_referral": referral,
                "initial_decision": "challenge",
                "rounds": 2,
                "second_round": second_round,
                "protocol_sources": review.get("protocol_sources", []),
                "memory_sources": review.get("memory_sources", []),
                "source_citations": review.get("source_citations", []),
            })
            review = final_review
            state_turns = updated_turns
        else:
            state_turns = review_turns
            review["initial_decision"] = review.get("decision", "concur")
            review["rounds"] = 1

        self._notify({"stage": "peer_review", "agent_id": "auditor",
                      "summary": review.get("rationale", "Revisión independiente completada.")})
        if int(review.get("rounds", 1) or 1) > 1:
            trace.append({"stage": "second_round",
                          "agent_id": review.get("second_round", {}).get("agent_id", state["participants"][0]),
                          "summary": review.get("second_round", {}).get("assessment", "")[:240],
                          "tool_count": 0})
        trace.append({"stage": "peer_review", "agent_id": "auditor",
                      "summary": review.get("rationale", ""), "tool_count": len(auditor_tools)})
        return {"review": review, "turns": state_turns, "trace": trace}

    def _director(self, state: CouncilState) -> dict[str, Any]:
        review = state.get("review", {})
        synthesis = self.runtime.deliberate(
            agent_id="supervisor", objective=("Sintetiza la misión y propone el siguiente paso: " + state.get("objective", "")),
            domain=state.get("domain", "operations"),
            evidence=[{"turns": state.get("turns", []), "review": review}],
            previous_turns=state.get("turns", []), memory={})
        owner_by_domain = {"operations": "admissions", "interop": "interop",
                           "pharmacy": "pharmacy", "quality": "interop", "continuity": "it"}
        referral = review.get("specialist_referral") or {}
        owner = referral.get("agent_id") or owner_by_domain.get(state.get("domain", "operations"), state["participants"][0])
        if owner not in AGENT_PROFILES or owner in {"supervisor", "auditor"}:
            owner = state["participants"][0]
        needs_human = review.get("decision") == "challenge" or bool(review.get("requires_human_review"))
        recommendation = synthesis.get("recommendation") or synthesis.get("assessment") or "Revisar el objetivo con el equipo responsable."
        result = {
            "summary": synthesis.get("assessment", "El comité ha completado la revisión."),
            "recommendation": recommendation,
            "owner_agent": owner,
            "task_title": f"Seguimiento del comité · {state.get('title', 'Misión')[:90]}",
            "task_description": (state.get("objective", "") + "\nRecomendación del comité: " + recommendation)[:780],
            "confidence": round(float(synthesis.get("confidence", review.get("confidence", 0.6))), 2),
            "requires_human_review": needs_human,
            "review_decision": review.get("decision", "concur"),
        }
        mode = "ollama" if any(turn.get("mode") == "ollama" for turn in state.get("turns", [])) or synthesis.get("mode") == "ollama" or review.get("mode") == "ollama" else "deterministic"
        trace = list(state.get("trace", [])) + [{"stage": "synthesis", "agent_id": "supervisor",
                                                  "summary": result["summary"], "tool_count": 0}]
        self._notify({"stage": "synthesis", "agent_id": "supervisor", "summary": result["summary"]})
        return {"synthesis": result, "mode": mode, "trace": trace}

    def _compile(self):
        builder = StateGraph(CouncilState)
        builder.add_node("specialist_one", lambda state: self._turn(state, 0))
        builder.add_node("specialist_two", lambda state: self._turn(state, 1))
        builder.add_node("bounded_peer_dialogue", self._dialogue)
        builder.add_node("specialist_referral", self._referral)
        builder.add_node("independent_critic", self._critic)
        builder.add_node("director_synthesis", self._director)
        builder.add_edge(START, "specialist_one")
        builder.add_edge("specialist_one", "specialist_two")
        builder.add_edge("specialist_two", "bounded_peer_dialogue")
        builder.add_edge("bounded_peer_dialogue", "specialist_referral")
        builder.add_edge("specialist_referral", "independent_critic")
        builder.add_edge("independent_critic", "director_synthesis")
        builder.add_edge("director_synthesis", END)
        return builder.compile()

    def _run_sequential(self, initial: CouncilState) -> CouncilState:
        state = dict(initial)
        state.update(self._turn(state, 0))
        state.update(self._turn(state, 1))
        state.update(self._dialogue(state))
        state.update(self._referral(state))
        state.update(self._critic(state))
        state.update(self._director(state))
        state["graph_backend"] = "sequential_fallback"
        return state

    def run_mission(self, *, mission_id: str, title: str, objective: str,
                    domain: str, participants: list[str], context: dict[str, Any],
                    progress_callback: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
        if domain not in DOMAIN_TOOL_PREFERENCES:
            raise ValueError("Dominio de misión no reconocido.")
        if len(participants) != 2 or participants[0] == participants[1]:
            raise ValueError("Selecciona exactamente dos agentes distintos.")
        allowed_participants = set(AGENT_PROFILES) - {"supervisor", "auditor"}
        if any(agent not in allowed_participants for agent in participants):
            raise ValueError("Los participantes deben ser dos agentes especialistas operativos.")
        initial: CouncilState = {"mission_id": mission_id, "title": title, "objective": objective,
                                 "domain": domain, "participants": participants,
                                 "context": context, "turns": [], "trace": [],
                                 "shared_context": [], "dialogue": {}}
        self._thread_context.callback = progress_callback
        try:
            if self.graph is not None:
                try:
                    result = self.graph.invoke(initial)
                    result["graph_backend"] = "langgraph"
                except Exception:
                    result = self._run_sequential(initial)
                    result["graph_backend"] = "sequential_fallback_after_error"
            else:
                result = self._run_sequential(initial)
            result["mission_id"] = mission_id
            result["domain"] = domain
            result["participants"] = participants
            result["dialogue"] = result.get("dialogue", {
                "initial_specialists": participants, "follow_up_turns": 0,
                "max_follow_up_turns": 2, "stop_reason": "no_dialogue_metadata",
                "agent_sequence": [turn.get("agent_id") for turn in result.get("turns", [])],
            })
            result["shared_context"] = list(result.get("shared_context", []))[-8:]
            result["involved_agents"] = list(dict.fromkeys(
                str(turn.get("agent_id")) for turn in result.get("turns", [])
                if turn.get("agent_id") in SPECIALISTS
            ))
            result.setdefault("collaboration", {
                "referral_used": False,
                "referral": None,
                "agent_sequence": [turn.get("agent_id") for turn in result.get("turns", [])],
                "max_additional_specialists": 1,
            })
            result["tool_calls"] = [tool for turn in result.get("turns", []) for tool in turn.get("tool_calls", [])]
            result["tool_calls"].extend(result.get("review", {}).get("tool_calls", []))
            return result
        finally:
            self._thread_context.callback = None


def agent_catalog() -> dict[str, Any]:
    return {agent_id: {**AGENT_PROFILES[agent_id], **AGENT_CAPABILITIES.get(agent_id, {}),
                       "tool_permissions": sorted(AGENT_TOOL_PERMISSIONS.get(agent_id, set()))}
            for agent_id in AGENT_PROFILES}
