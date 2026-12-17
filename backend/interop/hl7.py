from __future__ import annotations

from contextvars import ContextVar
from datetime import datetime

from typing import Any
import re

simulated_time = ContextVar("simulated_time", default=None)

FIELD = "|"
ENCODING = "^~\\&"


def ts() -> str:
    return (simulated_time.get() or datetime.now()).strftime("%Y%m%d%H%M%S")


def _msh(message_type: str, control_id: str, sending_app: str = "HOSPITAL24") -> str:
    if "^" in message_type:
        structure = {"ADT^A04":"ADT_A01", "ADT^A08":"ADT_A01",
                     "ADT^A11":"ADT_A09", "ADT^A13":"ADT_A01", "ADT^A25":"ADT_A21",
                     "SIU^S13":"SIU_S12", "SIU^S14":"SIU_S12"}.get(message_type, message_type.replace("^","_"))
        message_type += "^"+structure
    return f"MSH|{ENCODING}|{sending_app}|HOSP|INTEROP|LOCAL|{ts()}||{message_type}|{control_id}|P|2.5.1"


def _pid(patient_id: str, family: str = "GARCIA", given: str = "ALEX", birth_date: str = "19620101") -> str:
    return f"PID|1||{patient_id}^^^HOSP^MR||{family}^{given}||{birth_date}|U"


def _pv1(encounter_id: str, location: str = "MED^201^1^HOSP") -> str:
    # PV1-19 is Visit Number. Build the field array explicitly to avoid
    # accidental shifts caused by hand-counting empty pipe-delimited fields.
    fields = ["1", "I", location, "", "", "", "DR-0001^MARTIN^ANA", "", "", "MED",
              "", "", "", "", "", "", "", "", encounter_id]
    return "PV1|" + "|".join(fields)


def build_adt_a01(patient_id: str, family: str, given: str, birth_date: str,
                  encounter_id: str, location: str, control_id: str) -> str:
    return "\r".join([
        _msh("ADT^A01", control_id),
        f"EVN|A01|{ts()}",
        _pid(patient_id, family, given, birth_date),
        _pv1(encounter_id, location),
    ]) + "\r"


def build_orm_o01(patient_id: str, encounter_id: str, order_id: str,
                  control_id: str, family: str = "GARCIA", given: str = "ALEX") -> str:
    return "\r".join([
        _msh("ORM^O01", control_id, "HIS"),
        _pid(patient_id, family, given),
        _pv1(encounter_id),
        f"ORC|NW|{order_id}|||SC",
        f"OBR|1|{order_id}||58410-2^Hemograma completo^LN|||{ts()}",
    ]) + "\r"


def build_orm_cancel(patient_id: str, encounter_id: str, order_id: str, control_id: str,
                     family: str = "GARCIA", given: str = "ALEX") -> str:
    """Build an HL7 v2.5.1 ORM^O01 cancellation (ORC-1=CA)."""
    return "\r".join([
        _msh("ORM^O01", control_id, "HIS"),
        _pid(patient_id, family, given),
        _pv1(encounter_id),
        f"ORC|CA|{order_id}|||CA",
        f"OBR|1|{order_id}||58410-2^Hemograma completo^LN|||{ts()}",
    ]) + "\r"


def build_oru_r01(patient_id: str, order_id: str, specimen_id: str,
                  control_id: str, family: str = "GARCIA", given: str = "ALEX",
                  encounter_id: str = "E-000124") -> str:
    return "\r".join([
        _msh("ORU^R01", control_id, "LAB"),
        _pid(patient_id, family, given),
        _pv1(encounter_id),
        f"ORC|RE|{order_id}|||CM",
        f"OBR|1|{order_id}||58410-2^Hemograma completo^LN|||{ts()}",
        f"SPM|1|{specimen_id}&HOSP||BLD^Sangre total^HL70487",
        "OBX|1|NM|718-7^Hemoglobin^LN||13.8|g/dL|12.0-16.0|N|||F",
        "OBX|2|NM|6690-2^Leukocytes^LN||7.2|10*3/uL|4.0-11.0|N|||F",
        "OBX|3|NM|777-3^Platelets^LN||245|10*3/uL|150-450|N|||F",
    ]) + "\r"


