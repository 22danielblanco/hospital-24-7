from __future__ import annotations

import asyncio
from .shift import Shift
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Awaitable

from .agents.graph import AGENT_PROFILES, AgentRuntime, HospitalAgentGraph, HumanApprovalGraph
from .agents.knowledge import ProtocolKnowledgeBase
from .agents.proactive import ProactiveAgentMonitor
from .agents.evaluation import evaluate_mission
from .agents.learning import record_outcome, build_learning_profiles
from .agents.workbench import AgentCouncilGraph
from .config import MLLP_HOST, MLLP_PORT, SIMULATION_STEP_DELAY
from .interop.hl7 import (build_adt_a01, build_adt_a02, build_orm_o01, build_oru_r01, build_adt_a03,
                          build_rde_o11, build_rds_o13, build_siu_s12, build_siu_s13,
                          build_siu_s14, control_id, message_type, parse_ack, validate_message)
from .interop.fhir import (base_resources, map_adt_a01, map_adt_a02, build_task_resource, map_orm_o01, create_specimen,
                           map_oru_r01, map_rde_o11, map_rds_o13, map_siu_to_appointment,
                           close_encounter, validate_fhir_resource, build_provenance, build_audit_event)
from .interop.mapping import MappingEngine
from .interop.mllp import MLLPServer
from .store import Store, utc_now


INCIDENT_CATALOG: dict[str, dict[str, Any]] = {
    "duplicate_hl7": {"title": "Mensaje HL7 duplicado", "severity": "medium", "agent": "interop", "reviewer": "auditor", "requires_approval": False},
    "lab_delay": {"title": "Resultado de laboratorio retrasado", "severity": "medium", "agent": "lab", "reviewer": "doctor", "requires_approval": False},
    "bed_capacity": {"title": "Capacidad de camas limitada", "severity": "high", "agent": "admissions", "reviewer": "nurse", "requires_approval": True},
    "identity_mismatch": {"title": "Discrepancia de identidad", "severity": "critical", "agent": "admissions", "reviewer": "auditor", "requires_approval": True},
    "fhir_validation": {"title": "Recurso FHIR no válido", "severity": "medium", "agent": "interop", "reviewer": "auditor", "requires_approval": False},
    "system_outage": {"title": "Indisponibilidad de sistema hospitalario", "severity": "high", "agent": "it", "reviewer": "interop", "requires_approval": True},
}


