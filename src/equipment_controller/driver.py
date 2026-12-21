"""Hardware abstraction layer: the interface every robot driver implements.

The rest of the controller depends only on ``RobotDriver``, so a driver for a
physical robot could replace the simulated one without changing other code.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class Position:
    """A point in the robot's workspace, in millimetres."""

    x: float
    y: float
    z: float


class RobotDriver(ABC):
    """Interface for a three-axis robot.

    ``home`` and ``move_to`` block until motion ends, and only one of them may
    run at a time. ``pause``, ``resume``, ``stop``, ``position`` and ``is_homed`` must be safe to use
    from another thread while motion is in progress.
    """

    @property
    @abstractmethod
    def position(self) -> Position:
        """Current position."""

    @property
    @abstractmethod
    def is_homed(self) -> bool:
        """Whether the robot has a valid position reference."""

    @abstractmethod
    def home(self) -> None:
        """Move to the origin and establish the position reference.

        Raises MotionAbortedError if the robot is stopped, or one of the faults
        listed under ``move_to``.
        """

    @abstractmethod
    def move_to(self, target: Position) -> None:
        """Move in a straight line to ``target``.

        Raises NotHomedError, OutOfRangeError or MotionAbortedError, or one of
        these faults: MotionTimeoutError, CollisionError or CommandDroppedError.
        After a CommandDroppedError the robot has not moved, so the caller may
        try again.
        """

    @abstractmethod
    def pause(self) -> None:
        """Hold position until ``resume`` or ``stop``. Homing is kept."""

    @abstractmethod
    def resume(self) -> None:
        """Continue the motion that was paused."""

    @abstractmethod
    def stop(self) -> None:
        """Stop motion and refuse new motion until ``reset`` is called.

        The position reference is lost, so the robot must be homed again.
        """

    @abstractmethod
    def reset(self) -> None:
        """Clear a stop or a pause. Does not move or home the robot."""
