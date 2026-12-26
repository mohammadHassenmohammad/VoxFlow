"""Privacy-aware rotating logger setup."""

from __future__ import annotations

import logging
from collections import deque
from logging.handlers import RotatingFileHandler
from threading import Lock
from typing import Deque, List

from voxflow.core.paths import get_logs_dir

_RECENT_LOGS: Deque[str] = deque(maxlen=250)
_LOG_LOCK = Lock()
_CONFIGURED = False


class _MemoryLogHandler(logging.Handler):
    """Keeps recent log lines in memory for diagnostic UI display."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            with _LOG_LOCK:
                _RECENT_LOGS.append(msg)
        except Exception:
            pass


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    """Configure rotating file logging and console logging once."""
    global _CONFIGURED
    logger = logging.getLogger("voxflow")
    if _CONFIGURED:
        return logger

    logger.setLevel(level)
    logger.propagate = False

    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    try:
        log_file = get_logs_dir() / "voxflow.log"
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=2 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setFormatter(fmt)
        logger.addHandler(file_handler)
    except OSError:
        pass

    mem_handler = _MemoryLogHandler()
    mem_handler.setFormatter(fmt)
    logger.addHandler(mem_handler)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(fmt)
    logger.addHandler(stream_handler)

    _CONFIGURED = True
    return logger


def get_recent_logs(limit: int = 100) -> List[str]:
    """Return the most recent in-memory log entries."""
    with _LOG_LOCK:
        items = list(_RECENT_LOGS)
    return items[-limit:]

