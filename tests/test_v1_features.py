import asyncio
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from backend.store import Store
from backend.v1_features import PharmacyInventory, OperationalAnalytics, SCENARIOS
from backend.interop.hl7 import build_orm_cancel, validate_message, parse_segments, field_value
from backend.interop.fhir import revoke_service_request, validate_fhir_resource
from backend.simulator import SimulationManager


class PharmacyInventoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "hospital.db")
        self.store.initialize()
        self.pharmacy = PharmacyInventory(self.store)
        self.pharmacy.initialize()

    def tearDown(self):
        self.tmp.cleanup()

    def test_reservation_reduces_available_stock_and_dispense_consumes_stock(self):
        before = next(item for item in self.pharmacy.get_inventory() if item["item_id"] == "H24-001")
        self.assertEqual((before["on_hand"], before["reserved"], before["available"]), (8, 0, 8))
        reservation = self.pharmacy.reserve("H24-001", 2, "ORD-TEST-001", "P-TEST", "E-TEST")
        during = next(item for item in self.pharmacy.get_inventory() if item["item_id"] == "H24-001")
        self.assertEqual((during["on_hand"], during["reserved"], during["available"]), (8, 2, 6))
        self.assertEqual(self.pharmacy.dispense(reservation["reservation_id"])["status"], "dispensed")
        # Dispensing is idempotent and cannot decrement stock a second time.
        self.pharmacy.dispense(reservation["reservation_id"])
        after = next(item for item in self.pharmacy.get_inventory() if item["item_id"] == "H24-001")
        self.assertEqual((after["on_hand"], after["reserved"], after["available"]), (6, 0, 6))

    def test_insufficient_stock_is_rejected_without_partial_reservation(self):
        with self.assertRaisesRegex(ValueError, "Stock insuficiente"):
            self.pharmacy.reserve("H24-003", 4, "ORD-TEST-002")
        item = next(item for item in self.pharmacy.get_inventory() if item["item_id"] == "H24-003")
        self.assertEqual(item["reserved"], 0)
        self.assertEqual(item["available"], 3)

    def test_cancel_releases_reserved_stock(self):
        reservation = self.pharmacy.reserve("H24-002", 2, "ORD-TEST-003")
        cancelled = self.pharmacy.cancel(reservation["reservation_id"])
        self.assertEqual(cancelled["status"], "cancelled")
        item = next(item for item in self.pharmacy.get_inventory() if item["item_id"] == "H24-002")
        self.assertEqual((item["on_hand"], item["reserved"], item["available"]), (5, 0, 5))

    def test_adjustment_cannot_reduce_stock_below_reservations(self):
        self.pharmacy.reserve("H24-001", 7, "ORD-TEST-004")
        with self.assertRaisesRegex(ValueError, "por debajo de las unidades reservadas"):
            self.pharmacy.adjust_stock("H24-001", -2, "Ajuste por recuento")
        item = next(item for item in self.pharmacy.get_inventory() if item["item_id"] == "H24-001")
        self.assertEqual(item["on_hand"], 8)
        self.assertEqual(item["reserved"], 7)

    def test_order_id_is_idempotent_for_same_active_reservation(self):
        first = self.pharmacy.reserve("H24-001", 1, "ORD-TEST-005")
        second = self.pharmacy.reserve("H24-001", 1, "ORD-TEST-005")
        self.assertEqual(first["reservation_id"], second["reservation_id"])
        self.assertEqual(len([r for r in self.pharmacy.get_reservations() if r["order_id"] == "ORD-TEST-005"]), 1)

    def test_order_id_cannot_be_reused_for_a_different_patient_context(self):
        self.pharmacy.reserve("H24-001", 1, "ORD-TEST-006", "P-ONE", "E-ONE")
        with self.assertRaisesRegex(ValueError, "ya tiene una reserva"):
            self.pharmacy.reserve("H24-001", 1, "ORD-TEST-006", "P-TWO", "E-TWO")


class AnalyticsAndScenarioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "hospital.db")
        self.store.initialize()
        self.pharmacy = PharmacyInventory(self.store)
        self.pharmacy.initialize()
        self.analytics = OperationalAnalytics(self.store, self.pharmacy)

    def tearDown(self):
        self.tmp.cleanup()

    def test_analytics_returns_persisted_operational_counts(self):
        task = self.store.create_work_task("Revisar muestra", "Tarea sintética", "laboratorio", "lab")
        self.store.claim_work_task(task["task_id"], "lab")
        self.store.update_work_task(task["task_id"], "completed", {"ok": True})
        report = self.analytics.overview()
        self.assertEqual(report["tasks"]["total"], 1)
        self.assertEqual(report["tasks"]["by_status"]["completed"], 1)
        self.assertEqual(report["tasks"]["by_department"][0]["department"], "laboratorio")
        self.assertEqual(report["beds"]["total"], 10)
        self.assertEqual(report["pharmacy"]["items"], 3)
        self.assertIsNotNone(report["tasks"]["mean_queue_wait_seconds"])

    def test_scenario_catalog_has_four_known_exercises(self):
        ids = {scenario["scenario_id"] for scenario in SCENARIOS}
        self.assertEqual(ids, {"standard", "interop_stress", "lab_delay", "capacity_review"})
        self.assertIsNone(next(s for s in SCENARIOS if s["scenario_id"] == "standard")["incident_type"])


