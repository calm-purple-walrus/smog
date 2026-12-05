"""The Lean source of a workspace. Modules hold written declarations in source order."""

from bisect import bisect_right
from dataclasses import dataclass
from enum import Enum
from functools import cached_property
from pathlib import PurePosixPath
from typing import Literal

from smog.domain import targets
from smog.domain.errors import DomainError
from smog.domain.paths import CodebasePath
from smog.domain.targets import Target
from smog_lean.domain.comments import Comment
from smog_lean.domain.expressions import BinderKind as BinderKind  # noqa: PLC0414 -- public for written binders
from smog_lean.domain.expressions import Expr
from smog_lean.domain.lints import LintSetting
from smog_lean.domain.places import Place, Span
from smog_lean.domain.syntax import SyntaxNode


class Visibility(Enum):
    DEFAULT = "default"
    PUBLIC = "public"
    PRIVATE = "private"


@dataclass(frozen=True, kw_only=True)
class Binder:
    """One written binder group, e.g. (x y : Nat). An unnamed instance binder has no names."""

    span: Span
    names: tuple[str, ...]
    kind: BinderKind = BinderKind.EXPLICIT


@dataclass(frozen=True, kw_only=True)
class Attribute:
    name: str
    span: Span


@dataclass(frozen=True, eq=False, repr=False, kw_only=True)
class Declaration(Target):
    """A written declaration. Its module and Lean namespace are independent.

    Type and body spans can be supplied on their own. When a written fragment
    and its corresponding explicit span both carry a location, the locations must agree.
    """

    module: str
    name: str
    """Final Lean name component, including quoting if necessary."""
    within: str = ""
    """Enclosing namespace or qualified name of the declaring type. Empty at the root."""
    span: Span
    name_span: Span | None = None
    """The written name, when present. An anonymous instance can have a compiler-assigned name."""
    type_span: Span | None = None
    body_span: Span | None = None
    written_type: SyntaxNode | None = None
    written_body: SyntaxNode | None = None
    elaborated_type: Expr | None = None
    elaborated_body: Expr | None = None
    """The value or proof when available and requested."""
    binders: tuple[Binder, ...] = ()
    attributes: tuple[Attribute, ...] = ()
    visibility: Visibility = Visibility.DEFAULT
    is_protected: bool = False
    documentation: str = ""

    def __post_init__(self) -> None:
        if not self.module or not self.name:
            raise DomainError("a declaration needs a module and a name")
        if self.span.start == self.span.end:
            raise DomainError(f"{self.path} needs a nonempty source span")

        def fragment_span(label: str, part: Span | None, node: SyntaxNode | None) -> Span | None:
            if node is None or node.span is None:
                return part
            if part is not None and part != node.span:
                raise DomainError(f"{self.path}: {label}_span differs from written_{label}.span")
            return node.span

        for part in (
            self.name_span,
            fragment_span("type", self.type_span, self.written_type),
            fragment_span("body", self.body_span, self.written_body),
            *(binder.span for binder in self.binders),
            *(attribute.span for attribute in self.attributes),
        ):
            if part is not None and (part.start == part.end or not self.span.contains(part)):
                raise DomainError(f"expected a nonempty span inside {self.path}, got {part}")
        for child in self.members:
            if child.module != self.module or child.within != self.qualified_name or not self.span.contains(child.span):
                raise DomainError(f"{child.path} does not belong to {self.path}")

    @property
    def place(self) -> Place:
        return (self.name_span or self.span).start

    @property
    def qualified_name(self) -> str:
        return f"{self.within}.{self.name}" if self.within else self.name

    @property
    def path(self) -> str:
        return f"{self.module}::{self.qualified_name}"

    @property
    def members(self) -> tuple["Constructor | Field", ...]:
        return ()


