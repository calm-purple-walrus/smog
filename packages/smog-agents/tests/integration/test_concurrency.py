"""Exercise the real SDKs against controlled subprocesses, without model calls."""

import asyncio
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Literal

import pytest
from openai_codex.async_client import AsyncCodexClient

from smog.domain.codebase import Codebase
from smog.domain.targets import File
from smog_agents.adapters.claude_code import ClaudeCode
from smog_agents.adapters.codex import Codex
from smog_agents.application.workflows import Ask
from smog_agents.domain.agents import Agent, Question, Tool
from smog_agents.domain.usage import ToolSettings
from smog_agents.ports.agent_session import AgentSession
from tests.test_support.programs import ClaudeCodeProgram, CodexProgram, claude_code_output, codex_script
from tests.test_support.sessions import Session
from tests.test_support.shapes import NUMBER

pytestmark = pytest.mark.anyio

type ToolName = Literal["claude", "codex"]
QUESTION = Question(File("notes.txt", "42"), "Which number?")


def controlled(
    folder: Path, tool: ToolName, *, cap: int | None = None, gap: float = 0, startup: bool = False
) -> tuple[AgentSession, Agent, Path, Path]:
    folder.mkdir(exist_ok=True)
    started, release = folder / "started", folder / "release"
    settings = ToolSettings(seconds_between_starts=gap, max_concurrency=cap)
    if tool == "claude":
        output = claude_code_output("answered.jsonl")
        output.insert(
            0,
            {
                "smog_test_control": {
                    "stage": "initialize" if startup else "question",
                    "started": str(started),
                    "release": str(release),
                }
            },
        )
        program = ClaudeCodeProgram(folder, output)
        return ClaudeCode(settings, program.path), Agent.claude_code("haiku", effort="low"), started, release
    script = codex_script("answered.json")
    script["_control"] = {
        "method": "initialize" if startup else "turn/start",
        "after_reply": not startup,
        "started": str(started),
        "release": str(release),
    }
    program = CodexProgram(folder, script)
    return Codex(settings, program.command), Agent.codex("test", effort="low"), started, release


async def until(predicate: Callable[[], bool]) -> None:
    async with asyncio.timeout(10):
        while not predicate():
            await asyncio.sleep(0.005)


def markers(started: Path) -> list[Path]:
    return list(started.iterdir()) if started.exists() else []


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.parametrize("tool", ["claude", "codex"])
async def test_default_allows_five_questions_to_overlap_and_cleans_up(tool: ToolName, tmp_path: Path) -> None:
    session, agent, started, release = controlled(tmp_path, tool)
    tasks = [asyncio.create_task(session.ask(tmp_path, QUESTION, NUMBER.schema(), agent)) for _ in range(5)]
    try:
        await until(lambda: len(markers(started)) == 5)
        assert all(not task.done() for task in tasks)
        release.touch()
        answers = await asyncio.gather(*tasks)
        assert all(answer.value is not None for answer in answers)
        assert all(not alive(int(path.name)) for path in markers(started))
    finally:
        release.touch()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


@pytest.mark.parametrize("tool", ["claude", "codex"])
async def test_capacity_waiter_cancellation_does_not_lose_capacity(tool: ToolName, tmp_path: Path) -> None:
    session, agent, started, release = controlled(tmp_path, tool, cap=1)
    first = asyncio.create_task(session.ask(tmp_path, QUESTION, NUMBER.schema(), agent))
    await until(lambda: len(markers(started)) == 1)
    second = asyncio.create_task(session.ask(tmp_path, QUESTION, NUMBER.schema(), agent))
    try:
        await asyncio.sleep(0)
        second.cancel()
        with pytest.raises(asyncio.CancelledError):
            await second
        assert len(markers(started)) == 1
        release.touch()
        await first
        await session.ask(tmp_path, QUESTION, NUMBER.schema(), agent)
        assert len(markers(started)) == 2
    finally:
        release.touch()
        first.cancel()
        second.cancel()
        await asyncio.gather(first, second, return_exceptions=True)


