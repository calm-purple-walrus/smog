"""Collect Python log warnings for one Smog run."""

import logging
from collections.abc import Generator
from contextlib import contextmanager


class _WarningLog(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.NOTSET)
        self.messages: dict[str, None] = {}
        self.progress: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno == logging.WARNING:
            self.messages[record.getMessage()] = None
        elif record.levelno == logging.INFO:
            self.progress.append(record.getMessage())
        else:
            self._fallback(record)

    def _fallback(self, record: logging.LogRecord) -> None:
        # Installing the collector disables logging's lastResort dispatch. Preserve it
        # only when no original handler exists anywhere along this record's route.
        logger: logging.Logger | None = logging.getLogger(record.name)
        while logger is not None:
            if any(handler is not self for handler in logger.handlers):
                return
            logger = logger.parent if logger.propagate else None
        fallback = logging.lastResort
        if fallback is not None and record.levelno >= fallback.level:
            fallback.handle(record)


@contextmanager
def collect_log_warnings() -> Generator[_WarningLog]:
    """Collect distinct warnings in arrival order. Retain INFO progress; other levels keep their usual handlers."""

    def other_levels(record: logging.LogRecord) -> bool:
        return record.levelno not in (logging.INFO, logging.WARNING)

    root = logging.getLogger()
    previous_level = root.level
    root.setLevel(min(previous_level, logging.INFO))
    previous = tuple(root.handlers)
    loggers = tuple(logger for logger in root.manager.loggerDict.values() if isinstance(logger, logging.Logger))
    handlers = set(previous) | {handler for logger in loggers for handler in logger.handlers}
    # A record stops at the first nonpropagating logger, so each reaches exactly one collector.
    collectors = (root, *(logger for logger in loggers if not logger.propagate))
    warnings = _WarningLog()
    for handler in handlers:
        handler.addFilter(other_levels)
    for logger in collectors:
        logger.addHandler(warnings)
    try:
        yield warnings
    finally:
        for logger in collectors:
            logger.removeHandler(warnings)
        for handler in handlers:
            handler.removeFilter(other_levels)
        root.setLevel(previous_level)
        warnings.close()
