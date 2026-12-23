import asyncio
import json
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path, PurePath, PurePosixPath
from typing import Any, get_args

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ClaudeSDKError,
    CLINotFoundError,
    ContentBlock,
    EffortLevel,
    RateLimitEvent,
    RateLimitInfo,
    ResultError,
    ResultMessage,
    ServerToolResultBlock,
    ServerToolUseBlock,
    TextBlock,
    ThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)
from claude_agent_sdk import Message as SdkMessage
from pydantic import BaseModel, Field, ValidationError

from smog.domain.paths import CodebasePath
from smog.ports import DependencyError
from smog_agents.domain.agents import Agent, Answer, Question, Tool
from smog_agents.domain.shapes import Json, Schema
from smog_agents.domain.transcripts import (
    Action,
    ListFiles,
    Message,
    Other,
    Read,
    Search,
    Step,
    ToolUse,
    Transcript,
    relative_to_codebase,
)
from smog_agents.domain.usage import KnownUsage, ToolSettings, Usage, UsageLimit
from smog_agents.ports.agent_session import (
    AgentSession,
    NoAnswer,
    NotInstalled,
    NotLoggedIn,
    ReserveUsed,
    ToolUnavailable,
    UsageLimitReached,
)

_TOOLS = ("Read", "Grep", "Glob")

_EFFORTS: dict[str, EffortLevel] = {effort: effort for effort in get_args(EffortLevel)}
"""The efforts that the SDK's type names. Claude Code answers with its default effort to any other."""


class UnknownEffort(DependencyError):
    """Claude Code does not take the agent's effort."""

    def __init__(self, agent: Agent):
        super().__init__(f"Claude Code has no effort {agent.effort.name!r}: it takes {', '.join(_EFFORTS)}")
        self.agent = agent


class ClaudeCodeError(DependencyError):
    """Claude Code failed, or said something that cannot be read."""

    def __init__(self, agent: Agent, error: Exception):
        super().__init__(f"{agent} failed: {error}")
        self.agent = agent
        self.error = error


