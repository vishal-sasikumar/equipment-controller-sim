"""Runs the server: ``python -m equipment_controller``."""

import argparse
import time
from collections.abc import Sequence

from equipment_controller import __version__
from equipment_controller.controller import Controller
from equipment_controller.server import DEFAULT_HOST, DEFAULT_PORT, ControllerServer
from equipment_controller.simulated_robot import SimulatedRobot


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="equipment_controller",
        description="Simulated equipment controller with a TCP interface (no hardware).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args(argv)

    controller = Controller(SimulatedRobot())
    try:
        server = ControllerServer(controller, args.host, args.port)
    except (OSError, OverflowError) as exc:
        print(f"cannot listen on {args.host}:{args.port}: {exc}")
        return 1

    with controller, server:
        host, port = server.address
        print(f"simulated robot listening on {host}:{port}", flush=True)
        print("press Ctrl+C to stop", flush=True)
        try:
            while True:
                time.sleep(0.5)
        except KeyboardInterrupt:
            print("stopping...", flush=True)
    print("stopped", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
