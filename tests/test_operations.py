import tempfile
import unittest
import asyncio
from pathlib import Path
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

from backend.store import Store
from backend.simulator import SimulationManager


class HospitalOperationsStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "ops.db")
        self.store.initialize()

    def tearDown(self):
        self.tmp.cleanup()

    def test_bed_allocation_and_turnover(self):
        beds = self.store.get_beds()
        self.assertEqual(len(beds), 10)
        allocated = self.store.allocate_bed("P-000124", "E-OPS-01")
        self.assertIsNotNone(allocated)
        self.assertEqual(allocated["status"], "occupied")
        released = self.store.release_beds_for_encounter("E-OPS-01", "cleaning")
        self.assertEqual(len(released), 1)
        self.assertEqual(released[0]["status"], "cleaning")
        cleaned = self.store.set_bed_status(released[0]["bed_id"], "available")
        self.assertEqual(cleaned["status"], "available")

    def test_bed_assignment_is_exclusive(self):
        first = self.store.allocate_bed("P-1", "E-1")
        second = self.store.allocate_bed("P-2", "E-2", preferred_bed_id=first["bed_id"])
        self.assertIsNone(second)

    def test_appointment_conflicts_are_rejected(self):
        start = datetime.now(timezone.utc) + timedelta(days=2)
        end = start + timedelta(minutes=30)
        base = {"appointment_id":"APT-1", "patient_id":"P-000124", "practitioner_id":"DR-0001",
                "location_id":"CONSULT-01", "start":start.isoformat(), "end":end.isoformat(),
                "status":"booked", "reason":"Consulta", "source_message_id":None}
        self.store.create_appointment(base)
        conflicting = {**base, "appointment_id":"APT-2", "location_id":"MED-201"}
        with self.assertRaises(ValueError):
            self.store.create_appointment(conflicting)


    def test_same_patient_cannot_have_overlapping_appointments(self):
        start = datetime.now(timezone.utc) + timedelta(days=4)
        end = start + timedelta(minutes=30)
        self.store.create_appointment({
            "appointment_id":"APT-PAT-1", "patient_id":"P-000124", "practitioner_id":"DR-0001",
            "location_id":"CONSULT-01", "start":start.isoformat(), "end":end.isoformat(),
            "status":"booked", "reason":"Consulta", "source_message_id":None
        })
        with self.assertRaises(ValueError):
            self.store.create_appointment({
                "appointment_id":"APT-PAT-2", "patient_id":"P-000124", "practitioner_id":"DR-OTHER",
                "location_id":"MED-201", "start":start.isoformat(), "end":end.isoformat(),
                "status":"booked", "reason":"Otra consulta", "source_message_id":None
            })

    def test_start_upgrades_legacy_room_location_to_bed(self):
        old_location = {
            "resourceType":"Location", "id":"MED-201", "status":"active", "name":"Hospitalización · Unidad 2",
            "mode":"instance", "physicalType":{"coding":[{"code":"ro","display":"Room"}]}
        }
        self.store.save_resource(old_location)
        async def run():
            with patch("backend.simulator.MLLP_PORT", 0):
                manager = SimulationManager(self.store)
                await manager.start()
                try:
                    location = self.store.get_resource("Location", "MED-201")["resource"]
                    self.assertEqual(location["physicalType"]["coding"][0]["code"], "bd")
                    self.assertEqual(location["operationalStatus"]["code"], "U")
                finally:
                    await manager.stop()
        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