def build_adt_a02(patient_id: str, encounter_id: str, target_location: str, control_id: str,
                  family: str = "GARCIA", given: str = "ALEX") -> str:
    """Build an ADT^A02 transfer event with the destination in PV1-3."""
    return "\r".join([
        _msh("ADT^A02", control_id, "ADT"),
        f"EVN|A02|{ts()}",
        _pid(patient_id, family, given),
        _pv1(encounter_id, target_location),
    ]) + "\r"


def build_adt_a08(patient_id: str, family: str, given: str, birth_date: str,
                  encounter_id: str, control_id: str) -> str:
    """Build an ADT^A08 patient-information update event."""
    return "\r".join([
        _msh("ADT^A08", control_id, "ADT"),
        f"EVN|A08|{ts()}",
        _pid(patient_id, family, given, birth_date),
        _pv1(encounter_id),
    ]) + "\r"


def build_adt_a03(patient_id: str, encounter_id: str, control_id: str,
                  family: str = "GARCIA", given: str = "ALEX") -> str:
    return "\r".join([
        _msh("ADT^A03", control_id),
        f"EVN|A03|{ts()}",
        _pid(patient_id, family, given),
        _pv1(encounter_id),
    ]) + "\r"


def build_rde_o11(patient_id: str, encounter_id: str, medication_order_id: str,
                  control_id: str, medication_code: str = "SIM-MED-001",
                  medication_display: str = "Preparado de simulación H24-001") -> str:
    """Create a synthetic HL7 v2.5.1 encoded pharmacy order (RDE^O11)."""
    return "\r".join([
        _msh("RDE^O11", control_id, "PHARMACY"),
        _pid(patient_id),
        _pv1(encounter_id),
        f"ORC|NW|{medication_order_id}|||SC",
        f"RXE|^^^{ts()}|{medication_code}^{medication_display}^99H24|1|1|EA^unidad^UCUM||^Uso exclusivamente simulado",
        f"TQ1|1|1|ONCE||||{ts()}",
        "RXR|PO^Oral^HL70162",
    ]) + "\r"


def build_rds_o13(patient_id: str, encounter_id: str, medication_order_id: str,
                  control_id: str, medication_code: str = "SIM-MED-001",
                  medication_display: str = "Preparado de simulación H24-001") -> str:
    """Create a synthetic HL7 v2.5.1 pharmacy dispense message (RDS^O13)."""
    return "\r".join([
        _msh("RDS^O13", control_id, "PHARMACY"),
        _pid(patient_id),
        _pv1(encounter_id),
        f"ORC|RE|{medication_order_id}|||CM",
        f"RXD|1|{medication_code}^{medication_display}^99H24|{ts()}|1|EA^unidad^UCUM||{medication_order_id}|||PH-0001^PABLO",
        "RXR|PO^Oral^HL70162",
    ]) + "\r"



def _to_hl7_dtm(value: str) -> str:
    """Convert an ISO timestamp into an HL7 DTM string (UTC when offset is present)."""
    from datetime import datetime, timezone
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc)
    return parsed.strftime("%Y%m%d%H%M%S")


