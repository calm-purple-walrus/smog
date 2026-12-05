import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from smog import Codebase
from smog.infrastructure.cli import main
from smog_lean import lean
from smog_lean.domain.places import Place, Span

PACKAGE = Path(__file__).resolve().parents[2]
FIXTURES = PACKAGE / "tests" / "fixtures"
pytestmark = pytest.mark.skipif(shutil.which("lake") is None, reason="needs Lake and the fixture toolchain")


@pytest.fixture
def project(tmp_path: Path) -> Path:
    return Path(shutil.copytree(FIXTURES / "workshop", tmp_path / "project", ignore=shutil.ignore_patterns(".lake")))


def test_counts_written_code_in_files_declarations_and_bodies(project: Path):
    source = (FIXTURES / "Measurements.lean").read_text()
    (project / "src/Main.lean").write_bytes(source.replace("\n", "\r\n").encode())
    model = lean(Codebase(project))
    module = next(m for m in model.modules if m.name == "Main")
    file = model.file(module.file)
    assert file.code_lines() == {1, 6, 7, 8, 10, 13, 15, 17, 18, 19, 20, 21, 22}
    assert model.lines_of_code(file) == 13
    assert [(d.name, model.lines_of_code(d.span), model.lines_of(d)) for d in module.declarations] == [
        ("short", 3, 1),
        ("steps", 3, 3),
        ("fact", 1, None),
        ("literal", 4, 4),
        ("another", 1, 1),
    ]
    short = module.declarations[0]
    assert model.lines_of(replace(short, body_span=None)) == 1
    assert model.lines_of(replace(short, name="missing")) is None
    assert all(d.elaborated_body is None for d in module.declarations)
    for comment in file.comments:
        assert model.lines_of_code(comment.span) == 0
    # A range wholly inside a multiline token, ending at column one of the following line.
    start, end = Place(file.path, 19), Place(file.path, 20)
    assert file.code_lines(Span(start, end)) == {19}
    assert file.code_lines(Span(start, start)) == set()


def test_long_proofs_policy_warns_only_above_50_body_lines(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    def proof(name: str, length: int) -> str:
        return f"theorem {name} : True := by\n" + "  skip\n" * (length - 2) + "  -- comment\n\n  trivial\n"

    long_statement = "theorem shortProof\n" + "    (_ : True)\n" * 51 + "    : True := by trivial\n"
    (project / "src/Main.lean").write_text(long_statement + proof("atLimit", 50) + proof("overLimit", 51))
    monkeypatch.chdir(tmp_path)
    policy = PACKAGE / "examples" / "long_proofs.py"
    assert main(["policy", "--json", f"--head={project}", str(policy)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["run_errors"] == []
    (entry,) = [entry for section in report["sections"] for entry in section["entries"]]
    assert entry["findings"] == [{"target": "Main::overLimit", "message": "Proof has 51 lines of code (limit 50)"}]
