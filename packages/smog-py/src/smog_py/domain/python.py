"""Python modules, their declarations, and their written imports."""

import ast
import re
from bisect import bisect_right
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from functools import cached_property
from importlib.util import resolve_name
from pathlib import PurePosixPath
from typing import cast

from smog.domain import targets
from smog.domain.errors import DomainError
from smog.domain.paths import CodebasePath
from smog.domain.targets import Target
from smog_py.domain import syntax
from smog_py.domain._syntax import Located, view
from smog_py.domain.comments import Comment
from smog_py.domain.functions import FunctionBody, Parameter
from smog_py.domain.lints import Suppression, suppressions
from smog_py.domain.places import Place, Span, Token
from smog_py.domain.testing import Test, tests_in_module
from smog_py.domain.types import TypeParameter


@dataclass(frozen=True)
class ImportedName:
    name: str
    alias: str | None = None


@dataclass(frozen=True)
class Import:
    """One statement, preserving name order. The from clause includes leading dots, e.g. '..tools' or '.'."""

    span: Span
    names: tuple[ImportedName, ...]
    from_module: str | None = None

    def __post_init__(self) -> None:
        if not self.names or self.from_module == "":
            raise DomainError("an import needs names and any from clause must name a module or relative level")


@dataclass(frozen=True, eq=False, repr=False, kw_only=True)
class _Declaration(Target):
    span: Span
    place: Place
    """Where the declared name starts."""
    name: str
    within: CodebasePath | str
    """The path of the module, class or function that declares this name."""
    occurrence: int = 1
    """One-based position among declarations of the same name in the same scope."""
    decorators: tuple[str, ...] = ()
    """Decorator expressions in written order."""
    _parsed_decorators: tuple[tuple[str, syntax.Expr], ...] = field(default=(), repr=False)
    documentation: str = ""
    type_parameters: tuple[TypeParameter, ...] = ()
    items: tuple["Function | Class", ...] = ()
    """Directly nested declarations in source order."""

    def __post_init__(self) -> None:
        if not self.name.isidentifier() or self.occurrence < 1:
            raise DomainError(f"invalid declaration name or occurrence for {self.path}")
        if self.place == self.span.end or not self.span.contains(Span(self.place, self.place)):
            raise DomainError(f"the name of {self.path} must lie inside its declaration")
        _require_declared_in(self.path, self.items)
        for item in self.items:
            if not self.span.contains(item.span):
                raise DomainError(f"{item.path} lies outside the declaration of {self.path}")

    @property
    def path(self) -> str:
        suffix = "" if self.occurrence == 1 else f"#{self.occurrence}"
        return f"{self.within}::{self.name}{suffix}"

    @cached_property
    def decorator_expressions(self) -> tuple[syntax.Expr, ...]:
        """Read-only syntax for the decorators, in the same order as their written text."""
        if self.decorators == tuple(text for text, _ in self._parsed_decorators):
            return tuple(expression for _, expression in self._parsed_decorators)
        # Hand-built or replaced declarations may supply only text, without file locations.
        return tuple(
            cast(syntax.Expr, view(ast.parse(f"({text})", mode="eval").body, None)) for text in self.decorators
        )


@dataclass(frozen=True, eq=False, repr=False, kw_only=True)
class Function(_Declaration):
    """A named function, including a method or a local function."""

    is_async: bool = False
    parameters: tuple[Parameter, ...] = ()
    returns: str | None = None
    """Written return annotation, or None when absent."""
    body: FunctionBody | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.body is not None and not self.span.contains(self.body.span):
            raise DomainError(f"the body of {self.path} lies outside its declaration")

    @property
    def body_span(self) -> Span | None:
        """Body after the leading docstring. Empty for a docstring-only body, None when unavailable."""
        return self.body.span if self.body is not None else None

    @property
    def nesting(self) -> int | None:
        """Maximum statement-block depth in this function's scope, or None when unavailable."""
        return self.body.nesting() if self.body is not None else None

    @property
    def complexity(self) -> int | None:
        """Complexity by the Python counting rule, or None when unavailable."""
        return self.body.complexity() if self.body is not None else None


@dataclass(frozen=True)
class ClassKeyword:
    """A class header keyword. An unpacked **mapping has no name."""

    name: str | None
    value: str


