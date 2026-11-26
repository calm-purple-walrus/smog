"""Builders of small `Rust`s, made by hand."""

from collections.abc import Iterable
from dataclasses import replace
from typing import TypedDict, Unpack

from smog.domain.paths import CodebasePath
from smog_rs.domain.attributes import Attribute
from smog_rs.domain.build_settings import BuildSettings
from smog_rs.domain.expressions import BlockExpression
from smog_rs.domain.functions import Parameter, SelfParameter, Test
from smog_rs.domain.lints import Switches
from smog_rs.domain.places import Place, Span
from smog_rs.domain.rust import (
    Crate,
    Dependency,
    Field,
    File,
    Function,
    Implementation,
    Item,
    Module,
    Rust,
    Trait,
    TypeDefinition,
    Variant,
)
from smog_rs.domain.types import Kind, Type, Visibility

LIB = "src/lib.rs"
DEFAULT, WITH_TESTS = BuildSettings(), BuildSettings(set_test=True)


def place(line: int = 1, file: str = LIB, column: int = 1) -> Place:
    return Place(CodebasePath(file), line, column)


def span(line: int = 1, file: str = LIB, last_line: int | None = None) -> Span:
    """From the first column of `line` to the end of the first character of `last_line`, or of `line`."""
    return Span(place(line, file), place(last_line or line, file, 2))


class Given(TypedDict, total=False):
    """What a `Function` takes besides its name, what declares it, its place and its span."""

    body: BlockExpression | None
    returns: Type | None
    attributes: tuple[Attribute, ...]
    tests: tuple[Test, ...]
    self_parameter: SelfParameter | None
    parameters: tuple[Parameter, ...]
    is_async: bool


def function(name: str = "f", within: str = "app", line: int = 1, file: str = LIB, **given: Unpack[Given]) -> Function:
    """A function that `within` declares."""
    return Function(
        span=span(line, file), place=place(line, file), name=name, within=within, visibility=Visibility.PRIVATE, **given
    )


def field(
    name: str,
    type: Type | None = None,
    line: int = 1,
    visibility: Visibility = Visibility.PRIVATE,
    documentation: str = "",
) -> Field:
    return Field(
        span=span(line), name=name, type=type or outside("u8"), visibility=visibility, documentation=documentation
    )


def struct(name: str, within: str = "app", *fields: Field, line: int = 1, file: str = LIB) -> TypeDefinition:
    return TypeDefinition(
        span=span(line, file), place=place(line, file), name=name, within=within, kind=Kind.STRUCT, fields=fields
    )


def enum(name: str, within: str = "app", *variants: Variant, line: int = 1, file: str = LIB) -> TypeDefinition:
    return TypeDefinition(
        span=span(line, file), place=place(line, file), name=name, within=within, kind=Kind.ENUM, variants=variants
    )


def outside(name: str, *arguments: Type) -> Type:
    """A type that no crate of the workspace defines, such as `u8` or, with arguments, `Vec<Player>`."""
    text = f"{name}<{', '.join(map(str, arguments))}>" if arguments else name
    return Type(text, name, arguments)


def use(definition: TypeDefinition) -> Type:
    return Type(definition.name, definition.path)


def trait(name: str, within: str = "app", *functions: Function) -> Trait:
    """A trait that the module `within` declares, with `functions` as what it declares."""
    path = f"{within}::{name}"
    return Trait(span=span(), path=path, items=tuple(replace(function, within=path) for function in functions))


def implementation(
    definition: TypeDefinition | Type,
    trait: Trait | str | None = None,
    *trait_arguments: Type,
    functions: Iterable[Function] = (),
) -> Implementation:
    """An implementation for a type, with `functions` as what it declares. `trait` is the trait it implements, or
    the path of one."""
    type = use(definition) if isinstance(definition, TypeDefinition) else definition
    trait_path = trait.path if isinstance(trait, Trait) else trait
    made = Implementation(span=span(), type=type, trait_path=trait_path, trait_arguments=trait_arguments)
    return replace(made, items=tuple(replace(function, within=made.path) for function in functions))


def module(
    name: str,
    within: str | None = "app",
    *files: str,
    types: Iterable[TypeDefinition] = (),
    traits: Iterable[Trait] = (),
    implementations: Iterable[Implementation] = (),
    functions: Iterable[Function] = (),
    items: Iterable[Item] = (),
) -> Module:
    """A module that declares `items`, then the types, the traits, the implementations and the functions."""
    declared = (*items, *types, *traits, *implementations, *functions)
    return Module(name=name, within=within, file_paths=tuple(map(CodebasePath, files)), items=declared)


def library(
    name: str = "app",
    folder: str = ".",
    *modules: Module,
    dependencies: Iterable[Dependency] = (),
    types: Iterable[TypeDefinition] = (),
    traits: Iterable[Trait] = (),
    implementations: Iterable[Implementation] = (),
    functions: Iterable[Function] = (),
) -> Crate:
    """A crate with a library: its root module, in the file `src/lib.rs` of the crate's folder, holds what is
    given by name, and `modules` are the other modules of the crate."""
    root = module(
        name,
        None,
        str(CodebasePath(folder) / LIB),
        types=types,
        traits=traits,
        implementations=implementations,
        functions=functions,
    )
    return Crate(name=name, folder=CodebasePath(folder), dependencies=tuple(dependencies), modules=(root, *modules))


def rust_of(*crates: Crate, files: Iterable[File] = (), switches: Switches | None = None) -> Rust:
    return Rust(crates=crates, files=tuple(files), switches=switches or Switches())
