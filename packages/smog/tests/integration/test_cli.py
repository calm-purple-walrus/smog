"""The `smog` command, run on repositories and folders of its own."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from smog.infrastructure.cli import main
from tests.test_support.git import GitRepository

SCRIPT = """
from smog import Block, Warn, files, gate, measurement, policy


@measurement
def lines(codebase, file):
    return file.lines


@measurement(always_print=True)
def total(codebase):
    return sum(lines(codebase, file) for file in files(codebase))


@policy
def files_are_short(codebase):
    for file in files(codebase):
        if lines(codebase, file) > 2:
            yield Warn(file, f"{file.lines} lines")


@policy
def files_are_not_long(codebase):
    for file in files(codebase):
        if lines(codebase, file) > 4:
            yield Block(file, f"{file.lines} lines")


@policy
def codebase_is_small(codebase):
    if total(codebase) > 100:
        yield Block(codebase, f"{total(codebase)} lines")


@gate
def files_do_not_grow(base, head):
    if total(head) > total(base) + 100:
        yield Block(head, "much more")
    old_files = {file.path: file for file in files(base)}
    for file in files(head):
        old = old_files.get(file.path)
        if old is not None and lines(head, file) > lines(base, old):
            yield Block(file, f"{lines(base, old)} -> {lines(head, file)} lines")
