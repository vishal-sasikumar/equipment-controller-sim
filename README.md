# Equipment Controller Simulator

[![CI](https://github.com/vishal-sasikumar/equipment-controller-sim/actions/workflows/ci.yml/badge.svg)](https://github.com/vishal-sasikumar/equipment-controller-sim/actions/workflows/ci.yml)

A simulation of a semiconductor-style robot/equipment controller, written in Python.
It is pure simulation: no physical hardware is used or required.

**Status:** in progress.

Working now:

- `RobotDriver`: an abstract driver interface
- `SimulatedRobot`: timed straight-line motion, homing, workspace limits and stop
- `StateMachine`: idle, homing, moving, error and recovering, with checked transitions
- `Controller`: a command queue, a worker thread, a telemetry thread, abort and clean shutdown
- `ControllerServer`: a TCP interface for any number of clients, plus an interactive client
- `FaultInjector`: makes the simulated robot collide, stall or drop commands
- Structured logs: one JSON object per line
- Tests and lint checks that run on every push, on Linux and Windows

Still to come: an architecture diagram.

## Setup

Requires Python 3.11 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

## Check the setup

```bash
python -m equipment_controller --version
python -m pytest
python -m ruff check .
```

## Try the simulated robot

```bash
python examples/driver_demo.py       # the robot driver on its own
python examples/controller_demo.py   # the threaded controller
```

## Run the server and client

Start the simulated equipment in one terminal:

```bash
python -m equipment_controller
```

Control it from a second one (with the virtual environment active):

```bash
python -m equipment_controller.client
```

Type `help` in the client for the list of commands.

Server options:

- `--speed 20` slows the robot down, which leaves time to try `abort`
- `--log-file run.log` writes the logs to a file instead of the screen
- `--port 9000` uses another port (give the client the same option)

The server has no authentication, so by default it accepts connections only from
the same computer (127.0.0.1, port 8765).

### Simulated faults

Type `inject` and a fault in the client, then send `home` or a `move`:

| Fault | What the simulated robot does | How the controller reacts |
| --- | --- | --- |
| `collision` | Halts halfway | Goes to the error state and cancels queued commands |
| `timeout` | Stalls halfway and never arrives | The same, once the time limit has passed |
| `drop` | Never receives the command | Sends it again, up to 2 more times, then goes to the error state |

To leave the error state, send `recover` and then `home`.

### Protocol

Each message is one JSON object on its own line.

| Request | What it does |
| --- | --- |
| `{"cmd": "home"}` | Queue a move to the origin |
| `{"cmd": "move", "x": 100, "y": 100, "z": 50}` | Queue a move, in mm |
| `{"cmd": "recover"}` | Queue a recovery from the error state |
| `{"cmd": "abort"}` | Stop now and cancel queued commands |
| `{"cmd": "status"}` | Return the current state and position |
| `{"cmd": "inject", "fault": "drop", "count": 1}` | Make upcoming motions fail |
| `{"cmd": "subscribe", "telemetry": true}` | Send this client events, with or without telemetry |

Every request gets a reply such as `{"type": "reply", "ok": true, "cmd": "home", "id": 1}`.
A reply to a queued command means it was accepted, not finished. Subscribe to see
when it starts and how it ends.
