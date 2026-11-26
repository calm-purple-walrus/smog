"""Statements, expressions and patterns, named as the Rust Reference names them.

Only code that the build settings compile is read. An expression and a pattern have the type that rust-analyzer
infers for them, or None where it infers none. `refers_to` is the path of what a path refers to, such as
`core::option::Option::Some`, the declaration place for a local binding, or None where resolution failed."""

from collections.abc import Iterator
from dataclasses import dataclass, fields
from enum import Enum
from functools import cache

from smog_rs.domain.attributes import Attribute
from smog_rs.domain.places import Place, Span
from smog_rs.domain.types import Type


@dataclass(frozen=True, kw_only=True)
class Node:
    """A statement, an expression or a pattern, or a match arm or a field written in one."""

    span: Span

    @property
    def children(self) -> "tuple[Node, ...]":
        """The nodes written directly in it, in the order written."""
        found: list[Node] = []
        for name in _node_fields(type(self)):
            value = getattr(self, name)
            if isinstance(value, Node):
                found.append(value)
            elif isinstance(value, tuple):
                found.extend(each for each in value if isinstance(each, Node))  # pyright: ignore[reportUnknownVariableType]
        return tuple(found)

    def descendants(self) -> "Iterator[Node]":
        """Every node written in it, in the order written. What a macro expands to is not among them."""
        pending = list(self.children)[::-1]
        while pending:
            node = pending.pop()
            yield node
            pending.extend(node.children[::-1])


@cache
def _node_fields(kind: type[Node]) -> tuple[str, ...]:
    return tuple(each.name for each in fields(kind) if each.name not in ("span", "type", "attributes", "expansion"))


@dataclass(frozen=True, kw_only=True)
class Statement(Node):
    attributes: tuple[Attribute, ...] = ()


@dataclass(frozen=True, kw_only=True)
class Expression(Node):
    attributes: tuple[Attribute, ...] = ()
    type: Type | None = None


@dataclass(frozen=True, kw_only=True)
class Pattern(Node):
    type: Type | None = None


# ---------------------------------------------------------------- statements


@dataclass(frozen=True, kw_only=True)
class EmptyStatement(Statement):
    """A standalone semicolon."""


@dataclass(frozen=True, kw_only=True)
class LetStatement(Statement):
    pattern: Pattern
    initializer: Expression | None = None
    else_block: "BlockExpression | None" = None

    @property
    def binds_a_plain_name(self) -> bool:
        """Whether the pattern binds one identifier, optionally with `ref` or `mut`."""
        return isinstance(self.pattern, IdentifierPattern) and self.pattern.subpattern is None


@dataclass(frozen=True, kw_only=True)
class ExpressionStatement(Statement):
    expression: Expression


class ItemKind(Enum):
    FUNCTION = "fn"
    STRUCT = "struct"
    ENUM = "enum"
    UNION = "union"
    TRAIT = "trait"
    IMPLEMENTATION = "impl"
    USE = "use"
    EXTERN_CRATE = "extern crate"
    MODULE = "mod"
    CONSTANT = "const"
    STATIC = "static"
    TYPE_ALIAS = "type"
    MACRO_RULES = "macro_rules"
    EXTERN_BLOCK = "extern"


@dataclass(frozen=True, kw_only=True)
class ItemStatement(Statement):
    """A declaration in a block. Its span covers the entire declaration."""

    kind: ItemKind


# ---------------------------------------------------------------- expressions without a block


@dataclass(frozen=True, kw_only=True)
class LiteralExpression(Expression):
    text: str


@dataclass(frozen=True, kw_only=True)
class FormatArgumentsExpression(Expression):
    """The format template and explicit arguments in rust-analyzer's expansion of format_args!."""

    template: Expression
    arguments: tuple[tuple[str | None, Expression], ...] = ()
    """In source order, each with its written name when supplied. Captures are written in the template."""

    @property
    def children(self) -> tuple[Node, ...]:
        return (self.template, *(value for _, value in self.arguments))


@dataclass(frozen=True, kw_only=True)
class PathExpression(Expression):
    path: str
    """As written, such as `Self::new` or `count`."""
    refers_to: str | Place | None = None


@dataclass(frozen=True, kw_only=True)
class BorrowExpression(Expression):
    operand: Expression
    is_mutable: bool = False


@dataclass(frozen=True, kw_only=True)
class DereferenceExpression(Expression):
    operand: Expression


@dataclass(frozen=True, kw_only=True)
class ErrorPropagationExpression(Expression):
    """`operand?`"""

    operand: Expression


@dataclass(frozen=True, kw_only=True)
class NegationExpression(Expression):
    operator: str
    """`-` or `!`."""
    operand: Expression


