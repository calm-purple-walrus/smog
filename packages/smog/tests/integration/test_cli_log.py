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


def test_existing_named_handlers_do_not_leak_progress_and_are_restored(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import io

    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    reader = logging.getLogger("smog_reporting_test.reader")
    monkeypatch.setattr(reader, "level", logging.NOTSET)
    monkeypatch.setattr(logging.getLogger(), "level", logging.WARNING)
    script = tmp_path / "policy.py"
    script.write_text("import logging\nlogging.getLogger('smog_reporting_test.reader').info('batch complete')\n")
    reader.addHandler(handler)
    try:
        for options in ([], ["--log"]):
            assert main(["policy", *options, str(script)]) == 0
            output = capsys.readouterr()
            assert output.err == "" and stream.getvalue() == ""
            assert ("batch complete" in output.out) == bool(options)
            assert logging.getLogger().level == logging.WARNING
        reader.warning("ordinary warning")
        reader.setLevel(logging.INFO)
        reader.info("progress after run")
        assert stream.getvalue() == "ordinary warning\nprogress after run\n"
    finally:
        reader.removeHandler(handler)
        handler.close()


def test_nonpropagating_logger_retains_progress_once_and_restores_handlers(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import io
    import json

    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    reader = logging.getLogger("smog_isolated_reader")
    monkeypatch.setattr(reader, "level", logging.INFO)
    monkeypatch.setattr(reader, "propagate", False)
    reader.addHandler(handler)
    previous_handlers = reader.handlers[:]
    previous_filters = handler.filters[:]
    script = tmp_path / "isolated.py"
    script.write_text(
        "import logging\n"
        "reader = logging.getLogger('smog_isolated_reader.child')\n"
        "reader.info('isolated progress')\n"
        "reader.warning('isolated warning')\n"
    )
    try:
        for options in ([], ["--log"], ["--json"]):
            assert main(["policy", *options, str(script)]) == 0
            output = capsys.readouterr()
            assert output.err == "" and stream.getvalue() == ""
            if "--json" in options:
                report = json.loads(output.out)
                assert report["progress_logs"] == ["isolated progress"]
                assert report["log_warnings"] == ["isolated warning"]
            else:
                assert output.out.count("isolated progress") == (1 if options else 0)
                assert output.out.count("isolated warning") == (1 if options else 0)
            assert reader.handlers == previous_handlers
            assert handler.filters == previous_filters
            assert reader.level == logging.INFO and not reader.propagate
        reader.info("after run")
        assert stream.getvalue() == "after run\n"
    finally:
        reader.removeHandler(handler)
        handler.close()


@pytest.mark.parametrize("child_handler", [False, True])
def test_handlerless_nonpropagating_logger_preserves_error_fallback(
    monkeypatch: pytest.MonkeyPatch,
    child_handler: bool,
) -> None:
    import io

    from smog.infrastructure.logs import collect_log_warnings

    stream = io.StringIO()
    fallback = logging.StreamHandler(stream)
    fallback.setLevel(logging.WARNING)
    monkeypatch.setattr(logging, "lastResort", fallback)
    parent = logging.getLogger("smog_handlerless_reader")
    reader = logging.getLogger("smog_handlerless_reader.child")
    monkeypatch.setattr(parent, "handlers", [])
    monkeypatch.setattr(parent, "propagate", False)
    monkeypatch.setattr(parent, "level", logging.INFO)
    own_stream = io.StringIO()
    handler = logging.StreamHandler(own_stream)
    monkeypatch.setattr(reader, "handlers", [handler] if child_handler else [])
    before = reader.handlers[:]
    try:
        with pytest.raises(KeyboardInterrupt), collect_log_warnings() as captured:
            reader.info("progress")
            reader.warning("diagnostic")
            reader.error("reader failed")
            reader.critical("reader stopped")
            raise KeyboardInterrupt
        assert captured.progress == ["progress"]
        assert tuple(captured.messages) == ("diagnostic",)
        expected = "reader failed\nreader stopped\n"
        assert stream.getvalue() == ("" if child_handler else expected)
        assert own_stream.getvalue() == (expected if child_handler else "")
        assert parent.handlers == [] and reader.handlers == before
        assert fallback.filters == [] and handler.filters == []
        reader.error("after run")
        assert (own_stream if child_handler else stream).getvalue() == expected + "after run\n"
    finally:
        handler.close()
        fallback.close()
