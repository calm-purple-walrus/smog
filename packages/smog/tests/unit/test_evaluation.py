import asyncio
from collections.abc import AsyncIterator
from pathlib import PurePath
from typing import assert_type

import pytest

from smog import Block, Codebase, Evaluation, File, Linear, Score, Warn, gate, measurement, policy, score
from smog.application.workflows import Run
from smog.domain.codebase import CodebaseName, FailedScore
from smog.domain.errors import DomainError
from smog.domain.policies import Kind, Status
from smog.domain.report import Filter, Side
from tests.test_support.fakes import FakeFileAccess, FakeRepository

A, B = File("a.py", "a"), File("b.py", "b")


def test_independent_measurements_overlap_and_duplicate_calls_share_the_result() -> None:
    async def run() -> None:
        code = Codebase(PurePath("."))
        both_started = asyncio.Event()
        calls: list[File] = []

        @measurement(always_print=True)
        async def review(code: Codebase, file: File) -> str:
            calls.append(file)
            if len(calls) == 2:
                both_started.set()
            await both_started.wait()
            return str(file.path)

        async with Evaluation(), asyncio.timeout(2):
            values = await asyncio.gather(review(code, A), review(code, B), review(code, A))
            assert values == ["a.py", "b.py", "a.py"]
            assert_type(values[0], str)
            assert await review(code, A) == "a.py"
        assert calls == [A, B]
        assert {result.value for result in code.results} == {"a.py", "b.py"}
        assert all(result.measurement.always_print for result in code.results)

    asyncio.run(run())


def test_equal_codebase_targets_keep_separate_measurement_and_data_caches() -> None:
    async def run() -> None:
        base, head = Codebase(PurePath("base")), Codebase(PurePath("head"))
        assert base == head

        @measurement
        async def location(code: Codebase) -> str:
            return str(code.folder)

        async with Evaluation() as evaluation:
            assert await asyncio.gather(location(base), location(head)) == ["base", "head"]

            async def read_base() -> str:
                return "old"

            async def read_head() -> str:
                return "new"

            assert await asyncio.gather(
                evaluation.data(base, "same-key", read_base), evaluation.data(head, "same-key", read_head)
            ) == ["old", "new"]

    asyncio.run(run())


def test_cancelling_one_waiter_preserves_the_other_and_the_completed_cache() -> None:
    async def run() -> None:
        code = Codebase(PurePath("."))
        started, release = asyncio.Event(), asyncio.Event()
        calls = 0

        @measurement
        async def review(code: Codebase) -> str:
            nonlocal calls
            calls += 1
            started.set()
            await release.wait()
            return "answer"

        async with Evaluation():
            first = asyncio.create_task(review(code))
            second = asyncio.create_task(review(code))
            await started.wait()
            first.cancel()
            with pytest.raises(asyncio.CancelledError):
                await first
            release.set()
            assert await second == await review(code) == "answer"
        assert calls == 1

    asyncio.run(run())


def test_last_waiter_cancellation_drains_cleanup_and_allows_a_retry() -> None:
    async def run() -> None:
        code = Codebase(PurePath("."))
        started, cleaning, release_cleanup = asyncio.Event(), asyncio.Event(), asyncio.Event()
        calls = 0
        cleaned = False

        @measurement
        async def review(code: Codebase) -> str:
            nonlocal calls, cleaned
            calls += 1
            if calls > 1:
                return "retried"
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cleaning.set()
                await release_cleanup.wait()
                cleaned = True
            return "unreachable"

        async with Evaluation():
            waiter = asyncio.create_task(review(code))
            await started.wait()
            waiter.cancel()
            await cleaning.wait()
            waiter.cancel()  # A second cancellation must not abandon cleanup.
            release_cleanup.set()
            with pytest.raises(asyncio.CancelledError):
                await waiter
            assert cleaned and not code.results
            assert await review(code) == "retried"
        assert calls == 2

    asyncio.run(run())


def test_scope_exit_cancels_and_drains_unfinished_data_reads() -> None:
    async def run() -> None:
        code = Codebase(PurePath("."))
        started = asyncio.Event()
        cleaned = False

        async def read() -> str:
            nonlocal cleaned
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cleaned = True
            return "unreachable"

        async with Evaluation() as evaluation:
            waiter = asyncio.create_task(evaluation.data(code, "key", read))
            await started.wait()
        assert cleaned
        with pytest.raises(asyncio.CancelledError):
            await waiter
        with pytest.raises(KeyError):
            code.cached_data("key")

    asyncio.run(run())


