from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog_py.domain.python import Python
from smog_py.ports import PythonCode


class ReadPython:
    def __init__(self, python_code: PythonCode):
        self._python_code = python_code

    def __call__(self, codebase: Codebase, source_roots: tuple[CodebasePath, ...]) -> Python:
        """Keep the first successful read for these source roots on the codebase."""
        return codebase.data((ReadPython, source_roots), lambda: self._python_code.code(codebase, source_roots))
