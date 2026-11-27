"""The Codex adapter with the Codex SDK and a stand-in app-server that replies what `codex app-server` 0.172.0 replied.

The tests move the reset times of the recorded usage windows to a time they choose, and `/code` in the scripts stands
for the folder that Codex ran in. The reply to `account/read` of a logged-in account in `answered.json` is made by hand
from the SDK's types. So are the changes the tests make to a script: a request for approval, a thread that is not
read-only, a usage limit, a final answer that is not JSON, an app-server that exits, a read named in the other form of
the folder, and commands and items that no recorded run had."""

import copy
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog.domain.targets import File
from smog_agents.adapters.codex import Codex, CodexError, NotReadOnly, TurnFailed
from smog_agents.domain.agents import Agent, Question
from smog_agents.domain.transcripts import ListFiles, Message, Other, Read, Search, ToolUse, Transcript
from smog_agents.domain.usage import ToolSettings, Usage
from smog_agents.ports.agent_session import NoAnswer, NotInstalled, NotLoggedIn, UsageLimitReached
from tests.test_support.programs import CodexProgram, codex_script
from tests.test_support.shapes import NUMBER

LUNA = Agent.codex("gpt-6-luna", effort="low")
NOTES = File("notes.txt", "The answer is 42.\n")
WHICH_NUMBER = Question(NOTES, "Read the file. Which number does it name, and where?")
REPLY_OK = Question(NOTES, "Reply with OK")
ANSWER = {"number": 42, "place": {"file": "notes.txt", "line": 1}, "certainty": "sure"}
"""What the recorded run answered."""
SETTINGS = ToolSettings(seconds_between_starts=0)
TOMORROW = datetime.now(UTC).replace(microsecond=0) + timedelta(days=1)

type MakeCodex = Callable[[dict[str, Any]], tuple[Codex, CodexProgram]]


def turn_messages(script: dict[str, Any]) -> list[dict[str, Any]]:
    return script["turn/start"][0]["then"]


def answered(folder: Path = Path("/code")) -> dict[str, Any]:
    """The script of a recorded answer in `folder`, with the usage window resetting tomorrow."""
    script = codex_script("answered.json", folder)
    script["account/rateLimits/read"][0]["result"]["rateLimits"]["primary"]["resetsAt"] = int(TOMORROW.timestamp())
    return script


@pytest.fixture
def codebase(tmp_path: Path) -> Codebase:
    (tmp_path / "code").mkdir()
    return Codebase(tmp_path / "code")


@pytest.fixture
def codex(tmp_path: Path) -> Iterator[MakeCodex]:
    """Makes a Codex adapter with a stand-in app-server that follows a script, and stops the app-server after the
    test."""
    started: list[Codex] = []

    def make(script: dict[str, Any]) -> tuple[Codex, CodexProgram]:
        program = CodexProgram(tmp_path, script)
        session = Codex(SETTINGS, program.command)
        started.append(session)
        return session, program

    yield make
    for session in started:
        session.close()


def test_an_agent_answers_in_the_shape_in_a_read_only_thread_that_never_asks_for_approval_and_is_not_saved(
    codex: MakeCodex, codebase: Codebase
) -> None:
    session, program = codex(answered())
    answer = session.ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), LUNA)
    assert (answer.value, answer.agent) == (ANSWER, LUNA)
    assert program.params("thread/start") == [
        {
            "model": "gpt-6-luna",
            "cwd": str(codebase.folder),
            "sandbox": "read-only",
            "approvalPolicy": "never",
            "approvalsReviewer": "user",
            "ephemeral": True,
        }
    ]
    (turn,) = program.params("turn/start")
    assert (turn["effort"], turn["outputSchema"]) == ("low", NUMBER.schema().json)
    assert turn["input"] == [{"type": "text", "text": WHICH_NUMBER.text}]
    (initialize,) = program.params("initialize")
    assert initialize["capabilities"] == {"experimentalApi": False}