@dataclass(frozen=True, kw_only=True)
class ArithmeticOrLogicalExpression(Expression):
    operator: str
    left: Expression
    right: Expression


@dataclass(frozen=True, kw_only=True)
class ComparisonExpression(Expression):
    operator: str
    left: Expression
    right: Expression


@dataclass(frozen=True, kw_only=True)
class LazyBooleanExpression(Expression):
    operator: str
    """`&&` or `||`."""
    left: Expression
    right: Expression


@dataclass(frozen=True, kw_only=True)
class TypeCastExpression(Expression):
    """`operand as T`. Its type is `T`."""

    operand: Expression


@dataclass(frozen=True, kw_only=True)
class AssignmentExpression(Expression):
    left: Expression
    right: Expression


@dataclass(frozen=True, kw_only=True)
class CompoundAssignmentExpression(Expression):
    operator: str
    """Such as `+=`."""
    left: Expression
    right: Expression


@dataclass(frozen=True, kw_only=True)
class GroupedExpression(Expression):
    """`(expression)`"""

    expression: Expression


@dataclass(frozen=True, kw_only=True)
class ArrayExpression(Expression):
    """`[a, b]`, or `[value; length]` with the value as its one element."""

    elements: tuple[Expression, ...] = ()
    length: Expression | None = None


@dataclass(frozen=True, kw_only=True)
class AwaitExpression(Expression):
    """`operand.await`"""

    operand: Expression


@dataclass(frozen=True, kw_only=True)
class IndexExpression(Expression):
    operand: Expression
    index: Expression


@dataclass(frozen=True, kw_only=True)
class TupleExpression(Expression):
    elements: tuple[Expression, ...] = ()


@dataclass(frozen=True, kw_only=True)
class TupleIndexingExpression(Expression):
    """`operand.0`"""

    operand: Expression
    index: int
    declared_by: Type | None = None
    """The tuple struct, or the enum of the tuple variant, that declares the field. None for a tuple."""


@dataclass(frozen=True, kw_only=True)
class StructExpressionField(Node):
    """`name: value`, or `name` alone, whose value is then the variable `name`."""

    name: str
    value: Expression


@dataclass(frozen=True, kw_only=True)
class StructExpression(Expression):
    """`Path { name: value, ..base }`"""

    path: str
    refers_to: str | None = None
    fields: tuple[StructExpressionField, ...] = ()
    base: Expression | None = None


@dataclass(frozen=True, kw_only=True)
class CallExpression(Expression):
    function: Expression
    arguments: tuple[Expression, ...] = ()


@dataclass(frozen=True, kw_only=True)
class MethodCallExpression(Expression):
    receiver: Expression
    method: str
    arguments: tuple[Expression, ...] = ()
    refers_to: str | None = None
    """The path of the function it calls."""


@dataclass(frozen=True, kw_only=True)
class FieldExpression(Expression):
    """`operand.field`"""

    operand: Expression
    field: str
    declared_by: Type | None = None
    """The struct or union, or the enum of the variant, that declares the field."""


@dataclass(frozen=True, kw_only=True)
class ClosureExpression(Expression):
    parameters: tuple[Pattern, ...] = ()
    body: Expression


@dataclass(frozen=True, kw_only=True)
class ContinueExpression(Expression):
    label: str | None = None


@dataclass(frozen=True, kw_only=True)
class BreakExpression(Expression):
    label: str | None = None
    value: Expression | None = None


@dataclass(frozen=True, kw_only=True)
class RangeExpression(Expression):
    start: Expression | None = None
    end: Expression | None = None
    is_inclusive: bool = False
    """Whether it is written with `..=`."""


@dataclass(frozen=True, kw_only=True)
class ReturnExpression(Expression):
    value: Expression | None = None


@dataclass(frozen=True, kw_only=True)
class UnderscoreExpression(Expression):
    pass


@dataclass(frozen=True, kw_only=True)
class LetExpression(Expression):
    """`let pattern = scrutinee` in the condition of an `if` or a `while`."""

    pattern: Pattern
    scrutinee: Expression


@dataclass(frozen=True, kw_only=True)
class MacroInvocation(Node):
    path: str
    expansion: tuple[Node, ...] | None = None
    """The expanded body syntax, empty for an empty expansion, None if unavailable."""


@dataclass(frozen=True, kw_only=True)
class MacroExpression(MacroInvocation, Expression):
    pass


@dataclass(frozen=True, kw_only=True)
class MacroPattern(MacroInvocation, Pattern):
    pass


# ---------------------------------------------------------------- expressions with a block


class BlockModifier(Enum):
    ASYNC = "async"
    CONST = "const"
    UNSAFE = "unsafe"
    TRY = "try"


