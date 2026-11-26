"""The `smog` command."""

import argparse
import os
import sys
from collections.abc import Generator, Sequence
from contextlib import contextmanager, nullcontext, redirect_stdout
from pathlib import Path

from smog.adapters.console import Console
from smog.adapters.json_report import show_json
from smog.application.workflows import Run
from smog.domain.codebase import CodebaseName
from smog.domain.errors import DomainError
from smog.domain.policies import Kind
from smog.domain.report import Filter
from smog.infrastructure import data
from smog.infrastructure.logs import collect_log_warnings
from smog.infrastructure.script import ScriptError, load
from smog.ports import DependencyError

_SUBCOMMANDS = (Kind.POLICY.value, Kind.GATE.value)
_COULD_NOT_RUN = 2
"""The exit status of a run that did not get to call the policies or gates."""

_USAGE = """\
smog policy [--head=<folder or revision>] [--filter=<block, warn or all>] [--log] [--json] <smog script>
       smog gate [--head=<folder or revision>] [--base=<folder or revision>] [--filter=<block, warn or all>] [--log] [--json] <smog script>
       smog [--head=<folder or revision>] [--base=<folder or revision>] [--filter=<block, warn or all>] [--log] [--json] <smog script>"""


@contextmanager
def _diagnostics_to_stderr() -> Generator[None]:
    """Keep Python prints, native writes, and inherited subprocess stdout out of the JSON report."""
    if sys.stdout is not sys.__stdout__:
        with redirect_stdout(sys.stderr):
            yield
        return
    sys.stdout.flush()
    saved = os.dup(1)
    try:
        os.dup2(sys.stderr.fileno(), 1)
        with redirect_stdout(sys.stderr):
            yield
    finally:
        os.dup2(saved, 1)
        os.close(saved)


def main(arguments: Sequence[str] | None = None) -> int:
    """Runs the policies, the gates, or both, prints the report, and returns the exit status: 1 if there is a
    blocker or if a policy or gate failed with an error."""
    given = list(sys.argv[1:] if arguments is None else arguments)
    kind = Kind(given.pop(0)) if given and given[0] in _SUBCOMMANDS else Kind.BOTH
    options = _parser(kind).parse_args(given)
    report = None
    failure = None
    with collect_log_warnings() as warnings, _diagnostics_to_stderr() if options.json else nullcontext():
        try:
            script = load(Path(options.script))
            # Closing removes the temporary folders of the exported revisions.
            with data.GIT:
                report = Run(data.GIT, data.FILE_SYSTEM)(
                    kind,
                    CodebaseName(options.head),
                    CodebaseName(options.base) if options.base is not None else None,
                    script.policies,
                    script.gates,
                    Filter(options.filter),
                )
        except (ScriptError, DependencyError, DomainError) as error:
            failure = str(error)
    status = _COULD_NOT_RUN if report is None else int(report.fails)
    if options.json:
        show_json(report, failure, warnings.messages)
        return status
    console = Console()
    if report is None:
        print(f"smog: {failure}", file=sys.stderr)
    else:
        console.show(report)
    if warnings.messages and status != _COULD_NOT_RUN:
        print()
    console.show_log(warnings.messages, details=options.log)
    if status:
        print(file=sys.stderr if status == _COULD_NOT_RUN else sys.stdout, flush=True)
    return status


def run() -> None:
    """What the `smog` command calls."""
    sys.exit(main())


def _parser(kind: Kind) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="smog", usage=_USAGE, allow_abbrev=False)
    parser.add_argument("--head", default=".", help="the codebase the policies and gates judge (default: .)")
    parser.set_defaults(base=None)
    if kind is not Kind.POLICY:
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
    parser.add_argument("--json", action="store_true", help="write one JSON report to stdout")
    parser.add_argument("--log", action="store_true", help="list each distinct log warning after the report")
    parser.add_argument("script", metavar="<smog script>")
    return parser
