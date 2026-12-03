from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog_lean.domain.lean import Lean
from smog_lean.ports import LeanCode


class ReadLean:
    def __init__(self, lean_code: LeanCode):
        self._lean_code = lean_code

    def __call__(self, codebase: Codebase, project_root: CodebasePath, *, bodies: bool = False) -> Lean:
        """Share a successful read across policies on this codebase with the same root and body setting."""
        return codebase.data(
            (ReadLean, project_root, bodies), lambda: self._lean_code.code(codebase, project_root, bodies=bodies)
        )