def test_failed_measurements_and_data_reads_retry_but_failed_scores_are_recorded_once() -> None:
    async def run() -> None:
        code = Codebase(PurePath("."))
        measurements = reads = scores = 0

        @measurement
        async def review(code: Codebase) -> str:
            nonlocal measurements
            measurements += 1
            if measurements == 1:
                raise ValueError("retry review")
            return "reviewed"

        async def read() -> str:
            nonlocal reads
            reads += 1
            if reads == 1:
                raise ValueError("retry data")
            return "data"

        @score
        async def quality(code: Codebase) -> Score:
            nonlocal scores
            scores += 1
            raise ValueError("failed score")

        async with Evaluation() as evaluation:
            with pytest.raises(ValueError, match="retry review"):
                await review(code)
            assert await review(code) == "reviewed"
            with pytest.raises(ValueError, match="retry data"):
                await evaluation.data(code, "key", read)
            assert await evaluation.data(code, "key", read) == "data"
            for _ in range(2):
                with pytest.raises(ValueError, match="failed score"):
                    await quality(code)
        assert (measurements, reads, scores) == (2, 2, 1)
        assert isinstance(code.results[-1].value, FailedScore)

    asyncio.run(run())


def test_async_score_aliases_keep_distinct_provenance() -> None:
    async def run() -> None:
        base, head = Codebase(PurePath("base")), Codebase(PurePath("head"))

        @measurement
        async def lines(code: Codebase, file: File) -> int:
            return file.lines

        @score
        async def size(code: Codebase, file: File) -> Score:
            return Score.factor(await lines.result(code, file), Linear(0, 1))

        @score
        async def alias(code: Codebase, file: File) -> Score:
            return await size(code, file)

        async with Evaluation() as evaluation:
            result = await alias(head, A)
            assert_type(result, Score)
            assert result is not await size(head, A)
            assert result.contributors()[0].observation is await lines.result(head, A)
            finding = Block(A, "low scores", scores=(await alias(base, A), result))

            @gate
            async def compare(base: Codebase, head: Codebase) -> list[Block]:
                return [finding]

            @policy
            async def current(code: Codebase) -> list[Block]:
                return [finding]

            assert (await evaluation.outcome(compare, base, head)).blockers == (finding,)
            assert (await evaluation.outcome(current, head)).status is Status.FAILED

    asyncio.run(run())


def test_partial_async_findings_survive_errors_and_the_generator_is_closed() -> None:
    async def run() -> None:
        code = Codebase(PurePath("."))
        closed = False

        @policy
        async def invalid(code: Codebase) -> AsyncIterator[object]:
            nonlocal closed
            try:
                yield Warn(A, "keep this")
                yield "not a finding"
            finally:
                closed = True

        async with Evaluation() as evaluation:
            outcome = await evaluation.outcome(invalid, code)
        assert outcome.warnings == (Warn(A, "keep this"),)
        assert outcome.status is Status.FAILED and closed

    asyncio.run(run())


def test_policy_cancellation_propagates_instead_of_becoming_a_failed_outcome() -> None:
    async def run() -> None:
        @policy
        async def cancelled(code: Codebase) -> list[Warn]:
            raise asyncio.CancelledError

        async with Evaluation() as evaluation:
            with pytest.raises(asyncio.CancelledError):
                await evaluation.outcome(cancelled, Codebase(PurePath(".")))

    asyncio.run(run())


def test_failed_rule_drains_other_measurements_before_the_next_rule() -> None:
    async def run() -> None:
        started = asyncio.Event()
        cleaned = False

        @measurement
        async def review(code: Codebase, file: File) -> str:
            nonlocal cleaned
            if file == A:
                await started.wait()
                raise ValueError("failed")
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cleaned = True
            return "unreachable"

        @policy
        async def check(code: Codebase) -> list[Warn]:
            await asyncio.gather(review(code, A), review(code, B))
            return []

        async with Evaluation() as evaluation:
            outcome = await evaluation.outcome(check, Codebase(PurePath(".")))
            assert outcome.status is Status.FAILED
            assert cleaned

    asyncio.run(run())


def test_recursive_async_measurements_fail_instead_of_deadlocking() -> None:
    @measurement
    async def recursive(code: Codebase) -> int:
        return await recursive(code)

    with pytest.raises(DomainError, match="depends on itself"):
        asyncio.run(recursive(Codebase(PurePath("."))))