@pytest.mark.parametrize("tool", ["claude", "codex"])
@pytest.mark.parametrize("startup", [False, True])
async def test_cancellation_reaps_the_child_even_when_cancelled_again(
    tool: ToolName, startup: bool, tmp_path: Path
) -> None:
    session, agent, started, _ = controlled(tmp_path, tool, startup=startup)
    task = asyncio.create_task(session.ask(tmp_path, QUESTION, NUMBER.schema(), agent))
    await until(lambda: len(markers(started)) == 1)
    pid = int(markers(started)[0].name)
    task.cancel()
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        async with asyncio.timeout(10):
            await task
    assert not alive(pid)


@pytest.mark.parametrize("tool", ["claude", "codex"])
async def test_actual_question_starts_are_spaced_while_responses_overlap(tool: ToolName, tmp_path: Path) -> None:
    session, agent, started, release = controlled(tmp_path, tool, gap=0.15)
    tasks = [asyncio.create_task(session.ask(tmp_path, QUESTION, NUMBER.schema(), agent)) for _ in range(2)]
    try:
        await until(lambda: len(markers(started)) == 2)
        times = sorted(json.loads(path.read_text())["at"] for path in markers(started))
        assert times[1] - times[0] >= 0.15
        assert all(not task.done() for task in tasks)
    finally:
        release.touch()
        await asyncio.gather(*tasks)


async def test_each_adapter_admits_independently(tmp_path: Path) -> None:
    claude, ca, cs, cr = controlled(tmp_path / "claude", "claude", cap=1)
    codex, xa, xs, xr = controlled(tmp_path / "codex", "codex", cap=1)
    tasks = [
        asyncio.create_task(claude.ask(tmp_path, QUESTION, NUMBER.schema(), ca)),
        asyncio.create_task(codex.ask(tmp_path, QUESTION, NUMBER.schema(), xa)),
    ]
    try:
        await until(lambda: len(markers(cs)) == len(markers(xs)) == 1)
        assert all(not task.done() for task in tasks)
    finally:
        cr.touch()
        xr.touch()
        await asyncio.gather(*tasks)


async def test_codex_cancellation_before_turn_start_reply_closes_its_server(tmp_path: Path) -> None:
    script = codex_script("answered.json")
    started = tmp_path / "started"
    script["_control"] = {"method": "turn/start", "started": str(started), "release": str(tmp_path / "release")}
    program = CodexProgram(tmp_path, script)
    session = Codex(ToolSettings(seconds_between_starts=0), program.command)
    agent = Agent.codex("test", effort="low")
    task = asyncio.create_task(session.ask(tmp_path, QUESTION, NUMBER.schema(), agent))
    await until(lambda: len(markers(started)) == 1)
    pid = int(markers(started)[0].name)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        async with asyncio.timeout(10):
            await task
    assert not alive(pid)


@pytest.mark.parametrize("tool", ["claude", "codex"])
async def test_cancelling_a_pacing_waiter_allows_the_next_question(tool: ToolName, tmp_path: Path) -> None:
    session, agent, started, release = controlled(tmp_path, tool, gap=0.25)
    release.touch()
    await session.ask(tmp_path, QUESTION, NUMBER.schema(), agent)
    waiting = asyncio.create_task(session.ask(tmp_path, QUESTION, NUMBER.schema(), agent))
    await asyncio.sleep(0.01)
    waiting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiting
    await session.ask(tmp_path, QUESTION, NUMBER.schema(), agent)
    times = sorted(json.loads(path.read_text())["at"] for path in markers(started))
    assert len(times) == 2 and times[1] - times[0] >= 0.25


@pytest.mark.parametrize("tool", ["claude", "codex"])
def test_an_adapter_can_be_reused_in_later_event_loops(tool: ToolName, tmp_path: Path) -> None:
    session, agent, started, release = controlled(tmp_path, tool, cap=1)
    release.touch()
    for _ in range(2):
        asyncio.run(session.ask(tmp_path, QUESTION, NUMBER.schema(), agent))
    assert len(markers(started)) == 2


