import tempfile
import unittest
import sqlite3
from pathlib import Path

from backend.store import Store


class ResourceHistoryTests(unittest.TestCase):
    def test_resource_versions_are_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "history.db")
            store.initialize()
            store.save_resource({"resourceType": "Patient", "id": "P-1", "active": True})
            store.save_resource({"resourceType": "Patient", "id": "P-1", "active": False})
            history = store.get_resource_history("Patient", "P-1")
            self.assertEqual([item["version"] for item in history], [1, 2])
            self.assertTrue(history[0]["resource"]["active"])
            self.assertFalse(history[1]["resource"]["active"])

    def test_v010_resource_history_and_validation_are_migrated(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "old-version.db"
            conn = sqlite3.connect(db_path)
            try:
                with conn:
                    conn.execute("CREATE TABLE simulation (id INTEGER PRIMARY KEY, status TEXT, scenario TEXT, started_at TEXT, finished_at TEXT, current_step TEXT, updated_at TEXT)")
                    conn.execute("INSERT INTO simulation VALUES (1,'idle','old',NULL,NULL,NULL,'2026-01-01T00:00:00Z')")
                    conn.execute("CREATE TABLE resources (seq INTEGER PRIMARY KEY AUTOINCREMENT, resource_type TEXT NOT NULL, resource_id TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, status TEXT NOT NULL DEFAULT 'valid', resource_json TEXT NOT NULL, source_message_id TEXT, updated_at TEXT NOT NULL, UNIQUE(resource_type,resource_id))")
                    conn.execute("INSERT INTO resources(resource_type,resource_id,version,status,resource_json,updated_at) VALUES(?,?,?,?,?,?)",
                                 ("Patient", "P-OLD", 2, "valid", '{"resourceType":"Patient","id":"P-OLD"}', "2026-01-01T00:00:00Z"))
                    conn.execute("CREATE TABLE messages (seq INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT UNIQUE NOT NULL,timestamp TEXT NOT NULL,direction TEXT NOT NULL,message_type TEXT NOT NULL,control_id TEXT NOT NULL,source TEXT NOT NULL,status TEXT NOT NULL,raw TEXT NOT NULL,ack TEXT,validation TEXT,workflow_id TEXT)")
                    conn.execute("INSERT INTO messages(id,timestamp,direction,message_type,control_id,source,status,raw,validation) VALUES(?,?,?,?,?,?,?,?,?)",
                                 ("M-OLD", "2026-01-01T00:00:00Z", "outbound", "ADT^A01", "OLD-1", "Admisiones", "accepted", "MSH|x", "{'valid': True, 'errors': []}"))
            finally:
                conn.close()
            store = Store(db_path)
            store.initialize()
            history = store.get_resource_history("Patient", "P-OLD")
            self.assertEqual(len(history), 1)
            self.assertEqual(history[0]["version"], 2)
            old_message = store.get_message("M-OLD")
            self.assertTrue(old_message["validation"]["valid"])

    def test_settings_survive_simulation_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "settings.db")
            store.initialize()
            store.set_setting("mapping_profile", "h24_legacy")
            store.reset()
            self.assertEqual(store.get_setting("mapping_profile"), "h24_legacy")


if __name__ == "__main__":
    unittest.main()
