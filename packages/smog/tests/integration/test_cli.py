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
        if line and not line.startswith(("┏", "┃", "┡", "│", "└", "Smog ", "Full report: "))
    ]


def test_policy_runs_every_policy_on_the_folder_as_it_is(
    repository: GitRepository, script: str, capsys: pytest.CaptureFixture[str]
) -> None:
    repository.write("src/new.rs", "1\n2\n3\n")
    assert main(["policy", "--full", script]) == 0
    output = capsys.readouterr().out
    assert output.startswith("Smog passed")
    assert "✅" not in output
    assert table(output) == [["measurement", "target", "head"], ["total", "codebase", "6"]]
    assert findings(output) == ["⚠️ Warnings (1)", "    policy files_are_short", "        src/new.rs: 3 lines"]


def test_a_blocker_makes_smog_exit_with_1(
    repository: GitRepository, script: str, capsys: pytest.CaptureFixture[str]
) -> None:
    repository.write("src/a.rs", "1\n2\n3\n4\n5\n")
    assert main(["policy", "--full", script]) == 1
    assert findings(capsys.readouterr().out) == [
        "❌ Blockers (1)",
        "    policy files_are_not_long",
        "        src/a.rs: 5 lines",
        "⚠️ Warnings (1)",
        "    policy files_are_short",
        "        src/a.rs: 5 lines",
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

    assert main(["gate", "--full", script]) == 1
    output = capsys.readouterr().out
    assert table(output) == [["measurement", "target", "base", "head"], ["total", "codebase", "3", "5"]]
    assert findings(output) == [
        "❌ Blockers (2)",
        "    gate files_do_not_grow",
        "        src/a.rs: 1 -> 2 lines",
        "        src/b.rs: 2 -> 3 lines",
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
        "    gate files_do_not_grow",
        "        src/a.rs: 2 -> 3 lines",
    ]


def test_without_policy_or_gate_smog_runs_both(
    repository: GitRepository, script: str, capsys: pytest.CaptureFixture[str]
) -> None:
    repository.write("src/a.rs", "1\n2\n3\n")
    assert main(["--full", script]) == 1
    output = capsys.readouterr().out
    assert table(output) == [["measurement", "target", "base", "head"], ["total", "codebase", "3", "5"]]
    assert findings(output) == [
        "❌ Blockers (1)",
        "    gate files_do_not_grow",
        "        src/a.rs: 1 -> 3 lines",
        "⚠️ Warnings (1)",
        "    policy files_are_short",
        "        src/a.rs: 3 lines",
    ]


def test_head_and_base_may_be_revisions(
    repository: GitRepository, script: str, capsys: pytest.CaptureFixture[str]
) -> None:
    second = repository.commit("second", {"src/a.rs": "1\n2\n3\n"})
    repository.commit("third", {"src/a.rs": "1\n"})
    repository.write("src/a.rs", "1\n2\n3\n4\n5\n6\n")

    assert main(["policy", "--full", f"--head={second}", script]) == 0
    assert findings(capsys.readouterr().out) == [
        "⚠️ Warnings (1)",
        "    policy files_are_short",
        "        src/a.rs: 3 lines",
    ]
    # The base of a head that is a revision is its merge base with main.
    assert main(["gate", "--full", "--head", second, script]) == 1
    assert findings(capsys.readouterr().out) == [
        "❌ Blockers (1)",
        "    gate files_do_not_grow",
        "        src/a.rs: 1 -> 3 lines",
    ]
    assert main(["gate", "--full", "--head=feature", f"--base={second}", script]) == 0
    assert table(capsys.readouterr().out)[1] == ["total", "codebase", "5", "3"]
    assert main(["gate", "--full", "--base=feature", script]) == 1
    assert findings(capsys.readouterr().out) == [
        "❌ Blockers (1)",
        "    gate files_do_not_grow",
        "        src/a.rs: 1 -> 6 lines",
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
    assert repository.git("status", "--porcelain") == "?? .local/"


def test_a_codebase_may_be_a_folder_inside_a_repository(
    repository: GitRepository, script: str, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repository.write("src/a.rs", "1\n2\n3\n")
    repository.write("other/big.rs", "1\n2\n3\n4\n5\n")
    monkeypatch.chdir(repository.folder / "src")
    assert main(["--full", script]) == 1
    assert findings(capsys.readouterr().out) == [
        "❌ Blockers (1)",
        "    gate files_do_not_grow",
        "        a.rs: 1 -> 3 lines",
        "⚠️ Warnings (1)",
        "    policy files_are_short",
        "        a.rs: 3 lines",
    ]


def test_outside_git_policy_runs_and_gate_fails_without_a_base(
    tmp_path: Path, script: str, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    for folder, text in (("base", "1\n"), ("head", "1\n2\n3\n")):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "a.rs").write_text(text)
    monkeypatch.chdir(tmp_path / "head")

    assert main(["policy", "--full", script]) == 0
    assert findings(capsys.readouterr().out) == [
        "⚠️ Warnings (1)",
        "    policy files_are_short",
        "        a.rs: 3 lines",
    ]
    for arguments in (["gate", script], [script]):
        assert main(arguments) == 2
        printed = capsys.readouterr()
        assert printed.out == "" and "not a git repository" in printed.err

    monkeypatch.chdir(tmp_path)
    assert main(["gate", "--full", "--head=head/", "--base=base/", script]) == 1
    output = capsys.readouterr().out
    assert table(output) == [["measurement", "target", "base", "head"], ["total", "codebase", "1", "3"]]
    assert findings(output) == ["❌ Blockers (1)", "    gate files_do_not_grow", "        a.rs: 1 -> 3 lines"]


def test_the_filter_all_prints_every_result_and_what_passed(
    repository: GitRepository, script: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["policy", "--full", "--filter=all", script]) == 0
    output = capsys.readouterr().out
    assert table(output) == [
        ["measurement", "target", "head"],
        ["lines", "src/a.rs", "1"],
        ["lines", "src/b.rs", "2"],
        ["total", "codebase", "3"],
    ]
    assert findings(output) == [
        "Passed (3)",
        "    policy files_are_short",
        "    policy files_are_not_long",
        "    policy codebase_is_small",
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
    assert output[:4] == ["❌ Errors (2)", "    policy fails", "        ValueError: no", "    policy has_no_origin"]
    assert output[4].startswith("        GitError: ")


def test_a_run_that_cannot_start_exits_with_2_and_says_why(
    repository: GitRepository, script: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["policy", str(tmp_path / "missing.py")]) == 2
    assert "missing.py could not be read" in " ".join(capsys.readouterr().err.split())
    (tmp_path / "broken.py").write_text("import nothing_of_this_name\n")
    assert main([str(tmp_path / "broken.py")]) == 2
    assert "ModuleNotFoundError" in capsys.readouterr().err
    assert main(["policy", "--head=no-such-branch", script]) == 2
    printed = capsys.readouterr()
    assert printed.out == ""
    assert printed.err.startswith("Smog failed")
    assert "no-such-branch is not a commit" in printed.err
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
    assert "❌ Blockers (1)\n\n    policy files_are_not_long\n        src/a.rs: 5 lines" in ran.stdout
    assert ran.stdout.splitlines()[-1].startswith("Full report: ")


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
    assert main(["--full", "tools/smog.py"]) == 0
    assert findings(capsys.readouterr().out) == [
        "⚠️ Warnings (5)",
        "    policy every_file",
        "        src/a.rs: seen 7",
        "        src/b.rs: seen 7",
        "        tools/limits_of_this_test.py: seen 7",
        "        tools/messages_of_this_test.py: seen 7",
        "        tools/smog.py: seen 7",
    ]
    assert repository.git("status", "--porcelain") == "?? .local/"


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
        "    gate files_do_not_grow",
        "        src/a.rs: 2 -> 3 lines",
    ]


def test_the_base_of_a_head_that_is_another_folder_is_of_the_repository_that_head_is_in(
    repository: GitRepository, script: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = GitRepository(tmp_path / "other")
    first = other.commit("first", {"src/a.rs": "1\n2\n3\n"})
    other.git("branch", "--move", "main")
    other.commit("second", {"src/a.rs": "1\n2\n3\n4\n"})
    other.write("src/a.rs", "1\n2\n3\n4\n5\n")
    blocked = ["❌ Blockers (1)", "    gate files_do_not_grow"]

    assert main(["gate", f"--head={other.folder}", script]) == 1
    assert findings(capsys.readouterr().out) == [*blocked, "        src/a.rs: 4 -> 5 lines"]
    # This commit is none of the repository that Smog runs in.
    assert main(["gate", f"--head={other.folder}", f"--base={first}", script]) == 1
    assert findings(capsys.readouterr().out) == [*blocked, "        src/a.rs: 3 -> 5 lines"]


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
    assert "❌ Blockers (1)\n\n    policy files_are_not_long\n        src/a.rs: 5 lines" in capsys.readouterr().out


def test_json_gate_report_uses_the_same_filter_and_keeps_both_revision_values(
    repository: GitRepository, script: str, capsys: pytest.CaptureFixture[str]
) -> None:
    repository.write("src/a.rs", "1\n2\n3\n")
    assert main(["gate", "--json", "--base", "main", "--filter", "block", script]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["exit_code"] == 1
    assert report["measurements"] == [{"measurement": "total", "target": "codebase", "base": 3, "head": 5}]
    (section,) = report["sections"]
    assert (section["status"], section["count"]) == ("blocked", 1)
    (entry,) = section["entries"]
    assert (entry["kind"], entry["name"]) == ("gate", "files_do_not_grow")
    assert entry["findings"] == [{"target": "src/a.rs", "message": "1 -> 3 lines"}]


@pytest.mark.parametrize("broken", [False, True])
def test_json_command_keeps_stdout_parseable_even_at_shutdown(tmp_path: Path, broken: bool) -> None:
    script = tmp_path / "script.py"
    script.write_text(
        "import atexit, logging, os, subprocess, sys\n"
        "print('from Python')\n"
        "os.write(1, b'from native code\\n')\n"
        "subprocess.run([sys.executable, '-c', \"print('from a child')\"], check=True)\n"
        "atexit.register(print, 'at shutdown')\n"
        "logging.warning('reader warning')\n" + ("raise ValueError('load failed')" if broken else "")
    )
    ran = subprocess.run(
        [str(Path(sys.executable).parent / "smog"), "policy", "--json", str(script)],
        capture_output=True,
        text=True,
        check=False,
    )
    report = json.loads(ran.stdout)
    assert report["exit_code"] == ran.returncode == (2 if broken else 0)
    assert report["log_warnings"] == ["reader warning"]
    assert set(ran.stderr.splitlines()) == {"from Python", "from native code", "from a child", "at shutdown"}
    if broken:
        assert "load failed" in report["run_errors"][0]
        assert report["sections"] == []
    else:
        assert report["run_errors"] == []


def test_policy_reports_the_score_it_blocked_on(
    repository: GitRepository, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository.write("src/parser.py", "line\n" * 1000)
    script = tmp_path / "policy.py"
    script.write_text("""
from smog import Block, Linear, Score, files, measurement, policy, score

@measurement
def lines(code, file):
    return file.lines

@score
def file_size(code, file):
    return Score.factor(lines.result(code, file), Linear(500, 1000))

@policy
def limit_file_size(code):
    for file in files(code):
        result = file_size(code, file)
        if result.value < 0.5:
            yield Block(file, "File size score is below 0.5", score=result)
""")
    assert main(["policy", "--json", str(script)]) == 1
    report = json.loads(capsys.readouterr().out)
    scores = {row["target"]: row for row in report["measurements"]}
    assert scores["src/parser.py"] == {
        "measurement": "file_size",
        "target": "src/parser.py",
        "head": pytest.approx(0.36787944117144233),
        "scores": {
            "head": {
                "blocking": True,
                "contributors": [
                    {
                        "measurement": "lines",
                        "target": "src/parser.py",
                        "side": "head",
                        "observed": 1000,
                        "goal": 500,
                        "limit": 1000,
                        "curve": "Linear",
                        "impact": pytest.approx(0.6321205588285577),
                    }
                ],
            }
        },
    }
    assert "src/a.rs" not in scores
    assert main(["policy", "--filter", "all", "--json", str(script)]) == 1
    full = json.loads(capsys.readouterr().out)["measurements"]
    assert any(row["target"] == "src/a.rs" and row["measurement"] == "file_size" for row in full)
    assert main(["policy", str(script)]) == 1
    output = capsys.readouterr().out
    assert output.startswith("Smog blocked")
    assert "file size 0.37/1.00 blocking" in output
    assert any(line.strip() == "src/parser.py" for line in output.splitlines())
    assert "Each gain assumes" not in output
    contributor = next(line for line in output.splitlines() if "1,000" in line)
    assert "500" in contributor and "+0.63" in contributor
    assert "policy limit_file_size" in output


def test_gate_keeps_blocking_and_unavailable_scores_with_their_revision(
    repository: GitRepository, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository.write("src/a.rs", "line\n" * 4)
    script = tmp_path / "gate.py"
    script.write_text("""
from smog import Block, Linear, Score, files, gate, measurement, score

@measurement
def lines(code):
    return sum(file.lines for file in files(code))

@score
def size(code):
    return Score.factor(lines.result(code), Linear(3, 6))

@score
def review(code):
    raise ValueError("missing review")

@gate
def compare(base, head):
    if size(head).value < size(base).value:
        yield Block(head, "score fell", score=size(head))
    review(head)
""")
    assert main(["gate", "--json", str(script)]) == 1
    rows = {row["measurement"]: row for row in json.loads(capsys.readouterr().out)["measurements"]}
    before, after = rows["size"]["scores"]["base"], rows["size"]["scores"]["head"]
    assert before == {"blocking": False, "contributors": []}
    assert after["blocking"] and after["contributors"][0]["side"] == "head"
    assert rows["review"]["head"] is None
    assert rows["review"]["scores"]["head"]["error"] == "ValueError: missing review"
    assert main(["gate", str(script)]) == 1
    output = capsys.readouterr().out
    assert output.startswith("Smog failed")
    assert "size 0.37/1.00" in output and "(base 1.00)" in output
    assert "unavailable" in output and "ValueError: missing review" in output


def test_cli_evaluates_mixed_async_rules_and_reports_resolved_values(
    repository: GitRepository, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    script = tmp_path / "async_policy.py"
    script.write_text("""
import asyncio
from smog import Warn, files, gate, measurement, policy

@measurement(always_print=True)
async def lines(code, file):
    await asyncio.sleep(0)
    return file.lines

@policy
def ordinary(code):
    return []

@policy
async def reviews(code):
    targets = list(files(code))
    async with asyncio.TaskGroup() as group:
        pending = [group.create_task(lines(code, file)) for file in targets]
    for file, task in zip(targets, pending):
        if task.result() > 1:
            yield Warn(file, "multiple lines")

@gate
async def unchanged(base, head):
    before = sum(await asyncio.gather(*(lines(base, f) for f in files(base))))
    after = sum(await asyncio.gather(*(lines(head, f) for f in files(head))))
    assert before == after
    return []
""")
    assert main(["--base", "main", "--json", "--filter", "all", str(script)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert {row["target"] for row in report["measurements"]} == {"src/a.rs", "src/b.rs"}
    assert all(row["base"] == row["head"] for row in report["measurements"])