@pytest.mark.parametrize("tool", ["claude", "codex"])
async def test_waiting_questions_recheck_usage_at_admission(tool: ToolName, tmp_path: Path) -> None:
    from datetime import UTC, datetime, timedelta

    from smog_agents.ports.agent_session import ReserveUsed

    session, agent, started, release = controlled(tmp_path, tool, gap=0.3)
    if tool == "claude":
        output_file = tmp_path / "claude-output.jsonl"
        lines = [json.loads(line) for line in output_file.read_text().splitlines()]
        for line in lines:
            if line.get("type") == "rate_limit_event":
                for window in line["rate_limit_info"]["unifiedWindows"].values():
                    window.update(utilization=0.95, resetsAt=int((datetime.now(UTC) + timedelta(hours=1)).timestamp()))
        output_file.write_text("".join(json.dumps(line) + "\n" for line in lines))
    else:
        usage_file = tmp_path / "usage"
        usage_file.write_text("10")
        script_file = tmp_path / "codex-script.json"
        script = json.loads(script_file.read_text())
        script["_control"]["usage_file"] = str(usage_file)
        script_file.write_text(json.dumps(script))
    first = asyncio.create_task(session.ask(tmp_path, QUESTION, NUMBER.schema(), agent))
    await until(lambda: len(markers(started)) == 1)
    second = asyncio.create_task(session.ask(tmp_path, QUESTION, NUMBER.schema(), agent))
    try:
        await asyncio.sleep(0)
        if tool == "codex":
            (tmp_path / "usage").write_text("95")
        release.touch()
        await first
        with pytest.raises(ReserveUsed):
            await second
        assert len(markers(started)) == 1
    finally:
        release.touch()
        first.cancel()
        second.cancel()
        await asyncio.gather(first, second, return_exceptions=True)


@pytest.mark.parametrize("cancel_again", [False, True])
@pytest.mark.parametrize("response", ["answered.jsonl", "not_logged_in.jsonl", "no_such_model.jsonl"])
async def test_claude_cancellation_during_shutdown_reaps_its_child_and_stays_cancelled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cancel_again: bool, response: str
) -> None:
    from claude_agent_sdk import ClaudeSDKClient

    output = claude_code_output(response)
    started, release = tmp_path / "started", tmp_path / "release"
    output.insert(0, {"smog_test_control": {"stage": "shutdown", "started": str(started), "release": str(release)}})
    program = ClaudeCodeProgram(tmp_path, output)
    disconnecting = asyncio.Event()
    disconnect = ClaudeSDKClient.disconnect

    async def observed_disconnect(client: ClaudeSDKClient) -> None:
        disconnecting.set()
        await disconnect(client)

    monkeypatch.setattr(ClaudeSDKClient, "disconnect", observed_disconnect)
    session = ClaudeCode(ToolSettings(seconds_between_starts=0), program.path)
    agent = Agent.claude_code("haiku", effort="low")
    task = asyncio.create_task(session.ask(tmp_path, QUESTION, NUMBER.schema(), agent))
    try:
        await until(lambda: disconnecting.is_set() and len(markers(started)) == 1)
        pid = int(markers(started)[0].name)
        assert alive(pid)
        task.cancel()
        if cancel_again:
            await asyncio.sleep(0)
            task.cancel()
        with pytest.raises(asyncio.CancelledError):
            async with asyncio.timeout(10):
                await task
        assert not alive(pid)
    finally:
        release.touch()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await until(lambda: all(not alive(int(path.name)) for path in markers(started)))


@pytest.mark.parametrize("cancel", [False, True])
async def test_codex_startup_failure_only_falls_back_when_not_cancelled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cancel: bool
) -> None:
    entered, release = asyncio.Event(), asyncio.Event()
    original_start = AsyncCodexClient.start

    async def delayed_start(client: AsyncCodexClient) -> None:
        entered.set()
        await release.wait()
        await original_start(client)

    monkeypatch.setattr(AsyncCodexClient, "start", delayed_start)
    codex = Codex(ToolSettings(seconds_between_starts=0), program=(str(tmp_path / "missing-codex"),))
    fallback = Session(answer={"number": 42, "place": {"file": "notes.txt", "line": None}, "certainty": "sure"})
    agents = (Agent.codex("test", effort="low"), Agent.claude_code("test", effort="low"))
    ask = Ask({Tool.CODEX: codex, Tool.CLAUDE_CODE: fallback})
    task = asyncio.create_task(ask(Codebase(tmp_path), QUESTION, NUMBER, agents))
    try:
        await entered.wait()
        if cancel:
            task.cancel()
            await asyncio.sleep(0)
        release.set()
        if cancel:
            with pytest.raises(asyncio.CancelledError):
                await task
            assert not fallback.asked
        else:
            assert (await task).agent == agents[1]
            assert len(fallback.asked) == 1
    finally:
        release.set()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
