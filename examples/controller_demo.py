"""Queue commands on the threaded controller, abort one, then recover.

Run from the project folder with: python examples/controller_demo.py
"""

import queue
import time

from equipment_controller.commands import Command, CommandType, Event, EventKind
from equipment_controller.controller import Controller
from equipment_controller.driver import Position
from equipment_controller.simulated_robot import SimulatedRobot


def show(event: Event) -> None:
    s = event.status
    where = f"({s.position.x:5.1f}, {s.position.y:5.1f}, {s.position.z:5.1f})"
    command = f"#{event.command_id}" if event.command_id else ""
    print(f"{event.kind:<10} {command:<3} {s.state:<10} {where} {event.message}")


def show_until(events: queue.Queue[Event], kind: EventKind, command_id: int) -> None:
    while True:
        event = events.get(timeout=10)
        show(event)
        if event.kind is kind and event.command_id == command_id:
            return


def main() -> None:
    home = Command(CommandType.HOME)
    with Controller(SimulatedRobot(), telemetry_period_s=0.25) as controller:
        events = controller.subscribe()

        print("--- queue a home and a move ---")
        controller.submit(home)
        move = controller.submit(Command(CommandType.MOVE, Position(100, 100, 50)))
        show_until(events, EventKind.COMPLETED, move)

        print("--- queue two moves, then abort ---")
        controller.submit(Command(CommandType.MOVE, Position(300, 300, 100)))
        waiting = controller.submit(Command(CommandType.MOVE, Position(0, 0, 0)))
        time.sleep(0.6)
        controller.abort()
        show_until(events, EventKind.CANCELLED, waiting)

        print("--- recover and home again ---")
        controller.submit(Command(CommandType.RECOVER))
        show_until(events, EventKind.COMPLETED, controller.submit(home))
    print("--- both threads stopped cleanly ---")


if __name__ == "__main__":
    main()