@dataclass(frozen=True, eq=False, repr=False, kw_only=True)
class Definition(Declaration):
    """A written def, abbrev or opaque declaration."""

    keyword: Literal["def", "abbrev", "opaque"] = "def"


@dataclass(frozen=True, eq=False, repr=False, kw_only=True)
class Theorem(Declaration):
    """A named proposition and its proof."""


@dataclass(frozen=True, eq=False, repr=False, kw_only=True)
class Axiom(Declaration):
    """An assumed constant."""


@dataclass(frozen=True, eq=False, repr=False, kw_only=True)
class Instance(Declaration):
    """A written instance declaration."""


@dataclass(frozen=True, eq=False, repr=False, kw_only=True)
class Constructor(Declaration):
    """An inductive constructor. The elaborated field count excludes parameters."""

    field_count: int | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.field_count is not None and self.field_count < 0:
            raise DomainError(f"negative field count for {self.path}")


@dataclass(frozen=True, eq=False, repr=False, kw_only=True)
class Inductive(Declaration):
    """A written inductive. Elaborated facts are optional."""

    constructors: tuple[Constructor, ...] = ()
    parameter_count: int | None = None
    index_count: int | None = None
    is_recursive: bool | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        if any(n is not None and n < 0 for n in (self.parameter_count, self.index_count)):
            raise DomainError(f"negative parameter or index count for {self.path}")

    @property
    def members(self) -> tuple[Constructor, ...]:
        return self.constructors


@dataclass(frozen=True, eq=False, repr=False, kw_only=True)
class Field(Declaration):
    """A field written in a structure or class."""


@dataclass(frozen=True, eq=False, repr=False, kw_only=True)
class Structure(Declaration):
    fields: tuple[Field, ...] = ()

    @property
    def members(self) -> tuple[Field, ...]:
        return self.fields


@dataclass(frozen=True, eq=False, repr=False, kw_only=True)
class Class(Declaration):
    fields: tuple[Field, ...] = ()

    @property
    def members(self) -> tuple[Field, ...]:
        return self.fields


type Item = Definition | Theorem | Axiom | Instance | Inductive | Structure | Class


class TestKind(Enum):
    GUARD = "#guard"
    GUARD_MSGS = "#guard_msgs"


@dataclass(frozen=True, kw_only=True)
class Test:
    """A written assertion command. Its place points to the keyword. Its span covers the whole
    command, including an attached expected-message doc comment and the command under test."""

    module: str
    kind: TestKind
    place: Place
    span: Span


@dataclass(frozen=True, kw_only=True)
class Reference:
    """A written identifier use that Lean resolved to a global declaration."""

    span: Span
    target: str
    """Qualified declaration name, as in Declaration.qualified_name."""
    module: str
    """Defining module of the target, including modules outside the project."""


@dataclass(frozen=True, kw_only=True)
class Import:
    """A written import, with Lean's module name and the span of the whole clause.

    The flags record which modifier keywords appear in the source.
    """

    module: str
    span: Span
    is_public: bool = False
    is_meta: bool = False
    import_all: bool = False