@dataclass(frozen=True, eq=False, repr=False, kw_only=True)
class Class(_Declaration):
    """A class definition, such as src/app.py::Player."""

    bases: tuple[str, ...] = ()
    keywords: tuple[ClassKeyword, ...] = ()

    @property
    def functions(self) -> tuple[Function, ...]:
        """Methods declared directly in the class."""
        return tuple(item for item in self.items if isinstance(item, Function))


def _require_declared_in(path: CodebasePath | str, items: tuple[Function | Class, ...]) -> None:
    occurrences: dict[str, int] = {}
    for item in items:
        if str(item.within) != str(path):
            raise DomainError(f"{path} does not declare {item.path}")
        expected = occurrences.get(item.name, 0) + 1
        if item.occurrence != expected:
            raise DomainError(f"expected occurrence {expected} of {item.name} in {path}")
        occurrences[item.name] = expected


def _declarations(items: tuple[Function | Class, ...]) -> Iterator[Function | Class]:
    for item in items:
        yield item
        yield from _declarations(item.items)


@dataclass(frozen=True, eq=False, repr=False)
class Module(Target):
    """A Python file. Target equality and hashing use only its codebase path."""

    file: CodebasePath
    source_root: CodebasePath = field(default_factory=CodebasePath)
    imports: tuple[Import, ...] = ()
    items: tuple[Function | Class, ...] = ()
    """Module-level declarations in source order."""

    def __post_init__(self) -> None:
        if self.file.suffix != ".py" or self.file == self.source_root or not self.file.is_relative_to(self.source_root):
            raise DomainError(f"expected a Python file beneath {self.source_root}, got {self.file}")

        for statement in self.imports:
            if statement.span.file != self.file:
                raise DomainError(f"import at {statement.span} belongs to a different file than {self.file}")
        _require_declared_in(self.path, self.items)
        for item in self.items:
            if item.span.file != self.file:
                raise DomainError(f"{item.path} is declared outside {self.file}")

    @property
    def functions(self) -> tuple[Function, ...]:
        return tuple(item for item in self.items if isinstance(item, Function))

    @property
    def classes(self) -> tuple[Class, ...]:
        return tuple(item for item in self.items if isinstance(item, Class))

    @property
    def path(self) -> CodebasePath:
        return self.file

    @property
    def name(self) -> str | None:
        """Dotted name under the selected root, when the path consists of Python identifiers."""
        parts = self.file.relative_to(self.source_root).with_suffix("").parts
        if self.file.name == "__init__.py":
            parts = parts[:-1]
        if not parts or not all(part.isidentifier() for part in parts):
            return None
        return ".".join(parts)

    @property
    def package(self) -> str | None:
        """Package used to interpret leading dots, including in a package initializer."""
        name = self.name
        if name is None or self.file.name == "__init__.py":
            return name
        return name.rpartition(".")[0] or None


@dataclass(frozen=True)
class ImportReference:
    """One name in a statement. Matches are local files with the requested dotted name.

    For 'from pkg import item', requested is 'pkg'. Even a unique 'pkg.item' file is only a
    possible submodule because 'item' may be an attribute. A namespace package can have
    submodules without a matching initializer. An invalid relative import has no requested name.
    """

    source: Module
    statement: Import
    imported: ImportedName
    requested: str | None
    matches: tuple[Module, ...]
    possible_submodules: tuple[Module, ...]


def _require_unique_modules(modules: tuple[Module, ...]) -> None:
    if len(set(modules)) != len(modules):
        raise DomainError("each Python file must have a single source root and occur once")


def import_references(modules: Iterable[Module]) -> Iterator[ImportReference]:
    """Index the whole collection before looking up imports. Preserve every match in file path order."""
    ordered = tuple(sorted(modules, key=lambda module: module.path))
    _require_unique_modules(ordered)
    by_name: dict[str, list[Module]] = {}
    for module in ordered:
        name = module.name
        if name is not None:
            by_name.setdefault(name, []).append(module)

    for source in ordered:
        package = source.package
        for statement in source.imports:
            for imported in statement.names:
                written = statement.from_module or imported.name
                try:
                    requested = resolve_name(written, package)
                except ImportError:
                    yield ImportReference(source, statement, imported, None, (), ())
                    continue
                matches = tuple(by_name.get(requested, ()))
                submodules: tuple[Module, ...] = ()
                if statement.from_module is not None and imported.name != "*":
                    submodules = tuple(by_name.get(f"{requested}.{imported.name}", ()))
                yield ImportReference(source, statement, imported, requested, matches, submodules)