def test_cached_values_can_be_used_in_later_event_loops() -> None:
    calls = 0
    code = Codebase(PurePath("."))

    @measurement
    async def review(code: Codebase) -> str:
        nonlocal calls
        calls += 1
        return "answer"

    assert asyncio.run(review(code)) == asyncio.run(review(code)) == "answer"
    assert calls == 1


def test_run_accepts_mixed_rules_and_resolves_async_results_for_both_revisions() -> None:
    @measurement
    async def location(code: Codebase) -> str:
        return str(code.folder)

    @policy
    def synchronous(code: Codebase) -> list[Warn]:
        return [Warn(code, "sync")]

    @policy
    async def asynchronous(code: Codebase) -> AsyncIterator[Warn]:
        yield Warn(code, await location(code))

    @gate
    async def compare(base: Codebase, head: Codebase) -> list[Warn]:
        before, after = await asyncio.gather(location(base), location(head))
        return [Warn(head, f"{before} -> {after}")]

    run = Run(FakeRepository(), FakeFileAccess([], folders=("base", "head")))
    report = run(
        Kind.BOTH, CodebaseName("head"), CodebaseName("base"), [synchronous, asynchronous], [compare], Filter.ALL
    )
    assert [outcome.of.name for outcome in report.outcomes] == ["synchronous", "asynchronous", "compare"]
    assert [outcome.status for outcome in report.outcomes] == [Status.WARNED] * 3
    assert {(result.side, result.value) for result in report.results} == {(Side.BASE, "base"), (Side.HEAD, "head")}

    async def inside_loop() -> None:
        with pytest.raises(RuntimeError, match="await run.arun"):
            run(Kind.POLICY, CodebaseName("head"), None, [], [], Filter.ALL)
        assert not (await run.arun(Kind.POLICY, CodebaseName("head"), None, [], [], Filter.ALL)).fails

    asyncio.run(inside_loop())


def test_fresh_waiter_during_cancelled_cleanup_starts_a_new_computation() -> None:
    async def run() -> None:
        code = Codebase(PurePath("."))
        started, cleaning, release_cleanup = asyncio.Event(), asyncio.Event(), asyncio.Event()
        calls = 0

        @measurement
        async def review(code: Codebase) -> str:
            nonlocal calls
            calls += 1
            if calls > 1:
                return "fresh answer"
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cleaning.set()
                await release_cleanup.wait()
            return "unreachable"

        async with Evaluation(), asyncio.timeout(2):
            first = asyncio.create_task(review(code))
            await started.wait()
            first.cancel()
            await cleaning.wait()
            # The retired request is still cleaning up when this caller arrives.
            assert await review(code) == "fresh answer"
            release_cleanup.set()
            with pytest.raises(asyncio.CancelledError):
                await first
            assert await review(code) == "fresh answer"
        assert calls == 2

    asyncio.run(run())


def test_concurrently_started_dependency_cycle_fails_and_drains() -> None:
    async def run() -> None:
        code = Codebase(PurePath("."))
        first_started, second_started = asyncio.Event(), asyncio.Event()
        cleaned: set[str] = set()

        @measurement
        async def first(code: Codebase) -> int:
            first_started.set()
            try:
                await second_started.wait()
                return await second(code)
            finally:
                cleaned.add("first")

        @measurement
        async def second(code: Codebase) -> int:
            second_started.set()
            try:
                await first_started.wait()
                return await first(code)
            finally:
                cleaned.add("second")

        async with asyncio.timeout(2):
            async with Evaluation():
                results = await asyncio.gather(first(code), second(code), return_exceptions=True)
                assert all(isinstance(result, DomainError) for result in results)
            assert cleaned == {"first", "second"}
            assert not code.results

    asyncio.run(run())


def test_cancellation_during_generator_close_waits_for_same_task_cleanup() -> None:
    async def run() -> None:
        code = Codebase(PurePath("."))
        cleaning, release_cleanup, cancelled = asyncio.Event(), asyncio.Event(), asyncio.Event()
        closed = False

        @policy
        async def invalid(code: Codebase) -> AsyncIterator[object]:
            nonlocal closed
            owner = asyncio.current_task()
            try:
                yield "invalid finding"
            finally:
                assert asyncio.current_task() is owner
                cleaning.set()
                await release_cleanup.wait()
                closed = True

        async with Evaluation() as evaluation, asyncio.timeout(2):

            async def evaluate() -> None:
                try:
                    await evaluation.outcome(invalid, code)
                except asyncio.CancelledError:
                    assert closed
                    cancelled.set()
                    raise

            task = asyncio.create_task(evaluate())
            await cleaning.wait()
            task.cancel()
            await asyncio.sleep(0)
            assert not task.done() and not cancelled.is_set()
            release_cleanup.set()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert closed and cancelled.is_set()

    asyncio.run(run())


