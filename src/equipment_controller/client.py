"""An interactive client: ``python -m equipment_controller.client``."""

import argparse
import json
import socket
import threading
from collections.abc import Sequence
from typing import Any

from equipment_controller.protocol import encode
from equipment_controller.server import DEFAULT_HOST, DEFAULT_PORT

HELP = """Commands:
  home          move to the origin
  move X Y Z    move to a position in mm, for example: move 100 100 50
  status        show the current state and position
  abort         stop now and cancel queued commands
  pause         hold the robot where it is
  resume        continue after a pause
  recover       leave the error state
  inject FAULT [COUNT]
                make upcoming motions fail: collision, timeout or drop
  help          show this list
  quit          close the client (the robot keeps running)"""


def parse_line(line: str) -> dict[str, Any]:
    """Turn a typed command into a request. Raises ValueError if it is malformed."""
    name, *args = line.lower().split()
    if name == "move":
        if len(args) != 3:
            raise ValueError("usage: move X Y Z")
        try:
            x, y, z = (float(arg) for arg in args)
        except ValueError:
            raise ValueError("X, Y and Z must be numbers") from None
        return {"cmd": "move", "x": x, "y": y, "z": z}
    if name == "inject":
        if len(args) not in (1, 2):
            raise ValueError("usage: inject collision|timeout|drop [COUNT]")
        try:
            count = int(args[1]) if len(args) == 2 else 1
        except ValueError:
            raise ValueError("COUNT must be a whole number") from None
        return {"cmd": "inject", "fault": args[0], "count": count}
    if name not in ("home", "status", "abort", "pause", "resume", "recover"):
        raise ValueError(f"unknown command: {name} (type help for a list)")
    if args:
        raise ValueError(f"{name} takes no arguments")
    return {"cmd": name}


def describe(message: dict[str, Any]) -> str | None:
    """Turn a server message into a line to show, or None to show nothing."""
    if message["type"] == "event":
        text = f"#{message['id']} {message['kind']:<10}{_describe(message['status'])}"
        return f"{text}  {message['message']}".rstrip()
    if not message["ok"]:
        return f"error: {message['error']}"
    if message["cmd"] == "status":
        return _describe(message["status"])
    if message["cmd"] == "abort":
        return "abort sent" if message["stopped"] else "nothing was running"
    if message["cmd"] == "pause" and not message["paused"]:
        return "nothing was moving"
    if message["cmd"] == "resume" and not message["resumed"]:
        return "nothing was paused"
    if message["cmd"] == "inject":
        return f"fault armed: {message['fault']} x{message['count']}"
    return None  # the events already report the other commands


def _describe(status: dict[str, Any]) -> str:
    p = status["position"]
    homed = "homed" if status["homed"] else "not homed"
    return f"{status['state']:<11}({p['x']:.1f}, {p['y']:.1f}, {p['z']:.1f})  {homed}"


def _show_messages(connection: socket.socket) -> None:
    try:
        with connection.makefile("rb") as lines:
            for line in lines:
                if text := describe(json.loads(line)):
                    print(text, flush=True)
    except OSError:
        pass
    print("disconnected (press Enter to exit)", flush=True)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Control the simulated equipment.")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args(argv)

    try:
        connection = socket.create_connection((args.host, args.port), timeout=5)
    except (OSError, OverflowError) as exc:
        print(f"cannot connect to {args.host}:{args.port}: {exc}")
        print("Is the server running? Start it with: python -m equipment_controller")
        return 1

    with connection:
        connection.settimeout(None)
        connection.sendall(encode({"cmd": "subscribe"}))
        print(f"connected to {args.host}:{args.port}\n{HELP}", flush=True)
        reader = threading.Thread(target=_show_messages, args=(connection,), daemon=True)
        reader.start()
        try:
            while True:
                line = input().strip()
                if not reader.is_alive() or line.lower() in ("quit", "exit"):
                    break
                if line.lower() == "help":
                    print(HELP)
                elif line:
                    try:
                        connection.sendall(encode(parse_line(line)))
                    except ValueError as exc:
                        print(exc)
        except (EOFError, KeyboardInterrupt, OSError):
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
