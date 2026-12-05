"""The Python source reader and its entry point for Smog policies."""

from collections.abc import Sequence

from smog import files
from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog_py.adapters.python_ast import PythonAst
from smog_py.application.workflows import ReadPython
from smog_py.domain.python import Python

PYTHON_AST = PythonAst()


def python(codebase: Codebase, source_roots: Sequence[str] = (".",)) -> Python:
    """Read Python modules and their imports under the given codebase-relative roots.

    The default import root is the codebase folder. Pass "src" for a src layout or a sequence
    such as ("backend/src", "shared/src"). The most specific root determines each module's name.
    """
    roots = (source_roots,) if isinstance(source_roots, str) else source_roots
    paths = tuple(CodebasePath(root) for root in roots)
    return ReadPython(PYTHON_AST)(codebase, files(codebase), paths)
