"""The Rust code of a workspace: the `Rust`, its crates, and what the crates hold.

Each model holds what is written inside it. What holds a model, and what is written elsewhere, is asked of the
`Rust`. Derived implementations are available separately from the declarations written in a module."""

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from enum import Enum
from functools import cached_property
from pathlib import PurePosixPath

from smog.domain import targets
from smog.domain.errors import DomainError
from smog.domain.paths import CodebasePath
from smog.domain.targets import Target
from smog_rs.domain.attributes import Attribute
from smog_rs.domain.comments import Comment
from smog_rs.domain.expressions import (
    BlockExpression,
    Expression,
    FieldExpression,
    LetStatement,
    MatchExpression,
    Node,
    Statement,
    StructPattern,
    TupleIndexingExpression,
)
from smog_rs.domain.functions import Parameter, SelfParameter, Test
from smog_rs.domain.lints import LintLevel, Suppression, Switches
from smog_rs.domain.measures import clippy_lines, cognitive_complexity, split_lines
from smog_rs.domain.places import PathOccurrence, Place, Span, Token
from smog_rs.domain.types import GenericParameter, Kind, Type, TypeParameter, Visibility

_RESULT = "core::result::Result"


@dataclass(frozen=True, kw_only=True)
class Field:
    """A field of a struct, of a union or of a variant of an enum."""

    span: Span
    name: str
    """The name, and for a positional field its number, such as `0`."""
    type: Type
    visibility: Visibility | None
    attributes: tuple[Attribute, ...] = ()
    documentation: str = ""

    @property
    def is_positional(self) -> bool:
        """Whether it is a field of a tuple struct or of a tuple variant."""
        return self.name.isdecimal()

    @property
    def is_public(self) -> bool | None:
        return None if self.visibility is None else self.visibility is Visibility.PUBLIC

    @property
    def is_visible_outside_its_module(self) -> bool | None:
        return None if self.visibility is None else self.visibility is not Visibility.PRIVATE


@dataclass(frozen=True, kw_only=True)
class Variant:
    """A variant of an enum."""

    span: Span
    name: str
    fields: tuple[Field, ...] = ()
    discriminant: Expression | None = None
    """The value written after `=`, as in `Red = 1`."""
    attributes: tuple[Attribute, ...] = ()
    documentation: str = ""


@dataclass(frozen=True, eq=False, repr=False, kw_only=True)
class TypeDefinition(Target):
    """The definition of a struct, an enum or a union. Its path is the path of its module and its name, such as
    `app::domain::player::Player`."""

    span: Span
    place: Place
    """Where its name is written."""
    name: str
    within: str
    """The path of the module that declares it."""
    kind: Kind
    type_parameters: tuple[TypeParameter, ...] = ()
    generic_parameters: tuple[GenericParameter, ...] = ()
    fields: tuple[Field, ...] = ()
    """The fields of a struct or a union. An enum has none: its variants hold them."""
    variants: tuple[Variant, ...] = ()
    visibility: Visibility = Visibility.PRIVATE
    attributes: tuple[Attribute, ...] = ()
    documentation: str = ""

    def __post_init__(self) -> None:
        if self.kind is Kind.ENUM and self.fields:
            raise DomainError(f"{self.path} is an enum: its variants hold the fields")
        if self.kind is not Kind.ENUM and self.variants:
            raise DomainError(f"{self.path} is a {self.kind} and has no variants")

    @property
    def path(self) -> str:
        return f"{self.within}::{self.name}"

    @property
    def is_struct(self) -> bool:
        return self.kind is Kind.STRUCT


