import asyncio
import json
import time
from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager, contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path, PurePath, PurePosixPath

from openai_codex.async_client import AsyncCodexClient
from openai_codex.client import CodexClient, CodexConfig
from openai_codex.errors import CodexError as CodexSdkError
from openai_codex.generated.v2_all import (
    AgentMessageThreadItem,
    ApprovalsReviewer,
    AskForApproval,
    AskForApprovalValue,
    CodexErrorInfo,
    CodexErrorInfoValue,
    CommandExecutionThreadItem,
    GetAccountParams,
    GetAccountRateLimitsParams,
    GetAccountRateLimitsResponse,
    HttpConnectionFailed,
    HttpConnectionFailedCodexErrorInfo,
    ItemCompletedNotification,
    ListFilesCommandAction,
    MessagePhase,
    RateLimitSnapshot,
    RateLimitWindow,
    ReadCommandAction,
    ReadOnlySandboxPolicy,
    SandboxMode,
    SandboxPolicy,
    SearchCommandAction,
    ThreadItem,
    ThreadStartParams,
    ThreadStartResponse,
    Turn,
    TurnCompletedNotification,
    TurnError,
    UnknownCommandAction,
    UserMessageThreadItem,
)
from openai_codex.models import JsonObject

from smog.domain.errors import DomainError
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
    UsageLimitReached,
)

_DECLINED: dict[str, JsonObject] = {
    "item/commandExecution/requestApproval": {"decision": "decline"},
    "item/fileChange/requestApproval": {"decision": "decline"},
    "item/permissions/requestApproval": {"permissions": {}},
    "mcpServer/elicitation/request": {"action": "decline"},
}
"""The answer to each request of the app-server for approval: a refusal. The SDK's own answer would approve commands
and file changes."""

_READ_ONLY = SandboxPolicy(ReadOnlySandboxPolicy(type="readOnly", network_access=False))
_NEVER = AskForApproval(AskForApprovalValue.never)


class CodexError(DependencyError):
    """Codex failed, or said something that cannot be read."""

    def __init__(self, error: Exception):
        super().__init__(f"Codex failed: {error}")
        self.error = error


class TurnFailed(DependencyError):
    """Codex could not answer the agent's question."""

    def __init__(self, agent: Agent, error: TurnError):
        super().__init__(f"{agent} failed: {error.message}")
        self.agent = agent
        self.error = error


class NotReadOnly(DependencyError):
    """Codex started a thread that may change files, use the network or ask for approval."""

    def __init__(self, thread: ThreadStartResponse):
        super().__init__("Codex did not start the thread read-only, without network and without approvals")
        self.sandbox = thread.sandbox
        self.approval_policy = thread.approval_policy


