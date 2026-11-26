"""What a test picks out of a `Rust` that an adapter read."""

from collections.abc import Iterable

from smog_rs.domain.rust import Field, Function, Implementation, Module, Rust, TypeDefinition


def function_at(rust: Rust, path: str) -> Function:
    [found] = [function for function in rust.functions if str(function.path) == path]
    return found


def type_at(rust: Rust, path: str) -> TypeDefinition:
    [found] = [definition for definition in rust.types if str(definition.path) == path]
    return found


def module_at(rust: Rust, path: str) -> Module:
    [found] = [module for module in rust.modules if str(module.path) == path]
    return found


def implementation_at(rust: Rust, path: str) -> Implementation:
    [found] = [implementation for implementation in rust.implementations if str(implementation.path) == path]
    return found


def field_of(definition: TypeDefinition, name: str) -> Field:
    [found] = [field for field in definition.fields if field.name == name]
    return found


def paths(parts: Iterable[Function | TypeDefinition | Module]) -> list[str]:
    """The path of each part, in the order given."""
    return [str(part.path) for part in parts]