def test_a_request_for_approval_is_declined(codex: MakeCodex, codebase: Codebase) -> None:
    script = answered()
    turn = turn_messages(script)[0]["params"]
    request = {
        "id": 90,
        "method": "item/commandExecution/requestApproval",
        "params": {"threadId": turn["threadId"], "turnId": turn["turn"]["id"], "itemId": "item"},
    }
    turn_messages(script).insert(1, request)
    session, program = codex(script)
    assert session.ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), LUNA).value == ANSWER
    assert {"id": 90, "result": {"decision": "decline"}} in program.received


def test_the_transcript_gives_each_message_and_command_with_the_paths_in_the_codebase(
    codex: MakeCodex, codebase: Codebase
) -> None:
    session, _ = codex(codex_script("explained.json", Path(codebase.folder)))
    answer = session.ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), Agent.codex("gpt-6.2-sol", effort="medium"))
    assert answer.transcript == Transcript(
        (
            Message("I\u2019ll read `notes.txt` with line numbers to locate the number it names."),
            ToolUse(
                "commandExecution",
                "/bin/zsh -lc 'nl -ba notes.txt'",
                (Read(CodebasePath("notes.txt")),),
                "     1\tThe answer is 42.\n",
            ),
            Message('{"number":42,"place":{"file":"notes.txt","line":1},"certainty":"sure"}'),
        )
    )


@pytest.mark.parametrize("named_in", ["link", "code"])
def test_a_read_in_the_codebase_is_relative_to_it_in_either_form_of_its_folder(
    codex: MakeCodex, tmp_path: Path, codebase: Codebase, named_in: str
) -> None:
    # The codebase is asked about through a symbolic link. Codex works in the folder as given, which every recorded
    # run named; an agent may also name the folder with the link resolved, as one did after `pwd` printed it.
    (tmp_path / "link").symlink_to(codebase.folder)
    script = codex_script("explained.json", tmp_path / "link")
    for message in turn_messages(script):
        if message["method"] == "item/completed" and message["params"]["item"]["type"] == "commandExecution":
            message["params"]["item"]["commandActions"][0]["path"] = str(tmp_path / named_in / "notes.txt")

    session, _ = codex(script)
    read = session.ask(tmp_path / "link", WHICH_NUMBER, NUMBER.schema(), LUNA).transcript.read
    assert [(type(path), path) for path in read] == [(CodebasePath, CodebasePath("notes.txt"))]


def test_the_transcript_gives_what_codex_makes_out_in_a_command_and_any_other_item_as_json(
    codex: MakeCodex, codebase: Codebase
) -> None:
    script = answered(Path(codebase.folder))
    for message in turn_messages(script):
        if message["method"] == "item/completed" and message["params"]["item"]["type"] == "commandExecution":
            message["params"]["item"].update(
                command="/bin/zsh -lc 'ls && rg -n answer .'",
                cwd=str(Path(codebase.folder) / "src"),
                commandActions=[
                    {"type": "listFiles", "command": "ls"},
                    {"type": "search", "command": "rg -n answer .", "query": "answer", "path": "."},
                ],
            )

    started = turn_messages(script)[0]["params"]
    reasoning = {"type": "reasoning", "id": "reasoning-1", "summary": ["Find the number."], "content": []}
    completed = {
        "threadId": started["threadId"],
        "turnId": started["turn"]["id"],
        "completedAtMs": 0,
        "item": reasoning,
    }
    turn_messages(script).insert(1, {"method": "item/completed", "params": completed})

    session, _ = codex(script)
    steps = session.ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), LUNA).transcript.steps
    assert steps[0] == Other(
        "reasoning", '{"content":[],"id":"reasoning-1","summary":["Find the number."],"type":"reasoning"}'
    )
    assert steps[1] == ToolUse(
        "commandExecution",
        "/bin/zsh -lc 'ls && rg -n answer .'",
        (ListFiles(None, None), Search("answer", CodebasePath("src"))),
        "The answer is 42.\n",
    )


def test_a_read_in_a_command_that_codex_cannot_make_out_is_no_read(codex: MakeCodex, codebase: Codebase) -> None:
    session, _ = codex(codex_script("unparsed.json", Path(codebase.folder)))
    transcript = session.ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), LUNA).transcript
    assert transcript.steps[0] == ToolUse(
        "commandExecution", "/bin/zsh -lc 'cat notes.txt && pwd'", (), f"The answer is 42.\n{codebase.folder}\n"
    )
    assert transcript.read == frozenset()


