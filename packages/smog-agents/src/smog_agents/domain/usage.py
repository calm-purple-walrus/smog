"""How much of its usage a tool has used, and how Smog uses each tool."""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

from smog.domain.errors import DomainError


@dataclass(frozen=True)
class Usage:
    """How much a tool has used of one window of its usage, such as its five-hour or its weekly window."""

    used: float
    """The share used, from 0 to 1."""
    resets_at: datetime | None
    """When the window starts over. None when the tool does not say."""

    def __post_init__(self) -> None:
        if not 0 <= self.used <= 1:
            raise DomainError(f"the share of a usage window used must be from 0 to 1, not {self.used!r}")
        if self.resets_at is not None and self.resets_at.tzinfo is None:
            raise DomainError(f"the reset time {self.resets_at} of a usage window has no time zone")

    def has_reset(self, now: datetime) -> bool:
        """Whether the window has started over by `now`."""
        return self.resets_at is not None and self.resets_at <= now

    def __str__(self) -> str:
        resets = "" if self.resets_at is None else f", which resets at {in_utc(self.resets_at)}"
        return f"{self.used:.0%} of a usage window{resets}"


@dataclass(frozen=True)
class UsageLimit:
    """A usage limit that a tool has reached."""

    resets_at: datetime | None
    """When the tool can answer again. None when the tool did not say: then the limit holds for the rest of the run."""

    def holds(self, now: datetime) -> bool:
        return self.resets_at is None or now < self.resets_at


@dataclass(frozen=True)
class KnownUsage:
    """What a tool has said about its usage."""

    windows: Mapping[str, Usage] = field(default_factory=dict[str, Usage])
    """The windows by name, such as `five_hour`, each as the tool last said."""
    limit: UsageLimit | None = None
    """The usage limit that the tool last reached. None when it reached none."""

    def with_windows(self, windows: Mapping[str, Usage]) -> "KnownUsage":
        """Merge observations without letting late replies lower usage in the same window.

        A later reset identifies a newer window. Without reset identity, retain the
        greater utilization conservatively until the run ends.
        """
        merged = dict(self.windows)
        for name, incoming in windows.items():
            previous = merged.get(name)
            if previous is None:
                merged[name] = incoming
            elif previous.resets_at is not None and incoming.resets_at is not None:
                if (
                    incoming.resets_at > previous.resets_at
                    or incoming.resets_at == previous.resets_at
                    and incoming.used > previous.used
                ):
                    merged[name] = incoming
            else:
                merged[name] = Usage(max(incoming.used, previous.used), None)
        return replace(self, windows=merged)

    def with_limit(self, limit: UsageLimit) -> "KnownUsage":
        if self.limit is not None:
            if self.limit.resets_at is None:
                return self
            if limit.resets_at is not None and limit.resets_at < self.limit.resets_at:
                return self
        return replace(self, limit=limit)

    def limit_at(self, now: datetime) -> UsageLimit | None:
        """The usage limit that the tool reached, if it still holds at `now`. None otherwise."""
        if self.limit is None or not self.limit.holds(now):
            return None
        return self.limit

    def tightest(self, now: datetime) -> Usage | None:
        """Of the windows that have not started over by `now`, the one with the largest share used. None if there is
        none."""
        current = [window for window in self.windows.values() if not window.has_reset(now)]
        return max(current, key=lambda window: window.used, default=None)


@dataclass(frozen=True)
class ToolSettings:
    """How Smog uses one tool."""

    reserve: float = 0.9
    """The share of the tool's tightest usage window at which Smog stops asking the tool's agents and asks the next
    agent instead. The rest stays for the user's own work."""
    seconds_between_starts: float = 6.0
    """The least time between the starts of two sessions of the tool."""

    max_concurrency: int | None = None
    """The most simultaneous questions for this tool. None means unlimited."""

    def __post_init__(self) -> None:
        if self.max_concurrency is not None and (type(self.max_concurrency) is not int or self.max_concurrency < 1):
            raise DomainError("maximum concurrency must be a positive integer or None")
        if not 0 < self.reserve <= 1:
            raise DomainError(f"a reserve must be above 0 and at most 1, not {self.reserve!r}")
        if not 0 <= self.seconds_between_starts < math.inf:
            raise DomainError(
                f"the time between the starts of two sessions must be 0 or more, not {self.seconds_between_starts!r}"
            )

    def start_at(self, last_start: float | None, now: float) -> float:
        """When a session that is asked for at `now` may start, if the one before started at `last_start`. None is
        for the first session. The times are seconds on one clock."""
        if last_start is None:
            return now
        return max(now, last_start + self.seconds_between_starts)


def in_utc(time: datetime) -> str:
    """The time to the minute in UTC, such as `2026-11-28 15:30 UTC`."""
    return f"{time.astimezone(UTC):%Y-%m-%d %H:%M} UTC"
