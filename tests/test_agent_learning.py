import tempfile
import unittest
from pathlib import Path

from backend.agents.learning import build_learning_profiles, record_outcome
from backend.store import Store
from backend.simulator import SimulationManager


class AgentOutcomeLearningTests(unittest.TestCase):
    def test_completed_task_updates_agent_and_domain_history(self):
        updated, event, added = record_outcome(
            {}, event_id="TASK-1:attempt:1", agent_id="lab", event_type="work_task",
            outcome="completed", domain="operations", title="Validar resultado ORU R01",
            summary="La muestra se correlacionó y el resultado quedó validado.",
            workflow_id="TASK-1", created_at="2026-12-09T12:00:00+00:00",
        )
        self.assertTrue(added)
        self.assertEqual(event["outcome"], "completed")
        self.assertEqual(updated["outcome_stats"]["completed"], 1)
        self.assertEqual(updated["experience_by_domain"]["operations"]["completed"], 1)
        self.assertTrue(updated["recent_tasks"][-1]["task_type"].startswith("outcome_work_task"))

    def test_event_is_idempotent_in_agent_memory(self):
        kwargs = dict(event_id="TASK-2:attempt:1", agent_id="interop", event_type="work_task",
                      outcome="failed", domain="interop", title="Procesar ACK",
                      summary="ACK AE por validación.", workflow_id="TASK-2")
        memory, _, added = record_outcome({}, **kwargs)
        repeated, event, added_again = record_outcome(memory, **kwargs)
        self.assertTrue(added)
        self.assertFalse(added_again)
        self.assertIsNone(event)
        self.assertEqual(repeated["outcome_stats"]["failed"], 1)

    def test_cancelled_task_is_neutral_not_positive_or_negative(self):
        memory, _, _ = record_outcome(
            {}, event_id="TASK-3:cancelled", agent_id="nurse", event_type="work_task",
            outcome="cancelled", domain="operations", title="Revisar cama",
            summary="Cancelada por Dirección.", workflow_id="TASK-3",
        )
        stats = memory["outcome_stats"]
        self.assertEqual(stats["cancelled"], 1)
        self.assertEqual(stats.get("completed", 0), 0)
        self.assertEqual(stats.get("failed", 0), 0)

    def test_learning_profiles_show_observed_experience_not_competence_score(self):
        memory = {}
        for index in range(6):
            memory, _, _ = record_outcome(
                memory, event_id=f"TASK-{index}", agent_id="interop", event_type="work_task",
                outcome="completed" if index < 5 else "failed", domain="interop",
                title=f"Validación HL7 {index}", summary="Resultado observado.",
                workflow_id=f"TASK-{index}",
            )
        profiles = build_learning_profiles(
            [{"agent_id": "interop", "memory": memory}],
            {"interop": {"name": "Nora", "role": "Interoperabilidad", "department": "HL7 / FHIR"}},
        )
        self.assertEqual(len(profiles), 1)
        self.assertEqual(profiles[0]["experience_level"], "Historial recurrente")
        self.assertEqual(profiles[0]["domains"][0]["label"], "HL7 / FHIR")
        self.assertNotIn("competence_score", profiles[0])

    def test_simulation_manager_records_and_indexes_outcome_for_episodic_rag(self):
        with tempfile.TemporaryDirectory() as td:
            store = Store(Path(td) / "hospital.db")
            store.initialize()
            manager = SimulationManager(store)
            event = manager.record_agent_outcome(
                "lab", "work_task", "completed", "operations",
                "Validar resultado de laboratorio", "La muestra quedó correlacionada y validada.",
                "TASK-LEARN-1:attempt:1", "TASK-LEARN-1",
            )
            self.assertIsNotNone(event)
            profile = next(item for item in manager.agent_learning_profiles() if item["agent_id"] == "lab")
            self.assertEqual(profile["outcomes"]["completed"], 1)
            memories = manager.knowledge_base.search_agent_memory("resultado laboratorio correlacionada", "lab")
            self.assertTrue(any(item["task_type"] == "outcome_work_task_completed" for item in memories))

    def test_startup_rebuild_reconciles_learning_from_event_ledger(self):
        with tempfile.TemporaryDirectory() as td:
            store = Store(Path(td) / "hospital.db")
            store.initialize()
            manager = SimulationManager(store)
            manager.record_agent_outcome(
                "interop", "council_decision", "approved", "interop",
                "Revisión de ACK y MSH-10", "Dirección aprobó la propuesta de idempotencia.",
                "MIS-LEARN-2", "MIS-LEARN-2",
            )
            store.save_agent_memory("interop", {"recent_tasks": []})
            restarted = SimulationManager(store)
            restarted._rebuild_agent_learning_memory()
            profile = next(item for item in restarted.agent_learning_profiles() if item["agent_id"] == "interop")
            self.assertEqual(profile["outcomes"]["approved"], 1)
            self.assertEqual(profile["experience_level"], "Muestra inicial")

    def test_learning_ledger_survives_simulation_reset(self):
        with tempfile.TemporaryDirectory() as td:
            store = Store(Path(td) / "hospital.db")
            store.initialize()
            event = {
                "event_id": "TASK-RESET:attempt:1:lab", "agent_id": "lab",
                "event_type": "work_task", "outcome": "completed", "domain": "operations",
                "title": "Validar resultado", "summary": "Resultado verificado.",
                "workflow_id": "TASK-RESET", "created_at": "2026-12-09T12:00:00+00:00",
            }
            store.add_agent_learning_event(event)
            store.reset()
            self.assertEqual(len(store.get_agent_learning_events()), 1)

    def test_learning_event_ledger_persists_and_deduplicates(self):
        with tempfile.TemporaryDirectory() as td:
            store = Store(Path(td) / "hospital.db")
            store.initialize()
            event = {
                "event_id": "MISSION-1:council_decision:approved:lab",
                "agent_id": "lab", "event_type": "council_decision", "outcome": "approved",
                "domain": "operations", "title": "Revisar demora de laboratorio",
                "summary": "Dirección aprobó el plan.", "workflow_id": "MISSION-1",
                "created_at": "2026-12-09T12:00:00+00:00",
            }
            self.assertTrue(store.add_agent_learning_event(event))
            self.assertFalse(store.add_agent_learning_event(event))
            events = store.get_agent_learning_events()
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["outcome"], "approved")


if __name__ == "__main__":
    unittest.main()
