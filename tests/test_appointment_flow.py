import asyncio
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from backend.store import Store
from backend.simulator import SimulationManager


class AppointmentWorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def test_create_reschedule_cancel_emits_siu_and_fhir(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "appointment.db")
            store.initialize()
            with patch("backend.simulator.MLLP_PORT", 0):
                manager = SimulationManager(store)
                manager.runtime.mode = "deterministic"
                manager.runtime._checked = True
                manager.runtime._ollama_available = False
                await manager.start()
                try:
                    start = datetime.now(timezone.utc) + timedelta(days=3)
                    end = start + timedelta(minutes=30)
                    created = await manager.create_appointment({
                        "patient_id":"P-000124", "practitioner_id":"DR-0001",
                        "location_id":"CONSULT-01", "start":start, "end":end,
                        "reason":"Seguimiento simulado"
                    })
                    appointment_id = created["appointment"]["appointment_id"]
                    self.assertEqual(created["resource"]["resourceType"], "Appointment")
                    self.assertEqual(store.get_message(created["appointment"]["source_message_id"])["message_type"], "SIU^S12")
                    self.assertGreaterEqual(len(store.get_agent_messages()), 6)

                    moved_start = start + timedelta(days=1)
                    moved_end = end + timedelta(days=1)
                    moved = await manager.reschedule_appointment(appointment_id, moved_start, moved_end)
                    self.assertEqual(moved["appointment"]["start"], moved_start.isoformat(timespec="seconds").replace("+00:00", "Z"))
                    self.assertEqual(store.get_resource("Appointment", appointment_id)["version"], 2)
                    self.assertEqual(store.get_message(moved["appointment"]["source_message_id"])["message_type"], "SIU^S13")

                    cancelled = await manager.cancel_appointment(appointment_id)
                    self.assertEqual(cancelled["appointment"]["status"], "cancelled")
                    self.assertEqual(store.get_resource("Appointment", appointment_id)["resource"]["status"], "cancelled")
                    self.assertEqual(store.get_message(cancelled["appointment"]["source_message_id"])["message_type"], "SIU^S14")
                finally:
                    await manager.stop()


if __name__ == "__main__":
    unittest.main()
