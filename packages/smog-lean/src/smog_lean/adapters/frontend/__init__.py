"""Read trusted Lean projects using their Lake environment and compiler frontend."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from smog.domain.codebase import Codebase
from smog.domain.errors import DomainError
from smog.domain.paths import CodebasePath
from smog.ports import DependencyError
from smog_lean.adapters.frontend.json_values import array, string
from smog_lean.adapters.frontend.reading import Reading
from smog_lean.domain.lean import File, Lean, Module
from smog_lean.ports import ROOT, LeanCode

_HELPERS = Path(__file__).resolve().parent
# Load Lake before the Lean interpreter starts so Lean lakefiles can execute native Lake functions.
_LAKE_LIBRARY = "libLake_shared." + {"win32": "dll", "darwin": "dylib"}.get(sys.platform, "so")


def _lake(root: Path, *args: str | Path) -> str:
    result = subprocess.run(["lake", *args], check=False, cwd=root, capture_output=True, text=True, encoding="utf-8")
    if result.returncode:
        raise DependencyError(
            f"Lake {args[0]} exited with {result.returncode} in {root}:\n{result.stderr}{result.stdout}".rstrip()
        )
    return result.stdout


class LeanFrontend(LeanCode):
    def code(self, codebase: Codebase, project_root: CodebasePath = ROOT, *, bodies: bool = False) -> Lean:
        folder = Path(codebase.folder).resolve()
        root = folder / project_root
        context = str(root)
        try:
            modules: list[Module] = []
            files: list[File] = []
            with TemporaryDirectory(prefix="smog-lean-") as temp:
                output = Path(temp, "result.json")
                setup = Path(temp, "setup.json")
                _lake(root, "env", "lean", f"--load-dynlib={_LAKE_LIBRARY}", "--run", _HELPERS / "Modules.lean", output)
                inventory = array(json.loads(output.read_bytes()))
                for entry in inventory:
                    raw_name, raw_path = array(entry)
                    name = string(raw_name)
                    source = (root / string(raw_path)).resolve()
                    context = f"{name} in {root}"
                    file = File(path=CodebasePath(source.relative_to(folder)), text=source.read_bytes().decode("utf-8"))
                    setup.write_text(_lake(root, "setup-file", source), encoding="utf-8")
                    _lake(
                        root,
                        "env",
                        "lean",
                        "--run",
                        _HELPERS / "Read.lean",
                        source,
                        setup,
                        output,
                        "true" if bodies else "false",
                    )
                    module, file = Reading(name, file).read(json.loads(output.read_bytes()))
                    modules.append(module)
                    files.append(file)
            return Lean(modules=tuple(modules), files=tuple(files))
        except (OSError, ValueError, TypeError, KeyError, DomainError, RecursionError) as error:
            raise DependencyError(f"cannot read {context}: {error}") from error
