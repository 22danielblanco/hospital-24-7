import unittest

from backend.interop.hl7 import (
    build_adt_a01, build_orm_o01, build_oru_r01, build_adt_a03,
    build_rde_o11, build_rds_o13, build_siu_s12, build_siu_s13, build_siu_s14,
    validate_message, message_type, parse_segments,
    compare_messages,
)
from backend.interop.fhir import (
    map_adt_a01, map_orm_o01, create_specimen, map_oru_r01, map_rde_o11,
    map_rds_o13, close_encounter, validate_fhir_resource, build_bundle,
    build_provenance, build_audit_event, map_siu_to_appointment,
)
from backend.interop.mapping import MappingEngine


class InteroperabilityTests(unittest.TestCase):
    def setUp(self):
        self.adt = build_adt_a01("P-000124", "GARCIA", "ALEX", "19620101", "E-000124", "MED^201^1^HOSP", "TEST-ADT")
        self.orm = build_orm_o01("P-000124", "E-000124", "ORD-0001", "TEST-ORM")
        self.oru = build_oru_r01("P-000124", "ORD-0001", "SP-0001", "TEST-ORU")
        self.a03 = build_adt_a03("P-000124", "E-000124", "TEST-A03")
        self.rde = build_rde_o11("P-000124", "E-000124", "MED-ORD-001", "TEST-RDE")
        self.rds = build_rds_o13("P-000124", "E-000124", "MED-ORD-001", "TEST-RDS")
        self.siu = build_siu_s12("P-000124", "APT-TEST-01", "DR-0001", "CONSULT-01",
                                 "2026-12-10T10:00:00Z", "2026-12-10T10:30:00Z", "Seguimiento", "TEST-SIU")

    def test_hl7_message_types_and_required_segments(self):
        expected = ((self.adt, "ADT^A01"), (self.orm, "ORM^O01"), (self.oru, "ORU^R01"),
                    (self.a03, "ADT^A03"), (self.rde, "RDE^O11"), (self.rds, "RDS^O13"),
                    (self.siu, "SIU^S12"))
        for raw, message_name in expected:
            self.assertEqual(message_type(raw), message_name)
            result = validate_message(raw)
            self.assertTrue(result["valid"], result["errors"])

    def test_adt_maps_patient_and_encounter(self):
        resources = map_adt_a01(self.adt)
        self.assertEqual([r["resourceType"] for r in resources], ["Patient", "Encounter"])
        self.assertEqual(resources[0]["id"], "P-000124")
        self.assertEqual(resources[1]["subject"]["reference"], "Patient/P-000124")
        self.assertEqual(resources[0]["birthDate"], "1962-01-01")

    def test_orm_maps_service_request(self):
        resource = map_orm_o01(self.orm)
        self.assertEqual(resource["resourceType"], "ServiceRequest")
        self.assertEqual(resource["subject"]["reference"], "Patient/P-000124")
        self.assertEqual(resource["code"]["coding"][0]["code"], "58410-2")

    def test_oru_maps_observations_and_report(self):
        resources = map_oru_r01(self.oru)
        self.assertEqual(resources[-1]["resourceType"], "DiagnosticReport")
        self.assertEqual(len(resources[-1]["result"]), 3)
        self.assertEqual(resources[0]["resourceType"], "Observation")
        self.assertEqual(resources[2]["code"]["coding"][0]["code"], "777-3")

    def test_pharmacy_messages_map_to_medication_resources(self):
        request = map_rde_o11(self.rde)
        dispense = map_rds_o13(self.rds)
        self.assertEqual(request["resourceType"], "MedicationRequest")
        self.assertEqual(request["medicationCodeableConcept"]["coding"][0]["code"], "SIM-MED-001")
        self.assertEqual(dispense["resourceType"], "MedicationDispense")
        self.assertEqual(dispense["authorizingPrescription"][0]["reference"], "MedicationRequest/MED-ORD-001")
        self.assertTrue(validate_fhir_resource(request)["valid"])
        self.assertTrue(validate_fhir_resource(dispense)["valid"])

    def test_mapping_profile_applies_configurable_fields(self):
        engine = MappingEngine()
        patient, encounter = map_adt_a01(self.adt, mapping_engine=engine)
        self.assertEqual(patient["name"][0]["family"], "GARCIA")
        self.assertEqual(patient["gender"], "unknown")
        self.assertEqual(encounter["location"][0]["location"]["reference"], "Location/MED-201")
        self.assertGreater(len(engine.trace(self.adt)), 5)
        self.assertTrue(engine.select("h24_legacy"))
        self.assertEqual(engine.active_profile, "h24_legacy")
        legacy_message = self.adt.replace("PID|1||P-000124", "PID|1|LEGACY-77|P-000124")
        legacy_patient, _ = map_adt_a01(legacy_message, mapping_engine=engine)
        self.assertEqual(legacy_patient["id"], "LEGACY-77")
        legacy_order = map_orm_o01(self.orm.replace("PID|1||P-000124", "PID|1|LEGACY-77|P-000124"), mapping_engine=engine)
        self.assertEqual(legacy_order["subject"]["reference"], "Patient/LEGACY-77")

    def test_pv1_visit_number_is_field_19(self):
        segments = parse_segments(self.adt)
        from backend.interop.hl7 import field_value
        self.assertEqual(field_value(segments, "PV1", 19), "E-000124")

    def test_sequence_diff_detects_obx_value_change(self):
        changed = self.oru.replace("||13.8|g/dL", "||14.2|g/dL")
        result = compare_messages(self.oru, changed)
        self.assertEqual(result["summary"]["modified"], 1)
        item = result["changes"][0]
        self.assertEqual(item["segment"], "OBX")
        self.assertEqual(item["field"], 5)
        self.assertEqual(item["before"], "13.8")
        self.assertEqual(item["after"], "14.2")

    def test_obx_reordering_does_not_create_false_differences(self):
        lines = [line for line in self.oru.strip().split("\r")]
        obx = [line for line in lines if line.startswith("OBX|")]
        non_obx = [line for line in lines if not line.startswith("OBX|")]
        reordered = "\r".join(non_obx + list(reversed(obx))) + "\r"
        result = compare_messages(self.oru, reordered)
        self.assertEqual(result["total_changes"], 0)

    def test_specimen_and_encounter_close(self):
        specimen = create_specimen()
        self.assertTrue(validate_fhir_resource(specimen)["valid"])
        encounter = map_adt_a01(self.adt)[1]
        closed = close_encounter(encounter)
        self.assertEqual(closed["status"], "finished")
        self.assertIn("end", closed["period"])

    def test_provenance_audit_and_bundle(self):
        provenance = build_provenance("Patient", "P-000124", 1, "HL7-1", "WF-1")
        audit = build_audit_event("Patient", "P-000124", 1, "HL7-1")
        self.assertTrue(validate_fhir_resource(provenance)["valid"])
        self.assertTrue(validate_fhir_resource(audit)["valid"])
        bundle = build_bundle([{"resource": map_adt_a01(self.adt)[0]}])
        self.assertEqual(bundle["resourceType"], "Bundle")
        self.assertEqual(bundle["total"], 1)

    def test_siu_maps_to_fhir_appointment(self):
        appointment = map_siu_to_appointment(self.siu)
        self.assertEqual(appointment["resourceType"], "Appointment")
        self.assertEqual(appointment["id"], "APT-TEST-01")
        self.assertEqual(appointment["status"], "booked")
        self.assertEqual(appointment["participant"][0]["actor"]["reference"], "Patient/P-000124")
        self.assertEqual(appointment["participant"][1]["actor"]["reference"], "Practitioner/DR-0001")
        self.assertEqual(appointment["participant"][2]["actor"]["reference"], "Location/CONSULT-01")
        from backend.interop.hl7 import field_value
        segments = parse_segments(self.siu)
        self.assertEqual(field_value(segments, "AIS", 4), "20261210100000")
        self.assertEqual(field_value(segments, "AIP", 6), "20261210100000")
        self.assertEqual(field_value(segments, "AIP", 9), "30")
        self.assertTrue(validate_fhir_resource(appointment)["valid"])
        engine = MappingEngine()
        mapped = map_siu_to_appointment(self.siu, engine)
        self.assertEqual(mapped["description"], "Seguimiento")
        self.assertEqual(mapped["participant"][1]["actor"]["reference"], "Practitioner/DR-0001")
        legacy = MappingEngine()
        self.assertTrue(legacy.select("h24_legacy"))
        legacy_message = self.siu.replace("PID|1||P-000124", "PID|1|LEGACY-124|P-000124")
        legacy_appointment = map_siu_to_appointment(legacy_message, legacy)
        self.assertEqual(legacy_appointment["participant"][0]["actor"]["reference"], "Patient/LEGACY-124")

    def test_siu_reschedule_and_cancel_events(self):
        args = ("P-000124", "APT-TEST-02", "DR-0001", "CONSULT-01",
                "2026-12-11T10:00:00Z", "2026-12-11T10:30:00Z", "Revisión")
        rescheduled = build_siu_s13(*args, "TEST-SIU13")
        cancelled = build_siu_s14(*args, "TEST-SIU14")
        self.assertTrue(validate_message(rescheduled)["valid"])
        self.assertTrue(validate_message(cancelled)["valid"])
        self.assertEqual(map_siu_to_appointment(rescheduled)["status"], "booked")
        self.assertEqual(map_siu_to_appointment(cancelled)["status"], "cancelled")

    def test_parser_exposes_segments(self):
        names = [s["segment"] for s in parse_segments(self.oru)]
        self.assertIn("MSH", names)
        self.assertIn("OBX", names)
        self.assertIn("SPM", names)




class StrictTransportTests(unittest.TestCase):
    def test_strict_grouped_parser_and_duration(self):
        from hl7apy.consts import VALIDATION_LEVEL
        from hl7apy.parser import parse_message
        from backend.interop.hl7 import field_value
        case=InteroperabilityTests()
        case.setUp()
        for raw in (case.orm,case.siu,case.rde,case.rds,case.oru,case.adt):
            parse_message(raw.strip(),find_groups=True,validation_level=VALIDATION_LEVEL.STRICT)
            result=validate_message(raw)
            self.assertEqual(result['engine'],'hl7apy')
            self.assertTrue(result['valid'],result['errors'])
        for segment,n in [('AIS',7),('AIP',9)]:
            parts=parse_segments(case.siu)
            self.assertEqual(field_value(parts,segment,n),'30')
            self.assertEqual(field_value(parts,segment,n+1),'MIN')
        self.assertFalse(validate_message(case.siu.replace('|||30|MIN','||30|MIN'))['valid'])

if __name__ == "__main__":
    unittest.main()