class Codex(AgentSession):
    """Read-only Codex questions, each with its own app-server and ephemeral thread.

    Requests share only this adapter's pacing and known usage. Each server closes
    before its question returns, including on failure or cancellation.
    """

    def __init__(self, settings: ToolSettings, program: tuple[str, ...] | None = None):
        self._settings = settings
        self._program = program
        self._usage = KnownUsage()
        self._last_start: float | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._active = 0
        self._start_lock = asyncio.Lock()
        self._capacity: asyncio.Semaphore | None = None

    async def ask(self, folder: PurePath, question: Question, schema: Schema, agent: Agent) -> Answer[Json]:
        self._known_usage()
        async with self._slot(), self._client() as client:
            with _codex_errors():
                async with self._start_lock:
                    await self._wait_to_start()
                    await self._read_usage(client)
                    usage = self._known_usage()
                    if usage is not None and usage.used >= self._settings.reserve:
                        raise ReserveUsed(Tool.CODEX, usage, self._settings.reserve)
                    thread_id = await _start_thread(client, folder, agent)
                    try:
                        turn_id = (
                            await client.turn_start(
                                thread_id, question.text, {"effort": agent.effort.name, "outputSchema": schema.json}
                            )
                        ).turn.id
                    finally:
                        self._last_start = time.monotonic()
                turn, items = await _run_turn(client, turn_id)
            if turn.error is not None:
                raise await self._error(client, turn.error, agent)

        given = Path(folder).absolute()
        reply = _Reply.of(items, (PurePosixPath(given), PurePosixPath(given.resolve())))
        return Answer(_parsed(reply.answer, agent), agent, reply.transcript)

    async def usage(self) -> Usage | None:
        self._known_usage()
        async with self._client() as client:
            await self._read_usage(client)
        return self._known_usage()

    def _known_usage(self) -> Usage | None:
        now = datetime.now(UTC)
        limit = self._usage.limit_at(now)
        if limit is not None:
            raise UsageLimitReached(Tool.CODEX, limit.resets_at)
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
        self._known_usage()

    @asynccontextmanager
    async def _client(self) -> AsyncGenerator[AsyncCodexClient]:
        # FIXME: Measure startup and memory costs before retaining one server per question.
        # Separate processes isolate cancellation, but queued questions start servers
        # before turn admission. The SDK supports shared-server conversations; sharing
        # requires explicit lifetime ownership and cancellation scoped to each turn.
        client = _ReadOnlyClient(CodexConfig(launch_args_override=self._program, experimental_api=False))
        try:
            # start() offloads process creation in the SDK. Finish that operation
            # before closing, even when cancelled during startup.
            try:
                await _complete(asyncio.create_task(client.start()))
            except FileNotFoundError as error:
                raise NotInstalled(Tool.CODEX) from error
            with _codex_errors():
                await client.initialize()
                yield client
        finally:
            with suppress(BrokenPipeError):
                await _complete(asyncio.create_task(client.close()))

    async def _read_usage(self, client: AsyncCodexClient) -> None:
        with _codex_errors():
            account = await client.account_read(GetAccountParams(refresh_token=False))
            if account.account is None:
                raise NotLoggedIn(Tool.CODEX)
            params = GetAccountRateLimitsParams(exclude_reset_credit_details=True)
            limits = await client.request(
                "account/rateLimits/read",
                params.model_dump(by_alias=True, exclude_none=True, mode="json"),
                response_model=GetAccountRateLimitsResponse,
            )
            windows = _windows(limits.rate_limits)
        self._usage = self._usage.with_windows(windows)

    async def _error(self, client: AsyncCodexClient, error: TurnError, agent: Agent) -> DependencyError:
        match error.codex_error_info:
            case CodexErrorInfo(root=CodexErrorInfoValue.usage_limit_exceeded):
                await self._read_usage(client)
                tightest = self._usage.tightest(datetime.now(UTC))
                limit = UsageLimit(None if tightest is None else tightest.resets_at)
                self._usage = self._usage.with_limit(limit)
                return UsageLimitReached(Tool.CODEX, limit.resets_at)
            case CodexErrorInfo(
                root=HttpConnectionFailedCodexErrorInfo(
                    http_connection_failed=HttpConnectionFailed(http_status_code=HTTPStatus.UNAUTHORIZED)
                )
            ):
                return NotLoggedIn(Tool.CODEX)
            case _:
                return TurnFailed(agent, error)


class _ReadOnlyClient(AsyncCodexClient):
    def __init__(self, config: CodexConfig):
        # SDK 0.172's async constructor omits approval_handler. Its async methods
        # delegate to _sync; initialize that client with explicit refusal until the
        # SDK exposes this setting in its async API.
        self._sync = CodexClient(config, approval_handler=lambda method, _: _DECLINED.get(method, {}))


async def _complete[Value](task: asyncio.Task[Value]) -> Value:
    """Finish a bounded SDK startup/close before propagating cancellation."""
    completed = asyncio.gather(task, return_exceptions=True)
    cancelled = False
    while not completed.done():
        try:
            await asyncio.shield(completed)
        except asyncio.CancelledError:
            cancelled = True
    completed.result()
    if cancelled:
        raise asyncio.CancelledError
    return task.result()


@contextmanager
def _codex_errors() -> Generator[None]:
    """Raises CodexError in place of what the SDK raises when Codex fails, has exited or says something that cannot be
    read."""
    try:
        yield
    except (CodexSdkError, BrokenPipeError, ValueError, DomainError) as error:
        raise CodexError(error) from error


async def _start_thread(client: AsyncCodexClient, folder: PurePath, agent: Agent) -> str:
    """Starts a thread in the folder that is read-only, never asks for approval and is not kept. Returns its id."""
    thread = await client.thread_start(
        ThreadStartParams(
            model=agent.model.name,
            cwd=str(folder),
            sandbox=SandboxMode.read_only,
            approval_policy=_NEVER,
            # The user's settings may name another reviewer of requests for approval, such as `auto_review`.
            approvals_reviewer=ApprovalsReviewer.user,
            ephemeral=True,
        )
    )

    if thread.sandbox != _READ_ONLY or thread.approval_policy != _NEVER:
        raise NotReadOnly(thread)

    return thread.thread.id


