# Equipment Controller Simulator

A simulation of a semiconductor-style robot/equipment controller, written in Python.
It is pure simulation: no physical hardware is used or required.

**Status:** project skeleton only. No controller features are implemented yet.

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