def test_a_session_starts_the_gap_after_the_start_of_the_one_before(tmp_path: Path, codebase: Codebase) -> None:
    program = CodexProgram(tmp_path, answered())
    session = Codex(ToolSettings(seconds_between_starts=0.5), program.command)
    try:
        session.ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), LUNA)
        session.ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), LUNA)
    finally:
        session.close()
    first, second = program.times("thread/start")
    assert second - first >= 0.5


def test_the_usage_is_read_from_codex_each_time(codex: MakeCodex, codebase: Codebase) -> None:
    session, program = codex(answered())
    assert session.usage() == Usage(0.48, TOMORROW)
    session.ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), LUNA)
    assert session.usage() == Usage(0.48, TOMORROW)
    assert len(program.params("account/rateLimits/read")) == 2


def test_a_tool_that_reached_its_usage_limit_is_unavailable_until_the_reset(
    codex: MakeCodex, codebase: Codebase
) -> None:
    script = answered()
    completed = turn_messages(script)[-1]["params"]["turn"]
    completed.update(
        status="failed",
        error={"message": "You've hit your usage limit. Try again at 3:45 PM.", "codexErrorInfo": "usageLimitExceeded"},
    )
    after = copy.deepcopy(script["account/rateLimits/read"][0])
    after["result"]["rateLimits"]["primary"]["usedPercent"] = 100
    script["account/rateLimits/read"].append(after)
    session, program = codex(script)
    assert session.usage() == Usage(0.48, TOMORROW)
    with pytest.raises(UsageLimitReached) as raised:
        session.ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), LUNA)
    assert raised.value.resets_at == TOMORROW
    with pytest.raises(UsageLimitReached):
        session.usage()
    # Once before the question and once after the limit: none while the limit holds.
    assert len(program.params("account/rateLimits/read")) == 2


def test_a_tool_that_is_not_logged_in_or_not_installed_is_unavailable(codex: MakeCodex, codebase: Codebase) -> None:
    session, _ = codex(codex_script("not_logged_in.json"))
    with pytest.raises(NotLoggedIn):
        session.usage()
    with pytest.raises(NotLoggedIn):
        session.ask(codebase.folder, REPLY_OK, NUMBER.schema(), LUNA)
    with pytest.raises(NotInstalled):
        Codex(SETTINGS, (str(Path(codebase.folder) / "nowhere"),)).usage()


def test_an_unknown_model_is_an_error(codex: MakeCodex, codebase: Codebase) -> None:
    session, _ = codex(codex_script("no_such_model.json"))
    with pytest.raises(TurnFailed, match="The 'no-such-model-smog' model is not supported"):
        session.ask(codebase.folder, REPLY_OK, NUMBER.schema(), Agent.codex("no-such-model-smog", effort="low"))


def test_a_final_answer_that_is_not_json_is_no_answer(codex: MakeCodex, codebase: Codebase) -> None:
    script = answered()
    for message in turn_messages(script):
        if message["method"] == "item/completed" and message["params"]["item"]["type"] == "agentMessage":
            message["params"]["item"]["text"] = "I can't answer that."
    session, _ = codex(script)
    with pytest.raises(NoAnswer) as raised:
        session.ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), LUNA)
    assert raised.value.said == "I can't answer that."


def test_once_codex_has_exited_every_question_and_its_usage_are_an_error(codex: MakeCodex, codebase: Codebase) -> None:
    script = answered()
    script["thread/start"] = [{"exit": True}]
    session, _ = codex(script)
    assert session.usage() == Usage(0.48, TOMORROW)

    with pytest.raises(CodexError):
        session.ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), LUNA)
    with pytest.raises(CodexError):
        session.ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), LUNA)
    with pytest.raises(CodexError):
        session.usage()


def test_a_thread_that_codex_did_not_start_read_only_is_an_error(codex: MakeCodex, codebase: Codebase) -> None:
    script = answered()
    script["thread/start"][0]["result"]["sandbox"] = {"type": "workspaceWrite", "networkAccess": False}
    session, program = codex(script)
    with pytest.raises(NotReadOnly):
        session.ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), LUNA)
    assert program.params("turn/start") == []
