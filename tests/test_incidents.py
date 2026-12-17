import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.simulator import SimulationManager
from backend.store import Store


class IncidentWorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "incidents.db")
        self.store.initialize()
        self.port_patch = patch("backend.simulator.MLLP_PORT", 0)
        self.delay_patch = patch("backend.simulator.SIMULATION_STEP_DELAY", 0.005)
        self.port_patch.start()
        self.delay_patch.start()
        self.manager = SimulationManager(self.store)
        self.manager.runtime.mode = "deterministic"
        self.manager.runtime._checked = True
        self.manager.runtime._ollama_available = False
        await self.manager.start()

    async def asyncTearDown(self):
        await self.manager.stop()
        self.port_patch.stop()
        self.delay_patch.stop()
        self.tmp.cleanup()

    async def _wait_incidents(self):
        tasks = list(self.manager.incident_tasks)
        if tasks:
            await asyncio.gather(*tasks)

    async def test_duplicate_hl7_incident_replays_message_and_gets_ar(self):
        resource_count_before = len(self.store.get_resources())
        incident = await self.manager.inject_incident("duplicate_hl7")
        await self._wait_incidents()
        saved = self.store.get_incident(incident["incident_id"])
        self.assertEqual(saved["status"], "resolved")
        self.assertEqual(saved["metadata"]["duplicate_test"]["ack_code"], "AR")
        self.assertEqual(self.manager.mllp.duplicate_count, 1)
        self.assertEqual(len(self.store.get_resources()), resource_count_before)
        self.assertTrue(any(message["recipient"] == "Álex" for message in self.store.get_agent_messages()))
        self.assertGreater(self.store.get_agent_memory("interop")["memory"].get("tasks_completed", 0), 0)

    async def test_bed_capacity_incident_escalates_and_resumes_after_human_decision(self):
        incident = await self.manager.inject_incident("bed_capacity", "Solo quedan dos camas disponibles.")
        await self._wait_incidents()
        saved = self.store.get_incident(incident["incident_id"])
        self.assertEqual(saved["status"], "waiting_approval")
        approval = self.store.get_approval(saved["approval_id"])
        self.assertEqual(approval["incident_id"], incident["incident_id"])
        self.assertEqual(saved["review"]["review_decision"], "challenge")
        result = await self.manager.resolve_approval(approval["id"], "approve", "Plan de contingencia autorizado.")
        self.assertTrue(result["ok"])
        self.assertEqual(self.store.get_incident(incident["incident_id"])["status"], "resolved")
        postmortem = self.store.get_postmortem(incident["incident_id"])
        self.assertIsNotNone(postmortem)
        self.assertEqual(postmortem["final_status"], "resolved")

    async def test_fhir_validation_incident_keeps_invalid_resource_out_of_repository(self):
        incident = await self.manager.inject_incident("fhir_validation")
        await self._wait_incidents()
        saved = self.store.get_incident(incident["incident_id"])
        self.assertEqual(saved["status"], "resolved")
        evidence = saved["metadata"]["validation_evidence"]
        self.assertFalse(evidence["valid"])
        self.assertFalse(any(r["id"] == f"OBS-INVALID-{incident['incident_id']}" for r in self.store.get_resources()))

    async def test_agent_memory_survives_simulation_reset(self):
        incident = await self.manager.inject_incident("lab_delay")
        await self._wait_incidents()
        before = self.store.get_agent_memory("lab")["memory"].get("tasks_completed", 0)
        self.assertGreater(before, 0)
        await self.manager.reset()
        after = self.store.get_agent_memory("lab")["memory"].get("tasks_completed", 0)
        self.assertEqual(after, before)
        self.assertEqual(self.store.get_incidents(), [])

    async def test_pending_discharge_approval_survives_server_restart(self):
        await self.manager.start_demo()
        for _ in range(300):
            if self.store.get_simulation()["status"] == "waiting_approval":
                break
            await asyncio.sleep(0.01)
        self.assertEqual(self.store.get_simulation()["status"], "waiting_approval")
        approval = next(item for item in self.store.get_approvals() if item["status"] == "pending")
        await self.manager.stop()
        self.manager = SimulationManager(self.store)
        self.manager.runtime.mode = "deterministic"
        self.manager.runtime._checked = True
        self.manager.runtime._ollama_available = False
        await self.manager.start()
        self.assertEqual(self.manager.workflow_id, approval["workflow_id"])
        result = await self.manager.resolve_approval(approval["id"], "approve", "Recuperación validada en test.")
        self.assertTrue(result["ok"])
        self.assertEqual(self.store.get_simulation()["status"], "completed")
        self.assertIn("ADT^A03", [item["message_type"] for item in self.store.get_messages()])
        encounter = self.store.get_resource("Encounter", "E-000124")
        self.assertEqual(encounter["resource"]["status"], "finished")


if __name__ == "__main__":
    unittest.main()
