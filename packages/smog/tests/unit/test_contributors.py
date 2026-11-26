from io import StringIO

from rich.console import Console

from smog.adapters.console import contributors
from smog.domain.report import ReportedContributor, Side


def test_shared_namespaces_are_removed_without_losing_the_difference_between_targets() -> None:
    def module(path: str, count: int, gain: float) -> ReportedContributor:
        return ReportedContributor(
            "count", path, "head", count, 25, 70, "Linear", gain, "Direct child modules", "Module"
        )

    items = (
        module("space_bandit_management_tcp_connection::wire", 70, 0.025),
        module("space_bandit_management_in_memory_queue::wire", 69, 0.018),
        module("space_bandit_management_domain", 37, 0.0068),
    )
    stream = StringIO()
    console = Console(file=stream, width=80)
    for block in contributors(items, "utf-8", Side.HEAD, width=80):
        console.print(block)
    lines = stream.getvalue().splitlines()
    assert [line.split() for line in lines[:4]] == [
        ["Module", "Direct", "child", "modules", "Target", "Potential", "gain"],
        ["tcp_connection::wire", "70", "≤25", "+0.025"],
        ["in_memory_queue::wire", "69", "≤25", "+0.018"],
        ["domain", "37", "≤25", "+0.0068"],
    ]
    assert all(line.startswith("    ") for line in lines[:4])
    assert lines[-1].strip() == "Each gain assumes only that row reaches its target."


def test_a_narrow_ascii_terminal_keeps_the_path_threshold_direction_and_revision() -> None:
    item = ReportedContributor(
        "coverage", "src/engine/physics.py", "base", 70, 90, 10, "Linear", 0.16, "Coverage", "File"
    )
    stream = StringIO()
    console = Console(file=stream, width=32)
    for block in contributors((item,), "ascii", Side.HEAD, width=32):
        console.print(block)
    output = stream.getvalue()
    assert "src/engine/physics.py (base)" in output
    words = " ".join(output.split())
    assert "Coverage: 70 Target: >=90 Potential gain: +0.16" in words
    assert max(map(len, output.splitlines())) <= 32
