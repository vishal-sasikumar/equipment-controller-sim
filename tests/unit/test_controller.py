"""Controller tests. They use real threads but wait on events, never on sleeps."""

import queue
import threading
import time

import pytest

from equipment_controller.commands import Command, CommandType, EventKind
from equipment_controller.controller import Controller
from equipment_controller.driver import Position, RobotDriver
from equipment_controller.errors import (
    ControllerNotRunningError,
    MotionAbortedError,
    QueueFullError,
)
from equipment_controller.simulated_robot import SimulatedRobot
from equipment_controller.state_machine import State

HOME = Command(CommandType.HOME)
RECOVER = Command(CommandType.RECOVER)
TARGET = Position(10, 20, 30)
MOVE = Command(CommandType.MOVE, TARGET)


class HeldRobot(RobotDriver):
    """A robot whose moves last until the test releases or stops them."""

    def __init__(self):
        self._position = Position(0, 0, 0)
        self._homed = False
        self._stopped = False
        self.moving = threading.Event()
        self.release = threading.Event()
        self.before_return = lambda: None
        self.calls = []

    position = property(lambda self: self._position)
    is_homed = property(lambda self: self._homed)

    def home(self):
        self._homed = True

    def move_to(self, target):
        self.moving.set()
        assert self.release.wait(timeout=5)
        if self._stopped:
            raise MotionAbortedError("stopped")
        self._position = target
        self.before_return()

    def stop(self):
        self._stopped = True
        self._homed = False
        self.release.set()

    def reset(self):
        self._stopped = False

    def pause(self):
        self.calls.append("pause")

    def resume(self):
        self.calls.append("resume")


def wait_for(events, kind, command_id=None, timeout=5):
    """Return the first matching event, skipping others."""
    deadline = time.monotonic() + timeout
    while True:
        event = events.get(timeout=max(0, deadline - time.monotonic()))
        if event.kind is kind and command_id in (None, event.command_id):
            return event


@pytest.fixture
def robot():
    return HeldRobot()


@pytest.fixture
def controller(robot):
    with Controller(robot, telemetry_period_s=60) as running:
        yield running


@pytest.fixture
def events(controller):
    return controller.subscribe()


def test_home_then_move_with_simulated_robot():
    robot = SimulatedRobot(sleep=lambda seconds: None)
    with Controller(robot, telemetry_period_s=60) as controller:
        events = controller.subscribe()
        home_id = controller.submit(HOME)
        move_id = controller.submit(MOVE)
        wait_for(events, EventKind.COMPLETED, home_id)
        done = wait_for(events, EventKind.COMPLETED, move_id)

    assert done.status.state is State.IDLE
    assert done.status.position == TARGET


def test_command_events_arrive_in_order(controller, events):
    command_id = controller.submit(HOME)

    seen = [events.get(timeout=5) for _ in range(3)]

    assert [e.kind for e in seen] == [
        EventKind.ACCEPTED,
        EventKind.STARTED,
        EventKind.COMPLETED,
    ]
    assert {e.command_id for e in seen} == {command_id}


def test_status_is_available_during_a_move(controller, robot):
    command_id = controller.submit(MOVE)
    assert robot.moving.wait(timeout=5)

    status = controller.status()

    assert status.state is State.MOVING
    assert status.active_command == command_id


def test_abort_stops_running_command_and_cancels_queue(controller, robot, events):
    running = controller.submit(MOVE)
    waiting = controller.submit(HOME)
    assert robot.moving.wait(timeout=5)

    assert controller.abort() is True

    wait_for(events, EventKind.ABORTED, running)
    cancelled = wait_for(events, EventKind.CANCELLED, waiting)
    assert cancelled.status.state is State.ERROR
    assert not cancelled.status.homed


def test_abort_just_as_the_move_finishes_still_wins(controller, robot, events):
    robot.before_return = controller.abort
    robot.release.set()

    command_id = controller.submit(MOVE)

    event = wait_for(events, EventKind.ABORTED, command_id)
    assert event.status.state is State.ERROR


def test_abort_when_idle_does_not_block_later_commands(controller, events):
    assert controller.abort() is False

    wait_for(events, EventKind.COMPLETED, controller.submit(HOME))


def test_pause_and_resume_a_move(controller, robot, events):
    command_id = controller.submit(MOVE)
    assert robot.moving.wait(timeout=5)

    assert controller.pause() is True
    assert controller.pause() is False  # already paused
    assert controller.status().state is State.PAUSED
    assert controller.resume() is True
    assert controller.resume() is False
    assert controller.status().state is State.MOVING
    robot.release.set()

    wait_for(events, EventKind.PAUSED, command_id)
    wait_for(events, EventKind.RESUMED, command_id)
    wait_for(events, EventKind.COMPLETED, command_id)
    assert robot.calls == ["pause", "resume"]


def test_pause_just_as_the_move_finishes_holds_the_next_command(
    controller, robot, events
):
    returned = threading.Event()

    def pause_at_the_end():
        assert controller.pause()
        returned.set()

    robot.before_return = pause_at_the_end
    first = controller.submit(MOVE)
    second = controller.submit(HOME)
    robot.release.set()
    assert returned.wait(timeout=5)

    wait_for(events, EventKind.PAUSED, first)
    with pytest.raises(queue.Empty):
        events.get(timeout=0.1)  # neither finished nor moved on
    controller.resume()

    wait_for(events, EventKind.COMPLETED, first)
    wait_for(events, EventKind.COMPLETED, second)


