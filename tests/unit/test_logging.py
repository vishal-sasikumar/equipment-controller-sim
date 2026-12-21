import json
import logging

from equipment_controller.commands import Command, CommandType, EventKind
from equipment_controller.controller import Controller
from equipment_controller.faults import Fault, FaultInjector
from equipment_controller.logging_config import json_logging
from equipment_controller.simulated_robot import SimulatedRobot


def read_log(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_commands_are_logged_as_json(tmp_path):
    path = tmp_path / "log.jsonl"
    faults = FaultInjector()
    robot = SimulatedRobot(faults=faults, sleep=lambda seconds: None)
    with json_logging(str(path)), Controller(robot, telemetry_period_s=0.001) as controller:
        events = controller.subscribe()
        faults.inject(Fault.COLLISION)
        command_id = controller.submit(Command(CommandType.HOME))
        while events.get(timeout=5).kind is not EventKind.FAILED:
            pass

    log = read_log(path)
    assert [entry["message"] for entry in log] == [
        "fault armed",
        "command accepted",
        "command started",
        "command failed",
    ]
    failed = log[-1]
    assert failed["level"] == "ERROR"
    assert failed["thread"] == "worker"
    assert failed["command_id"] == command_id
    assert failed["state"] == "error"
    assert "collision" in failed["detail"]


def test_exceptions_and_odd_values_are_logged(tmp_path):
    path = tmp_path / "log.jsonl"
    logger = logging.getLogger("equipment_controller.test")
    with json_logging(str(path)):
        try:
            raise OSError("link lost")
        except OSError:
            logger.exception("driver %s", "broke", extra={"where": tmp_path})

    (entry,) = read_log(path)
    assert entry["message"] == "driver broke"
    assert "OSError: link lost" in entry["exception"]
    assert entry["where"] == str(tmp_path)


def test_logging_is_restored_afterwards(tmp_path):
    logger = logging.getLogger("equipment_controller")
    before = (list(logger.handlers), logger.level)

    with json_logging(str(tmp_path / "log.jsonl")):
        assert logger.handlers != before[0]

    assert (logger.handlers, logger.level) == before
