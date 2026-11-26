from dataclasses import dataclass
from io import StringIO

from rich.console import Console

from smog.adapters.console import diagnostics
from smog.domain.findings import Warn
from smog.domain.policies import Policy, Status
from smog.domain.report import Entry, Section
from smog.domain.targets import File


@dataclass(frozen=True)
class Unused(Warn):
    members: tuple[tuple[str, str, str], ...]

    def group_summary(self, count: int) -> str:
        return f"{count} files have unused declarations"

    def grouped_members(self) -> tuple[tuple[str, str, str], ...]:
        return self.members


def test_grouping_preserves_ambiguous_subjects_and_counts_each_finding_once() -> None:
    findings = (
        Unused(File("src/a", ""), "unused names", (("Variables", "a", "x"), ("Methods", "a", "f"))),
        Unused(File("test/a", ""), "unused names", (("Variables", "a", "y"),)),
    )
    report = Section(Status.WARNED, (Entry(Policy(lambda _: []), findings),))
    stream = StringIO()
    console = Console(file=stream, width=60)
    for block in diagnostics(report, "utf-8"):
        console.print(block)
    lines = [line.rstrip() for line in stream.getvalue().splitlines() if line.strip()]
    assert lines == [
        "⚠️ Warnings · 2 files have unused declarations",
        "    Variables",
        "        src/a   x",
        "        test/a  y",
        "    Methods",
        "        src/a  f",
    ]
