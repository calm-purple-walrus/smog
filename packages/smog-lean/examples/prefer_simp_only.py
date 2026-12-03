"""Run with smog policy --head=PATH packages/smog-lean/examples/prefer_simp_only.py."""

from collections.abc import Iterator

from smog import Codebase, Warn, policy
from smog_lean import lean
from smog_lean.domain import syntax


@policy
def prefer_simp_only(codebase: Codebase) -> Iterator[Warn]:
    for theorem in lean(codebase).theorems:
        if theorem.written_body is None:
            continue
        for node in theorem.written_body.descendants():
            if isinstance(node, syntax.Simp) and not node.only and node.span is not None:
                yield Warn(theorem, f"Unrestricted simp at {node.span}:{node.span.start.column}")
