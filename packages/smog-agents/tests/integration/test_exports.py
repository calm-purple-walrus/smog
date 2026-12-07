"""What a smog script uses of smog-agents, and the `smog` command with such a script, with sessions that stand in
for Claude Code and Codex."""

import json
from datetime import UTC, datetime
from pathlib import Path, PurePath

import pytest

import smog_agents
from smog.domain.paths import CodebasePath
from smog.infrastructure.cli import main
from smog_agents.domain.agents import Agent, Answer, Question, Tool
from smog_agents.domain.shapes import Json, Schema
from smog_agents.domain.transcripts import Read, ToolUse, Transcript
from smog_agents.domain.usage import Usage
from smog_agents.infrastructure import data
from smog_agents.ports.agent_session import AgentSession
from tests.test_support.sessions import Session

SCRIPT = """
from dataclasses import dataclass, field
from typing import Literal

from smog import Block, Warn, gate, measurement, policy
from smog_agents import Agent, ask

AGENTS = (Agent.claude_code("opus", effort="high"), Agent.codex("gpt-6-astra", effort="high"))
PROMPT = "Rate the cohesion of this codebase."


@dataclass(frozen=True)
class Cohesion:
    rating: Literal[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10] = field(
        metadata={"description": "0 is no cohesion, 10 is the most"}
    )
    reason: str


@measurement(always_print=True)
async def cohesion(codebase):
    return (await ask(codebase, codebase, PROMPT, Cohesion, AGENTS)).value.rating


@policy
async def codebases_are_cohesive(codebase):
    answer = await ask(codebase, codebase, PROMPT, Cohesion, AGENTS)
    if not answer.transcript.read:
        yield Warn(codebase, f"{answer.agent} rated the cohesion without reading a file:\\n{answer.transcript}")
    elif answer.value.rating < 5:
        yield Warn(codebase, f"cohesion {answer.value.rating}, rated by {answer.agent}: {answer.value.reason}")


@gate
async def cohesion_does_not_drop(base, head):
    before, after = await cohesion(base), await cohesion(head)
    if after < before:
        yield Block(head, f"cohesion {before} -> {after}")
"""


class Rater(AgentSession):
    """Stands in for a tool whose agents read `rating.txt` of the codebase and answer with what it says, and lists
    the folders it was asked about."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    async def ask(self, folder: PurePath, question: Question, schema: Schema, agent: Agent) -> Answer[Json]:
        self.asked.append(folder.name)
        text = (Path(folder) / "rating.txt").read_text()
        rating: Json = {"rating": int(text), "reason": "rating.txt says so"}
        read = ToolUse("Read", '{"file_path": "rating.txt"}', (Read(CodebasePath("rating.txt")),), text)
        return Answer(rating, agent, Transcript((read,)))

    async def usage(self) -> Usage | None:
        return None


def test_smog_agents_exports_everything_a_smog_script_uses_of_it() -> None:
    assert set(smog_agents.__all__) == {
        "Agent",
        "Answer",
        "ListFiles",
        "Message",
        "Other",
        "Read",
        "Search",
        "ToolSettings",
        "ToolUse",
        "Transcript",
        "ask",
    }


def test_the_smog_command_runs_a_script_that_asks_agents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name, rating in (("base", "6"), ("head", "4")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "rating.txt").write_text(rating)
    (tmp_path / "smog.py").write_text(SCRIPT)
    monkeypatch.setenv("COLUMNS", "120")
    claude_code, codex = Session(Usage(0.95, datetime(2026, 11, 28, 15, 30, tzinfo=UTC))), Rater()
    monkeypatch.setitem(data.SESSIONS, Tool.CLAUDE_CODE, claude_code)
    monkeypatch.setitem(data.SESSIONS, Tool.CODEX, codex)
    status = main([f"--head={tmp_path / 'head'}", f"--base={tmp_path / 'base'}", str(tmp_path / "smog.py")])
    printed = capsys.readouterr()
    lines = [line for line in printed.out.splitlines() if line and not line.startswith(("┏", "┃", "┡", "│", "└"))]
    assert (status, printed.err) == (1, "")
    footer = lines.pop()
    assert footer.startswith("Full report: ")
    assert "\n\nFull report: " in printed.out
    saved = json.loads(Path(footer.removeprefix("Full report: ")).read_text())
    assert saved["exit_code"] == status
    assert saved["measurements"] and saved["sections"]
    assert lines == [
        "Smog blocked · 1 warning",
        "❌ Blockers (1)",
        "    gate cohesion_does_not_drop",
        "        codebase: cohesion 6 -> 4",
        "⚠️ Warnings (1)",
        "    policy codebases_are_cohesive",
        "        codebase: cohesion 4, rated by Codex gpt-6-astra (high effort): rating.txt says so",
    ]
    # Claude Code has used more than its reserve, and each codebase is asked once.
    assert (claude_code.asked, sorted(codex.asked)) == ([], ["base", "head"])
