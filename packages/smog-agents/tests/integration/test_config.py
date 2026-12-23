"""Public configuration with real adapters and SDKs running controlled local programs."""

import asyncio
import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import pytest

from smog import Codebase, Evaluation
from smog.domain.errors import DomainError
from smog.ports import DependencyError
from smog_agents import Agent, ToolSettings, ask
from smog_agents.adapters.claude_code import ClaudeCode, ClaudeCodeError
from smog_agents.adapters.codex import Codex
from smog_agents.application.workflows import NoAgentAnswered
from smog_agents.domain.agents import Tool
from smog_agents.infrastructure import data
from tests.test_support.programs import ClaudeCodeProgram, CodexProgram, claude_code_output, codex_script
from tests.test_support.sessions import Session
from tests.test_support.shapes import Number

pytestmark = pytest.mark.anyio

type ToolName = Literal["claude", "codex"]
AGENTS = {"claude": Agent.claude_code("haiku", effort="low"), "codex": Agent.codex("test", effort="low")}


@pytest.fixture
def programs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    for name in AGENTS:
        (tmp_path / name).mkdir()
    output = claude_code_output("answered.jsonl", tmp_path)
    resets_at = int((datetime.now(UTC) + timedelta(hours=1)).timestamp())
    for event in output:
        if event.get("type") == "rate_limit_event":
            for window in event["rate_limit_info"]["unifiedWindows"].values():
                window["resetsAt"] = resets_at
    output.insert(
        0,
        {
            "smog_test_control": {
                "stage": "question",
                "started": str(tmp_path / "claude/started"),
                "release": str(tmp_path / "claude/release"),
            }
        },
    )
    claude = ClaudeCodeProgram(tmp_path / "claude", output)
    script = codex_script("answered.json", tmp_path)
    script["account/rateLimits/read"][0]["result"]["rateLimits"]["primary"]["resetsAt"] = resets_at
    script["_control"] = {
        "method": "turn/start",
        "after_reply": True,
        "started": str(tmp_path / "codex/started"),
        "release": str(tmp_path / "codex/release"),
    }
    codex = CodexProgram(tmp_path / "codex", script)

    def claude_session(config: ToolSettings) -> ClaudeCode:
        return ClaudeCode(config, claude.path)

    def codex_session(config: ToolSettings) -> Codex:
        return Codex(config, codex.command)

    monkeypatch.setattr(data, "ClaudeCode", claude_session)
    monkeypatch.setattr(data, "Codex", codex_session)
    monkeypatch.setattr(
        data, "SESSIONS", {tool: Session(fails=DependencyError("unexpected default session")) for tool in Tool}
    )
    data._configured_sessions.cache_clear()  # pyright: ignore[reportPrivateUsage]
    try:
        yield tmp_path
    finally:
        data._configured_sessions.cache_clear()  # pyright: ignore[reportPrivateUsage]


def starts(folder: Path) -> list[float]:
    return sorted(json.loads(path.read_text())["at"] for path in (folder / "started").glob("*"))


async def wait_for_starts(folder: Path, count: int) -> None:
    async with asyncio.timeout(10):
        while len(starts(folder)) < count:
            await asyncio.sleep(0.005)


@pytest.mark.parametrize("tool", ["claude", "codex"])
async def test_equal_configs_share_the_concurrency_cap(tool: ToolName, programs: Path) -> None:
    codebase = Codebase(programs)
    folder = programs / tool
    tasks = [
        asyncio.create_task(
            ask(
                codebase,
                codebase,
                f"Question {i}",
                Number,
                [AGENTS[tool]],
                config=ToolSettings(seconds_between_starts=0, max_concurrency=2),
            )
        )
        for i in range(3)
    ]
    try:
        await wait_for_starts(folder, 2)
        await asyncio.sleep(0.1)
        assert len(starts(folder)) == 2
        assert all(not task.done() for task in tasks)
        (folder / "release").touch()
        answers = await asyncio.gather(*tasks)
        assert [answer.value.number for answer in answers] == [42, 42, 42]
        assert len(starts(folder)) == 3
    finally:
        (folder / "release").touch()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


@pytest.mark.parametrize("tool", ["claude", "codex"])
async def test_equal_configs_keep_spacing_between_calls(tool: ToolName, programs: Path) -> None:
    codebase = Codebase(programs)
    folder = programs / tool
    (folder / "release").touch()
    for i in range(2):
        await ask(
            codebase,
            codebase,
            f"Question {i}",
            Number,
            [AGENTS[tool]],
            config=ToolSettings(seconds_between_starts=0.25),
        )
    first, second = starts(folder)
    assert second - first >= 0.25


async def test_config_preserves_usage_and_agent_fallback(programs: Path) -> None:
    # The first Claude response reports usage above this custom reserve; the next
    # distinct question must remember it and fall back without starting Claude.
    codebase = Codebase(programs)
    for name in AGENTS:
        (programs / name / "release").touch()
    agents = list(AGENTS.values())
    first = await ask(
        codebase, codebase, "First question", Number, agents, config=ToolSettings(seconds_between_starts=0, reserve=0.5)
    )
    assert first.agent == agents[0]
    second = await ask(
        codebase,
        codebase,
        "Second question",
        Number,
        agents,
        config=ToolSettings(seconds_between_starts=0, reserve=0.5),
    )
    assert second.agent == agents[1]
    assert len(starts(programs / "claude")) == len(starts(programs / "codex")) == 1


