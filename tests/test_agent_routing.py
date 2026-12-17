import unittest

from backend.agents.routing import select_specialist_referral


class SpecialistReferralRoutingTests(unittest.TestCase):
    def test_domain_recruits_missing_domain_specialist(self):
        referral = select_specialist_referral(
            domain="pharmacy", objective="Revisar el circuito operativo.", context={},
            turns=[], participants=["doctor", "nurse"],
        )
        self.assertEqual(referral["agent_id"], "pharmacy")
        self.assertTrue(referral["bounded"])

    def test_live_stock_evidence_outweighs_general_objective(self):
        referral = select_specialist_referral(
            domain="operations", objective="Revisar el funcionamiento del hospital.",
            context={"pharmacy_inventory": [{"item_id": "MED-1", "available": 0, "low_stock": True}]},
            turns=[], participants=["doctor", "nurse"],
        )
        self.assertEqual(referral["agent_id"], "pharmacy")
        self.assertIn("inventario", referral["reason"].lower())

    def test_failed_task_routes_to_its_assignee(self):
        referral = select_specialist_referral(
            domain="operations", objective="Revisar el flujo del hospital.",
            context={"tasks": [{"task_id": "T-1", "title": "Validar ORU", "assignee": "lab", "status": "failed"}]},
            turns=[], participants=["doctor", "nurse"],
        )
        self.assertEqual(referral["agent_id"], "lab")

    def test_open_lab_delay_incident_recruits_laboratory(self):
        referral = select_specialist_referral(
            domain="quality", objective="Revisar una incidencia abierta.",
            context={"incidents": [{"incident_type": "lab_delay", "status": "open",
                                   "title": "Resultado pendiente"}]},
            turns=[], participants=["doctor", "nurse"],
        )
        self.assertEqual(referral["agent_id"], "lab")

    def test_unresolved_fhir_reference_recruits_interoperability(self):
        referral = select_specialist_referral(
            domain="quality", objective="Auditar consistencia de recursos.",
            context={"resources": [{"resourceType": "Observation", "id": "OBS-1",
                                    "subject": {"reference": "Patient/MISSING"}}]},
            turns=[], participants=["doctor", "nurse"],
        )
        self.assertEqual(referral["agent_id"], "interop")

    def test_no_referral_if_required_specialist_already_participates(self):
        referral = select_specialist_referral(
            domain="pharmacy", objective="Revisar existencias de farmacia y reservas.",
            context={"pharmacy_inventory": [{"available": 0, "low_stock": True}]},
            turns=[], participants=["pharmacy", "nurse"],
        )
        self.assertIsNone(referral)

    def test_referral_is_always_at_most_one_specialist(self):
        referral = select_specialist_referral(
            domain="operations", objective="Revisar laboratorio, muestra, HL7, FHIR y stock de farmacia.",
            context={"pharmacy_inventory": [{"available": 0, "low_stock": True}],
                     "messages": [{"status": "rejected"}],
                     "tasks": [{"status": "failed", "assignee": "lab"}]},
            turns=[], participants=["doctor", "nurse"],
        )
        self.assertIsNotNone(referral)
        self.assertIn(referral["agent_id"], {"pharmacy", "interop", "lab"})
        self.assertTrue(referral["bounded"])


if __name__ == "__main__":
    unittest.main()
