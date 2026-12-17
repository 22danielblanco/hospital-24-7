from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import re

from .hl7 import field_value, parse_segments, simulated_time

FHIR_BASE = "http://hospital247.local/fhir"
LOINC = "http://loinc.org"
MED_SYSTEM = "urn:hospital247:simulated-medications"


def iso_now() -> str:
    return (simulated_time.get() or datetime.now(timezone.utc)).isoformat(timespec="seconds").replace("+00:00", "Z")


def _coding(code: str, display: str, system: str = LOINC) -> dict[str, str]:
    return {"system": system, "code": code, "display": display}


def _reference(resource_type: str, resource_id: str) -> dict[str, str]:
    return {"reference": f"{resource_type}/{resource_id}"}


def map_adt_a01(raw: str, encounter_id: str = "E-000124", mapping_engine: Any = None) -> list[dict[str, Any]]:
    segments = parse_segments(raw)
    default_identifier = field_value(segments, "PID", 3).split("^")[0] or "P-000124"
    patient_identifier = default_identifier
    if mapping_engine:
        patient_identifier = mapping_engine.value(raw, "Patient", "identifier[0].value", default=default_identifier)
    patient_name = field_value(segments, "PID", 5).split("^")
    family = patient_name[0] if patient_name else "GARCIA"
    given = patient_name[1] if len(patient_name) > 1 else "ALEX"
    birth = field_value(segments, "PID", 7)
    birth_date = f"{birth[:4]}-{birth[4:6]}-{birth[6:8]}" if re.fullmatch(r"\d{8}", birth) else "1962-01-01"
    gender_code = field_value(segments, "PID", 8).upper()
    gender = {"M": "male", "F": "female", "O": "other", "U": "unknown", "A": "other", "N": "unknown"}.get(gender_code, "unknown")
    patient = {
        "resourceType": "Patient", "id": patient_identifier,
        "identifier": [{"use": "usual", "system": "urn:hospital247:mrn", "value": patient_identifier}],
        "active": True, "name": [{"use": "official", "family": family, "given": [given]}],
        "gender": gender, "birthDate": birth_date,
    }
    if mapping_engine:
        mapping_engine.apply(raw, patient)
        patient["id"] = patient.get("identifier", [{}])[0].get("value", patient_identifier) or patient_identifier
        patient_identifier = patient["id"]
    pv1_location = field_value(segments, "PV1", 3).split("^")
    location_id = "-".join(part for part in pv1_location[:2] if part) or "MED-201"
    encounter = {
        "resourceType": "Encounter", "id": encounter_id, "status": "in-progress",
        "class": {"system": "http://terminology.hl7.org/CodeSystem/v3-ActCode", "code": "IMP", "display": "inpatient encounter"},
        "subject": _reference("Patient", patient_identifier),
        "period": {"start": iso_now()},
        "location": [{"location": _reference("Location", location_id), "status": "active"}],
        "serviceProvider": _reference("Organization", "HOSP-01"),
    }
    if mapping_engine:
        mapping_engine.apply(raw, encounter)
    return [patient, encounter]


def map_orm_o01(raw: str, encounter_id: str = "E-000124", mapping_engine: Any = None) -> dict[str, Any]:
    segments = parse_segments(raw)
    patient_id = field_value(segments, "PID", 3).split("^")[0] or "P-000124"
    if mapping_engine:
        patient_id = mapping_engine.value(raw, "Patient", "identifier[0].value", default=patient_id)
    order_id = field_value(segments, "ORC", 2) or field_value(segments, "OBR", 2) or "ORD-0001"
    code_parts = field_value(segments, "OBR", 4).split("^")
    code = code_parts[0] if code_parts else "58410-2"
    display = code_parts[1] if len(code_parts) > 1 else "Hemograma completo"
    system = LOINC if len(code_parts) < 3 or code_parts[2] == "LN" else "urn:hospital247:local-codes"
    resource = {
        "resourceType": "ServiceRequest", "id": order_id, "status": "active", "intent": "order",
        "priority": "routine", "code": {"coding": [_coding(code, display, system)], "text": display},
        "subject": _reference("Patient", patient_id), "encounter": _reference("Encounter", encounter_id),
        "authoredOn": iso_now(), "requester": _reference("Practitioner", "DR-0001"),
    }
    if mapping_engine:
        mapping_engine.apply(raw, resource)
    return resource


