"""Stands in for the Claude Code program that the Claude Agent SDK runs. It answers the SDK's control requests, and
once the prompt has come, prints the output that a run of Claude Code printed. Like Claude Code, it ends with exit
status 1 after an error result or no result.

Run as `python claude_code_program.py <output> <record> <arguments of Claude Code>...`. It writes to the record what
it was started with: its arguments and its folder, and when it started, in seconds of `time.time`."""

import json
import os
import sys
import time
from pathlib import Path


def main(output: str, record: str, *arguments: str) -> int:
    Path(record).write_text(json.dumps({"arguments": arguments, "folder": os.getcwd(), "started": time.time()}))
    printed = [json.loads(line) for line in Path(output).read_text().splitlines()]
    control: dict[str, object] = (
        printed.pop(0).get("smog_test_control", {}) if printed and "smog_test_control" in printed[0] else {}
    )
    for line in sys.stdin:
        message = json.loads(line)
        if message["type"] == "control_request":
            if control.get("stage") == "initialize":
                pause(control, message)
            response: dict[str, object] = {"subtype": "success", "request_id": message["request_id"], "response": {}}
            print(json.dumps({"type": "control_response", "response": response}), flush=True)
        elif message["type"] == "user":
            if control.get("stage") == "question":
                pause(control, message)
            for each in printed:
                print(json.dumps(each), flush=True)
            if control.get("stage") == "shutdown":
                pause(control, message)
            return 0 if answered(printed) else 1
    return 1


def pause(control: dict[str, object], message: dict[str, object]) -> None:
    started = Path(str(control["started"]))
    started.mkdir(exist_ok=True)
    (started / str(os.getpid())).write_text(json.dumps({"at": time.monotonic(), "message": message}))
    release = Path(str(control["release"]))
    deadline = time.monotonic() + 20
    while not release.exists() and time.monotonic() < deadline:
        time.sleep(0.005)


def answered(printed: list[dict[str, object]]) -> bool:
    results = [each for each in printed if each["type"] == "result"]
    return bool(results) and not results[-1]["is_error"]


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
