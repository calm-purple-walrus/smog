"""Run with smog policy --head=PATH packages/smog-lean/examples/long_proofs.py."""

from collections.abc import Iterator

from smog import Codebase, Warn, policy
from smog_lean import lean


@policy
def long_proofs(codebase: Codebase) -> Iterator[Warn]:
    project = lean(codebase)
    for theorem in project.theorems:
        length = project.lines_of(theorem)
        if length is not None and length > 50:
            yield Warn(theorem, f"Proof has {length} lines of code (limit 50)")
