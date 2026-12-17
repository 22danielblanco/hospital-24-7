import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.interop.fhir import build_task_resource, validate_fhir_resource
from backend.interop.hl7 import build_adt_a02, validate_message, message_type
from backend.simulator import SimulationManager
from backend.store import Store


class TaskQueueStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "tasks.db")
        self.store.initialize()

    def tearDown(self):
        self.tmp.cleanup()

    def test_task_claim_complete_and_retry_transitions(self):
        task = self.store.create_work_task("Revisar muestra", "Comprobar recepción.", "Laboratorio", "lab", "urgent")
        claimed = self.store.claim_work_task(task["task_id"], "lab")
        self.assertEqual(claimed["status"], "in_progress")
        self.assertEqual(claimed["attempts"], 1)
        failed = self.store.update_work_task(task["task_id"], "failed", error="Fallo simulado")
        self.assertEqual(failed["status"], "failed")
        queued = self.store.retry_work_task(task["task_id"])
        self.assertEqual(queued["status"], "queued")
        claimed_again = self.store.claim_work_task(task["task_id"], "lab")
        completed = self.store.update_work_task(task["task_id"], "completed", result={"summary": "Revisada"})
        self.assertEqual(claimed_again["attempts"], 2)
        self.assertEqual(completed["result"]["summary"], "Revisada")
        with self.assertRaises(ValueError):
            self.store.claim_work_task(task["task_id"], "lab")

    def test_task_claim_rejects_wrong_owner_and_reclaims_expired_lease(self):
        task = self.store.create_work_task("Revisar solicitud", "", "Laboratorio", "lab")
        with self.assertRaises(ValueError):
            self.store.claim_work_task(task["task_id"], "nurse")
        claimed = self.store.claim_work_task(task["task_id"], "lab")
        with self.store.connect() as conn:
            conn.execute("UPDATE work_tasks SET lease_until='2000-01-01T00:00:00+00:00' WHERE task_id=?", (task["task_id"],))
        recovered = self.store.requeue_expired_work_tasks()
        self.assertEqual(recovered[0]["status"], "queued")
        refreshed = self.store.get_work_tasks()[0]
        self.assertEqual(refreshed["status"], "queued")
        reclaimed = self.store.claim_work_task(task["task_id"], "lab")
        self.assertEqual(reclaimed["attempts"], claimed["attempts"] + 1)

    def test_postmortem_is_idempotent(self):
        incident = self.store.add_incident("lab_delay", "medium", "Demora", "Resultado retrasado")
        first = self.store.create_postmortem(incident["incident_id"], "Demora", "Informe", "resolved", [], ["Hallazgo"], ["Acción"])
        second = self.store.create_postmortem(incident["incident_id"], "Demora", "Otro informe", "resolved", [], [], [])
        self.assertEqual(first["postmortem_id"], second["postmortem_id"])
        self.assertEqual(len(self.store.get_postmortems()), 1)

    def test_reset_clears_live_tasks_but_retains_postmortem_history(self):
        self.store.create_work_task("Tarea activa", "", "Enfermería", "nurse")
        incident = self.store.add_incident("lab_delay", "medium", "Demora", "Resultado retrasado")
        self.store.create_postmortem(incident["incident_id"], "Demora", "Informe", "resolved", [], [], [])
        self.store.reset()
        self.assertEqual(self.store.get_work_tasks(), [])
        self.assertEqual(len(self.store.get_postmortems()), 1)


class FhirTaskResourceTests(unittest.TestCase):
    def test_seeded_careteam_has_agent_practitioner_references(self):
        from backend.interop.fhir import base_resources
        resources = base_resources()
        care_team = next(item for item in resources if item["resourceType"] == "CareTeam")
        self.assertEqual(len(care_team["participant"]), 9)
        references = {item["member"]["reference"] for item in care_team["participant"]}
        self.assertIn("Practitioner/AG-INTEROP", references)
        self.assertIn("Practitioner/AG-SUPERVISOR", references)

    def test_work_task_maps_to_fhir_r4_task(self):
        task = {"task_id": "TASK-TEST1234", "title": "Revisar muestra", "description": "Comprobar muestra",
                "status": "in_progress", "priority": "urgent", "assignee": "lab",
                "patient_id": "P-000124", "encounter_id": "E-000124", "created_at": "2026-12-09T10:00:00Z"}
        resource = build_task_resource(task)
        self.assertEqual(resource["resourceType"], "Task")
        self.assertEqual(resource["status"], "in-progress")
        self.assertEqual(resource["owner"]["reference"], "Practitioner/AG-LAB")
        self.assertTrue(validate_fhir_resource(resource)["valid"])


class TransferWorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def test_transfer_emits_adt_a02_updates_encounter_and_creates_cleaning_task(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "transfer.db")
            store.initialize()
            with patch("backend.simulator.MLLP_PORT", 0):
                manager = SimulationManager(store)
                manager.runtime.mode = "deterministic"
                manager.runtime._checked = True
                manager.runtime._ollama_available = False
                await manager.start()
                try:
                    store.save_resource({
                        "resourceType": "Encounter", "id": "E-TRANSFER-1", "status": "in-progress",
                        "class": {"system": "http://terminology.hl7.org/CodeSystem/v3-ActCode", "code": "IMP"},
                        "subject": {"reference": "Patient/P-000124"},
                        "location": [{"location": {"reference": "Location/MED-201"}, "status": "active"}],
                    })
                    allocated = store.allocate_bed("P-000124", "E-TRANSFER-1", "MED-201")
                    self.assertIsNotNone(allocated)
                    result = await manager.transfer_patient("E-TRANSFER-1", "MED-202")
                    self.assertTrue(result["ok"])
                    self.assertEqual(result["previous_bed"]["status"], "cleaning")
                    self.assertEqual(result["current_bed"]["status"], "occupied")
                    encounter = store.get_resource("Encounter", "E-TRANSFER-1")["resource"]
                    self.assertEqual(encounter["location"][-1]["location"]["reference"], "Location/MED-202")
                    self.assertEqual(store.get_message(result["message"]["id"])["message_type"], "ADT^A02")
                    self.assertEqual(result["cleaning_task"]["title"], "Acondicionar cama MED-201")
                    self.assertIsNotNone(store.get_resource("Task", result["cleaning_task"]["task_id"]))
                finally:
                    await manager.stop()

    async def test_expired_task_recovery_updates_fhir_task_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "lease-recovery.db")
            store.initialize()
            with patch("backend.simulator.MLLP_PORT", 0):
                manager = SimulationManager(store)
                manager.runtime.mode = "deterministic"
                manager.runtime._checked = True
                manager.runtime._ollama_available = False
                await manager.start()
                try:
                    task = await manager.create_work_task({"title": "Revisar demora", "assignee": "lab"})
                    claimed = store.claim_work_task(task["task_id"], "lab")
                    await manager._save_fhir(build_task_resource(claimed))
                    with store.connect() as conn:
                        conn.execute("UPDATE work_tasks SET lease_until='2000-01-01T00:00:00+00:00' WHERE task_id=?", (task["task_id"],))
                    recovered = await manager.recover_expired_work_tasks()
                    self.assertEqual(recovered[0]["status"], "queued")
                    fhir_task = store.get_resource("Task", task["task_id"])["resource"]
                    self.assertEqual(fhir_task["status"], "requested")
                finally:
                    await manager.stop()

    async def test_adt_a02_builder_is_structurally_valid(self):
        raw = build_adt_a02("P-1", "E-1", "MED^202^1^HOSP", "MSG-A02-TEST")
        self.assertEqual(message_type(raw), "ADT^A02")
        self.assertTrue(validate_message(raw)["valid"])

    async def test_manual_task_is_executed_by_assigned_agent_and_updates_fhir_task(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "task-run.db")
            store.initialize()
            with patch("backend.simulator.MLLP_PORT", 0):
                manager = SimulationManager(store)
                manager.runtime.mode = "deterministic"
                manager.runtime._checked = True
                manager.runtime._ollama_available = False
                await manager.start()
                try:
                    created = await manager.create_work_task({
                        "title": "Comprobar solicitud de laboratorio",
                        "description": "Verificar la correspondencia de la orden ficticia.",
                        "assignee": "lab", "priority": "urgent", "patient_id": "P-000124",
                    })
                    self.assertEqual(store.get_resource("Task", created["task_id"])["resource"]["status"], "requested")
                    result = await manager.run_work_task(created["task_id"])
                    self.assertTrue(result["ok"])
                    self.assertEqual(result["task"]["status"], "completed")
                    fhir_task = store.get_resource("Task", created["task_id"])["resource"]
                    self.assertEqual(fhir_task["status"], "completed")
                    self.assertTrue(result["task"]["result"]["summary"])
                finally:
                    await manager.stop()

    async def test_resolved_incident_generates_postmortem(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "postmortem.db")
            store.initialize()
            with patch("backend.simulator.MLLP_PORT", 0):
                manager = SimulationManager(store)
                manager.runtime.mode = "deterministic"
                manager.runtime._checked = True
                manager.runtime._ollama_available = False
                await manager.start()
                try:
                    incident = await manager.inject_incident("lab_delay")
                    await asyncio.gather(*list(manager.incident_tasks))
                    report = store.get_postmortem(incident["incident_id"])
                    self.assertIsNotNone(report)
                    self.assertEqual(report["final_status"], "resolved")
                    self.assertTrue(report["corrective_actions"])
                finally:
                    await manager.stop()


if __name__ == "__main__":
    unittest.main()
