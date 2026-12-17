import tempfile
import unittest
from pathlib import Path
from backend.store import Store


class WardTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / "ward.db")
        self.store.initialize()

    def test_journey_persistence_and_reset(self):
        self.store.create_patient_journey("j", "p", "Alex", "Ingreso", "Entrada", "entrada")
        self.store.update_patient_journey("j", progress=94, status="waiting_approval")
        self.store.update_patient_journey("j", progress=94)
        self.store.update_patient_journey("j", progress=94, status="paused")
        self.store.initialize()
        self.assertEqual([r["status"] for r in self.store.ward_history()["steps"]],
                         ["queued", "waiting_approval", "paused"])
        self.store.reset()
        self.assertFalse(self.store.ward_history()["steps"])

    def test_resource_versions_stay_attached_to_the_original_message(self):
        for kind in ("ADT^A01", "ADT^A03"):
            self.store.add_message(dict(id=kind, direction="outbound", message_type=kind,
                                        control_id=kind, source="Test", status="accepted",
                                        raw="", ack="", validation={}, workflow_id="w"))
            self.store.save_resource(dict(resourceType="Encounter", id="E1"), source_message_id=kind)
        self.assertEqual([(r["source_message_id"], r["version"]) for r in self.store.ward_history()["links"]],
                         [("ADT^A01", 1), ("ADT^A03", 2)])