@dataclass(frozen=True, kw_only=True)
class File:
    """Decoded Python source and its significant tokens in written order."""

    path: CodebasePath
    text: str
    tokens: tuple[Token, ...] = ()
    comments: tuple[Comment, ...] = ()

    @cached_property
    def suppressions(self) -> tuple[Suppression, ...]:
        """Written lint and type-checker suppressions in comment order."""
        found: list[Suppression] = []
        for comment in self.comments:
            start = comment.span.start
            prefix = self.line_texts[start.line - 1][: start.column - 1]
            before_code = not self.tokens or start.line < self.tokens[0].span.start.line
            found.extend(suppressions(comment, before_code=before_code, standalone=not prefix.strip()))
        return tuple(found)

    def __post_init__(self) -> None:
        previous_end = 0
        for token in self.tokens:
            start, end = self._offset(token.span.start), self._offset(token.span.end)
            if start < previous_end or start == end:
                raise DomainError(f"expected nonempty tokens in source order at {token.span}")
            previous_end = end

    @cached_property
    def _line_starts(self) -> tuple[int, ...]:
        # Python recognizes these three physical line endings. Form feeds stay within a line.
        return (0, *(match.end() for match in re.finditer(r"\r\n?|\n", self.text)))

    @cached_property
    def line_texts(self) -> tuple[str, ...]:
        """Physical lines without their endings. A final newline terminates the last line."""
        starts = self._line_starts
        return tuple(
            self.text[start:end].rstrip("\r\n")
            for start, end in zip(starts, (*starts[1:], len(self.text)), strict=True)
            if start < end
        )

    def _offset(self, place: Place) -> int:
        if place.file != self.path or place.line > len(self._line_starts):
            raise DomainError(f"{place} is outside {self.path}")
        length = len(self.line_texts[place.line - 1]) if place.line <= len(self.line_texts) else 0
        if place.column > length + 1:
            raise DomainError(f"column {place.column} is outside {place}")
        return self._line_starts[place.line - 1] + place.column - 1

    def _ast_place(self, line: int, byte_offset: int) -> Place:
        prefix = self.line_texts[line - 1].encode("utf-8")[:byte_offset]
        return Place(self.path, line, len(prefix.decode("utf-8")) + 1)

    def ast_span(self, node: Located) -> Span:
        """Convert a node parsed from this file from UTF-8 byte offsets to character columns."""
        assert node.end_lineno is not None and node.end_col_offset is not None
        return Span(
            self._ast_place(node.lineno, node.col_offset),
            self._ast_place(node.end_lineno, node.end_col_offset),
        )

    def text_of(self, span: Span) -> str:
        """Exact source between the endpoints, including intervening line endings."""
        return self.text[self._offset(span.start) : self._offset(span.end)]

    def tokens_in(self, span: Span) -> Iterator[Token]:
        """Significant tokens fully contained in the span, in written order."""
        self._offset(span.start)
        self._offset(span.end)
        return (token for token in self.tokens if span.contains(token.span))

    @cached_property
    def blank_lines(self) -> frozenset[int]:
        """Whitespace-only physical lines outside multiline literals."""
        blank = {line for line, text in enumerate(self.line_texts, 1) if not text.strip()}
        for token in self.tokens:
            if token.span.spans_several_lines:
                blank.difference_update(range(token.span.start.line + 1, token.span.end.line))
        return frozenset(blank)

    def code_lines(self, span: Span | None = None, *, excluding: tuple[Span, ...] = ()) -> set[int]:
        """Physical lines touched by tokens in the span. Each exclusion skips fully contained tokens."""
        first = 0
        if span is not None:
            self._offset(span.start)
            self._offset(span.end)
            if span.start == span.end:
                return set()
            first = bisect_right(
                self.tokens,
                (span.start.line, span.start.column),
                key=lambda token: (token.span.end.line, token.span.end.column),
            )

        lines: set[int] = set()
        for index in range(first, len(self.tokens)):
            token = self.tokens[index].span
            start_line = token.start.line
            end = (token.end.line, token.end.column)
            if span is not None:
                limit = (span.end.line, span.end.column)
                if (token.start.line, token.start.column) >= limit:
                    break
                start_line = max(start_line, span.start.line)
                end = min(end, limit)
            if excluding and any(region.contains(token) for region in excluding):
                continue
            end_line, end_column = end
            # A half-open range ending at column one stops on the preceding line.
            lines.update(range(start_line, end_line + (end_column > 1)))
        return lines