class ClaudeCode(AgentSession):
    """Claude Code as the user has logged in and set it up. Of its built-in tools, its agents may use only Read, Grep
    and Glob; the tools of MCP servers that the user's or the codebase's settings allow may be usable too. Claude
    Code writes no record of a question to disk. Its usage is unknown until its first answer of the run."""

    def __init__(self, settings: ToolSettings, program: Path | None = None):
        """`program` is the Claude Code program to run in place of the one that the SDK bundles."""
        self._settings = settings
        self._program = program
        self._usage = KnownUsage()
        self._last_start: float | None = None
        """When the last session started, in seconds of `time.monotonic`. None before the first."""
        self._loop: asyncio.AbstractEventLoop | None = None
        self._active = 0
        self._start_lock = asyncio.Lock()
        self._capacity: asyncio.Semaphore | None = None

    async def ask(self, folder: PurePath, question: Question, schema: Schema, agent: Agent) -> Answer[Json]:
        """Raises UnknownEffort, before Claude Code runs, for an effort that Claude Code does not take."""
        options = self._options(folder, schema, agent)
        given = Path(folder).absolute()
        session = _Session(_Steps(PurePosixPath(given.resolve()), PurePosixPath(given)))

        async with self._slot():
            # The SDK opens task-affine AnyIO scopes. Keep the whole session in one
            # task. Forward cancellation only before cleanup starts; disconnect
            # must also finish when cancellation first arrives during normal exit.
            task = asyncio.create_task(self._run(question.text, options, session, agent))
            settled = asyncio.gather(task, return_exceptions=True)
            try:
                await asyncio.shield(settled)
            except asyncio.CancelledError:
                if not session.closing:
                    task.cancel()
                # Cancellation wins over session errors discovered during cleanup;
                # an unavailable-tool error must not start fallback work here.
                while not settled.done():
                    try:
                        await asyncio.shield(settled)
                    except asyncio.CancelledError:
                        pass
                raise
            task.result()

        if session.answer is None:
            raise NoAnswer(agent, session.said)
        return Answer(session.answer, agent, session.steps.transcript())

    async def usage(self) -> Usage | None:
        return self._known_usage()

    def _known_usage(self) -> Usage | None:
        now = datetime.now(UTC)
        limit = self._usage.limit_at(now)

        if limit is not None:
            raise UsageLimitReached(Tool.CLAUDE_CODE, limit.resets_at)

        return self._usage.tightest(now)

    @asynccontextmanager
    async def _slot(self) -> AsyncGenerator[None]:
        loop = asyncio.get_running_loop()
        if self._loop is not loop:
            if self._active:
                raise RuntimeError("an adapter cannot be used concurrently from different event loops")
            self._loop = loop
            self._start_lock = asyncio.Lock()
            limit = self._settings.max_concurrency
            self._capacity = None if limit is None else asyncio.Semaphore(limit)
        self._active += 1
        try:
            if self._capacity is None:
                yield
            else:
                async with self._capacity:
                    yield
        finally:
            self._active -= 1

    async def _wait_to_start(self) -> None:
        while True:
            now = time.monotonic()
            delay = self._settings.start_at(self._last_start, now) - now
            if delay <= 0:
                break
            await asyncio.sleep(delay)
        usage = self._known_usage()
        if usage is not None and usage.used >= self._settings.reserve:
            raise ReserveUsed(Tool.CLAUDE_CODE, usage, self._settings.reserve)

    def _options(self, folder: PurePath, schema: Schema, agent: Agent) -> ClaudeAgentOptions:
        effort = _EFFORTS.get(agent.effort.name)
        if effort is None:
            raise UnknownEffort(agent)

        return ClaudeAgentOptions(
            cwd=Path(folder),
            cli_path=self._program,
            model=agent.model.name,
            effort=effort,
            tools=list(_TOOLS),
            allowed_tools=list(_TOOLS),
            permission_mode="dontAsk",
            system_prompt={"type": "preset", "preset": "claude_code"},
            extra_args={"no-session-persistence": None},
            output_format={"type": "json_schema", "schema": schema.json},
        )

    async def _run(self, prompt: str, options: ClaudeAgentOptions, session: "_Session", agent: Agent) -> None:
        """Runs one session and notes what its messages say."""
        client = _Client(options, session)
        try:
            try:
                async with self._start_lock:
                    await self._wait_to_start()
                    await client.connect()
                    await client.query(prompt)
                    # Record after the SDK has sent the prompt, so slow startup
                    # cannot shorten the interval between actual question starts.
                    self._last_start = time.monotonic()
                async for message in client.receive_response():
                    self._note(message, session)
                    if isinstance(message, ResultMessage) and message.is_error:
                        raise ResultError(
                            message.result or "; ".join(message.errors or []),
                            data={"subtype": message.subtype, "result": message.result},
                        )
            finally:
                await client.disconnect()
        except (ClaudeSDKError, ValidationError) as error:
            raise _error(error, session, agent) from error

    def _note(self, message: SdkMessage, session: "_Session") -> None:
        """Notes what the message says about how the session ends and what the agent did, and records the usage it
        tells of."""
        match message:
            case ResultMessage(is_error=False, structured_output=answer, result=said):
                session.answer = answer
                session.said = said
            case AssistantMessage(error="authentication_failed"):
                session.unavailable = NotLoggedIn(Tool.CLAUDE_CODE)
            case AssistantMessage(error=code) if code in ("billing_error", "oauth_org_not_allowed"):
                session.unavailable = ToolUnavailable(
                    Tool.CLAUDE_CODE, f"Claude Code subscription unavailable ({code})"
                )
            case AssistantMessage(content=blocks):
                session.steps.add(blocks, by_agent=True)
            case UserMessage(content=str() as text):
                session.steps.add([TextBlock(text)], by_agent=False)
            case UserMessage(content=list() as blocks):
                session.steps.add(blocks, by_agent=False)
            case RateLimitEvent(rate_limit_info=info):
                self._record_usage(info, session)
            case _:
                pass

    def _record_usage(self, info: RateLimitInfo, session: "_Session") -> None:
        """Records the windows that the event tells of, and the usage limit when Claude Code has reached it."""
        windows = _RateLimitWindows.model_validate(info.raw).usage()
        self._usage = self._usage.with_windows(windows)

        if info.status == "rejected":
            session.limit = _limit(info)
            self._usage = self._usage.with_limit(session.limit)