def build_siu_message(event_code: str, patient_id: str, appointment_id: str,
                      practitioner_id: str, location_id: str, start: str, end: str,
                      reason: str, control_id: str) -> str:
    """Build a synthetic HL7 v2.5.1 SIU S12/S13/S14 appointment notification."""
    if event_code not in {"S12", "S13", "S14"}:
        raise ValueError("El evento SIU debe ser S12, S13 o S14.")
    start_dtm, end_dtm = _to_hl7_dtm(start), _to_hl7_dtm(end)
    duration_minutes = max(1, int((datetime.strptime(end_dtm, "%Y%m%d%H%M%S") -
                                   datetime.strptime(start_dtm, "%Y%m%d%H%M%S")).total_seconds() // 60))
    sch_fields = [
        appointment_id, f"H24-{appointment_id}", "", "", "", "ROUTINE",
        f"CONSULT^{reason}^99H24", "R^Routine^HL70276", str(duration_minutes), "MIN",
        f"^^^{start_dtm}^{end_dtm}", "", "", "", "", practitioner_id, "", "", "", "H24",
    ]
    location_parts = location_id.split("-")
    if len(location_parts) >= 3:
        pv1_location = f"{location_parts[0]}^{location_parts[1]}^{location_parts[2]}^HOSP"
    else:
        pv1_location = f"{location_id}^^^HOSP"
    return "\r".join([
        _msh(f"SIU^{event_code}", control_id, "SCHEDULER"),
        "SCH|" + "|".join(sch_fields),
        _pid(patient_id),
        f"PV1|1|O|{pv1_location}",
        "RGS|1",
        f"AIS|1|A|CONSULT^{reason}^99H24|{start_dtm}|||{duration_minutes}|MIN",
        f"AIP|1|A|{practitioner_id}^HOSP|Personnel|PHYSICIAN|{start_dtm}|||{duration_minutes}|MIN",
    ]) + "\r"


def build_siu_s12(patient_id: str, appointment_id: str, practitioner_id: str,
                  location_id: str, start: str, end: str, reason: str, control_id: str) -> str:
    return build_siu_message("S12", patient_id, appointment_id, practitioner_id, location_id, start, end, reason, control_id)


def build_siu_s13(patient_id: str, appointment_id: str, practitioner_id: str,
                  location_id: str, start: str, end: str, reason: str, control_id: str) -> str:
    return build_siu_message("S13", patient_id, appointment_id, practitioner_id, location_id, start, end, reason, control_id)


def build_siu_s14(patient_id: str, appointment_id: str, practitioner_id: str,
                  location_id: str, start: str, end: str, reason: str, control_id: str) -> str:
    return build_siu_message("S14", patient_id, appointment_id, practitioner_id, location_id, start, end, reason, control_id)


def build_ack(raw_message: str, code: str = "AA", text: str = "Message accepted") -> str:
    msh = next((line for line in raw_message.split("\r") if line.startswith("MSH|")), "")
    fields = msh.split("|")
    original_control_id = fields[9] if len(fields) > 9 else "UNKNOWN"
    ack_control_id = f"ACK-{original_control_id}"[:64]
    return "\r".join([
        _msh("ACK", ack_control_id, "INTEROP"),
        f"MSA|{code}|{original_control_id}|{text}",
    ]) + "\r"


def parse_ack(raw: str) -> dict[str, str]:
    msa = next((line for line in raw.replace("\n", "\r").split("\r") if line.startswith("MSA|")), "")
    fields = msa.split("|")
    return {
        "code": fields[1] if len(fields) > 1 else "",
        "control_id": fields[2] if len(fields) > 2 else "",
        "text": fields[3] if len(fields) > 3 else "",
    }


def message_type(raw: str) -> str:
    msh = next((line for line in raw.split("\r") if line.startswith("MSH|")), "")
    fields = msh.split("|")
    return "^".join(fields[8].split("^")[:2]) if len(fields) > 8 else "UNKNOWN"


def control_id(raw: str) -> str:
    msh = next((line for line in raw.split("\r") if line.startswith("MSH|")), "")
    fields = msh.split("|")
    return fields[9] if len(fields) > 9 else "UNKNOWN"


def parse_segments(raw: str) -> list[dict[str, Any]]:
    parsed: list[dict[str, Any]] = []
    for line in raw.replace("\n", "\r").split("\r"):
        if not line.strip():
            continue
        parts = line.split("|")
        parsed.append({"segment": parts[0], "fields": parts[1:], "raw": line})
    return parsed


def field_value(segments: list[dict[str, Any]], segment_name: str, field_number: int,
                occurrence: int = 0) -> str:
    matches = [s for s in segments if s["segment"] == segment_name]
    if occurrence >= len(matches):
        return ""
    fields = matches[occurrence]["fields"]
    return fields[field_number - 1] if 0 < field_number <= len(fields) else ""


def _orm_obr_profile():
    # The 1.3.5 validator treats all six members of the ORM choice as
    # simultaneously mandatory. This hospital issues the OBR branch only.
    from hl7apy import load_reference
    def select(ref):
        if ref[0] == "choice" and any(x[0]=="OBR" for x in ref[1]):
            return ("sequence", tuple(x for x in ref[1] if x[0]=="OBR"))
        return (ref[0], tuple((name,select(child) if kind=="GRP" else child,card,kind)
                               for name,child,card,kind in ref[1]))
    return select(load_reference("ORM_O01","Message","2.5.1"))


def validate_message(raw: str) -> dict[str, Any]:
    errors: list[str] = []
    segments = parse_segments(raw)
    names = [s["segment"] for s in segments]
    if not names or names[0] != "MSH":
        errors.append("El mensaje debe comenzar por MSH.")
    if "PID" not in names:
        errors.append("Falta el segmento PID.")
    msg_type = message_type(raw)
    msh_version = field_value(segments, "MSH", 11)
    if not msh_version:
        errors.append("Falta MSH-12 (Version ID).")
    if msg_type == "UNKNOWN":
        errors.append("Falta MSH-9 (Message Type).")
    if "PID" in names and not field_value(segments, "PID", 3):
        errors.append("Falta PID-3 (Patient Identifier List).")
    required = {
        **{"ADT^"+event:["EVN","PV1"] for event in ("A11","A13","A16","A25")},
        "ADT^A06": ["EVN", "PV1"], "ADT^A04": ["EVN", "PV1"], "ADT^A01": ["EVN", "PV1"], "ADT^A02": ["EVN", "PV1"],
        "ADT^A03": ["EVN", "PV1"], "ADT^A08": ["EVN", "PV1"],
        "ORM^O01": ["ORC", "OBR"], "ORU^R01": ["OBR", "OBX"],
        "RDE^O11": ["ORC", "RXE"], "RDS^O13": ["ORC", "RXD"],
        "SIU^S12": ["SCH", "RGS", "AIS", "AIP"],
        "SIU^S13": ["SCH", "RGS", "AIS", "AIP"],
        "SIU^S14": ["SCH", "RGS", "AIS", "AIP"],
    }
    for segment in required.get(msg_type, []):
        if segment not in names:
            errors.append(f"Falta el segmento obligatorio {segment} para {msg_type}.")
    if control_id(raw) in {"", "UNKNOWN"}:
        errors.append("MSH-10 (Message Control ID) es obligatorio.")
    if len(raw.strip()) < 30:
        errors.append("El mensaje es demasiado corto.")
    engine="local"
    try:
        from hl7apy.parser import parse_message
        engine="hl7apy"
        from hl7apy.consts import VALIDATION_LEVEL
        parsed = parse_message(raw.strip(), find_groups=True, validation_level=VALIDATION_LEVEL.STRICT)
        # hl7apy 1.3.5 puts TQ1 in the first timing group even after RXE.
        # Move only an unambiguous single encoded timing to its wire position.
        if msg_type=="RDE^O11" and names.count("TQ1")==1 and names.index("RXE")<names.index("TQ1"):
            order=parsed.rde_o11_order[0]
            if len(order.rde_o11_timing)==1 and not len(order.rde_o11_timing_encoded):
                group=order.rde_o11_timing[0]
                if len(group.children)==1 and group.children[0].name=="TQ1":
                    tq=group.children[0]
                    group.children.remove(tq)
                    order.children.remove(group)
                    order.add_group("RDE_O11_TIMING_ENCODED").add(tq)
        if msg_type=="ORM^O01":
            from hl7apy.validation import Validator
            Validator.validate(parsed, reference=_orm_obr_profile())
        else:
            parsed.validate()
    except ModuleNotFoundError as exc:
        if exc.name!="hl7apy":
            errors.append(f"hl7apy: {exc}")
    except Exception as exc:
        errors.append(f"hl7apy: {str(exc)[:160]}")
    return {"valid": not errors, "engine": engine, "errors": errors, "message_type": msg_type,
            "control_id": control_id(raw), "segments": names}


FIELD_LABELS = {
    "PID": {3: "Patient Identifier List", 5: "Patient Name", 7: "Date/Time of Birth", 8: "Administrative Sex", 11: "Patient Address"},
    "PV2": {9: "Expected Discharge Date/Time"},
    "PV1": {2: "Patient Class", 3: "Assigned Patient Location", 6: "Prior Patient Location", 19: "Visit Number"},
    "ORC": {1: "Order Control", 2: "Placer Order Number", 3: "Filler Order Number", 5: "Order Status"},
    "OBR": {2: "Placer Order Number", 4: "Universal Service Identifier", 7: "Observation Date/Time"},
    "OBX": {2: "Value Type", 3: "Observation Identifier", 4: "Observation Sub-ID", 5: "Observation Value", 6: "Units", 7: "Reference Range", 11: "Observation Result Status"},
    "SPM": {2: "Specimen ID", 4: "Specimen Type"},
    "RXE": {2: "Give Code", 3: "Give Amount - Minimum", 5: "Give Units", 7: "Provider Administration Instructions"},
    "RXD": {2: "Dispense/Give Code", 3: "Date/Time Dispensed", 4: "Actual Dispense Amount", 5: "Actual Dispense Units"},
    "SCH": {1: "Placer Appointment ID", 2: "Filler Appointment ID", 7: "Appointment Reason", 11: "Appointment Timing Quantity"},
    "AIS": {3: "Appointment Service", 4: "Start Date/Time", 7: "Duration", 8: "Duration Units"},
    "AIP": {3: "Personnel Resource ID", 6: "Start Date/Time", 9: "Duration", 10: "Duration Units"},
}


def _segment_identity_base(segment: dict[str, Any]) -> str:
    name, fields = segment["segment"], segment["fields"]
    if name == "OBX":
        return f"OBX:{fields[2] if len(fields) > 2 else ''}:{fields[3] if len(fields) > 3 else ''}"
    if name == "OBR":
        return f"OBR:{fields[1] if len(fields) > 1 else ''}:{fields[3] if len(fields) > 3 else ''}"
    if name == "SPM":
        return f"SPM:{fields[1] if len(fields) > 1 else ''}"
    if name in {"ORC", "RXE", "RXD"}:
        return f"{name}:{fields[1] if len(fields) > 1 else ''}"
    return name


def compare_messages(left_raw: str, right_raw: str) -> dict[str, Any]:
    """Compare two HL7 messages by segment identity and field number."""
    def keyed(raw: str) -> dict[str, dict[str, Any]]:
        counts: dict[str, int] = {}
        result: dict[str, dict[str, Any]] = {}
        for segment in parse_segments(raw):
            base = _segment_identity_base(segment)
            occurrence = counts.get(base, 0)
            counts[base] = occurrence + 1
            result[f"{base}:{occurrence}"] = segment
        return result

    left, right = keyed(left_raw), keyed(right_raw)
    changes: list[dict[str, Any]] = []
    for identity in sorted(set(left) | set(right)):
        lseg, rseg = left.get(identity), right.get(identity)
        name = (rseg or lseg or {}).get("segment", "?")
        if lseg is None:
            changes.append({"status": "added", "segment": name, "identity": identity,
                            "field": None, "field_name": "Segmento", "before": None, "after": (rseg or {}).get("raw", "")})
            continue
        if rseg is None:
            changes.append({"status": "removed", "segment": name, "identity": identity,
                            "field": None, "field_name": "Segmento", "before": lseg.get("raw", ""), "after": None})
            continue
        max_fields = max(len(lseg["fields"]), len(rseg["fields"]))
        for index in range(max_fields):
            before = lseg["fields"][index] if index < len(lseg["fields"]) else ""
            after = rseg["fields"][index] if index < len(rseg["fields"]) else ""
            if before == after:
                continue
            field_number = index + (2 if name == "MSH" else 1)
            label = FIELD_LABELS.get(name, {}).get(field_number, f"{name}-{field_number}")
            changes.append({"status": "modified" if before and after else "added" if after else "removed",
                            "segment": name, "identity": identity, "field": field_number,
                            "field_name": label, "before": before, "after": after})
    counts = {key: sum(1 for item in changes if item["status"] == key) for key in ("added", "removed", "modified")}
    return {"left_message_type": message_type(left_raw), "right_message_type": message_type(right_raw),
            "changes": changes, "summary": counts, "total_changes": len(changes)}