async def _run_turn(client: AsyncCodexClient, turn_id: str) -> tuple[Turn, list[ThreadItem]]:
    """The completed turn and its items. The question owns and closes the server."""
    items: list[ThreadItem] = []

    try:
        while True:
            match (await client.next_turn_notification(turn_id)).payload:
                case ItemCompletedNotification(item=item):
                    items.append(item)
                case TurnCompletedNotification(turn=turn):
                    return turn, items
                case _:
                    pass
    finally:
        client.unregister_turn_notifications(turn_id)


@dataclass(frozen=True)
class _Reply:
    """What the agent said and did in its turn."""

    answer: str | None
    """The last final answer. None when there is none."""
    transcript: Transcript

    @staticmethod
    def of(items: list[ThreadItem], folders: tuple[PurePosixPath, PurePosixPath]) -> "_Reply":
        """`folders` are the codebase's absolute folder as given, which is Codex's working folder, and the same folder
        with its symbolic links resolved. The agent may name a path in the folder in either form, such as one that
        `pwd` printed."""
        answer: str | None = None
        steps: list[Step] = []

        for item in items:
            match item.root:
                case UserMessageThreadItem():
                    # The question, which the transcript does not repeat.
                    pass
                case AgentMessageThreadItem(phase=MessagePhase.final_answer, text=text):
                    answer = text
                    steps.append(Message(text))
                case AgentMessageThreadItem(text=text):
                    steps.append(Message(text))
                case CommandExecutionThreadItem() as command:
                    steps.append(
                        ToolUse(command.type, command.command, _actions(command, folders), command.aggregated_output)
                    )
                case other:
                    # The transcript has no step of this kind: it gives the item as JSON, as the SDK reads it and
                    # without the fields that are null.
                    steps.append(Other(other.type, other.model_dump_json(by_alias=True, exclude_none=True)))

        return _Reply(answer, Transcript(tuple(steps)))


def _actions(command: CommandExecutionThreadItem, folders: tuple[PurePosixPath, PurePosixPath]) -> tuple[Action, ...]:
    """The reads, searches and listings of files that Codex makes out in the command."""
    ran_in = PurePosixPath(command.cwd.root)
    actions: list[Action] = []

    for action in command.command_actions:
        match action.root:
            case ReadCommandAction(path=path):
                actions.append(Read(_path(path.root, ran_in, folders)))
            case SearchCommandAction(query=query, path=path):
                actions.append(Search(query, _optional_path(path, ran_in, folders)))
            case ListFilesCommandAction(path=path):
                actions.append(ListFiles(None, _optional_path(path, ran_in, folders)))
            case UnknownCommandAction():
                # Codex cannot tell what this part of the command does.
                pass

    return tuple(actions)


def _path(
    named: str, ran_in: PurePosixPath, folders: tuple[PurePosixPath, PurePosixPath]
) -> CodebasePath | PurePosixPath:
    """The path that Codex names in a command, as the transcript gives it. Codex names a path as absolute or relative
    to `ran_in`, the absolute folder that the command ran in."""
    return relative_to_codebase(ran_in / named, folders)


def _optional_path(
    named: str | None, ran_in: PurePosixPath, folders: tuple[PurePosixPath, PurePosixPath]
) -> CodebasePath | PurePosixPath | None:
    return None if named is None else _path(named, ran_in, folders)


def _parsed(answer: str | None, agent: Agent) -> Json:
    """The JSON of the final answer. Raises NoAnswer when there is no final answer or it is not JSON."""
    if answer is None:
        raise NoAnswer(agent, None)

    try:
        return json.loads(answer)
    except json.JSONDecodeError as error:
        raise NoAnswer(agent, answer) from error


def _windows(snapshot: RateLimitSnapshot) -> dict[str, Usage]:
    """The windows of the snapshot by their place in it."""
    windows: dict[str, Usage] = {}
    if snapshot.primary is not None:
        windows["primary"] = _usage(snapshot.primary)
    if snapshot.secondary is not None:
        windows["secondary"] = _usage(snapshot.secondary)
    return windows


def _usage(window: RateLimitWindow) -> Usage:
    resets_at = None if window.resets_at is None else datetime.fromtimestamp(window.resets_at, UTC)
    return Usage(window.used_percent / 100, resets_at)
