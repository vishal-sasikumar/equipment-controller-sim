"""The controller: a command queue, a worker thread and a telemetry thread.

Any thread may call the public methods. Only the worker thread runs motion, so
the robot never receives two motion commands at once.
"""

import itertools
import logging
import queue
import threading
import time
from dataclasses import dataclass
from typing import Self

from equipment_controller.commands import Command, CommandType, Event, EventKind, Status
from equipment_controller.driver import RobotDriver
from equipment_controller.errors import (
    CommandDroppedError,
    ControllerNotRunningError,
    EquipmentError,
    InvalidTransitionError,
    NotHomedError,
    OutOfRangeError,
    QueueFullError,
)
from equipment_controller.state_machine import State, StateMachine

_log = logging.getLogger(__name__)

LOG_LEVEL = {
    EventKind.RETRYING: logging.WARNING,
    EventKind.REJECTED: logging.WARNING,
    EventKind.ABORTED: logging.WARNING,
    EventKind.CANCELLED: logging.WARNING,
    EventKind.FAILED: logging.ERROR,
}

BUSY_STATE = {
    CommandType.HOME: State.HOMING,
    CommandType.MOVE: State.MOVING,
    CommandType.RECOVER: State.RECOVERING,
}


@dataclass(frozen=True)
class _Job:
    id: int
    generation: int
    command: Command


