"""Collect Python log warnings for one Smog run."""

import logging
from collections.abc import Generator
from contextlib import contextmanager


class _WarningLog(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.messages: dict[str, None] = {}

    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno == logging.WARNING:
            self.messages[record.getMessage()] = None


@contextmanager
def collect_log_warnings() -> Generator[_WarningLog]:
    """Collect distinct warnings in arrival order. Other levels keep their usual handlers."""

    def other_levels(record: logging.LogRecord) -> bool:
        return record.levelno != logging.WARNING

    root = logging.getLogger()
    # With no handlers Python normally sends warnings and errors to lastResort.
    # Installing our collector would also silence errors unless the fallback stays active.
    fallback = logging.lastResort if not root.handlers else None
    if fallback is not None:
        root.addHandler(fallback)
    previous = tuple(root.handlers)
    warnings = _WarningLog()
    for handler in previous:
        handler.addFilter(other_levels)
    root.addHandler(warnings)
    try:
        yield warnings
    finally:
        root.removeHandler(warnings)
        for handler in previous:
            handler.removeFilter(other_levels)
        if fallback is not None:
            root.removeHandler(fallback)
        warnings.close()