@pytest.mark.parametrize("code", ["oauth_org_not_allowed", "billing_error"])
async def test_unavailable_claude_subscription_falls_back_to_codex(programs: Path, code: str) -> None:
    output = claude_code_output("not_logged_in.jsonl", programs)
    for event in output:
        if event["type"] == "assistant":
            event["error"] = code
            event["message"]["content"][0]["text"] = "Subscription unavailable"
        if event["type"] == "result":
            event["result"] = "Subscription unavailable"
    ClaudeCodeProgram(programs / "claude", output)
    (programs / "codex/release").touch()
    codebase = Codebase(programs)
    config = ToolSettings(seconds_between_starts=0)
    answer = await ask(codebase, codebase, "Question", Number, list(AGENTS.values()), config=config)
    assert answer.agent == AGENTS["codex"]
    assert answer.value.number == 42
    with pytest.raises(NoAgentAnswered, match=code):
        await ask(codebase, codebase, "Claude only", Number, [AGENTS["claude"]], config=config)


async def test_unknown_claude_model_does_not_fall_back(programs: Path) -> None:
    ClaudeCodeProgram(programs / "claude", claude_code_output("no_such_model.jsonl", programs))
    (programs / "codex/release").touch()
    codebase = Codebase(programs)
    with pytest.raises(ClaudeCodeError):
        await ask(
            codebase, codebase, "Question", Number, list(AGENTS.values()), config=ToolSettings(seconds_between_starts=0)
        )
    assert not starts(programs / "codex")


async def test_different_configs_have_independent_capacity(programs: Path) -> None:
    codebase = Codebase(programs)
    folder = programs / "codex"
    tasks = [
        asyncio.create_task(
            ask(
                codebase,
                codebase,
                f"Question {i}",
                Number,
                [AGENTS["codex"]],
                config=ToolSettings(seconds_between_starts=0, max_concurrency=cap),
            )
        )
        for i, cap in enumerate((1, 2))
    ]
    try:
        await wait_for_starts(folder, 2)
        assert all(not task.done() for task in tasks)
    finally:
        (folder / "release").touch()
        await asyncio.gather(*tasks)


async def test_different_configs_share_pending_and_cached_answers(programs: Path) -> None:
    codebase = Codebase(programs)
    folder = programs / "codex"
    async with Evaluation():
        first = asyncio.create_task(
            ask(
                codebase,
                codebase,
                "Same question",
                Number,
                [AGENTS["codex"]],
                config=ToolSettings(seconds_between_starts=0),
            )
        )
        await wait_for_starts(folder, 1)
        # Codex's reported usage exceeds this reserve. If config changes the
        # cache key, this call fails rather than sharing the pending answer.
        second = asyncio.create_task(
            ask(
                codebase,
                codebase,
                "Same question",
                Number,
                [AGENTS["codex"]],
                config=ToolSettings(seconds_between_starts=0, reserve=0.01),
            )
        )
        try:
            await asyncio.sleep(0.1)
            assert not second.done()
            (folder / "release").touch()
            one, two = await asyncio.gather(first, second)
            assert one is two
        finally:
            (folder / "release").touch()
            first.cancel()
            second.cancel()
            await asyncio.gather(first, second, return_exceptions=True)
    cached = await ask(codebase, codebase, "Same question", Number, [AGENTS["codex"]], config=ToolSettings())
    assert cached is one
    assert len(starts(folder)) == 1


async def test_omitted_and_explicit_defaults_use_the_existing_sessions(
    programs: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    default = Session(answer={"number": 7, "place": {"file": "notes.txt", "line": None}, "certainty": "sure"})
    monkeypatch.setitem(data.SESSIONS, Tool.CODEX, default)
    codebase = Codebase(programs)
    (programs / "codex/release").touch()
    custom = await ask(
        codebase,
        codebase,
        "Custom",
        Number,
        [AGENTS["codex"]],
        config=ToolSettings(seconds_between_starts=0, max_concurrency=50),
    )
    omitted = await ask(codebase, codebase, "Omitted", Number, [AGENTS["codex"]])
    explicit = await ask(codebase, codebase, "Explicit", Number, [AGENTS["codex"]], config=ToolSettings())
    assert (custom.value.number, omitted.value.number, explicit.value.number) == (42, 7, 7)
    assert len(default.asked) == 2


@pytest.mark.parametrize(
    "settings",
    [
        {"max_concurrency": 0},
        {"max_concurrency": True},
        {"reserve": 0},
        {"reserve": float("nan")},
        {"seconds_between_starts": -1},
        {"seconds_between_starts": float("inf")},
    ],
)
async def test_invalid_public_settings_fail_before_provider_io(settings: dict[str, Any], programs: Path) -> None:
    codebase = Codebase(programs)
    with pytest.raises(DomainError):
        await ask(codebase, codebase, "Question", Number, list(AGENTS.values()), config=ToolSettings(**settings))
    assert not (programs / "claude/claude-record.json").exists()
    assert not (programs / "codex/codex-record.jsonl").exists()
