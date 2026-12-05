"""Recognize built-in parser productions as we assemble the written tree, children first."""

from typing import TypedDict, Unpack

from smog_lean.domain import syntax as s
from smog_lean.domain.expressions import BinderKind
from smog_lean.domain.places import Span
from smog_lean.domain.syntax import SyntaxNode


def code_tokens(roots: tuple[SyntaxNode, ...]) -> tuple[Span, ...]:
    """Collect written token spans. Lean parses documentation comments as syntax subtrees."""
    spans: list[Span] = []
    pending = list(reversed(roots))
    while pending:
        node = pending.pop()
        if node.kind in ("Lean.Parser.Command.docComment", "Lean.Parser.Command.moduleDoc"):
            continue
        if node.token and node.span is not None:
            spans.append(node.span)
        pending.extend(reversed(node.children))
    return tuple(spans)


class NodeFields(TypedDict):
    kind: str
    form: s.SyntaxForm
    span: Span | None
    token: str | None
    children: tuple[SyntaxNode, ...]


def _command(fields: NodeFields, modifiers: SyntaxNode, decl: SyntaxNode) -> s.DeclarationCommand:
    name = None
    binders: tuple[SyntaxNode, ...] = ()
    # An instance wraps its optional declaration identifier in an extra parser group.
    for part in decl.children:
        if part.kind in ("Lean.Parser.Command.declSig", "Lean.Parser.Command.optDeclSig") and part.children:
            binders = part.children[0].children
        for direct in part.children if part.kind == "null" else (part,):
            if direct.kind == "Lean.Parser.Command.declId" and direct.children:
                name = direct.children[0]
    return s.DeclarationCommand(**fields, modifiers=modifiers, declaration=decl, name=name, binders=binders)


_BINDERS = {
    "Lean.Parser.Term.explicitBinder": BinderKind.EXPLICIT,
    "Lean.Parser.Term.implicitBinder": BinderKind.IMPLICIT,
    "Lean.Parser.Term.strictImplicitBinder": BinderKind.STRICT_IMPLICIT,
    "Lean.Parser.Term.instBinder": BinderKind.INSTANCE_IMPLICIT,
}


def _term(fields: NodeFields) -> SyntaxNode:
    kind = fields["kind"]
    children = fields["children"]
    if kind in _BINDERS and len(children) >= 4:
        names, annotation = children[1:3]
        if _BINDERS[kind] == BinderKind.INSTANCE_IMPLICIT:
            return s.Binder(**fields, binder_kind=_BINDERS[kind], names=names.children[:1], type=annotation)
        return s.Binder(
            **fields,
            binder_kind=_BINDERS[kind],
            names=names.children,
            type=annotation.children[-1] if annotation.children else None,
        )

    match kind, children:
        case (("Lean.Parser.Term.byTactic" | "Lean.Parser.Term.byTactic'"), (_, s.TacticSequence() as seq)):
            return s.By(**fields, sequence=seq)
        case "Lean.Parser.Term.fun", (_, SyntaxNode(kind="Lean.Parser.Term.basicFun", children=(binders, _, _, body))):
            return s.Fun(**fields, binders=binders.children, body=body, alternatives=())
        case "Lean.Parser.Term.fun", (_, SyntaxNode(kind="Lean.Parser.Term.matchAlts", children=(arms,))):
            return s.Fun(**fields, binders=(), body=None, alternatives=arms.children)
        case "Lean.Parser.Term.matchAlt", (_, groups, _, body):
            return s.MatchAlternative(
                **fields, pattern_groups=tuple(g.children[::2] for g in groups.children[::2]), body=body
            )
        case "Lean.Parser.Term.match", (
            _,
            _,
            _,
            discrs,
            _,
            SyntaxNode(kind="Lean.Parser.Term.matchAlts", children=(arms,)),
        ):
            # A discriminant can introduce an equation name before its term.
            terms = discrs.children[::2]
            if all(len(d.children) == 2 and d.kind == "Lean.Parser.Term.matchDiscr" for d in terms):
                return s.Match(**fields, discriminants=tuple(d.children[1] for d in terms), alternatives=arms.children)
        case (("Lean.Parser.Term.let" | "Lean.Parser.Term.have"), (_, _, decl, _, body)):
            value = _bound_value(decl)
            if value is not None:
                if kind == "Lean.Parser.Term.let":
                    return s.Let(**fields, declaration=decl, value=value, body=body)
                return s.Have(**fields, declaration=decl, proof=value, body=body)
        case _:
            pass
    return SyntaxNode(**fields)


def _bound_value(decl: SyntaxNode) -> SyntaxNode | None:
    match decl:
        case SyntaxNode(kind="Lean.Parser.Term.letDecl", children=(SyntaxNode(kind=kind, children=parts),)) if parts:
            if kind in ("Lean.Parser.Term.letIdDecl", "Lean.Parser.Term.letPatDecl", "Lean.Parser.Term.letEqnsDecl"):
                return parts[-1]
        case _:
            pass
    return None


def _tactic(fields: NodeFields) -> SyntaxNode:
    match fields["kind"], fields["children"]:
        case "Lean.Parser.Tactic.tacticSeq", (layout,):
            match layout.kind, layout.children:
                case "Lean.Parser.Tactic.tacticSeq1Indented", (items,):
                    return s.TacticSequence(**fields, tactics=items.children[::2])
                case "Lean.Parser.Tactic.tacticSeqBracketed", (_, items, _):
                    return s.TacticSequence(**fields, tactics=items.children[::2])
                case _:
                    return SyntaxNode(**fields)
        case "Lean.Parser.Tactic.simp", (_, _, _, only, args, location):
            entries = args.children[1].children[::2] if len(args.children) == 3 else ()
            return s.Simp(
                **fields,
                only=any(n.token == "only" for n in only.children),
                arguments=entries,
                location=next(iter(location.children), None),
            )
        case "Lean.Parser.Tactic.tacticHave__", (_, _, decl):
            value = _bound_value(decl)
            if value is not None:
                return s.Have(**fields, declaration=decl, proof=value, body=None)
        case "Lean.Parser.Tactic.allGoals", (_, s.TacticSequence() as seq):
            return s.AllGoals(**fields, sequence=seq)
        case "Lean.Parser.Tactic.first", (_, branches):
            alternatives: list[s.TacticSequence] = []
            for branch in branches.children:
                match branch.children:
                    case (_, s.TacticSequence() as seq):
                        alternatives.append(seq)
                    case _:
                        return SyntaxNode(**fields)
            return s.First(**fields, alternatives=tuple(alternatives))
        case "Lean.Parser.Tactic.«tactic_<;>_»", (lhs, _, rhs):
            return s.ThenAll(**fields, first=lhs, then=rhs)
        case _:
            pass
    return SyntaxNode(**fields)


def written_node(**fields: Unpack[NodeFields]) -> SyntaxNode:
    if fields["form"] == s.SyntaxForm.NODE:
        kind = fields["kind"]
        if kind.startswith("Lean.Parser.Term."):
            return _term(fields)
        if kind.startswith("Lean.Parser.Tactic."):
            return _tactic(fields)
        if kind == "Lean.Parser.Command.declaration" and len(fields["children"]) == 2:
            modifiers, decl = fields["children"]
            return _command(fields, modifiers, decl)
    return SyntaxNode(**fields)
