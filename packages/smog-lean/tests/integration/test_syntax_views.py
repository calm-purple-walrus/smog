import json
import shutil
from pathlib import Path

import pytest

from smog import Codebase
from smog.infrastructure.cli import main
from smog_lean import lean
from smog_lean.domain import syntax as s
from smog_lean.domain.expressions import BinderKind

PACKAGE = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(shutil.which("lake") is None, reason="needs Lake and the fixture toolchain")


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    fixtures = PACKAGE / "tests" / "fixtures"
    root = tmp_path_factory.mktemp("syntax-project")
    shutil.copytree(fixtures / "workshop", root, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".lake"))
    shutil.copyfile(fixtures / "SyntaxViews.lean", root / "src/Main.lean")
    return root


def test_prefer_simp_only_policy_reports_only_the_two_written_calls(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.chdir(tmp_path)
    policy = PACKAGE / "examples" / "prefer_simp_only.py"
    assert main(["policy", "--json", f"--head={project}", str(policy)]) == 0
    report = json.loads(capsys.readouterr().out)
    (entry,) = [entry for section in report["sections"] for entry in section["entries"]]
    locations = [(f["target"], f["message"]) for f in entry["findings"]]
    source = (project / "src/Main.lean").read_text().splitlines()
    for name in ("bare", "withArgs"):
        line, text = next((i, t) for i, t in enumerate(source, 1) if t.startswith(f"theorem {name} "))
        assert (f"Main::{name}", f"Unrestricted simp at src/Main.lean:{line}:{text.index('by simp') + 4}") in locations
    assert len(locations) == 2


def test_named_fields_share_original_syntax(project: Path):
    model = lean(Codebase(project))
    module = next(m for m in model.modules if m.name == "Main")
    file = model.file(module.file)

    def text(node: s.SyntaxNode | None) -> str:
        assert node and node.span
        return file.text_of(node.span)

    commands = {c.name.token: c for c in module.commands if isinstance(c, s.DeclarationCommand) and c.name}
    sig = commands["terms"]
    implicit, instance, explicit = sig.binders
    assert isinstance(implicit, s.Binder) and implicit.binder_kind == BinderKind.IMPLICIT
    assert isinstance(instance, s.Binder) and instance.binder_kind == BinderKind.INSTANCE_IMPLICIT
    assert instance.names == () and text(instance.type) == "Inhabited α"
    assert isinstance(explicit, s.Binder) and [text(n) for n in explicit.names] == ["x", "y"]
    fun = next(d.written_body for d in model.definitions if d.name == "terms")
    assert isinstance(fun, s.Fun) and [text(n) for n in fun.binders] == ["k"]
    assert any(n is fun for n in sig.descendants())
    let = fun.body
    assert isinstance(let, s.Let) and text(let.value) == "k + 1"
    have = let.body
    assert isinstance(have, s.Have) and text(have.proof) == "x"
    match = have.body
    assert isinstance(match, s.Match) and [text(n) for n in match.discriminants] == ["k", "next"]
    arm = match.alternatives[0]
    assert isinstance(arm, s.MatchAlternative) and text(arm.body) == "result"
    assert [[text(n) for n in row] for row in arm.pattern_groups] == [["0", "_"]]
    cases = next(d.written_body for d in model.definitions if d.name == "cases")
    assert isinstance(cases, s.Fun) and len(cases.alternatives) == 2 and cases.body is None

    proofs = {t.name: t.written_body for t in model.theorems}
    steps = proofs["steps"]
    assert isinstance(steps, s.By)
    tactic_have, then_all = steps.sequence.tactics
    assert isinstance(tactic_have, s.Have) and tactic_have.body is None and isinstance(tactic_have.proof, s.By)
    (inner,) = tactic_have.proof.sequence.tactics
    assert isinstance(inner, s.Simp) and inner.only and [text(a) for a in inner.arguments] == ["unwrap"]
    assert isinstance(then_all, s.ThenAll) and text(then_all.first) == "constructor"
    assert isinstance(then_all.then, s.First)
    assert [text(branch.tactics[0]) for branch in then_all.then.alternatives] == ["exact h", "trivial"]

    locations = proofs["locations"]
    assert isinstance(locations, s.By)
    simp, all_goals = locations.sequence.tactics
    assert isinstance(simp, s.Simp) and text(simp.location) == "at h"
    assert isinstance(all_goals, s.AllGoals) and text(all_goals.sequence.tactics[0]) == "exact h"
    custom = proofs["custom"]
    assert isinstance(custom, s.By)
    (call,) = custom.sequence.tactics
    assert type(call) is s.SyntaxNode and text(call) == "tidyIt"

    outer, discharger = (n for n in module.commands[-1].descendants() if isinstance(n, s.Simp))
    assert not outer.only and discharger.only
    library = next(m for m in model.modules if m.name == "Demo.Model")
    tagged = next(
        c for c in library.commands if isinstance(c, s.DeclarationCommand) and c.name and c.name.token == "unwrap"
    )
    assert any(n.kind == "Lean.Parser.Attr.simp" for n in tagged.modifiers.descendants())
    assert not any(isinstance(n, s.Simp) for n in tagged.descendants())


def test_declaration_and_syntax_binders_agree(project: Path) -> None:
    model = lean(Codebase(project))
    declaration = next(d for d in model.definitions if d.name == "binderKinds")
    module = model.module_of(declaration)
    file = model.file(module.file)
    command = next(
        c for c in module.commands if isinstance(c, s.DeclarationCommand) and c.name and c.name.token == "binderKinds"
    )
    expected = [
        (BinderKind.IMPLICIT, ("α",), "{α : Type}"),
        (BinderKind.STRICT_IMPLICIT, ("β",), "⦃β : Type⦄"),
        (BinderKind.INSTANCE_IMPLICIT, (), "[Inhabited α]"),
        (BinderKind.INSTANCE_IMPLICIT, ("inst",), "[inst : Inhabited β]"),
        (BinderKind.EXPLICIT, ("x", "y"), "(x y : α)"),
    ]
    for summary, node, (kind, names, source) in zip(declaration.binders, command.binders, expected, strict=True):
        assert isinstance(node, s.Binder)
        assert summary.kind == node.binder_kind == kind
        assert summary.names == tuple(n.token for n in node.names) == names
        assert summary.span == node.span
        assert file.text_of(summary.span) == source
