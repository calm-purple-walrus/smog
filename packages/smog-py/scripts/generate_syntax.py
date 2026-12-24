"""Generate domain/syntax.py from the pinned CPython grammar.

From the workspace root:
    curl -fsSL https://raw.githubusercontent.com/python/cpython/v3.14.0/Parser/Python.asdl -o /tmp/Python.asdl
    uv run python packages/smog-py/scripts/generate_syntax.py /tmp/Python.asdl
"""

import hashlib
import re
import subprocess
import sys
from pathlib import Path

GRAMMAR_SHA256 = "f9b2ba3948fb7536c6bce7e9213be430069553206554cbb3b099e0422e9acd71"
OUTPUT = Path(__file__).resolve().parents[1] / "src/smog_py/domain/syntax.py"
NAMES = {
    "identifier": "str",
    "string": "str",
    "constant": "LiteralValue",
    "int": "int",
    "Expr": "ExprStmt",
    "mod": "ModuleNode",
    "type_ignore": "TypeIgnoreNode",
    "excepthandler": "ExceptionHandler",
    "boolop": "BooleanOperator",
    "unaryop": "UnaryOperator",
    "cmpop": "ComparisonOperator",
    "withitem": "WithItem",
}


def name_of(name: str) -> str:
    if name in NAMES:
        return NAMES[name]
    return name if name[0].isupper() else name.title().replace("_", "")


def field_type(node: str, field: str, spec: str) -> str:
    # Required keyword-only parameters have a None placeholder in this list.
    if (node, field) == ("arguments", "kw_defaults"):
        spec = "expr?*"
    if (node, field) == ("Interpolation", "str"):
        return "str | None"
    result = name_of(spec.rstrip("?*"))
    if "?" in spec:
        result += " | None"
    if "*" in spec:
        result = f"tuple[{result}, ...]"
    return result


def generate(grammar: str) -> str:
    lines = [
        '"""Python syntax types. Generated from CPython v3.14.0 by scripts/generate_syntax.py."""',
        "from __future__ import annotations",
        "",
        "from dataclasses import dataclass",
        "",
        "from smog_py.domain._syntax import LiteralValue, SpannedNode, SyntaxNode",
    ]
    names: dict[str, str] = {}

    def emit(raw: str, base: str, fields: str = "") -> None:
        name = name_of(raw)
        if name in names.values():
            raise ValueError(f"duplicate type name {name}")
        names[raw] = name
        lines.extend(["@dataclass(frozen=True, slots=True, eq=False, repr=False)", f"class {name}({base}):"])
        if not fields:
            lines.append("    pass")
        for spec, field in (entry.split() for entry in fields.split(",") if fields):
            if field in ("span", "walk", "children"):
                raise ValueError(f"conflicting field {raw}.{field}")
            lines.append(f"    {field}: {field_type(raw, field, spec)}")

    grammar = re.sub(r"--[^\n]*", "", grammar)
    definitions = re.split(r"\b(\w+)\s*=", grammar.split("{", 1)[1].rsplit("}", 1)[0])
    for family, definition in zip(definitions[1::2], definitions[2::2], strict=True):
        variants, _, attributes = definition.partition("attributes")
        base = "SpannedNode" if "col_offset" in attributes else "SyntaxNode"
        if variants.strip().startswith("("):
            emit(family, base, variants.strip()[1:-1])
        else:
            emit(family, base)
            for variant in variants.split("|"):
                node, _, fields = variant.strip().partition("(")
                emit(node, name_of(family), fields.removesuffix(")"))
    entries = ", ".join(f"{raw!r}: {name}" for raw, name in names.items())
    lines.append(f"GRAMMAR: dict[str, type[SyntaxNode]] = {{{entries}}}")
    lines.append('"""The type of each grammar name."""')
    lines.append(f"__all__ = {sorted(['LiteralValue', 'SpannedNode', 'SyntaxNode', *names.values()])!r}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    raw = Path(sys.argv[1]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != GRAMMAR_SHA256:
        raise SystemExit("Expected CPython v3.14.0 Parser/Python.asdl")
    formatted = subprocess.run(
        ["ruff", "format", "--stdin-filename", str(OUTPUT), "-"],
        input=generate(raw.decode()),
        text=True,
        capture_output=True,
        check=True,
    )
    OUTPUT.write_text(formatted.stdout, encoding="utf-8")
