"""End-to-end tests over real TCP connections on a free local port."""

import json
import socket
import subprocess
import sys
import threading

import pytest

from equipment_controller.__main__ import main
from equipment_controller.controller import Controller
from equipment_controller.faults import FaultInjector
from equipment_controller.server import ControllerServer
from equipment_controller.simulated_robot import SimulatedRobot


class Client:
    def __init__(self, address):
        self.socket = socket.create_connection(address, timeout=5)
        self._lines = self.socket.makefile("rb")
        self._events = []

    def read(self):
        line = self._lines.readline()
        assert line, "server disconnected"
        return json.loads(line)

    def request(self, cmd, **fields):
        return self.send_raw(json.dumps({"cmd": cmd, **fields}).encode() + b"\n")

    def send_raw(self, data):
        """Send bytes and return the reply, keeping any events that come first."""
        self.socket.sendall(data)
        while (message := self.read())["type"] == "event":
            self._events.append(message)
        return message

    def wait_for(self, kind, command_id=None):
        while True:
            event = self._events.pop(0) if self._events else self.read()
            if event["kind"] == kind and command_id in (None, event["id"]):
                return event

    def close(self):
        self._lines.close()
        self.socket.close()


@pytest.fixture
def make_server():
    """Start servers with a given robot, and stop them after the test."""
    running = []

    def make(robot, telemetry_period_s=60, faults=None):
        controller = Controller(robot, telemetry_period_s=telemetry_period_s)
        controller.start()
        server = ControllerServer(controller, port=0, faults=faults)
        server.start()
        running.append((server, controller))
        return server

    yield make
    for server, controller in running:
        server.stop()
        controller.shutdown()


@pytest.fixture
def connect():
    clients = []

    def connect(server):
        clients.append(Client(server.address))
        return clients[-1]

    yield connect
    for client in clients:
        client.close()


def fast_robot():
    return SimulatedRobot(sleep=lambda seconds: None)


def slow_robot():
    """Homing takes over a minute, so it is always still running when aborted."""
    return SimulatedRobot(speed_mm_s=1.0)


def test_home_and_move(make_server, connect):
    client = connect(make_server(fast_robot()))
    assert client.request("subscribe")["ok"]

    client.wait_for("completed", client.request("home")["id"])
    done = client.wait_for("completed", client.request("move", x=10, y=20, z=30)["id"])

    assert done["status"]["state"] == "idle"
    status = client.request("status")["status"]
    assert status["position"] == {"x": 10, "y": 20, "z": 30}
    assert status["homed"] is True


def test_one_client_aborts_what_another_started(make_server, connect):
    server = make_server(slow_robot())
    first, second = connect(server), connect(server)
    first.request("subscribe")
    command_id = first.request("home")["id"]
    first.wait_for("started", command_id)

    assert second.request("status")["status"]["state"] == "homing"
    assert second.request("abort")["stopped"] is True

    first.wait_for("aborted", command_id)
    assert second.request("status")["status"]["state"] == "error"
    first.wait_for("completed", first.request("recover")["id"])
    assert second.request("status")["status"]["state"] == "idle"


def test_pause_and_resume_from_another_client(make_server, connect):
    server = make_server(slow_robot())
    first, second = connect(server), connect(server)
    first.request("subscribe")
    command_id = first.request("home")["id"]
    first.wait_for("started", command_id)

    assert second.request("pause")["paused"] is True
    paused = second.request("status")["status"]
    assert paused["state"] == "paused"
    assert second.request("status")["status"]["position"] == paused["position"]
    assert second.request("resume")["resumed"] is True

    first.wait_for("resumed", command_id)
    assert second.request("status")["status"]["state"] == "homing"


@pytest.mark.parametrize(
    "line",
    [
        b"not json\n",
        b"\n",
        b"\xff\xfe\n",
        b"[1, 2]\n",
        b"[" * 4000 + b"\n",
        b"{}\n",
        b'{"cmd": "explode"}\n',
        b'{"cmd": ["home"]}\n',
        b'{"cmd": "move", "x": 1, "y": 2}\n',
        b'{"cmd": "move", "x": "1", "y": 2, "z": 3}\n',
        b'{"cmd": "move", "x": true, "y": 2, "z": 3}\n',
        b'{"cmd": "move", "y": 2, "z": 3, "x": 1' + b"0" * 400 + b"}\n",
        b'{"cmd": "home", "pad": "' + b"x" * 20_000 + b'"}\n',
    ],
)
def test_bad_messages_get_an_error_and_keep_the_connection(make_server, connect, line):
    client = connect(make_server(fast_robot()))

    reply = client.send_raw(line)

    assert reply["ok"] is False
    assert reply["error"]
    assert client.request("status")["ok"]


