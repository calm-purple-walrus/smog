import math
from datetime import UTC, datetime, timedelta, timezone
from pathlib import PurePath, PurePosixPath
from typing import Any

import pytest

from smog.domain.codebase import Codebase
from smog.domain.errors import DomainError, PolicyError
from smog.domain.paths import CodebasePath
from smog.domain.targets import File, Folder, Target
from smog_agents.domain.agents import Agent, Effort, Model, Question, Tool
from smog_agents.domain.transcripts import (
    ListFiles,
    Message,
    Other,
    Read,
    Search,
    ToolUse,
    Transcript,
    relative_to_codebase,
)
from smog_agents.domain.usage import KnownUsage, ToolSettings, Usage, UsageLimit

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)


class Function(Target):
    """A target of a plugin, whose path is no path of the codebase."""

    def __init__(self, path: str):
        self._path = path

    @property
    def path(self) -> str:
        return self._path


def test_an_agent_is_a_model_of_a_tool_with_an_effort() -> None:
    assert Agent.claude_code("opus", effort="high") == Agent(Tool.CLAUDE_CODE, Model("opus"), Effort("high"))
    assert Agent.codex("gpt-6-astra", effort="xhigh") == Agent(Tool.CODEX, Model("gpt-6-astra"), Effort("xhigh"))
    assert str(Agent.codex("gpt-6-astra", effort="xhigh")) == "Codex gpt-6-astra (xhigh effort)"


@pytest.mark.parametrize("name", ["", "  ", "--dangerously-skip-permissions"])
def test_a_model_and_an_effort_need_a_name_that_is_no_option_of_a_command(name: str) -> None:
    with pytest.raises(PolicyError, match="is not the name of a model"):
        Agent.claude_code(name, effort="high")
    with pytest.raises(PolicyError, match="is not the name of an effort"):
        Agent.codex("gpt-6-astra", effort=name)


def test_a_question_needs_a_prompt() -> None:
    with pytest.raises(PolicyError, match="needs a prompt"):
        Question(Folder("src"), " ")


@pytest.mark.parametrize(
    ("target", "subject"),
    [
        (Codebase(PurePath("/code")), "the whole codebase"),
        (File("src/app.py", ""), "the file `src/app.py`"),
        (Folder("src"), "the folder `src`"),
        (Function("app::domain::run"), "the Function `app::domain::run`"),
    ],
)
def test_an_agent_is_told_which_part_of_the_codebase_a_question_is_about(target: Target, subject: str) -> None:
    assert Question(target, "Rate it.").text == (
        f"Your working directory holds a codebase. This question is about {subject}.\n\nRate it."
    )


TRANSCRIPT = Transcript(
    (
        Message("I'll look for the number."),
        ToolUse("commandExecution", "rg -l 42 src", (Search("42", CodebasePath("src")),), "src/app.py\nsrc/lib.py"),
        Other("thinking", ""),
        ToolUse(
            "commandExecution",
            "cat src/app.py src/lib.py",
            (Read(CodebasePath("src/app.py")), Read(CodebasePath("src/lib.py"))),
            None,
        ),
        ToolUse("Glob", '{"pattern": "*.toml"}', (ListFiles("*.toml", None),), "pyproject.toml"),
        ToolUse("Read", '{"file_path": "/etc/hosts", "limit": 1}', (Read(PurePosixPath("/etc/hosts")),), "127.0.0.1"),
        ToolUse("StructuredOutput", '{"number": 42}', (), "Structured output provided successfully"),
    )
)


def test_a_transcript_gives_the_paths_of_the_files_that_the_agent_read() -> None:
    assert TRANSCRIPT.read == {CodebasePath("src/app.py"), CodebasePath("src/lib.py"), PurePosixPath("/etc/hosts")}
    assert File("src/app.py", "").path in TRANSCRIPT.read
    assert Transcript(()).read == frozenset()


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/var/code/src/app.py", CodebasePath("src/app.py")),
        ("/private/var/code/src/app.py", CodebasePath("src/app.py")),
        ("/var/code", CodebasePath(".")),
        ("/var/code/./src/../notes.txt", CodebasePath("notes.txt")),
        ("/var/code/../hosts", PurePosixPath("/var/hosts")),
        ("/var/codebase/notes.txt", PurePosixPath("/var/codebase/notes.txt")),
    ],
)
def test_a_transcript_gives_a_path_in_either_form_of_the_codebase_folder_relative_to_it_and_any_other_absolute(
    path: str, expected: PurePosixPath
) -> None:
    folders = (PurePosixPath("/var/code"), PurePosixPath("/private/var/code"))
    given = relative_to_codebase(PurePosixPath(path), folders)
    assert (type(given), given) == (type(expected), expected)


def test_a_transcript_reads_as_a_line_for_each_step_with_its_text_below() -> None:
    assert str(TRANSCRIPT) == (
        "said\n"
        "    I'll look for the number.\n"
        "used commandExecution rg -l 42 src (searched 42 in src)\n"
        "    src/app.py\n"
        "    src/lib.py\n"
        "thinking\n"
        "used commandExecution cat src/app.py src/lib.py (read src/app.py; read src/lib.py)\n"
        'used Glob {"pattern": "*.toml"} (listed *.toml)\n'
        "    pyproject.toml\n"
        'used Read {"file_path": "/etc/hosts", "limit": 1} (read /etc/hosts)\n'
        "    127.0.0.1\n"
        'used StructuredOutput {"number": 42}\n'
        "    Structured output provided successfully"
    )


