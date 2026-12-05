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
        '"""Read-only Python syntax views. Generated from CPython v3.14.0 by scripts/generate_syntax.py."""',
        "from __future__ import annotations",
        "",
        "from typing import cast",
        "",
        "from smog_py.domain._syntax import LiteralValue, SpannedNode, SyntaxNode",
    ]
    names = ["LiteralValue", "SpannedNode", "SyntaxNode"]

    def emit(raw: str, base: str, fields: str = "") -> None:
        name = name_of(raw)
        if name in names:
            raise ValueError(f"duplicate view name {name}")
        names.append(name)
        lines.extend([f"class {name}({base}, grammar={raw!r}):", "    __slots__ = ()"])
        if fields:
            entries = [entry.split() for entry in fields.split(",")]
            lines.append(f"    __match_args__ = {tuple(field for _, field in entries)!r}")
            for spec, field in entries:
                if field in ("span", "walk", "children"):
                    raise ValueError(f"conflicting field {raw}.{field}")
                annotation = field_type(raw, field, spec)
                lines.extend(
                    [
                        "    @property",
                        f"    def {field}(self) -> {annotation}:",
                        f"        return cast({annotation!r}, self._field({field!r}))",
                    ]
                )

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
    lines.append(f"__all__ = {sorted(names)!r}")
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
