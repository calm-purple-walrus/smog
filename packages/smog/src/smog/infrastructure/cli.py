"""The `smog` command."""

import argparse
import dataclasses
import sys
from collections.abc import Sequence
from pathlib import Path

from smog.adapters.console import Console
from smog.application.workflows import ExportRevision, FindBase, RunGates, RunPolicies
from smog.domain.codebase import Codebase, Revision
from smog.domain.errors import DomainError
from smog.domain.report import Filter, Report
from smog.infrastructure import data
from smog.infrastructure.script import Script, ScriptError, load
from smog.ports import DependencyError

_HEAD = Revision("HEAD")
_KINDS = ("policy", "gate")
_COULD_NOT_RUN = 2
"""The exit status of a run that did not get to call the policies or gates."""

_USAGE = """\
smog policy [--head=<folder or revision>] [--filter=<block, warn or all>] <smog script>
       smog gate [--head=<folder or revision>] [--base=<folder or revision>] [--filter=<block, warn or all>] <smog script>
       smog [--head=<folder or revision>] [--base=<folder or revision>] [--filter=<block, warn or all>] <smog script>"""


def main(arguments: Sequence[str] | None = None) -> int:
    """Runs the policies, the gates, or both, prints the report, and returns the exit status: 1 if there is a
    blocker or if a policy or gate failed with an error."""
    given = list(sys.argv[1:] if arguments is None else arguments)
    kind = given.pop(0) if given[:1] and given[0] in _KINDS else None
    options = _parser(kind).parse_args(given)
    try:
        script = load(Path(options.script))
        # Closing removes the temporary folders of the exported revisions.
        with data.GIT:
            report = _run(kind, script, options.head, options.base if kind != "policy" else None)
            Console().show(dataclasses.replace(report, filter=Filter(options.filter)))
    except (ScriptError, DependencyError, DomainError) as error:
        print(f"smog: {error}", file=sys.stderr)
        return _COULD_NOT_RUN
    return 1 if report.fails else 0


def run() -> None:
    """What the `smog` command calls."""
    sys.exit(main())


def _parser(kind: str | None) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="smog", usage=_USAGE, allow_abbrev=False)
    parser.add_argument("--head", default=".", help="the codebase the policies and gates judge (default: .)")
    if kind != "policy":
        parser.add_argument(
            "--base", help="the codebase the gates compare head with (default: the merge base of head and main)"
        )
    parser.add_argument(
        "--filter",
        choices=[filter.value for filter in Filter],
        default=Filter.WARN.value,
        help="what the report prints: block for the blockers, warn for the warnings too (default), all for the "
        "policies and gates that passed and every measurement result too",
    )
    parser.add_argument("script", metavar="<smog script>")
    return parser


def _run(kind: str | None, script: Script, head: str, base: str | None) -> Report:
    # Both codebases are made before anything is called: a run without its base does not start.
    head_codebase = _codebase(head, Codebase(Path()))
    base_codebase = None if kind == "policy" else _base(base, head_codebase)
    reports: list[Report] = []
    if kind != "gate":
        reports.append(RunPolicies()(head_codebase, script.policies))
    if base_codebase is not None:
        reports.append(RunGates()(base_codebase, head_codebase, script.gates))
    return reports[0].merged(reports[1]) if len(reports) == 2 else reports[0]


def _base(named: str | None, head: Codebase) -> Codebase:
    """The codebase the gates compare `head` with. A base that is a revision is one of the repository that head is
    in. Without a name it is the newest commit that both head and `main` contain."""
    if named is not None:
        return _codebase(named, head)
    return ExportRevision(data.GIT)(head, FindBase(data.GIT)(head, head.revision or _HEAD))


def _codebase(named: str, repository: Codebase) -> Codebase:
    """The codebase that `named` names: the folder of that name if there is one, and otherwise that revision of
    the repository."""
    # An empty name is no folder, though Python reads an empty path as the current folder.
    if named and Path(named).is_dir():
        return Codebase(Path(named))
    return ExportRevision(data.GIT)(repository, Revision(named))