class Controller:
    """Runs commands on a robot one at a time and publishes events.

    Each job carries the generation number that was current when it was
    submitted. An abort raises the number, so the worker can tell that every
    older job is out of date, even one it took from the queue a moment earlier.
    """

    def __init__(
        self,
        robot: RobotDriver,
        *,
        telemetry_period_s: float = 0.2,
        max_queued: int = 100,
        max_retries: int = 2,
        subscriber_buffer: int = 1000,
    ) -> None:
        self._robot = robot
        self._period = telemetry_period_s
        self._max_queued = max_queued
        self._max_retries = max_retries
        self._subscriber_buffer = subscriber_buffer

        self._jobs: queue.Queue[_Job | None] = queue.Queue()  # None ends the worker
        self._ids = itertools.count(1)
        self._stopping = threading.Event()
        self._worker = threading.Thread(target=self._run_jobs, name="worker", daemon=True)
        self._telemetry = threading.Thread(
            target=self._run_telemetry, name="telemetry", daemon=True
        )

        # The lock guards everything below. It is never held during motion.
        self._lock = threading.Lock()
        self._unpaused = threading.Condition(self._lock)
        self._machine = StateMachine()
        self._paused_from = State.IDLE
        self._generation = 0
        self._active: int | None = None
        self._running = False
        self._subscribers: list[queue.Queue[Event]] = []

    def start(self) -> None:
        """Start both threads. A controller can be started only once."""
        self._worker.start()
        self._telemetry.start()
        with self._lock:
            self._running = True

    def shutdown(self, timeout_s: float = 5.0) -> None:
        """Abort any work, then wait for both threads to finish."""
        with self._lock:
            if not self._running:
                return
            self._running = False
            self._abort_locked()
        self._stopping.set()
        self._jobs.put(None)
        for thread in (self._worker, self._telemetry):
            thread.join(timeout_s)
            if thread.is_alive():
                raise RuntimeError(f"{thread.name} thread did not stop")

    def __enter__(self) -> Self:
        self.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.shutdown()

    def submit(self, command: Command) -> int:
        """Queue a command and return its id. Does not wait for it to run."""
        with self._lock:
            if not self._running:
                raise ControllerNotRunningError("controller is not running")
            if self._jobs.qsize() >= self._max_queued:
                raise QueueFullError(f"{self._max_queued} commands are already waiting")
            job = _Job(next(self._ids), self._generation, command)
            self._publish_locked(EventKind.ACCEPTED, job.id)
            self._jobs.put(job)
            return job.id

    def abort(self) -> bool:
        """Stop the running command and cancel all queued ones.

        Returns True if a command was running.
        """
        with self._lock:
            return self._abort_locked()

    def pause(self) -> bool:
        """Hold the robot where it is. Queued commands wait.

        Returns False if nothing was homing or moving.
        """
        with self._lock:
            state = self._machine.state
            if state not in (State.HOMING, State.MOVING):
                return False
            self._robot.pause()
            self._paused_from = state
            self._machine.transition_to(State.PAUSED)
            self._publish_locked(EventKind.PAUSED, self._active)
            return True

    def resume(self) -> bool:
        """Continue a paused command. Returns False if nothing was paused."""
        with self._lock:
            if self._machine.state is not State.PAUSED:
                return False
            self._robot.resume()
            self._machine.transition_to(self._paused_from)
            self._publish_locked(EventKind.RESUMED, self._active)
            self._unpaused.notify_all()
            return True

    def status(self) -> Status:
        with self._lock:
            return self._status_locked()

    def subscribe(self) -> queue.Queue[Event]:
        """Return a new queue that receives every event from now on.

        If a subscriber falls behind and its queue fills, its oldest events are
        dropped, so a slow reader cannot block the controller.
        """
        events: queue.Queue[Event] = queue.Queue(self._subscriber_buffer)
        with self._lock:
            self._subscribers.append(events)
        return events

    def unsubscribe(self, events: queue.Queue[Event]) -> None:
        with self._lock:
            self._subscribers = [q for q in self._subscribers if q is not events]

    # Worker and telemetry threads

    def _run_jobs(self) -> None:
        while (job := self._jobs.get()) is not None:
            self._execute(job)

    def _run_telemetry(self) -> None:
        while not self._stopping.wait(self._period):
            with self._lock:
                self._publish_locked(EventKind.TELEMETRY)

    def _execute(self, job: _Job) -> None:
        with self._lock:
            if job.generation != self._generation:
                self._publish_locked(EventKind.CANCELLED, job.id)
                return
            try:
                self._machine.transition_to(BUSY_STATE[job.command.type])
            except InvalidTransitionError as exc:
                self._publish_locked(EventKind.REJECTED, job.id, str(exc))
                return
            self._active = job.id
            self._publish_locked(EventKind.STARTED, job.id)

        error = self._run_with_retries(job)
        if error is not None and not isinstance(error, EquipmentError):
            _log.error("unexpected driver error", exc_info=error)

        refused = isinstance(error, (NotHomedError, OutOfRangeError))
        with self._lock:
            if error is None or refused:
                # A pause may arrive just as the command ends. It must still hold
                # back the next one. Waiting here releases the lock.
                self._unpaused.wait_for(
                    lambda: self._machine.state is not State.PAUSED
                    or job.generation != self._generation
                )
            self._active = None
            if job.generation != self._generation:
                # Also covers an abort that arrived just as motion finished.
                self._machine.transition_to(State.ERROR)
                self._publish_locked(EventKind.ABORTED, job.id)
            elif error is None:
                self._machine.transition_to(State.IDLE)
                self._publish_locked(EventKind.COMPLETED, job.id)
            elif refused:
                self._machine.transition_to(State.IDLE)
                self._publish_locked(EventKind.REJECTED, job.id, str(error))
            else:
                self._robot.stop()
                self._generation += 1  # cancel the commands queued behind this one
                self._machine.transition_to(State.ERROR)
                message = f"{type(error).__name__}: {error}"
                self._publish_locked(EventKind.FAILED, job.id, message)

    def _run_with_retries(self, job: _Job) -> Exception | None:
        """Run the command and return the error that ended it, if any.

        Only a dropped command is retried, because the robot has not moved.
        """
        for attempt in itertools.count(1):
            try:
                self._call_driver(job.command)
                return None
            except CommandDroppedError as exc:
                with self._lock:
                    aborted = job.generation != self._generation
                    if aborted or attempt > self._max_retries:
                        return exc
                    message = f"{exc}; retry {attempt} of {self._max_retries}"
                    self._publish_locked(EventKind.RETRYING, job.id, message)
            except Exception as exc:  # noqa: BLE001 - a fault must not kill the worker
                return exc
        raise AssertionError("unreachable")

    def _call_driver(self, command: Command) -> None:
        if command.type is CommandType.HOME:
            self._robot.home()
        elif command.type is CommandType.RECOVER:
            self._robot.reset()
        elif command.target is not None:
            self._robot.move_to(command.target)

    # Helpers. The caller must hold the lock.

    def _abort_locked(self) -> bool:
        self._generation += 1
        self._unpaused.notify_all()
        if self._active is None:
            return False
        self._robot.stop()
        return True

    def _status_locked(self) -> Status:
        return Status(
            state=self._machine.state,
            position=self._robot.position,
            homed=self._robot.is_homed,
            active_command=self._active,
        )

    def _publish_locked(
        self, kind: EventKind, command_id: int | None = None, message: str = ""
    ) -> None:
        event = Event(kind, self._status_locked(), time.time(), command_id, message)
        if kind is not EventKind.TELEMETRY:
            details = {"command_id": command_id, "state": event.status.state}
            if message:
                details["detail"] = message
            level = LOG_LEVEL.get(kind, logging.INFO)
            _log.log(level, "command %s", kind, extra=details)
        for events in self._subscribers:
            while True:
                try:
                    events.put_nowait(event)
                    break
                except queue.Full:
                    try:
                        events.get_nowait()
                    except queue.Empty:
                        pass  # the subscriber made room first
