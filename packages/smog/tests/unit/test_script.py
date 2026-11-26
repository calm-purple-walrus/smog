from pathlib import Path

import pytest

import smog
from smog import Block, File, Folder, Warn, gate, measurement, policy
from smog.domain.codebase import Codebase, Measurement
from smog.domain.policies import Gate, Policy, Status
from smog.infrastructure.script import ScriptError, load
from tests.test_support.codebases import codebase

A = File("a.rs", "a\n")


def test_smog_exports_everything_a_smog_script_uses() -> None:
    assert set(smog.__all__) == {
        "measurement",
        "policy",
        "gate",
        "Block",
        "Warn",
        "File",
        "Folder",
        "Codebase",
        "Power",
        "Linear",
        "mean_by_lines",
        "files",
        "history",
        "pull_requests",
    }
    assert all(hasattr(smog, name) for name in smog.__all__)
    assert (smog.Codebase, smog.File, smog.Folder) == (Codebase, File, Folder)
    assert smog.Power(1, 2).score(1) == smog.Linear(1, 2).score(1) == 1
    assert smog.mean_by_lines([], lambda _: 1.0) is None


def test_a_marked_function_is_a_measurement_a_policy_or_a_gate() -> None:
    @measurement
    def lines(code: Codebase, file: File) -> int:
        return file.lines

    @measurement(always_print=True)
    def score(code: Codebase) -> float:
        return 0.5

    @policy
    def files_are_short(code: Codebase) -> list[object]:
        return [Warn(A, "long")]

    @gate
    def files_do_not_grow(base: Codebase, head: Codebase) -> list[object]:
        return [Block(A, "grew")]

    head = codebase()
    assert isinstance(lines, Measurement) and isinstance(score, Measurement)
    assert (lines.name, lines.always_print, lines(head, A)) == ("lines", False, 1)
    assert (score.name, score.always_print, score(head)) == ("score", True, 0.5)
    assert isinstance(files_are_short, Policy) and isinstance(files_do_not_grow, Gate)
    assert files_are_short.outcome(head).status is Status.WARNED
    assert files_do_not_grow.outcome(head, head).status is Status.BLOCKED


SCRIPT = """
from dataclasses import dataclass

from smog import Warn, gate, measurement, policy
from beside_the_script import LIMIT


@dataclass
class Limits:
    lines: int = LIMIT


@measurement
def lines(codebase, file):
    return file.lines


@policy
def second_comes_first(codebase):
    yield Warn(codebase, str(Limits().lines))


@gate
def a_gate(base, head):
    return []


@policy
def a_policy(codebase):
    import imported_when_called

    yield Warn(codebase, imported_when_called.MESSAGE)


again = a_policy
"""


def test_a_script_is_loaded_with_its_policies_and_gates_in_their_order(tmp_path: Path) -> None:
    (tmp_path / "beside_the_script.py").write_text("LIMIT = 7\n")
    (tmp_path / "imported_when_called.py").write_text("MESSAGE = 'late'\n")
    (tmp_path / "smog.py").write_text(SCRIPT)
    script = load(tmp_path / "smog.py")
    assert [each.name for each in script.policies] == ["second_comes_first", "a_policy"]
    assert [each.name for each in script.gates] == ["a_gate"]
    # The modules beside the script can be imported at any time of the run.
    messages = [finding.message for each in script.policies for finding in each.outcome(codebase()).findings]
    assert messages == ["7", "late"]
    # Nothing was written beside the script, which usually lies in the codebase.
    assert sorted(each.name for each in tmp_path.iterdir()) == [
        "beside_the_script.py",
        "imported_when_called.py",
        "smog.py",
    ]


def test_a_script_that_fails_is_an_error_that_shows_its_line(tmp_path: Path) -> None:
    (tmp_path / "smog.py").write_text("from smog import policy\n\nLIMIT = 1 / 0\n")
    with pytest.raises(ScriptError) as raised:
        load(tmp_path / "smog.py")
    message = str(raised.value)
    assert "ZeroDivisionError: division by zero" in message
    assert f'{tmp_path / "smog.py"}", line 3' in message
    assert "infrastructure/script.py" not in message


def test_a_script_that_is_no_python_or_no_file_is_an_error(tmp_path: Path) -> None:
    (tmp_path / "smog.py").write_text("def broken(:\n")
    with pytest.raises(ScriptError) as raised:
        load(tmp_path / "smog.py")
    assert "SyntaxError" in str(raised.value) and f'{tmp_path / "smog.py"}", line 1' in str(raised.value)
    assert "infrastructure/script.py" not in str(raised.value)
    with pytest.raises(ScriptError, match="could not be read"):
        load(tmp_path / "missing.py")
    with pytest.raises(ScriptError, match="could not be read"):
        load(tmp_path)


MARKED_ANYWHERE = """
from smog import Block, gate, policy
from policies_beside_the_script import shared


def files_are_short_in(folder):
    @policy
    def files_are_short(codebase):
        yield Block(codebase, f"made for {folder}")

    return files_are_short


POLICIES = [files_are_short_in(folder) for folder in ("src", "tools")]

for limit in (1, 2):

    @policy
    def looped(codebase, limit=limit):
        yield Block(codebase, f"limit {limit}")


@gate
def never(base, head):
    yield Block(head, "first")


@gate
def never(base, head):
    return ()
"""


def test_every_marked_policy_and_gate_is_loaded_whatever_name_holds_it(tmp_path: Path) -> None:
    (tmp_path / "policies_beside_the_script.py").write_text(
        "from smog import Block, policy\n\n\n@policy\ndef shared(codebase):\n    yield Block(codebase, 'shared')\n"
    )
    (tmp_path / "smog.py").write_text(MARKED_ANYWHERE)
    script = load(tmp_path / "smog.py")
    head = codebase()
    messages = [finding.message for each in script.policies for finding in each.outcome(head).findings]
    assert messages == ["shared", "made for src", "made for tools", "limit 1", "limit 2"]
    assert [[finding.message for finding in each.outcome(head, head).findings] for each in script.gates] == [
        ["first"],
        [],
    ]
    # What an earlier script marked is not of this script.
    (tmp_path / "other.py").write_text("from smog import policy\n\n\n@policy\ndef only(codebase):\n    return ()\n")
    other = load(tmp_path / "other.py")
    assert ([each.name for each in other.policies], other.gates) == (["only"], [])
