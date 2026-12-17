from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from datetime import datetime

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import HOSPITAL_HOST, HOSPITAL_PORT
from .simulator import SimulationManager
from .agents.graph import AGENT_PROFILES
from .agents.workbench import agent_catalog
from .agents.evaluation import summarize_evaluations
from .store import Store
from .v1_features import PharmacyInventory, OperationalAnalytics, SCENARIOS
from .interop.hl7 import compare_messages, build_orm_cancel
from .interop.fhir import build_bundle, revoke_service_request

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
store = Store()
pharmacy = PharmacyInventory(store)
analytics = OperationalAnalytics(store, pharmacy)


class ConnectionManager:
    def __init__(self) -> None:
        self.connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.connections.append(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.connections:
            self.connections.remove(websocket)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        stale: list[WebSocket] = []
        for connection in self.connections:
            try:
                await connection.send_json(payload)
            except Exception:
                stale.append(connection)
        for connection in stale:
            self.disconnect(connection)


connections = ConnectionManager()
manager = SimulationManager(store, connections.broadcast, pharmacy=pharmacy)
manager.analytics = analytics


@asynccontextmanager
async def lifespan(app: FastAPI):
    store.initialize()
    pharmacy.initialize()
    await manager.start()

    async def proactive_watch() -> None:
        while True:
            await asyncio.sleep(60)
            try:
                await manager.scan_proactive_signals()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                store.add_event("agent_monitor", "Error en radar proactivo",
                                str(exc)[:240], "supervisor", "warning")

    watcher = asyncio.create_task(proactive_watch(), name="hospital-proactive-watch")
    try:
        yield
    finally:
        watcher.cancel()
        try:
            await watcher
        except asyncio.CancelledError:
            pass
        await manager.stop()


app = FastAPI(
    title="Hospital 24/7",
    description="Local multi-agent hospital and HL7/FHIR interoperability simulator.",
    version="1.0.0",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=str(FRONTEND)), name="static")


