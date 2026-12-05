from dataclasses import FrozenInstanceError, replace

import pytest

from smog import Warn
from smog.domain.errors import DomainError
from smog.domain.paths import CodebasePath
from smog_lean.domain.lean import (
    Attribute,
    Axiom,
    Binder,
    BinderKind,
    Class,
    Constructor,
    Definition,
    Field,
    File,
    Inductive,
    Instance,
    Lean,
    Module,
    Structure,
    Theorem,
    Visibility,
)
from smog_lean.domain.places import Place, Span
from smog_lean.domain.syntax import SyntaxForm, SyntaxNode

FILE = CodebasePath("src/Base.lean")


def span(first: int, last: int) -> Span:
    return Span(Place(FILE, first), Place(FILE, last, 30))


def test_targets_match_across_revisions_by_kind_module_and_qualified_name():
    theorem = Theorem(module="Base", within="Probe", name="«a.b»", span=span(1, 2))
    moved = replace(theorem, span=span(5, 7), documentation="Changed")
    assert str(theorem) == "Base::Probe.«a.b»"
    assert len({theorem, moved}) == 1
    assert theorem != replace(theorem, module="Other")
    assert theorem != replace(theorem, within="")
    assert theorem != Definition(module="Base", within="Probe", name="«a.b»", span=span(1, 2))
    with pytest.raises(FrozenInstanceError):
        theorem.name = "changed"  # pyright: ignore[reportAttributeAccessIssue]


def test_inductive_rule_can_report_the_type_or_an_individual_constructor():
    a = Constructor(module="Base", within="N.T", name="a", span=span(2, 2), field_count=0)
    b = replace(a, name="b", span=span(3, 3), field_count=2)
    t = Inductive(module="Base", within="N", name="T", span=span(1, 3), constructors=(a, b), is_recursive=True)
    x = Field(module="Base", within="S", name="x", span=span(5, 5))
    s = Structure(module="Base", name="S", span=span(4, 5), fields=(x,))
    y = replace(x, within="C", span=span(7, 7))
    c = Class(module="Base", name="C", span=span(6, 7), fields=(y,))
    project = Lean(modules=(Module(name="Base", file=FILE, items=(t, s, c)),))
    assert project.declarations == (t, a, b, s, x, c, y)
    assert project.inductives == (t,)
    assert project.constructors == (a, b)
    assert project.module_of(replace(b, span=span(20, 20))) is project.modules[0]
    with pytest.raises(DomainError):
        project.module_of(replace(b, name="absent"))
    assert project.structures == (s,)
    assert project.classes == (c,)
    assert project.fields == (x, y)
    assert t.parameter_count is None
    warnings = [Warn(i, "too many constructors") for i in project.inductives if len(i.constructors) > 1]
    assert warnings[0].target is t
    assert Warn(b, "too many fields").target.path == "Base::N.T.b"


def test_written_metadata_and_an_instance_without_a_written_name():
    attr = Attribute(name="simp", span=span(1, 1))
    binder = Binder(names=("α", "β"), kind=BinderKind.IMPLICIT, span=span(3, 3))
    theorem = Theorem(
        module="Base",
        name="t",
        span=span(1, 5),
        name_span=span(2, 2),
        type_span=span(4, 4),
        body_span=span(5, 5),
        attributes=(attr,),
        binders=(binder,),
        visibility=Visibility.PRIVATE,
    )
    instance = Instance(module="Base", name="instC", span=span(6, 6))
    axiom = Axiom(module="Base", name="p", span=span(7, 7))
    definition = Definition(module="Base", name="d", span=span(8, 8), keyword="abbrev")
    m = Module(name="Base", file=FILE, items=(theorem, instance, axiom, definition))
    project = Lean(modules=(m,))
    assert project.theorems[0].place == Place(FILE, 2)
    assert project.instances[0].place == Place(FILE, 6)
    assert project.axioms == (axiom,)
    assert project.definitions == (definition,)
    with pytest.raises(DomainError):
        replace(theorem, span=span(2, 5))
    with pytest.raises(DomainError):
        replace(theorem, name_span=Span(theorem.span.end, theorem.span.end))


def test_written_fragments_and_explicit_locations_must_agree() -> None:
    typ = SyntaxNode(kind="ident", form=SyntaxForm.IDENT, token="True", span=span(2, 2))
    body = replace(typ, token="trivial", span=span(3, 3))
    theorem = Theorem(module="Base", name="t", span=span(1, 3), written_type=typ, written_body=body)
    located = replace(theorem, type_span=typ.span, body_span=body.span)
    with pytest.raises(DomainError, match="type_span differs from written_type.span"):
        replace(located, type_span=body.span)
    with pytest.raises(DomainError, match="body_span differs from written_body.span"):
        replace(located, written_body=typ)
    with pytest.raises(DomainError, match="expected a nonempty span inside"):
        replace(theorem, written_body=replace(body, span=span(4, 4)))


def test_rejects_wrong_ownership_and_ambiguous_targets():
    ctor = Constructor(module="Base", within="T", name="mk", span=span(2, 2))
    t = Inductive(module="Base", name="T", span=span(1, 2), constructors=(ctor,))
    for invalid in (replace(ctor, within="S"), replace(ctor, module="Other"), replace(ctor, span=span(3, 3))):
        with pytest.raises(DomainError):
            replace(t, constructors=(invalid,))
    with pytest.raises(DomainError):
        replace(t, index_count=-1)
    with pytest.raises(DomainError):
        replace(ctor, field_count=-1)
    m = Module(name="Base", file=FILE, items=(t,))
    with pytest.raises(DomainError):
        replace(m, name="Other")
    with pytest.raises(DomainError):
        replace(m, file=CodebasePath("Other.lean"))
    with pytest.raises(DomainError):
        replace(m, items=(t, Definition(module="Base", within="T", name="mk", span=span(3, 3))))
    with pytest.raises(DomainError):
        Lean(modules=(m, m))
    f = File(path=FILE, text="")
    with pytest.raises(DomainError):
        Lean(modules=(), files=(f, f))
