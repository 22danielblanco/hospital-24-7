import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.store import Store
from backend.simulator import SimulationManager


class SimulationIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def _run_scenario(self, decision: str):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "hospital-test.db")
            store.initialize()
            with patch("backend.simulator.SIMULATION_STEP_DELAY", 0.01), \
                 patch("backend.simulator.MLLP_PORT", 0):
                manager = SimulationManager(store)
                manager.runtime.mode = "deterministic"
                manager.runtime._checked = True
                manager.runtime._ollama_available = False
                await manager.start()
                try:
                    await manager.start_demo()
                    for _ in range(300):
                        if store.get_simulation()["status"] == "waiting_approval":
                            break
                        await __import__("asyncio").sleep(0.01)
                    self.assertEqual(store.get_simulation()["status"], "waiting_approval")
                    journeys = store.get_patient_journeys()
                    self.assertEqual(len(journeys), 4)
                    main_journey = next(item for item in journeys if item["source"] == "FHIR + HL7")
                    self.assertEqual(main_journey["patient_id"], "P-000124")
                    self.assertEqual(main_journey["status"], "waiting_approval")
                    self.assertEqual(main_journey["progress"], 94)
                    approval = next(a for a in store.get_approvals() if a["status"] == "pending")
                    result = await manager.resolve_approval(approval["id"], decision, "Automated test")
                    self.assertTrue(result["ok"])
                    await manager.task
                    return store.get_simulation(), store.get_messages(), store.get_resources(), store.get_agent_messages(), store.get_beds()
                finally:
                    await manager.stop()

    async def test_main_workflow_keeps_current_specialist_visibly_active_until_handoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "hospital-activity-test.db")
            store.initialize()
            with patch("backend.simulator.MLLP_PORT", 0):
                manager = SimulationManager(store)
                manager.runtime.mode = "deterministic"
                manager.runtime._checked = True
                manager.runtime._ollama_available = False
                await manager.start()
                try:
                    await manager._agent_cycle("admissions", "admission", "Registrar un ingreso de prueba.",
                                               {"patient_id": "P-TEST"}, "admisiones", retain_activity=True)
                    admissions = next(agent for agent in store.get_agents() if agent["id"] == "admissions")
                    self.assertEqual(admissions["status"], "working")
                    self.assertEqual(manager.active_demo_agent_id, "admissions")

                    await manager._agent_cycle("doctor", "order", "Solicitar una prueba de laboratorio.",
                                               {"patient_id": "P-TEST"}, "urgencias", retain_activity=True)
                    agents = {agent["id"]: agent for agent in store.get_agents()}
                    self.assertEqual(agents["admissions"]["status"], "idle")
                    self.assertEqual(agents["doctor"]["status"], "working")
                    self.assertEqual(manager.active_demo_agent_id, "doctor")
                finally:
                    await manager.stop()

    async def test_approval_finishes_encounter_and_emits_adt_a03(self):
        simulation, messages, resources, handoffs, beds = await self._run_scenario("approve")
        self.assertEqual(simulation["status"], "completed")
        self.assertEqual([m["message_type"] for m in messages], ["ADT^A01", "ORM^O01", "ORU^R01", "RDE^O11", "RDS^O13", "ADT^A03"])
        encounter = next(r for r in resources if r["resourceType"] == "Encounter")
        self.assertEqual(encounter["resource"]["status"], "finished")
        self.assertTrue(any(r["resourceType"] == "MedicationRequest" for r in resources))
        self.assertTrue(any(r["resourceType"] == "MedicationDispense" for r in resources))
        self.assertTrue(any(r["resourceType"] == "Provenance" for r in resources))
        self.assertGreaterEqual(len(handoffs), 14)
        self.assertEqual(next(b for b in beds if b["bed_id"] == "MED-201")["status"], "cleaning")
        bed_location = next(r for r in resources if r["resourceType"] == "Location" and r["id"] == "MED-201")
        self.assertEqual(bed_location["resource"]["operationalStatus"]["code"], "H")

    async def test_rejection_keeps_encounter_open(self):
        simulation, messages, resources, _, beds = await self._run_scenario("reject")
        self.assertEqual(simulation["status"], "paused")
        self.assertEqual([m["message_type"] for m in messages], ["ADT^A01", "ORM^O01", "ORU^R01", "RDE^O11", "RDS^O13"])
        encounter = next(r for r in resources if r["resourceType"] == "Encounter")
        self.assertEqual(encounter["resource"]["status"], "in-progress")
        self.assertEqual(next(b for b in beds if b["bed_id"] == "MED-201")["status"], "occupied")


if __name__ == "__main__":
    unittest.main()