def revoke_service_request(resource: dict[str, Any], reason: str = "Cancelación administrativa simulada") -> dict[str, Any]:
    """Return a revoked copy of an active/on-hold FHIR R4 ServiceRequest."""
    if resource.get("resourceType") != "ServiceRequest":
        raise ValueError("El recurso indicado no es una ServiceRequest.")
    if resource.get("status") not in {"active", "on-hold"}:
        raise ValueError("Solo se pueden revocar solicitudes activas o en espera.")
    updated = dict(resource)
    updated["status"] = "revoked"
    updated["statusReason"] = {"text": (reason or "Cancelación simulada")[:300]}
    return updated


def create_specimen(patient_id: str = "P-000124", specimen_id: str = "SP-0001") -> dict[str, Any]:
    return {
        "resourceType": "Specimen", "id": specimen_id, "status": "available",
        "type": {"coding": [{"system": "http://snomed.info/sct", "code": "119297000", "display": "Blood specimen"}]},
        "subject": _reference("Patient", patient_id),
        "collection": {"collectedDateTime": iso_now(), "method": {"text": "Venipuncture (simulated)"}},
    }


def map_oru_r01(raw: str, encounter_id: str = "E-000124", specimen_id: str = "SP-0001",
                mapping_engine: Any = None) -> list[dict[str, Any]]:
    segments = parse_segments(raw)
    patient_id = field_value(segments, "PID", 3).split("^")[0] or "P-000124"
    if mapping_engine:
        patient_id = mapping_engine.value(raw, "Patient", "identifier[0].value", default=patient_id)
    order_id = field_value(segments, "OBR", 2) or "ORD-0001"
    obr = field_value(segments, "OBR", 4).split("^")
    report_code = obr[0] if obr else "58410-2"
    report_display = obr[1] if len(obr) > 1 else "Hemograma completo"
    report_system = LOINC if len(obr) < 3 or obr[2] == "LN" else "urn:hospital247:local-codes"
    observations: list[dict[str, Any]] = []
    obx_segments = [s for s in segments if s["segment"] == "OBX"]
    for index, seg in enumerate(obx_segments):
        fields = seg["fields"]
        value_type = fields[1] if len(fields) > 1 else "ST"
        code_parts = (fields[2] if len(fields) > 2 else "unknown^Unknown^L").split("^")
        code = code_parts[0]
        display = code_parts[1] if len(code_parts) > 1 else code
        system = LOINC if len(code_parts) > 2 and code_parts[2] == "LN" else "urn:hospital247:local-codes"
        value = fields[4] if len(fields) > 4 else ""
        unit = fields[5] if len(fields) > 5 else ""
        ref_range = fields[6] if len(fields) > 6 else ""
        observation: dict[str, Any] = {
            "resourceType": "Observation", "id": (f"OBS-{order_id}-{index+1}" if order_id.startswith("ORD-T") else f"OBS-{index + 1:03d}"), "status": "final",
            "category": [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/observation-category", "code": "laboratory", "display": "Laboratory"}]}],
            "code": {"coding": [_coding(code, display, system)], "text": display},
            "subject": _reference("Patient", patient_id), "encounter": _reference("Encounter", encounter_id),
            "effectiveDateTime": iso_now(),
        }
        if value_type == "NM":
            try:
                numeric = float(value)
                observation["valueQuantity"] = {"value": numeric, "unit": unit,
                    "system": "http://unitsofmeasure.org", "code": unit}
            except ValueError:
                observation["valueString"] = value
        else:
            observation["valueString"] = value
        if ref_range:
            observation["referenceRange"] = [{"text": ref_range}]
        if mapping_engine:
            mapping_engine.apply(raw, observation, occurrence=index)
        observations.append(observation)
    report = {
        "resourceType": "DiagnosticReport", "id": f"DR-{order_id}", "status": "final",
        "category": [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/v2-0074", "code": "LAB", "display": "Laboratory"}]}],
        "code": {"coding": [_coding(report_code, report_display, report_system)], "text": report_display},
        "subject": _reference("Patient", patient_id), "encounter": _reference("Encounter", encounter_id),
        "effectiveDateTime": iso_now(), "issued": iso_now(),
        "specimen": [_reference("Specimen", specimen_id)],
        "result": [_reference("Observation", o["id"]) for o in observations],
    }
    return observations + [report]


def map_rde_o11(raw: str, encounter_id: str = "E-000124", mapping_engine: Any = None) -> dict[str, Any]:
    segments = parse_segments(raw)
    patient_id = field_value(segments, "PID", 3).split("^")[0] or "P-000124"
    if mapping_engine:
        patient_id = mapping_engine.value(raw, "Patient", "identifier[0].value", default=patient_id)
    order_id = field_value(segments, "ORC", 2) or "MED-ORD-001"
    code_parts = field_value(segments, "RXE", 2).split("^")
    code = code_parts[0] if code_parts else "SIM-MED-001"
    display = code_parts[1] if len(code_parts) > 1 else "Preparado de simulación H24-001"
    resource = {
        "resourceType": "MedicationRequest", "id": order_id, "status": "active", "intent": "order",
        "medicationCodeableConcept": {"coding": [_coding(code, display, MED_SYSTEM)], "text": display},
        "subject": _reference("Patient", patient_id), "encounter": _reference("Encounter", encounter_id),
        "authoredOn": iso_now(), "requester": _reference("Practitioner", "DR-0001"),
        "dosageInstruction": [{"text": "1 unidad · uso exclusivamente simulado"}],
        "dispenseRequest": {"quantity": {"value": 1, "unit": "unidad", "system": "http://unitsofmeasure.org", "code": "1"}},
    }
    if mapping_engine:
        mapping_engine.apply(raw, resource)
    return resource


def map_rds_o13(raw: str, encounter_id: str = "E-000124", medication_request_id: str = "MED-ORD-001",
                mapping_engine: Any = None) -> dict[str, Any]:
    segments = parse_segments(raw)
    patient_id = field_value(segments, "PID", 3).split("^")[0] or "P-000124"
    if mapping_engine:
        patient_id = mapping_engine.value(raw, "Patient", "identifier[0].value", default=patient_id)
    code_parts = field_value(segments, "RXD", 2).split("^")
    code = code_parts[0] if code_parts else "SIM-MED-001"
    display = code_parts[1] if len(code_parts) > 1 else "Preparado de simulación H24-001"
    dispense_date = field_value(segments, "RXD", 3)
    resource = {
        "resourceType": "MedicationDispense", "id": f"DISP-{medication_request_id}", "status": "completed",
        "medicationCodeableConcept": {"coding": [_coding(code, display, MED_SYSTEM)], "text": display},
        "subject": _reference("Patient", patient_id), "context": _reference("Encounter", encounter_id),
        "authorizingPrescription": [_reference("MedicationRequest", medication_request_id)],
        "quantity": {"value": 1, "unit": "unidad", "system": "http://unitsofmeasure.org", "code": "1"},
        # The synthetic DTM carries no timezone. Use an explicit UTC repository timestamp
        # rather than incorrectly appending Z to a local/unspecified timestamp.
        "whenHandedOver": iso_now(),
        "performer": [{"actor": _reference("Practitioner", "PH-0001")}],
    }
    if mapping_engine:
        mapping_engine.apply(raw, resource)
    return resource



def _hl7_dtm_to_iso(value: str) -> str:
    if not value:
        return iso_now()
    parsed = datetime.strptime(value[:14].ljust(14, "0"), "%Y%m%d%H%M%S")
    return parsed.replace(tzinfo=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def map_siu_to_appointment(raw: str, mapping_engine: Any = None) -> dict[str, Any]:
    """Map an SIU S12/S13/S14 notification to a FHIR R4 Appointment."""
    segments = parse_segments(raw)
    msg_type = field_value(segments, "MSH", 8)
    event_code = msg_type.split("^")[1] if "^" in msg_type else "S12"
    appointment_id = field_value(segments, "SCH", 1) or "APT-UNKNOWN"
    patient_id = field_value(segments, "PID", 3).split("^")[0] or "P-000124"
    if mapping_engine:
        patient_id = mapping_engine.value(raw, "Patient", "identifier[0].value", default=patient_id)
    reason_parts = field_value(segments, "SCH", 7).split("^")
    reason = reason_parts[1] if len(reason_parts) > 1 else (reason_parts[0] if reason_parts else "Consulta")
    timing = field_value(segments, "SCH", 11).split("^")
    if len(timing)>=5:
        timing=timing[3:5]
    start_raw = field_value(segments, "AIS", 4) or (timing[0] if timing else "")
    end_raw = timing[1] if len(timing) > 1 else ""
    practitioner_id = field_value(segments, "AIP", 3).split("^")[0] or "DR-0001"
    location_parts = field_value(segments, "PV1", 3).split("^")
    location_id = "-".join(part for part in location_parts[:2] if part) or "CONSULT-01"
    status = "cancelled" if event_code == "S14" else "booked"
    resource = {
        "resourceType": "Appointment", "id": appointment_id, "status": status,
        "description": reason, "start": _hl7_dtm_to_iso(start_raw), "end": _hl7_dtm_to_iso(end_raw),
        "appointmentType": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/v2-0276", "code": "R", "display": "Routine appointment"}]},
        "participant": [
            {"actor": _reference("Patient", patient_id), "status": "accepted"},
            {"actor": _reference("Practitioner", practitioner_id), "status": "accepted"},
            {"actor": _reference("Location", location_id), "status": "accepted"},
        ],
    }
    if mapping_engine:
        mapping_engine.apply(raw, resource)
    return resource


def map_adt_a02(raw: str, encounter: dict[str, Any]) -> dict[str, Any]:
    """Apply an ADT^A02 transfer to the active FHIR R4 Encounter location."""
    segments = parse_segments(raw)
    pv1_location = field_value(segments, "PV1", 3).split("^")
    location_id = "-".join(part for part in pv1_location[:2] if part)
    if not location_id:
        raise ValueError("ADT^A02 no contiene PV1-3 (Assigned Patient Location).")
    updated = dict(encounter)
    locations = list(updated.get("location", []))
    # Close the prior location period before adding the destination.
    for item in locations:
        if item.get("status") == "active":
            item["status"] = "completed"
            period = dict(item.get("period", {}))
            period["end"] = iso_now()
            item["period"] = period
    locations.append({"location": _reference("Location", location_id), "status": "active",
                      "period": {"start": iso_now()}})
    updated["location"] = locations
    return updated


def build_task_resource(task: dict[str, Any]) -> dict[str, Any]:
    """Build a small FHIR R4 Task resource from a local work-queue record."""
    status_map = {"queued": "requested", "in_progress": "in-progress", "completed": "completed",
                  "failed": "failed", "cancelled": "cancelled"}
    priority_map = {"routine": "routine", "urgent": "urgent", "asap": "asap", "stat": "stat"}
    agent_code = str(task.get("assignee", "")).upper().replace("-", "_")
    owner_id = f"AG-{agent_code}"[:64]
    resource: dict[str, Any] = {
        "resourceType": "Task", "id": task["task_id"],
        "status": status_map.get(task.get("status"), "requested"), "intent": "order",
        "priority": priority_map.get(task.get("priority"), "routine"),
        "code": {"text": task.get("title", "Tarea hospitalaria")},
        "description": task.get("description", ""), "authoredOn": task.get("created_at", iso_now()),
        "requester": _reference("Practitioner", "DR-0001"),
        "owner": _reference("Practitioner", owner_id),
        "executionPeriod": {"start": task.get("created_at", iso_now())},
    }
    if task.get("patient_id"):
        resource["for"] = _reference("Patient", task["patient_id"])
    if task.get("encounter_id"):
        resource["encounter"] = _reference("Encounter", task["encounter_id"])
    if task.get("completed_at"):
        resource["executionPeriod"]["end"] = task["completed_at"]
    if task.get("result"):
        resource["output"] = [{"type": {"text": "Resultado de ejecución"},
                                "valueString": str(task["result"].get("summary", "Tarea completada"))[:500]}]
    if task.get("error"):
        resource["statusReason"] = {"text": str(task["error"])[:500]}
    return resource


def close_encounter(encounter: dict[str, Any]) -> dict[str, Any]:
    updated = dict(encounter)
    updated["status"] = "finished"
    period = dict(updated.get("period", {}))
    period["end"] = iso_now()
    updated["period"] = period
    return updated


def build_provenance(resource_type: str, resource_id: str, version: int,
                     source_message_id: str | None = None, workflow_id: str | None = None) -> dict[str, Any]:
    suffix = f"{resource_type}-{resource_id}-v{version}".lower()
    provenance_id = re.sub(r"[^A-Za-z0-9.-]", "-", suffix)[:64]
    result: dict[str, Any] = {
        "resourceType": "Provenance", "id": f"prov-{provenance_id}"[:64],
        "target": [_reference(resource_type, resource_id)], "recorded": iso_now(),
        "activity": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/v3-DataOperation", "code": "UPDATE" if version > 1 else "CREATE"}]},
        "agent": [{"type": {"text": "Author"}, "who": _reference("Practitioner", "DR-0001"),
                   "onBehalfOf": _reference("Organization", "HOSP-01")}],
    }
    extensions = []
    if source_message_id:
        extensions.append({"url": "https://hospital247.local/fhir/StructureDefinition/source-hl7-message", "valueString": source_message_id})
    if workflow_id:
        extensions.append({"url": "https://hospital247.local/fhir/StructureDefinition/workflow-id", "valueString": workflow_id})
    if extensions:
        result["extension"] = extensions
    return result


def build_audit_event(resource_type: str, resource_id: str, version: int,
                      source_message_id: str | None = None) -> dict[str, Any]:
    suffix = f"{resource_type}-{resource_id}-v{version}".lower()
    audit_id = re.sub(r"[^A-Za-z0-9.-]", "-", suffix)[:64]
    event: dict[str, Any] = {
        "resourceType": "AuditEvent", "id": f"audit-{audit_id}"[:64],
        "type": {"system": "http://terminology.hl7.org/CodeSystem/audit-event-type", "code": "rest", "display": "Restful Operation"},
        "subtype": [{"system": "http://hl7.org/fhir/restful-interaction", "code": "create" if version == 1 else "update"}],
        "action": "C" if version == 1 else "U", "recorded": iso_now(), "outcome": "0",
        "agent": [{"who": _reference("Practitioner", "DR-0001"), "requestor": True}],
        "source": {"observer": _reference("Organization", "HOSP-01"), "type": [{"code": "4", "display": "Application Server"}]},
        "entity": [{"what": _reference(resource_type, resource_id), "type": {"code": "2", "display": "System Object"},
                    "role": {"code": "4", "display": "Domain Resource"}}],
    }
    if source_message_id:
        event["entity"].append({"name": "Source HL7 message", "description": source_message_id,
                                "type": {"code": "2", "display": "System Object"},
                                "role": {"code": "4", "display": "Domain Resource"}})
    return event


def build_bundle(records: list[dict[str, Any]], bundle_type: str = "collection") -> dict[str, Any]:
    if bundle_type != "collection":
        raise ValueError("En esta versión solo se exportan FHIR Bundles de tipo collection.")
    entries = []
    for record in records:
        resource = record.get("resource", record)
        resource_type = resource.get("resourceType")
        resource_id = resource.get("id")
        if not resource_type or not resource_id:
            continue
        entries.append({"fullUrl": f"{FHIR_BASE}/{resource_type}/{resource_id}", "resource": resource})
    return {"resourceType": "Bundle", "id": f"bundle-{int(datetime.now(timezone.utc).timestamp())}",
            "type": bundle_type, "timestamp": iso_now(), "total": len(entries), "entry": entries}


def validate_fhir_resource(resource: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    resource_type = resource.get("resourceType")
    if not resource_type:
        errors.append("Falta resourceType.")
    if not resource.get("id"):
        errors.append("Falta id.")
    required = {
        "Patient": ["identifier", "name"],
        "Encounter": ["status", "class", "subject"],
        "ServiceRequest": ["status", "intent", "code", "subject"],
        "EpisodeOfCare": ["status","patient"],
        "Procedure": ["status","subject","code"],
        "ImagingStudy": ["status","subject"],
        "Specimen": ["status", "subject"],
        "Observation": ["status", "code", "subject"],
        "DiagnosticReport": ["status", "code", "subject"],
        "MedicationRequest": ["status", "intent", "subject", "medicationCodeableConcept"],
        "MedicationDispense": ["status", "subject", "medicationCodeableConcept", "quantity"],
        "Appointment": ["status", "participant", "start", "end"],
        "Task": ["status", "intent", "code"],
        "CareTeam": ["status", "participant"],
        "Provenance": ["target", "recorded", "agent"],
        "AuditEvent": ["type", "action", "recorded", "agent", "source"],
        "Bundle": ["type", "entry"],
    }
    for key in required.get(str(resource_type), []):
        if key not in resource:
            errors.append(f"Falta el elemento requerido {key}.")
    try:
        import importlib
        from importlib.metadata import PackageNotFoundError, version as package_version
        module_name = str(resource_type).lower()
        model = None
        try:
            major_version = int(package_version("fhir.resources").split(".", 1)[0])
        except (PackageNotFoundError, ValueError):
            major_version = 0
        # fhir.resources 7.x uses versioned packages. Never validate an R4
        # resource against its default R5 model. Older 6.x releases expose R4
        # models at the package root.
        package_paths = ([f"fhir.resources.R4.{module_name}"] if major_version >= 7
                         else [f"fhir.resources.{module_name}"])
        for package_path in package_paths:
            try:
                module = importlib.import_module(package_path)
                model = getattr(module, str(resource_type), None)
                if model is not None:
                    break
            except ImportError:
                continue
        if model is not None:
            model.model_validate(resource)
    except Exception as exc:
        errors.append(f"FHIR R4 model: {str(exc)[:180]}")
    return {"valid": not errors, "errors": errors, "resourceType": resource_type, "id": resource.get("id")}


def base_resources() -> list[dict[str, Any]]:
    resources: list[dict[str, Any]] = [
        {"resourceType": "Organization", "id": "HOSP-01", "active": True,
         "name": "Hospital 24/7 (simulado)", "type": [{"text": "Hospital"}]},
        {"resourceType": "Practitioner", "id": "DR-0001", "active": True,
         "name": [{"family": "Martín", "given": ["Ana"], "prefix": ["Dra."]}]},
        {"resourceType": "Practitioner", "id": "PH-0001", "active": True,
         "name": [{"family": "Farmacia", "given": ["Pablo"]}]},
        {"resourceType": "Practitioner", "id": "AG-SUPERVISOR", "active": True,
         "name": [{"family": "Vega", "given": ["Dirección"]}]},
        {"resourceType": "Practitioner", "id": "AG-ADMISSIONS", "active": True,
         "name": [{"family": "Admisiones", "given": ["Lucía"]}]},
        {"resourceType": "Practitioner", "id": "AG-DOCTOR", "active": True,
         "name": [{"family": "Martín", "given": ["Ana"]}]},
        {"resourceType": "Practitioner", "id": "AG-NURSE", "active": True,
         "name": [{"family": "Enfermería", "given": ["Marcos"]}]},
        {"resourceType": "Practitioner", "id": "AG-LAB", "active": True,
         "name": [{"family": "Laboratorio", "given": ["Irene"]}]},
        {"resourceType": "Practitioner", "id": "AG-PHARMACY", "active": True,
         "name": [{"family": "Farmacia", "given": ["Pablo"]}]},
        {"resourceType": "Practitioner", "id": "AG-INTEROP", "active": True,
         "name": [{"family": "Interoperabilidad", "given": ["Nora"]}]},
        {"resourceType": "Practitioner", "id": "AG-AUDITOR", "active": True,
         "name": [{"family": "Calidad", "given": ["Álex"]}]},
        {"resourceType": "Practitioner", "id": "AG-IT", "active": True,
         "name": [{"family": "Sistemas", "given": ["Hugo"]}]},
        {"resourceType": "Patient", "id": "P-000124", "identifier": [{"use": "usual", "system": "urn:hospital247:mrn", "value": "P-000124"}],
         "active": True, "name": [{"use": "official", "family": "GARCIA", "given": ["ALEX"]}],
         "gender": "unknown", "birthDate": "1962-01-01"},
        {"resourceType": "CareTeam", "id": "CARETEAM-HOSP-01", "status": "active",
         "name": "Equipo multidisciplinar Hospital 24/7",
         "managingOrganization": _reference("Organization", "HOSP-01"),
         "participant": [
             {"role": [{"text": "Dirección médica"}], "member": _reference("Practitioner", "AG-SUPERVISOR")},
             {"role": [{"text": "Admisiones"}], "member": _reference("Practitioner", "AG-ADMISSIONS")},
             {"role": [{"text": "Medicina"}], "member": _reference("Practitioner", "AG-DOCTOR")},
             {"role": [{"text": "Enfermería"}], "member": _reference("Practitioner", "AG-NURSE")},
             {"role": [{"text": "Laboratorio"}], "member": _reference("Practitioner", "AG-LAB")},
             {"role": [{"text": "Farmacia"}], "member": _reference("Practitioner", "AG-PHARMACY")},
             {"role": [{"text": "Interoperabilidad"}], "member": _reference("Practitioner", "AG-INTEROP")},
             {"role": [{"text": "Auditoría"}], "member": _reference("Practitioner", "AG-AUDITOR")},
             {"role": [{"text": "Sistemas"}], "member": _reference("Practitioner", "AG-IT")},
         ]},
        {"resourceType": "Location", "id": "WARD-MED", "status": "active",
         "name": "Hospitalización médica", "mode": "kind",
         "physicalType": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/location-physical-type", "code": "wa", "display": "Ward"}]},
         "managingOrganization": _reference("Organization", "HOSP-01")},
        {"resourceType": "Location", "id": "CONSULT-01", "status": "active",
         "name": "Consulta 1", "mode": "instance",
         "physicalType": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/location-physical-type", "code": "ro", "display": "Room"}]},
         "managingOrganization": _reference("Organization", "HOSP-01")},
    ]
    bed_definitions = [
        ("MED-201", "Habitación 201 · Cama 1", "WARD-MED"),
        ("MED-202", "Habitación 202 · Cama 1", "WARD-MED"),
        ("MED-203", "Habitación 203 · Cama 1", "WARD-MED"),
        ("MED-204", "Habitación 204 · Cama 1", "WARD-MED"),
        ("OBS-101", "Observación 101 · Cama 1", None),
        ("OBS-102", "Observación 102 · Cama 1", None),
        ("OBS-103", "Observación 103 · Cama 1", None),
        ("UCI-301","UCI 301 · Cama 1",None),
        ("UCI-302","UCI 302 · Cama 1",None),
        ("OBS-104", "Observación 104 · Cama 1", None),
    ]
    for bed_id, name, parent in bed_definitions:
        location = {
            "resourceType": "Location", "id": bed_id, "status": "active", "name": name,
            "mode": "instance", "operationalStatus": {"system": "http://terminology.hl7.org/CodeSystem/v2-0116",
                "code": "U", "display": "Unoccupied"},
            "physicalType": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/location-physical-type", "code": "bd", "display": "Bed"}]},
            "managingOrganization": _reference("Organization", "HOSP-01"),
        }
        if parent:
            location["partOf"] = _reference("Location", parent)
        resources.append(location)
    return resources
