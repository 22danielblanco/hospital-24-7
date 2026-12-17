import unittest

from backend.interop.hl7 import build_adt_a01, parse_ack
from backend.interop.mllp import MLLPServer
from backend.store import Store
import tempfile
from pathlib import Path


class MLLPTests(unittest.IsolatedAsyncioTestCase):
    async def test_local_mllp_round_trip_returns_ack(self):
        server = MLLPServer("127.0.0.1", 0)
        await server.start()
        try:
            message = build_adt_a01("P-000124", "GARCIA", "ALEX", "19620101", "E-000124", "MED^201^1^HOSP", "TEST-MLLP")
            ack = await server.send(message)
            self.assertEqual(parse_ack(ack)["code"], "AA")
            self.assertEqual(server.received_count, 1)
        finally:
            await server.stop()

    async def test_duplicate_control_id_returns_application_reject(self):
        server = MLLPServer("127.0.0.1", 0)
        await server.start()
        try:
            message = build_adt_a01("P-000124", "GARCIA", "ALEX", "19620101", "E-000124", "MED^201^1^HOSP", "TEST-DUP")
            first = await server.send(message)
            second = await server.send(message)
            self.assertEqual(parse_ack(first)["code"], "AA")
            self.assertEqual(parse_ack(second)["code"], "AR")
            self.assertEqual(server.duplicate_count, 1)
        finally:
            await server.stop()

    async def test_duplicate_registry_survives_server_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "mllp-registry.db")
            store.initialize()
            message = build_adt_a01("P-000124", "GARCIA", "ALEX", "19620101", "E-000124", "MED^201^1^HOSP", "TEST-PERSISTENT-DUP")
            first_server = MLLPServer("127.0.0.1", 0, control_id_registry=store.register_hl7_control_id)
            await first_server.start()
            try:
                self.assertEqual(parse_ack(await first_server.send(message))["code"], "AA")
            finally:
                await first_server.stop()
            second_server = MLLPServer("127.0.0.1", 0, control_id_registry=store.register_hl7_control_id)
            await second_server.start()
            try:
                duplicate_ack = await second_server.send(message)
                self.assertEqual(parse_ack(duplicate_ack)["code"], "AR")
                self.assertEqual(second_server.duplicate_count, 1)
            finally:
                await second_server.stop()

    async def test_invalid_message_returns_error_ack(self):
        server = MLLPServer("127.0.0.1", 0)
        await server.start()
        try:
            ack = await server.send("PID|1||P-1\r")
            self.assertEqual(parse_ack(ack)["code"], "AE")
            self.assertEqual(server.rejected_count, 1)
        finally:
            await server.stop()


if __name__ == "__main__":
    unittest.main()
