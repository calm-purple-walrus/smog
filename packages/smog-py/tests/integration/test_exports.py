from pathlib import Path

import pytest

import smog_py
from smog.domain.codebase import Codebase
from smog.domain.errors import DomainError
from smog.infrastructure.cli import main
from smog_py import python


def test_public_model_types(tmp_path: Path) -> None:
    assert set(smog_py.__all__) == {
        "Class",
        "File",
        "Function",
        "Module",
        "Place",
        "Python",
        "Span",
        "python",
        "syntax",
    }
    (tmp_path / "example.py").write_text("class Example:\n    def run(self):\n        pass\n")
    project = python(Codebase(tmp_path))
    (function,) = project.functions
    assert type(project) is smog_py.Python
    assert type(project.modules[0]) is smog_py.Module
    assert type(project.files[0]) is smog_py.File
    assert type(project.classes[0]) is smog_py.Class
    assert type(function) is smog_py.Function
    assert type(function.place) is smog_py.Place
    assert type(function.span) is smog_py.Span
    assert function.body is not None and type(function.body.statements[0]) is smog_py.syntax.Pass


def test_public_reader_uses_codebase_relative_roots_and_shares_cached_reads(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src/main.py").write_text("import helpers\n")
    (tmp_path / "shared").mkdir()
    (tmp_path / "shared/helpers.py").touch()
    codebase = Codebase(tmp_path)

    default = python(codebase)
    assert default is python(codebase, (".",))
    assert [module.name for module in default.modules] == ["shared.helpers", "src.main"]

    src = python(codebase, source_roots="src")
    assert src is python(codebase, ("./src",))
    assert [module.name for module in src.modules] == ["main"]
    assert src.import_references[0].matches == ()

    both = python(codebase, source_roots=("src", "shared"))
    (reference,) = both.import_references
    assert [module.name for module in reference.matches] == ["helpers"]
    with pytest.raises(DomainError):
        python(codebase, ("../outside",))


def test_smog_policy_can_report_a_python_import(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    head = tmp_path / "head"
    head.mkdir()
    (head / "main.py").write_text("import legacy\n")
    script = tmp_path / "policy.py"
    script.write_text(
        "from smog import Warn, policy\n"
        "from smog_py import python\n"
        "\n"
        "@policy\n"
        "def legacy_imports(codebase):\n"
        "    for ref in python(codebase).import_references:\n"
        "        if ref.requested == 'legacy':\n"
        "            yield Warn(ref.source, f'legacy import at {ref.statement.span}')\n"
    )
    status = main(["policy", "--full", f"--head={head}", str(script)])
    printed = capsys.readouterr()
    assert status == 0
    assert "legacy import at main.py:1" in printed.out


def test_function_length_policy_and_gate_distinguish_growth_from_line_shifts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    base, head = tmp_path / "base", tmp_path / "head"
    base.mkdir()
    head.mkdir()
    original = "def f():\n    return 1\n"
    (base / "app.py").write_text(original)
    (head / "app.py").write_text("\n\n" + original)
    script = tmp_path / "length.py"
    script.write_text("""
from smog import Block, Warn, gate, measurement, policy
from smog_py import python

@measurement
def length(codebase, function):
    return python(codebase).lines_of(function)

@policy
def long_functions(codebase):
    for function in python(codebase).functions:
        if length(codebase, function) > 1:
            yield Warn(function, "long function")

@gate
def functions_do_not_grow(base, head):
    for function in python(head).functions:
        before = length(base, function)
        after = length(head, function)
        if before is not None and after > before:
            yield Block(function, f"grew from {before} to {after} lines")
""")
    args = ["--full", f"--base={base}", f"--head={head}", str(script)]
    assert main(args) == 0
    assert "long function" not in capsys.readouterr().out

    (head / "app.py").write_text("\n\ndef f():\n    x = 1\n    return x\n")
    assert main(args) == 1
    output = capsys.readouterr().out
    assert "app.py::f" in output
    assert "long function" in output
    assert "grew from 1 to 2 lines" in output
