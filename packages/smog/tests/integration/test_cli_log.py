import logging
from pathlib import Path

import pytest

from smog.infrastructure.cli import main


def test_log_warnings_are_summarized_and_log_lists_each_message_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    script = tmp_path / "policy.py"
    script.write_text(
        """import logging
from smog import Warn, policy

reader = logging.getLogger('reader')
reader.warning('skipped %s', 'item A')

@policy
def review(codebase):
    reader.warning('skipped item A')
    reader.warning('skipped item B')
    yield Warn(codebase, 'policy finding')
"""
    )
    for options in ([], ["--log"]):
        assert main(["policy", *options, str(script)]) == 0
        output = capsys.readouterr()
        assert output.err == ""
        findings, diagnostics = output.out.split("2 log warnings")
        assert findings.endswith("policy finding\n\n")
        assert "skipped" not in findings
        if options:
            assert diagnostics.splitlines() == ["", "skipped item A", "skipped item B"]
        else:
            assert diagnostics == ". Show them with --log.\n"


def test_script_errors_keep_collected_warnings_and_restore_logging(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    script = tmp_path / "broken.py"
    script.write_text(
        "import logging\n"
        "logging.warning('a diagnostic')\n"
        "logging.error('an error from the reader')\n"
        "raise ValueError('load failed')\n"
    )
    assert main(["policy", str(script)]) == 2
    output = capsys.readouterr()
    assert output.out == "1 log warning. Show it with --log.\n"
    assert "load failed" in output.err
    assert "an error from the reader" in caplog.messages
    logging.getLogger("reader").warning("after the run")
    assert "after the run" in caplog.messages