class ExpressionWithBlock(Expression):
    """Rust's expression-with-block syntax: a block, loop, if or match."""


@dataclass(frozen=True, kw_only=True)
class BlockExpression(ExpressionWithBlock):
    statements: tuple[Statement, ...] = ()
    final_expression: Expression | None = None
    """The expression it ends with, without a semicolon."""
    modifier: BlockModifier | None = None
    label: str | None = None

    @property
    def entries(self) -> tuple[Statement | Expression, ...]:
        """The statements followed by the tail expression, in written order."""
        return self.statements if self.final_expression is None else (*self.statements, self.final_expression)


@dataclass(frozen=True, kw_only=True)
class InfiniteLoopExpression(ExpressionWithBlock):
    """`loop { … }`"""

    body: BlockExpression
    label: str | None = None


@dataclass(frozen=True, kw_only=True)
class PredicateLoopExpression(ExpressionWithBlock):
    """`while condition { … }`, also with a `let` in the condition."""

    condition: Expression
    body: BlockExpression
    label: str | None = None


@dataclass(frozen=True, kw_only=True)
class IteratorLoopExpression(ExpressionWithBlock):
    """`for pattern in iterator { … }`"""

    pattern: Pattern
    iterator: Expression
    body: BlockExpression
    label: str | None = None


@dataclass(frozen=True, kw_only=True)
class IfExpression(ExpressionWithBlock):
    condition: Expression
    consequence: BlockExpression
    alternative: "BlockExpression | IfExpression | None" = None


@dataclass(frozen=True, kw_only=True)
class MatchArm(Node):
    pattern: Pattern
    guard: Expression | None = None
    expression: Expression


@dataclass(frozen=True, kw_only=True)
class MatchExpression(ExpressionWithBlock):
    scrutinee: Expression
    arms: tuple[MatchArm, ...] = ()


def is_return_statement(entry: Statement | Expression) -> bool:
    return isinstance(entry, ExpressionStatement) and isinstance(entry.expression, ReturnExpression)


def expression_of(entry: Statement | Expression) -> Expression | None:
    """The expression of an expression statement or a block tail."""
    if isinstance(entry, ExpressionStatement):
        return entry.expression
    return entry if isinstance(entry, Expression) else None


# ---------------------------------------------------------------- patterns


@dataclass(frozen=True, kw_only=True)
class LiteralPattern(Pattern):
    text: str


@dataclass(frozen=True, kw_only=True)
class IdentifierPattern(Pattern):
    name: str
    is_reference: bool = False
    """Whether it is written with `ref`."""
    is_mutable: bool = False
    """Whether it is written with `mut`."""
    subpattern: Pattern | None = None
    """The pattern after `@`."""


@dataclass(frozen=True, kw_only=True)
class WildcardPattern(Pattern):
    """`_`"""


@dataclass(frozen=True, kw_only=True)
class RestPattern(Pattern):
    """`..`"""


@dataclass(frozen=True, kw_only=True)
class RangePattern(Pattern):
    start: Pattern | None = None
    end: Pattern | None = None
    is_inclusive: bool = False
    """Whether it is written with `..=`."""


@dataclass(frozen=True, kw_only=True)
class ReferencePattern(Pattern):
    pattern: Pattern
    is_mutable: bool = False


@dataclass(frozen=True, kw_only=True)
class StructPatternField(Node):
    """`name: pattern`, or `name` alone, whose pattern then binds the name."""

    name: str
    pattern: Pattern


@dataclass(frozen=True, kw_only=True)
class StructPattern(Pattern):
    """`Path { name: pattern, .. }`. Its type is the type it takes apart."""

    path: str
    refers_to: str | None = None
    fields: tuple[StructPatternField, ...] = ()
    has_rest: bool = False
    """Whether it ends with `..`, which stands for the fields it does not name."""


@dataclass(frozen=True, kw_only=True)
class TupleStructPattern(Pattern):
    path: str
    refers_to: str | None = None
    elements: tuple[Pattern, ...] = ()


@dataclass(frozen=True, kw_only=True)
class TuplePattern(Pattern):
    elements: tuple[Pattern, ...] = ()


@dataclass(frozen=True, kw_only=True)
class GroupedPattern(Pattern):
    pattern: Pattern


@dataclass(frozen=True, kw_only=True)
class SlicePattern(Pattern):
    elements: tuple[Pattern, ...] = ()


@dataclass(frozen=True, kw_only=True)
class PathPattern(Pattern):
    path: str
    refers_to: str | None = None


@dataclass(frozen=True, kw_only=True)
class OrPattern(Pattern):
    """`a | b`"""

    alternatives: tuple[Pattern, ...] = ()