@dataclass(frozen=True, eq=False, repr=False, kw_only=True)
class Module(Target):
    name: str
    file: CodebasePath
    items: tuple[Item, ...] = ()
    """Written declarations. Generated recursors, projections and other auxiliary constants are omitted."""
    header: SyntaxNode | None = None
    """The parsed module header, including its imports, when syntax was supplied."""
    commands: tuple[SyntaxNode, ...] = ()
    """Parsed commands in source order, up to the end of elaboration."""
    imports: tuple[Import, ...] = ()
    """Direct imports as written in the header, in source order, including repeated imports."""
    references: tuple[Reference, ...] = ()
    """Global identifier uses reported by Lean, in source order, including those in written proofs.

    Available on a default read. A name supplied only by proof automation has no written occurrence.
    """
    tests: tuple[Test, ...] = ()
    """Written assertion commands in source order. A nested assertion has its own entry."""
    lint_settings: tuple[LintSetting, ...] = ()
    """Explicit boolean linter option settings in source order, including re-enables."""

    def lint_settings_at(self, place: Place) -> tuple[LintSetting, ...]:
        """Innermost or latest written setting per exact option name at this position.

        For a declaration, pass its place. Defaults, Lake options and linter-set membership
        are outside this source query.
        """
        active: dict[str, LintSetting] = {}
        position = (place.line, place.column)
        for setting in self.lint_settings:
            start, end = setting.scope.start, setting.scope.end
            if start.file == place.file and (start.line, start.column) <= position < (end.line, end.column):
                active[setting.option] = setting
        return tuple(active.values())

    def __post_init__(self) -> None:
        if not self.name or self.file.suffix != ".lean":
            raise DomainError(f"expected a named Lean module at {self.file}")
        seen: set[str] = set()
        for item in self.declarations:
            if item.module != self.name or item.span.file != self.file:
                raise DomainError(f"{item.path} is declared outside {self.name}")
            if item.qualified_name in seen:
                raise DomainError(f"duplicate declaration {item.path}")
            seen.add(item.qualified_name)

    @property
    def path(self) -> str:
        return self.name

    @cached_property
    def declarations(self) -> tuple[Declaration, ...]:
        """Each item followed by its constructors or fields."""
        return tuple(d for item in self.items for d in (item, *item.members))


@dataclass(frozen=True, kw_only=True)
class File:
    path: CodebasePath
    text: str
    comments: tuple[Comment, ...] = ()
    """Comments in the portion of the file Lean parsed, in source order."""
    token_spans: tuple[Span, ...] = ()
    """Source ranges of written code tokens, including literals."""

    @cached_property
    def _line_starts(self) -> tuple[int, ...]:
        return (0, *(i + 1 for i, char in enumerate(self.text) if char == "\n"))

    @cached_property
    def line_texts(self) -> tuple[str, ...]:
        lines = self.text.split("\n")
        if lines[-1] == "":
            lines.pop()
        return tuple(line.removesuffix("\r") for line in lines)

    def _offset(self, place: Place) -> int:
        if place.file != self.path or place.line > len(self._line_starts):
            raise DomainError(f"{place} is outside {self.path}")
        length = len(self.line_texts[place.line - 1]) if place.line <= len(self.line_texts) else 0
        if place.column > length + 1:
            raise DomainError(f"column {place.column} is outside {place}")
        return self._line_starts[place.line - 1] + place.column - 1

    def text_of(self, span: Span) -> str:
        return self.text[self._offset(span.start) : self._offset(span.end)]

    @cached_property
    def _code_ranges(self) -> tuple[tuple[int, int], ...]:
        # Custom syntax can share tokens. Index their union so a body query visits only nearby tokens.
        ranges: list[tuple[int, int]] = []
        for start, end in sorted((self._offset(s.start), self._offset(s.end)) for s in self.token_spans):
            if start == end:
                continue
            if ranges and start <= ranges[-1][1]:
                ranges[-1] = ranges[-1][0], max(ranges[-1][1], end)
            else:
                ranges.append((start, end))
        return tuple(ranges)

    def code_lines(self, span: Span | None = None) -> set[int]:
        """Physical lines touched by code tokens within the half-open span, or throughout the parsed file.

        All lines of a multiline literal count. Blank lines between tokens and comment-only lines do not.
        """
        start, end = (0, len(self.text)) if span is None else (self._offset(span.start), self._offset(span.end))
        lines: set[int] = set()
        first = bisect_right(self._code_ranges, start, key=lambda pair: pair[1])
        for i in range(first, len(self._code_ranges)):
            left, right = self._code_ranges[i]
            if left >= end:
                break
            left, right = max(start, left), min(end, right)
            if left < right:
                first_line = bisect_right(self._line_starts, left)
                last_line = bisect_right(self._line_starts, right - 1)
                lines.update(range(first_line, last_line + 1))
        return lines


