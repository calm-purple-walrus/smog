"""The `smog` command."""

import argparse
import os
import sys
from collections.abc import Generator, Sequence
from contextlib import contextmanager, nullcontext, redirect_stdout
from dataclasses import replace
from pathlib import Path
from typing import TextIO

from smog.adapters.console import Console
from smog.application.workflows import Run
from smog.domain.codebase import CodebaseName
from smog.domain.errors import DomainError
from smog.domain.policies import Kind
from smog.domain.report import Filter, Report
from smog.infrastructure import data
from smog.infrastructure.logs import collect_log_warnings
from smog.infrastructure.script import ScriptError, load
from smog.ports import DependencyError

_SUBCOMMANDS = (Kind.POLICY.value, Kind.GATE.value)

_USAGE = """\
smog policy [--head=<folder or revision>] [--filter=<block, warn or all>] [--log] [--json] <smog script>
       smog gate [--head=<folder or revision>] [--base=<folder or revision>] [--filter=<block, warn or all>] [--log] [--json] <smog script>
       smog [--head=<folder or revision>] [--base=<folder or revision>] [--filter=<block, warn or all>] [--log] [--json] <smog script>"""


@contextmanager
def _json_output(standalone: bool) -> Generator[TextIO]:
    # Policy prints belong on stderr. In the CLI process this also covers native code,
    # child processes and output flushed by policy modules at interpreter shutdown.
    output = sys.stdout
    if standalone:
        output.flush()
        with os.fdopen(os.dup(output.fileno()), "w", encoding="utf-8") as report_stream:
            os.dup2(sys.stderr.fileno(), output.fileno())
            yield report_stream
    else:
        with redirect_stdout(sys.stderr):
            yield output


def main(arguments: Sequence[str] | None = None, *, standalone: bool = False) -> int:
    """Runs the policies, the gates, or both, prints the report, and returns the exit status: 1 if there is a
    blocker or if a policy or gate failed with an error."""
    given = list(sys.argv[1:] if arguments is None else arguments)
    kind = Kind(given.pop(0)) if given and given[0] in _SUBCOMMANDS else Kind.BOTH
    options = _parser(kind).parse_args(given)
    with _json_output(standalone) if options.json else nullcontext(sys.stdout) as output:
        report = _evaluate(kind, options)
        if options.json:
            print(report.to_json(), file=output)
        else:
            console = Console()
            for message in report.run_errors:
                print(f"smog: {message}", file=sys.stderr)
            console.show(report)
            if report.log_warnings and not report.run_errors:
                print()
            console.show_log(report.log_warnings, details=options.log)
            if report.fails:
                print(file=sys.stderr if report.run_errors else sys.stdout, flush=True)
    return report.exit_code


def _evaluate(kind: Kind, options: argparse.Namespace) -> Report:
    with collect_log_warnings() as warnings:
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
            report = Report((), (), run_errors=(str(error),))
    return replace(report, log_warnings=tuple(warnings.messages))


def run() -> None:
    """What the `smog` command calls."""
    sys.exit(main(standalone=True))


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
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    parser.add_argument("--log", action="store_true", help="list each distinct log warning after the report")
    parser.add_argument("script", metavar="<smog script>")
    return parser