class ApprovalDecision(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")
    comment: str = Field(default="", max_length=500)


class MappingSelection(BaseModel):
    profile_id: str = Field(min_length=1, max_length=80)


class AppointmentCreate(BaseModel):
    patient_id: str = Field(min_length=1, max_length=64)
    practitioner_id: str = Field(default="DR-0001", min_length=1, max_length=64)
    location_id: str = Field(default="CONSULT-01", min_length=1, max_length=64)
    start: datetime
    end: datetime
    reason: str = Field(default="Consulta programada", min_length=2, max_length=160)


class AppointmentReschedule(BaseModel):
    start: datetime
    end: datetime


class IncidentInjection(BaseModel):
    incident_type: str = Field(min_length=3, max_length=50)
    description: str = Field(default="", max_length=500)


class WorkTaskCreate(BaseModel):
    title: str = Field(min_length=3, max_length=140)
    description: str = Field(default="", max_length=800)
    assignee: str = Field(default="nurse", pattern="^(" + "|".join(k for k in AGENT_PROFILES if k not in {"supervisor","auditor"}) + ")$")
    priority: str = Field(default="routine", pattern="^(routine|urgent|asap|stat)$")
    patient_id: str | None = Field(default=None, max_length=64)
    encounter_id: str | None = Field(default=None, max_length=64)
    max_attempts: int = Field(default=3, ge=1, le=10)


class BedTransfer(BaseModel):
    target_bed_id: str = Field(min_length=3, max_length=32)


class PharmacyStockAdjustment(BaseModel):
    item_id: str = Field(min_length=3, max_length=40)
    quantity: int = Field(ne=0, ge=-10000, le=10000)
    reason: str = Field(min_length=3, max_length=300)


class PharmacyReservationCreate(BaseModel):
    item_id: str = Field(min_length=3, max_length=40)
    quantity: int = Field(ge=1, le=1000)
    order_id: str = Field(min_length=3, max_length=100)
    patient_id: str | None = Field(default=None, max_length=64)
    encounter_id: str | None = Field(default=None, max_length=64)


class ServiceRequestCancellation(BaseModel):
    reason: str = Field(default="Cancelación administrativa simulada", min_length=3, max_length=300)


class KnowledgeDocumentCreate(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    content: str = Field(min_length=30, max_length=12000)
    version: str = Field(default="1.0", max_length=20)
    domain: str = Field(default="operations", pattern="^(operations|interop|pharmacy|quality|continuity)$")
    agent_id: str = Field(default="all", pattern="^(all|" + "|".join(AGENT_PROFILES) + ")$")


class AgentMissionCreate(BaseModel):
    title: str = Field(min_length=4, max_length=120)
    objective: str = Field(min_length=12, max_length=1200)
    domain: str = Field(default="operations", pattern="^(operations|interop|pharmacy|quality|continuity)$")
    participants: list[str] = Field(min_length=2, max_length=2)


class AgentMissionDecision(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")
    comment: str = Field(default="", max_length=500)


class OfficeVisitReply(BaseModel):
    message: str = Field(min_length=3, max_length=700)


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return FileResponse(FRONTEND / "favicon.svg", media_type="image/svg+xml")


@app.get("/")
async def index():
    return FileResponse(FRONTEND / "index.html")


@app.get("/api/health")
async def health():
    return {"status": "ok", "application": "Hospital 24/7", "version": "1.0.0"}


@app.get("/api/state")
async def get_state():
    await manager.recover_expired_work_tasks()
    return manager.snapshot()


@app.get("/api/config")
async def get_config():
    return {
        "agent_mode": manager.runtime.mode,
        "ollama_model": manager.runtime.model,
        "ollama_available": manager.runtime.llm_enabled,
        "langgraph_available": manager.graph.graph is not None,
        "checkpoint_mode": manager.approval_graph.checkpointer_mode,
        "mllp_host": manager.mllp.host,
        "mllp_port": manager.mllp.port,
        "local_only": True,
        "mapping_profile": manager.mapper.active_profile,
        "mapping_profiles": manager.mapper.list_profiles(),
        "mllp_stats": {"received": manager.mllp.received_count, "accepted": manager.mllp.accepted_count,
                       "rejected": manager.mllp.rejected_count, "duplicates": manager.mllp.duplicate_count},
    }


@app.get("/api/analytics/overview")
async def analytics_overview():
    return analytics.overview()


@app.get("/api/scenarios")
async def get_scenarios():
    return {"scenarios": SCENARIOS}


@app.post("/api/scenarios/{scenario_id}/start")
async def start_scenario(scenario_id: str):
    scenario = next((item for item in SCENARIOS if item["scenario_id"] == scenario_id), None)
    if not scenario:
        raise HTTPException(status_code=404, detail="Escenario no encontrado.")
    manager.step_delay = float(scenario["step_delay"])
    result = await manager.start_demo()
    if not result.get("started"):
        return result
    store.set_simulation(scenario=scenario["name"])
    if scenario.get("incident_type"):
        async def run_followup() -> None:
            active = manager.task
            if active is not None:
                await active
            await manager.inject_incident(scenario["incident_type"], scenario["incident_description"] or scenario["name"])
        followup = asyncio.create_task(run_followup())
        manager.incident_tasks.add(followup)
        followup.add_done_callback(manager.incident_tasks.discard)
    await manager.emit({"type": "simulation", "data": store.get_simulation()})
    return {**result, "scenario": scenario}


@app.get("/api/pharmacy/inventory")
async def get_pharmacy_inventory():
    return {"items": pharmacy.get_inventory(), "reservations": pharmacy.get_reservations(100), "movements": pharmacy.get_movements(100)}


@app.post("/api/pharmacy/stock")
async def adjust_pharmacy_stock(payload: PharmacyStockAdjustment):
    try:
        item = pharmacy.adjust_stock(payload.item_id, payload.quantity, payload.reason)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await manager._event("pharmacy", "Inventario actualizado",
                         f"{item['item_id']}: stock físico {item['on_hand']}, reservado {item['reserved']}, disponible {item['available']}. Motivo: {payload.reason}",
                         "pharmacy", "success" if payload.quantity > 0 else "warning")
    await manager.emit({"type": "pharmacy", "data": pharmacy.get_inventory()})
    return {"ok": True, "item": item}


@app.post("/api/pharmacy/reservations")
async def create_pharmacy_reservation(payload: PharmacyReservationCreate):
    try:
        reservation = pharmacy.reserve(payload.item_id, payload.quantity, payload.order_id, payload.patient_id, payload.encounter_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await manager._event("pharmacy", "Existencias reservadas",
                         f"{payload.quantity} × {payload.item_id} para la orden {payload.order_id}.", "pharmacy", "success")
    await manager.emit({"type": "pharmacy", "data": pharmacy.get_inventory()})
    return {"ok": True, "reservation": reservation}


@app.post("/api/pharmacy/reservations/{reservation_id}/dispense")
async def dispense_pharmacy_reservation(reservation_id: str):
    try:
        reservation = pharmacy.dispense(reservation_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await manager._event("pharmacy", "Dispensación confirmada",
                         f"Orden {reservation['order_id']} · reserva {reservation_id}.", "pharmacy", "success")
    await manager.emit({"type": "pharmacy", "data": pharmacy.get_inventory()})
    return {"ok": True, "reservation": reservation, "inventory": pharmacy.get_inventory()}


@app.post("/api/pharmacy/reservations/{reservation_id}/cancel")
async def cancel_pharmacy_reservation(reservation_id: str):
    try:
        reservation = pharmacy.cancel(reservation_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await manager._event("pharmacy", "Reserva liberada", f"Orden {reservation['order_id']} · reserva {reservation_id}.", "pharmacy", "warning")
    await manager.emit({"type": "pharmacy", "data": pharmacy.get_inventory()})
    return {"ok": True, "reservation": reservation, "inventory": pharmacy.get_inventory()}


class ShiftStart(BaseModel):
    randomized: bool = False
    cadence: str = "variable"
    seed: int | None = Field(default=None,ge=0,le=999999999)
    scenario: str = "adaptive"
    portal: str = "auto"
    complaint: str = "auto"
    level: int = Field(default=0,ge=0,le=5)
    complexity: str = "varied"
    interactive: bool = False
    longitudinal: bool = False
    count: int = Field(default=12, ge=1, le=24)
    first: int | None = Field(default=None, ge=0, le=20)
    paused: bool = False


class ShiftControl(BaseModel):
    action: str
    speed: float = 1
    eid: str = ""


class ShiftQuestion(BaseModel):
    eid: str
    agent: str
    question: str = Field(min_length=1, max_length=400)


@app.post("/api/shift/start")
async def start_shift(payload: ShiftStart):
    try:
        return await manager.shift.start(payload.count, payload.paused, payload.first, payload.longitudinal, payload.randomized, payload.cadence, payload.seed, payload.scenario, payload.portal, payload.complaint, payload.level, payload.interactive, payload.complexity)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/shift/control")
async def control_shift(payload: ShiftControl):
    try:
        await manager.shift.control(payload.action, payload.speed, payload.eid)
        return {"ok": True}
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get("/api/shift/patient/{patient_id}/export")
async def export_shift_patient(patient_id: str):
    from fastapi.responses import Response
    from .continuity import export_patient
    try:
        async with manager.shift.lock:
            data=await asyncio.to_thread(export_patient,store,manager.shift.snapshot(),patient_id)
    except ValueError as exc:
        raise HTTPException(404,str(exc)) from exc
    return Response(data,media_type="application/zip",headers={
        "Content-Disposition":f'attachment; filename="Historia-{patient_id}.zip"',
        "Cache-Control":"no-store"})


@app.post("/api/shift/question")
async def question_shift(payload: ShiftQuestion):
    try:
        return await manager.shift.question(payload.eid, payload.agent, payload.question)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/simulation/start")
async def start_simulation():
    manager.step_delay = 1.1
    return await manager.start_demo()


@app.post("/api/simulation/reset")
async def reset_simulation():
    await manager.reset()
    return {"ok": True, "state": manager.snapshot()}


@app.post("/api/approvals/{approval_id}")
async def resolve_approval(approval_id: str, payload: ApprovalDecision):
    result = await manager.resolve_approval(approval_id, payload.decision, payload.comment)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error", "Approval not found"))
    return result


@app.get("/api/incidents")
async def get_incidents():
    return {"incidents": store.get_incidents(100)}


@app.post("/api/incidents/inject")
async def inject_incident(payload: IncidentInjection):
    try:
        incident = await manager.inject_incident(payload.incident_type, payload.description)
        return {"ok": True, "incident": incident}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/agents/memory")
async def get_agent_memories():
    return {"memories": store.get_all_agent_memories()}


@app.get("/api/agents/catalog")
async def get_agent_catalog():
    return {"agents": agent_catalog(), "tools": manager.council.toolbox.catalog(),
            "knowledge_base": {**manager.council.toolbox.knowledge_base.stats(),
                               **manager.council.toolbox.knowledge_base.memory_stats()},
            "runtime": {"mode": manager.runtime.mode, "model": manager.runtime.model,
                        "ollama_available": manager.runtime.llm_enabled,
                        "langgraph_available": manager.council.graph is not None,
                        "inference_policy": "single shared local model; serialized calls; compact RAG context",
                        "constraints": {"max_tool_calls_per_turn": 2, "max_rag_chunks_per_query": 2,
                                         "max_follow_up_turns": 2, "max_additional_specialists": 1}}}


@app.get("/api/agents/knowledge")
async def get_agent_knowledge():
    kb = manager.council.toolbox.knowledge_base
    return {"stats": kb.stats(), "memory": kb.memory_stats(), "documents": kb.list_documents()}


@app.post("/api/agents/knowledge/documents")
async def add_agent_knowledge_document(payload: KnowledgeDocumentCreate):
    kb = manager.council.toolbox.knowledge_base
    agent_ids = sorted(kb.VALID_AGENTS) if payload.agent_id == "all" else [payload.agent_id]
    try:
        result = kb.add_document(
            payload.title, payload.content, domain=payload.domain,
            agent_ids=agent_ids, version=payload.version,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if result.get("created"):
        document = result["document"]
        event = store.add_event(
            "agent_knowledge", "Documento incorporado a la biblioteca RAG",
            f"{document['title']} · {document['chunk_count']} fragmentos · "
            f"{payload.domain} · fuente aportada no verificada.",
            "supervisor", "info",
        )
        await manager.emit({"type": "event", "data": event})
    return {"ok": True, **result, "stats": kb.stats()}


@app.delete("/api/agents/knowledge/documents/{doc_id}")
async def delete_agent_knowledge_document(doc_id: str):
    kb = manager.council.toolbox.knowledge_base
    if not kb.delete_document(doc_id):
        raise HTTPException(
            status_code=409,
            detail="El documento no existe o es un procedimiento sintético protegido.",
        )
    event = store.add_event(
        "agent_knowledge", "Documento retirado de la biblioteca RAG",
        f"Se ha retirado el documento aportado {doc_id}.",
        "supervisor", "warning",
    )
    await manager.emit({"type": "event", "data": event})
    return {"ok": True, "doc_id": doc_id, "stats": kb.stats()}


@app.get("/api/agents/knowledge/memory/search")
async def search_agent_memory(
    q: str = Query(min_length=2, max_length=240),
    agent_id: str = Query(pattern="^(" + "|".join(AGENT_PROFILES) + ")$"),
):
    kb = manager.council.toolbox.knowledge_base
    return {"query": q, "agent_id": agent_id,
            "results": kb.search_agent_memory(q, agent_id=agent_id, limit=2),
            "stats": kb.memory_stats()}


@app.get("/api/agents/knowledge/search")
async def search_agent_knowledge(
    q: str = Query(min_length=2, max_length=240),
    agent_id: str | None = Query(default=None, pattern="^(" + "|".join(AGENT_PROFILES) + ")$"),
    domain: str | None = Query(default=None, pattern="^(operations|interop|pharmacy|quality|continuity)$"),
):
    kb = manager.council.toolbox.knowledge_base
    return {"query": q, "agent_id": agent_id, "domain": domain,
            "results": kb.search(q, agent_id=agent_id, domain=domain, limit=2),
            "stats": kb.stats()}


@app.get("/api/agents/proactive/signals")
async def get_proactive_signals(status: str | None = Query(default=None, pattern="^(open|investigating|mission_created|resolved|cleared)$")):
    return {"signals": store.get_agent_signals(100, status=status)}


@app.post("/api/agents/proactive/scan")
async def scan_proactive_signals():
    signals = await manager.scan_proactive_signals()
    active = [item for item in signals if item.get("status") in {"open", "investigating", "mission_created"}]
    return {"signals": signals, "active_count": len(active), "monitor": "deterministic_no_llm"}


@app.post("/api/agents/proactive/signals/{signal_id}/mission")
async def investigate_proactive_signal(signal_id: str):
    signal = store.claim_agent_signal(signal_id)
    if not signal:
        existing = store.get_agent_signal(signal_id)
        if not existing:
            raise HTTPException(status_code=404, detail="No se encuentra la señal.")
        raise HTTPException(status_code=409, detail="La señal ya está siendo investigada o no está abierta.")
    agent_id = signal.get("agent_id", "interop")
    if agent_id not in AGENT_PROFILES or agent_id in {"supervisor", "auditor"}:
        agent_id = "interop"
    reviewer = manager.proactive_monitor.reviewer_for(agent_id)
    try:
        mission = await manager.enqueue_agent_mission(
            title=f"Señal proactiva · {signal['title']}"[:120],
            objective=(f"{signal['title']}. {signal['detail']}. {signal['objective']}")[:1200],
            domain=signal["domain"],
            participants=[agent_id, reviewer],
        )
    except Exception as exc:
        store.update_agent_signal(signal_id, "open")
        raise HTTPException(status_code=500, detail=f"No se pudo iniciar la investigación: {str(exc)[:220]}") from exc
    store.update_agent_signal(signal_id, "mission_created", mission["mission_id"])
    event = store.add_event(
        "agent_monitor", "Investigación proactiva iniciada",
        f"{signal['title']} · misión {mission['mission_id']}. Investigación añadida a la cola local.",
        agent_id, "warning", mission["mission_id"])
    await manager.emit({"type": "event", "data": event})
    await manager.emit({"type": "proactive_signals", "data": store.get_agent_signals(100)})
    return {"ok": True, "signal": store.get_agent_signal(signal_id), "mission": mission}


@app.get("/api/agents/learning")
async def get_agent_learning():
    profiles = manager.agent_learning_profiles()
    return {"profiles": profiles,
            "total_outcomes": sum(item.get("total_outcomes", 0) for item in profiles),
            "learning_mode": "observed_outcomes_and_episodic_rag",
            "automatic_reassignment": False}


@app.get("/api/agents/evaluation")
async def get_agent_evaluation():
    missions = store.get_agent_missions(100)
    return summarize_evaluations(missions)


@app.get("/api/agents/missions")
async def get_agent_missions():
    return {"missions": store.get_agent_missions(100)}


@app.get("/api/agents/missions/{mission_id}/shared-context")
async def get_agent_mission_shared_context(mission_id: str):
    mission = store.get_agent_mission(mission_id)
    if not mission:
        raise HTTPException(status_code=404, detail="No se encuentra el comité.")
    notes = store.get_agent_mission_shared_context(mission_id)
    return {"mission_id": mission_id, "count": len(notes), "shared_context": notes}


@app.get("/api/agents/missions/queue")
async def get_agent_mission_queue():
    return {"counts": store.get_agent_mission_counts(),
            "worker": "single_local_model",
            "queued_in_memory": manager.mission_queue.qsize(),
            "policy": "Los comités conviven en la cola y en revisión; la inferencia local se serializa para proteger la RAM."}


@app.post("/api/agents/missions", status_code=202)
async def create_agent_mission(payload: AgentMissionCreate):
    if len(set(payload.participants)) != 2:
        raise HTTPException(status_code=400, detail="Selecciona dos agentes diferentes.")
    try:
        mission = await manager.enqueue_agent_mission(
            title=payload.title, objective=payload.objective, domain=payload.domain,
            participants=payload.participants)
        return {"ok": True, "mission": mission, "queue": store.get_agent_mission_counts()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"No se pudo añadir el comité a la cola: {str(exc)[:240]}") from exc


@app.get("/api/agents/office-visits")
async def get_agent_office_visits():
    visits = store.get_office_visits(100)
    return {"visits": visits,
            "pending_count": sum(1 for visit in visits if visit.get("status") in {"pending", "replied"})}


@app.post("/api/agents/office-visits/{visit_id}/reply")
async def reply_to_office_visit(visit_id: str, payload: OfficeVisitReply):
    visit = store.get_office_visit(visit_id)
    if not visit:
        raise HTTPException(status_code=404, detail="No se encuentra la visita.")
    if visit.get("status") == "resolved":
        raise HTTPException(status_code=409, detail="La visita ya está cerrada.")
    updated = store.reply_office_visit(visit_id, payload.message)
    if not updated:
        raise HTTPException(status_code=409, detail="No se pudo registrar la respuesta.")
    agent_id = updated["agent_id"] if updated["agent_id"] in AGENT_PROFILES else "supervisor"
    recipient = AGENT_PROFILES[agent_id]["name"]
    store.add_agent_message("Dirección", recipient, "Respuesta de Dirección",
                            payload.message, updated["mission_id"])
    store.add_mail("Dirección", recipient, "Mensaje de Dirección",
                   payload.message, updated["mission_id"])

    # One short, bounded response: the agent answers the Director using only its prior committee evidence.
    mission = store.get_agent_mission(updated["mission_id"]) or {}
    result = mission.get("result", {})
    turns = result.get("turns", []) if isinstance(result, dict) else []
    review = result.get("review", {}) if isinstance(result, dict) else {}
    synthesis = result.get("synthesis", {}) if isinstance(result, dict) else {}
    evidence = [{
        "tool": "committee_record",
        "output": {
            "specialist_findings": [
                {"agent_id": turn.get("agent_id"), "assessment": str(turn.get("assessment") or "")[:180],
                 "recommendation": str(turn.get("recommendation") or "")[:160]}
                for turn in turns[:3]
            ],
            "audit": str(review.get("rationale") or "")[:180],
            "director_proposal": str(synthesis.get("recommendation") or "")[:180],
        },
    }]
    memory = store.get_agent_memory(agent_id).get("memory", {})
    objective = (f"Dirección te escribe: {payload.message}. "
                 "Responde a la pregunta de forma breve y concreta. Usa solo las evidencias del comité; "
                 "si no puedes verificar algo, indícalo. No realices cambios ni crees tareas.")[:900]
    try:
        async with manager.llm_lock:
            agent_answer = await asyncio.to_thread(
                manager.runtime.deliberate,
                agent_id=agent_id,
                objective=objective,
                domain=mission.get("domain", "operations"),
                evidence=evidence,
                previous_turns=turns[-2:],
                memory=memory,
                use_llm=manager.runtime.llm_enabled,
            )
        answer = (str(agent_answer.get("assessment") or "He recibido tu indicación.")
                  + " " + str(agent_answer.get("recommendation") or ""))[:650].strip()
        if not answer:
            answer = "He recibido tu indicación. No dispongo de evidencia adicional para ampliarla."
    except Exception as exc:
        answer = f"He recibido tu mensaje. No he podido generar una respuesta ahora: {str(exc)[:160]}"
    updated = store.record_office_visit_agent_response(visit_id, answer) or updated
    store.add_agent_message(recipient, "Dirección", "Respuesta del agente",
                            answer, updated["mission_id"])
    store.add_mail(recipient, "Dirección", "Respuesta del agente",
                   answer, updated["mission_id"])
    event = store.add_event("office", "El agente responde a Dirección",
                            f"{recipient}: {answer[:220]}",
                            agent_id, "info", updated["mission_id"])
    await manager.emit({"type": "event", "data": event})
    await manager.emit({"type": "office_visits", "data": store.get_office_visits(100)})
    await manager.emit({"type": "agent_messages", "data": store.get_agent_messages(100)})
    await manager.emit({"type": "mail", "data": store.get_mail()})
    return {"ok": True, "visit": updated, "agent_reply": answer,
            "mode": agent_answer.get("mode", "deterministic") if "agent_answer" in locals() else "fallback"}


@app.post("/api/agents/missions/{mission_id}/decision")
async def decide_agent_mission(mission_id: str, payload: AgentMissionDecision):
    mission = store.claim_agent_mission_decision(mission_id, payload.decision)
    if not mission:
        existing = store.get_agent_mission(mission_id)
        if not existing:
            raise HTTPException(status_code=404, detail="No se encuentra la misión.")
        raise HTTPException(status_code=409, detail="La misión ya tiene una decisión o está siendo procesada.")
    task = None
    if payload.decision == "approve":
        synthesis = mission.get("result", {}).get("synthesis", {})
        owner = synthesis.get("owner_agent") or (mission.get("participants") or ["interop"])[0]
        if owner not in AGENT_PROFILES or owner in {"supervisor", "auditor"}:
            owner = (mission.get("participants") or ["interop"])[0]
        try:
            task = await manager.create_work_task({
                "title": synthesis.get("task_title") or f"Seguimiento · {mission['title']}",
                "description": synthesis.get("task_description") or mission["objective"],
                "assignee": owner,
                "priority": "urgent" if synthesis.get("requires_human_review") else "routine",
                "max_attempts": 3,
            })
        except Exception as exc:
            store.release_agent_mission_claim(mission_id)
            raise HTTPException(status_code=409, detail=f"No se pudo crear la tarea aprobada: {str(exc)[:220]}") from exc
    resolved = store.finalize_agent_mission_decision(mission_id, payload.decision,
                                                      payload.comment, task.get("task_id") if task else None)
    if not resolved:
        raise HTTPException(status_code=409, detail="No se pudo finalizar la decisión de la misión.")
    synthesis = mission.get("result", {}).get("synthesis", {})
    office_response = (f"Dirección {'aprobó' if payload.decision == 'approve' else 'rechazó'} el comité. "
                       f"{payload.comment or 'Decisión registrada.'}")
    resolved_visit = store.resolve_office_visit_for_mission(mission_id, office_response)
    remaining_visits = [item for item in store.get_office_visits(100)
                        if item.get("status") in {"pending", "replied"}]
    active_visitors = {item.get("agent_id") for item in remaining_visits}
    if resolved_visit and resolved_visit.get("agent_id") not in active_visitors:
        visitor_id = resolved_visit.get("agent_id")
        if visitor_id in AGENT_PROFILES:
            await manager._update_agent(visitor_id, "idle", AGENT_PROFILES[visitor_id]["location"],
                                        "Disponible", "Dirección ha registrado su decisión.")
    await manager.emit({"type": "office_visits", "data": store.get_office_visits(100)})
    feedback = payload.comment or synthesis.get("recommendation") or "Decisión de Dirección registrada."
    outcome_summary = (f"Dirección {'aprobó' if payload.decision == 'approve' else 'rechazó'} el plan. {feedback}")[:220]
    learning_outcome = "approved" if payload.decision == "approve" else "rejected"
    involved_agents = mission.get("result", {}).get("involved_agents") or mission.get("participants", [])
    for agent_id in involved_agents:
        manager.record_agent_outcome(
            agent_id, "council_decision", learning_outcome, mission.get("domain", "operations"),
            mission.get("title", "Comité de agentes"), outcome_summary,
            mission_id, mission.get("workflow_id") or mission_id)
    decision_event = store.add_event(
        "agent_mission", "Plan del comité autorizado" if payload.decision == "approve" else "Plan del comité rechazado",
        payload.comment or "Decisión registrada por Dirección.", "supervisor",
        "success" if payload.decision == "approve" else "warning", mission_id)
    await manager.emit({"type": "event", "data": decision_event})
    await manager.emit({"type": "agent_missions", "data": store.get_agent_missions(50)})
    return {"ok": True, "mission": resolved, "task": task}


@app.get("/api/beds")
async def get_beds():
    return {"beds": store.get_beds()}


@app.post("/api/beds/{bed_id}/turnover")
async def mark_bed_ready(bed_id: str):
    result = await manager.mark_bed_ready(bed_id)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error", "Bed not found"))
    return result


@app.post("/api/beds/{bed_id}/block")
async def block_bed(bed_id: str):
    try:
        result = await manager.block_bed(bed_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error", "Bed not found"))
    return result


@app.get("/api/tasks")
async def get_work_tasks():
    await manager.recover_expired_work_tasks()
    return {"tasks": store.get_work_tasks(200)}


@app.post("/api/tasks")
async def create_work_task(payload: WorkTaskCreate):
    try:
        task = await manager.create_work_task(payload.model_dump())
        return {"ok": True, "task": task}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/tasks/{task_id}/run")
async def run_work_task(task_id: str):
    result = await manager.run_work_task(task_id)
    if not result.get("ok"):
        raise HTTPException(status_code=409, detail=result.get("error", "No se pudo ejecutar la tarea."))
    return result


@app.post("/api/tasks/{task_id}/retry")
async def retry_work_task(task_id: str):
    result = await manager.retry_work_task(task_id)
    if not result.get("ok"):
        raise HTTPException(status_code=409, detail=result.get("error", "No se pudo reintentar la tarea."))
    return result


@app.post("/api/tasks/{task_id}/cancel")
async def cancel_work_task(task_id: str):
    result = await manager.cancel_work_task(task_id)
    if not result.get("ok"):
        raise HTTPException(status_code=409, detail=result.get("error", "No se pudo cancelar la tarea."))
    return result


@app.get("/api/postmortems")
async def get_postmortems():
    return {"postmortems": store.get_postmortems(100)}


@app.get("/api/postmortems/{incident_id}")
async def get_postmortem(incident_id: str):
    result = store.get_postmortem(incident_id)
    if not result:
        raise HTTPException(status_code=404, detail="Todavía no existe un informe para esta incidencia.")
    return result


@app.post("/api/encounters/{encounter_id}/transfer")
async def transfer_encounter(encounter_id: str, payload: BedTransfer):
    try:
        result = await manager.transfer_patient(encounter_id, payload.target_bed_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    if not result.get("ok"):
        raise HTTPException(status_code=409, detail=result.get("error", "No se pudo trasladar el paciente."))
    return result


@app.get("/api/appointments")
async def get_appointments():
    return {"appointments": store.get_appointments()}


@app.post("/api/appointments")
async def create_appointment(payload: AppointmentCreate):
    try:
        return await manager.create_appointment(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.patch("/api/appointments/{appointment_id}")
async def reschedule_appointment(appointment_id: str, payload: AppointmentReschedule):
    try:
        result = await manager.reschedule_appointment(appointment_id, payload.start, payload.end)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error", "Appointment not found"))
    return result


@app.post("/api/appointments/{appointment_id}/cancel")
async def cancel_appointment(appointment_id: str):
    result = await manager.cancel_appointment(appointment_id)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error", "Appointment not found"))
    return result


@app.get("/api/interop/mapping")
async def get_mapping_profiles():
    return {"active_profile": manager.mapper.active_profile, "profiles": manager.mapper.list_profiles()}


@app.get("/api/interop/mapping/trace/{message_id}")
async def trace_mapping(message_id: str):
    message = store.get_message(message_id)
    if not message:
        raise HTTPException(status_code=404, detail="No se encuentra el mensaje HL7.")
    return {"message_id": message_id, "message_type": message["message_type"],
            "control_id": message["control_id"], "profile_id": manager.mapper.active_profile,
            "rules": manager.mapper.trace(message["raw"])}


@app.post("/api/interop/mapping")
async def select_mapping_profile(payload: MappingSelection):
    if manager.store.get_simulation().get("status") in {"running", "waiting_approval"}:
        raise HTTPException(status_code=409, detail="No se puede cambiar el perfil durante un flujo hospitalario activo.")
    if not manager.select_mapping_profile(payload.profile_id):
        raise HTTPException(status_code=404, detail="No se encuentra el perfil de mapping solicitado.")
    return {"ok": True, "active_profile": manager.mapper.active_profile}


@app.get("/api/hl7/diff/{left_message_id}/{right_message_id}")
async def diff_hl7_messages(left_message_id: str, right_message_id: str):
    left = store.get_message(left_message_id)
    right = store.get_message(right_message_id)
    if not left or not right:
        raise HTTPException(status_code=404, detail="No se encuentran ambos mensajes HL7.")
    return compare_messages(left["raw"], right["raw"])


@app.post("/api/service-requests/{order_id}/cancel")
async def cancel_service_request(order_id: str, payload: ServiceRequestCancellation):
    if any(c.get("outgoing") == order_id or c["order"] == order_id or order_id.startswith("REQ-"+c["eid"]+"-") for c in manager.shift.cases):
        raise HTTPException(409, "Petición gestionada por el turno múltiple.")
    record = store.get_resource("ServiceRequest", order_id)
    if not record:
        raise HTTPException(status_code=404, detail="No se encuentra la ServiceRequest solicitada.")
    resource = record["resource"]
    try:
        updated = revoke_service_request(resource, payload.reason)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    patient_ref = (resource.get("subject") or {}).get("reference", "Patient/P-000124")
    encounter_ref = (resource.get("encounter") or {}).get("reference", "Encounter/E-000124")
    patient_id = patient_ref.split("/", 1)[-1]
    encounter_id = encounter_ref.split("/", 1)[-1]
    raw = build_orm_cancel(patient_id, encounter_id, order_id, manager._message_id("ORMCA"))
    try:
        message = await manager._send_hl7(raw, "Cancelación de solicitud")
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    saved = await manager._save_fhir(updated, message["id"])
    await manager._event("workflow", f"ServiceRequest/{order_id} revocada",
                         f"Cancelación transmitida mediante ORM^O01 · ORC-1=CA. Motivo: {payload.reason}",
                         "doctor", "warning")
    return {"ok": True, "message": message, "resource": saved}


@app.get("/api/fhir/bundle")
async def export_fhir_bundle(bundle_type: str = "collection"):
    try:
        return build_bundle(store.get_resources(1000), bundle_type=bundle_type)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/resources/{resource_type}/{resource_id}/history")
async def get_resource_history(resource_type: str, resource_id: str):
    history = store.get_resource_history(resource_type, resource_id)
    if not history:
        raise HTTPException(status_code=404, detail="No existe historial para este recurso.")
    return {"resourceType": resource_type, "id": resource_id, "versions": history}


@app.get("/api/messages/{message_id}")
async def get_message(message_id: str):
    result = store.get_message(message_id)
    if not result:
        raise HTTPException(status_code=404, detail="Message not found")
    return result


@app.get("/api/resources/{resource_type}/{resource_id}")
async def get_resource(resource_type: str, resource_id: str):
    result = store.get_resource(resource_type, resource_id)
    if not result:
        raise HTTPException(status_code=404, detail="Resource not found")
    return result


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await connections.connect(websocket)
    try:
        await websocket.send_json({"type": "snapshot", "data": manager.snapshot()})
        while True:
            # Keep the connection alive; clients may send a lightweight ping.
            await websocket.receive_text()
    except WebSocketDisconnect:
        connections.disconnect(websocket)
    except Exception:
        connections.disconnect(websocket)