class OrderLifecycleTests(unittest.TestCase):
    def test_orm_cancel_uses_orc_ca_and_is_structurally_valid(self):
        message = build_orm_cancel("P-TEST", "E-TEST", "ORD-TEST", "CANCEL-001")
        validation = validate_message(message)
        self.assertTrue(validation["valid"], validation["errors"])
        segments = parse_segments(message)
        self.assertEqual(field_value(segments, "ORC", 1), "CA")
        self.assertEqual(field_value(segments, "ORC", 2), "ORD-TEST")

    def test_service_request_revocation_preserves_resource_and_reason(self):
        source = {"resourceType":"ServiceRequest", "id":"ORD-TEST", "status":"active",
                  "intent":"order", "code":{"text":"Synthetic lab order"},
                  "subject":{"reference":"Patient/P-TEST"}}
        revoked = revoke_service_request(source, "Cancelled by test")
        self.assertEqual(revoked["status"], "revoked")
        self.assertEqual(revoked["statusReason"]["text"], "Cancelled by test")
        self.assertEqual(source["status"], "active")
        self.assertTrue(validate_fhir_resource(revoked)["valid"])

    def test_completed_service_request_cannot_be_revoked(self):
        source = {"resourceType":"ServiceRequest", "id":"ORD-TEST", "status":"completed"}
        with self.assertRaisesRegex(ValueError, "Solo se pueden revocar"):
            revoke_service_request(source)


class SimulationPharmacyIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_main_demo_reserves_and_dispenses_synthetic_stock(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "hospital.db")
            store.initialize()
            pharmacy = PharmacyInventory(store)
            pharmacy.initialize()
            with patch("backend.simulator.SIMULATION_STEP_DELAY", 0.01), patch("backend.simulator.MLLP_PORT", 0):
                manager = SimulationManager(store, pharmacy=pharmacy)
                manager.runtime.mode = "deterministic"
                manager.runtime._checked = True
                manager.runtime._ollama_available = False
                await manager.start()
                try:
                    await manager.start_demo()
                    for _ in range(500):
                        if store.get_simulation()["status"] == "waiting_approval":
                            break
                        await asyncio.sleep(0.01)
                    self.assertEqual(store.get_simulation()["status"], "waiting_approval")
                    item = next(x for x in pharmacy.get_inventory() if x["item_id"] == "H24-001")
                    self.assertEqual(item["on_hand"], 7)
                    self.assertEqual(item["reserved"], 0)
                    reservation = next(x for x in pharmacy.get_reservations() if x["order_id"] == manager.medication_order_id)
                    self.assertEqual(reservation["status"], "dispensed")
                    approval = next(a for a in store.get_approvals() if a["status"] == "pending")
                    await manager.resolve_approval(approval["id"], "approve", "Integration test")
                    await manager.task
                finally:
                    await manager.stop()

    async def test_stock_persists_across_reset_and_new_run_uses_new_order_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "hospital.db")
            store.initialize()
            pharmacy = PharmacyInventory(store)
            pharmacy.initialize()
            with patch("backend.simulator.SIMULATION_STEP_DELAY", 0.005), patch("backend.simulator.MLLP_PORT", 0):
                manager = SimulationManager(store, pharmacy=pharmacy)
                manager.runtime.mode = "deterministic"
                manager.runtime._checked = True
                manager.runtime._ollama_available = False
                await manager.start()
                try:
                    order_ids = []
                    for run_number in range(2):
                        await manager.start_demo()
                        for _ in range(500):
                            if store.get_simulation()["status"] == "waiting_approval":
                                break
                            await asyncio.sleep(0.01)
                        self.assertEqual(store.get_simulation()["status"], "waiting_approval")
                        order_ids.append(manager.medication_order_id)
                        approval = next(a for a in store.get_approvals() if a["status"] == "pending")
                        await manager.resolve_approval(approval["id"], "reject", f"Run {run_number}")
                        await manager.task
                        if run_number == 0:
                            await manager.reset()
                    item = next(x for x in pharmacy.get_inventory() if x["item_id"] == "H24-001")
                    self.assertEqual(item["on_hand"], 6)
                    self.assertEqual(len(set(order_ids)), 2)
                    self.assertEqual(len([r for r in pharmacy.get_reservations() if r["status"] == "dispensed"]), 2)
                finally:
                    await manager.stop()


if __name__ == "__main__":
    unittest.main()
