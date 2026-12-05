"""The syntax Lean parsed from a module, in source order."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum

from smog.domain.errors import DomainError
from smog_lean.domain.expressions import BinderKind
from smog_lean.domain.places import Span


class SyntaxForm(StrEnum):
    NODE = "node"
    IDENT = "ident"
    ATOM = "atom"
    MISSING = "missing"


@dataclass(frozen=True, slots=True, kw_only=True)
class SyntaxNode:
    """One parser node. The project's grammar supplies the kind, including for custom notation."""

    kind: str
    form: SyntaxForm
    span: Span | None
    token: str | None = None
    """Spelling of an identifier or atom."""
    children: tuple[SyntaxNode, ...] = ()

    def __post_init__(self) -> None:
        if self.children and self.form != SyntaxForm.NODE:
            raise DomainError(f"only a syntax node can have children, got {self.form}")
        if (self.token is not None) != (self.form in (SyntaxForm.ATOM, SyntaxForm.IDENT)):
            raise DomainError(f"expected a token spelling exactly for identifiers and atoms, got {self.form}")

    def descendants(self) -> Iterator[SyntaxNode]:
        """Visit nested nodes in preorder, starting with the first child."""
        pending = list(reversed(self.children))
        while pending:
            node = pending.pop()
            yield node
            pending.extend(reversed(node.children))


# Named fields refer to the same immutable nodes visited by descendants().
@dataclass(frozen=True, slots=True, kw_only=True, repr=False, eq=False)
class DeclarationCommand(SyntaxNode):
    modifiers: SyntaxNode
    declaration: SyntaxNode
    name: SyntaxNode | None
    binders: tuple[SyntaxNode, ...]


@dataclass(frozen=True, slots=True, kw_only=True, repr=False, eq=False)
class Binder(SyntaxNode):
    """A bracketed binder group in a declaration or term."""

    binder_kind: BinderKind
    names: tuple[SyntaxNode, ...]
    type: SyntaxNode | None


@dataclass(frozen=True, slots=True, kw_only=True, repr=False, eq=False)
class MatchAlternative(SyntaxNode):
    """Each pattern group is one comma-separated row on the left of the arrow."""

    pattern_groups: tuple[tuple[SyntaxNode, ...], ...]
    body: SyntaxNode


@dataclass(frozen=True, slots=True, kw_only=True, repr=False, eq=False)
class Fun(SyntaxNode):
    binders: tuple[SyntaxNode, ...]
    body: SyntaxNode | None
    alternatives: tuple[SyntaxNode, ...]


@dataclass(frozen=True, slots=True, kw_only=True, repr=False, eq=False)
class Match(SyntaxNode):
    discriminants: tuple[SyntaxNode, ...]
    alternatives: tuple[SyntaxNode, ...]


@dataclass(frozen=True, slots=True, kw_only=True, repr=False, eq=False)
class Let(SyntaxNode):
    declaration: SyntaxNode
    value: SyntaxNode
    body: SyntaxNode


@dataclass(frozen=True, slots=True, kw_only=True, repr=False, eq=False)
class Have(SyntaxNode):
    declaration: SyntaxNode
    proof: SyntaxNode
    body: SyntaxNode | None
    """Continuation of the term form. A have tactic has its continuation in the enclosing sequence."""


@dataclass(frozen=True, slots=True, kw_only=True, repr=False, eq=False)
class TacticSequence(SyntaxNode):
    tactics: tuple[SyntaxNode, ...]


@dataclass(frozen=True, slots=True, kw_only=True, repr=False, eq=False)
class By(SyntaxNode):
    sequence: TacticSequence


@dataclass(frozen=True, slots=True, kw_only=True, repr=False, eq=False)
class Simp(SyntaxNode):
    only: bool
    arguments: tuple[SyntaxNode, ...]
    """Written list entries, including reverse rewrites, erasures and the star argument."""
    location: SyntaxNode | None


@dataclass(frozen=True, slots=True, kw_only=True, repr=False, eq=False)
class First(SyntaxNode):
    alternatives: tuple[TacticSequence, ...]


@dataclass(frozen=True, slots=True, kw_only=True, repr=False, eq=False)
class AllGoals(SyntaxNode):
    sequence: TacticSequence


@dataclass(frozen=True, slots=True, kw_only=True, repr=False, eq=False)
class ThenAll(SyntaxNode):
    """Apply the second tactic to each goal produced by the first using <;>."""

    first: SyntaxNode
    then: SyntaxNode
