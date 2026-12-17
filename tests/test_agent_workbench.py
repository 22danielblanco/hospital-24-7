import asyncio
import tempfile
import unittest
from pathlib import Path

from backend.agents.graph import AgentRuntime
from backend.agents.workbench import AgentCouncilGraph, AgentToolbox, agent_catalog
from backend.simulator import SimulationManager
from backend.store import Store


class AgentToolboxTests(unittest.TestCase):
    def setUp(self):
        self.toolbox = AgentToolbox()

    def test_role_permissions_are_enforced(self):
        with self.assertRaises(PermissionError):
            self.toolbox.execute("pharmacy", "validate_latest_hl7", {"messages": []})

    def test_tool_outputs_are_read_only_summaries(self):
        result = self.toolbox.execute("pharmacy", "inspect_pharmacy_stock", {
            "pharmacy_inventory": [
                {"item_id": "H24-001", "available": 0, "reserved": 2, "low_stock": True}
            ],
            "pharmacy_reservations": [{"status": "reserved"}],
        })
        self.assertEqual(result["output"]["low_stock_items"], ["H24-001"])
        self.assertEqual(result["output"]["active_reservations"], 1)

    def test_agent_catalog_exposes_role_capabilities_and_tool_permissions(self):
        catalog = agent_catalog()
        self.assertIn("interop", catalog)
        self.assertIn("validate_latest_hl7", catalog["interop"]["tool_permissions"])
        self.assertIn("capabilities", catalog["pharmacy"])


