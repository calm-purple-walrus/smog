"""Stands in for `codex app-server`: answers each request with what an app-server answered, and sends the messages that
followed that answer.

Run as `python codex_program.py <script> <record>`. The script holds, for each method, the replies in the order they
are used; the last one repeats. A reply has a `result` or an `error`, and `then`: the messages to send after it. A
message of `then` that has an `id` is a request: the stand-in waits for its response before it sends the next. A reply
`{"exit": true}` ends the stand-in at once, as an app-server that crashed. It appends every message it receives to the
record, one per line, with when it came, in seconds of `time.time`: `{"at": ..., "message": ...}`."""

import json
import os
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, TextIO


def main(script: str, record: str) -> int:
    replies: dict[str, Any] = json.loads(Path(script).read_text())
    control = replies.pop("_control", {})
    used: dict[str, int] = {}

    with Path(record).open("a") as recorded:
        messages = received(recorded)
        for message in messages:
            if "id" not in message:
                continue

            method = message["method"]
            if method not in replies:
                send({"id": message["id"], "error": {"code": -32601, "message": f"no reply to {method}"}})
                continue

            if method == control.get("method") and not control.get("after_reply"):
                pause(control, message)

            at = min(used.get(method, -1) + 1, len(replies[method]) - 1)
            used[method] = at
            reply = replies[method][at]
            if reply.get("exit"):
                os._exit(1)

            if method == "account/rateLimits/read" and control.get("usage_file"):
                reply["result"]["rateLimits"]["primary"].update(
                    usedPercent=float(Path(control["usage_file"]).read_text()),
                    resetsAt=int(time.time()) + 3600,
                )
            send({"id": message["id"], **{key: reply[key] for key in ("result", "error") if key in reply}})

            if method == control.get("method") and control.get("after_reply"):
                pause(control, message)

            for each in reply["then"]:
                send(each)
                if "id" in each:
                    wait_for_response(messages, each["id"])
    return 0


def pause(control: dict[str, Any], message: dict[str, Any]) -> None:
    started = Path(control["started"])
    started.mkdir(exist_ok=True)
    (started / str(os.getpid())).write_text(json.dumps({"at": time.monotonic(), "message": message}))
    deadline = time.monotonic() + 20
    while not Path(control["release"]).exists() and time.monotonic() < deadline:
        time.sleep(0.005)


def received(recorded: TextIO) -> Iterator[dict[str, Any]]:
    """Each message that comes on stdin, once it is in the record."""
    for line in sys.stdin:
        message = json.loads(line)
        recorded.write(json.dumps({"at": time.time(), "message": message}) + "\n")
        recorded.flush()
        yield message


def wait_for_response(messages: Iterator[dict[str, Any]], request_id: object) -> None:
    for message in messages:
        if message.get("id") == request_id:
            return


def send(message: dict[str, Any]) -> None:
    print(json.dumps(message), flush=True)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
