"""The `smog` command."""

import argparse
import json
import os
import sys
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager, nullcontext, redirect_stdout
from dataclasses import replace
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TextIO

from smog.adapters.console import Console
from smog.adapters.progress import show_progress
from smog.application.workflows import Run
from smog.domain.codebase import CodebaseName
from smog.domain.errors import DomainError
from smog.domain.policies import Gate, Kind, Policy
from smog.domain.report import Filter, Report
from smog.infrastructure import data
from smog.infrastructure.logs import collect_log_warnings
from smog.infrastructure.script import ScriptError, load
from smog.ports import DependencyError

_SUBCOMMANDS = (Kind.POLICY.value, Kind.GATE.value)

_USAGE = """\
smog policy [--head=<folder or revision>] [--filter=<block, warn or all>] [--full] [--log] [--json] <smog script>
       smog gate [--head=<folder or revision>] [--base=<folder or revision>] [--filter=<block, warn or all>] [--full] [--log] [--json] <smog script>
       smog [--head=<folder or revision>] [--base=<folder or revision>] [--filter=<block, warn or all>] [--full] [--log] [--json] <smog script>"""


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
        interactive = not options.json and sys.stdout.isatty() and sys.stderr.isatty()
        description = {
            Kind.POLICY: "Evaluating policies",
            Kind.GATE: "Evaluating gates",
            Kind.BOTH: "Evaluating checks",
        }[kind]
        with show_progress(sys.stderr, enabled=interactive, description=description) as on_progress:
            report = _evaluate(kind, options, on_progress)
        try:
            report_path = _save_report(report)
        except (OSError, ValueError, TypeError) as error:
            message = f"Could not save full Smog report: {error}"
            if options.json:
                print(message, file=sys.stderr)
            report = replace(report, run_errors=(*report.run_errors, message))
            report_path = None
        if options.json:
            payload = json.loads(report.to_json())
            payload["report_path"] = str(report_path) if report_path is not None else None
            print(json.dumps(payload, allow_nan=False), file=output)
        else:
            console = Console(sys.stderr if report.run_errors else sys.stdout)
            console.show(report, full=options.full)
            if options.log:
                console.show_log(report.log_warnings)
                console.show_progress(report.progress_logs)
            if report.fails or report_path is not None:
                print(file=sys.stderr if report.run_errors else sys.stdout, flush=True)
        if report_path is not None and not options.json:
            print(
                f"Full report: {report_path.relative_to(Path.cwd())}", file=sys.stderr if report.run_errors else output
            )
    return report.exit_code


def _save_report(report: Report) -> Path:
    """Persist all computed data independently of the terminal's display filter."""
    content = replace(report, filter=Filter.ALL).to_json(indent=2) + "\n"
    directory = Path.cwd() / ".local" / "smog" / "reports"
    directory.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", prefix="run-", suffix=".json", dir=directory, delete=False
    ) as file:
        path = Path(file.name)
        try:
            file.write(content)
            file.flush()
        except OSError:
            path.unlink(missing_ok=True)
            raise
    return path


def _evaluate(
    kind: Kind,
    options: argparse.Namespace,
    on_rules_progress: Callable[[int, int, str | None], None] | None = None,
) -> Report:
    with collect_log_warnings() as warnings:
        try:
            script = load(Path(options.script))
            total = (len(script.policies) if kind is not Kind.GATE else 0) + (
                len(script.gates) if kind is not Kind.POLICY else 0
            )
            completed = 0
            if on_rules_progress is not None:
                on_rules_progress(completed, total, None)

            def rule_started(rule: Policy | Gate) -> None:
                if on_rules_progress is not None:
                    on_rules_progress(completed, total, rule.display_name)

            def rule_completed() -> None:
                nonlocal completed
                completed += 1
                if on_rules_progress is not None:
                    on_rules_progress(completed, total, None)

            # Closing removes the temporary folders of the exported revisions.
            with data.GIT:
                report = Run(data.GIT, data.FILE_SYSTEM)(
                    kind,
                    CodebaseName(options.head),
                    CodebaseName(options.base) if options.base is not None else None,
                    script.policies,
                    script.gates,
                    Filter(options.filter),
                    on_rule_complete=rule_completed,
                    on_rule_start=rule_started,
                )
        except (ScriptError, DependencyError, DomainError) as error:
            report = Report((), (), run_errors=(str(error),))
    return replace(report, log_warnings=tuple(warnings.messages), progress_logs=tuple(warnings.progress))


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
        "policies and gates that passed and every measurement result (shown with --full or --json)",
    )
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    parser.add_argument("--full", action="store_true", help="show finding details and selected measurement results")
    parser.add_argument(
        "--log", action="store_true", help="show distinct log warnings and INFO progress after the report"
    )
    parser.add_argument("script", metavar="<smog script>")
    return parser
