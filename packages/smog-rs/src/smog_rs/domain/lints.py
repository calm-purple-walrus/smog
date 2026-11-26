"""Lints that are switched off or set to a level."""

from dataclasses import dataclass
from enum import Enum

from smog_rs.domain.attributes import Attribute
from smog_rs.domain.places import Place


class Level(Enum):
    ALLOW = "allow"
    WARN = "warn"
    DENY = "deny"
    FORBID = "forbid"


@dataclass(frozen=True)
class LintLevel:
    """What a manifest sets a lint to."""

    place: Place
    lint: str
    level: Level

    @property
    def is_allow(self) -> bool:
        return self.level is Level.ALLOW


@dataclass(frozen=True)
class Switches:
    """The lint levels the manifests of a workspace set."""

    levels: tuple[LintLevel, ...] = ()


@dataclass(frozen=True, kw_only=True)
class Suppression(Attribute):
    """A parsed lint attribute. The file indexes the same attribute used by the annotated syntax."""

    lints: tuple[str, ...]

    @property
    def place(self) -> Place:
        return self.span.start
