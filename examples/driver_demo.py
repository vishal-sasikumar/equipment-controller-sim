"""Drive the simulated robot by hand: home, move, abort and recover.

Run from the project folder with: python examples/driver_demo.py
"""

import threading

from equipment_controller.driver import Position
from equipment_controller.errors import MotionAbortedError, NotHomedError
from equipment_controller.simulated_robot import SimulatedRobot
from equipment_controller.state_machine import State, StateMachine


def main() -> None:
    robot = SimulatedRobot()
    machine = StateMachine()

    def show(message: str) -> None:
        p = robot.position
        print(f"[{machine.state:<10}] ({p.x:5.1f}, {p.y:5.1f}, {p.z:5.1f})  {message}")

    show("powered on")
    try:
        robot.move_to(Position(100, 100, 50))
    except NotHomedError as error:
        show(f"move rejected: {error}")

    machine.transition_to(State.HOMING)
    show("homing...")
    robot.home()
    machine.transition_to(State.IDLE)
    show("homed")

    machine.transition_to(State.MOVING)
    show("moving...")
    robot.move_to(Position(100, 100, 50))
    machine.transition_to(State.IDLE)
    show("move complete")

    machine.transition_to(State.MOVING)
    show("moving, with an abort due in 0.5 s...")
    threading.Timer(0.5, robot.stop).start()
    try:
        robot.move_to(Position(300, 300, 100))
    except MotionAbortedError:
        machine.transition_to(State.ERROR)
        show("aborted partway")

    machine.transition_to(State.RECOVERING)
    robot.reset()
    show("recovering...")
    machine.transition_to(State.IDLE)
    show("recovered; the robot must be homed before it can move")


if __name__ == "__main__":
    main()