@dataclass(frozen=True, eq=False, repr=False, kw_only=True)
class Function(Target):
    """A function. Its path is the path of what declares it and its name, such as `app::domain::run`,
    `<app::domain::Player>::to_attrs` or
    `<app::wire::WirePlayer as core::convert::From<app::domain::PlayerAttrs>>::from`."""

    span: Span
    place: Place
    """Where its name is written."""
    name: str
    within: str
    """The path of the module, implementation or trait that declares it."""
    self_parameter: SelfParameter | None = None
    parameters: tuple[Parameter, ...] = ()
    type_parameters: tuple[TypeParameter, ...] = ()
    generic_parameters: tuple[GenericParameter, ...] = ()
    returns: Type | None = None
    """None for a function that returns nothing."""
    body: BlockExpression | None = None
    """As written, also under an attribute macro. None for a function of a trait or of an `extern` block that is
    given no body."""
    is_async: bool = False
    visibility: Visibility | None
    attributes: tuple[Attribute, ...] = ()
    documentation: str = ""
    tests: tuple[Test, ...] = ()
    """One for a test function, one for each case of a test function with cases, none for any other function."""

    @property
    def path(self) -> str:
        return f"{self.within}::{self.name}"

    @property
    def error(self) -> Type | None:
        """The type of the error it returns: the second type of the `Result` it returns. None for a function that
        returns no `Result`."""
        returns = self.returns
        is_result = returns is not None and returns.name == _RESULT and len(returns.arguments) == 2
        return returns.arguments[1] if returns is not None and is_result else None

    @cached_property
    def _syntax(self) -> tuple[Node, ...]:
        """Written parameter patterns and body nodes, in source order."""
        nodes: list[Node] = []
        for parameter in self.parameters:
            nodes.append(parameter.pattern)
            nodes.extend(parameter.pattern.descendants())
        if self.body is not None:
            nodes.append(self.body)
            nodes.extend(self.body.descendants())
        return tuple(nodes)

    @property
    def blocks(self) -> tuple[BlockExpression, ...]:
        """The function body and the blocks written inside it."""
        if self.body is None:
            return ()
        return (self.body, *(node for node in self.body.descendants() if isinstance(node, BlockExpression)))

    @property
    def struct_patterns(self) -> tuple[StructPattern, ...]:
        return tuple(node for node in self._syntax if isinstance(node, StructPattern))

    @property
    def field_accesses(self) -> tuple[FieldExpression | TupleIndexingExpression, ...]:
        return tuple(node for node in self._syntax if isinstance(node, (FieldExpression, TupleIndexingExpression)))

    @property
    def let_statements(self) -> tuple[LetStatement, ...]:
        return tuple(node for node in self._syntax if isinstance(node, LetStatement))

    @cached_property
    def nesting(self) -> int | None:
        """Maximum depth of written blocks and match arm lists inside the body. The outer body is at depth zero."""
        if self.body is None:
            return None
        deepest = 0
        pending = [(node, 0) for node in self.body.children]
        while pending:
            node, depth = pending.pop()
            if isinstance(node, MatchExpression):
                deepest = max(deepest, depth + 1)
                pending.append((node.scrutinee, depth))
                pending.extend((arm, depth + 1) for arm in node.arms)
            else:
                depth += isinstance(node, BlockExpression)
                deepest = max(deepest, depth)
                pending.extend((child, depth) for child in node.children)
        return deepest

    @cached_property
    def complexity(self) -> int | None:
        """Clippy cognitive complexity, when the written function and its counted expansions are available."""
        return (
            None
            if self.body is None or self.span.from_expansion
            else cognitive_complexity(self.body, self.error is not None)
        )


@dataclass(frozen=True, kw_only=True)
class Constant:
    span: Span
    name: str
    """`_` for a constant without a name."""
    type: Type
    value: Expression | None = None
    """None in a trait that gives it no value."""
    visibility: Visibility | None
    attributes: tuple[Attribute, ...] = ()
    documentation: str = ""


@dataclass(frozen=True, kw_only=True)
class Static:
    span: Span
    name: str
    type: Type
    value: Expression | None = None
    """None in an `extern` block."""
    is_mutable: bool = False
    visibility: Visibility = Visibility.PRIVATE
    attributes: tuple[Attribute, ...] = ()
    documentation: str = ""


@dataclass(frozen=True, kw_only=True)
class TypeAlias:
    span: Span
    name: str
    type_parameters: tuple[TypeParameter, ...] = ()
    generic_parameters: tuple[GenericParameter, ...] = ()
    type: Type | None = None
    """None in a trait that gives it no type."""
    visibility: Visibility | None
    attributes: tuple[Attribute, ...] = ()
    documentation: str = ""


