import pytest

from equipment_controller.errors import InvalidTransitionError
from equipment_controller.state_machine import State, StateMachine

# Written out separately from the code, so a wrong edit to its table fails here.
ALLOWED = {
    (State.IDLE, State.HOMING),
    (State.IDLE, State.MOVING),
    (State.HOMING, State.IDLE),
    (State.HOMING, State.ERROR),
    (State.MOVING, State.IDLE),
    (State.MOVING, State.ERROR),
    (State.HOMING, State.PAUSED),
    (State.MOVING, State.PAUSED),
    (State.PAUSED, State.HOMING),
    (State.PAUSED, State.MOVING),
    (State.PAUSED, State.ERROR),
    (State.ERROR, State.RECOVERING),
    (State.RECOVERING, State.IDLE),
    (State.RECOVERING, State.ERROR),
}

PATH_TO = {
    State.IDLE: [],
    State.HOMING: [State.HOMING],
    State.MOVING: [State.MOVING],
    State.PAUSED: [State.MOVING, State.PAUSED],
    State.ERROR: [State.MOVING, State.ERROR],
    State.RECOVERING: [State.MOVING, State.ERROR, State.RECOVERING],
}


def machine_in(state):
    machine = StateMachine()
    for step in PATH_TO[state]:
        machine.transition_to(step)
    return machine


def test_starts_idle():
    assert StateMachine().state is State.IDLE


@pytest.mark.parametrize("old", State)
@pytest.mark.parametrize("new", State)
def test_every_pair_of_states(old, new):
    machine = machine_in(old)

    if (old, new) in ALLOWED:
        machine.transition_to(new)
        assert machine.state is new
    else:
        with pytest.raises(InvalidTransitionError):
            machine.transition_to(new)
        assert machine.state is old
