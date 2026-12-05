"""Run with smog policy --head=PATH packages/smog-lean/examples/audit_unwrap_dependencies.py.

Report declarations whose elaborated type, value, or proof directly uses Probe.unwrap.
"""

from collections.abc import Iterator

from smog import Codebase, Warn, policy
from smog_lean import lean


@policy
def audit_unwrap_dependencies(codebase: Codebase) -> Iterator[Warn]:
    dependency = "Probe.unwrap"
    for decl in lean(codebase, bodies=True).declarations:
        if decl.elaborated_type is not None and dependency in decl.elaborated_type.used_constants():
            yield Warn(decl, f"Type depends directly on {dependency}")
        if decl.elaborated_body is not None and dependency in decl.elaborated_body.used_constants():
            yield Warn(decl, f"Body depends directly on {dependency}")