@dataclass(frozen=True, kw_only=True)
class ItemMacro:
    """A macro invocation written among declarations. Generated declarations are outside the read."""

    span: Span
    path: str
    attributes: tuple[Attribute, ...] = ()


type AssociatedItem = Function | Constant | TypeAlias | ItemMacro
"""What an implementation or a trait declares."""


def _functions(items: Iterable["Item | AssociatedItem"]) -> tuple[Function, ...]:
    return tuple(item for item in items if isinstance(item, Function))


def _require_declared_in(path: str, items: Iterable["Item | AssociatedItem"]) -> None:
    for function in _functions(items):
        if function.within != path:
            raise DomainError(f"{path} does not declare the function {function.path}")


@dataclass(frozen=True, kw_only=True)
class TraitReference:
    path: str

    @property
    def name(self) -> str:
        return self.path.rsplit("::", 1)[-1]


@dataclass(frozen=True, kw_only=True)
class Trait(TraitReference):
    """The declaration of a trait in the workspace."""

    span: Span
    type_parameters: tuple[TypeParameter, ...] = ()
    generic_parameters: tuple[GenericParameter, ...] = ()
    items: tuple[AssociatedItem, ...] = ()
    """What it declares, in the order written. Nothing of a trait from outside."""
    visibility: Visibility = Visibility.PRIVATE
    attributes: tuple[Attribute, ...] = ()
    documentation: str = ""

    def __post_init__(self) -> None:
        _require_declared_in(self.path, self.items)

    @property
    def functions(self) -> tuple[Function, ...]:
        return _functions(self.items)


@dataclass(frozen=True, kw_only=True)
class Implementation:
    """An `impl` block: an inherent implementation for a type, or the implementation of a trait for it."""

    span: Span
    type_parameters: tuple[TypeParameter, ...] = ()
    generic_parameters: tuple[GenericParameter, ...] = ()
    type: Type
    """The type it is for."""
    trait_path: str | None = None
    """The path of the trait it implements. None for an inherent implementation."""
    trait_arguments: tuple[Type, ...] = ()
    """The types the trait is given, such as `PlayerAttrs` in `impl From<PlayerAttrs> for WirePlayer`."""
    items: tuple[AssociatedItem, ...] = ()
    """What it declares, in the order written."""
    attributes: tuple[Attribute, ...] = ()
    documentation: str = ""

    def __post_init__(self) -> None:
        if self.trait_path is None and self.trait_arguments:
            raise DomainError(f"the inherent implementation for {self.type} implements no trait to give types to")
        _require_declared_in(self.path, self.items)

    @property
    def path(self) -> str:
        """Where its functions are, with every path written out: `<app::domain::Player>` for an inherent
        implementation, and `<app::wire::WirePlayer as core::convert::From<app::domain::PlayerAttrs>>` for the
        implementation of a trait."""
        if self.trait_path is None:
            return f"<{self.type.path}>"
        given = f"<{', '.join(argument.path for argument in self.trait_arguments)}>" if self.trait_arguments else ""
        return f"<{self.type.path} as {self.trait_path}{given}>"

    @property
    def functions(self) -> tuple[Function, ...]:
        return _functions(self.items)


@dataclass(frozen=True, kw_only=True)
class Use:
    span: Span
    text: str
    """What it imports, as written, such as `crate::domain::{Player, PlayerAttrs}`."""
    visibility: Visibility = Visibility.PRIVATE
    attributes: tuple[Attribute, ...] = ()
    documentation: str = ""


@dataclass(frozen=True, kw_only=True)
class ExternCrate:
    span: Span
    name: str
    alias: str | None = None
    """The name after `as`."""
    visibility: Visibility = Visibility.PRIVATE
    attributes: tuple[Attribute, ...] = ()
    documentation: str = ""


@dataclass(frozen=True, kw_only=True)
class ModuleDeclaration:
    """`mod name;` or `mod name { … }`. The module itself is one of its crate's modules."""

    span: Span
    name: str
    is_inline: bool
    """Whether the module's code is written here, between braces, and not in a file of its own."""
    visibility: Visibility = Visibility.PRIVATE
    attributes: tuple[Attribute, ...] = ()
    documentation: str = ""


