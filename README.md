# Equipment Controller Simulator

A simulation of a semiconductor-style robot/equipment controller, written in Python.
It is pure simulation: no physical hardware is used or required.

**Status:** in progress.

Working now:

- `RobotDriver`: an abstract driver interface
- `SimulatedRobot`: timed straight-line motion, homing, workspace limits and stop
- `StateMachine`: idle, homing, moving, error and recovering, with checked transitions
- `Controller`: a command queue, a worker thread, a telemetry thread, abort and clean shutdown

Not built yet: TCP interface, fault injection and logging.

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
