"""The Claude Code adapter with the Claude Agent SDK and a program that prints what Claude Code 2.1.332 printed.

The tests move the reset times of the recorded usage windows to a time they choose. `usage_limit.jsonl` is made by
hand from `not_logged_in.jsonl` and the SDK's types: no recorded run reached the limit. `no_result.jsonl` is empty:
the program ends with no result. No recorded run ran out of retries for its structured output: a test makes such a
result from `no_structured_output.jsonl` and the SDK's documentation. Another test adds to `answered.jsonl` blocks
that no recorded run had. Every other output is recorded, with `/code` in place of the folder that Claude Code ran
in, or in one test of that folder as given through a symbolic link."""

import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.anyio

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog.domain.targets import File
from smog_agents.adapters.claude_code import ClaudeCode, ClaudeCodeError, UnknownEffort
from smog_agents.domain.agents import Agent, Question
from smog_agents.domain.transcripts import ListFiles, Message, Other, Read, ToolUse, Transcript
from smog_agents.domain.usage import ToolSettings, Usage, in_utc
from smog_agents.ports.agent_session import NoAnswer, NotInstalled, NotLoggedIn, UsageLimitReached
from tests.test_support.programs import ClaudeCodeProgram, claude_code_output
from tests.test_support.shapes import NUMBER

HAIKU = Agent.claude_code("haiku", effort="low")
SETTINGS = ToolSettings(seconds_between_starts=0)
NOTES = File("notes.txt", "The answer is 42.\n")
WHICH_NUMBER = Question(NOTES, "Which number does the file name, and where?")
REPLY_OK = Question(NOTES, "Reply with OK")
TOMORROW = datetime.now(UTC).replace(microsecond=0) + timedelta(days=1)
AN_HOUR_AGO = datetime.now(UTC).replace(microsecond=0) - timedelta(hours=1)


def output(name: str, resets_at: datetime = TOMORROW, folder: Path = Path("/code")) -> list[dict[str, Any]]:
    """The recorded output of Claude Code in `folder`, with every usage window resetting at `resets_at`."""
    lines = claude_code_output(name, folder)
    for line in lines:
        if line["type"] == "rate_limit_event":
            info = line["rate_limit_info"]
            info["resetsAt"] = int(resets_at.timestamp())
            for window in info["unifiedWindows"].values():
                window["resetsAt"] = int(resets_at.timestamp())
    return lines


def claude_code(program: ClaudeCodeProgram) -> ClaudeCode:
    return ClaudeCode(SETTINGS, program.path)


@pytest.fixture
def codebase(tmp_path: Path) -> Codebase:
    (tmp_path / "code").mkdir()
    (tmp_path / "code" / "notes.txt").write_text(NOTES.text)
    return Codebase(tmp_path / "code")


async def test_an_agent_answers_in_the_shape_with_read_only_tools_in_a_session_that_is_not_saved(
    tmp_path: Path, codebase: Codebase
) -> None:
    program = ClaudeCodeProgram(tmp_path, output("answered.jsonl"))
    answer = await claude_code(program).ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), HAIKU)
    assert answer.value == {"number": 42, "place": {"file": "notes.txt", "line": 1}, "certainty": "unsure"}
    assert answer.agent == HAIKU
    assert program.folder == Path(codebase.folder).resolve()
    arguments = program.arguments
    given = {name: arguments[at + 1] for at, name in enumerate(arguments[:-1]) if name.startswith("--")}
    assert json.loads(given.pop("--json-schema")) == NUMBER.schema().json
    assert {
        name: given[name] for name in ("--tools", "--allowedTools", "--permission-mode", "--model", "--effort")
    } == {
        "--tools": "Read,Grep,Glob",
        "--allowedTools": "Read,Grep,Glob",
        "--permission-mode": "dontAsk",
        "--model": "haiku",
        "--effort": "low",
    }
    # Claude Code's own system prompt: no other is given.
    assert "--no-session-persistence" in arguments and not any("system-prompt" in each for each in arguments)


async def test_the_transcript_gives_each_tool_use_with_its_output_and_the_paths_in_the_codebase(
    tmp_path: Path, codebase: Codebase
) -> None:
    program = ClaudeCodeProgram(tmp_path, output("answered.jsonl", folder=Path(codebase.folder)))
    answer = await claude_code(program).ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), HAIKU)
    glob = json.dumps({"pattern": "**/notes.txt", "path": str(codebase.folder)})
    read = json.dumps({"file_path": f"{codebase.folder}/notes.txt"})
    assert answer.transcript == Transcript(
        (
            ToolUse("Glob", glob, (ListFiles("**/notes.txt", CodebasePath(".")),), "notes.txt"),
            Other("thinking", ""),
            ToolUse("Read", read, (Read(CodebasePath("notes.txt")),), "1\tThe answer is 42.\n2\t"),
            Other("thinking", ""),
            ToolUse(
                "StructuredOutput",
                '{"number": 42, "place": {"file": "notes.txt", "line": 1}, "certainty": "unsure"}',
                (),
                "Structured output provided successfully",
            ),
        )
    )