@dataclass(frozen=True, kw_only=True)
class MacroRulesDefinition:
    """`macro_rules! name { … }`"""

    span: Span
    name: str
    attributes: tuple[Attribute, ...] = ()
    documentation: str = ""


@dataclass(frozen=True, kw_only=True)
class ExternBlock:
    """`extern "abi" { … }`"""

    span: Span
    abi: str | None = None
    items: tuple[Function | Static | TypeAlias | ItemMacro, ...] = ()
    """What it declares, in the order written."""
    attributes: tuple[Attribute, ...] = ()
    documentation: str = ""


type Item = (
    Function
    | TypeDefinition
    | Trait
    | Implementation
    | Use
    | ExternCrate
    | ModuleDeclaration
    | Constant
    | Static
    | TypeAlias
    | MacroRulesDefinition
    | ExternBlock
    | ItemMacro
)
"""What a module or a block declares."""


def source_span(item: Item | Statement | Expression | Field | Variant) -> Span:
    """The written span including leading attributes."""
    start = min((item.span.start, *(a.span.start for a in item.attributes)), key=lambda p: (p.line, p.column))
    return replace(item.span, start=start) if start != item.span.start else item.span


@dataclass(frozen=True, eq=False, repr=False, kw_only=True)
class Module(Target):
    """A module. Its path is the one from the root module, such as `app::domain::player`."""

    name: str
    within: str | None = None
    """The path of the module that declares it. None for a root module."""
    built_as: str | None = None
    """For a root module that is not the root of a library: what cargo builds from it, and of which crate, such as
    `binary of game-host`. It is part of the path, such as `app (binary of game-host)`, because cargo may build a
    library and a binary of one name from a crate."""
    file_paths: tuple[CodebasePath, ...] = ()
    """The files that hold its code."""
    attributes: tuple[Attribute, ...] = ()
    """Its inner attributes, `#![…]`."""
    documentation: str = ""
    """Inner documentation of this module, including the crate root."""
    derived_implementations: tuple[Implementation, ...] = ()
    items: tuple[Item, ...] = ()
    """What it declares, in the order written."""

    def __post_init__(self) -> None:
        if self.within is not None and self.built_as is not None:
            raise DomainError(f"cargo builds nothing from the module {self.path}: it is no root module")
        for derived in self.derived_implementations:
            if derived.items or derived.trait_path is None:
                raise DomainError("a derived implementation names its trait and has no analyzed members")
        _require_declared_in(self.path, (*self.items, *self.foreign_functions))
        for definition in self.types:
            if definition.within != self.path:
                raise DomainError(f"the module {self.path} does not declare the type {definition.path}")
        for trait in self.traits:
            if trait.path != f"{self.path}::{trait.name}":
                raise DomainError(f"the module {self.path} does not declare the trait {trait.path}")

    @property
    def path(self) -> str:
        if self.within is not None:
            return f"{self.within}::{self.name}"
        return self.name if self.built_as is None else f"{self.name} ({self.built_as})"

    @property
    def scopes(self) -> "tuple[Module | Trait | Implementation, ...]":
        """The module itself, then its written traits and impls in source order. Each owns its ordered items."""
        return (self, *(item for item in self.items if isinstance(item, (Trait, Implementation))))

    @property
    def types(self) -> tuple[TypeDefinition, ...]:
        return tuple(item for item in self.items if isinstance(item, TypeDefinition))

    @property
    def traits(self) -> tuple[Trait, ...]:
        return tuple(item for item in self.items if isinstance(item, Trait))

    @property
    def implementations(self) -> tuple[Implementation, ...]:
        return tuple(item for item in self.items if isinstance(item, Implementation)) + self.derived_implementations

    @property
    def functions(self) -> tuple[Function, ...]:
        """The functions the module itself declares, without those of its implementations, traits and `extern`
        blocks."""
        return _functions(self.items)

    @property
    def foreign_functions(self) -> tuple[Function, ...]:
        """The functions of its `extern` blocks."""
        return tuple(
            function for block in self.items if isinstance(block, ExternBlock) for function in _functions(block.items)
        )


