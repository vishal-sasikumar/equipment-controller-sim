# Equipment Controller Simulator

[![CI](https://github.com/vishal-sasikumar/equipment-controller-sim/actions/workflows/ci.yml/badge.svg)](https://github.com/vishal-sasikumar/equipment-controller-sim/actions/workflows/ci.yml)

A Python controller for a simulated three-axis robot, inspired by the software
that runs semiconductor equipment. It queues commands, runs them on a worker
thread, reports telemetry, accepts clients over TCP and recovers from faults.

The robot is simulated, so everything runs on an ordinary computer.

![Animated gantry robot: it homes, moves, pauses, resumes, stops at an injected collision, then recovers and homes again](docs/robot.gif)

*The simulated robot, drawn from the controller's telemetry by `docs/make_robot_gif.py`.*

## How to run

Requires Python 3.11 or newer.

```bash
git clone https://github.com/vishal-sasikumar/equipment-controller-sim.git
cd equipment-controller-sim
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

Start the simulated equipment in one terminal:

```bash
python -m equipment_controller
```

Control it from a second one, with the virtual environment active:

```bash
python -m equipment_controller.client
```

Type `help` in the client for its commands. An example session:

```text
home
#1 accepted  idle       (50.0, 50.0, 20.0)  not homed
#1 started   homing     (50.0, 50.0, 20.0)  not homed
#1 completed idle       (0.0, 0.0, 0.0)  homed
inject drop
fault armed: drop x1
move 50 50 20
#2 accepted  idle       (0.0, 0.0, 0.0)  homed
#2 started   moving     (0.0, 0.0, 0.0)  homed
#2 retrying  moving     (0.0, 0.0, 0.0)  homed  no reply from robot within 0.5 s; retry 1 of 2
#2 completed idle       (50.0, 50.0, 20.0)  homed
```

The client in use:

![Client session: the simulated robot homes, moves, pauses, resumes, hits an injected collision, then recovers and homes again](docs/demo.gif)

*Replay of a real client session at `--speed 100`, made by `docs/make_demo.py`. The
window frame and colours were added, and the opening help text is left out.*

Server options:

- `--speed 20` slows the robot down, which leaves time to try `abort`
- `--log-file run.log` writes the logs to a file instead of the screen
- `--port 9000` uses another port (give the client the same option)

Two scripts show the inner layers without the network:
`python examples/driver_demo.py` and `python examples/controller_demo.py`.

## Architecture

```mermaid
flowchart TB
    clients["TCP clients"] <-->|"JSON lines"| server["ControllerServer<br/>threads for each client"]
    server -->|"home, move, recover"| commands["Command queue"]
    server -->|"abort, pause and resume<br/>skip the queue"| driver
    commands --> worker["Worker thread"]
    worker --> states["StateMachine"]
    worker --> driver["RobotDriver<br/>abstract interface"]
    driver --> robot["SimulatedRobot"]
    faults["FaultInjector"] --> robot
    worker --> events["Event queue<br/>for each subscriber"]
    telemetry["Telemetry thread"] --> events
    events --> server
```

The controller depends only on the `RobotDriver` interface, so a driver for a
real robot could replace `SimulatedRobot` without changing the controller.

### States

```mermaid
stateDiagram-v2
    [*] --> idle
    idle --> homing: home
    idle --> moving: move
    homing --> idle: finished
    moving --> idle: finished or refused
    homing --> paused: pause
    moving --> paused: pause
    paused --> homing: resume
    paused --> moving: resume
    paused --> error: abort
    homing --> error: fault or abort
    moving --> error: fault or abort
    error --> recovering: recover
    recovering --> idle: reset done
    recovering --> error: fault or abort
```

After a fault or an abort the robot has to be homed again before it can move.

### Design notes

- **An abort cannot miss a command.** Each command carries the generation number
  current when it was submitted, and an abort raises that number. The worker
  cancels any command with an old number, even one it had already taken from the
  queue when the abort arrived.
- **A pause cannot leak into the next command.** If a pause arrives just as a
  motion ends, the worker waits for a resume or an abort before it moves on.
- **A stop stays in force until it is reset.** A stop that arrives just before a
  move begins still prevents that move.
- **Slow readers cannot hold up the robot.** Each subscriber has its own limited
  queue, which drops its oldest events when full. Logs are written by a separate
  thread.
- **Client threads poll for shutdown.** An earlier version ended client
  connections from another thread. That returned at once on Linux but took two
  minutes on Windows, so each thread now checks every 0.1 s whether to end.

## Simulated faults

Type `inject` and a fault in the client, then send `home` or a `move`:

| Fault | What the simulated robot does | How the controller reacts |
| --- | --- | --- |
| `collision` | Halts halfway | Goes to the error state and cancels queued commands |
| `timeout` | Stalls halfway and never arrives | The same, once the time limit has passed |
| `drop` | Never receives the command | Sends it again, up to 2 more times, then goes to the error state |

To leave the error state, send `recover` and then `home`.

## Protocol

Each message is one JSON object on its own line.

| Request | What it does |
| --- | --- |
| `{"cmd": "home"}` | Queue a move to the origin |
| `{"cmd": "move", "x": 100, "y": 100, "z": 50}` | Queue a move, in mm |
| `{"cmd": "recover"}` | Queue a recovery from the error state |
| `{"cmd": "abort"}` | Stop now and cancel queued commands |
| `{"cmd": "pause"}` | Hold the robot where it is |
| `{"cmd": "resume"}` | Continue after a pause |
| `{"cmd": "status"}` | Return the current state and position |
| `{"cmd": "inject", "fault": "drop", "count": 1}` | Make upcoming motions fail |
| `{"cmd": "subscribe", "telemetry": true}` | Send this client events, with or without telemetry |

Every request gets a reply such as `{"type": "reply", "ok": true, "cmd": "home", "id": 1}`.
A reply to a queued command means it was accepted, not finished. Subscribe to see
when it starts and how it ends.

The server has no authentication, so by default it accepts connections only from
the same computer (127.0.0.1, port 8765).

## Logs

The server writes one JSON object per line:

```json
{"time": "2026-12-21T02:56:46.222434+00:00", "level": "ERROR", "logger": "equipment_controller.controller", "thread": "worker", "message": "command failed", "command_id": 2, "state": "error", "detail": "CollisionError: collision at (50.0, 50.0, 25.0)"}
```

## C++ version

`cpp/` contains a C++17 version of the driver interface, the simulated robot and
the state machine, with the same behaviour and its own GoogleTest tests. It does
not include the command queue, the TCP interface or fault injection, which exist
only in Python. The two versions are separate programs.

It needs CMake 3.24 or newer and a C++17 compiler:

```bash
cmake -S cpp -B build
cmake --build build --config Release
ctest --test-dir build -C Release --output-on-failure
```

## Tests

```bash
python -m pytest
python -m ruff check .
```

The unit tests cover each part on its own. The integration tests start the server
and talk to it over real TCP connections. GitHub Actions runs everything on Linux
and Windows with Python 3.11, 3.12 and 3.13, builds and tests the C++ version on
both, and checks it for data races with ThreadSanitizer.

## Limitations

- The robot moves in straight lines at constant speed, without acceleration,
  kinematics or sensors.
- Faults happen only when they are injected.
- It uses its own JSON protocol, not an industry standard such as SECS/GEM.
- The simulated robot is the only driver.
- The C++ version covers only the driver and state machine.
