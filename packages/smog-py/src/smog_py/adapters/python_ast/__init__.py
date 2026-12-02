"""Read Python declarations and imports using the running interpreter's grammar."""

import ast
import tokenize
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

from smog.domain.codebase import Codebase
from smog.domain.files import Files
from smog.domain.paths import CodebasePath
from smog.ports import DependencyError
from smog_py.adapters.python_ast.reading import Reading
from smog_py.adapters.python_ast.sources import Source
from smog_py.domain.python import File, Module, Python
from smog_py.ports import PythonCode


class PythonAst(PythonCode):
    """Read selected .py files from Smog's inventory. The most specific enclosing import root wins."""

    def __init__(self, files: Callable[[Codebase], Files]):
        self._files = files

    def code(self, codebase: Codebase, source_roots: tuple[CodebasePath, ...]) -> Python:
        roots = sorted(source_roots, key=lambda root: len(root.parts), reverse=True)
        folder = Path(codebase.folder)
        modules: list[Module] = []
        sources: list[File] = []
        for file in self._files(codebase):
            if file.path.suffix != ".py":
                continue
            root = next((root for root in roots if file.path.parent.is_relative_to(root)), None)
            if root is not None:
                module, source = _read_module(folder, file.path, root)
                modules.append(module)
                sources.append(source)
        return Python(modules=tuple(modules), files=tuple(sources))


def _read_module(folder: Path, file: CodebasePath, root: CodebasePath) -> tuple[Module, File]:
    try:
        # Smog's File.text replaces undecodable bytes. Python source can declare its own encoding.
        raw = (folder / file).read_bytes()
        encoding, _ = tokenize.detect_encoding(BytesIO(raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n")).readline)
        source = raw.decode(encoding)
        tree = ast.parse(source, filename=str(file))
        written = Source(file, source)
        return Reading(written).module(tree, root), written.file
    except SyntaxError as error:
        location = f"{file}:{error.lineno}" if error.lineno else str(file)
        if error.offset and error.offset > 0:
            location += f":{error.offset}"
        raise DependencyError(f"{location}: {error.msg}") from error
    except (OSError, ValueError, LookupError, RecursionError, tokenize.TokenError) as error:
        raise DependencyError(f"{file}: {error}") from error
