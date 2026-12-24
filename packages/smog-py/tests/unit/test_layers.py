"""The layer rules of the package, checked on its source."""

import ast
from pathlib import Path

import smog_py

ROOT = Path(smog_py.__file__).parent
ALLOWED = {
    "domain": {"domain"},
    "ports": {"domain", "ports"},
    "adapters": {"domain", "ports", "adapters"},
    "application": {"domain", "ports", "application"},
    "infrastructure": {"domain", "ports", "adapters", "application", "infrastructure"},
}
"""For each layer, the layers its modules may import, of this package and of the core."""
STANDARD_LIBRARY = {
    "__future__",
    "abc",
    "bisect",
    "collections.abc",
    "dataclasses",
    "enum",
    "functools",
    "importlib.util",
    "pathlib",
    "re",
    "types",
    "typing",
}
"""The standard-library modules that the domain and ports may import. Parsers such as ast stay in adapters."""


def module(file: Path) -> str:
    parts = file.relative_to(ROOT.parent).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


MODULES = {module(file): file for file in ROOT.rglob("*.py")}


def imports(file: Path, *, runtime_only: bool = False) -> set[str]:
    """Include imports inside functions and, for the layer check, type-checking blocks."""
    named: set[str] = set()
    pending: list[ast.AST] = [ast.parse(file.read_text(encoding="utf-8"))]
    while pending:
        node = pending.pop()
        if (
            runtime_only
            and isinstance(node, ast.If)
            and ast.unparse(node.test) in ("TYPE_CHECKING", "typing.TYPE_CHECKING")
        ):
            pending.extend(node.orelse)
            continue
        if isinstance(node, ast.ImportFrom):
            assert not node.level, f"{file} has a relative import"
            named.add(node.module or "")
            # An imported name can itself be a module. Public exports such as smog.files
            # already count as imports of the package root.
            for alias in node.names:
                candidate = f"{node.module}.{alias.name}"
                if candidate in MODULES:
                    named.add(candidate)
        elif isinstance(node, ast.Import):
            named.update(alias.name for alias in node.names)
        pending.extend(ast.iter_child_nodes(node))
    return named


USED = {name: imports(file) for name, file in MODULES.items()}
# Test discovery names the declarations it reads only in annotations, because domain.python imports it.
# Check those imports for layer direction above, and check executable imports for cycles.
GRAPH = {name: imports(file, runtime_only=True) & MODULES.keys() for name, file in MODULES.items()}


def layer(name: str) -> str:
    """The package root exports the policy API and belongs to infrastructure."""
    return name.split(".")[1] if "." in name else "infrastructure"


def test_each_layer_imports_only_the_layers_it_may_of_this_package_and_of_the_core() -> None:
    assert {layer(name) for name in MODULES if name != "smog_py"} <= ALLOWED.keys()
    wrong = [
        (name, used)
        for name, uses in USED.items()
        for used in uses
        if used.split(".")[0] in ("smog", "smog_py") and layer(used) not in ALLOWED[layer(name)]
    ]
    assert "smog_py.domain.python" in MODULES and wrong == []


def test_domain_and_ports_import_only_listed_standard_library_modules() -> None:
    external = [
        (name, used)
        for name, uses in USED.items()
        if layer(name) in ("domain", "ports")
        for used in uses
        if used.split(".")[0] not in ("smog", "smog_py") and used not in STANDARD_LIBRARY
    ]
    assert external == []


def test_no_module_imports_itself_through_others_at_runtime() -> None:
    def reaches(start: str, name: str, seen: set[str]) -> bool:
        for used in GRAPH[name]:
            if used == start:
                return True
            if used not in seen:
                seen.add(used)
                if reaches(start, used, seen):
                    return True
        return False

    assert [name for name in GRAPH if reaches(name, name, set())] == []