class DependencyKind(Enum):
    NORMAL = "normal"
    BUILD = "build"
    DEV = "dev"


@dataclass(frozen=True, kw_only=True)
class Dependency:
    """A crate that a crate of the workspace depends on."""

    name: str
    kinds: frozenset[DependencyKind] = frozenset({DependencyKind.NORMAL})
    is_a_crate_of_the_workspace: bool = False

    @property
    def is_for_tests(self) -> bool:
        return self.kinds == frozenset({DependencyKind.DEV})


@dataclass(frozen=True, eq=False, repr=False, kw_only=True)
class Crate(Target):
    """A crate of the workspace: a package of cargo, with its library and whatever else cargo builds of it. Its
    path is its name."""

    name: str
    folder: CodebasePath
    """The folder that holds its manifest."""
    crates_inside: tuple[CodebasePath, ...] = ()
    """The folders of the crates that lie inside `folder`."""
    dependencies: tuple[Dependency, ...] = ()
    modules: tuple[Module, ...] = ()
    """Every module of the crate, also those inside other modules."""

    @property
    def path(self) -> str:
        return self.name

    @property
    def traits(self) -> tuple[Trait, ...]:
        return tuple(trait for module in self.modules for trait in module.traits)

    def holds(self, path: PurePosixPath) -> bool:
        """Whether the file or folder at `path` is in the crate's folder, and not in the folder of a crate inside
        this one."""
        return path.is_relative_to(self.folder) and not any(
            path.is_relative_to(inside) for inside in self.crates_inside
        )


@dataclass(frozen=True, kw_only=True)
class File:
    """A Rust file of a crate of the workspace."""

    path: CodebasePath
    text: str
    """As it was read. The columns of a place in the file count its characters."""
    paths: tuple[PathOccurrence, ...]
    """Paths in active code, including qualified names and imports inside modules and bodies."""
    tokens: tuple[Token, ...]
    """Significant tokens in written order, including code disabled by cfg."""
    comments: tuple[Comment, ...] = ()
    suppressions: tuple[Suppression, ...] = ()
    inactive_code: tuple[Span, ...] = ()
    """The code that a `cfg` switches off in this read."""

    @cached_property
    def line_texts(self) -> tuple[str, ...]:
        """The text of each line, without its line ending."""
        return split_lines(self.text)

    @cached_property
    def _line_starts(self) -> tuple[int, ...]:
        return (0, *(i + 1 for i, char in enumerate(self.text) if char == "\n"))

    def _offset(self, place: Place) -> int:
        if place.file != self.path or place.line > len(self._line_starts):
            raise DomainError(f"{place} is outside {self.path}")
        start = self._line_starts[place.line - 1]
        length = len(self.line_texts[place.line - 1]) if place.line <= len(self.line_texts) else 0
        if place.column > length + 1:
            raise DomainError(f"column {place.column} is outside {place}")
        return start + place.column - 1

    def text_of(self, span: Span) -> str:
        return self.text[self._offset(span.start) : self._offset(span.end)]

    def tokens_in(self, span: Span) -> Iterable[Token]:
        """Significant tokens contained in the span, in written order."""
        self._offset(span.start)
        self._offset(span.end)
        return (token for token in self.tokens if span.contains(token.span))

    @cached_property
    def blank_lines(self) -> frozenset[int]:
        """Whitespace-only lines between tokens and comments. A blank line inside a literal or comment is part of it."""
        blank = {line for line, text in enumerate(self.line_texts, 1) if not text.strip()}
        for element in (*self.tokens, *self.comments):
            blank.difference_update(range(element.span.start.line + 1, element.span.end.line))
        return frozenset(blank)

    def code_lines(self, span: Span | None = None, *, excluding: tuple[Span, ...] = ()) -> set[int]:
        """Lines occupied by significant tokens in the file or the selected span."""
        if span is not None:
            self._offset(span.start)
            self._offset(span.end)
        found: set[int] = set()
        for token in self.tokens:
            if any(region.contains(token.span) for region in excluding):
                continue
            start, end = token.span.start, token.span.end
            if span is not None:
                start = max(start, span.start, key=lambda p: (p.line, p.column))
                end = min(end, span.end, key=lambda p: (p.line, p.column))
            if (start.line, start.column) < (end.line, end.column):
                found.update(range(start.line, end.line + (end.column > 1)))
        return found