def test_a_command_of_several_lines_reads_as_one_step() -> None:
    command = ToolUse("commandExecution", "python - <<'EOF'\nprint(42)\nEOF", (), "42")

    assert str(Transcript((command, Message("42")))).splitlines() == [
        "used commandExecution python - <<'EOF'",
        "    print(42)",
        "    EOF",
        "    42",
        "said",
        "    42",
    ]


@pytest.mark.parametrize("used", [-0.1, 1.1, float("nan")])
def test_a_usage_window_is_used_from_0_to_1(used: float) -> None:
    with pytest.raises(DomainError, match="from 0 to 1"):
        Usage(used, None)


def test_a_reset_time_has_a_time_zone() -> None:
    with pytest.raises(DomainError, match="no time zone"):
        Usage(0.5, datetime(2026, 11, 27, 12, 0))


def test_a_usage_window_says_how_much_is_used_and_when_it_resets_in_utc() -> None:
    berlin = timezone(timedelta(hours=1))
    assert (
        str(Usage(0.934, datetime(2026, 11, 28, 16, 30, tzinfo=berlin)))
        == "93% of a usage window, which resets at 2026-11-28 15:30 UTC"
    )
    assert str(Usage(1, None)) == "100% of a usage window"


def test_the_tightest_window_is_the_most_used_one_that_has_not_reset() -> None:
    weekly = Usage(0.5, NOW + timedelta(days=3))
    session = Usage(0.7, NOW + timedelta(hours=2))
    reset = Usage(0.95, NOW)
    known = KnownUsage().with_windows({"weekly": weekly, "reset": reset, "session": session, "other": Usage(0.6, None)})
    assert known.tightest(NOW) == session
    assert KnownUsage().with_windows({"reset": reset}).tightest(NOW) is None
    assert KnownUsage().tightest(NOW) is None


def test_the_windows_a_tool_says_replace_those_of_the_same_names() -> None:
    known = KnownUsage().with_windows({"five_hour": Usage(0.2, None), "seven_day": Usage(0.5, None)})
    later = known.with_windows({"five_hour": Usage(0.4, None)})
    assert later.windows == {"five_hour": Usage(0.4, None), "seven_day": Usage(0.5, None)}


def test_a_usage_limit_holds_until_it_resets_or_for_the_run_when_the_tool_did_not_say() -> None:
    limit = UsageLimit(NOW + timedelta(hours=1))
    assert limit.holds(NOW) and not limit.holds(NOW + timedelta(hours=1))
    assert UsageLimit(None).holds(NOW + timedelta(days=365))


def test_a_tool_has_a_usage_limit_while_the_one_it_reached_holds() -> None:
    limit = UsageLimit(NOW + timedelta(hours=1))
    known = KnownUsage().with_limit(limit)
    assert known.limit_at(NOW) == limit
    assert known.limit_at(NOW + timedelta(hours=1)) is None
    assert KnownUsage().limit_at(NOW) is None


@pytest.mark.parametrize(
    "settings",
    [
        {"reserve": 0},
        {"reserve": 1.5},
        {"seconds_between_starts": -1},
        {"seconds_between_starts": math.inf},
    ],
)
def test_a_tool_needs_a_reserve_above_0_and_up_to_1_and_a_finite_gap(settings: dict[str, Any]) -> None:
    with pytest.raises(DomainError):
        ToolSettings(**settings)


def test_by_default_a_tool_keeps_a_reserve_of_90_percent_and_starts_sessions_6_seconds_apart() -> None:
    assert ToolSettings() == ToolSettings(reserve=0.9, seconds_between_starts=6.0)


def test_a_session_starts_the_gap_after_the_start_of_the_one_before() -> None:
    settings = ToolSettings(seconds_between_starts=6)
    assert settings.start_at(None, 0) == 0
    assert settings.start_at(0, 1) == 6
    assert settings.start_at(6, 6) == 12
    assert settings.start_at(12, 23) == 23


def test_late_usage_does_not_reduce_the_current_window_or_restore_an_older_window() -> None:
    reset = NOW + timedelta(hours=1)
    next_reset = reset + timedelta(hours=1)
    known = KnownUsage().with_windows({"session": Usage(0.8, reset)})
    assert known.with_windows({"session": Usage(0.2, reset)}).tightest(NOW) == Usage(0.8, reset)
    newer = known.with_windows({"session": Usage(0.1, next_reset)})
    assert newer.tightest(NOW) == Usage(0.1, next_reset)
    assert newer.with_windows({"session": Usage(0.9, reset)}).tightest(NOW) == Usage(0.1, next_reset)


def test_usage_without_a_reset_is_conservatively_kept_for_the_run() -> None:
    known = KnownUsage().with_windows({"session": Usage(0.8, None)})
    assert known.with_windows({"session": Usage(0.2, NOW)}).tightest(NOW) == Usage(0.8, None)


def test_late_rejections_do_not_shorten_a_known_usage_limit() -> None:
    later = UsageLimit(NOW + timedelta(hours=2))
    known = KnownUsage().with_limit(later).with_limit(UsageLimit(NOW + timedelta(hours=1)))
    assert known.limit_at(NOW) == later
    assert known.with_limit(UsageLimit(None)).with_limit(later).limit_at(NOW) == UsageLimit(None)


@pytest.mark.parametrize("cap", [0, -1, 1.5, True])
def test_concurrency_caps_are_positive_integers(cap: Any) -> None:
    with pytest.raises(DomainError, match="maximum concurrency"):
        ToolSettings(max_concurrency=cap)
