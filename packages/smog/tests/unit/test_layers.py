"""The layer rules of the package, checked on its source."""

import ast
import inspect
from pathlib import Path

import smog
from smog import ports

ROOT = Path(smog.__file__).parent
ALLOWED = {
    "domain": {"domain"},
    "ports": {"domain", "ports"},
    "adapters": {"domain", "ports", "adapters"},
    "application": {"domain", "ports", "application"},
    "infrastructure": {"domain", "ports", "adapters", "application", "infrastructure"},
}
"""For each layer, the layers its modules may import."""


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


GRAPH = {name: imports(file) & MODULES.keys() for name, file in MODULES.items()}


def layer(name: str) -> str:
    return name.split(".")[1] if "." in name else "infrastructure"


def test_each_layer_imports_only_the_layers_it_may() -> None:
    assert {layer(name) for name in MODULES if name != "smog"} == ALLOWED.keys()
    wrong = [(name, used) for name, uses in GRAPH.items() for used in uses if layer(used) not in ALLOWED[layer(name)]]
    assert wrong == []


def test_no_module_imports_itself_through_others() -> None:
    def reaches(start: str, name: str, seen: set[str]) -> bool:
        for used in GRAPH.get(name, ()):
            if used == start or (used not in seen and not seen.add(used) and reaches(start, used, seen)):
                return True
        return False

    assert [name for name in GRAPH if reaches(name, name, set())] == []


def test_every_port_is_abstract() -> None:
    found = [port for _, port in inspect.getmembers(ports, inspect.isclass) if port.__module__ == ports.__name__]
    interfaces = [port for port in found if not issubclass(port, Exception)]
    assert {port.__name__ for port in interfaces} == {"Repository", "FileAccess", "CodeHost"}
    assert all(inspect.isabstract(port) for port in interfaces)


CLIENTS = {"smog.adapters.git_client", "smog.adapters.file_system_client", "smog.adapters.github_client"}
"""The clients are no adapters: each runs or asks one tool, and the adapters use them."""


def test_no_adapter_imports_another_adapter() -> None:
    adapters = {name: uses for name, uses in GRAPH.items() if layer(name) == "adapters" and name.count(".") == 2}
    wrong = [
        (name, used)
        for name, uses in adapters.items()
        for used in uses
        if layer(used) == "adapters" and used not in CLIENTS
    ]
    assert adapters and wrong == []


def test_only_adapters_implement_ports() -> None:
    interfaces = {"Repository", "FileAccess", "CodeHost"}
    implementers = {
        name
        for name, file in MODULES.items()
        for node in ast.walk(ast.parse(file.read_text()))
        if isinstance(node, ast.ClassDef) and {ast.unparse(base) for base in node.bases} & interfaces
    }
    assert implementers == {"smog.adapters.git", "smog.adapters.file_system", "smog.adapters.github"}
