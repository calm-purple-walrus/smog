import json
import logging
from pathlib import Path

import pytest

from smog.infrastructure.cli import main


def test_reporting_options_keep_details_and_progress_opt_in(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COLUMNS", "40")
    script = tmp_path / "policy.py"
    script.write_text("""import logging
from smog import Warn, policy, gate, measurement

@measurement(always_print=True)
def audit(code):
    return {"evidence": "raw audit payload"}

@policy(name="Tests define behavior")
def review(code):
    logging.getLogger(__name__).info("Reviewed batch 1")
    audit(code)
    yield Warn(code, "Assert the public result instead of a private implementation call", details="Specific repair guidance")
    yield Warn(code, "Legacy summary\\nLegacy body")

@gate(name="Changed tests define behavior")
def changes(base, head):
    yield Warn(head, "Check changed tests")
""")
    level = logging.getLogger().level
    for options in ([], ["--full"], ["--log"], ["--json"]):
        assert main(["policy", *options, str(script)]) == 0
        assert logging.getLogger().level == level
        output = capsys.readouterr()
        assert output.err == ""
        if "--json" in options:
            report = json.loads(output.out)
            assert report["progress_logs"] == ["Reviewed batch 1"]
            assert report["measurements"][0]["head"] == {"evidence": "raw audit payload"}
            entry = report["sections"][1]["entries"][0]
            assert entry["name"] == "review"
            assert entry["display_name"] == "Tests define behavior"
            assert entry["findings"][0]["details"] == "Specific repair guidance"
            assert entry["findings"][1]["message"] == "Legacy summary\nLegacy body"
        else:
            compact = " ".join(output.out.split())
            assert ("Specific repair guidance" in compact) == ("--full" in options)
            assert ("Legacy body" in compact) == ("--full" in options)
            assert ("audit: codebase" in compact) == ("--full" in options)
            assert ("Reviewed batch 1" in output.out) == ("--log" in options)
            if "--full" not in options:
                assert output.out.count("Tests define behavior") == 1
                warnings = [line for line in output.out.splitlines() if "codebase:" in line]
                assert warnings == [
                    "        codebase: Assert the public r...",
                    "        codebase: Legacy summary",
                ]
    assert main(["gate", "--base", str(tmp_path), "--head", str(tmp_path), str(script)]) == 0
    output = capsys.readouterr().out
    assert "Changed tests define behavior" in output
    assert "        codebase: Check changed tests" in output


@pytest.mark.parametrize("options", [[], ["--full"], ["--json"], ["--filter", "block"]])
def test_cli_saves_complete_readable_unique_reports_independent_of_display(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, options: list[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    script = tmp_path / "review.py"
    script.write_text("""import logging
from smog import Warn, files, policy, measurement

@measurement
def audit(code):
    return {"evidence": ["long " * 200], "transcript": "full transcript\\nsecond line"}

@measurement
def inputs(code):
    return [str(file.path) for file in files(code)]

@policy
def review(code):
    logging.info("Reviewed one file")
    logging.warning("Audit warning")
    audit(code)
    inputs(code)
    yield Warn(code, "complete " * 200, details="full details\\nfull evidence")

@policy
def passed(code):
    return []
""")
    saved: list[Path] = []
    for _ in range(2):
        assert main(["policy", *options, str(script)]) == 0
        output = capsys.readouterr()
        assert output.err == ""
        if "--json" in options:
            stdout = json.loads(output.out)
            path = Path(stdout["report_path"])
            assert stdout["measurements"] == []
        else:
            note = next(line for line in output.out.splitlines() if line.startswith("Full report: "))
            path = Path(note.removeprefix("Full report: ")).resolve()
        assert path.parent == tmp_path / ".local/smog/reports"
        content = path.read_text()
        assert '\n  "exit_code": 0,' in content
        data = json.loads(content)
        measurements = {row["measurement"]: row["head"] for row in data["measurements"]}
        assert measurements["audit"] == {"evidence": ["long " * 200], "transcript": "full transcript\nsecond line"}
        assert measurements["inputs"] == ["review.py"]
        warning = next(section for section in data["sections"] if section["status"] == "warned")
        assert warning["entries"][0]["findings"] == [
            {"target": "codebase", "message": "complete " * 200, "details": "full details\nfull evidence"}
        ]
        assert any(section["status"] == "passed" and section["count"] == 1 for section in data["sections"])
        assert data["progress_logs"] == ["Reviewed one file"]
        assert data["log_warnings"] == ["Audit warning"]
        saved.append(path)
    assert saved[0] != saved[1] and saved[0].read_bytes() == saved[1].read_bytes()


@pytest.mark.parametrize("broken_load", [False, True])
def test_failed_cli_runs_save_errors_logs_and_partial_findings(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, broken_load: bool
) -> None:
    monkeypatch.chdir(tmp_path)
    script = tmp_path / "failure.py"
    script.write_text(
        """import logging
from smog import Warn, policy, measurement
logging.info("Loading review")

@measurement
def audit(code):
    return {"transcript": "partial transcript"}

@policy
def review(code):
    audit(code)
    yield Warn(code, "found before failure", details="retained evidence")
    raise ValueError("check failed")
"""
        + ('\nraise ValueError("load failed")\n' if broken_load else "")
    )
    assert main(["policy", "--filter", "block", "--json", str(script)]) == (2 if broken_load else 1)
    output = capsys.readouterr()
    assert output.err == ""
    saved = json.loads(Path(json.loads(output.out)["report_path"]).read_text())
    assert saved["progress_logs"] == ["Loading review"]
    if broken_load:
        assert "load failed" in saved["run_errors"][0]
    else:
        assert saved["measurements"][0]["head"] == {"transcript": "partial transcript"}
        sections = {section["status"]: section for section in saved["sections"]}
        assert sections["warned"]["entries"][0]["findings"][0]["details"] == "retained evidence"
        assert sections["failed with an error"]["entries"][0]["error"] == "ValueError: check failed"


@pytest.mark.parametrize("json_output", [False, True])
def test_report_write_failure_is_explicit_and_never_claims_a_saved_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, json_output: bool
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".local").write_text("not a directory")
    script = tmp_path / "policy.py"
    script.write_text("from smog import policy\n@policy\ndef okay(code):\n    return []\n")
    assert main(["policy", *(["--json"] if json_output else []), str(script)]) == 2
    output = capsys.readouterr()
    assert "Could not save full Smog report:" in output.err
    assert "Full report:" not in output.out + output.err
    if json_output:
        data = json.loads(output.out)
        assert data["report_path"] is None and data["exit_code"] == 2


@pytest.mark.parametrize("options", [[], ["--full"], ["--json"], ["--filter", "block"]])
def test_grouped_check_failures_show_causes_in_terminal_and_saved_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, options: list[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    script = tmp_path / "failure.py"
    script.write_text("""import asyncio
from smog import policy

@policy
async def review(code):
    async def fail():
        try:
            raise OSError("source unavailable")
        except OSError as cause:
            raise ExceptionGroup("nested failures", [ValueError("review failed"), RuntimeError("invalid response")]) from cause
    async with asyncio.TaskGroup() as group:
        group.create_task(fail())
    return []
""")
    assert main(["policy", *options, str(script)]) == 1
    output = capsys.readouterr()
    assert output.err == ""
    if "--json" in options:
        displayed = json.loads(output.out)
        path = Path(displayed["report_path"])
        errors = [entry["error"] for section in displayed["sections"] for entry in section["entries"] if entry["error"]]
        visible = "\n".join(errors)
    else:
        note = next(line for line in output.out.splitlines() if line.startswith("Full report: "))
        path = Path(note.removeprefix("Full report: "))
        visible = output.out
    saved = json.loads(path.read_text())
    errors = [entry["error"] for section in saved["sections"] for entry in section["entries"] if entry["error"]]
    for rendered in (visible, "\n".join(errors)):
        assert "OSError: source unavailable" in rendered
        assert "ValueError: review failed" in rendered
        assert "RuntimeError: invalid response" in rendered
        assert "Traceback" in rendered
    assert 'File "' in "\n".join(errors)
    assert "failure.py" in "\n".join(errors)
