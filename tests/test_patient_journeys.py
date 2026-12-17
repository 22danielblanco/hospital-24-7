import tempfile
import unittest
from pathlib import Path

from backend.store import Store


class PatientJourneyStoreTests(unittest.TestCase):
    def test_journey_is_persisted_updated_and_removed_on_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "hospital.db")
            store.initialize()
            created = store.create_patient_journey(
                "JNY-TEST-01", "SIM-001", "Paciente de prueba", "Urgencias",
                "Entrada principal", "entrada", status="queued", progress=0,
                source="Tráfico demostrativo", workflow_id="WF-TEST")
            self.assertEqual(created["status"], "queued")
            updated = store.update_patient_journey(
                "JNY-TEST-01", current_stage="Triaje", location="urgencias",
                status="in_progress", progress=25)
            self.assertEqual(updated["progress"], 25)
            self.assertEqual(store.get_patient_journeys()[0]["location"], "urgencias")
            completed = store.update_patient_journey(
                "JNY-TEST-01", current_stage="Alta", location="salida",
                status="completed", progress=100)
            self.assertIsNotNone(completed["completed_at"])
            self.assertEqual(completed["progress"], 100)
            store.reset()
            self.assertEqual(store.get_patient_journeys(), [])


if __name__ == "__main__":
    unittest.main()
