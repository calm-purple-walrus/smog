"""Terminal progress through the CLI, without external agents."""

import asyncio
import io
import json
import sys
from pathlib import Path

import pytest

from smog.infrastructure.cli import main


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


SCRIPT = """import logging
from smog import Warn, policy

@policy
def review(code):
    logging.info('Started audit')
    logging.info('Finished audit')
    yield Warn(code, 'A concise warning')
"""


@pytest.mark.parametrize(
    "stdout_terminal,stderr_terminal,json_output",
    [
        (True, True, False),
        (False, True, False),
        (True, False, False),
        (False, False, False),
        (True, True, True),
    ],
)
def test_cli_progress_only_on_interactive_text_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stdout_terminal: bool,
    stderr_terminal: bool,
    json_output: bool,
) -> None:
    script = tmp_path / "policy.py"
    script.write_text(SCRIPT)
    output = Terminal() if stdout_terminal else io.StringIO()
    errors = Terminal() if stderr_terminal else io.StringIO()
    monkeypatch.setattr(sys, "stdout", output)
    monkeypatch.setattr(sys, "stderr", errors)
    monkeypatch.setenv("TERM", "xterm-256color")
    assert main(["policy", *(["--json"] if json_output else []), str(script)]) == 0
    rendered = errors.getvalue()
    if stdout_terminal and stderr_terminal and not json_output:
        assert "Evaluating policies" in rendered
        assert "[0/1]" in rendered and "[1/1]" in rendered
        assert "\x1b[?25h" in rendered  # Cursor restored and transient row erased before the report.
        assert rendered.endswith("\x1b[1A\x1b[2K")
        assert "Reviewing files" not in output.getvalue()
    else:
        assert rendered == ""
    if json_output:
        assert json.loads(output.getvalue())["progress_logs"] == ["Started audit", "Finished audit"]
        assert "\x1b" not in output.getvalue()
    else:
        assert "Smog passed" in output.getvalue()
        assert "Started audit" not in output.getvalue()


@pytest.mark.parametrize("failure", ["ValueError", "KeyboardInterrupt", "asyncio.CancelledError"])
def test_cli_progress_clears_before_errors_or_cancellation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
) -> None:
    script = tmp_path / "broken.py"
    script.write_text(f"import asyncio\nraise {failure}('interrupted')\n")
    terminal = Terminal()
    monkeypatch.setattr(sys, "stdout", terminal)
    monkeypatch.setattr(sys, "stderr", terminal)
    monkeypatch.setenv("TERM", "xterm-256color")
    if failure == "ValueError":
        assert main(["policy", str(script)]) == 2
        rendered = terminal.getvalue()
        assert rendered.index("\x1b[?25h") < rendered.index("Smog failed")
        assert rendered.index("\x1b[1A\x1b[2K") < rendered.index("Smog failed")
    else:
        error = KeyboardInterrupt if failure == "KeyboardInterrupt" else asyncio.CancelledError
        with pytest.raises(error):
            main(["policy", str(script)])
        assert terminal.getvalue().endswith("\x1b[1A\x1b[2K")


@pytest.mark.parametrize(
    "kind,total,label",
    [("policy", 2, "Evaluating policies"), ("gate", 1, "Evaluating gates"), ("both", 3, "Evaluating checks")],
)
def test_overall_counts_follow_finished_rules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str, total: int, label: str
) -> None:
    script = tmp_path / "checks.py"
    script.write_text(
        SCRIPT
        + """
from smog import gate

@policy
def broken(code):
    raise ValueError('failed policy')

@gate
def compare(base, head):
    return iter(())
"""
    )
    output, errors = Terminal(), Terminal()
    monkeypatch.setattr(sys, "stdout", output)
    monkeypatch.setattr(sys, "stderr", errors)
    monkeypatch.setenv("TERM", "xterm-256color")
    arguments = [] if kind == "both" else [kind]
    if kind != "policy":
        arguments += ["--base", str(tmp_path)]
    exit_code = main([*arguments, str(script)])
    assert exit_code == (0 if kind == "gate" else 1)
    rendered = errors.getvalue()
    assert label in rendered
    positions = [rendered.index(f"[{completed}/{total}]") for completed in range(total + 1)]
    assert positions == sorted(positions)


@pytest.mark.parametrize("failure", ["KeyboardInterrupt", "asyncio.CancelledError"])
def test_cancelled_rule_does_not_finish_overall_progress(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    script = tmp_path / "cancel.py"
    script.write_text(f"""import asyncio
from smog import policy

@policy
def first(code):
    return iter(())

@policy
def interrupted(code):
    raise {failure}()
""")
    terminal = Terminal()
    monkeypatch.setattr(sys, "stdout", terminal)
    monkeypatch.setattr(sys, "stderr", terminal)
    monkeypatch.setenv("TERM", "xterm-256color")
    with pytest.raises(KeyboardInterrupt if failure == "KeyboardInterrupt" else asyncio.CancelledError):
        main(["policy", str(script)])
    rendered = terminal.getvalue()
    assert "[0/2]" in rendered and "[1/2]" in rendered
    assert "[2/2]" not in rendered
    assert rendered.endswith("\x1b[1A\x1b[2K")


def test_current_display_name_is_visible_while_each_rule_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    script = tmp_path / "named_checks.py"
    script.write_text("""import asyncio
import sys
from smog import policy, gate

@policy(name="First review")
def first(code):
    assert "[0/3] First review" in sys.stderr.getvalue().split("\\r")[-1]
    return []

@policy(name="Second review")
async def second(code):
    await asyncio.sleep(0)
    assert "[1/3] Second review" in sys.stderr.getvalue().split("\\r")[-1]
    return []

@gate(name="Compare revisions")
def compare(base, head):
    assert "[2/3] Compare revisions" in sys.stderr.getvalue().split("\\r")[-1]
    return []
""")
    output, errors = Terminal(), Terminal()
    monkeypatch.setattr(sys, "stdout", output)
    monkeypatch.setattr(sys, "stderr", errors)
    monkeypatch.setenv("TERM", "xterm-256color")
    assert main(["--base", str(tmp_path), str(script)]) == 0
    rendered = errors.getvalue()
    assert "[3/3]" in rendered
    assert "[3/3] Compare revisions" not in rendered