class AgentCouncilTests(unittest.TestCase):
    def setUp(self):
        self.runtime = AgentRuntime()
        self.runtime.mode = "deterministic"
        self.runtime._checked = True
        self.council = AgentCouncilGraph(self.runtime)

    def test_council_runs_two_specialists_critic_and_director(self):
        result = self.council.run_mission(
            mission_id="MIS-TEST-01", title="Revisión de integración",
            objective="Analizad la situación de interoperabilidad y proponed controles verificables.",
            domain="interop", participants=["lab", "interop"],
            context={"messages": [], "resources": [], "tasks": [], "beds": [], "incidents": []})
        self.assertEqual([turn["agent_id"] for turn in result["turns"]], ["lab", "interop"])
        self.assertEqual(result["review"]["reviewer"], "auditor")
        self.assertIn("recommendation", result["synthesis"])
        self.assertEqual(result["graph_backend"], "langgraph" if self.council.graph is not None else "sequential_fallback")
        self.assertGreaterEqual(len(result["tool_calls"]), 2)
        self.assertTrue(result["turns"][0]["question_for_peer"])
        self.assertTrue(result["turns"][1]["peer_response"])

    def test_peer_dialogue_stops_when_a_question_is_repeated(self):
        result = self.council.run_mission(
            mission_id="MIS-DIALOGUE-STOP", title="Contraste operativo",
            objective="Analizad la coordinación operativa y proponed controles verificables.",
            domain="operations", participants=["doctor", "nurse"], context={})
        self.assertEqual(result["dialogue"]["follow_up_turns"], 0)
        self.assertEqual(result["dialogue"]["max_follow_up_turns"], 2)
        self.assertEqual(result["dialogue"]["stop_reason"], "pregunta_repetida")
        self.assertEqual(len(result["turns"]), 2)

    def test_peer_dialogue_allows_two_distinct_follow_up_turns(self):
        original = self.runtime.deliberate
        calls = []
        scripted = {
            "lab": [
                {"assessment":"Laboratorio contrasta la muestra.","recommendation":"Verificar correlación.","risks":[],"evidence":["muestra"],"confidence":0.8,"question_for_peer":"¿Está correlacionada la muestra con el resultado?","peer_response":"","mode":"deterministic"},
                {"assessment":"Laboratorio responde a la traza.","recommendation":"Mantener la correlación.","risks":[],"evidence":["traza"],"confidence":0.8,"question_for_peer":"¿Se conserva el identificador de solicitud en la traza?","peer_response":"Sí, según la evidencia compartida.","mode":"deterministic"},
            ],
            "interop": [
                {"assessment":"Interoperabilidad revisa identificadores.","recommendation":"Validar MSH-10.","risks":[],"evidence":["MSH-10"],"confidence":0.8,"question_for_peer":"¿El identificador MSH-10 se conserva en el recurso?","peer_response":"La muestra está correlacionada en el contexto recibido.","mode":"deterministic"},
                {"assessment":"Interoperabilidad responde a la última aclaración.","recommendation":"Documentar el identificador.","risks":[],"evidence":["FHIR"],"confidence":0.8,"question_for_peer":"¿Queda otra discrepancia?","peer_response":"El identificador aparece en la traza disponible.","mode":"deterministic"},
            ],
        }
        def fake_deliberate(agent_id, objective, domain="operations", evidence=None,
                            previous_turns=None, memory=None, shared_context=None, use_llm=True):
            calls.append({"agent_id":agent_id,"shared_context":list(shared_context or []),"previous_turns":list(previous_turns or [])})
            if objective.startswith("Sintetiza"):
                return original(agent_id, objective, domain, evidence, previous_turns, memory,
                                shared_context=shared_context, use_llm=False)
            if scripted.get(agent_id):
                return scripted[agent_id].pop(0)
            return original(agent_id, objective, domain, evidence, previous_turns, memory,
                            shared_context=shared_context, use_llm=False)
        self.runtime.deliberate = fake_deliberate
        result = self.council.run_mission(
            mission_id="MIS-DIALOGUE-2", title="Contraste HL7",
            objective="Revisad la trazabilidad de reservas de farmacia junto a la correlación HL7 y FHIR.",
            domain="interop", participants=["lab", "interop"],
            context={"agent_memories":{"pharmacy":{"recent_tasks":[
                {"task":"Revisión de trazabilidad de farmacia y reservas", "summary":"Se verificó la trazabilidad de la reserva y el identificador de solicitud."}
            ]}}})
        self.assertEqual(result["dialogue"]["follow_up_turns"], 2)
        self.assertEqual([turn["agent_id"] for turn in result["turns"]], ["lab","interop","lab","interop"])
        self.assertTrue(any(item.get("source_agent_id")=="pharmacy" for item in result["shared_context"]))
        self.assertTrue(any(item.get("source_type")=="mission_specialist_note" for item in result["shared_context"]))
        self.assertGreaterEqual(len(calls[1]["shared_context"]), 1)

    def test_cross_department_memory_is_ranked_and_attributed(self):
        notes = self.council._retrieve_cross_department_context({
            "pharmacy":{"recent_tasks":[{"task":"Inventario de farmacia y reservas", "summary":"Se revisó la trazabilidad de reservas."}]},
            "lab":{"recent_tasks":[{"task":"Tarea de laboratorio", "summary":"No relacionada."}]},
        }, "Revisar inventario de farmacia y reservas", "doctor")
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["source_agent_id"], "pharmacy")
        self.assertEqual(notes[0]["department"], "Farmacia")
        self.assertTrue(notes[0]["historical"])

    def test_critic_escalates_when_read_only_tool_finds_low_stock(self):
        result = self.council.run_mission(
            mission_id="MIS-STOCK", title="Revisión de existencias",
            objective="Analizad el inventario sintético y determinad si existen riesgos de disponibilidad.",
            domain="pharmacy", participants=["pharmacy", "nurse"],
            context={"pharmacy_inventory": [{"item_id": "H24-001", "available": 0,
                                               "reserved": 2, "low_stock": True}],
                     "pharmacy_reservations": [], "tasks": [], "beds": [], "incidents": []})
        self.assertEqual(result["review"]["decision"], "challenge")
        self.assertTrue(result["review"]["requires_human_review"])
        self.assertTrue(result["synthesis"]["requires_human_review"])

    def test_council_dynamically_recruits_one_missing_specialist(self):
        result = self.council.run_mission(
            mission_id="MIS-REFERRAL", title="Consulta de existencias",
            objective="Revisad la situación operativa y proponed una comprobación.",
            domain="pharmacy", participants=["doctor", "nurse"],
            context={"pharmacy_inventory": [{"item_id": "MED-1", "available": 0,
                                               "reserved": 1, "low_stock": True}],
                     "pharmacy_reservations": [], "tasks": [], "beds": [], "incidents": [],
                     "messages": [], "resources": []})
        self.assertEqual([turn["agent_id"] for turn in result["turns"]],
                         ["doctor", "nurse", "pharmacy"])
        self.assertTrue(result["collaboration"]["referral_used"])
        self.assertEqual(result["collaboration"]["referral"]["agent_id"], "pharmacy")
        self.assertEqual(result["involved_agents"], ["doctor", "nurse", "pharmacy"])
        self.assertEqual(result["review"]["specialist_referral"]["agent_id"], "pharmacy")
        self.assertTrue(result["turns"][2]["collaboration"]["bounded"])

    def test_council_does_not_add_referral_when_domain_expert_is_present(self):
        result = self.council.run_mission(
            mission_id="MIS-NO-REFERRAL", title="Consulta de existencias",
            objective="Revisad la situación operativa y proponed una comprobación.",
            domain="pharmacy", participants=["pharmacy", "nurse"],
            context={"pharmacy_inventory": [{"item_id": "MED-1", "available": 0,
                                               "reserved": 1, "low_stock": True}],
                     "pharmacy_reservations": [], "tasks": [], "beds": [], "incidents": [],
                     "messages": [], "resources": []})
        self.assertEqual([turn["agent_id"] for turn in result["turns"]], ["pharmacy", "nurse"])
        self.assertFalse(result["collaboration"]["referral_used"])

    def test_mission_rejects_duplicate_or_supervisory_participants(self):
        with self.assertRaises(ValueError):
            self.council.run_mission(mission_id="MIS-X", title="Prueba", objective="Objetivo suficientemente largo",
                                     domain="operations", participants=["doctor", "doctor"], context={})
        with self.assertRaises(ValueError):
            self.council.run_mission(mission_id="MIS-Y", title="Prueba", objective="Objetivo suficientemente largo",
                                     domain="operations", participants=["supervisor", "doctor"], context={})


