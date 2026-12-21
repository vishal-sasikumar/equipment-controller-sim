"""Messages passed into and out of the controller."""

from dataclasses import dataclass
from enum import StrEnum

from equipment_controller.driver import Position
from equipment_controller.state_machine import State


class CommandType(StrEnum):
    HOME = "home"
    MOVE = "move"
    RECOVER = "recover"


@dataclass(frozen=True)
class Command:
    """Work for the robot.

    Abort, pause and resume are not here because they must skip the queue.
    """

    type: CommandType
    target: Position | None = None

    def __post_init__(self) -> None:
        if (self.type is CommandType.MOVE) != (self.target is not None):
            raise ValueError("a move needs a target, and other commands take none")


class EventKind(StrEnum):
    ACCEPTED = "accepted"  # added to the queue
    STARTED = "started"
    RETRYING = "retrying"  # the robot never got the command; sending it again
    PAUSED = "paused"
    RESUMED = "resumed"
    COMPLETED = "completed"
    REJECTED = "rejected"  # not allowed right now; the robot did not move
    ABORTED = "aborted"  # interrupted by an abort while running
    CANCELLED = "cancelled"  # removed from the queue before it started
    FAILED = "failed"  # the driver reported a fault
    TELEMETRY = "telemetry"


@dataclass(frozen=True)
class Status:
    """A snapshot of the controller."""

    state: State
    position: Position
    homed: bool
    active_command: int | None


@dataclass(frozen=True)
class Event:
    """Something that happened, with the controller status at that moment."""

    kind: EventKind
    status: Status
    timestamp: float
    command_id: int | None = None
    message: str = ""
