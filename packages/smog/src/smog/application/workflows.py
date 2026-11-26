"""The workflows. Each is an object: it receives its ports when it is created, and is then called with domain
models only."""

from dataclasses import replace
from pathlib import Path

from smog.domain.codebase import Codebase, CodebaseName, Revision
from smog.domain.files import Files
from smog.domain.history import History
from smog.domain.policies import Gate, Kind, Policy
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
    ) -> Report:
        current = self._codebase(head, Codebase(Path(".")))
        if kind is Kind.POLICY:
            report = RunPolicies()(current, policies)
        else:
            before = (
                self._codebase(base, current)
                if base is not None
                else self._export(current, self._find_base(current, current.revision or _HEAD))
            )
            if kind is Kind.GATE:
                report = RunGates()(before, current, gates)
            else:
                report = RunPolicies()(current, policies).merged(RunGates()(before, current, gates))
        return replace(report, filter=filter)

    def _codebase(self, name: CodebaseName, repository: Codebase) -> Codebase:
        if self._file_access.is_folder(name):
            return Codebase(Path(name.name))
        return self._export(repository, Revision(name.name))


class RunPolicies:
    def __call__(self, head: Codebase, policies: list[Policy]) -> Report:
        """Calls every policy once with head, and returns the report. A head that is a git revision was first
        written into a folder by ExportRevision."""
        return Report.of([policy.outcome(head) for policy in policies], head)


class RunGates:
    def __call__(self, base: Codebase, head: Codebase, gates: list[Gate]) -> Report:
        """Calls every gate once with base and head, and returns the report."""
        return Report.of([gate.outcome(base, head) for gate in gates], head, base)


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
