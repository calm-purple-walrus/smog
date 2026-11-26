import logging
from pathlib import Path

import pytest

from smog.infrastructure.cli import main


def test_log_lists_each_message_once_only_when_requested(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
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
        assert output.out.startswith("Smog passed")
        assert "policy finding" in output.out
        assert ("2 log warnings" in output.out) == bool(options)
        for message in ("skipped item A", "skipped item B"):
            assert output.out.count(message) == (1 if options else 0)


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
    assert output.out == ""
    assert output.err.startswith("Smog failed")
    assert "load failed" in output.err
    assert "a diagnostic" not in output.err
    assert main(["policy", "--log", str(script)]) == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert output.err.count("a diagnostic") == 1
    assert "an error from the reader" in caplog.messages
    logging.getLogger("reader").warning("after the run")
    assert "after the run" in caplog.messages
