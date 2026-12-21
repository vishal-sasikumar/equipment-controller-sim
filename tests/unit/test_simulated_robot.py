import threading

import pytest

from equipment_controller.driver import Position, RobotDriver
from equipment_controller.errors import (
    MotionAbortedError,
    NotHomedError,
    OutOfRangeError,
)
from equipment_controller.simulated_robot import HOME, SimulatedRobot


class FakeSleep:
    """Records simulated time instead of waiting, and can act on a given tick."""

    def __init__(self):
        self.elapsed = 0.0
        self.ticks = 0
        self.on_tick = lambda tick: None

    def __call__(self, seconds):
        self.elapsed += seconds
        self.ticks += 1
        self.on_tick(self.ticks)

    def restart(self):
        self.elapsed = 0.0
        self.ticks = 0


@pytest.fixture
def sleep():
    return FakeSleep()


@pytest.fixture
def robot(sleep):
    return SimulatedRobot(speed_mm_s=100.0, tick_s=0.1, sleep=sleep)


@pytest.fixture
def homed(robot, sleep):
    robot.home()
    sleep.restart()
    return robot


def test_driver_interface_cannot_be_instantiated():
    with pytest.raises(TypeError):
        RobotDriver()


def test_homing_goes_to_origin_and_sets_reference(robot):
    assert not robot.is_homed

    robot.home()

    assert robot.position == HOME
    assert robot.is_homed


def test_move_before_homing_is_rejected(robot):
    before = robot.position

    with pytest.raises(NotHomedError):
        robot.move_to(Position(10, 10, 10))

    assert robot.position == before


def test_move_reaches_target_in_expected_time(homed, sleep):
    homed.move_to(Position(30, 40, 0))  # 50 mm at 100 mm/s

    assert homed.position == Position(30, 40, 0)
    assert sleep.elapsed == pytest.approx(0.5)


def test_position_advances_during_move(homed, sleep):
    seen = []
    sleep.on_tick = lambda tick: seen.append(homed.position.x)

    homed.move_to(Position(50, 0, 0))

    assert seen == pytest.approx([0, 10, 20, 30, 40])


def test_move_to_current_position_takes_no_time(homed, sleep):
    homed.move_to(HOME)

    assert homed.position == HOME
    assert sleep.ticks == 0


@pytest.mark.parametrize(
    "target",
    [
        Position(-1, 0, 0),
        Position(301, 0, 0),
        Position(0, 301, 0),
        Position(0, 0, 101),
        Position(float("nan"), 0, 0),
        Position(0, float("inf"), 0),
    ],
)
def test_target_outside_workspace_is_rejected(homed, target):
    with pytest.raises(OutOfRangeError):
        homed.move_to(target)

    assert homed.position == HOME
    assert homed.is_homed


def test_stop_interrupts_move_partway(homed, sleep):
    sleep.on_tick = lambda tick: homed.stop() if tick == 3 else None

    with pytest.raises(MotionAbortedError):
        homed.move_to(Position(100, 0, 0))

    assert homed.position.x == pytest.approx(20)  # only two ticks completed
    assert not homed.is_homed


def test_pause_holds_position_and_resume_reaches_the_target(homed, sleep):
    seen = {}

    def on_tick(tick):
        if tick == 3:
            homed.pause()
        if tick in (4, 8):
            seen[tick] = homed.position.x
        if tick == 8:
            homed.resume()

    sleep.on_tick = on_tick
    homed.move_to(Position(50, 0, 0))  # normally 5 ticks

    assert seen == pytest.approx({4: 20, 8: 20})
    assert homed.position == Position(50, 0, 0)
    assert homed.is_homed
    assert sleep.ticks == 10


def test_stop_ends_a_pause(homed, sleep):
    actions = {2: homed.pause, 5: homed.stop}
    sleep.on_tick = lambda tick: actions.get(tick, lambda: None)()

    with pytest.raises(MotionAbortedError):
        homed.move_to(Position(50, 0, 0))

    homed.reset()
    homed.home()  # the pause does not carry over
    assert homed.is_homed


def test_stop_on_last_tick_of_homing_leaves_robot_unhomed(sleep):
    robot = SimulatedRobot(
        speed_mm_s=100.0, tick_s=0.1, start=Position(50, 0, 0), sleep=sleep
    )
    sleep.on_tick = lambda tick: robot.stop() if tick == 5 else None

    with pytest.raises(MotionAbortedError):
        robot.home()

    assert not robot.is_homed


def test_stopped_robot_needs_reset_then_homing(homed):
    homed.stop()
    with pytest.raises(MotionAbortedError):
        homed.move_to(Position(10, 0, 0))
    with pytest.raises(MotionAbortedError):
        homed.home()

    homed.reset()
    with pytest.raises(NotHomedError):
        homed.move_to(Position(10, 0, 0))

    homed.home()
    homed.move_to(Position(10, 0, 0))
    assert homed.position == Position(10, 0, 0)


def test_stop_from_another_thread():
    moving = threading.Event()
    stopped = threading.Event()

    def sleep(seconds):
        moving.set()
        assert stopped.wait(timeout=5)

    robot = SimulatedRobot(sleep=sleep)
    errors = []

    def run():
        try:
            robot.home()
        except MotionAbortedError as error:
            errors.append(error)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    assert moving.wait(timeout=5)
    robot.stop()
    stopped.set()
    thread.join(timeout=5)

    assert not thread.is_alive()
    assert len(errors) == 1


@pytest.mark.parametrize("kwargs", [{"speed_mm_s": 0}, {"tick_s": -0.1}])
def test_invalid_settings_are_rejected(kwargs):
    with pytest.raises(ValueError):
        SimulatedRobot(**kwargs)
