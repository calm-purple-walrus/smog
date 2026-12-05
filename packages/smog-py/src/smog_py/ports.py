"""The source reader that the smog-py workflow needs. An adapter implements it."""

from abc import ABC, abstractmethod

from smog.domain.codebase import Codebase
from smog.domain.files import Files
from smog.domain.paths import CodebasePath
from smog_py.domain.python import Python


class PythonCode(ABC):
    @abstractmethod
    def code(self, codebase: Codebase, files: Files, source_roots: tuple[CodebasePath, ...]) -> Python:
        """Read the inventory's .py files under the codebase-relative directories in `source_roots`.
        Derive each module's name from its path relative to the most specific enclosing root.

        Raise `smog.ports.DependencyError` if the source cannot be read or parsed.
        """
