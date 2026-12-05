import json
import shutil
import subprocess
from pathlib import Path

import pytest

import smog_lean
from smog import Codebase
from smog.infrastructure.cli import main


@pytest.mark.skipif(shutil.which("lake") is None, reason="needs Lake and the fixture toolchain")
def test_public_model_types(tmp_path: Path) -> None:
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "workshop"
    project = tmp_path / "workshop"
    shutil.copytree(fixture, project, ignore=shutil.ignore_patterns(".lake"))
    model = smog_lean.lean(Codebase(project), bodies=True)
    assert type(model) is smog_lean.Lean
    assert type(model.modules[0]) is smog_lean.Module
    assert type(model.files[0]) is smog_lean.File
    assert {type(decl) for decl in model.declarations} == {
        smog_lean.Axiom,
        smog_lean.Class,
        smog_lean.Constructor,
        smog_lean.Definition,
        smog_lean.Field,
        smog_lean.Inductive,
        smog_lean.Instance,
        smog_lean.Structure,
        smog_lean.Theorem,
    }
    theorem = next(t for t in model.theorems if t.name == "implicitProof")
    assert smog_lean.Declaration in type(theorem).__mro__
    assert type(theorem.span) is smog_lean.Span
    assert type(theorem.place) is smog_lean.Place
    assert isinstance(theorem.written_body, smog_lean.syntax.By)
    assert isinstance(theorem.elaborated_type, smog_lean.expressions.Forall)


@pytest.mark.skipif(shutil.which("lake") is None, reason="needs Lake and the fixture toolchain")
def test_dependency_policy_reports_direct_type_and_body_uses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    package = Path(__file__).resolve().parents[2]
    fixtures = package / "tests" / "fixtures"
    project = tmp_path / "project"
    shutil.copytree(fixtures / "workshop", project, ignore=shutil.ignore_patterns(".lake"))
    shutil.copyfile(fixtures / "Dependencies.lean", project / "src/Main.lean")
    monkeypatch.chdir(tmp_path)
    policy = package / "examples" / "audit_unwrap_dependencies.py"
    assert main(["policy", "--json", f"--head={project}", str(policy)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["run_errors"] == []
    (entry,) = [entry for section in report["sections"] for entry in section["entries"]]
    assert sorted((f["target"], f["message"]) for f in entry["findings"]) == [
        ("Main::explicitProof", "Body depends directly on Probe.unwrap"),
        ("Main::implicitProof", "Body depends directly on Probe.unwrap"),
        ("Main::typeOnly", "Type depends directly on Probe.unwrap"),
        ("Main::valueOnly", "Body depends directly on Probe.unwrap"),
    ]


@pytest.mark.skipif(shutil.which("lake") is None, reason="needs Lake and the fixture toolchain")
def test_policy_and_gate_read_each_revisions_proof(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "workshop"
    package = tmp_path / "project"
    shutil.copytree(fixture, package, ignore=shutil.ignore_patterns(".lake"))
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    subprocess.run(["git", "add", "project"], check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Smog",
            "-c",
            "user.email=smog@example.org",
            "-c",
            "commit.gpgSign=false",
            "commit",
            "-qm",
            "base",
        ],
        check=True,
    )

    # Main's proof stays 'by simp'. Its dependency changes in the imported module.
    source = package / "src/Demo/Model.lean"
    source.write_text(source.read_text().replace("theorem unwrap ", "theorem unwrapAfter "))
    script = tmp_path / "proof_policy.py"
    script.write_text("""
from smog import Block, Warn, gate, policy
from smog_lean import lean

def proof(codebase):
    return next(t for t in lean(codebase, "project", bodies=True).theorems if t.module == "Main")

@policy
def audit_proof(codebase):
    t = proof(codebase)
    if "Probe.unwrapAfter" in t.elaborated_body.used_constants():
        yield Warn(t, "uses the renamed simp lemma")

@gate
def dependencies(base, head):
    before, after = proof(base), proof(head)
    old, new = before.elaborated_body.used_constants(), after.elaborated_body.used_constants()
    if before == after and old - new == {"Probe.unwrap"} and new - old == {"Probe.unwrapAfter"}:
        yield Block(after, "proof dependency changed from Probe.unwrap to Probe.unwrapAfter")
""")
    assert main(["--json", "--base=HEAD", "--head=.", str(script)]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["run_errors"] == []
    findings = {entry["kind"]: entry["findings"] for section in report["sections"] for entry in section["entries"]}
    assert findings == {
        "policy": [{"target": "Main::implicitProof", "message": "uses the renamed simp lemma"}],
        "gate": [
            {
                "target": "Main::implicitProof",
                "message": "proof dependency changed from Probe.unwrap to Probe.unwrapAfter",
            }
        ],
    }
