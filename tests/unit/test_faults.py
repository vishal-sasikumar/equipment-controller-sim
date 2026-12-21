import pytest

from equipment_controller.commands import Command, CommandType, EventKind
from equipment_controller.controller import Controller
from equipment_controller.driver import Position
from equipment_controller.errors import (
    CollisionError,
    CommandDroppedError,
    MotionAbortedError,
    MotionTimeoutError,
)
from equipment_controller.faults import Fault, FaultInjector
from equipment_controller.simulated_robot import SimulatedRobot
from equipment_controller.state_machine import State

HOME = Command(CommandType.HOME)
RECOVER = Command(CommandType.RECOVER)
FINAL = {
    EventKind.COMPLETED,
    EventKind.REJECTED,
    EventKind.ABORTED,
    EventKind.CANCELLED,
    EventKind.FAILED,
}


@pytest.fixture
def faults():
    return FaultInjector()


@pytest.fixture
def elapsed():
    return []


@pytest.fixture
def robot(faults, elapsed):
    robot = SimulatedRobot(
        speed_mm_s=100.0,
        tick_s=0.1,
        ack_timeout_s=0.5,
        arrival_margin_s=1.0,
        faults=faults,
        sleep=elapsed.append,
    )
    robot.home()
    elapsed.clear()
    return robot


@pytest.fixture
def controller(robot):
    with Controller(robot, telemetry_period_s=60) as running:
        yield running


def run(controller, *commands):
    """Queue commands together and return the events up to the last one's end."""
    events = controller.subscribe()
    ids = [controller.submit(command) for command in commands]
    seen = []
    while not (seen and seen[-1].command_id == ids[-1] and seen[-1].kind in FINAL):
        seen.append(events.get(timeout=5))
    return seen


def test_faults_happen_in_order_and_once(faults):
    faults.inject(Fault.DROP, count=2)
    faults.inject(Fault.COLLISION)

    assert [faults.take() for _ in range(4)] == [
        Fault.DROP,
        Fault.DROP,
        Fault.COLLISION,
        None,
    ]


def test_collision_halts_partway_and_needs_reset(robot, faults):
    faults.inject(Fault.COLLISION)

    with pytest.raises(CollisionError):
        robot.move_to(Position(100, 0, 0))

    assert robot.position.x == pytest.approx(50)
    assert not robot.is_homed
    with pytest.raises(MotionAbortedError):
        robot.home()


def test_timeout_is_reported_after_the_allowed_time(robot, faults, elapsed):
    faults.inject(Fault.TIMEOUT)

    with pytest.raises(MotionTimeoutError):
        robot.move_to(Position(100, 0, 0))  # normally takes 1 s

    assert sum(elapsed) == pytest.approx(2.0)  # 1 s of travel plus the 1 s margin
    assert robot.position.x == pytest.approx(50)
    assert not robot.is_homed


def test_dropped_command_leaves_the_robot_ready(robot, faults, elapsed):
    faults.inject(Fault.DROP)

    with pytest.raises(CommandDroppedError):
        robot.move_to(Position(100, 0, 0))

    assert sum(elapsed) == pytest.approx(0.5)
    assert robot.position == Position(0, 0, 0)
    assert robot.is_homed


def test_stop_works_while_the_robot_is_stalled(faults):
    ticks = []

    def sleep(seconds):
        ticks.append(seconds)
        if len(ticks) == 8:  # travel stops after 5 ticks, so this is mid-stall
            robot.stop()

    robot = SimulatedRobot(
        speed_mm_s=100.0,
        tick_s=0.1,
        start=Position(100, 0, 0),
        faults=faults,
        sleep=sleep,
    )
    faults.inject(Fault.TIMEOUT)

    with pytest.raises(MotionAbortedError):
        robot.home()
    assert len(ticks) == 8


def test_refused_move_does_not_use_up_a_fault(controller, faults):
    faults.inject(Fault.COLLISION)

    run(controller, Command(CommandType.MOVE, Position(9999, 0, 0)))

    assert faults.take() is Fault.COLLISION


@pytest.mark.parametrize("fault", [Fault.COLLISION, Fault.TIMEOUT])
def test_controller_recovers_from_a_fault(controller, faults, fault):
    move = Command(CommandType.MOVE, Position(100, 0, 0))
    faults.inject(fault)

    failed, cancelled = run(controller, move, HOME)[-2:]

    assert failed.kind is EventKind.FAILED
    assert failed.status.state is State.ERROR
    assert cancelled.kind is EventKind.CANCELLED

    done = run(controller, RECOVER, HOME, move)[-1]
    assert done.kind is EventKind.COMPLETED
    assert done.status.position == Position(100, 0, 0)


def test_dropped_command_is_retried(controller, faults):
    faults.inject(Fault.DROP, count=2)

    kinds = [event.kind for event in run(controller, HOME)]

    assert kinds[-4:] == [
        EventKind.STARTED,
        EventKind.RETRYING,
        EventKind.RETRYING,
        EventKind.COMPLETED,
    ]


def test_controller_gives_up_after_the_last_retry(controller, faults):
    faults.inject(Fault.DROP, count=3)

    events = run(controller, HOME)

    assert [e.kind for e in events].count(EventKind.RETRYING) == 2
    assert events[-1].kind is EventKind.FAILED
    assert events[-1].status.state is State.ERROR
    assert faults.take() is None


def test_abort_ends_the_retries(robot, faults):
    with Controller(robot, telemetry_period_s=60) as controller:
        # The abort arrives while the driver is waiting for a reply.
        robot._sleep = lambda seconds: controller.abort()
        faults.inject(Fault.DROP, count=3)

        kinds = [event.kind for event in run(controller, HOME)]

    assert EventKind.RETRYING not in kinds
    assert kinds[-1] is EventKind.ABORTED
