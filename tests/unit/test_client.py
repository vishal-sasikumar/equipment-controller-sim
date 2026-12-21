import pytest

from equipment_controller.client import describe, parse_line

STATUS = {
    "state": "idle",
    "position": {"x": 1.0, "y": 2.0, "z": 3.0},
    "homed": True,
    "active_command": None,
}


@pytest.mark.parametrize("name", ["home", "status", "abort", "pause", "resume", "recover"])
def test_simple_commands(name):
    assert parse_line(f"  {name.upper()} ") == {"cmd": name}


def test_move_command():
    assert parse_line("move 1 2.5 3") == {"cmd": "move", "x": 1.0, "y": 2.5, "z": 3.0}


def test_inject_command():
    assert parse_line("inject drop") == {"cmd": "inject", "fault": "drop", "count": 1}
    assert parse_line("inject drop 3")["count"] == 3


@pytest.mark.parametrize("line", ["inject", "inject drop x", "inject drop 1 2", "jump", "move", "move 1 2", "move a b c", "home now"])
def test_malformed_commands_are_refused(line):
    with pytest.raises(ValueError):
        parse_line(line)


def test_messages_are_described():
    event = {
        "type": "event",
        "id": 7,
        "kind": "rejected",
        "message": "home first",
        "status": STATUS,
    }
    assert describe(event) == "#7 rejected  idle       (1.0, 2.0, 3.0)  homed  home first"
    assert describe({"type": "reply", "ok": False, "error": "bad"}) == "error: bad"
    assert describe({"type": "reply", "ok": True, "cmd": "home", "id": 7}) is None