"""


@pytest.fixture
def script(tmp_path: Path) -> str:
    """A smog script outside the codebase."""
    file = tmp_path / "script/smog.py"
    file.parent.mkdir()
    file.write_text(SCRIPT)
    return str(file)


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> GitRepository:
    """A repository with one commit on `main`, on the branch `feature`. Smog runs in it."""
    repository = GitRepository(tmp_path / "repository")
    repository.commit("first", {"src/a.rs": "1\n", "src/b.rs": "1\n2\n"})
    repository.git("branch", "--move", "main")
    repository.git("checkout", "--quiet", "-b", "feature")
    monkeypatch.chdir(repository.folder)
    return repository


def table(output: str) -> list[list[str]]:
    """The cells of each row of the printed results, the header first."""
    rows = [line for line in output.splitlines() if line.startswith(("┃", "│"))]
    return [[cell.strip() for cell in row[1:-1].replace("┃", "│").split("│")] for row in rows]


def findings(output: str) -> list[str]:
    """The nonempty finding sections, including their headers and the contributing rules."""
    return [
        line
        for line in output.splitlines()
        if line and not line.startswith(("┏", "┃", "┡", "│", "└", "✅ Blockers: none", "✅ Warnings: none"))
    ]


def test_policy_runs_every_policy_on_the_folder_as_it_is(
    repository: GitRepository, script: str, capsys: pytest.CaptureFixture[str]
) -> None:
    repository.write("src/new.rs", "1\n2\n3\n")
    assert main(["policy", script]) == 0
    output = capsys.readouterr().out
    assert table(output) == [["measurement", "target", "head"], ["total", "codebase", "6"]]
    assert findings(output) == ["⚠️ Warnings (1)", "  policy files_are_short", "    src/new.rs: 3 lines"]


def test_a_blocker_makes_smog_exit_with_1(
    repository: GitRepository, script: str, capsys: pytest.CaptureFixture[str]
) -> None:
    repository.write("src/a.rs", "1\n2\n3\n4\n5\n")
    assert main(["policy", script]) == 1
    assert findings(capsys.readouterr().out) == [
        "❌ Blockers (1)",
        "  policy files_are_not_long",
        "    src/a.rs: 5 lines",
        "⚠️ Warnings (1)",
        "  policy files_are_short",
        "    src/a.rs: 5 lines",
    ]


def test_gate_compares_the_folder_with_the_merge_base_of_main(
    repository: GitRepository, script: str, capsys: pytest.CaptureFixture[str]
) -> None:
    repository.commit("on the branch", {"src/a.rs": "1\n2\n"})
    repository.write("src/b.rs", "1\n2\n3\n")
    repository.git("checkout", "--quiet", "main")
    repository.commit("main moves on", {"src/a.rs": "1\n2\n3\n4\n"})
    repository.git("checkout", "--quiet", "feature")
    repository.write("src/b.rs", "1\n2\n3\n")

    assert main(["gate", script]) == 1
    output = capsys.readouterr().out
    assert table(output) == [["measurement", "target", "base", "head"], ["total", "codebase", "3", "5"]]
    assert findings(output) == [
        "❌ Blockers (2)",
        "  gate files_do_not_grow",
        "    src/a.rs: 1 -> 2 lines",
        "    src/b.rs: 2 -> 3 lines",
    ]


def test_on_main_gate_compares_the_folder_with_the_tip_of_main(
    repository: GitRepository, script: str, capsys: pytest.CaptureFixture[str]
) -> None:
    repository.git("checkout", "--quiet", "main")
    repository.commit("second", {"src/a.rs": "1\n2\n"})
    repository.write("src/a.rs", "1\n2\n3\n")
    assert main(["gate", script]) == 1
    assert findings(capsys.readouterr().out) == [
        "❌ Blockers (1)",
        "  gate files_do_not_grow",
        "    src/a.rs: 2 -> 3 lines",
    ]


def test_without_policy_or_gate_smog_runs_both(
    repository: GitRepository, script: str, capsys: pytest.CaptureFixture[str]
) -> None:
    repository.write("src/a.rs", "1\n2\n3\n")
    assert main([script]) == 1
    output = capsys.readouterr().out
    assert table(output) == [["measurement", "target", "base", "head"], ["total", "codebase", "3", "5"]]
    assert findings(output) == [
        "❌ Blockers (1)",
        "  gate files_do_not_grow",
        "    src/a.rs: 1 -> 3 lines",
        "⚠️ Warnings (1)",
        "  policy files_are_short",
        "    src/a.rs: 3 lines",
    ]


def test_head_and_base_may_be_revisions(
    repository: GitRepository, script: str, capsys: pytest.CaptureFixture[str]
) -> None:
    second = repository.commit("second", {"src/a.rs": "1\n2\n3\n"})
    repository.commit("third", {"src/a.rs": "1\n"})
    repository.write("src/a.rs", "1\n2\n3\n4\n5\n6\n")

    assert main(["policy", f"--head={second}", script]) == 0
    assert findings(capsys.readouterr().out) == ["⚠️ Warnings (1)", "  policy files_are_short", "    src/a.rs: 3 lines"]
    # The base of a head that is a revision is its merge base with main.
    assert main(["gate", "--head", second, script]) == 1
    assert findings(capsys.readouterr().out) == [
        "❌ Blockers (1)",
        "  gate files_do_not_grow",
        "    src/a.rs: 1 -> 3 lines",
    ]
    assert main(["gate", "--head=feature", f"--base={second}", script]) == 0
    assert table(capsys.readouterr().out)[1] == ["total", "codebase", "5", "3"]
    assert main(["gate", "--base=feature", script]) == 1
    assert findings(capsys.readouterr().out) == [
        "❌ Blockers (1)",
        "  gate files_do_not_grow",
        "    src/a.rs: 1 -> 6 lines",
    ]


def test_the_folders_of_exported_revisions_are_removed(
    repository: GitRepository, script: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temporary))
    assert main(["--head=feature", script]) == 0
    assert list(temporary.iterdir()) == []
    assert len(repository.git("worktree", "list").splitlines()) == 1
    assert repository.git("status", "--porcelain") == ""


def test_a_codebase_may_be_a_folder_inside_a_repository(
    repository: GitRepository, script: str, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repository.write("src/a.rs", "1\n2\n3\n")
    repository.write("other/big.rs", "1\n2\n3\n4\n5\n")
    monkeypatch.chdir(repository.folder / "src")
    assert main([script]) == 1
    assert findings(capsys.readouterr().out) == [
        "❌ Blockers (1)",
        "  gate files_do_not_grow",
        "    a.rs: 1 -> 3 lines",
        "⚠️ Warnings (1)",
        "  policy files_are_short",
        "    a.rs: 3 lines",
    ]


def test_outside_git_policy_runs_and_gate_fails_without_a_base(
    tmp_path: Path, script: str, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    for folder, text in (("base", "1\n"), ("head", "1\n2\n3\n")):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "a.rs").write_text(text)
    monkeypatch.chdir(tmp_path / "head")

    assert main(["policy", script]) == 0
    assert findings(capsys.readouterr().out) == ["⚠️ Warnings (1)", "  policy files_are_short", "    a.rs: 3 lines"]
    for arguments in (["gate", script], [script]):
        assert main(arguments) == 2
        printed = capsys.readouterr()
        assert printed.out == "" and "not a git repository" in printed.err

    monkeypatch.chdir(tmp_path)
    assert main(["gate", "--head=head/", "--base=base/", script]) == 1
    output = capsys.readouterr().out
    assert table(output) == [["measurement", "target", "base", "head"], ["total", "codebase", "1", "3"]]
    assert findings(output) == ["❌ Blockers (1)", "  gate files_do_not_grow", "    a.rs: 1 -> 3 lines"]


def test_the_filter_all_prints_every_result_and_what_passed(
    repository: GitRepository, script: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["policy", "--filter=all", script]) == 0
    output = capsys.readouterr().out
    assert table(output) == [
        ["measurement", "target", "head"],
        ["lines", "src/a.rs", "1"],
        ["lines", "src/b.rs", "2"],
        ["total", "codebase", "3"],
    ]
    assert findings(output) == [
        "✅ Passed (3)",
        "  policy files_are_short",
        "  policy files_are_not_long",
        "  policy codebase_is_small",
    ]


def test_a_policy_that_fails_with_an_error_makes_smog_exit_with_1(
    repository: GitRepository, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "smog.py").write_text(
        "from smog import policy, pull_requests\n\n\n"
        "@policy\ndef fails(codebase):\n    raise ValueError('no')\n\n\n"
        "@policy\ndef has_no_origin(codebase):\n    return [pull_requests(codebase)]\n"
    )
    assert main(["policy", str(tmp_path / "smog.py")]) == 1
    output = findings(capsys.readouterr().out)
    assert output[:4] == ["❌ Errors (2)", "  policy fails", "    ValueError: no", "  policy has_no_origin"]
    assert output[4].startswith("    GitError: ")


def test_a_run_that_cannot_start_exits_with_2_and_says_why(
    repository: GitRepository, script: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["policy", str(tmp_path / "missing.py")]) == 2
    assert "missing.py could not be read" in capsys.readouterr().err
    (tmp_path / "broken.py").write_text("import nothing_of_this_name\n")
    assert main([str(tmp_path / "broken.py")]) == 2
    assert "ModuleNotFoundError" in capsys.readouterr().err
    assert main(["policy", "--head=no-such-branch", script]) == 2
    printed = capsys.readouterr()
    assert printed.out == "" and "smog: no-such-branch is not a commit" in printed.err
    assert main(["gate", "--base=-x", script]) == 2
    assert "'-x' is not a revision" in capsys.readouterr().err


def test_arguments_that_smog_does_not_take_are_refused(script: str, capsys: pytest.CaptureFixture[str]) -> None:
    for arguments in ([], ["policy"], ["policy", "--base=main", script], ["gate", "--unknown", script]):
        with pytest.raises(SystemExit) as raised:
            main(arguments)
        assert raised.value.code == 2
        assert "smog gate [--head=<folder or revision>] [--base=<folder or revision>]" in capsys.readouterr().err


def test_the_smog_command_is_installed(repository: GitRepository, script: str) -> None:
    command = Path(sys.executable).parent / "smog"
    repository.write("src/a.rs", "1\n2\n3\n4\n5\n")
    ran = subprocess.run([str(command), "policy", script], capture_output=True, text=True, check=False)
    assert ran.returncode == 1
    assert "❌ Blockers (1)\n  policy files_are_not_long\n    src/a.rs: 5 lines" in ran.stdout
    assert ran.stdout.endswith("\n\n")


def test_a_script_in_the_codebase_with_modules_beside_it_adds_no_file_to_the_codebase(
    repository: GitRepository, capsys: pytest.CaptureFixture[str]
) -> None:
    repository.commit(
        "tools",
        {
            "tools/smog.py": (
                "from smog import Warn, files, policy\nfrom limits_of_this_test import LIMIT\n\n\n"
                "@policy\ndef every_file(codebase):\n"
                "    import messages_of_this_test\n\n"
                "    for file in files(codebase):\n"
                "        yield Warn(file, messages_of_this_test.MESSAGE + str(LIMIT))\n"
            ),
            "tools/limits_of_this_test.py": "LIMIT = 7\n",
            "tools/messages_of_this_test.py": "MESSAGE = 'seen '\n",
        },
    )
    assert main(["tools/smog.py"]) == 0
    assert findings(capsys.readouterr().out) == [
        "⚠️ Warnings (5)",
        "  policy every_file",
        "    src/a.rs: seen 7",
        "    src/b.rs: seen 7",
        "    tools/limits_of_this_test.py: seen 7",
        "    tools/messages_of_this_test.py: seen 7",
        "    tools/smog.py: seen 7",
    ]
    assert repository.git("status", "--porcelain") == ""


def test_the_base_of_a_head_that_is_a_revision_is_the_merge_base_of_that_revision_with_main(
    repository: GitRepository, script: str, capsys: pytest.CaptureFixture[str]
) -> None:
    repository.git("checkout", "--quiet", "main")
    repository.commit("main moves on", {"src/a.rs": "1\n2\n"})
    repository.git("checkout", "--quiet", "-b", "later")
    repository.commit("on later", {"src/a.rs": "1\n2\n3\n"})
    # Checked out is `feature`, whose merge base with main has one line in the file.
    repository.git("checkout", "--quiet", "feature")
    assert main(["gate", "--head=later", script]) == 1
    assert findings(capsys.readouterr().out) == [
        "❌ Blockers (1)",
        "  gate files_do_not_grow",
        "    src/a.rs: 2 -> 3 lines",
    ]


def test_the_base_of_a_head_that_is_another_folder_is_of_the_repository_that_head_is_in(
    repository: GitRepository, script: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = GitRepository(tmp_path / "other")
    first = other.commit("first", {"src/a.rs": "1\n2\n3\n"})
    other.git("branch", "--move", "main")
    other.commit("second", {"src/a.rs": "1\n2\n3\n4\n"})
    other.write("src/a.rs", "1\n2\n3\n4\n5\n")
    blocked = ["❌ Blockers (1)", "  gate files_do_not_grow"]

    assert main(["gate", f"--head={other.folder}", script]) == 1
    assert findings(capsys.readouterr().out) == [*blocked, "    src/a.rs: 4 -> 5 lines"]
    # This commit is none of the repository that Smog runs in.
    assert main(["gate", f"--head={other.folder}", f"--base={first}", script]) == 1
    assert findings(capsys.readouterr().out) == [*blocked, "    src/a.rs: 3 -> 5 lines"]


def test_without_its_base_a_run_calls_no_policy(
    repository: GitRepository, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "smog.py").write_text(
        "from smog import Block, policy\n\n\n"
        "@policy\ndef called(codebase):\n    print('called')\n    yield Block(codebase, 'no')\n"
    )
    assert main(["--base=no-such-branch", str(tmp_path / "smog.py")]) == 2
    printed = capsys.readouterr()
    assert printed.out == "" and "no-such-branch is not a commit" in printed.err
    assert main([str(tmp_path / "smog.py")]) == 1
    assert capsys.readouterr().out.startswith("called\n")


def test_an_empty_name_is_neither_a_folder_nor_a_revision(
    repository: GitRepository, script: str, capsys: pytest.CaptureFixture[str]
) -> None:
    repository.write("src/a.rs", "1\n2\n3\n")
    for arguments in (["gate", "--base=", script], ["gate", "--head=", script], ["policy", "--head", "", script]):
        assert main(arguments) == 2
        printed = capsys.readouterr()
        assert printed.out == "" and "'' is not a revision" in printed.err


def test_a_name_that_is_a_folder_and_a_revision_is_the_folder(
    repository: GitRepository, script: str, capsys: pytest.CaptureFixture[str]
) -> None:
    repository.write("main/src/a.rs", "1\n2\n3\n4\n5\n")
    assert main(["policy", "--head=main", script]) == 1
    assert "❌ Blockers (1)\n  policy files_are_not_long\n    src/a.rs: 5 lines" in capsys.readouterr().out


def test_json_preserves_both_revisions_and_the_gate_finding(
    repository: GitRepository, script: str, capsys: pytest.CaptureFixture[str]
) -> None:
    repository.write("src/a.rs", "1\n2\n3\n")
    assert main(["gate", "--json", "--base", "main", script]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["exit_code"] == 1
    assert data["measurements"] == [
        {
            "measurement": "total",
            "target": {"type": "Codebase", "path": ".", "label": "codebase"},
            "base": 3,
            "head": 5,
        }
    ]
    (gate,) = data["sections"]["blockers"]
    assert gate["name"] == "files_do_not_grow"
    assert gate["kind"] == "gate"
    assert gate["findings"] == [
        {
            "target": {"type": "File", "path": "src/a.rs", "label": "src/a.rs"},
            "message": "1 -> 3 lines",
        }
    ]


def test_json_separates_script_output_and_preserves_warnings_and_load_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    script = tmp_path / "broken.py"
    script.write_text(
        "import logging\nprint('policy chatter')\nlogging.warning('reader warning')\nraise ValueError('broken')"
    )
    assert main(["policy", "--json", str(script)]) == 2
    output = capsys.readouterr()
    assert "policy chatter" in output.err
    data = json.loads(output.out)
    assert data["exit_code"] == 2
    assert "broken" in data["error"]
    assert data["log_warnings"] == ["reader warning"]


def test_json_stdout_is_parseable_even_when_a_policy_writes_to_the_terminal(tmp_path: Path) -> None:
    script = tmp_path / "noisy.py"
    script.write_text(
        "import os, subprocess, sys\n"
        "os.write(1, b'native message\\n')\n"
        "subprocess.run([sys.executable, '-c', \"print('child message')\"], check=True)\n"
    )
    ran = subprocess.run(
        [str(Path(sys.executable).parent / "smog"), "policy", "--json", str(script)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(ran.stdout)["exit_code"] == 0
    assert ran.stderr.splitlines() == ["native message", "child message"]


def test_json_measurement_values_keep_precision_and_structured_keys(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    script = tmp_path / "values.py"
    script.write_text("""
from smog import File, measurement, policy

@measurement
def evidence(code):
    return {File('café.rs', ''): [1 / 3, {'two', 'one'}, float('inf')]}

@policy
def check(code):
    evidence(code)
    return []
""")
    assert main(["policy", "--json", "--filter", "all", str(script)]) == 0
    data = json.loads(capsys.readouterr().out)
    (row,) = data["measurements"]
    (pair,) = row["head"]["entries"]
    assert pair["key"]["value"]["path"] == "café.rs"
    assert pair["value"] == [
        1 / 3,
        {"python_type": "set", "items": ["one", "two"]},
        {"python_type": "float", "display": "inf"},
    ]
