"""A simulated robot. It models motion over time and controls no hardware."""

import math
import threading
import time
from collections.abc import Callable

from equipment_controller.driver import Position, RobotDriver
from equipment_controller.errors import (
    CollisionError,
    CommandDroppedError,
    MotionAbortedError,
    MotionTimeoutError,
    NotHomedError,
    OutOfRangeError,
)
from equipment_controller.faults import Fault, FaultInjector

HOME = Position(0.0, 0.0, 0.0)
DEFAULT_LIMITS = Position(300.0, 300.0, 100.0)
DEFAULT_START = Position(50.0, 50.0, 20.0)


class SimulatedRobot(RobotDriver):
    """Moves in straight lines at constant speed, without modelling acceleration.

    ``sleep`` can be replaced in tests so that motion takes no real time.
    ``faults`` supplies deliberate faults; without it the robot never fails.
    """

    def __init__(
        self,
        *,
        speed_mm_s: float = 200.0,
        tick_s: float = 0.02,
        limits: Position = DEFAULT_LIMITS,
        start: Position = DEFAULT_START,
        ack_timeout_s: float = 0.5,
        arrival_margin_s: float = 1.0,
        faults: FaultInjector | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not (speed_mm_s > 0 and tick_s > 0):  # also refuses NaN
            raise ValueError("speed_mm_s and tick_s must be positive")
        self._speed = speed_mm_s
        self._tick = tick_s
        self._limits = limits
        self._ack_timeout = ack_timeout_s
        self._arrival_margin = arrival_margin_s
        self._faults = faults or FaultInjector()
        self._sleep = sleep
        # The lock guards the four fields below, which other threads may use.
        self._lock = threading.Lock()
        self._position = start
        self._homed = False
        self._paused = False
        self._stopped = False

    @property
    def position(self) -> Position:
        with self._lock:
            return self._position

    @property
    def is_homed(self) -> bool:
        with self._lock:
            return self._homed

    def home(self) -> None:
        with self._lock:
            self._raise_if_stopped()
        fault = self._send_command()
        with self._lock:
            self._homed = False
        self._travel(HOME, fault)
        with self._lock:
            # A stop may arrive after the last tick; it must still win.
            self._raise_if_stopped()
            self._homed = True

    def move_to(self, target: Position) -> None:
        with self._lock:
            self._raise_if_stopped()
            if not self._homed:
                raise NotHomedError("home the robot before moving it")
        self._check_in_range(target)
        self._travel(target, self._send_command())

    def pause(self) -> None:
        with self._lock:
            self._paused = True

    def resume(self) -> None:
        with self._lock:
            self._paused = False

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            self._paused = False
            self._homed = False

    def reset(self) -> None:
        with self._lock:
            self._paused = False
            self._stopped = False

    def _raise_if_stopped(self) -> None:
        """Caller must hold the lock."""
        if self._stopped:
            raise MotionAbortedError("robot is stopped; reset it first")

    def _check_in_range(self, target: Position) -> None:
        for axis in ("x", "y", "z"):
            value = getattr(target, axis)
            limit = getattr(self._limits, axis)
            # Written this way round so that NaN is rejected too.
            if not 0.0 <= value <= limit:
                raise OutOfRangeError(f"{axis}={value} is outside 0 to {limit} mm")

    def _send_command(self) -> Fault | None:
        """Simulate sending a motion command. Returns a fault for the motion."""
        fault = self._faults.take()
        if fault is Fault.DROP:
            self._wait(self._ack_timeout)
            raise CommandDroppedError(f"no reply from robot within {self._ack_timeout} s")
        return fault

    def _wait(self, seconds: float) -> None:
        """Let time pass without moving, but still react to a stop."""
        ticks = math.ceil(seconds / self._tick)
        for _ in range(ticks):
            self._tick_once(seconds / ticks)

    def _tick_once(self, seconds: float, moved_to: Position | None = None) -> None:
        """Let one tick pass, then update the position unless paused or stopped."""
        self._sleep(seconds)
        while True:
            with self._lock:
                self._raise_if_stopped()
                if not self._paused:
                    if moved_to is not None:
                        self._position = moved_to
                    return
            self._sleep(self._tick)

    def _travel(self, target: Position, fault: Fault | None) -> None:
        start = self.position
        distance = math.dist(
            (start.x, start.y, start.z),
            (target.x, target.y, target.z),
        )
        duration = distance / self._speed
        ticks = math.ceil(duration / self._tick)

        # A faulty motion gets only halfway.
        for i in range(1, (ticks // 2 if fault else ticks) + 1):
            done = i / ticks
            point = Position(
                start.x + (target.x - start.x) * done,
                start.y + (target.y - start.y) * done,
                start.z + (target.z - start.z) * done,
            )
            # Land exactly on the target, without rounding error.
            self._tick_once(duration / ticks, target if i == ticks else point)

        if fault is Fault.COLLISION:
            self.stop()
            p = self.position
            raise CollisionError(f"collision at ({p.x:.1f}, {p.y:.1f}, {p.z:.1f})")
        if fault is Fault.TIMEOUT:
            self._wait(duration / 2 + self._arrival_margin)
            self.stop()
            limit = duration + self._arrival_margin
            raise MotionTimeoutError(f"target not reached within {limit:.1f} s")
