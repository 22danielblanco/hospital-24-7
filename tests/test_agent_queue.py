import asyncio
import tempfile
import unittest
from pathlib import Path

from backend.simulator import SimulationManager
from backend.store import Store


class AgentMissionQueueTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "hospital.db")
        self.store.initialize()
        self.manager = SimulationManager(self.store)
        self.manager.runtime.mode = "deterministic"
        self.manager.runtime._checked = True
        self.manager._seed_agents()

    async def asyncTearDown(self):
        if self.manager.mission_worker_task and not self.manager.mission_worker_task.done():
            self.manager.mission_worker_task.cancel()
            await asyncio.gather(self.manager.mission_worker_task, return_exceptions=True)
        self.tmp.cleanup()

    async def test_multiple_missions_can_be_queued_without_waiting_for_inference(self):
        first = await self.manager.enqueue_agent_mission(
            "Revisar demora de laboratorio",
            "Comprobar una demora sintética de laboratorio y sus dependencias.",
            "operations", ["lab", "nurse"])
        second = await self.manager.enqueue_agent_mission(
            "Revisar interoperabilidad",
            "Comprobar ACK HL7 y recursos FHIR sintéticos.",
            "interop", ["interop", "doctor"])

        self.assertEqual(first["status"], "queued")
        self.assertEqual(second["status"], "queued")
        self.assertEqual(self.manager.mission_queue.qsize(), 2)
        self.assertEqual(self.store.get_agent_mission_counts()["queued"], 2)

    async def test_queue_worker_completes_missions_serially_and_creates_office_visits(self):
        first = await self.manager.enqueue_agent_mission(
            "Revisar demora de laboratorio",
            "Comprobar una demora sintética de laboratorio y sus dependencias.",
            "operations", ["lab", "nurse"])
        second = await self.manager.enqueue_agent_mission(
            "Revisar interoperabilidad",
            "Comprobar ACK HL7 y recursos FHIR sintéticos.",
            "interop", ["interop", "doctor"])

        worker = asyncio.create_task(self.manager._agent_mission_worker())
        self.manager.mission_worker_task = worker
        for _ in range(500):
            statuses = [self.store.get_agent_mission(first["mission_id"])["status"],
                        self.store.get_agent_mission(second["mission_id"])["status"]]
            if statuses == ["pending_review", "pending_review"]:
                break
            await asyncio.sleep(0.01)
        self.assertEqual(statuses, ["pending_review", "pending_review"])
        self.assertEqual(self.store.get_agent_mission_counts()["running"], 0)
        self.assertEqual(self.store.get_agent_mission_counts()["queued"], 0)
        self.assertEqual(len(self.store.get_office_visits()), 2)
        self.assertEqual(len(self.store.get_mail()), 2)

        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        self.manager.mission_worker_task = None

    async def test_unfinished_mission_is_recovered_after_manager_start(self):
        mission = self.store.create_agent_mission_record(
            "MIS-RECOVER-01", "Recuperar comité", "Comprobar un flujo operativo sintético.",
            "operations", ["lab", "nurse"], "MIS-RECOVER-01")
        self.assertEqual(mission["status"], "queued")
        self.manager.mllp.port = 0
        await self.manager.start()
        for _ in range(500):
            current = self.store.get_agent_mission("MIS-RECOVER-01")
            if current["status"] == "pending_review":
                break
            await asyncio.sleep(0.01)
        self.assertEqual(current["status"], "pending_review")
        await self.manager.stop()
        self.manager.mission_worker_task = None

    async def test_committee_attendees_move_to_the_virtual_meeting_room(self):
        mission = self.store.create_agent_mission_record(
            "MIS-MEETING-01", "Reunión", "Revisar coordinación multidisciplinar.",
            "operations", ["lab", "nurse"])
        await self.manager._agent_mission_progress(mission["mission_id"], {
            "stage":"meeting_started", "agent_id":"lab", "summary":"Comienza la reunión."})
        agents = {item["id"]:item for item in self.store.get_agents()}
        self.assertEqual(agents["lab"]["location"], "sala_reuniones")
        self.assertEqual(agents["nurse"]["location"], "sala_reuniones")
        await self.manager._agent_mission_progress(mission["mission_id"], {
            "stage":"peer_review", "agent_id":"auditor", "summary":"Auditoría independiente."})
        agents = {item["id"]:item for item in self.store.get_agents()}
        self.assertEqual(agents["auditor"]["location"], "sala_reuniones")

    async def test_human_reply_is_recorded_and_office_visit_can_be_resolved(self):
        mission = await self.manager.enqueue_agent_mission(
            "Revisión de calidad",
            "Revisar un proceso operativo sintético y documentar el resultado.",
            "quality", ["doctor", "nurse"])
        visit = self.store.create_office_visit(
            mission["mission_id"], "doctor", "Dra. Martín",
            "Necesito una decisión", "El comité solicita una revisión humana.")
        replied = self.store.reply_office_visit(visit["visit_id"], "Aporta la evidencia de origen.")
        self.assertEqual(replied["status"], "replied")
        self.assertEqual(replied["response"], "Aporta la evidencia de origen.")
        resolved = self.store.resolve_office_visit_for_mission(
            mission["mission_id"], "Dirección aprobó el plan.")
        self.assertEqual(resolved["status"], "resolved")
        agent_answer = self.store.record_office_visit_agent_response(
            visit["visit_id"], "He contrastado la pregunta con el informe.")
        self.assertEqual(agent_answer["agent_response"], "He contrastado la pregunta con el informe.")
        self.assertEqual(self.store.get_office_visit(visit["visit_id"])["status"], "resolved")


if __name__ == "__main__":
    unittest.main()
