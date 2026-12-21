"""The wire format: one JSON object per line, encoded as UTF-8."""

import json
from typing import Any

from equipment_controller.commands import Event, Status
from equipment_controller.driver import Position
from equipment_controller.errors import ProtocolError
from equipment_controller.faults import Fault

MAX_LINE_BYTES = 4096
MAX_FAULTS_PER_REQUEST = 100


def encode(message: dict[str, Any]) -> bytes:
    return json.dumps(message).encode() + b"\n"


def decode(line: bytes) -> dict[str, Any]:
    try:
        message = json.loads(line)
    except (ValueError, RecursionError) as exc:
        raise ProtocolError("message is not valid JSON") from exc
    if not isinstance(message, dict):
        raise ProtocolError("message must be a JSON object")
    return message


def read_target(request: dict[str, Any]) -> Position:
    """Read x, y and z from a move request."""
    values = []
    for axis in ("x", "y", "z"):
        value = request.get(axis)
        # bool is a subclass of int in Python, so it has to be excluded by name.
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ProtocolError(f"move needs a number for {axis}")
        try:
            values.append(float(value))
        except OverflowError as exc:
            raise ProtocolError(f"{axis} is too large") from exc
    return Position(*values)


def read_fault(request: dict[str, Any]) -> tuple[Fault, int]:
    """Read the fault and count from an inject request. The count defaults to 1."""
    try:
        fault = Fault(request.get("fault"))
    except ValueError:
        raise ProtocolError(f"fault must be one of: {', '.join(Fault)}") from None
    count = request.get("count", 1)
    # type() rather than isinstance(), so that true is not read as 1.
    if type(count) is not int or not 1 <= count <= MAX_FAULTS_PER_REQUEST:
        raise ProtocolError(f"count must be from 1 to {MAX_FAULTS_PER_REQUEST}")
    return fault, count


def status_fields(status: Status) -> dict[str, Any]:
    p = status.position
    return {
        "state": status.state,
        "position": {"x": p.x, "y": p.y, "z": p.z},
        "homed": status.homed,
        "active_command": status.active_command,
    }


def event_message(event: Event) -> dict[str, Any]:
    return {
        "type": "event",
        "kind": event.kind,
        "id": event.command_id,
        "message": event.message,
        "timestamp": event.timestamp,
        "status": status_fields(event.status),
    }