@dataclass(frozen=True, kw_only=True)
class Lean:
    modules: tuple[Module, ...]
    files: tuple[File, ...] = ()

    def __post_init__(self) -> None:
        if len(set(self.modules)) != len(self.modules) or len({m.file for m in self.modules}) != len(self.modules):
            raise DomainError("each Lean module and its file must occur once")
        if len(self._files) != len(self.files):
            raise DomainError("each Lean source file must occur once")

    @cached_property
    def _files(self) -> dict[PurePosixPath, File]:
        return {file.path: file for file in self.files}

    def file(self, path: PurePosixPath) -> File:
        found = self._files.get(path)
        if found is None:
            raise DomainError(f"no Lean source file at {path}")
        return found

    def lines_of_code(self, source: File | Span) -> int:
        """Count code lines in a file or span. A declaration's span includes its signature and body."""
        if isinstance(source, File):
            return len(self.file(source.path).code_lines())
        return len(self.file(source.file).code_lines(source))

    @cached_property
    def _body_spans(self) -> dict[Declaration, Span | None]:
        return {decl: decl.body_span for decl in self.declarations}

    def lines_of(self, declaration: Declaration) -> int | None:
        """Count this revision's written body, including a proof's opening `by`. An absent body gives None."""
        span = self._body_spans.get(declaration)
        return self.lines_of_code(span) if span is not None else None

    @cached_property
    def tests(self) -> tuple[Test, ...]:
        """Explicit #guard and #guard_msgs commands in module and source order."""
        return tuple(test for module in self.modules for test in module.tests)

    def tests_in(self, file: targets.File | File) -> tuple[Test, ...]:
        return tuple(test for test in self.tests if test.place.file == file.path)

    def suppressions_in(self, file: targets.File | File) -> tuple[LintSetting, ...]:
        """All written false linter settings in the file, including ones later overridden."""
        return tuple(s for m in self.modules if m.file == file.path for s in m.lint_settings if not s.value)

    @cached_property
    def declarations(self) -> tuple[Declaration, ...]:
        return tuple(d for module in self.modules for d in module.declarations)

    @cached_property
    def _module_of(self) -> dict[Declaration, Module]:
        return {d: module for module in self.modules for d in module.declarations}

    def module_of(self, declaration: Declaration) -> Module:
        """The module holding the matching declaration in this revision."""
        found = self._module_of.get(declaration)
        if found is None:
            raise DomainError(f"no Lean declaration at {declaration.path}")
        return found

    @cached_property
    def definitions(self) -> tuple[Definition, ...]:
        return tuple(d for d in self.declarations if isinstance(d, Definition))

    @cached_property
    def theorems(self) -> tuple[Theorem, ...]:
        return tuple(d for d in self.declarations if isinstance(d, Theorem))

    @cached_property
    def axioms(self) -> tuple[Axiom, ...]:
        return tuple(d for d in self.declarations if isinstance(d, Axiom))

    @cached_property
    def instances(self) -> tuple[Instance, ...]:
        return tuple(d for d in self.declarations if isinstance(d, Instance))

    @cached_property
    def inductives(self) -> tuple[Inductive, ...]:
        return tuple(d for d in self.declarations if isinstance(d, Inductive))

    @cached_property
    def constructors(self) -> tuple[Constructor, ...]:
        return tuple(d for d in self.declarations if isinstance(d, Constructor))

    @cached_property
    def structures(self) -> tuple[Structure, ...]:
        return tuple(d for d in self.declarations if isinstance(d, Structure))

    @cached_property
    def classes(self) -> tuple[Class, ...]:
        return tuple(d for d in self.declarations if isinstance(d, Class))

    @cached_property
    def fields(self) -> tuple[Field, ...]:
        return tuple(d for d in self.declarations if isinstance(d, Field))