async def test_the_transcript_keeps_an_answer_that_claude_code_refused(tmp_path: Path, codebase: Codebase) -> None:
    lines = output("no_structured_output.jsonl")
    (result,) = [line for line in lines if line["type"] == "result"]
    result["structured_output"] = {"number": 42, "place": {"file": "notes.txt", "line": 1}, "certainty": "sure"}

    answer = await claude_code(ClaudeCodeProgram(tmp_path, lines)).ask(
        codebase.folder, WHICH_NUMBER, NUMBER.schema(), HAIKU
    )
    refused = ToolUse(
        "StructuredOutput", '{"n": "42"}', (), "Output does not match required schema: /n: must NOT be valid"
    )
    assert refused in answer.transcript.steps


async def test_the_transcript_gives_what_the_agent_and_claude_code_said(tmp_path: Path, codebase: Codebase) -> None:
    program = ClaudeCodeProgram(tmp_path, output("reminded.jsonl", folder=Path(codebase.folder)))
    answer = await claude_code(program).ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), HAIKU)
    assert answer.transcript.steps[1:3] == (
        Message("The number is **42**, on line 1 of `notes.txt`, which reads `The answer is 42.`"),
        Other(
            "user",
            "[structured-output-enforce] You MUST call the StructuredOutput tool to complete this request. "
            "Call this tool now.",
        ),
    )


@pytest.mark.parametrize("named_in", ["code", "link"])
async def test_a_read_in_the_codebase_is_relative_to_it_in_either_form_of_its_folder(
    tmp_path: Path, codebase: Codebase, named_in: str
) -> None:
    # The codebase is asked about through a symbolic link. Claude Code works in the folder with the link resolved,
    # which every recorded run named; an agent may also name the folder as given, as one did when the prompt named it.
    (tmp_path / "link").symlink_to(codebase.folder)
    program = ClaudeCodeProgram(tmp_path, output("answered.jsonl", folder=tmp_path / named_in))
    answer = await claude_code(program).ask(tmp_path / "link", WHICH_NUMBER, NUMBER.schema(), HAIKU)
    assert [(type(path), path) for path in answer.transcript.read] == [(CodebasePath, CodebasePath("notes.txt"))]


async def test_the_transcript_keeps_blocks_that_no_recorded_run_had(tmp_path: Path, codebase: Codebase) -> None:
    lines = output("answered.jsonl", folder=Path(codebase.folder))
    for line in lines:
        if line["type"] == "user" and line["message"]["content"][0]["content"] == "notes.txt":
            line["message"]["content"][0]["content"] = [{"type": "text", "text": "notes.txt"}]

    advice = {"type": "advisor_result", "text": "Read notes.txt."}
    advisor: list[dict[str, Any]] = [
        {"type": "server_tool_use", "id": "srvtoolu_1", "name": "advisor", "input": {}},
        {"type": "advisor_tool_result", "tool_use_id": "srvtoolu_1", "content": advice},
    ]
    lines.insert(3, {"type": "assistant", "message": {"model": "claude-haiku-5-5", "content": advisor}})
    unknown = {"type": "tool_result", "tool_use_id": "toolu_unknown", "content": "nothing"}
    lines.insert(4, {"type": "user", "message": {"role": "user", "content": [unknown]}})

    answer = await claude_code(ClaudeCodeProgram(tmp_path, lines)).ask(
        codebase.folder, WHICH_NUMBER, NUMBER.schema(), HAIKU
    )
    assert answer.transcript.steps[:3] == (
        ToolUse("advisor", "{}", (), json.dumps(advice)),
        Other("tool_result", "nothing"),
        ToolUse(
            "Glob",
            json.dumps({"pattern": "**/notes.txt", "path": str(codebase.folder)}),
            (ListFiles("**/notes.txt", CodebasePath(".")),),
            '[{"type": "text", "text": "notes.txt"}]',
        ),
    )


async def test_a_session_starts_the_gap_after_the_start_of_the_one_before(tmp_path: Path, codebase: Codebase) -> None:
    program = ClaudeCodeProgram(tmp_path, output("answered.jsonl"))
    session = ClaudeCode(ToolSettings(seconds_between_starts=1), program.path)
    asked = time.time()
    (await session.ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), HAIKU))
    (await session.ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), HAIKU))
    # The first session starts after `asked`. The program starts a little after its session, a little more for the
    # first: the program's own starts are not the gap apart.
    assert program.started - asked >= 1