class SimulationManager:
    def __init__(self, store: Store, broadcaster: Callable[[dict[str, Any]], Awaitable[None]] | None = None, pharmacy=None):
        self.store = store
        self.broadcaster = broadcaster
        self.pharmacy = pharmacy
        self.step_delay = SIMULATION_STEP_DELAY
        self.runtime = AgentRuntime()
        # One embedded SQLite playbook index is shared by operational agents and the council.
        self.knowledge_base = ProtocolKnowledgeBase(self.store.path)
        self.proactive_monitor = ProactiveAgentMonitor()
        self.graph = HospitalAgentGraph(self.runtime, knowledge_base=self.knowledge_base)
        self.council = AgentCouncilGraph(self.runtime, knowledge_base=self.knowledge_base)
        self.approval_graph = HumanApprovalGraph()
        self.mllp = MLLPServer(MLLP_HOST, MLLP_PORT, control_id_registry=self.store.register_hl7_control_id)
        self.mapper = MappingEngine()
        self.task: asyncio.Task | None = None
        self.patient_flow_task: asyncio.Task | None = None
        self.incident_tasks: set[asyncio.Task] = set()
        self.mission_queue: asyncio.Queue = asyncio.Queue()
        self.mission_worker_task: asyncio.Task | None = None
        self.llm_lock: asyncio.Lock = asyncio.Lock()
        self.pending_approval_event: asyncio.Event | None = None
        self.pending_approval_result: dict[str, Any] | None = None
        self.workflow_id: str | None = None
        self.patient_id = "P-000124"
        self.encounter_id = "E-000124"
        self.order_id = "ORD-0001"
        self.specimen_id = "SP-0001"
        self.medication_order_id = "MED-ORD-001"
        self.bed_id: str | None = None
        self.active_demo_agent_id: str | None = None
        self.shift = Shift(self)

    async def start(self) -> None:
        await self.mllp.start()
        saved_profile = self.store.get_setting("mapping_profile", "h24_default")
        if saved_profile:
            self.mapper.select(saved_profile)
        self._seed_agents()
        self._seed_base_resources()
        self._rebuild_agent_learning_memory()
        self.knowledge_base.index_saved_agent_memories(self.store.get_all_agent_memories())
        await self.recover_expired_work_tasks()
        await self.scan_proactive_signals()
        # Recover queued/running committees after an application restart.
        if self.mission_worker_task is None or self.mission_worker_task.done():
            self.mission_queue = asyncio.Queue()
        for saved in reversed(self.store.get_agent_missions(200)):
            if saved.get("status") in {"queued", "running"}:
                self.store.update_agent_mission_status(saved["mission_id"], "queued")
                self.mission_queue.put_nowait({
                    "mission_id": saved["mission_id"], "title": saved["title"],
                    "objective": saved["objective"], "domain": saved["domain"],
                    "participants": saved.get("participants", []),
                })
        self.mission_worker_task = asyncio.create_task(
            self._agent_mission_worker(), name="hospital-agent-mission-worker")
        simulation = self.store.get_simulation()
        if self.shift.restore():
            return
        if simulation.get("status") == "waiting_approval":
            pending = next((item for item in self.store.get_approvals() if item.get("status") == "pending"), None)
            if pending and pending.get("workflow_id"):
                self.workflow_id = pending["workflow_id"]
                encounter = self.store.get_resource("Encounter", self.encounter_id)
                if encounter:
                    self.patient_id = encounter["resource"].get("subject", {}).get("reference", "Patient/P-000124").split("/", 1)[-1]
                self.store.add_event("system", "Checkpoint de aprobación recuperado",
                                     "Existe una decisión pendiente de una ejecución anterior. La dirección puede resolverla.",
                                     "supervisor", "warning", self.workflow_id)

    async def stop(self) -> None:
        await self.shift.stop(False)
        if self.patient_flow_task and not self.patient_flow_task.done():
            self.patient_flow_task.cancel()
            try:
                await self.patient_flow_task
            except asyncio.CancelledError:
                pass
        if self.mission_worker_task and not self.mission_worker_task.done():
            self.mission_worker_task.cancel()
            try:
                await self.mission_worker_task
            except asyncio.CancelledError:
                pass
        if self.task and not self.task.done():
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
        for incident_task in list(self.incident_tasks):
            if not incident_task.done():
                incident_task.cancel()
        if self.incident_tasks:
            await asyncio.gather(*self.incident_tasks, return_exceptions=True)
        await self.mllp.stop()
        await asyncio.to_thread(self.approval_graph.close)

    async def emit(self, payload: dict[str, Any]) -> None:
        if self.broadcaster:
            await self.broadcaster(payload)

    def _seed_agents(self) -> None:
        for agent_id, profile in AGENT_PROFILES.items():
            self.store.upsert_agent({
                "id": agent_id, "name": profile["name"], "role": profile["role"],
                "department": profile["department"], "status": "idle",
                "location": profile["location"], "task": "Disponible",
                "last_message": "A la espera de actividad.",
            })

    def _seed_base_resources(self) -> None:
        bed_states = {bed["bed_id"]: bed["status"] for bed in self.store.get_beds()}
        for resource in base_resources():
            if not self.store.get_resource(resource["resourceType"],resource["id"]):
                self.store.save_resource(resource, "valid")
                continue
            # Upgrade older v0.1/v0.2 room Location records to explicit bed resources
            # without resetting their live occupancy state.
            if resource["resourceType"] == "Location" and resource["id"] in bed_states:
                current = self.store.get_resource("Location", resource["id"])
                if current:
                    merged = dict(resource)
                    status_code = {"occupied": ("O", "Occupied"), "cleaning": ("H", "Housekeeping"),
                                   "blocked": ("C", "Closed"), "available": ("U", "Unoccupied")}.get(
                                       bed_states[resource["id"]], ("U", "Unoccupied"))
                    merged["operationalStatus"] = {
                        "system": "http://terminology.hl7.org/CodeSystem/v2-0116",
                        "code": status_code[0], "display": status_code[1],
                    }
                    if current["resource"] != merged:
                        self.store.save_resource(merged, "valid", current.get("source_message_id"))

    async def _event(self, category: str, title: str, detail: str,
                     agent_id: str | None = None, severity: str = "info") -> None:
        event = self.store.add_event(category, title, detail, agent_id, severity, self.workflow_id)
        await self.emit({"type": "event", "data": event})

    async def _update_agent(self, agent_id: str, status: str | None = None,
                            location: str | None = None, task: str | None = None,
                            last_message: str | None = None) -> None:
        agents = {a["id"]: a for a in self.store.get_agents()}
        agent = agents.get(agent_id)
        if not agent:
            return
        if status is not None: agent["status"] = status
        if location is not None: agent["location"] = location
        if task is not None: agent["task"] = task
        if last_message is not None: agent["last_message"] = last_message
        self.store.upsert_agent(agent)
        await self.emit({"type": "agent", "data": agent})

    async def _agent_cycle(self, agent_id: str, task_type: str, task: str,
                           context: dict[str, Any] | None = None,
                           location: str | None = None,
                           retain_activity: bool = False) -> dict[str, Any]:
        context = dict(context or {})
        if retain_activity:
            previous = self.active_demo_agent_id
            if previous and previous != agent_id:
                await self._update_agent(previous, "idle", task="Disponible")
            self.active_demo_agent_id = agent_id
        memory_records = self.store.get_all_agent_memories()
        context["agent_memories"] = {item["agent_id"]: item.get("memory", {}) for item in memory_records}
        context["agent_memory"] = context["agent_memories"].get(agent_id, {})
        await self._update_agent(agent_id, "working", location, task)
        await self._event("agent", f"{AGENT_PROFILES[agent_id]['name']} inicia una tarea", task, agent_id)
        async with self.llm_lock:
            result = await asyncio.to_thread(self.graph.run, task_type, task, context)
        notes = result.get("notes", [])
        involved_agents: set[str] = set()
        for note in notes:
            note_agent = note.get("agent_id", agent_id)
            if note_agent not in AGENT_PROFILES:
                continue
            involved_agents.add(note_agent)
            note_text = note.get("text", "")
            await self._update_agent(note_agent, "communicating", last_message=note_text)
            await self._event("communication", f"{AGENT_PROFILES[note_agent]['name']} informa", note_text, note_agent)
            memory = self.store.get_agent_memory(note_agent).get("memory", {})
            history = list(memory.get("recent_tasks", []))
            history.append({"task_type": task_type, "task": task[:140], "summary": note_text[:220], "workflow_id": self.workflow_id})
            memory.update({"tasks_completed": int(memory.get("tasks_completed", 0)) + 1,
                           "last_topic": task_type, "last_task": task[:180],
                           "last_summary": note_text[:240], "recent_tasks": history[-6:]})
            self.store.save_agent_memory(note_agent, memory)
            self.knowledge_base.index_agent_memory(
                note_agent, task_type, task[:140], note_text[:220], self.workflow_id)

        for handoff in result.get("handoffs", []):
            sender_id = handoff.get("sender")
            recipient_id = handoff.get("recipient")
            if sender_id not in AGENT_PROFILES or recipient_id not in AGENT_PROFILES:
                continue
            sender_name = AGENT_PROFILES[sender_id]["name"]
            recipient_name = AGENT_PROFILES[recipient_id]["name"]
            message = self.store.add_agent_message(sender_name, recipient_name,
                                                   handoff.get("subject", "Coordinación entre agentes"),
                                                   handoff.get("body", ""), self.workflow_id)
            await self._event("agent_message", f"{sender_name} → {recipient_name}",
                              handoff.get("body", ""), sender_id)
            await self.emit({"type": "agent_message", "data": message})

        review = result.get("review")
        if review and review.get("decision") == "challenge":
            await self._event("agent_review", "Revisión por pares: propuesta cuestionada",
                              review.get("rationale", "Se requiere una segunda valoración."),
                              review.get("reviewer"), "warning")
        for involved in involved_agents:
            if involved != agent_id:
                await self._update_agent(involved, "idle", task="Disponible")
        if retain_activity:
            # Keep the current workflow specialist visibly engaged through the
            # following HL7/FHIR and orchestration steps. The next specialist
            # takes ownership and releases this agent to idle.
            await self._update_agent(agent_id, "working", location, task)
        else:
            # Independent tasks return to available as soon as their own cycle ends.
            await self._update_agent(agent_id, "idle", task="Disponible")
        return result

    async def enqueue_agent_mission(self, title: str, objective: str, domain: str,
                                    participants: list[str]) -> dict[str, Any]:
        if domain not in {"operations", "interop", "pharmacy", "quality", "continuity"}:
            raise ValueError("Dominio de misión no reconocido.")
        if len(participants) != 2 or len(set(participants)) != 2:
            raise ValueError("Selecciona exactamente dos agentes distintos.")
        if any(agent not in AGENT_PROFILES or agent in {"supervisor", "auditor"} for agent in participants):
            raise ValueError("Los participantes deben ser dos agentes especialistas operativos.")
        mission_id = f"MIS-{uuid.uuid4().hex[:10].upper()}"
        mission = self.store.create_agent_mission_record(
            mission_id, title, objective, domain, participants, mission_id)
        self.mission_queue.put_nowait({
            "mission_id": mission_id, "title": title[:120], "objective": objective[:1200],
            "domain": domain, "participants": list(participants),
        })
        await self._event("agent_mission", "Comité añadido a la cola",
                          f"{title}. Se ejecutará en cuanto el motor local esté disponible.",
                          "supervisor", "info")
        await self.emit({"type": "agent_missions", "data": self.store.get_agent_missions(50)})
        return mission

    async def _agent_mission_worker(self) -> None:
        """One local-model worker: multiple committees can coexist without concurrent LLM RAM spikes."""
        while True:
            job = await self.mission_queue.get()
            mission_id = str(job.get("mission_id") or "")
            try:
                saved = self.store.get_agent_mission(mission_id)
                if not saved or saved.get("status") not in {"queued", "running"}:
                    continue
                self.store.update_agent_mission_status(mission_id, "running")
                await self.emit({"type": "agent_mission_status", "data": {
                    "mission_id": mission_id, "status": "running"}})
                await self.emit({"type": "agent_missions", "data": self.store.get_agent_missions(50)})
                await self.run_agent_mission(
                    title=job["title"], objective=job["objective"], domain=job["domain"],
                    participants=job["participants"], mission_id=mission_id)
            except asyncio.CancelledError:
                if mission_id:
                    self.store.update_agent_mission_status(mission_id, "queued")
                raise
            except Exception as exc:
                detail = str(exc)[:360]
                self.store.update_agent_mission_status(mission_id, "failed", {
                    "error": detail, "progress": (self.store.get_agent_mission(mission_id) or {}).get("result", {}).get("progress", []),
                })
                self.store.create_office_visit(
                    mission_id, "supervisor", AGENT_PROFILES["supervisor"]["name"],
                    "El comité necesita atención",
                    f"No se ha podido completar «{job.get('title','Comité')}». Motivo técnico: {detail}. Puedes responder desde el despacho o volver a convocar el comité.",
                )
                self.store.add_mail(
                    AGENT_PROFILES["supervisor"]["name"], "Dirección",
                    f"Comité detenido · {job.get('title','Comité')}",
                    f"La misión {mission_id} no ha podido completarse: {detail}",
                    mission_id,
                )
                await self.emit({"type": "office_visits", "data": self.store.get_office_visits(50)})
                await self._event("agent_mission", "Comité detenido por un error",
                                  f"{job.get('title','Comité')}: {detail}", "supervisor", "warning")
                await self.emit({"type": "agent_missions", "data": self.store.get_agent_missions(50)})
                await self.emit({"type": "office_visits", "data": self.store.get_office_visits(50)})
            finally:
                self.mission_queue.task_done()

    async def _agent_mission_progress(self, mission_id: str, event: dict[str, Any]) -> None:
        agent_id = str(event.get("agent_id") or "supervisor")
        if agent_id not in AGENT_PROFILES:
            agent_id = "supervisor"
        stage = str(event.get("stage") or "deliberation")
        summary = str(event.get("summary") or "")[:500]
        profile = AGENT_PROFILES[agent_id]
        mission = self.store.get_agent_mission(mission_id) or {}
        self.store.append_agent_mission_progress(mission_id, event)
        shared_entry = event.get("shared_context_entry")
        if isinstance(shared_entry, dict):
            self.store.append_agent_mission_shared_context(mission_id, shared_entry)
        if stage in {"meeting_started", "agent_started"}:
            for participant in mission.get("participants", []):
                if participant in AGENT_PROFILES:
                    await self._update_agent(participant, "working", "sala_reuniones",
                                             f"Comité IA · {mission_id}", "Participa en la reunión multidisciplinar.")
        meeting_stages = {"meeting_started", "agent_started", "deliberation", "dialogue_round",
                          "peer_message", "agent_referral", "shared_context", "peer_review",
                          "second_round", "synthesis"}
        location = "sala_reuniones" if stage in meeting_stages else profile["location"]
        status = "communicating" if stage in {"agent_referral", "peer_review", "synthesis", "peer_message", "dialogue_round"} else "working"
        await self._update_agent(agent_id, status, location, f"Comité IA · {stage}", summary)
        title = {"agent_started": "Agente inicia deliberación", "deliberation": "Agente presenta su análisis",
                 "agent_referral": "Se solicita apoyo especializado",
                 "peer_message": "Agente responde a su compañero",
                 "second_round": "Especialista responde a la auditoría",
                 "peer_review": "Auditoría independiente", "synthesis": "Dirección sintetiza el comité"}.get(stage, "Actividad del comité IA")
        await self._event("agent_mission", title, summary or f"{profile['name']} participa en {mission_id}.", agent_id)
        await self.emit({"type": "agent_mission_progress", "data": {"mission_id": mission_id,
                                                                       "agent_id": agent_id, "stage": stage,
                                                                       "summary": summary}})

    async def run_agent_mission(self, title: str, objective: str, domain: str,
                                participants: list[str], mission_id: str | None = None) -> dict[str, Any]:
        mission_id = mission_id or f"MIS-{uuid.uuid4().hex[:10].upper()}"
        memory_records = self.store.get_all_agent_memories()
        context = {
            "tasks": self.store.get_work_tasks(60),
            "beds": self.store.get_beds(),
            "messages": self.store.get_messages(40),
            "resources": self.store.get_resources(180),
            "incidents": self.store.get_incidents(50),
            "pharmacy_inventory": self.pharmacy.get_inventory() if self.pharmacy is not None else [],
            "pharmacy_reservations": self.pharmacy.get_reservations(100) if self.pharmacy is not None else [],
            "analytics": self.analytics.overview() if getattr(self, "analytics", None) is not None else {},
            "agent_memories": {item["agent_id"]: item.get("memory", {}) for item in memory_records},
            "knowledge": {**self.knowledge_base.stats(), **self.knowledge_base.memory_stats()},
            "runtime": {"mode": self.runtime.mode, "model": self.runtime.model,
                        "ollama_available": self.runtime.llm_enabled,
                        "langgraph_available": self.graph.graph is not None,
                        "last_error": self.runtime.last_error},
            "mllp": {"received": self.mllp.received_count, "accepted": self.mllp.accepted_count,
                     "rejected": self.mllp.rejected_count, "duplicates": self.mllp.duplicate_count},
        }
        await self._agent_mission_progress(mission_id, {
            "stage": "meeting_started", "agent_id": participants[0],
            "summary": f"Se reúne el comité «{title[:120]}» en la sala multidisciplinar.",
        })
        loop = asyncio.get_running_loop()
        def progress_callback(event: dict[str, Any]) -> None:
            future = asyncio.run_coroutine_threadsafe(self._agent_mission_progress(mission_id, event), loop)
            try:
                future.result(timeout=12)
            except Exception:
                pass
        async with self.llm_lock:
            result = await asyncio.to_thread(
                self.council.run_mission, mission_id=mission_id, title=title,
                objective=objective, domain=domain, participants=participants,
                context=context, progress_callback=progress_callback)
        result["evaluation"] = evaluate_mission(result)
        result["shared_context"] = self.store.get_agent_mission_shared_context(mission_id)
        saved_progress = self.store.get_agent_mission(mission_id)
        if saved_progress:
            result["progress"] = (saved_progress.get("result") or {}).get("progress", [])
        mission = self.store.add_agent_mission(mission_id, title, objective, domain,
                                               participants, result, mission_id)
        review = result.get("review", {})
        synthesis = result.get("synthesis", {})
        summary = str(synthesis.get("summary") or review.get("rationale") or "El comité ha terminado su análisis.")[:420]
        recommendation = str(synthesis.get("recommendation") or "Revisar el dictamen y decidir el siguiente paso.")[:320]
        office_agent_id = participants[0] if participants and participants[0] in AGENT_PROFILES else "supervisor"
        office_agent_name = AGENT_PROFILES[office_agent_id]["name"]
        visit = self.store.create_office_visit(
            mission_id, office_agent_id, office_agent_name,
            f"Decisión pendiente · {title}",
            f"{summary}\n\nPropuesta: {recommendation}\n\nEl comité solicita revisión de Dirección. No se ha creado ninguna tarea de seguimiento.",
        )
        self.store.add_mail(
            office_agent_name, "Dirección",
            f"Comité pendiente de aprobación · {title}",
            f"{summary}\n\nPropuesta: {recommendation}\n\nAbre el Despacho de Dirección para revisar la misión {mission_id}.",
            mission_id,
        )
        await self._update_agent(office_agent_id, "communicating", "direccion",
                                 f"Presenta el comité {mission_id}", "Esperando decisión humana.")
        await self.emit({"type": "office_visits", "data": self.store.get_office_visits(50)})
        # Persist an episodic memory for each participant, critic and director.
        turns_by_agent: dict[str, list[dict[str, Any]]] = {}
        for turn in result.get("turns", []):
            if turn.get("agent_id") in AGENT_PROFILES:
                turns_by_agent.setdefault(turn["agent_id"], []).append(turn)
        involved = []
        for agent_id, agent_turns in turns_by_agent.items():
            involved.append({
                "agent_id": agent_id,
                "assessment": " ".join(str(item.get("assessment") or "") for item in agent_turns[-2:])[:420],
                "recommendation": str(agent_turns[-1].get("recommendation") or ""),
            })
        review = result.get("review", {})
        if review:
            involved.append({"agent_id": "auditor", "assessment": review.get("rationale", ""),
                             "recommendation": review.get("alternative") or "Revisión independiente completada."})
        if synthesis:
            involved.append({"agent_id": "supervisor", "assessment": synthesis.get("summary", ""),
                             "recommendation": synthesis.get("recommendation", "")})
        for turn in involved:
            agent_id = turn.get("agent_id")
            if agent_id not in AGENT_PROFILES:
                continue
            memory = self.store.get_agent_memory(agent_id).get("memory", {})
            history = list(memory.get("recent_tasks", []))
            summary = str(turn.get("assessment") or turn.get("rationale") or "")[:240]
            memory_task = f"{title}: {objective}"[:180]
            history.append({"task_type": "agent_mission", "task": memory_task,
                            "summary": summary, "workflow_id": mission_id})
            memory.update({"tasks_completed": int(memory.get("tasks_completed", 0)) + 1,
                           "last_topic": f"mission:{domain}", "last_task": objective[:180],
                           "last_summary": summary, "recent_tasks": history[-8:]})
            self.store.save_agent_memory(agent_id, memory)
            self.knowledge_base.index_agent_memory(
                agent_id, "agent_mission", memory_task, summary[:220], mission_id)
            await self._update_agent(agent_id, "idle", AGENT_PROFILES[agent_id]["location"], "Disponible")
        await self._update_agent(office_agent_id, "communicating", "direccion",
                                 f"Espera decisión sobre {mission_id}", "Comité presentado a Dirección.")
        # Persist every directed specialist handoff, including a dynamically
        # recruited consultant. The chain is bounded to three specialists.
        turns = result.get("turns", [])
        for source, target in zip(turns, turns[1:]):
            target_is_referral = bool(target.get("collaboration", {}).get("kind") == "specialist_referral")
            subject = ("Consulta especializada · Comité IA" if target_is_referral
                       else "Contraste de análisis · Comité IA")
            question = str(source.get("question_for_peer") or "Contrasta el análisis con tus evidencias.")[:220]
            response = str(target.get("peer_response") or target.get("assessment") or "")[:260]
            body = (f"Pregunta de {AGENT_PROFILES[source['agent_id']]['name']}: {question}\n"
                    f"Respuesta de {AGENT_PROFILES[target['agent_id']]['name']}: {response}\n"
                    f"Recomendación: {str(target.get('recommendation') or '')[:180]}")[:700]
            if target_is_referral:
                body = (body + "\nApoyo solicitado: " + str(target.get("collaboration", {}).get("reason") or "")[:120])[:800]
            self.store.add_agent_message(AGENT_PROFILES[source["agent_id"]]["name"],
                                         AGENT_PROFILES[target["agent_id"]]["name"],
                                         subject, body, mission_id)
        if turns:
            self.store.add_agent_message(AGENT_PROFILES[turns[-1]["agent_id"]]["name"],
                                         AGENT_PROFILES["auditor"]["name"],
                                         "Propuesta para revisión independiente",
                                         str(turns[-1].get("recommendation") or turns[-1].get("assessment") or "")[:700], mission_id)
        if review:
            self.store.add_agent_message(AGENT_PROFILES["auditor"]["name"], AGENT_PROFILES["supervisor"]["name"],
                                         "Dictamen de auditoría del comité",
                                         str(review.get("rationale") or "")[:700], mission_id)
        completion_event = self.store.add_event(
            "agent_mission", "Comité de agentes completado",
            f"{title}. Revisión: {review.get('decision', 'n/a')}. Pendiente de decisión de Dirección.",
            "supervisor", "warning" if review.get("decision") == "challenge" else "success", mission_id)
        await self.emit({"type": "event", "data": completion_event})
        await self.emit({"type": "agent_missions", "data": self.store.get_agent_missions(30)})
        await self.emit({"type": "agent_messages", "data": self.store.get_agent_messages(100)})
        return mission

    def _message_id(self, suffix: str) -> str:
        return f"MSG-{self.workflow_id or 'LOCAL'}-{suffix}"[:64]

    def select_mapping_profile(self, profile_id: str) -> bool:
        selected = self.mapper.select(profile_id)
        if selected:
            self.store.set_setting("mapping_profile", profile_id)
        return selected

    async def _send_hl7(self, raw: str, source: str) -> dict[str, Any]:
        validation = validate_message(raw)
        ack = await self.mllp.send(raw)
        ack_info = parse_ack(ack)
        ack_code = ack_info.get("code", "")
        status = {"AA": "accepted", "AE": "rejected", "AR": "duplicate"}.get(ack_code, "rejected")
        item = self.store.add_message({
            "direction": "outbound", "message_type": message_type(raw),
            "control_id": control_id(raw), "source": source, "status": status,
            "raw": raw, "ack": ack, "validation": validation,
            "workflow_id": self.workflow_id,
        })
        detail = f"MLLP MSA-{ack_code or '??'}: {ack_info.get('text', 'Sin detalle')}. "
        detail += f"Validación local: {'correcta' if validation['valid'] else '; '.join(validation['errors'])}."
        severity = "success" if status == "accepted" else "warning"
        await self._event("hl7", f"{message_type(raw)} transmitido · {control_id(raw)}", detail, "interop", severity)
        await self.emit({"type": "message", "data": item})
        if status != "accepted":
            raise RuntimeError(f"El receptor MLLP rechazó {control_id(raw)}: {ack_info.get('text', status)}")
        return item

    async def _save_fhir(self, resource: dict[str, Any], source_message_id: str | None = None) -> dict[str, Any]:
        validation = validate_fhir_resource(resource)
        saved = self.store.save_resource(resource, "valid" if validation["valid"] else "invalid", source_message_id)
        await self._event("fhir", f"{resource.get('resourceType')}/{resource.get('id')} {'creado' if saved['version'] == 1 else 'actualizado'}",
                          " · ".join(validation["errors"]) if validation["errors"] else "Recurso almacenado y validado en el repositorio FHIR local.",
                          "interop", "success" if validation["valid"] else "warning")
        await self.emit({"type": "resource", "data": saved})
        if resource.get("resourceType") not in {"Provenance", "AuditEvent", "Bundle"}:
            metadata_resources = [
                build_provenance(saved["resourceType"], saved["id"], saved["version"], source_message_id, self.workflow_id),
                build_audit_event(saved["resourceType"], saved["id"], saved["version"], source_message_id),
            ]
            for metadata in metadata_resources:
                meta_validation = validate_fhir_resource(metadata)
                meta_saved = self.store.save_resource(metadata, "valid" if meta_validation["valid"] else "invalid", source_message_id)
                await self.emit({"type": "resource", "data": meta_saved})
        return saved

    async def _save_bed_location(self, bed: dict[str, Any], status: str, source_message_id: str | None = None) -> None:
        record = self.store.get_resource("Location", bed["bed_id"])
        if not record:
            return
        location = dict(record["resource"])
        operational = {
            "occupied": ("O", "Occupied"),
            "available": ("U", "Unoccupied"),
            "cleaning": ("H", "Housekeeping"),
            "blocked": ("C", "Closed"),
        }.get(status, ("U", "Unoccupied"))
        location["operationalStatus"] = {
            "system": "http://terminology.hl7.org/CodeSystem/v2-0116",
            "code": operational[0], "display": operational[1],
        }
        await self._save_fhir(location, source_message_id)

    async def mark_bed_ready(self, bed_id: str) -> dict[str, Any]:
        bed = self.store.set_bed_status(bed_id, "available")
        if not bed:
            return {"ok": False, "error": "No se encuentra la cama."}
        await self._save_bed_location(bed, "available")
        await self._event("beds", f"Cama {bed_id} disponible", "Limpieza y acondicionamiento completados.", "nurse", "success")
        await self.emit({"type": "beds", "data": self.store.get_beds()})
        return {"ok": True, "bed": bed}

    async def block_bed(self, bed_id: str) -> dict[str, Any]:
        bed = self.store.set_bed_status(bed_id, "blocked")
        if not bed:
            return {"ok": False, "error": "No se encuentra la cama."}
        await self._save_bed_location(bed, "blocked")
        await self._event("beds", f"Cama {bed_id} bloqueada", "Cama retirada temporalmente de la disponibilidad.", "nurse", "warning")
        await self.emit({"type": "beds", "data": self.store.get_beds()})
        return {"ok": True, "bed": bed}

    async def recover_expired_work_tasks(self) -> list[dict[str, Any]]:
        recovered = self.store.requeue_expired_work_tasks()
        for task in recovered:
            await self._save_fhir(build_task_resource(task))
            await self._event("task", f"Tarea recuperada · {task['title']}",
                              "La reserva de ejecución había caducado; la tarea vuelve a la cola.",
                              task.get("assignee"), "warning")
        if recovered:
            await self.emit({"type": "tasks", "data": self.store.get_work_tasks()})
        return recovered

    async def create_work_task(self, data: dict[str, Any]) -> dict[str, Any]:
        assignee = str(data.get("assignee", "nurse"))
        if assignee not in AGENT_PROFILES or assignee in {"supervisor", "auditor"}:
            raise ValueError("Asigna la tarea a un agente operativo; Dirección y Auditoría actúan como supervisión.")
        patient_id = str(data.get("patient_id") or "").strip() or None
        encounter_id = str(data.get("encounter_id") or "").strip() or None
        if patient_id and not self.store.get_resource("Patient", patient_id):
            raise ValueError(f"No existe el paciente {patient_id}.")
        if encounter_id and not self.store.get_resource("Encounter", encounter_id):
            raise ValueError(f"No existe el episodio {encounter_id}.")
        profile = AGENT_PROFILES[assignee]
        task = self.store.create_work_task(
            title=str(data.get("title", "Tarea hospitalaria")),
            description=str(data.get("description", "")),
            department=profile["department"], assignee=assignee,
            priority=str(data.get("priority", "routine")), patient_id=patient_id,
            encounter_id=encounter_id, workflow_id=self.workflow_id,
            max_attempts=int(data.get("max_attempts", 3)),
        )
        await self._save_fhir(build_task_resource(task))
        await self._event("task", f"Nueva tarea · {task['title']}",
                          f"Asignada a {profile['name']} · prioridad {task['priority']}.", assignee, "info")
        await self.emit({"type": "tasks", "data": self.store.get_work_tasks()})
        return task

    async def run_work_task(self, task_id: str) -> dict[str, Any]:
        task = self.store.get_work_task(task_id)
        if not task:
            return {"ok": False, "error": "No se encuentra la tarea."}
        try:
            claimed = self.store.claim_work_task(task_id, task["assignee"])
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        if not claimed:
            return {"ok": False, "error": "No se ha podido reclamar la tarea."}
        await self._save_fhir(build_task_resource(claimed))
        profile = AGENT_PROFILES[claimed["assignee"]]
        context = {"task_id": task_id, "department": claimed["department"],
                   "priority": claimed["priority"], "patient_id": claimed.get("patient_id"),
                   "encounter_id": claimed.get("encounter_id"), "attempt": claimed["attempts"],
                   "max_attempts": claimed["max_attempts"]}
        try:
            result = await self._agent_cycle(
                claimed["assignee"], f"work_task_{claimed['assignee']}",
                f"{claimed['title']}. {claimed['description']}", context, profile["location"])
            notes = result.get("notes", [])
            specialist_note = next((item.get("text", "") for item in notes
                                    if item.get("agent_id") == claimed["assignee"]), "Tarea revisada por el agente asignado.")
            summary = {"summary": specialist_note, "review": result.get("review", {}),
                       "approved_by_audit": result.get("result", {}).get("approved_by_audit", True)}
            completed = self.store.update_work_task(task_id, "completed", result=summary)
            self.record_agent_outcome(
                claimed["assignee"], "work_task", "completed",
                {"pharmacy":"pharmacy","interop":"interop","it":"continuity"}.get(claimed["assignee"], "operations"),
                claimed["title"], specialist_note, f"{task_id}:attempt:{claimed['attempts']}", claimed.get("workflow_id"))
            await self._save_fhir(build_task_resource(completed))
            await self._update_agent(claimed["assignee"], "idle", profile["location"], "Disponible")
            await self._event("task", f"Tarea completada · {claimed['title']}", specialist_note,
                              claimed["assignee"], "success")
            await self.emit({"type": "tasks", "data": self.store.get_work_tasks()})
            return {"ok": True, "task": completed}
        except Exception as exc:
            failed = self.store.update_work_task(task_id, "failed", error=str(exc)[:700])
            if failed:
                self.record_agent_outcome(
                    claimed["assignee"], "work_task", "failed",
                    {"pharmacy":"pharmacy","interop":"interop","it":"continuity"}.get(claimed["assignee"], "operations"),
                    claimed["title"], str(exc)[:220], f"{task_id}:attempt:{claimed['attempts']}", claimed.get("workflow_id"))
                await self._save_fhir(build_task_resource(failed))
            await self._update_agent(claimed["assignee"], "idle", profile["location"], "Disponible")
            await self._event("task", f"Tarea fallida · {claimed['title']}", str(exc)[:240],
                              claimed["assignee"], "error")
            await self.emit({"type": "tasks", "data": self.store.get_work_tasks()})
            return {"ok": False, "error": str(exc)[:240], "task": failed}

    async def retry_work_task(self, task_id: str) -> dict[str, Any]:
        try:
            task = self.store.retry_work_task(task_id)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        if not task:
            return {"ok": False, "error": "No se encuentra la tarea."}
        await self._save_fhir(build_task_resource(task))
        await self._event("task", f"Tarea devuelta a la cola · {task['title']}",
                          "Se ha solicitado un nuevo intento.", task["assignee"], "warning")
        await self.emit({"type": "tasks", "data": self.store.get_work_tasks()})
        return {"ok": True, "task": task}

    async def cancel_work_task(self, task_id: str) -> dict[str, Any]:
        try:
            task = self.store.update_work_task(task_id, "cancelled", error="Cancelada por Dirección.")
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        if not task:
            return {"ok": False, "error": "No se encuentra la tarea."}
        self.record_agent_outcome(
            task["assignee"], "work_task", "cancelled",
            {"pharmacy":"pharmacy","interop":"interop","it":"continuity"}.get(task["assignee"], "operations"),
            task["title"], "Cancelada por Dirección; se conserva como resultado neutral.",
            f"{task_id}:cancelled", task.get("workflow_id"))
        await self._save_fhir(build_task_resource(task))
        await self._event("task", f"Tarea cancelada · {task['title']}",
                          "Cancelada manualmente por Dirección.", task["assignee"], "warning")
        await self.emit({"type": "tasks", "data": self.store.get_work_tasks()})
        return {"ok": True, "task": task}

    async def transfer_patient(self, encounter_id: str, target_bed_id: str) -> dict[str, Any]:
        if any(c["eid"] == encounter_id for c in self.shift.cases):
            return {"ok":False, "error":"La cama está gestionada por el turno múltiple."}
        encounter_record = self.store.get_resource("Encounter", encounter_id)
        if not encounter_record:
            return {"ok": False, "error": "No se encuentra el episodio."}
        encounter = encounter_record["resource"]
        if encounter.get("status") != "in-progress":
            return {"ok": False, "error": "Solo se pueden trasladar episodios en curso."}
        patient_ref = encounter.get("subject", {}).get("reference", "")
        patient_id = patient_ref.split("/", 1)[-1]
        target = next((bed for bed in self.store.get_beds() if bed["bed_id"] == target_bed_id), None)
        if not target:
            return {"ok": False, "error": "No existe la cama de destino."}
        if target["status"] != "available":
            return {"ok": False, "error": "La cama de destino no está disponible."}
        transfer = self.store.transfer_bed(encounter_id, target_bed_id)
        previous, current = transfer["previous"], transfer["current"]
        location_hl7 = f"{current['ward_code']}^{current['room']}^{current['bed_number']}^HOSP"
        raw = build_adt_a02(patient_id, encounter_id, location_hl7,
                            self._message_id(f"ADT02-{encounter_id}-{target_bed_id}"))
        try:
            message = await self._send_hl7(raw, "Gestión de camas · traslado")
        except Exception:
            self.store.rollback_bed_transfer(encounter_id, previous["bed_id"], current["bed_id"])
            raise
        updated_encounter = map_adt_a02(raw, encounter)
        await self._save_fhir(updated_encounter, message["id"])
        await self._save_bed_location(previous, "cleaning", message["id"])
        await self._save_bed_location(current, "occupied", message["id"])
        cleaning_task = await self.create_work_task({
            "title": f"Acondicionar cama {previous['bed_id']}",
            "description": f"Realizar limpieza simulada tras el traslado del episodio {encounter_id}.",
            "assignee": "nurse", "priority": "routine", "patient_id": patient_id,
            "encounter_id": encounter_id,
        })
        await self._event("beds", f"Traslado completado · {encounter_id}",
                          f"{previous['bed_id']} → {current['bed_id']}. Emitido ADT^A02 y actualizado Encounter.",
                          "admissions", "success")
        await self.emit({"type": "beds", "data": self.store.get_beds()})
        return {"ok": True, "previous_bed": previous, "current_bed": current,
                "message": message, "cleaning_task": cleaning_task}

    def create_incident_postmortem(self, incident_id: str) -> dict[str, Any] | None:
        incident = self.store.get_incident(incident_id)
        if not incident:
            return None
        existing = self.store.get_postmortem(incident_id)
        if existing:
            return existing
        metadata = incident.get("metadata") or {}
        review = incident.get("review") or metadata.get("collaboration") or {}
        timeline = [{"timestamp": incident.get("created_at"), "stage": "created",
                     "detail": incident.get("description", "Incidencia registrada.")}]
        if review:
            timeline.append({"timestamp": metadata.get("reviewed_at") or incident.get("updated_at"), "stage": "peer_review",
                             "detail": review.get("review_rationale") or review.get("rationale") or "Revisión entre departamentos."})
        if metadata.get("human_decision"):
            decision = metadata["human_decision"]
            timeline.append({"timestamp": decision.get("timestamp"), "stage": "human_decision",
                             "detail": f"Decisión: {decision.get('decision')}. {decision.get('comment', '')}".strip()})
        timeline.append({"timestamp": metadata.get("resolved_at") or incident.get("updated_at"), "stage": "closure",
                         "detail": f"Estado final: {incident.get('status')}."})
        findings = [f"Severidad: {incident.get('severity')}.",
                    f"Agente responsable: {incident.get('assigned_agent') or 'No asignado'}.",
                    f"Revisor: {incident.get('reviewer_agent') or 'No asignado'}."]
        if metadata.get("duplicate_test"):
            evidence = metadata["duplicate_test"]
            findings.append(f"Prueba de duplicidad: MSA-{evidence.get('ack_code', 'desconocido')} para MSH-10 {evidence.get('control_id', 'N/D')}.")
            if evidence.get("message_id"):
                findings.append(f"Registro de evidencia HL7 local: {evidence['message_id']}.")
        if metadata.get("validation_evidence"):
            findings.extend(metadata["validation_evidence"].get("errors", []))
        if review.get("review_rationale") or review.get("rationale"):
            findings.append(review.get("review_rationale") or review.get("rationale"))
        actions = [incident.get("recommendation") or "Documentar evidencias y mantener trazabilidad de la resolución."]
        if incident.get("status") == "rejected":
            actions.append("La respuesta propuesta fue rechazada por Dirección; mantener la incidencia en seguimiento y revisar una alternativa.")
        else:
            actions.append("Verificar en una prueba posterior que la medida correctiva evita la recurrencia.")
        return self.store.create_postmortem(
            incident_id, incident.get("title", "Informe de incidencia"),
            f"Incidencia {incident.get('title')} finalizada con estado {incident.get('status')}. "
            f"La investigación fue asignada a {incident.get('assigned_agent')} y revisada por {incident.get('reviewer_agent')}.",
            incident.get("status", "unknown"), timeline, findings, actions)

    @staticmethod
    def _normalize_datetime(value: Any) -> str:
        from datetime import datetime, timezone
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("La fecha debe incluir zona horaria. La interfaz envía timestamps ISO 8601.")
        return parsed.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

    async def create_appointment(self, data: dict[str, Any]) -> dict[str, Any]:
        patient_id = str(data["patient_id"])
        practitioner_id = str(data.get("practitioner_id", "DR-0001"))
        location_id = str(data.get("location_id", "CONSULT-01"))
        start = self._normalize_datetime(data["start"])
        end = self._normalize_datetime(data["end"])
        if end <= start:
            raise ValueError("La hora de fin debe ser posterior a la hora de inicio.")
        if not self.store.get_resource("Patient", patient_id):
            raise ValueError(f"No existe el paciente {patient_id} en el repositorio FHIR local.")
        if not self.store.get_resource("Practitioner", practitioner_id):
            raise ValueError(f"No existe el profesional {practitioner_id}.")
        if not self.store.get_resource("Location", location_id):
            raise ValueError(f"No existe la ubicación {location_id}.")
        appointment_id = f"APT-{uuid.uuid4().hex[:8].upper()}"
        appointment_context = {"appointment_id": appointment_id, "patient_id": patient_id,
                               "practitioner_id": practitioner_id, "location_id": location_id,
                               "start": start, "end": end, "reason": str(data.get("reason", "Consulta programada"))[:160]}
        await self._agent_cycle("admissions", "appointment", "Comprobar identidad, datos de citación y disponibilidad de la franja solicitada.", appointment_context, "admisiones")
        await self._agent_cycle("doctor", "appointment_review", "Confirmar que la agenda profesional y la sala pueden atender la cita simulada.", appointment_context, "urgencias")
        appointment = {
            "appointment_id": appointment_id, "patient_id": patient_id,
            "practitioner_id": practitioner_id, "location_id": location_id,
            "start": start, "end": end, "status": "booked",
            "reason": str(data.get("reason", "Consulta programada"))[:160],
            "source_message_id": None,
        }
        self.store.create_appointment(appointment)
        raw = build_siu_s12(patient_id, appointment_id, practitioner_id, location_id,
                            start, end, appointment["reason"], self._message_id(f"SIU12-{appointment_id}"))
        try:
            message = await self._send_hl7(raw, "Agenda")
        except Exception:
            self.store.update_appointment(appointment_id, status="cancelled")
            raise
        appointment["source_message_id"] = message["id"]
        self.store.update_appointment(appointment_id, source_message_id=message["id"])
        resource = map_siu_to_appointment(raw, self.mapper)
        saved = await self._save_fhir(resource, message["id"])
        await self._event("appointments", "Cita programada", f"{appointment_id} · {start} · {appointment['reason']}", "admissions", "success")
        await self.emit({"type": "appointments", "data": self.store.get_appointments()})
        return {"ok": True, "appointment": self.store.get_appointment(appointment_id), "resource": saved}

    async def reschedule_appointment(self, appointment_id: str, start_value: Any, end_value: Any) -> dict[str, Any]:
        if appointment_id.startswith("APT-T"):
            return {"ok":False,"error":"La cita pertenece al turno simulado."}
        current = self.store.get_appointment(appointment_id)
        if not current:
            return {"ok": False, "error": "No se encuentra la cita."}
        if current["status"] != "booked":
            return {"ok": False, "error": "Solo se pueden reprogramar citas reservadas."}
        start, end = self._normalize_datetime(start_value), self._normalize_datetime(end_value)
        if end <= start:
            raise ValueError("La hora de fin debe ser posterior a la hora de inicio.")
        await self._agent_cycle("admissions", "appointment", "Revisar la reprogramación y comprobar que el paciente mantiene una única cita activa en esa franja.",
                                {"appointment_id": appointment_id, "patient_id": current["patient_id"], "start": start, "end": end}, "admisiones")
        await self._agent_cycle("doctor", "appointment_review", "Confirmar la disponibilidad de la nueva franja profesional.",
                                {"appointment_id": appointment_id, "practitioner_id": current["practitioner_id"], "location_id": current["location_id"], "start": start, "end": end}, "urgencias")
        updated = self.store.update_appointment(appointment_id, start=start, end=end)
        raw = build_siu_s13(current["patient_id"], appointment_id, current["practitioner_id"],
                            current["location_id"], start, end, current["reason"], self._message_id(f"SIU13-{appointment_id}"))
        try:
            message = await self._send_hl7(raw, "Agenda")
        except Exception:
            self.store.update_appointment(appointment_id, start=current["start"], end=current["end"])
            raise
        self.store.update_appointment(appointment_id, source_message_id=message["id"])
        saved = await self._save_fhir(map_siu_to_appointment(raw, self.mapper), message["id"])
        await self._event("appointments", "Cita reprogramada", f"{appointment_id} · nueva fecha {start}", "admissions", "success")
        await self.emit({"type": "appointments", "data": self.store.get_appointments()})
        return {"ok": True, "appointment": self.store.get_appointment(appointment_id), "resource": saved}

    async def cancel_appointment(self, appointment_id: str) -> dict[str, Any]:
        if appointment_id.startswith("APT-T"):
            return {"ok":False,"error":"La cita pertenece al turno simulado."}
        current = self.store.get_appointment(appointment_id)
        if not current:
            return {"ok": False, "error": "No se encuentra la cita."}
        if current["status"] == "cancelled":
            return {"ok": True, "appointment": current, "already_cancelled": True}
        await self._agent_cycle("admissions", "appointment", "Verificar la solicitud de cancelación y comprobar que la cita sigue reservada.",
                                {"appointment_id": appointment_id, "patient_id": current["patient_id"], "status": current["status"]}, "admisiones")
        raw = build_siu_s14(current["patient_id"], appointment_id, current["practitioner_id"],
                            current["location_id"], current["start"], current["end"], current["reason"], self._message_id(f"SIU14-{appointment_id}"))
        message = await self._send_hl7(raw, "Agenda")
        self.store.update_appointment(appointment_id, status="cancelled", source_message_id=message["id"])
        saved = await self._save_fhir(map_siu_to_appointment(raw, self.mapper), message["id"])
        await self._event("appointments", "Cita cancelada", f"{appointment_id} · SIU^S14 transmitido.", "admissions", "warning")
        await self.emit({"type": "appointments", "data": self.store.get_appointments()})
        return {"ok": True, "appointment": self.store.get_appointment(appointment_id), "resource": saved}

    async def inject_incident(self, incident_type: str, description: str = "") -> dict[str, Any]:
        spec = INCIDENT_CATALOG.get(incident_type)
        if not spec:
            raise ValueError("Tipo de incidencia no reconocido.")
        details = (description or spec["title"]).strip()[:500]
        incident = self.store.add_incident(
            incident_type=incident_type, severity=spec["severity"], title=spec["title"],
            description=details, assigned_agent=spec["agent"], reviewer_agent=spec["reviewer"],
            metadata={"requires_approval": spec["requires_approval"]}, workflow_id=self.workflow_id,
        )
        await self._event("incident", f"Nueva incidencia: {incident['title']}", details,
                          spec["agent"], "warning" if spec["severity"] in {"high", "critical"} else "info")
        task = asyncio.create_task(self._process_incident_guarded(incident["incident_id"]))
        self.incident_tasks.add(task)
        task.add_done_callback(self.incident_tasks.discard)
        await self.emit({"type": "incident", "data": incident})
        return incident

    async def _process_incident_guarded(self, incident_id: str) -> None:
        try:
            await self._process_incident(incident_id)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            incident = self.store.get_incident(incident_id)
            if incident:
                self.store.update_incident(incident_id, status="error",
                                           metadata={**(incident.get("metadata") or {}),
                                                     "processing_error": str(exc)[:240]})
            await self._event("system", "Error al procesar incidencia", str(exc)[:240], "supervisor", "error")
            await self.emit({"type": "incident", "data": self.store.get_incident(incident_id)})

    def _incident_recommendation(self, incident_type: str, context: dict[str, Any]) -> str:
        recommendations = {
            "duplicate_hl7": "Conservar el primer procesamiento y rechazar la repetición mediante control de MSH-10; no volver a crear recursos FHIR.",
            "lab_delay": "Escalar la demora al laboratorio, verificar el estado de la muestra y comunicar al equipo solicitante que el resultado sigue pendiente.",
            "bed_capacity": "Priorizar la revisión de camas en limpieza, validar altas pendientes y mantener los ingresos no asignados en una cola visible hasta disponer de capacidad segura.",
            "identity_mismatch": "Poner el registro afectado en revisión, conservar ambos identificadores y evitar fusiones automáticas hasta confirmar la identidad.",
            "fhir_validation": "Retener el recurso no válido, conservar el payload original y corregir el mapping antes de publicar una nueva versión.",
            "system_outage": "Activar el procedimiento local de continuidad, verificar alcance y dependencias, y no reintentar operaciones no idempotentes hasta confirmar la recuperación.",
        }
        return recommendations.get(incident_type, "Investigar la incidencia y documentar evidencias antes de ejecutar cambios.")

    async def _process_incident(self, incident_id: str) -> None:
        incident = self.store.get_incident(incident_id)
        if not incident:
            return
        spec = INCIDENT_CATALOG[incident["incident_type"]]
        agent_id = spec["agent"]
        reviewer_id = spec["reviewer"]
        self.store.update_incident(incident_id, status="investigating")
        await self.emit({"type": "incident", "data": self.store.get_incident(incident_id)})
        await self._update_agent(agent_id, "working", AGENT_PROFILES[agent_id]["location"],
                                 f"Investigar: {incident['title']}")
        force_disagreement = incident["incident_type"] in {"bed_capacity", "identity_mismatch", "system_outage"}
        context = {"incident_id": incident_id, "incident_type": incident["incident_type"],
                   "description": incident["description"], "severity": incident["severity"],
                   "force_disagreement": force_disagreement,
                   "human_review_on_disagreement": True,
                   "available_beds": sum(1 for bed in self.store.get_beds() if bed["status"] == "available"),
                   "requires_approval": spec["requires_approval"]}
        task_type = f"incident_{incident['incident_type']}"
        result = await self._agent_cycle(agent_id, task_type,
                                         f"Investigar la incidencia {incident['title']}: {incident['description']}",
                                         context, AGENT_PROFILES[agent_id]["location"])
        recommendation = self._incident_recommendation(incident["incident_type"], context)
        review = result.get("review") or {}
        metadata = dict(incident.get("metadata") or {})
        metadata.update({"reviewed_at": utc_now(),
                         "collaboration": {"primary_agent": agent_id, "reviewer_agent": reviewer_id,
                                            "review_decision": review.get("decision"),
                                            "review_rationale": review.get("rationale"),
                                            "graph_requires_human_review": bool(result.get("result", {}).get("requires_human_review"))}})

        if incident["incident_type"] == "duplicate_hl7":
            existing = self.store.get_messages(1)
            if existing:
                raw = existing[-1]["raw"]
            else:
                raw = build_adt_a01("P-SYNTH-009", "DEMO", "DUPLICADO", "19800101",
                                    "E-SYNTH-009", "MED^201^1^HOSP", f"DUP-{uuid.uuid4().hex[:8].upper()}")
            validation = validate_message(raw)
            first_ack_info = None
            if not existing:
                first_ack_info = parse_ack(await self.mllp.send(raw))
            ack = await self.mllp.send(raw)
            ack_info = parse_ack(ack)
            duplicate_record = self.store.add_message({
                "direction": "outbound", "message_type": message_type(raw), "control_id": control_id(raw),
                "source": "Inyector de incidencias", "status": "duplicate" if ack_info.get("code") == "AR" else "accepted",
                "raw": raw, "ack": ack, "validation": validation, "workflow_id": incident.get("workflow_id"),
            })
            metadata["duplicate_test"] = {"first_ack_code": first_ack_info.get("code") if first_ack_info else "already_registered",
                                           "ack_code": ack_info.get("code"), "message_id": duplicate_record["id"],
                                           "control_id": control_id(raw)}
            await self.emit({"type": "message", "data": duplicate_record})
            await self._event("incident", "Control de duplicados ejecutado",
                              f"Reenvío de MSH-10 {control_id(raw)}: MSA-{ack_info.get('code', '??')}.",
                              "interop", "success" if ack_info.get("code") == "AR" else "warning")

        elif incident["incident_type"] == "lab_delay":
            await self._pause(0.35)
            metadata["delay_review"] = {"simulated_delay_seconds": 0.35,
                                         "result_state": "received_after_delay", "action": "escalated_to_lab"}

        elif incident["incident_type"] == "fhir_validation":
            invalid_resource = {"resourceType": "Observation", "id": f"OBS-INVALID-{incident_id}"}
            validation = validate_fhir_resource(invalid_resource)
            metadata["validation_evidence"] = validation
            await self._event("incident", "Validación FHIR detecta campos obligatorios ausentes",
                              "; ".join(validation.get("errors", [])), "interop", "warning")

        self.store.update_incident(incident_id, recommendation=recommendation, review=metadata["collaboration"],
                                   metadata=metadata)

        needs_human = bool(spec["requires_approval"] or result.get("result", {}).get("requires_human_review"))
        if needs_human:
            approval_description = (
                f"Incidencia: {incident['description']}\n\n"
                f"Propuesta coordinada: {recommendation}\n\n"
                f"Revisión por pares ({reviewer_id}): {review.get('rationale', 'Requiere supervisión humana.')}\n\n"
                "La aprobación autoriza únicamente la respuesta dentro del simulador."
            )
            approval = self.store.add_approval(
                f"Autorizar respuesta: {incident['title']}", approval_description,
                f"{AGENT_PROFILES[agent_id]['name']} · {AGENT_PROFILES[agent_id]['department']}",
                incident.get("workflow_id"), incident_id=incident_id, thread_id=f"incident:{incident_id}",
            )
            if self.approval_graph.available:
                await asyncio.to_thread(self.approval_graph.request, f"incident:{incident_id}", approval)
            self.store.update_incident(incident_id, status="waiting_approval", approval_id=approval["id"])
            self.store.add_mail(AGENT_PROFILES[agent_id]["name"], "Dirección",
                                f"Decisión requerida: {incident['title']}", recommendation, approval["id"])
            await self._update_agent(agent_id, "waiting", "direccion", "Esperando decisión de Dirección",
                                     "He enviado la propuesta y necesito autorización.")
            await self._event("approval", "Incidencia escalada a Dirección",
                              f"{incident['title']}: {recommendation}", agent_id, "warning")
            await self.emit({"type": "approval", "data": approval})
            await self.emit({"type": "mail", "data": self.store.get_mail()[0]})
        else:
            metadata["resolved_at"] = utc_now()
            self.store.update_incident(incident_id, status="resolved", metadata=metadata)
            await self._update_agent(agent_id, "idle", AGENT_PROFILES[agent_id]["location"], "Disponible")
            await self._event("incident", "Incidencia resuelta", recommendation, agent_id, "success")
            report = self.create_incident_postmortem(incident_id)
            if report:
                await self.emit({"type": "postmortem", "data": report})
        await self.emit({"type": "incident", "data": self.store.get_incident(incident_id)})

    def _create_demo_patient_journeys(self) -> list[dict[str, Any]]:
        workflow_id = self.workflow_id or "WF-DEMO"
        journeys = [self.store.create_patient_journey(
            f"JNY-{workflow_id}-MAIN", self.patient_id, "Alex García",
            "Ingreso hospitalario", "Preparando admisión", "entrada",
            status="in_progress", progress=3, source="FHIR + HL7", workflow_id=workflow_id)]
        demo = [
            ("SIM-URG-01", "Paciente urgencias 01", "Urgencias"),
            ("SIM-AMB-02", "Paciente consulta 02", "Consulta externa"),
            ("SIM-ING-03", "Paciente ingreso 03", "Ingreso programado"),
        ]
        for patient_id, display_name, visit_type in demo:
            journeys.append(self.store.create_patient_journey(
                f"JNY-{workflow_id}-{patient_id}", patient_id, display_name,
                visit_type, "En espera de llegada", "entrada",
                status="queued", progress=0, source="Tráfico demostrativo", workflow_id=workflow_id))
        return journeys

    async def _update_patient_journey(self, journey_id: str, stage: str, location: str,
                                      progress: int, status: str = "in_progress",
                                      emit_event: bool = True) -> dict[str, Any] | None:
        journey = self.store.update_patient_journey(
            journey_id, current_stage=stage, location=location, progress=progress, status=status)
        if journey:
            await self.emit({"type": "patient_journeys", "data": self.store.get_patient_journeys()})
            if emit_event:
                await self._event(
                    "patient_flow", f"{journey['display_name']} · {stage}",
                    f"Circuito {journey['visit_type']} · ubicación: {location} · progreso {journey['progress']}%.",
                    severity="success" if status == "completed" else "info")
        return journey

    async def _run_one_visual_patient_flow(self, journey_id: str, stages: list[tuple[str, str, int]],
                                           initial_delay: float = 0.0) -> None:
        if initial_delay:
            await asyncio.sleep(initial_delay)
        delay = max(1.7, min(3.2, self.step_delay * 2.2))
        for index, (stage, location, progress) in enumerate(stages):
            status = "completed" if index == len(stages) - 1 else "in_progress"
            await self._update_patient_journey(journey_id, stage, location, progress, status)
            if status != "completed":
                await asyncio.sleep(delay)

    async def _run_visual_patient_flows(self) -> None:
        """Three synthetic, persisted traffic journeys for the visual layer only.

        They create traceable demo events but do not alter FHIR resources, beds, stock or HL7.
        The main patient journey is separately linked to the real synthetic FHIR/HL7 workflow.
        """
        workflow_id = self.workflow_id or "WF-DEMO"
        flows = [
            (f"JNY-{workflow_id}-SIM-URG-01", [
                ("Entrada principal", "entrada", 5), ("Triaje de urgencias", "urgencias", 22),
                ("Valoración médica", "consultas", 42), ("Pruebas diagnósticas", "laboratorio", 62),
                ("Observación", "hospitalizacion", 82), ("Alta y salida", "salida", 100),
            ], 0.8),
            (f"JNY-{workflow_id}-SIM-AMB-02", [
                ("Entrada principal", "entrada", 5), ("Admisión", "admisiones", 25),
                ("Consulta externa", "consultas", 55), ("Dispensación", "farmacia", 82),
                ("Salida", "salida", 100),
            ], 2.8),
            (f"JNY-{workflow_id}-SIM-ING-03", [
                ("Entrada principal", "entrada", 5), ("Admisión", "admisiones", 20),
                ("Ingreso en planta", "hospitalizacion", 45), ("Muestra en laboratorio", "laboratorio", 65),
                ("Tratamiento", "hospitalizacion", 84), ("Alta y salida", "salida", 100),
            ], 4.8),
        ]
        try:
            await asyncio.gather(*[
                self._run_one_visual_patient_flow(journey_id, stages, delay)
                for journey_id, stages, delay in flows
            ])
        except asyncio.CancelledError:
            raise

    async def start_demo(self) -> dict[str, Any]:
        if self.shift.active:
            return {"started": False, "reason": "Hay un turno abierto."}
        if self.shift.data:
            await self.shift.stop(True)
        if self.task and not self.task.done():
            return {"started": False, "reason": "La simulación ya está en ejecución."}
        if self.active_demo_agent_id:
            await self._update_agent(self.active_demo_agent_id, "idle", task="Disponible")
        self.active_demo_agent_id = None
        self.workflow_id = f"WF-{uuid.uuid4().hex[:6].upper()}"
        # Pharmacy reservations are durable across simulation resets, so each run needs a fresh order ID.
        self.medication_order_id = f"MED-{uuid.uuid4().hex[:8].upper()}"
        self.pending_approval_event = None
        self.pending_approval_result = None
        self.store.set_simulation(status="running", scenario="Ingreso, analítica, farmacia y alta", started_at=utc_now(),
                                  finished_at=None, current_step="Admisión")
        self._create_demo_patient_journeys()
        await self.emit({"type": "patient_journeys", "data": self.store.get_patient_journeys()})
        if self.patient_flow_task and not self.patient_flow_task.done():
            self.patient_flow_task.cancel()
        self.patient_flow_task = asyncio.create_task(self._run_visual_patient_flows(), name="hospital-visual-patient-flows")
        self.task = asyncio.create_task(self._run_demo())
        await self.emit({"type": "simulation", "data": self.store.get_simulation()})
        return {"started": True, "workflow_id": self.workflow_id}

    async def _pause(self, seconds: float | None = None) -> None:
        await asyncio.sleep(self.step_delay if seconds is None else seconds)

    async def _run_demo(self) -> None:
        try:
            await self._event("system", "Simulación iniciada", f"Escenario de ingreso, analítica y farmacia · {self.workflow_id}", severity="success")
            self.store.set_simulation(current_step="Ingreso hospitalario")
            await self._update_patient_journey(f"JNY-{self.workflow_id}-MAIN", "Admisión y registro", "admisiones", 12, emit_event=False)
            await self._agent_cycle("admissions", "admission", "Registrar el ingreso administrativo del paciente ficticio P-000124 y abrir un episodio.",
                                    {"patient_id": self.patient_id}, "admisiones", retain_activity=True)
            await self._pause()
            bed = self.store.allocate_bed(self.patient_id, self.encounter_id)
            if not bed:
                raise RuntimeError("No hay camas disponibles para el ingreso simulado.")
            self.bed_id = bed["bed_id"]
            await self._update_patient_journey(f"JNY-{self.workflow_id}-MAIN", f"Ingreso en planta · {bed['bed_id']}", "hospitalizacion", 30, emit_event=False)
            await self._save_bed_location(bed, "occupied")
            await self.emit({"type": "beds", "data": self.store.get_beds()})
            location = f"{bed['ward_code']}^{bed['room']}^{bed['bed_number']}^HOSP"
            adt = build_adt_a01(self.patient_id, "GARCIA", "ALEX", "19620101", self.encounter_id, location, self._message_id("ADT01"))
            adt_message = await self._send_hl7(adt, "Admisiones")
            for resource in map_adt_a01(adt, self.encounter_id, self.mapper):
                await self._save_fhir(resource, adt_message["id"])
            await self._pause()

            self.store.set_simulation(current_step="Solicitud de analítica")
            await self._update_patient_journey(f"JNY-{self.workflow_id}-MAIN", "Valoración y solicitud de analítica", "hospitalizacion", 40, emit_event=False)
            await self._agent_cycle("doctor", "order", "Solicitar una analítica de hemograma completo para el episodio activo.",
                                    {"patient_id": self.patient_id, "encounter_id": self.encounter_id}, "urgencias", retain_activity=True)
            await self._pause()
            orm = build_orm_o01(self.patient_id, self.encounter_id, self.order_id, self._message_id("ORM01"))
            orm_message = await self._send_hl7(orm, "Consultas")
            await self._save_fhir(map_orm_o01(orm, self.encounter_id, self.mapper), orm_message["id"])
            await self._pause()

            self.store.set_simulation(current_step="Recogida de muestra")
            await self._update_patient_journey(f"JNY-{self.workflow_id}-MAIN", "Recogida de muestra", "hospitalizacion", 52, emit_event=False)
            await self._agent_cycle("nurse", "collection", "Recoger la muestra simulada y registrar su identificador para el laboratorio.",
                                    {"patient_id": self.patient_id, "specimen_id": self.specimen_id}, "hospitalizacion", retain_activity=True)
            await self._pause()
            await self._save_fhir(create_specimen(self.patient_id, self.specimen_id), None)
            await self._pause()

            self.store.set_simulation(current_step="Procesamiento de laboratorio")
            await self._update_patient_journey(f"JNY-{self.workflow_id}-MAIN", "Muestra procesándose", "hospitalizacion", 64, emit_event=False)
            await self._agent_cycle("lab", "lab_result", "Procesar el hemograma simulado y emitir los resultados estructurados.",
                                    {"order_id": self.order_id, "specimen_id": self.specimen_id}, "laboratorio", retain_activity=True)
            await self._pause(1.3)
            oru = build_oru_r01(self.patient_id, self.order_id, self.specimen_id, self._message_id("ORU01"), encounter_id=self.encounter_id)
            oru_message = await self._send_hl7(oru, "Laboratorio")
            for resource in map_oru_r01(oru, self.encounter_id, self.specimen_id, self.mapper):
                await self._save_fhir(resource, oru_message["id"])
            service_request = self.store.get_resource("ServiceRequest", self.order_id)
            if service_request:
                completed_request = dict(service_request["resource"])
                completed_request["status"] = "completed"
                await self._save_fhir(completed_request, oru_message["id"])
            await self._pause()

            self.store.set_simulation(current_step="Validación y dispensación de farmacia")
            await self._update_patient_journey(f"JNY-{self.workflow_id}-MAIN", "Validación y dispensación", "hospitalizacion", 76, emit_event=False)
            await self._agent_cycle("pharmacy", "pharmacy", "Revisar la solicitud farmacéutica ficticia, comprobar existencias simuladas y registrar la dispensación autorizada del escenario.",
                                    {"patient_id": self.patient_id, "encounter_id": self.encounter_id, "medication_order_id": self.medication_order_id}, "farmacia", retain_activity=True)
            reservation = None
            if self.pharmacy is not None:
                try:
                    reservation = self.pharmacy.reserve("H24-001", 1, self.medication_order_id, self.patient_id, self.encounter_id)
                    await self._event("pharmacy", "Existencias reservadas",
                                      f"Reserva {reservation['reservation_id']} · H24-001 · 1 unidad para {self.medication_order_id}.",
                                      "pharmacy", "success")
                    await self.emit({"type": "pharmacy", "data": self.pharmacy.get_inventory()})
                except (ValueError, KeyError) as exc:
                    self.store.add_mail("Pablo · Farmacia", "Dirección", "Dispensación bloqueada por falta de existencias",
                                        f"No se puede continuar con la orden {self.medication_order_id}: {exc}. Reponga inventario y reinicie el escenario.")
                    await self._event("pharmacy", "Dispensación bloqueada", str(exc), "pharmacy", "warning")
                    raise RuntimeError(f"Farmacia no puede dispensar: {exc}") from exc
            await self._pause()
            rde = build_rde_o11(self.patient_id, self.encounter_id, self.medication_order_id, self._message_id("RDE01"))
            rde_message = await self._send_hl7(rde, "Farmacia")
            await self._save_fhir(map_rde_o11(rde, self.encounter_id, self.mapper), rde_message["id"])
            await self._pause()
            rds = build_rds_o13(self.patient_id, self.encounter_id, self.medication_order_id, self._message_id("RDS01"))
            rds_message = await self._send_hl7(rds, "Farmacia")
            await self._save_fhir(map_rds_o13(rds, self.encounter_id, self.medication_order_id, self.mapper), rds_message["id"])
            if reservation and self.pharmacy is not None:
                dispensed = self.pharmacy.dispense(reservation["reservation_id"])
                await self._event("pharmacy", "Dispensación confirmada",
                                  f"Orden {dispensed['order_id']} · reserva {dispensed['reservation_id']} · stock actualizado.",
                                  "pharmacy", "success")
                await self.emit({"type": "pharmacy", "data": self.pharmacy.get_inventory()})
            await self._pause()

            self.store.set_simulation(current_step="Auditoría del episodio")
            await self._update_patient_journey(f"JNY-{self.workflow_id}-MAIN", "Auditoría del episodio", "hospitalizacion", 88, emit_event=False)
            await self._agent_cycle("interop", "interop", "Comprobar que los mensajes HL7 y los recursos FHIR del episodio están relacionados.",
                                    {"workflow_id": self.workflow_id, "patient_id": self.patient_id}, "interoperabilidad", retain_activity=True)
            await self._agent_cycle("auditor", "interop", "Verificar trazabilidad y consistencia del expediente simulado antes de solicitar el cierre.",
                                    {"workflow_id": self.workflow_id, "resource_count": len(self.store.get_resources())}, "interoperabilidad", retain_activity=True)
            await self._pause()

            # Release the last operational specialist before handing control to the director.
            if self.active_demo_agent_id:
                await self._update_agent(self.active_demo_agent_id, "idle", task="Disponible")
                self.active_demo_agent_id = None
            # Human-in-the-loop: administrative closure is deliberately gated by the user.
            self.store.set_simulation(status="waiting_approval", current_step="Esperando autorización de dirección")
            await self._update_patient_journey(f"JNY-{self.workflow_id}-MAIN", "Pendiente de autorización de alta", "hospitalizacion", 94, "waiting_approval", emit_event=False)
            self.pending_approval_event = asyncio.Event()
            approval = self.store.add_approval(
                "Autorizar cierre administrativo del episodio",
                "La analítica simulada se ha recibido y el episodio está trazado en HL7 y FHIR. "
                "Admisiones solicita autorización para emitir ADT^A03 y marcar el Encounter como finished. "
                "Esta aprobación afecta exclusivamente al flujo administrativo de la simulación.",
                "Lucía · Admisiones", self.workflow_id, thread_id=self.workflow_id,
            )
            if self.approval_graph.available:
                # LangGraph pauses at interrupt() and stores the thread checkpoint until the user resumes it.
                await asyncio.to_thread(self.approval_graph.request, self.workflow_id, approval)
            self.store.add_mail("Lucía · Admisiones", "Dirección", "Autorización pendiente: cierre de episodio",
                                "Director/a: el expediente simulado está completo. Necesitamos su autorización para emitir ADT^A03 y cerrar el episodio. Consulte la bandeja de Dirección.", approval["id"])
            await self._update_agent("admissions", "waiting", "direccion", "Solicitando autorización de cierre", "Necesito su aprobación para cerrar el episodio.")
            await self._event("approval", "Se requiere autorización de dirección", approval["description"], "admissions", "warning")
            await self.emit({"type": "approval", "data": approval})
            await self.emit({"type": "mail", "data": self.store.get_mail()[0]})
            await self.emit({"type": "simulation", "data": self.store.get_simulation()})
            await self.pending_approval_event.wait()

            if self.pending_approval_result and self.pending_approval_result.get("decision") == "approve":
                await self._event("approval", "Cierre administrativo autorizado", "Dirección ha aprobado la emisión del evento ADT^A03.", "supervisor", "success")
                self.store.set_simulation(current_step="Cierre administrativo")
                await self._update_agent("admissions", "working", "admisiones", "Registrar el alta administrativa autorizada")
                await self._pause()
                a03 = build_adt_a03(self.patient_id, self.encounter_id, self._message_id("ADT03"))
                a03_message = await self._send_hl7(a03, "Admisiones")
                encounter_record = self.store.get_resource("Encounter", self.encounter_id)
                if encounter_record:
                    await self._save_fhir(close_encounter(encounter_record["resource"]), a03_message["id"])
                released = self.store.release_beds_for_encounter(self.encounter_id, "cleaning")
                for released_bed in released:
                    await self._save_bed_location(released_bed, "cleaning", a03_message["id"])
                await self.emit({"type": "beds", "data": self.store.get_beds()})
                await self._event("system", "Episodio cerrado", "El Encounter ha pasado a estado finished. La cama queda pendiente de limpieza.", "supervisor", "success")
                self.store.set_simulation(status="completed", current_step="Escenario completado", finished_at=utc_now())
                await self._update_patient_journey(f"JNY-{self.workflow_id}-MAIN", "Alta autorizada · salida del hospital", "salida", 100, "completed")
            else:
                await self._event("approval", "Cierre no autorizado", "El episodio permanece abierto para revisión. No se ha emitido ADT^A03.", "supervisor", "warning")
                self.store.set_simulation(status="paused", current_step="Pendiente de revisión", finished_at=utc_now())
                await self._update_patient_journey(f"JNY-{self.workflow_id}-MAIN", "Episodio pendiente de revisión", "hospitalizacion", 94, "paused")
            if self.active_demo_agent_id:
                await self._update_agent(self.active_demo_agent_id, "idle", task="Disponible")
                self.active_demo_agent_id = None
            await self._update_agent("admissions", "idle", "admisiones", "Disponible")
            await self._update_agent("supervisor", "idle", "direccion", "Escenario finalizado")
            await self.emit({"type": "simulation", "data": self.store.get_simulation()})
        except asyncio.CancelledError:
            # Keep a pending director decision durable when the local server shuts down.
            if self.store.get_simulation().get("status") != "waiting_approval":
                if self.active_demo_agent_id:
                    await self._update_agent(self.active_demo_agent_id, "idle", task="Disponible")
                    self.active_demo_agent_id = None
                self.store.set_simulation(status="idle", current_step="Simulación detenida")
            raise
        except Exception as exc:
            if self.active_demo_agent_id:
                await self._update_agent(self.active_demo_agent_id, "idle", task="Disponible")
                self.active_demo_agent_id = None
            await self._event("system", "Error en la simulación", str(exc)[:300], "supervisor", "error")
            self.store.set_simulation(status="error", current_step="Error", finished_at=utc_now())
            await self._update_patient_journey(f"JNY-{self.workflow_id}-MAIN", "Circuito interrumpido por error", "hospitalizacion", 90, "error", emit_event=False)
            await self.emit({"type": "simulation", "data": self.store.get_simulation()})

    async def _resume_main_approval_after_restart(self, approval: dict[str, Any], decision: str,
                                                  comment: str = "") -> None:
        """Complete the demo's final step after a process restart with a durable pending approval."""
        self.workflow_id = approval.get("workflow_id") or self.workflow_id
        self.store.set_simulation(status="running", current_step="Recuperando cierre administrativo")
        if decision == "approve":
            encounter_record = self.store.get_resource("Encounter", self.encounter_id)
            if not encounter_record:
                self.store.set_simulation(status="error", current_step="No se pudo recuperar el Encounter", finished_at=utc_now())
                await self._event("system", "Recuperación de aprobación fallida",
                                  "No se encuentra el Encounter que debía cerrarse.", "supervisor", "error")
                return
            patient_ref = encounter_record["resource"].get("subject", {}).get("reference", "Patient/P-000124")
            self.patient_id = patient_ref.split("/", 1)[-1]
            a03 = build_adt_a03(self.patient_id, self.encounter_id, self._message_id("ADT03-RECOVERED"))
            a03_message = await self._send_hl7(a03, "Admisiones · recuperación de checkpoint")
            await self._save_fhir(close_encounter(encounter_record["resource"]), a03_message["id"])
            released = self.store.release_beds_for_encounter(self.encounter_id, "cleaning")
            for released_bed in released:
                await self._save_bed_location(released_bed, "cleaning", a03_message["id"])
            await self.emit({"type": "beds", "data": self.store.get_beds()})
            self.store.set_simulation(status="completed", current_step="Escenario completado tras recuperar aprobación", finished_at=utc_now())
            await self._update_patient_journey(f"JNY-{self.workflow_id}-MAIN", "Alta autorizada · salida del hospital", "salida", 100, "completed", emit_event=False)
            await self._event("system", "Cierre recuperado tras reinicio",
                              "La aprobación persistida se ha aplicado y se ha emitido ADT^A03.", "supervisor", "success")
        else:
            self.store.set_simulation(status="paused", current_step="Cierre rechazado tras recuperar aprobación", finished_at=utc_now())
            await self._update_patient_journey(f"JNY-{self.workflow_id}-MAIN", "Episodio pendiente de revisión", "hospitalizacion", 94, "paused", emit_event=False)
            await self._event("approval", "Cierre rechazado tras reinicio",
                              f"Dirección ha rechazado el cierre. {comment}".strip(), "supervisor", "warning")
        await self.emit({"type": "simulation", "data": self.store.get_simulation()})

    async def resolve_approval(self, approval_id: str, decision: str, comment: str = "") -> dict[str, Any]:
        if decision not in {"approve", "reject"}:
            return {"ok": False, "error": "La decisión debe ser approve o reject."}
        if any(c.get("approval")==approval_id for c in self.shift.cases):
            return await self.shift.resolve(approval_id, decision, comment)
        approval = self.store.resolve_approval(approval_id, decision, comment)
        if not approval:
            return {"ok": False, "error": "No se encuentra la solicitud de aprobación o ya fue resuelta."}
        thread_id = approval.get("thread_id") or approval.get("workflow_id") or self.workflow_id
        if self.approval_graph.available and thread_id:
            try:
                await asyncio.to_thread(self.approval_graph.resume, thread_id, decision, comment)
            except Exception as exc:
                await self._event("system", "Aviso de checkpoint LangGraph", str(exc)[:180], "supervisor", "warning")

        incident_id = approval.get("incident_id")
        if incident_id:
            incident = self.store.get_incident(incident_id)
            if incident:
                new_status = "resolved" if decision == "approve" else "rejected"
                self.store.update_incident(incident_id, status=new_status,
                                           metadata={**(incident.get("metadata") or {}),
                                                     "human_decision": {"decision": decision, "comment": comment,
                                                                        "timestamp": utc_now()},
                                                     "resolved_at": utc_now()})
                report = self.create_incident_postmortem(incident_id)
                if report:
                    await self.emit({"type": "postmortem", "data": report})
                assigned = incident.get("assigned_agent")
                if assigned in AGENT_PROFILES:
                    await self._update_agent(assigned, "idle", AGENT_PROFILES[assigned]["location"], "Disponible",
                                             f"Dirección ha {'aprobado' if decision == 'approve' else 'rechazado'} la respuesta.")
                await self._event("incident", "Respuesta de incidencia autorizada" if decision == "approve" else "Respuesta de incidencia rechazada",
                                  f"{incident['title']}. {comment}".strip(), "supervisor",
                                  "success" if decision == "approve" else "warning")
                await self.emit({"type": "incident", "data": self.store.get_incident(incident_id)})
        else:
            self.pending_approval_result = {"decision": decision, "comment": comment}
            if self.pending_approval_event:
                self.pending_approval_event.set()
            elif (self.store.get_simulation().get("status") == "waiting_approval"
                  and (self.task is None or self.task.done())):
                await self._resume_main_approval_after_restart(approval, decision, comment)

        await self._event("approval", "Decisión registrada",
                          f"Dirección ha {'aprobado' if decision == 'approve' else 'rechazado'} la solicitud. {comment}".strip(),
                          "supervisor", "success" if decision == "approve" else "warning")
        await self.emit({"type": "approval", "data": approval})
        return {"ok": True, "approval": approval}

    async def reset(self) -> None:
        await self.shift.stop(True)
        if self.patient_flow_task and not self.patient_flow_task.done():
            self.patient_flow_task.cancel()
            try:
                await self.patient_flow_task
            except asyncio.CancelledError:
                pass
        self.patient_flow_task = None
        if self.task and not self.task.done():
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
        for incident_task in list(self.incident_tasks):
            if not incident_task.done():
                incident_task.cancel()
        if self.incident_tasks:
            await asyncio.gather(*self.incident_tasks, return_exceptions=True)
        self.incident_tasks.clear()
        self.pending_approval_event = None
        self.pending_approval_result = None
        self.workflow_id = None
        self.store.reset()
        self._seed_agents()
        self._seed_base_resources()
        await self._event("system", "Hospital reiniciado", "El entorno de simulación está preparado.", severity="info")
        await self.emit({"type": "simulation", "data": self.store.get_simulation()})

    def _rebuild_agent_learning_memory(self) -> None:
        """Reconcile compact agent memories from the durable outcome event ledger."""
        records = self.store.get_all_agent_memories()
        memories = {item["agent_id"]: dict(item.get("memory") or {}) for item in records}
        for memory in memories.values():
            memory["outcome_stats"] = {}
            memory["experience_by_domain"] = {}
            memory["recent_outcomes"] = []
            memory["recent_tasks"] = [
                item for item in (memory.get("recent_tasks") or [])
                if not str(item.get("task_type") or "").startswith("outcome_")
            ]
        events = self.store.get_agent_learning_events(20000)
        for event in events:
            agent_id = event.get("agent_id")
            if agent_id not in AGENT_PROFILES:
                continue
            memory, _, _ = record_outcome(
                memories.get(agent_id, {}), event_id=event["event_id"], agent_id=agent_id,
                event_type=event["event_type"], outcome=event["outcome"], domain=event["domain"],
                title=event["title"], summary=event["summary"],
                workflow_id=event.get("workflow_id"), created_at=event.get("created_at"),
            )
            memories[agent_id] = memory
        for agent_id, memory in memories.items():
            self.store.save_agent_memory(agent_id, memory)

    def record_agent_outcome(self, agent_id: str, event_type: str, outcome: str,
                             domain: str, title: str, summary: str,
                             reference_id: str, workflow_id: str | None = None) -> dict[str, Any] | None:
        """Record observed results as private agent experience and index them for episodic RAG."""
        if agent_id not in AGENT_PROFILES:
            return None
        try:
            current = self.store.get_agent_memory(agent_id).get("memory", {})
            event_id = f"{reference_id}:{event_type}:{outcome}:{agent_id}"[:140]
            updated, event, added = record_outcome(
                current, event_id=event_id, agent_id=agent_id, event_type=event_type,
                outcome=outcome, domain=domain, title=title, summary=summary,
                workflow_id=workflow_id or reference_id,
            )
            if not added or not event:
                return None
            if not self.store.add_agent_learning_event(event):
                return None
            self.store.save_agent_memory(agent_id, updated)
            self.knowledge_base.index_agent_memory(
                agent_id, f"outcome_{event_type}_{outcome}",
                f"{title} {domain}", f"Resultado {outcome}. {summary}"[:220],
                workflow_id or reference_id, event["created_at"],
            )
            return event
        except Exception:
            # Learning is an auxiliary capability and must never fail an operational task or decision.
            return None

    def agent_learning_profiles(self) -> list[dict[str, Any]]:
        return build_learning_profiles(self.store.get_all_agent_memories(), AGENT_PROFILES)

    async def scan_proactive_signals(self) -> list[dict[str, Any]]:
        """Run deterministic watchers; no LLM call and no operational write."""
        detected = self.proactive_monitor.detect(self.snapshot())
        signals = self.store.sync_agent_signals(detected)
        await self.emit({"type": "proactive_signals", "data": signals})
        return signals

    def snapshot(self) -> dict[str, Any]:
        agent_memories = self.store.get_all_agent_memories()
        missions = self.store.get_agent_missions(50)
        shared_context_by_mission = self.store.get_agent_mission_shared_context_map(
            [mission["mission_id"] for mission in missions])
        for mission in missions:
            mission["shared_context"] = shared_context_by_mission.get(mission["mission_id"], [])
        return {
            "simulation": self.store.get_simulation(),
            "agents": self.store.get_agents(),
            "events": self.store.get_events(70),
            "messages": self.store.get_messages(1200 if self.shift.data.get("arrivals",{}).get("scenario")=="adaptive" else 300),
            "resources": self.store.get_resources(4000 if self.shift.data.get("arrivals",{}).get("scenario")=="adaptive" else 1000),
            "shift": self.shift.snapshot(),
            "approvals": self.store.get_approvals(),
            "agent_messages": self.store.get_agent_messages(100),
            "agent_memories": agent_memories,
            "agent_learning": build_learning_profiles(agent_memories, AGENT_PROFILES),
            "agent_missions": missions,
            "mission_queue": self.store.get_agent_mission_counts(),
            "office_visits": self.store.get_office_visits(50),
            "proactive_signals": self.store.get_agent_signals(100),
            "incidents": self.store.get_incidents(100),
            "mail": self.store.get_mail(),
            "beds": self.store.get_beds(),
            "appointments": self.store.get_appointments(),
            "patient_journeys": self.store.get_patient_journeys(),
            "ward_history": self.store.ward_history(),
            "tasks": self.store.get_work_tasks(),
            "postmortems": self.store.get_postmortems(),
            "pharmacy_inventory": self.pharmacy.get_inventory() if self.pharmacy is not None else [],
            "pharmacy_reservations": self.pharmacy.get_reservations(100) if self.pharmacy is not None else [],
            "pharmacy_movements": self.pharmacy.get_movements(100) if self.pharmacy is not None else [],
            "analytics": self.analytics.overview() if getattr(self, "analytics", None) is not None else {},
            "runtime": {"mode": self.runtime.mode, "model": self.runtime.model,
                        "ollama_available": self.runtime.llm_enabled,
                        "langgraph_available": self.graph.graph is not None,
                        "checkpoint_mode": self.approval_graph.checkpointer_mode,
                        "last_error": self.runtime.last_error},
            "mllp": {"host": self.mllp.host, "port": self.mllp.port,
                     "received_count": self.mllp.received_count,
                     "accepted_count": self.mllp.accepted_count,
                     "rejected_count": self.mllp.rejected_count,
                     "duplicate_count": self.mllp.duplicate_count},
            "mapping": {"active_profile": self.mapper.active_profile, "profiles": self.mapper.list_profiles()},
        }
