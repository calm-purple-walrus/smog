"""The workflows. Each is an object: it receives its ports when it is created, and is then called with domain
models only."""

import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import replace
from pathlib import Path

from smog.application.evaluation import Evaluation
from smog.domain.codebase import Codebase, CodebaseName, Revision
from smog.domain.files import Files
from smog.domain.history import History
from smog.domain.policies import Gate, Kind, Outcome, Policy
from smog.domain.pull_requests import PullRequest
from smog.domain.report import Filter, Report
from smog.ports import CodeHost, FileAccess, Repository

_MAIN = Revision("main")
_HEAD = Revision("HEAD")


class Run:
    """Resolve the codebases before running any checks, then combine their outcomes in one report."""

    def __init__(self, repository: Repository, file_access: FileAccess):
        self._export = ExportRevision(repository)
        self._find_base = FindBase(repository)
        self._file_access = file_access

    def __call__(
        self,
        kind: Kind,
        head: CodebaseName,
        base: CodebaseName | None,
        policies: list[Policy],
        gates: list[Gate],
        filter: Filter,
        *,
        on_rule_complete: Callable[[], None] | None = None,
        on_rule_start: Callable[[Policy | Gate], None] | None = None,
    ) -> Report:
        return _run_sync(
            lambda: self.arun(
                kind,
                head,
                base,
                policies,
                gates,
                filter,
                on_rule_complete=on_rule_complete,
                on_rule_start=on_rule_start,
            )
        )

    async def arun(
        self,
        kind: Kind,
        head: CodebaseName,
        base: CodebaseName | None,
        policies: list[Policy],
        gates: list[Gate],
        filter: Filter,
        *,
        on_rule_complete: Callable[[], None] | None = None,
        on_rule_start: Callable[[Policy | Gate], None] | None = None,
    ) -> Report:
        current = self._codebase(head, Codebase(Path(".")))
        async with Evaluation():
            if kind is Kind.POLICY:
                report = await RunPolicies().arun(
                    current, policies, on_rule_complete=on_rule_complete, on_rule_start=on_rule_start
                )
            else:
                before = (
                    self._codebase(base, current)
                    if base is not None
                    else self._export(current, self._find_base(current, current.revision or _HEAD))
                )
                if kind is Kind.GATE:
                    report = await RunGates().arun(
                        before, current, gates, on_rule_complete=on_rule_complete, on_rule_start=on_rule_start
                    )
                else:
                    report = (
                        await RunPolicies().arun(
                            current, policies, on_rule_complete=on_rule_complete, on_rule_start=on_rule_start
                        )
                    ).merged(
                        await RunGates().arun(
                            before, current, gates, on_rule_complete=on_rule_complete, on_rule_start=on_rule_start
                        )
                    )
        return replace(report, filter=filter)

    def _codebase(self, name: CodebaseName, repository: Codebase) -> Codebase:
        if self._file_access.is_folder(name):
            return Codebase(Path(name.name))
        return self._export(repository, Revision(name.name))


class RunPolicies:
    def __call__(self, head: Codebase, policies: list[Policy]) -> Report:
        """Call every policy once with head and return the report."""
        return _run_sync(lambda: self.arun(head, policies))

    async def arun(
        self,
        head: Codebase,
        policies: list[Policy],
        *,
        on_rule_complete: Callable[[], None] | None = None,
        on_rule_start: Callable[[Policy | Gate], None] | None = None,
    ) -> Report:
        return await _evaluate(policies, head, on_rule_complete=on_rule_complete, on_rule_start=on_rule_start)


class RunGates:
    def __call__(self, base: Codebase, head: Codebase, gates: list[Gate]) -> Report:
        """Call every gate once with base and head and return the report."""
        return _run_sync(lambda: self.arun(base, head, gates))

    async def arun(
        self,
        base: Codebase,
        head: Codebase,
        gates: list[Gate],
        *,
        on_rule_complete: Callable[[], None] | None = None,
        on_rule_start: Callable[[Policy | Gate], None] | None = None,
    ) -> Report:
        return await _evaluate(gates, head, base, on_rule_complete=on_rule_complete, on_rule_start=on_rule_start)


async def _evaluate(
    rules: list[Policy] | list[Gate],
    head: Codebase,
    base: Codebase | None = None,
    *,
    on_rule_complete: Callable[[], None] | None = None,
    on_rule_start: Callable[[Policy | Gate], None] | None = None,
) -> Report:
    evaluation = Evaluation.current()
    if evaluation is None:
        async with Evaluation():
            return await _evaluate(rules, head, base, on_rule_complete=on_rule_complete, on_rule_start=on_rule_start)
    codebases = (head,) if base is None else (base, head)
    outcomes: list[Outcome] = []
    for rule in rules:
        if on_rule_start is not None:
            on_rule_start(rule)
        outcomes.append(await evaluation.outcome(rule, *codebases))
        if on_rule_complete is not None:
            on_rule_complete()
    return Report.of(outcomes, head, base)


def _run_sync[Value](operation: Callable[[], Coroutine[object, object, Value]]) -> Value:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(operation())
    raise RuntimeError("cannot block an active event loop; use await run.arun(...)")


class ExportRevision:
    def __init__(self, repository: Repository):
        self._repository = repository

    def __call__(self, repository: Codebase, revision: Revision) -> Codebase:
        """Writes a git revision of the repository into a temporary folder, and returns it as a codebase."""
        return self._repository.export(repository, revision)


class ReadFiles:
    def __init__(self, file_access: FileAccess):
        self._file_access = file_access

    def __call__(self, codebase: Codebase) -> Files:
        """The files of the codebase's folder, without everything that `.gitignore` lists. The first call reads
        them and keeps them on the codebase; every later call returns what was kept."""
        return codebase.data(ReadFiles, lambda: self._file_access.files(codebase))


class ReadHistory:
    def __init__(self, repository: Repository):
        self._repository = repository

    def __call__(self, codebase: Codebase) -> History:
        """The commits of the codebase, and for each line the commit that last changed it. The first call reads
        them and keeps them on the codebase; every later call returns what was kept."""
        return codebase.data(ReadHistory, lambda: self._repository.history(codebase))


class ReadPullRequests:
    def __init__(self, code_host: CodeHost):
        self._code_host = code_host

    def __call__(self, codebase: Codebase) -> list[PullRequest]:
        """The merged pull requests of the codebase and their reviews. The first call reads them and keeps them
        on the codebase; every later call returns what was kept. Each call returns a list of its own, so a caller that
        changes its list changes nothing for the others."""
        return list(codebase.data(ReadPullRequests, lambda: tuple(self._code_host.pull_requests(codebase))))


class FindBase:
    def __init__(self, repository: Repository):
        self._repository = repository

    def __call__(self, repository: Codebase, head: Revision) -> Revision:
        """The newest commit that both head and `main` contain."""
        return self._repository.merge_base(repository, head, _MAIN)