@dataclass(frozen=True, kw_only=True)
class Rust:
    """The Rust code of a cargo workspace, as it is read with one `BuildSettings` from one manifest."""

    crates: tuple[Crate, ...]
    files: tuple[File, ...] = ()
    """Every Rust file of the workspace's crates."""
    switches: Switches = field(default_factory=Switches)
    """The lint levels the manifests set."""

    def with_switches(self, switches: Switches) -> "Rust":
        """This Rust with the lint levels that the manifests set."""
        return replace(self, switches=switches)

    @cached_property
    def modules(self) -> tuple[Module, ...]:
        return tuple(module for crate in self.crates for module in crate.modules)

    @cached_property
    def types(self) -> tuple[TypeDefinition, ...]:
        return tuple(definition for module in self.modules for definition in module.types)

    @cached_property
    def implementations(self) -> tuple[Implementation, ...]:
        return tuple(implementation for module in self.modules for implementation in module.implementations)

    @cached_property
    def functions(self) -> tuple[Function, ...]:
        """Every function that a module declares: those of the module, of its implementations, of its traits and
        of its `extern` blocks. A function declared in a body is not among them; its `ItemStatement` records its kind and span."""
        return tuple(function for module in self.modules for function in _functions_in(module))

    @cached_property
    def functions_with_bodies(self) -> tuple[Function, ...]:
        return tuple(function for function in self.functions if function.body is not None)

    @cached_property
    def _modules_by_path(self) -> dict[str, Module]:
        return {module.path: module for module in self.modules}

    def root_of(self, module: Module) -> Module:
        """The root module of the Cargo target containing this module."""
        while module.within is not None:
            module = self._modules_by_path[module.within]
        return module

    @cached_property
    def tests(self) -> tuple[Test, ...]:
        return tuple(test for function in self.functions for test in function.tests)

    def file(self, path: PurePosixPath) -> File:
        """The Rust file at `path`."""
        found = self._files.get(path)
        if found is None:
            raise DomainError(f"{path} is no Rust file of the workspace")
        return found

    def functions_in(self, file: "targets.File | File") -> tuple[Function, ...]:
        return tuple(function for function in self.functions if function.place.file == file.path)

    def types_in(self, file: "targets.File | File") -> tuple[TypeDefinition, ...]:
        return tuple(definition for definition in self.types if definition.place.file == file.path)

    def tests_in(self, file: "targets.File | File") -> tuple[Test, ...]:
        return tuple(test for test in self.tests if test.place.file == file.path)

    def comments_in(self, file: "targets.File | File") -> tuple[Comment, ...]:
        own = self._files.get(file.path)
        return () if own is None else own.comments

    def suppressions_in(self, file: "targets.File | File") -> tuple[Suppression, ...]:
        """The lint suppressions written in the Rust code of the file."""
        own = self._files.get(file.path)
        return () if own is None else own.suppressions

    def lint_levels_in(self, file: "targets.File | File") -> tuple[LintLevel, ...]:
        """The lint levels that the file sets, if it is a manifest."""
        return tuple(level for level in self.switches.levels if level.place.file == file.path)

    def lines_of_code(self, source: File | Span) -> int:
        """Number of physical lines occupied by source tokens, including code disabled by cfg."""
        if isinstance(source, File):
            return len(self.file(source.path).code_lines())
        return len(self.file(source.file).code_lines(source))

    def lines_of(self, function: Function) -> int | None:
        """The line count of the function by the rule of clippy's lint `too_many_lines`, which counts the lines
        of its body without the braces; of an `async fn`, with the braces. None for a function without a body."""
        if function.body is None or function.span.from_expansion:
            return None
        body = function.body.span
        written = self.file(body.file).text_of(body)
        braced = not function.is_async and written.startswith("{") and written.endswith("}")
        return clippy_lines(written[1:-1] if braced else written)

    def __contains__(self, target: Target) -> bool:
        """Whether the workspace has a crate, a module, a function or a type definition with the path of
        `target`."""
        return target in self._crate_of

    def crate_of(self, target: Module | Function | TypeDefinition) -> Crate:
        """The crate that holds the module, the function or the type definition."""
        if target not in self._crate_of:
            raise DomainError(f"no crate of the workspace holds {target}")
        return self._crate_of[target]

    def implementation_of(self, function: Function) -> Implementation | None:
        """The implementation that declares the function. None for any other function, such as a free function."""
        return self._implementation_of.get(function)

    def implementations_of(self, definition: TypeDefinition) -> tuple[Implementation, ...]:
        """The implementations for the type, inherent and of traits."""
        return tuple(found for found in self.implementations if found.type.name == definition.path)

    def methods_of(self, definition: TypeDefinition) -> tuple[Function, ...]:
        """The functions of the inherent implementations for the type."""
        return tuple(
            function
            for implementation in self.implementations_of(definition)
            if implementation.trait_path is None
            for function in implementation.functions
        )

    def crate_named_by(self, dependency: Dependency) -> Crate | None:
        """The crate of the workspace that the dependency names. None for any other dependency."""
        if not dependency.is_a_crate_of_the_workspace:
            return None
        named = next((crate for crate in self.crates if crate.name == dependency.name), None)
        if named is None:
            raise DomainError(f"the workspace has no crate {dependency.name}")
        return named

    def trait_of(self, implementation: Implementation) -> TraitReference | None:
        """The trait the implementation implements. None for an inherent implementation."""
        if implementation.trait_path is None:
            return None
        return self._traits.get(implementation.trait_path) or TraitReference(path=implementation.trait_path)

    def definition_of(self, type: Type) -> TypeDefinition | None:
        """The type definition of the workspace that the type names. None for any other type."""
        return self._definitions.get(type.name)

    def names_every_field(self, pattern: StructPattern) -> bool | None:
        """Whether the pattern names every declared field, or None when the definition is unavailable."""
        definition = self.definition_of(pattern.type) if pattern.type is not None else None
        if definition is None:
            return None
        fields = definition.fields
        if definition.kind is Kind.ENUM:
            variant = next(
                (v for v in definition.variants if f"{definition.path}::{v.name}" == pattern.refers_to), None
            )
            if variant is None:
                return None
            fields = variant.fields
        named = {field.name for field in pattern.fields}
        return all(field.name in named for field in fields)

    def definitions_of(self, type: Type) -> frozenset[TypeDefinition]:
        """The type definitions of the workspace that the type and its type arguments name."""
        own = self.definition_of(type)
        named = frozenset[TypeDefinition]() if own is None else frozenset({own})
        return named.union(*(self.definitions_of(argument) for argument in type.arguments))

    @cached_property
    def _files(self) -> dict[PurePosixPath, File]:
        return {file.path: file for file in self.files}

    @cached_property
    def _crate_of(self) -> dict[Target, Crate]:
        """Each crate, module, function and type definition of the workspace, with its crate."""
        found: dict[Target, Crate] = {}
        for crate in self.crates:
            found[crate] = crate
            for module in crate.modules:
                for held in (module, *module.types, *_functions_in(module)):
                    found[held] = crate
        return found

    @cached_property
    def _implementation_of(self) -> dict[Function, Implementation]:
        return {function: found for found in self.implementations for function in found.functions}

    @cached_property
    def _traits(self) -> dict[str, Trait]:
        return {trait.path: trait for crate in self.crates for trait in crate.traits}

    @cached_property
    def _definitions(self) -> dict[str, TypeDefinition]:
        return {definition.path: definition for definition in self.types}


def _functions_in(module: Module) -> tuple[Function, ...]:
    """The functions that the module, its implementations, its traits and its `extern` blocks declare."""
    held = (module, *module.implementations, *module.traits)
    return (*(function for holder in held for function in holder.functions), *module.foreign_functions)
