"""TCP interface to the controller.

Each client gets a thread that reads its requests. A client that subscribes
gets a second thread that sends it events. There is no authentication, so the
server listens only on this computer unless told otherwise.

Client sockets have a short timeout, so these threads wake up regularly and
notice when they should end. Closing a socket from another thread to wake them
is not reliable on every operating system.
"""

import logging
import os
import queue
import socket
import socketserver
import threading
from typing import Any, Self

from equipment_controller.commands import Command, CommandType, Event, EventKind
from equipment_controller.controller import Controller
from equipment_controller.errors import EquipmentError, ProtocolError
from equipment_controller.faults import FaultInjector
from equipment_controller.protocol import (
    MAX_LINE_BYTES,
    decode,
    encode,
    event_message,
    read_fault,
    read_target,
    status_fields,
)

_log = logging.getLogger(__name__)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
POLL_S = 0.1


class ControllerServer:
    """Serves one controller to any number of clients.

    The controller is started and shut down by the caller. A client that
    disconnects does not stop the robot: its commands carry on.
    """

    def __init__(
        self,
        controller: Controller,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        *,
        faults: FaultInjector | None = None,
    ) -> None:
        """Pass ``faults`` to let clients inject faults into the simulation."""
        self._tcp = _TCPServer((host, port), controller, faults)
        self._thread = threading.Thread(
            target=self._tcp.serve_forever,
            kwargs={"poll_interval": 0.05},
            name="tcp-server",
            daemon=True,
        )

    @property
    def address(self) -> tuple[str, int]:
        """The host and port in use. Useful after asking for port 0 (any free port)."""
        host, port = self._tcp.server_address[:2]
        return str(host), port

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        """Stop accepting clients, disconnect everyone and wait for their threads."""
        if self._thread.is_alive():
            self._tcp.shutdown()
            self._thread.join()
        self._tcp.closing.set()
        self._tcp.server_close()  # waits for the client threads

    def __enter__(self) -> Self:
        self.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.stop()


class _TCPServer(socketserver.ThreadingTCPServer):
    # On Windows this option would let two servers share one port.
    allow_reuse_address = os.name != "nt"

    def __init__(
        self,
        address: tuple[str, int],
        controller: Controller,
        faults: FaultInjector | None,
    ) -> None:
        self.controller = controller
        self.faults = faults
        self.closing = threading.Event()
        super().__init__(address, _ClientHandler)


class _ClientHandler(socketserver.BaseRequestHandler):
    server: _TCPServer
    request: socket.socket

    def setup(self) -> None:
        self.request.settimeout(POLL_S)
        self._received = bytearray()
        self._send_lock = threading.Lock()  # replies and events share the socket
        self._done = threading.Event()
        self._events: queue.Queue[Event] | None = None
        self._sender: threading.Thread | None = None
        self._client = "{}:{}".format(*self.client_address[:2])
        _log.info("client connected", extra={"client": self._client})

    def handle(self) -> None:
        try:
            while (line := self._read_line()) is not None:
                self._send(self._reply_to(line))
        except OSError:
            pass  # the client disconnected

    def finish(self) -> None:
        self._done.set()
        if self._events is not None:
            self.server.controller.unsubscribe(self._events)
        if self._sender is not None:
            self._sender.join()
        _log.info("client disconnected", extra={"client": self._client})

    def _should_end(self) -> bool:
        return self._done.is_set() or self.server.closing.is_set()

    def _read_line(self) -> bytes | None:
        """Return a line, b"" if it was too long, or None when it is time to end."""
        too_long = False
        while (end := self._received.find(b"\n")) < 0:
            if len(self._received) >= MAX_LINE_BYTES:
                too_long = True
                self._received.clear()  # skip the rest without storing it
            try:
                data = self.request.recv(MAX_LINE_BYTES)
            except TimeoutError:
                data = None
            if data == b"" or self._should_end():
                return None  # an unfinished line is ignored
            self._received += data or b""
        line = bytes(self._received[: end + 1])
        del self._received[: end + 1]
        return b"" if too_long or len(line) > MAX_LINE_BYTES else line

    def _reply_to(self, line: bytes) -> dict[str, Any]:
        try:
            if not line:
                raise ProtocolError(f"message is longer than {MAX_LINE_BYTES} bytes")
            return {"type": "reply", "ok": True, **self._run(decode(line))}
        except EquipmentError as exc:
            return {"type": "reply", "ok": False, "error": str(exc)}

    def _run(self, request: dict[str, Any]) -> dict[str, Any]:
        controller = self.server.controller
        name = request.get("cmd")
        match name:
            case "home":
                return {"cmd": name, "id": controller.submit(Command(CommandType.HOME))}
            case "move":
                move = Command(CommandType.MOVE, read_target(request))
                return {"cmd": name, "id": controller.submit(move)}
            case "recover":
                return {"cmd": name, "id": controller.submit(Command(CommandType.RECOVER))}
            case "abort":
                return {"cmd": name, "stopped": controller.abort()}
            case "pause":
                return {"cmd": name, "paused": controller.pause()}
            case "resume":
                return {"cmd": name, "resumed": controller.resume()}
            case "status":
                return {"cmd": name, "status": status_fields(controller.status())}
            case "inject":
                if self.server.faults is None:
                    raise ProtocolError("fault injection is not enabled")
                fault, count = read_fault(request)
                self.server.faults.inject(fault, count)
                return {"cmd": name, "fault": fault, "count": count}
            case "subscribe":
                self._subscribe(telemetry=request.get("telemetry") is True)
                return {"cmd": name}
            case _:
                raise ProtocolError(
                    "cmd must be home, move, recover, abort, pause, resume, "
                    "status, inject or subscribe"
                )

    def _subscribe(self, *, telemetry: bool) -> None:
        if self._events is not None:
            raise ProtocolError("already subscribed")
        self._events = self.server.controller.subscribe()
        self._sender = threading.Thread(
            target=self._send_events,
            args=(self._events, telemetry),
            name="tcp-events",
            daemon=True,
        )
        self._sender.start()

    def _send_events(self, events: queue.Queue[Event], telemetry: bool) -> None:
        while not self._should_end():
            try:
                event = events.get(timeout=POLL_S)
            except queue.Empty:
                continue
            if event.kind is EventKind.TELEMETRY and not telemetry:
                continue
            try:
                self._send(event_message(event))
            except OSError:
                return

    def _send(self, message: dict[str, Any]) -> None:
        data = memoryview(encode(message))
        with self._send_lock:
            while data:
                if self._should_end():
                    raise ConnectionAbortedError("connection is closing")
                try:
                    data = data[self.request.send(data) :]
                except TimeoutError:
                    pass  # the client is not reading; try again unless closing