@pytest.mark.parametrize("motion_finished", [True, False])
def test_abort_while_paused(controller, robot, events, motion_finished):
    if motion_finished:
        robot.before_return = controller.pause
        robot.release.set()
    command_id = controller.submit(MOVE)
    assert robot.moving.wait(timeout=5)
    if not motion_finished:
        controller.pause()
    wait_for(events, EventKind.PAUSED, command_id)

    assert controller.abort() is True

    aborted = wait_for(events, EventKind.ABORTED, command_id)
    assert aborted.status.state is State.ERROR


def test_pause_and_resume_when_idle_do_nothing(controller, robot):
    assert controller.pause() is False
    assert controller.resume() is False
    assert robot.calls == []


def test_shutdown_while_paused(robot):
    with Controller(robot, telemetry_period_s=60) as controller:
        controller.submit(MOVE)
        assert robot.moving.wait(timeout=5)
        assert controller.pause()

    assert controller.status().state is State.ERROR


def test_commands_are_rejected_in_error_until_recovered(controller, robot, events):
    controller.submit(MOVE)
    assert robot.moving.wait(timeout=5)
    controller.abort()
    wait_for(events, EventKind.ABORTED)

    wait_for(events, EventKind.REJECTED, controller.submit(HOME))
    recovered = wait_for(events, EventKind.COMPLETED, controller.submit(RECOVER))
    assert recovered.status.state is State.IDLE
    wait_for(events, EventKind.COMPLETED, controller.submit(HOME))


def test_refused_move_returns_to_idle():
    robot = SimulatedRobot(sleep=lambda seconds: None)
    with Controller(robot, telemetry_period_s=60) as controller:
        events = controller.subscribe()
        event = wait_for(events, EventKind.REJECTED, controller.submit(MOVE))

    assert event.status.state is State.IDLE
    assert "home the robot" in event.message


def test_driver_fault_goes_to_error_and_worker_survives(controller, robot, events):
    def fail():
        raise OSError("link lost")

    robot.before_return = fail
    bad = controller.submit(MOVE)
    waiting = controller.submit(HOME)
    robot.release.set()

    failed = wait_for(events, EventKind.FAILED, bad)
    assert failed.status.state is State.ERROR
    assert failed.message == "OSError: link lost"
    wait_for(events, EventKind.CANCELLED, waiting)
    wait_for(events, EventKind.COMPLETED, controller.submit(RECOVER))


def test_telemetry_continues_during_a_move(robot):
    with Controller(robot, telemetry_period_s=0.01) as controller:
        controller.submit(MOVE)
        assert robot.moving.wait(timeout=5)
        events = controller.subscribe()
        for _ in range(3):
            assert wait_for(events, EventKind.TELEMETRY).status.state is State.MOVING


def test_shutdown_during_a_move_stops_both_threads(robot):
    controller = Controller(robot, telemetry_period_s=0.01)
    controller.start()
    events = controller.subscribe()
    running = controller.submit(MOVE)
    waiting = controller.submit(HOME)
    assert robot.moving.wait(timeout=5)

    controller.shutdown()
    controller.shutdown()  # a second call is harmless

    assert not {"worker", "telemetry"} & {t.name for t in threading.enumerate()}
    wait_for(events, EventKind.ABORTED, running)
    wait_for(events, EventKind.CANCELLED, waiting)


def test_submit_needs_a_running_controller(robot):
    controller = Controller(robot)
    with pytest.raises(ControllerNotRunningError):
        controller.submit(HOME)

    controller.start()
    controller.shutdown()
    with pytest.raises(ControllerNotRunningError):
        controller.submit(HOME)


def test_full_queue_refuses_commands(robot):
    with Controller(robot, max_queued=2) as controller:
        controller.submit(MOVE)
        assert robot.moving.wait(timeout=5)
        controller.submit(HOME)
        controller.submit(HOME)
        with pytest.raises(QueueFullError):
            controller.submit(HOME)


def test_slow_subscriber_loses_oldest_events(robot):
    with Controller(robot, telemetry_period_s=60, subscriber_buffer=2) as controller:
        slow = controller.subscribe()
        fast = controller.subscribe()
        wait_for(fast, EventKind.COMPLETED, controller.submit(HOME))

    assert [slow.get_nowait().kind for _ in range(2)] == [
        EventKind.STARTED,
        EventKind.COMPLETED,
    ]


def test_unsubscribed_queue_receives_nothing(controller, events):
    other = controller.subscribe()
    controller.unsubscribe(other)

    wait_for(events, EventKind.COMPLETED, controller.submit(HOME))

    with pytest.raises(queue.Empty):
        other.get_nowait()


def test_commands_submitted_from_many_threads_all_run(controller, events):
    ids = []

    def submit_some():
        for _ in range(10):
            ids.append(controller.submit(HOME))

    threads = [threading.Thread(target=submit_some) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5)

    done = [wait_for(events, EventKind.COMPLETED).command_id for _ in range(80)]
    assert done == sorted(ids)
    assert len(set(ids)) == 80


@pytest.mark.parametrize(
    ("kind", "target"), [(CommandType.MOVE, None), (CommandType.HOME, TARGET)]
)
def test_malformed_command_is_refused(kind, target):
    with pytest.raises(ValueError):
        Command(kind, target)
