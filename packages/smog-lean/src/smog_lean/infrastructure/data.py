from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog_lean.adapters.frontend import LeanFrontend
from smog_lean.application.workflows import ReadLean
from smog_lean.domain.lean import Lean

LEAN_FRONTEND = LeanFrontend()


def lean(codebase: Codebase, project_root: str = ".", *, bodies: bool = False) -> Lean:
    """Read a trusted Lake package at a codebase-relative root, using the project's toolchain.

    Declarations include their elaborated types. Pass bodies=True to include available values and proofs.
    Lake runs in the selected codebase's folder, including its own checkout for a Git revision.
    """
    return ReadLean(LEAN_FRONTEND)(codebase, CodebasePath(project_root), bodies=bodies)
