"""A simulated robot. It models motion over time and controls no hardware."""

import math
import threading
import time
from collections.abc import Callable

from equipment_controller.driver import Position, RobotDriver
from equipment_controller.errors import (
    MotionAbortedError,
    NotHomedError,
    OutOfRangeError,
)

HOME = Position(0.0, 0.0, 0.0)
DEFAULT_LIMITS = Position(300.0, 300.0, 100.0)
DEFAULT_START = Position(50.0, 50.0, 20.0)


class SimulatedRobot(RobotDriver):
    """Moves in straight lines at constant speed, without modelling acceleration.

    ``sleep`` can be replaced in tests so that motion takes no real time.
    """

    def __init__(
        self,
        *,
        speed_mm_s: float = 200.0,
        tick_s: float = 0.02,
        limits: Position = DEFAULT_LIMITS,
        start: Position = DEFAULT_START,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if speed_mm_s <= 0 or tick_s <= 0:
            raise ValueError("speed_mm_s and tick_s must be positive")
        self._speed = speed_mm_s
        self._tick = tick_s
        self._limits = limits
        self._sleep = sleep
        # The lock guards the three fields below, which other threads may use.
        self._lock = threading.Lock()
        self._position = start
        self._homed = False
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
            self._homed = False
        self._travel(HOME)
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
        self._travel(target)

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            self._homed = False

    def reset(self) -> None:
        with self._lock:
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

    def _travel(self, target: Position) -> None:
        start = self.position
        distance = math.dist(
            (start.x, start.y, start.z),
            (target.x, target.y, target.z),
        )
        duration = distance / self._speed
        ticks = math.ceil(duration / self._tick)

        for i in range(1, ticks + 1):
            self._sleep(duration / ticks)
            done = i / ticks
            with self._lock:
                self._raise_if_stopped()
                if i == ticks:
                    self._position = target  # land exactly, without rounding error
                else:
                    self._position = Position(
                        start.x + (target.x - start.x) * done,
                        start.y + (target.y - start.y) * done,
                        start.z + (target.z - start.z) * done,
                    )
