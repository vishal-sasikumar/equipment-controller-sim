"""Structured logging: one JSON object per line.

Log calls only put a record on a queue. A separate thread writes it out, so a
slow disk or a paused console window cannot hold up the controller.
"""

import json
import logging
import queue
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from logging.handlers import QueueHandler, QueueListener

LOGGER_NAME = "equipment_controller"

# Attributes every record has. Anything else was passed through ``extra``.
_STANDARD = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "thread": record.threadName,
            "message": record.getMessage(),
        }
        entry |= {k: v for k, v in vars(record).items() if k not in _STANDARD}
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


class _QueueHandler(QueueHandler):
    def prepare(self, record: logging.LogRecord) -> logging.LogRecord:
        # The default flattens tracebacks into the message for other processes.
        return record


@contextmanager
def json_logging(path: str | None = None, level: int = logging.INFO) -> Iterator[None]:
    """Write this package's logs to stderr, or to a file, while the block runs."""
    if path is None:
        output: logging.Handler = logging.StreamHandler()
    else:
        output = logging.FileHandler(path, encoding="utf-8")
    output.setFormatter(JsonFormatter())

    records: queue.SimpleQueue[logging.LogRecord] = queue.SimpleQueue()
    handler = _QueueHandler(records)
    listener = QueueListener(records, output)
    logger = logging.getLogger(LOGGER_NAME)
    old_level = logger.level

    logger.addHandler(handler)
    logger.setLevel(level)
    listener.start()
    try:
        yield
    finally:
        logger.removeHandler(handler)
        logger.setLevel(old_level)
        listener.stop()  # writes whatever is still queued
        output.close()
