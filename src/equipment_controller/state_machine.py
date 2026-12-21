"""Controller states and the transitions allowed between them."""

import threading
from enum import StrEnum

from equipment_controller.errors import InvalidTransitionError


class State(StrEnum):
    IDLE = "idle"
    HOMING = "homing"
    MOVING = "moving"
    PAUSED = "paused"
    ERROR = "error"
    RECOVERING = "recovering"


TRANSITIONS: dict[State, frozenset[State]] = {
    State.IDLE: frozenset({State.HOMING, State.MOVING}),
    State.HOMING: frozenset({State.IDLE, State.PAUSED, State.ERROR}),
    State.MOVING: frozenset({State.IDLE, State.PAUSED, State.ERROR}),
    State.PAUSED: frozenset({State.HOMING, State.MOVING, State.ERROR}),
    State.ERROR: frozenset({State.RECOVERING}),
    State.RECOVERING: frozenset({State.IDLE, State.ERROR}),
}


class StateMachine:
    """Holds the current state and rejects transitions that are not allowed."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state = State.IDLE

    @property
    def state(self) -> State:
        with self._lock:
            return self._state

    def transition_to(self, new: State) -> None:
        """Check and change the state as one atomic step."""
        with self._lock:
            if new not in TRANSITIONS[self._state]:
                raise InvalidTransitionError(f"cannot go from {self._state} to {new}")
            self._state = new