@pytest.mark.parametrize("retry_before_cleanup", [False, True])
def test_cancelled_measurement_cannot_publish_a_recovery_value(retry_before_cleanup: bool) -> None:
    async def run() -> None:
        code = Codebase(PurePath("."))
        started, cleaning, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
        calls = 0

        @measurement
        async def review(code: Codebase) -> str:
            nonlocal calls
            calls += 1
            if calls > 1:
                return "fresh"
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                task = asyncio.current_task()
                assert task is not None
                task.uncancel()
                cleaning.set()
                await release.wait()
                return "abandoned"
            return "unreachable"

        async with Evaluation(), asyncio.timeout(2):
            first = asyncio.create_task(review(code))
            await started.wait()
            first.cancel()
            await cleaning.wait()
            if retry_before_cleanup:
                assert await review(code) == "fresh"
            release.set()
            with pytest.raises(asyncio.CancelledError):
                await first
            if not retry_before_cleanup:
                assert not code.results
            assert await review(code) == "fresh"
            assert [result.value for result in code.results] == ["fresh"]
            assert calls == 2

    asyncio.run(run())


@pytest.mark.parametrize("retry_before_cleanup", [False, True])
def test_cancelled_score_cleanup_failure_cannot_poison_the_cache(retry_before_cleanup: bool) -> None:
    async def run() -> None:
        code = Codebase(PurePath("."))
        started, cleaning, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
        calls = 0

        @score
        async def quality(code: Codebase) -> Score:
            nonlocal calls
            calls += 1
            if calls > 1:
                return Score.product()
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cleaning.set()
                await release.wait()
                raise ValueError("cleanup failed")

        async with Evaluation(), asyncio.timeout(2):
            first = asyncio.create_task(quality(code))
            await started.wait()
            first.cancel()
            await cleaning.wait()
            if retry_before_cleanup:
                assert (await quality(code)).value == 1
            release.set()
            with pytest.raises(asyncio.CancelledError):
                await first
            if not retry_before_cleanup:
                assert not code.results
            result = await quality(code)
            assert result.value == 1
            assert code.results[0].value is result
            assert calls == 2

    asyncio.run(run())


def test_retired_data_read_cannot_fill_an_empty_cache() -> None:
    async def run() -> None:
        code = Codebase(PurePath("."))
        started = asyncio.Event()

        async def abandoned() -> str:
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                return "abandoned"
            return "unreachable"

        async def fresh() -> str:
            return "fresh"

        async with Evaluation() as evaluation:
            first = asyncio.create_task(evaluation.data(code, "key", abandoned))
            await started.wait()
            first.cancel()
            with pytest.raises(asyncio.CancelledError):
                await first
            with pytest.raises(KeyError):
                code.cached_data("key")
            assert await evaluation.data(code, "key", fresh) == "fresh"

    asyncio.run(run())


def test_immediate_results_are_cached_with_an_eager_task_factory() -> None:
    async def run() -> None:
        code = Codebase(PurePath("."))

        @measurement
        async def immediate(code: Codebase) -> str:
            return "answer"

        async def read() -> str:
            return "data"

        loop = asyncio.get_running_loop()
        loop.set_task_factory(asyncio.eager_task_factory)
        try:
            async with Evaluation() as evaluation:
                assert await immediate(code) == "answer"
                assert await evaluation.data(code, "key", read) == "data"
                assert code.results[0].value == "answer"
                assert code.cached_data("key") == "data"
        finally:
            loop.set_task_factory(None)

    asyncio.run(run())


def test_task_group_failure_reports_the_underlying_error() -> None:
    async def broken(code: Codebase) -> list[object]:
        async def fail() -> None:
            raise ValueError("review did not read assigned source")

        async with asyncio.TaskGroup() as group:
            group.create_task(fail())
        return []

    async def run() -> None:
        async with Evaluation() as evaluation:
            outcome = await evaluation.outcome(policy(broken), Codebase(PurePath(".")))
        assert outcome.status is Status.FAILED
        assert outcome.error is not None
        assert "ValueError: review did not read assigned source" in outcome.error
        assert "Traceback" in outcome.error

    asyncio.run(run())


def test_failed_score_reports_nested_errors() -> None:
    failure = FailedScore(ExceptionGroup("score failed", [ValueError("missing measurement")]))
    assert "ValueError: missing measurement" in failure.error
