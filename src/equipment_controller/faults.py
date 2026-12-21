"""Deliberate faults for testing how the controller reacts to problems."""

import logging
import threading
from collections import deque
from enum import StrEnum

_log = logging.getLogger(__name__)


class Fault(StrEnum):
    TIMEOUT = "timeout"  # the robot stalls partway and never arrives
    COLLISION = "collision"  # the robot hits something partway
    DROP = "drop"  # the command never reaches the robot


class FaultInjector:
    """Faults waiting to happen. Each one affects a single motion attempt."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending: deque[Fault] = deque()

    def inject(self, fault: Fault, count: int = 1) -> None:
        with self._lock:
            self._pending.extend([fault] * count)
        _log.warning("fault armed", extra={"fault": fault, "count": count})

    def take(self) -> Fault | None:
        """Remove and return the next fault, if there is one."""
        with self._lock:
            return self._pending.popleft() if self._pending else None
