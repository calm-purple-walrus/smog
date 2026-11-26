from collections.abc import Iterator
from pathlib import Path

import tree_sitter_toml
from tree_sitter import Language, Node, Parser

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog.ports import DependencyError
from smog_rs.adapters.cargo_command import workspace
from smog_rs.domain.lints import Level, LintLevel, Switches
from smog_rs.domain.places import Place
from smog_rs.ports import LintLevels

_LANGUAGE = Language(tree_sitter_toml.language())
_ESCAPES = {"b": "\b", "t": "\t", "n": "\n", "f": "\f", "r": "\r", '"': '"', "\\": "\\"}
"""What stands for a backslash and one character in a text of TOML."""


class ManifestError(DependencyError):
    """A manifest could not be read."""


class TreeSitterToml(LintLevels):
    """Reads what the manifests of a workspace set lints to, with tree-sitter and its grammar of TOML.

    The manifests are the one of the workspace and those of its members, as `cargo metadata --no-deps` lists
    them: cargo alone knows which folders `members`, `exclude` and the dependencies by path make members. A
    manifest outside the codebase's folder is left out. The levels are in the order of the manifests' paths, and
    in each manifest as they are written.

    A manifest sets a lint to a level with a text at the keys `lints.<tool>.<lint>`, or at
    `lints.<tool>.<lint>.level`, in a member and below `workspace` alike. Each step may be written as a table, a
    dotted key or an inline table, and each key bare or quoted. A lint of the tool `rust` is named as an
    attribute names it, such as `unsafe_code`, and one of another tool with the tool, such as
    `clippy::unwrap_used`; a `-` in the name is a `_`, as the compiler reads it. The place of a level is where
    its text begins, the opening quote, with the column counted in characters.

    The grammar is that of TOML 1.0: a manifest that uses what TOML 1.1 added, such as an inline table of
    several lines, is an error."""

    def lint_levels(self, codebase: Codebase, manifest_path: CodebasePath) -> Switches:
        found = workspace(codebase, manifest_path)
        manifests = sorted({found.root / "Cargo.toml", *found.members.values()})
        in_codebase = ((manifest, found.in_codebase(manifest)) for manifest in manifests)
        return Switches(
            tuple(level for manifest, file in in_codebase if file is not None for level in _levels(manifest, file))
        )


def _levels(manifest: Path, file: CodebasePath) -> Iterator[LintLevel]:
    try:
        source = manifest.read_bytes()
        source.decode()
    except (OSError, UnicodeDecodeError) as error:
        raise ManifestError(f"the manifest {file} could not be read: {error}") from error
    document = Parser(_LANGUAGE).parse(source).root_node
    if document.has_error:
        raise ManifestError(
            f"the manifest {file} is not TOML as tree-sitter reads it, at line {_unread_line(document)}"
        )
    for keys, value in _values(document, (), file):
        lint = _lint(keys)
        if lint is not None:
            before = source[value.start_byte - value.start_point.column : value.start_byte]
            place = Place(file, value.start_point.row + 1, len(before.decode()) + 1)
            yield LintLevel(place, lint, _level(value, lint, place, file))


def _level(value: Node, lint: str, place: Place, file: CodebasePath) -> Level:
    said = _unquoted(value, file) if value.type == "string" else None
    if said not in [level.value for level in Level]:
        raise ManifestError(f"{place} sets the lint {lint} to {_text(value)}, which is no level")
    return Level(said)


def _unread_line(node: Node) -> int:
    """The line of the first thing below `node` that the grammar could not read."""
    unread = next((child for child in node.children if child.has_error), None)
    return node.start_point.row + 1 if unread is None else _unread_line(unread)


def _values(table: Node, keys: tuple[str, ...], file: CodebasePath) -> Iterator[tuple[tuple[str, ...], Node]]:
    """Each value of a document or of a table that is no table itself, with the keys that lead to it from the
    top of the document. The elements of an array have no keys and are left out."""
    for child in table.named_children:
        if child.type == "table":
            yield from _values(child, _keys(child.named_children[0], file), file)
        elif child.type == "pair":
            # A comment after the value is the pair's too.
            key, value = child.named_children[:2]
            below = keys + _keys(key, file)
            if value.type == "inline_table":
                yield from _values(value, below, file)
            else:
                yield below, value


def _keys(key: Node, file: CodebasePath) -> tuple[str, ...]:
    """The keys of a key, which may be dotted, as they are meant: without quotes."""
    if key.type == "dotted_key":
        return tuple(name for part in key.named_children for name in _keys(part, file))
    return (_unquoted(key, file),)


def _unquoted(written: Node, file: CodebasePath) -> str:
    """What a key or a text says: without its quotes, and with what each escape sequence stands for."""
    if written.type == "bare_key":
        return _text(written)
    quotes = len(_text(written.children[0]))
    start = written.start_byte
    said = ""
    at = start + quotes
    joins_lines = False
    for escape in (*(child for child in written.children if child.type == "escape_sequence"), None):
        upto = written.end_byte - quotes if escape is None else escape.start_byte
        literal = _slice(written, at - start, upto - start)
        if quotes == 3 and at == start + quotes:  # A line break directly after the opening quotes is no text.
            literal = literal.removeprefix("\r").removeprefix("\n")
        said += literal.lstrip() if joins_lines else literal
        if escape is not None:
            code = _text(escape)[1:]
            joins_lines = not code.strip()  # A backslash that ends a line joins it with the text of the next one.
            said += "" if joins_lines else _unescaped(code, escape, file)
            at = escape.end_byte
    return said


def _unescaped(code: str, escape: Node, file: CodebasePath) -> str:
    """What the escape sequence `code`, written without its backslash, stands for."""
    if code in _ESCAPES:
        return _ESCAPES[code]
    try:
        # A surrogate is no character of its own, and TOML takes none.
        return chr(int(code[1:], 16)).encode().decode()
    except ValueError as error:
        line = escape.start_point.row + 1
        raise ManifestError(f"{file}:{line} has \\{code}, which is no character") from error


def _lint(keys: tuple[str, ...]) -> str | None:
    """The lint that a value at `keys` is the level of. None if the value is no level of a lint."""
    match keys[1:] if keys[:1] == ("workspace",) else keys:
        case ("lints", tool, name) | ("lints", tool, name, "level"):
            name = name.replace("-", "_")
            return name if tool == "rust" else f"{tool}::{name}"
        case _:
            return None


def _text(node: Node) -> str:
    return _slice(node, 0, node.end_byte - node.start_byte)


def _slice(node: Node, start: int, end: int) -> str:
    return (node.text or b"")[start:end].decode()
