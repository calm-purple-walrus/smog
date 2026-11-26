"""The layer rules of the package, checked on its source."""

import ast
from pathlib import Path

import smog_rs

ROOT = Path(smog_rs.__file__).parent
ALLOWED = {
    "domain": {"domain"},
    "ports": {"domain", "ports"},
    "adapters": {"domain", "ports", "adapters"},
    "application": {"domain", "ports", "application"},
    "infrastructure": {"domain", "ports", "adapters", "application", "infrastructure"},
}
"""For each layer, the layers its modules may import, of this package and of the core."""


def module(file: Path) -> str:
    parts = file.relative_to(ROOT.parent).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


MODULES = {module(file): file for file in ROOT.rglob("*.py")}


def imports(file: Path) -> set[str]:
    """Every module that the file imports anywhere, also inside functions and type-checking blocks. An imported
    name is listed too, as it may be a module."""
    named: set[str] = set()
    for node in ast.walk(ast.parse(file.read_text())):
        if isinstance(node, ast.ImportFrom):
            assert not node.level, f"{file} has a relative import"
            named.add(node.module or "")
            named.update(f"{node.module}.{alias.name}" for alias in node.names)
        if isinstance(node, ast.Import):
            named.update(alias.name for alias in node.names)
    return named


USED = {name: imports(file) for name, file in MODULES.items()}
GRAPH = {name: used & MODULES.keys() for name, used in USED.items()}


def layer(name: str) -> str:
    """The layer of a module of this package or of the core. The package itself exports what a smog script uses,
    which is infrastructure."""
    return name.split(".")[1] if "." in name else "infrastructure"


def test_each_layer_imports_only_the_layers_it_may_of_this_package_and_of_the_core() -> None:
    assert {layer(name) for name in MODULES if name != "smog_rs"} <= ALLOWED.keys()
    wrong = [
        (name, used)
        for name, uses in USED.items()
        for used in uses
        if used.split(".")[0] in ("smog", "smog_rs") and layer(used) not in ALLOWED[layer(name)]
    ]
    assert "smog_rs.domain.rust" in MODULES and wrong == []


def test_no_module_imports_itself_through_others() -> None:
    def reaches(start: str, name: str, seen: set[str]) -> bool:
        for used in GRAPH.get(name, ()):
            if used == start or (used not in seen and not seen.add(used) and reaches(start, used, seen)):
                return True
        return False

    assert [name for name in GRAPH if reaches(name, name, set())] == []