@pytest.mark.parametrize("x", ["NaN", "Infinity", "-1", "9999"])
def test_unreachable_target_is_rejected(make_server, connect, x):
    client = connect(make_server(fast_robot()))
    client.request("subscribe")
    client.request("home")

    move = client.send_raw(f'{{"cmd": "move", "x": {x}, "y": 0, "z": 0}}\n'.encode())

    assert "outside" in client.wait_for("rejected", move["id"])["message"]


def test_command_cut_off_by_a_disconnect_is_not_run(make_server, connect):
    server = make_server(fast_robot())
    watcher = connect(server)
    watcher.request("subscribe")
    client = connect(server)
    client.socket.sendall(b'{"cmd": "home"}')  # no newline
    client.close()

    # The next id is 1, so the unfinished command was never queued.
    assert watcher.request("home")["id"] == 1


def test_disconnecting_does_not_stop_the_robot(make_server, connect):
    server = make_server(slow_robot())
    client = connect(server)
    client.request("home")
    client.close()

    other = connect(server)
    other.request("subscribe")
    assert other.request("abort")["stopped"] is True


def test_telemetry_is_sent_only_when_requested(make_server, connect):
    server = make_server(fast_robot(), telemetry_period_s=0.01)
    wants, quiet = connect(server), connect(server)
    wants.request("subscribe", telemetry=True)
    quiet.request("subscribe")

    for _ in range(3):
        wants.wait_for("telemetry")
    quiet.socket.sendall(b'{"cmd": "home"}\n')
    messages = [quiet.read() for _ in range(4)]  # one reply and three events

    kinds = [m["kind"] for m in messages if m["type"] == "event"]
    assert kinds == ["accepted", "started", "completed"]


def test_client_injects_a_fault_and_recovers(make_server, connect):
    faults = FaultInjector()
    robot = SimulatedRobot(faults=faults, sleep=lambda seconds: None)
    client = connect(make_server(robot, faults=faults))
    client.request("subscribe")

    assert client.request("inject", fault="collision")["ok"]
    failed = client.wait_for("failed", client.request("home")["id"])
    assert "collision" in failed["message"]
    assert failed["status"]["state"] == "error"

    client.wait_for("completed", client.request("recover")["id"])
    client.wait_for("completed", client.request("home")["id"])


@pytest.mark.parametrize(
    "fields",
    [
        {},
        {"fault": "fire"},
        {"fault": ["drop"]},
        {"fault": "drop", "count": 0},
        {"fault": "drop", "count": 101},
        {"fault": "drop", "count": True},
        {"fault": "drop", "count": "2"},
    ],
)
def test_bad_fault_requests_are_refused(make_server, connect, fields):
    client = connect(make_server(fast_robot(), faults=FaultInjector()))
    assert client.request("inject", **fields)["ok"] is False


def test_faults_cannot_be_injected_unless_enabled(make_server, connect):
    client = connect(make_server(fast_robot()))
    assert "not enabled" in client.request("inject", fault="drop")["error"]


def test_second_subscribe_is_refused(make_server, connect):
    client = connect(make_server(fast_robot()))
    assert client.request("subscribe")["ok"]
    assert client.request("subscribe")["error"] == "already subscribed"


def test_stop_disconnects_clients_and_ends_threads(connect):
    before = set(threading.enumerate())
    with Controller(slow_robot()) as controller:
        server = ControllerServer(controller, port=0)
        server.start()
        clients = [connect(server) for _ in range(3)]
        for client in clients:
            client.request("subscribe", telemetry=True)
        server.stop()

    assert set(threading.enumerate()) <= before
    with pytest.raises((AssertionError, OSError)):
        while True:
            clients[0].read()


def test_port_already_in_use_is_reported(make_server, capsys):
    _, port = make_server(fast_robot()).address

    assert main(["--port", str(port)]) == 1
    assert "cannot listen" in capsys.readouterr().out


@pytest.mark.parametrize("speed", ["0", "-5", "nan"])
def test_impossible_speed_is_refused(speed):
    with pytest.raises(SystemExit) as exc:
        main([f"--speed={speed}"])
    assert exc.value.code == 2


def test_unusable_log_file_is_refused(tmp_path):
    with pytest.raises(SystemExit) as exc:
        main(["--log-file", str(tmp_path / "missing" / "run.log")])
    assert exc.value.code == 2


def test_server_program_accepts_connections(connect):
    process = subprocess.Popen(
        [sys.executable, "-m", "equipment_controller", "--port", "0"],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        host, port = process.stdout.readline().split()[-1].split(":")
        client = Client((host, int(port)))
        assert client.request("status")["status"]["state"] == "idle"
        client.close()
    finally:
        process.kill()
        process.communicate()