class StructuredAgentOutputTests(unittest.TestCase):
    def test_valid_local_json_is_parsed_as_llm_deliberation(self):
        runtime = AgentRuntime()
        runtime.mode = "deterministic"
        runtime._checked = True
        runtime._invoke_local = lambda system, human: '{"assessment":"Carga revisada","evidence":["dato local"],"risks":[],"recommendation":"Priorizar la cola","confidence":0.83,"question_for_peer":"¿Qué falta?"}'
        result = runtime.deliberate("admissions", "Revisar la carga del hospital", use_llm=True)
        self.assertEqual(result["mode"], "ollama")
        self.assertEqual(result["assessment"], "Carga revisada")
        self.assertEqual(result["confidence"], 0.83)

    def test_shared_interdepartmental_context_is_included_in_llm_payload(self):
        runtime = AgentRuntime()
        captured = {}
        def fake_invoke(system, human):
            captured.update(__import__("json").loads(human))
            return '{"assessment":"Contexto compartido recibido","recommendation":"Contrastar","confidence":0.7}'
        runtime._invoke_local = fake_invoke
        runtime.deliberate("lab", "Revisar trazabilidad", shared_context=[{
            "source_agent_id":"pharmacy", "department":"Farmacia",
            "source_type":"department_memory", "source_ref":"WF-OLD-01",
            "historical":True, "note":"Reserva anterior revisada.",
        }])
        self.assertEqual(captured["shared_interdepartmental_context"][0]["department"], "Farmacia")
        self.assertTrue(captured["shared_interdepartmental_context"][0]["historical"])
        self.assertEqual(captured["shared_interdepartmental_context"][0]["source_ref"], "WF-OLD-01")
        self.assertIn("Reserva anterior", captured["shared_interdepartmental_context"][0]["note"])

    def test_critic_json_can_request_human_review(self):
        runtime = AgentRuntime()
        runtime.mode = "deterministic"
        runtime._checked = True
        runtime._invoke_local = lambda system, human: '{"decision":"challenge","rationale":"Falta evidencia","risks":["Dato sin verificar"],"alternative":"Esperar validación","confidence":0.41,"requires_human_review":true}'
        result = runtime.review_deliberation("Revisar propuesta", [{"agent_id":"lab","assessment":"Propuesta"}])
        self.assertEqual(result["decision"], "challenge")
        self.assertTrue(result["requires_human_review"])
        self.assertEqual(result["mode"], "ollama")


class AgentMissionPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "hospital.db")
        self.store.initialize()

    def tearDown(self):
        self.tmp.cleanup()

    def _result(self):
        return {"turns": [], "review": {"decision": "concur"},
                "synthesis": {"owner_agent": "interop", "task_title": "Seguimiento", "task_description": "Comprobar integración"},
                "tool_calls": [], "graph_backend": "sequential_fallback"}

    def test_mission_is_persisted_and_survives_simulation_reset(self):
        mission = self.store.add_agent_mission("MIS-PERSIST", "Revisión", "Revisar el flujo HL7 y FHIR", "interop",
                                               ["lab", "interop"], self._result(), "MIS-PERSIST")
        self.assertEqual(self.store.get_agent_mission("MIS-PERSIST")["status"], "pending_review")
        self.store.reset()
        self.assertEqual(self.store.get_agent_mission("MIS-PERSIST")["mission_id"], mission["mission_id"])
        self.store.append_agent_mission_shared_context("MIS-PERSIST", {
            "source_agent_id":"lab", "department":"Laboratorio", "note":"Correlación comprobada.",
            "source_ref":"MIS-PERSIST", "evidence_refs":["SP-01"]})
        self.store.reset()
        self.assertEqual(len(self.store.get_agent_mission_shared_context("MIS-PERSIST")), 1)

    def test_human_decision_claim_is_atomic_and_finalized(self):
        self.store.add_agent_mission("MIS-DECISION", "Revisión", "Revisar el flujo HL7 y FHIR", "interop",
                                     ["lab", "interop"], self._result(), "MIS-DECISION")
        claimed = self.store.claim_agent_mission_decision("MIS-DECISION", "approve")
        self.assertEqual(claimed["status"], "approving")
        self.assertIsNone(self.store.claim_agent_mission_decision("MIS-DECISION", "approve"))
        finalized = self.store.finalize_agent_mission_decision("MIS-DECISION", "approve", "Aprobado", "TASK-1")
        self.assertEqual(finalized["status"], "approved")
        self.assertEqual(finalized["task_id"], "TASK-1")

    def test_shared_context_notes_are_persisted_and_deduplicated(self):
        self.store.create_agent_mission_record("MIS-CONTEXT", "Contexto", "Objetivo", "operations", ["lab", "nurse"])
        note = {"source_agent_id":"lab", "department":"Laboratorio", "source_type":"department_memory",
                "source_ref":"WF-OLD-01", "historical":True,
                "note":"Se comprobó la correlación de muestra.", "evidence_refs":["SP-01"]}
        first = self.store.append_agent_mission_shared_context("MIS-CONTEXT", note)
        second = self.store.append_agent_mission_shared_context("MIS-CONTEXT", note)
        records = self.store.get_agent_mission_shared_context("MIS-CONTEXT")
        self.assertEqual(first["context_id"], second["context_id"])
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["evidence_refs"], ["SP-01"])
        self.assertTrue(records[0]["historical"])
        self.assertEqual(records[0]["source_ref"], "WF-OLD-01")

    def test_claim_can_be_released_after_task_creation_failure(self):
        self.store.add_agent_mission("MIS-RETRY", "Revisión", "Revisar el flujo HL7 y FHIR", "interop",
                                     ["lab", "interop"], self._result(), "MIS-RETRY")
        self.store.claim_agent_mission_decision("MIS-RETRY", "approve")
        self.store.release_agent_mission_claim("MIS-RETRY")
        self.assertEqual(self.store.get_agent_mission("MIS-RETRY")["status"], "pending_review")


class SimulationManagerMissionTests(unittest.IsolatedAsyncioTestCase):
    async def test_dynamic_referral_persists_memory_and_full_message_chain(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            store = Store(Path(tmp.name) / "hospital.db")
            store.initialize()
            manager = SimulationManager(store)
            manager.runtime.mode = "deterministic"
            manager.runtime._checked = True
            manager._seed_agents()
            mission = await manager.run_agent_mission(
                "Consulta de existencias", "Revisad disponibilidad y reservas de farmacia.",
                "pharmacy", ["doctor", "nurse"])
            self.assertEqual(mission["result"]["involved_agents"], ["doctor", "nurse", "pharmacy"])
            self.assertTrue(mission["result"]["collaboration"]["referral_used"])
            messages = store.get_agent_messages()
            self.assertEqual(len(messages), 4)
            self.assertEqual((messages[1]["sender"], messages[1]["recipient"]), ("Marcos", "Pablo"))
            self.assertIn("Consulta especializada", messages[1]["subject"])
            self.assertGreater(store.get_agent_memory("pharmacy")["memory"].get("tasks_completed", 0), 0)
        finally:
            tmp.cleanup()

    async def test_mission_persists_memory_and_directed_messages(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            store = Store(Path(tmp.name) / "hospital.db")
            store.initialize()
            manager = SimulationManager(store)
            manager.runtime.mode = "deterministic"
            manager.runtime._checked = True
            manager._seed_agents()
            mission = await manager.run_agent_mission(
                "Revisión de farmacia", "Analizad las existencias sintéticas y los riesgos de reserva.",
                "pharmacy", ["pharmacy", "nurse"])
            self.assertEqual(mission["status"], "pending_review")
            self.assertEqual(len(store.get_agent_missions()), 1)
            self.assertGreaterEqual(len(store.get_agent_messages()), 2)
            self.assertEqual(len(store.get_office_visits()), 1)
            self.assertGreaterEqual(len(mission["result"].get("shared_context", [])), 2)
            self.assertGreater(store.get_agent_memory("pharmacy")["memory"].get("tasks_completed", 0), 0)
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