async def test_the_usage_is_unknown_until_an_answer_tells_it(tmp_path: Path, codebase: Codebase) -> None:
    session = claude_code(ClaudeCodeProgram(tmp_path, output("answered.jsonl")))
    assert (await session.usage()) is None
    (await session.ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), HAIKU))
    assert (await session.usage()) == Usage(0.56, TOMORROW)


async def test_a_window_that_has_reset_is_no_longer_counted(tmp_path: Path, codebase: Codebase) -> None:
    session = claude_code(ClaudeCodeProgram(tmp_path, output("answered.jsonl", resets_at=AN_HOUR_AGO)))
    (await session.ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), HAIKU))
    assert (await session.usage()) is None


async def test_a_tool_that_reached_its_usage_limit_is_unavailable_until_the_reset(
    tmp_path: Path, codebase: Codebase
) -> None:
    session = claude_code(ClaudeCodeProgram(tmp_path, output("usage_limit.jsonl")))
    with pytest.raises(UsageLimitReached) as raised:
        (await session.ask(codebase.folder, REPLY_OK, NUMBER.schema(), HAIKU))
    assert raised.value.resets_at == TOMORROW
    with pytest.raises(UsageLimitReached, match=f"^Claude Code has reached its usage limit until {in_utc(TOMORROW)}$"):
        (await session.usage())

    reset = claude_code(ClaudeCodeProgram(tmp_path, output("usage_limit.jsonl", resets_at=AN_HOUR_AGO)))
    with pytest.raises(UsageLimitReached):
        (await reset.ask(codebase.folder, REPLY_OK, NUMBER.schema(), HAIKU))
    assert (await reset.usage()) is None


async def test_a_tool_that_is_not_logged_in_or_not_installed_is_unavailable(tmp_path: Path, codebase: Codebase) -> None:
    with pytest.raises(NotLoggedIn):
        (
            await claude_code(ClaudeCodeProgram(tmp_path, output("not_logged_in.jsonl"))).ask(
                codebase.folder, REPLY_OK, NUMBER.schema(), HAIKU
            )
        )
    with pytest.raises(NotInstalled):
        (await ClaudeCode(SETTINGS, tmp_path / "nowhere").ask(codebase.folder, REPLY_OK, NUMBER.schema(), HAIKU))


async def test_an_unknown_model_or_a_run_without_a_result_is_an_error(tmp_path: Path, codebase: Codebase) -> None:
    with pytest.raises(ClaudeCodeError, match="issue with the selected model"):
        (
            await claude_code(ClaudeCodeProgram(tmp_path, output("no_such_model.jsonl"))).ask(
                codebase.folder, REPLY_OK, NUMBER.schema(), HAIKU
            )
        )
    with pytest.raises(ClaudeCodeError, match="exit code 1"):
        (
            await claude_code(ClaudeCodeProgram(tmp_path, output("no_result.jsonl"))).ask(
                codebase.folder, REPLY_OK, NUMBER.schema(), HAIKU
            )
        )


async def test_an_agent_that_ends_without_an_answer_in_the_shape_has_no_answer(
    tmp_path: Path, codebase: Codebase
) -> None:
    gave_up = output("no_structured_output.jsonl")
    (result,) = [line for line in gave_up if line["type"] == "result"]
    with pytest.raises(NoAnswer) as raised:
        (
            await claude_code(ClaudeCodeProgram(tmp_path, gave_up)).ask(
                codebase.folder, WHICH_NUMBER, NUMBER.schema(), HAIKU
            )
        )
    assert raised.value.said == result["result"]

    result.update(is_error=True, subtype="error_max_structured_output_retries")
    with pytest.raises(NoAnswer):
        (
            await claude_code(ClaudeCodeProgram(tmp_path, gave_up)).ask(
                codebase.folder, WHICH_NUMBER, NUMBER.schema(), HAIKU
            )
        )


async def test_usage_that_cannot_be_read_is_an_error(tmp_path: Path, codebase: Codebase) -> None:
    lines = output("answered.jsonl")
    for line in lines:
        if line["type"] == "rate_limit_event":
            del line["rate_limit_info"]["unifiedWindows"]
    with pytest.raises(ClaudeCodeError, match="unifiedWindows"):
        (
            await claude_code(ClaudeCodeProgram(tmp_path, lines)).ask(
                codebase.folder, WHICH_NUMBER, NUMBER.schema(), HAIKU
            )
        )


async def test_an_effort_that_claude_code_does_not_take_is_an_error_before_it_runs(
    tmp_path: Path, codebase: Codebase
) -> None:
    program = ClaudeCodeProgram(tmp_path, output("answered.jsonl"))
    with pytest.raises(UnknownEffort, match="no effort 'ultra': it takes low, medium, high, xhigh, max"):
        (
            await claude_code(program).ask(
                codebase.folder, REPLY_OK, NUMBER.schema(), Agent.claude_code("haiku", effort="ultra")
            )
        )
    assert not program.ran
