from __future__ import annotations

import asyncio
from typing import Callable, Optional

from .hl7 import build_ack, control_id, validate_message

VT = b"\x0b"
FS_CR = b"\x1c\x0d"


class MLLPServer:
    """Minimal loopback-only MLLP endpoint with validation and duplicate control-ID detection."""

    def __init__(self, host: str = "127.0.0.1", port: int = 2575,
                 control_id_registry: Callable[[str, str], bool] | None = None):
        self.host = host
        self.port = port
        self.control_id_registry = control_id_registry
        self.server: Optional[asyncio.AbstractServer] = None
        self.received_count = 0
        self.accepted_count = 0
        self.rejected_count = 0
        self.duplicate_count = 0
        self.seen_control_ids: set[str] = set()

    async def start(self) -> None:
        if self.server is None:
            self.server = await asyncio.start_server(self._handle, self.host, self.port)
            if self.server.sockets:
                self.port = int(self.server.sockets[0].getsockname()[1])

    async def stop(self) -> None:
        if self.server:
            self.server.close()
            await self.server.wait_closed()
            self.server = None

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while True:
                try:
                    frame = await reader.readuntil(FS_CR)
                except (asyncio.IncompleteReadError, asyncio.LimitOverrunError):
                    break
                raw = frame[1:-len(FS_CR)] if frame.startswith(VT) else frame[:-len(FS_CR)]
                message = raw.decode("utf-8", errors="replace")
                self.received_count += 1
                message_id = control_id(message)
                validation = validate_message(message)
                if not validation["valid"]:
                    code, text = "AE", "; ".join(validation["errors"])[:180] or "Message validation error"
                    self.rejected_count += 1
                elif message_id in self.seen_control_ids:
                    code, text = "AR", "Duplicate message control ID"
                    self.duplicate_count += 1
                elif self.control_id_registry and not self.control_id_registry(message_id, validation["message_type"]):
                    code, text = "AR", "Duplicate message control ID (persistent registry)"
                    self.duplicate_count += 1
                else:
                    code, text = "AA", "Message accepted"
                    self.accepted_count += 1
                    self.seen_control_ids.add(message_id)
                ack = build_ack(message, code=code, text=text).encode("utf-8")
                writer.write(VT + ack + FS_CR)
                await writer.drain()
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    async def send(self, raw_message: str) -> str:
        reader, writer = await asyncio.open_connection(self.host, self.port)
        try:
            writer.write(VT + raw_message.encode("utf-8") + FS_CR)
            await writer.drain()
            frame = await asyncio.wait_for(reader.readuntil(FS_CR), timeout=3.0)
            if frame.startswith(VT):
                frame = frame[1:]
            return frame[:-len(FS_CR)].decode("utf-8", errors="replace")
        finally:
            writer.close()
            await writer.wait_closed()
