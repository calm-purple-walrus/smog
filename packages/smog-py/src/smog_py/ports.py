"""The source reader that the smog-py workflow needs. An adapter implements it."""

from abc import ABC, abstractmethod

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog_py.domain.python import Python


class PythonCode(ABC):
    @abstractmethod
    def code(self, codebase: Codebase, source_roots: tuple[CodebasePath, ...]) -> Python:
        """Read the modules under the given import roots, relative to the codebase.

        Raise `smog.ports.DependencyError` if the source cannot be read or parsed.
        """
