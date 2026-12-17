import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.agents.proactive import ProactiveAgentMonitor
from backend.store import Store


class ProactiveMonitorTests(unittest.TestCase):
    def setUp(self):
        self.monitor = ProactiveAgentMonitor(stale_task_minutes=3)
        self.now = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)

    def test_clean_snapshot_has_no_signals(self):
        snapshot = {
            "tasks": [], "pharmacy_inventory": [], "resources": [],
            "beds": [{"status": "available"} for _ in range(8)],
            "mllp": {"rejected_count": 0}, "incidents": [], "runtime": {"last_error": None},
        }
        self.assertEqual(self.monitor.detect(snapshot, self.now), [])

    def test_detects_failed_and_stale_tasks(self):
        old = (self.now - timedelta(minutes=8)).isoformat()
        snapshot = {"tasks": [
            {"task_id": "T-1", "title": "Revisar muestra", "status": "queued",
             "assignee": "lab", "created_at": old},
            {"task_id": "T-2", "title": "Validar HL7", "status": "failed",
             "assignee": "interop", "error": "ACK AE"},
        ]}
        signals = self.monitor.detect(snapshot, self.now)
        types = {item["signal_type"] for item in signals}
        self.assertEqual(types, {"stale_task", "failed_task"})
        self.assertEqual(next(item for item in signals if item["signal_type"] == "stale_task")["agent_id"], "lab")

    def test_detects_stock_fhir_beds_hl7_and_critical_incident(self):
        snapshot = {
            "tasks": [],
            "pharmacy_inventory": [{"item_id": "MED-1", "display": "Suero", "low_stock": True,
                                    "available": 0, "on_hand": 2, "reserved": 2, "reorder_level": 3}],
            "resources": [{"resourceType": "Observation", "id": "OBS-1", "status": "invalid"}],
            "beds": [{"status": "occupied"} for _ in range(7)] + [{"status": "available"}],
            "mllp": {"rejected_count": 2, "duplicate_count": 3, "received_count": 12},
            "messages": [
                {"status": "rejected", "control_id": "CTRL-1", "timestamp": self.now.isoformat()},
                {"status": "duplicate", "control_id": "CTRL-2", "timestamp": self.now.isoformat()},
            ],
            "incidents": [{"incident_id": "INC-1", "status": "open", "severity": "critical",
                           "assigned_agent": "admissions", "title": "Identidad"}],
            "runtime": {"last_error": "Ollama timeout"},
        }
        signals = self.monitor.detect(snapshot, self.now)
        types = {item["signal_type"] for item in signals}
        self.assertTrue({"pharmacy_low_stock", "invalid_fhir_resource", "bed_capacity",
                         "hl7_rejections", "hl7_duplicates", "critical_incident_open", "local_runtime_error"}.issubset(types))

    def test_hl7_alerts_use_recent_messages_not_lifetime_counters(self):
        old = (self.now - timedelta(minutes=25)).isoformat()
        snapshot = {
            "tasks": [], "pharmacy_inventory": [], "resources": [],
            "beds": [{"status": "available"} for _ in range(8)],
            "mllp": {"rejected_count": 25, "duplicate_count": 12, "received_count": 200},
            "messages": [
                {"status": "rejected", "control_id": "OLD-1", "timestamp": old},
                {"status": "duplicate", "control_id": "OLD-2", "timestamp": old},
            ],
            "incidents": [], "runtime": {"last_error": None},
        }
        types = {item["signal_type"] for item in self.monitor.detect(snapshot, self.now)}
        self.assertNotIn("hl7_rejections", types)
        self.assertNotIn("hl7_duplicates", types)

    def test_store_deduplicates_occurrences_and_clears_vanished_signals(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        store = Store(Path(tmp.name) / "hospital.db")
        store.initialize()
        signal = {"fingerprint": "failed_task:T-9", "signal_type": "failed_task",
                  "severity": "high", "title": "Tarea fallida", "detail": "Error",
                  "agent_id": "lab", "domain": "operations", "objective": "Investigar",
                  "evidence": {"task_id": "T-9"}}
        first = store.sync_agent_signals([signal])
        second = store.sync_agent_signals([signal])
        active = [item for item in second if item["fingerprint"] == signal["fingerprint"]][0]
        self.assertEqual(len([item for item in second if item["fingerprint"] == signal["fingerprint"]]), 1)
        self.assertEqual(active["occurrences"], 2)
        self.assertEqual(active["signal_id"], first[0]["signal_id"])
        cleared = store.sync_agent_signals([])
        self.assertEqual(store.get_agent_signal(active["signal_id"])["status"], "cleared")

    def test_signal_claim_prevents_duplicate_mission_start(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        store = Store(Path(tmp.name) / "hospital.db")
        store.initialize()
        signal = {"fingerprint": "runtime:test", "signal_type": "local_runtime_error",
                  "severity": "warning", "title": "Runtime", "detail": "timeout",
                  "agent_id": "it", "domain": "continuity", "objective": "Investigar",
                  "evidence": {}}
        created = store.sync_agent_signals([signal])[0]
        claimed = store.claim_agent_signal(created["signal_id"])
        self.assertEqual(claimed["status"], "investigating")
        self.assertIsNone(store.claim_agent_signal(created["signal_id"]))


if __name__ == "__main__":
    unittest.main()
