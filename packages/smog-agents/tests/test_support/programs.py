"""Programs that stand in for the programs the SDKs run, and print what a real run of them printed."""

import json
import shlex
import sys
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).parent.parent / "fixtures"


class ClaudeCodeProgram:
    """A program that stands in for Claude Code and prints an output: one of `fixtures/claude_code`, which a test may
    change first."""

    def __init__(self, folder: Path, output: list[dict[str, Any]]):
        self.path = folder / "claude"
        printed = folder / "claude-output.jsonl"
        printed.write_text("".join(json.dumps(line) + "\n" for line in output))
        self._record = folder / "claude-record.json"
        stand_in = Path(__file__).with_name("claude_code_program.py")
        command = [sys.executable, "-I", str(stand_in), str(printed), str(self._record)]
        self.path.write_text(f'#!/bin/sh\nexec {shlex.join(command)} "$@"\n')
        self.path.chmod(0o755)

    @property
    def ran(self) -> bool:
        return self._record.exists()

    @property
    def arguments(self) -> list[str]:
        return json.loads(self._record.read_text())["arguments"]

    @property
    def folder(self) -> Path:
        return Path(json.loads(self._record.read_text())["folder"])

    @property
    def started(self) -> float:
        """When the program last started, in seconds of `time.time`."""
        return json.loads(self._record.read_text())["started"]


class CodexProgram:
    """A command that starts a stand-in for `codex app-server`, which replies as the script says. A script is one of
    `fixtures/codex`, which a test may change first."""

    def __init__(self, folder: Path, script: dict[str, Any]):
        path = folder / "codex-script.json"
        path.write_text(json.dumps(script))
        self._record = folder / "codex-record.jsonl"
        stand_in = Path(__file__).with_name("codex_program.py")
        self.command = (sys.executable, "-I", str(stand_in), str(path), str(self._record))

    @property
    def received(self) -> list[dict[str, Any]]:
        """Every message the stand-in received."""
        return [entry["message"] for entry in self._entries()]

    def params(self, method: str) -> list[dict[str, Any]]:
        """The parameters of each request of the method."""
        return [message.get("params", {}) for message in self.received if message.get("method") == method]

    def times(self, method: str) -> list[float]:
        """When each request of the method came, in seconds of `time.time`."""
        return [entry["at"] for entry in self._entries() if entry["message"].get("method") == method]

    def _entries(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self._record.read_text().splitlines()]


def claude_code_output(name: str, folder: Path = Path("/code")) -> list[dict[str, Any]]:
    """The recorded output, in which `/code` stands for the folder that Claude Code ran in."""
    text = (FIXTURES / "claude_code" / name).read_text().replace("/code", str(folder))
    return [json.loads(line) for line in text.splitlines()]


def codex_script(name: str, folder: Path = Path("/code")) -> dict[str, Any]:
    """The recorded script, in which `/code` stands for the folder that Codex ran in."""
    script = json.loads((FIXTURES / "codex" / name).read_text().replace("/code", str(folder)))
    account = json.loads((FIXTURES / "codex" / "answered.json").read_text())
    for method in ("account/read", "account/rateLimits/read"):
        script.setdefault(method, account[method])
    return script
