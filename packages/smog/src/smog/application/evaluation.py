"""Async evaluation owns pending work; codebases retain only completed values."""

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable, Hashable, Iterable
from contextvars import ContextVar, Token
from dataclasses import dataclass
from types import TracebackType
from typing import Self, cast

from smog.domain.codebase import Codebase, Measured, MeasurementDefinition
from smog.domain.errors import DomainError, describe_error
from smog.domain.findings import Finding
from smog.domain.policies import Findings, Gate, Outcome, Policy, checked_finding
from smog.domain.targets import Target

_current: ContextVar["Evaluation | None"] = ContextVar("smog_evaluation", default=None)
_dependencies: ContextVar[tuple[Hashable, ...]] = ContextVar("smog_dependencies", default=())


@dataclass
class _Pending:
    task: asyncio.Task[object]
    waiters: int = 0


class Evaluation:
    """Own concurrent measurements and data reads for one run or explicit async scope."""

    def __init__(self) -> None:
        self._pending: dict[Hashable, _Pending] = {}
        self._tasks: set[asyncio.Task[object]] = set()
        self._waiting: dict[Hashable, dict[Hashable, int]] = {}
        self._token: Token[Evaluation | None] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    @staticmethod
    def current() -> "Evaluation | None":
        return _current.get()

    async def __aenter__(self) -> Self:
        if self._token is not None:
            raise RuntimeError("this Evaluation already has an active scope")
        self._loop = asyncio.get_running_loop()
        self._token = _current.set(self)
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, traceback: TracebackType | None
    ) -> None:
        token = self._token
        if token is None:
            raise RuntimeError("this Evaluation has no active scope")
        self._token = None
        _current.reset(token)
        try:
            await _cancel_and_drain(list(self._tasks))
        finally:
            self._pending.clear()
            self._tasks.clear()
            self._waiting.clear()
            self._loop = None

    async def data[Value](self, codebase: Codebase, key: Hashable, read: Callable[[], Awaitable[Value]]) -> Value:
        """Cache successful data reads, sharing pending work between concurrent callers."""
        self._check_scope()
        try:
            return cast(Value, codebase.cached_data(key))
        except KeyError:
            pass
        operation = (id(codebase), "data", key)

        async def compute() -> Value:
            value = await read()
            self._check_owner(operation)
            return codebase.data(key, lambda: value)

        return await self._shared(operation, compute)

    async def measure[Value](
        self, measurement: "AsyncMeasurement[Value]", codebase: Codebase, target: Target | None
    ) -> Measured[Value]:
        self._check_scope()
        result = codebase.recorded(measurement, target)
        if result is not None:
            return result
        operation = (id(codebase), "measurement", measurement, target)

        async def compute() -> Measured[Value]:
            try:
                value = await measurement.made_of(codebase, target)
            except Exception as error:
                self._check_owner(operation)
                codebase.record_failure(measurement, target, error)
                raise
            self._check_owner(operation)
            return codebase.record(measurement, target, value)

        return await self._shared(operation, compute)

    async def outcome(self, rule: Policy | Gate, *codebases: Codebase) -> Outcome:
        """Collect sync or async findings, retaining findings yielded before an error."""
        self._check_scope()
        closing = False

        async def collect() -> Outcome:
            nonlocal closing
            findings: list[Finding] = []
            try:
                produced: Findings
                if isinstance(rule, Policy):
                    produced = rule.findings(codebases[0])
                else:
                    produced = rule.findings(codebases[0], codebases[1])
                if isinstance(produced, Awaitable):
                    produced = await produced
                if isinstance(produced, Iterable):
                    for found in produced:
                        findings.append(checked_finding(found, codebases))
                else:
                    try:
                        async for found in produced:
                            findings.append(checked_finding(found, codebases))
                    finally:
                        closing = True
                        if isinstance(produced, AsyncGenerator):
                            await produced.aclose()
            except Exception as error:  # noqa: BLE001 user scripts may raise any exception
                return Outcome(rule, tuple(findings), describe_error(error))
            finally:
                closing = True
                await _cancel_and_drain(list(self._tasks))
            return Outcome(rule, tuple(findings))

        # Iteration and closure stay in one task: async generators can contain
        # task-affine resource scopes. Once closure starts, defer caller cancellation.
        collector = asyncio.create_task(collect())
        try:
            return await asyncio.shield(collector)
        except asyncio.CancelledError:
            if not closing and not collector.done() and not collector.cancelling():
                collector.cancel()
            await _drain([collector])
            raise

    def _check_scope(self) -> None:
        if self._token is None or self._loop is not asyncio.get_running_loop():
            raise RuntimeError("use Evaluation within its active async scope and event loop")

    def _check_owner(self, key: Hashable) -> None:
        task = asyncio.current_task()
        pending = self._pending.get(key)
        # Cancelled work may return or fail during cleanup. Once retired, it must
        # not publish into the completed cache, even if no retry has finished yet.
        # An eager task can finish before create_task returns and registers it.
        if (
            self._token is None
            or task is None
            or task.cancelling()
            or task in self._tasks
            and (pending is None or pending.task is not task)
        ):
            raise asyncio.CancelledError

    async def _shared[Value](self, key: Hashable, compute: Callable[[], Awaitable[Value]]) -> Value:
        ancestry = _dependencies.get()
        parent = ancestry[-1] if ancestry else None
        if key in ancestry or (parent is not None and self._depends_on(key, parent)):
            raise DomainError("a measurement or data read depends on itself")
        if parent is not None:
            dependencies = self._waiting.setdefault(parent, {})
            dependencies[key] = dependencies.get(key, 0) + 1
        pending = self._pending.get(key)
        if pending is None:

            async def run() -> Value:
                token = _dependencies.set((*_dependencies.get(), key))
                try:
                    return await compute()
                finally:
                    _dependencies.reset(token)

            pending = _Pending(asyncio.create_task(run()))
            self._pending[key] = pending
            self._tasks.add(pending.task)
            pending.task.add_done_callback(self._tasks.discard)
        pending.waiters += 1
        try:
            return cast(Value, await asyncio.shield(pending.task))
        finally:
            if parent is not None:
                dependencies = self._waiting[parent]
                dependencies[key] -= 1
                if not dependencies[key]:
                    del dependencies[key]
                if not dependencies:
                    del self._waiting[parent]
            pending.waiters -= 1
            if pending.waiters == 0:
                # Retire the computation before awaiting cleanup. New callers must
                # not inherit cancellation from the previous last waiter.
                if self._pending.get(key) is pending:
                    del self._pending[key]
                await _cancel_and_drain([pending.task])

    def _depends_on(self, start: Hashable, target: Hashable) -> bool:
        remaining = [start]
        seen: set[Hashable] = set()
        while remaining:
            current = remaining.pop()
            if current == target:
                return True
            if current not in seen:
                seen.add(current)
                remaining.extend(self._waiting.get(current, {}))
        return False