class _Steps:
    """The steps of the transcript of one session."""

    def __init__(self, resolved: PurePosixPath, given: PurePosixPath):
        """`resolved` is the codebase's folder with its symbolic links resolved, which is Claude Code's working
        folder; `given` is the absolute folder as given. The agent may name a path in the folder in either form."""
        self._resolved = resolved
        self._given = given
        self._steps: list[Step] = []
        self._uses: dict[str, tuple[int, ToolUse]] = {}
        """Each tool use by its id, with its place in the steps."""

    def add(self, blocks: list[ContentBlock], by_agent: bool) -> None:
        """Adds what the blocks of a message say. `by_agent` tells whether the agent wrote the message, or Claude
        Code wrote it to the agent."""
        for block in blocks:
            match block:
                case TextBlock(text=text) if by_agent:
                    self._steps.append(Message(text))
                case TextBlock(text=text):
                    self._steps.append(Other("user", text))
                case ThinkingBlock(thinking=thinking):
                    self._steps.append(Other("thinking", thinking))
                case ToolUseBlock(id=use, name=name, input=given):
                    self._use(use, ToolUse(name, _json(given), self._actions(name, given), None))
                case ServerToolUseBlock(id=use, name=name, input=given):
                    self._use(use, ToolUse(name, _json(given), (), None))
                case ToolResultBlock(tool_use_id=use, content=content):
                    self._output(use, _output(content))
                case ServerToolResultBlock(tool_use_id=use, content=content):
                    self._output(use, _json(content))

    def transcript(self) -> Transcript:
        return Transcript(tuple(self._steps))

    def _use(self, use: str, step: ToolUse) -> None:
        self._uses[use] = (len(self._steps), step)
        self._steps.append(step)

    def _output(self, use: str, output: str | None) -> None:
        """Gives the tool use its output, which comes in a later message. An output whose use the steps do not hold
        is a step of its own."""
        match self._uses.get(use):
            case (at, step):
                self._steps[at] = replace(step, output=output)
            case None:
                self._steps.append(Other("tool_result", output or ""))

    def _actions(self, tool: str, given: dict[str, Any]) -> tuple[Action, ...]:
        """The reads, searches and listings of files that a use of a built-in tool makes."""
        match tool:
            case "Read":
                read = _ReadInput.model_validate(given)
                return (Read(self._path(read.file_path)),)
            case "Grep":
                grep = _PatternInput.model_validate(given)
                return (Search(grep.pattern, self._optional_path(grep.path)),)
            case "Glob":
                glob = _PatternInput.model_validate(given)
                return (ListFiles(glob.pattern, self._optional_path(glob.path)),)
            case _:
                return ()

    def _path(self, named: str) -> CodebasePath | PurePosixPath:
        """The path that Claude Code names, as the transcript gives it. A relative path is taken within Claude Code's
        working folder."""
        return relative_to_codebase(self._resolved / named, (self._resolved, self._given))

    def _optional_path(self, named: str | None) -> CodebasePath | PurePosixPath | None:
        return None if named is None else self._path(named)


@dataclass
class _Session:
    """What one session said."""

    steps: _Steps
    answer: Json = None
    """None until a result gives the answer, which is never null: its schema is that of an object."""
    said: str | None = None
    """The text of the result."""
    unavailable: ToolUnavailable | None = None
    limit: UsageLimit | None = None
    closing: bool = False


class _Client(ClaudeSDKClient):
    def __init__(self, options: ClaudeAgentOptions, session: _Session):
        super().__init__(options=options)
        self._session = session

    async def disconnect(self) -> None:
        # connect() can also initiate cleanup internally after a startup failure.
        # Mark both paths before the first await, without leaving the owning task.
        self._session.closing = True
        await super().disconnect()


class _ReadInput(BaseModel):
    """The input of Read, which the SDK leaves untyped."""

    file_path: str


class _PatternInput(BaseModel):
    """The input of Grep and of Glob, which the SDK leaves untyped."""

    pattern: str
    path: str | None = None


class _Window(BaseModel):
    utilization: float = Field(ge=0, le=1)
    resets_at: datetime = Field(alias="resetsAt")

    def usage(self) -> Usage:
        return Usage(self.utilization, self.resets_at)


class _RateLimitWindows(BaseModel):
    """The windows of a rate limit event, with the share used of each. The SDK leaves them untyped."""

    unified_windows: dict[str, _Window] = Field(alias="unifiedWindows")

    def usage(self) -> dict[str, Usage]:
        return {name: window.usage() for name, window in self.unified_windows.items()}


def _limit(info: RateLimitInfo) -> UsageLimit:
    if info.resets_at is None:
        return UsageLimit(None)
    return UsageLimit(datetime.fromtimestamp(info.resets_at, UTC))


def _output(content: str | list[dict[str, Any]] | None) -> str | None:
    match content:
        case list():
            # Blocks, such as text and images, which the SDK leaves untyped: the transcript gives their JSON.
            return _json(content)
        case _:
            return content


def _json(value: dict[str, Any] | list[dict[str, Any]]) -> str:
    """A value that the SDK leaves untyped, as the transcript gives it."""
    return json.dumps(value, ensure_ascii=False)


def _error(error: ClaudeSDKError | ValidationError, session: _Session, agent: Agent) -> DependencyError:
    """The port's error for a session that ended with `error`, given what the session said before."""
    match error:
        case CLINotFoundError():
            return NotInstalled(Tool.CLAUDE_CODE)
        case ResultError() if session.limit is not None:
            return UsageLimitReached(Tool.CLAUDE_CODE, session.limit.resets_at)
        case ResultError() if session.unavailable is not None:
            return session.unavailable
        case ResultError(subtype="error_max_structured_output_retries", result=said):
            return NoAnswer(agent, said)
        case _:
            return ClaudeCodeError(agent, error)
