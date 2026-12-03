"""External dependencies of the smog-lean workflows."""

from abc import ABC, abstractmethod

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog_lean.domain.lean import Lean

ROOT = CodebasePath()


class LeanCode(ABC):
    @abstractmethod
    def code(self, codebase: Codebase, project_root: CodebasePath = ROOT, *, bodies: bool = False) -> Lean:
        """Read a Lake root package. Raise smog.ports.DependencyError if the frontend fails."""