@dataclass(frozen=True, kw_only=True)
class Python:
    """The Python modules of one codebase, each with its selected source root."""

    modules: tuple[Module, ...]
    files: tuple[File, ...] = ()

    def __post_init__(self) -> None:
        _require_unique_modules(self.modules)
        if len(self._files) != len(self.files):
            raise DomainError("each Python source file must occur once")

    @cached_property
    def _files(self) -> dict[PurePosixPath, File]:
        return {file.path: file for file in self.files}

    def file(self, path: PurePosixPath) -> File:
        """The Python source file at the given codebase path."""
        found = self._files.get(path)
        if found is None:
            raise DomainError(f"no Python source file at {path}")
        return found

    def comments_in(self, file: targets.File | File) -> tuple[Comment, ...]:
        """Comments in a selected file, in written order."""
        own = self._files.get(file.path)
        return () if own is None else own.comments

    def suppressions_in(self, file: targets.File | File) -> tuple[Suppression, ...]:
        own = self._files.get(file.path)
        return () if own is None else own.suppressions

    @cached_property
    def tests(self) -> tuple[Test, ...]:
        """Static test declarations in module and source order."""
        return tuple(test for module in self.modules for test in tests_in_module(module))

    def tests_in(self, file: targets.File | File) -> tuple[Test, ...]:
        return tuple(test for test in self.tests if test.place.file == file.path)

    @cached_property
    def _tests_by_function(self) -> dict[Function, Test]:
        return {test.function: test for test in self.tests}

    def test_of(self, function: Function) -> Test | None:
        """This revision's test for the matching function target, if discovered."""
        return self._tests_by_function.get(function)

    def lines_of_code(self, source: File | Span) -> int:
        """Count physical code lines, including decorators, signatures and docstrings."""
        if isinstance(source, File):
            return len(self.file(source.path).code_lines())
        return len(self.file(source.file).code_lines(source))

    @cached_property
    def functions(self) -> tuple[Function, ...]:
        """All functions, including methods and local functions, in module and declaration order."""
        return tuple(
            item for module in self.modules for item in _declarations(module.items) if isinstance(item, Function)
        )

    @cached_property
    def _functions_by_path(self) -> dict[str, Function]:
        return {function.path: function for function in self.functions}

    def lines_of(self, function: Function) -> int | None:
        """Code lines in this revision's function body, including nested declarations.

        Exclude the function's own decorators, signature and leading docstring. Return None
        when the function or its body span is unavailable.
        """
        own = self._functions_by_path.get(function.path)
        if own is None or own.body_span is None:
            return None
        return self.lines_of_code(own.body_span)

    @cached_property
    def classes(self) -> tuple[Class, ...]:
        """All classes, including nested and local classes."""
        return tuple(item for module in self.modules for item in _declarations(module.items) if isinstance(item, Class))

    @cached_property
    def _classes_by_path(self) -> dict[str, Class]:
        return {cls.path: cls for cls in self.classes}

    def methods_of(self, cls: Class) -> tuple[Function, ...]:
        """Methods declared directly by this class in this codebase."""
        own = self._classes_by_path.get(cls.path)
        return () if own is None else own.functions

    @cached_property
    def _owners(self) -> dict[Function | Class, Module | Function | Class]:
        return {item: owner for owner in (*self.modules, *self.classes, *self.functions) for item in owner.items}

    def owner_of(self, target: Function | Class) -> Module | Function | Class:
        """The immediate lexical parent in this codebase, matched by target identity."""
        if target not in self._owners:
            raise DomainError(f"no scope of this codebase declares {target}")
        return self._owners[target]

    def module_of(self, target: Function | Class) -> Module:
        """The module containing this declaration, including nested declarations."""
        owner = self.owner_of(target)
        while not isinstance(owner, Module):
            owner = self.owner_of(owner)
        return owner

    @cached_property
    def import_references(self) -> tuple[ImportReference, ...]:
        """All written names, including those with missing or ambiguous local matches."""
        return tuple(import_references(self.modules))
