"""The adapters with the real tools, logged in as the user. Each test asks a cheap model one question about one file,
for an answer in a small shape, and runs only with `SMOG_AGENTS_LIVE=1`.

An agent may answer without reading the file (see the README's limitations), so the tests check the number only when
the transcript shows that the agent read the file."""

import os
from pathlib import Path

import pytest

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog.domain.targets import File
from smog_agents.adapters.claude_code import ClaudeCode
from smog_agents.adapters.codex import Codex
from smog_agents.domain.agents import Agent, Answer, Question
from smog_agents.domain.shapes import Json
from smog_agents.domain.usage import ToolSettings
from tests.test_support.shapes import NUMBER

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(os.environ.get("SMOG_AGENTS_LIVE") != "1", reason="asks the real tools"),
]

HAIKU = Agent.claude_code("haiku", effort="low")
LUNA = Agent.codex("gpt-6-luna", effort="low")

WHICH_NUMBER = Question(
    File("notes.txt", "The answer is 42.\n"), "Read the file. Which number does it name, and where?"
)


@pytest.fixture
def codebase(tmp_path: Path) -> Codebase:
    (tmp_path / "notes.txt").write_text("The answer is 42.\n")
    return Codebase(tmp_path)


def check(answer: Answer[Json], agent: Agent) -> None:
    """Checks that the answer fits the shape, and that it names the file's number if the agent read the file."""
    number = NUMBER.value(answer.value, agent)

    if CodebasePath("notes.txt") in answer.transcript.read:
        assert number.number == 42, answer.transcript


async def test_claude_code_answers_in_the_shape_and_then_knows_its_usage(codebase: Codebase) -> None:
    session = ClaudeCode(ToolSettings())
    check((await session.ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), HAIKU)), HAIKU)
    assert (await session.usage()) is not None


async def test_codex_knows_its_usage_and_answers_in_the_shape(codebase: Codebase) -> None:
    session = Codex(ToolSettings())
    assert (await session.usage()) is not None
    check((await session.ask(codebase.folder, WHICH_NUMBER, NUMBER.schema(), LUNA)), LUNA)