class AsyncMeasurement[Value](MeasurementDefinition[Value]):
    """An awaitable measurement evaluated within a Run or explicit Evaluation scope."""

    def __init__(
        self, function: Callable[..., Awaitable[Value]], always_print: bool = False, *, is_score: bool = False
    ) -> None:
        super().__init__(function, always_print, is_score=is_score)
        self._function = function

    async def __call__(self, codebase: Codebase, target: Target | None = None) -> Value:
        return (await self.result(codebase, target)).value

    async def result(self, codebase: Codebase, target: Target | None = None) -> Measured[Value]:
        self.check_target(target)
        evaluation = Evaluation.current()
        if evaluation is None:
            async with Evaluation() as evaluation:
                return await evaluation.measure(self, codebase, target)
        return await evaluation.measure(self, codebase, target)

    def made_of(self, codebase: Codebase, target: Target | None) -> Awaitable[Value]:
        return self._function(codebase) if target is None else self._function(codebase, target)


async def _cancel_and_drain(tasks: list[asyncio.Task[object]]) -> None:
    """Keep cleanup owned even if the caller is cancelled again while draining."""
    if not tasks:
        return
    for task in tasks:
        if not task.done() and not task.cancelling():
            task.cancel()
    await _drain(tasks)


async def _drain(tasks: list[asyncio.Task[object]]) -> None:
    drained = asyncio.gather(*tasks, return_exceptions=True)
    interrupted = False
    while not drained.done():
        try:
            await asyncio.shield(drained)
        except asyncio.CancelledError:
            interrupted = True
    drained.result()
    if interrupted:
        raise asyncio.CancelledError
