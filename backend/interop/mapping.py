from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .hl7 import parse_segments

ROOT = Path(__file__).resolve().parents[2]
PROFILE_DIR = ROOT / "config" / "mapping_profiles"


class MappingEngine:
    """Small, local and inspectable HL7-to-FHIR mapping profile engine."""

    def __init__(self, profile_dir: Path | str = PROFILE_DIR, active_profile: str = "h24_default"):
        self.profile_dir = Path(profile_dir)
        self.active_profile = active_profile
        self._profiles: dict[str, dict[str, Any]] = {}
        self.reload()
        if self.active_profile not in self._profiles and self._profiles:
            self.active_profile = sorted(self._profiles)[0]

    def reload(self) -> None:
        self._profiles = {}
        if not self.profile_dir.exists():
            return
        for path in sorted(self.profile_dir.glob("*.json")):
            try:
                profile = json.loads(path.read_text(encoding="utf-8"))
                if profile.get("id") and isinstance(profile.get("rules"), list):
                    self._profiles[profile["id"]] = profile
            except (OSError, json.JSONDecodeError):
                continue

    @property
    def profile(self) -> dict[str, Any]:
        return self._profiles.get(self.active_profile, {"id": self.active_profile, "name": self.active_profile, "rules": []})

    def select(self, profile_id: str) -> bool:
        if profile_id not in self._profiles:
            return False
        self.active_profile = profile_id
        return True

    def list_profiles(self) -> list[dict[str, Any]]:
        return [
            {"id": p["id"], "name": p.get("name", p["id"]), "version": p.get("version", "1.0.0"),
             "description": p.get("description", ""), "rule_count": len(p.get("rules", [])),
             "rules": p.get("rules", [])}
            for p in self._profiles.values()
        ]

    @staticmethod
    def _extract(raw: str, source: str, occurrence: int = 0) -> str:
        # Supported selectors: PID-3, PID-5.1, OBX-3.2. Segment occurrence is
        # explicit in the method argument, allowing repeated OBX segments.
        match = re.fullmatch(r"([A-Z0-9]{3})-(\d+)(?:\.(\d+))?", source.strip())
        if not match:
            return ""
        segment_name, field_number, component_number = match.groups()
        segments = [s for s in parse_segments(raw) if s["segment"] == segment_name]
        if occurrence < 0 or occurrence >= len(segments):
            return ""
        fields = segments[occurrence]["fields"]
        index = int(field_number) - 1
        if index < 0 or index >= len(fields):
            return ""
        value = fields[index]
        if component_number:
            components = value.split("^")
            component_index = int(component_number) - 1
            return components[component_index] if 0 <= component_index < len(components) else ""
        return value

    @staticmethod
    def _transform(value: str, transform: str | None) -> Any:
        if value == "":
            return None
        if transform == "hl7_date":
            return f"{value[:4]}-{value[4:6]}-{value[6:8]}" if re.fullmatch(r"\d{8}", value) else value
        if transform == "gender":
            return {"M": "male", "F": "female", "O": "other", "U": "unknown", "A": "other", "N": "unknown"}.get(value.upper(), "unknown")
        if transform == "location_ref":
            parts = value.split("^")
            location_id = "-".join(part for part in parts[:2] if part)
            return f"Location/{location_id}" if location_id else None
        if transform == "patient_ref":
            identifier = value.split("^")[0].strip()
            return f"Patient/{identifier}" if identifier else None
        if transform == "practitioner_ref":
            identifier = value.split("^")[0].strip()
            return f"Practitioner/{identifier}" if identifier else None
        if transform == "hl7_datetime":
            try:
                parsed = datetime.strptime(value[:14].ljust(14, "0"), "%Y%m%d%H%M%S")
                return parsed.replace(tzinfo=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
            except ValueError:
                return None
        if transform == "number":
            try:
                return float(value)
            except ValueError:
                return None
        if transform == "trim":
            return value.strip()
        return value

    def value(self, raw: str, resource_type: str, target: str, default: Any = None,
              occurrence: int = 0) -> Any:
        for rule in self.profile.get("rules", []):
            if rule.get("resourceType") != resource_type or rule.get("target") != target:
                continue
            value = self._extract(raw, rule.get("source", ""), occurrence)
            if not value and rule.get("fallback"):
                value = self._extract(raw, rule["fallback"], occurrence)
            transformed = self._transform(value, rule.get("transform"))
            return default if transformed is None else transformed
        return default

    def apply(self, raw: str, resource: dict[str, Any], occurrence: int = 0) -> dict[str, Any]:
        resource_type = resource.get("resourceType")
        for rule in self.profile.get("rules", []):
            if rule.get("resourceType") != resource_type:
                continue
            value = self.value(raw, resource_type, rule.get("target", ""), occurrence=occurrence)
            if value is not None:
                self._set_path(resource, rule["target"], value)
        return resource

    @staticmethod
    def _set_path(target: dict[str, Any], path: str, value: Any) -> None:
        raw_tokens = re.findall(r"([A-Za-z][A-Za-z0-9]*)(?:\[(\d+)\])?", path)
        tokens = [(key, array_index or None) for key, array_index in raw_tokens]
        if not tokens:
            return
        current: Any = target
        for index, (key, array_index) in enumerate(tokens):
            last = index == len(tokens) - 1
            if isinstance(current, list):
                return
            if array_index is not None:
                current.setdefault(key, [])
                while len(current[key]) <= int(array_index):
                    current[key].append({})
                if last:
                    current[key][int(array_index)] = value
                else:
                    current = current[key][int(array_index)]
            elif last:
                current[key] = value
            else:
                current.setdefault(key, {})
                current = current[key]

    def trace(self, raw: str) -> list[dict[str, Any]]:
        trace = []
        for rule in self.profile.get("rules", []):
            value = self._extract(raw, rule.get("source", ""))
            used_source = rule.get("source", "")
            if not value and rule.get("fallback"):
                value = self._extract(raw, rule["fallback"])
                used_source = rule["fallback"]
            trace.append({
                "resourceType": rule.get("resourceType"), "target": rule.get("target"),
                "source": rule.get("source"), "used_source": used_source if value else None,
                "raw_value": value, "transformed_value": self._transform(value, rule.get("transform")),
                "transform": rule.get("transform", "identity"), "description": rule.get("description", ""),
                "applied": bool(value),
            })
        return trace
