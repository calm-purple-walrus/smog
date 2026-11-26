import json
import threading
from collections.abc import Generator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import cast


class FakeGitHub:
    """A stand-in for GitHub's REST API on this machine. It answers each path it was given an answer for, in pages
    of 100 where the answer is a list or holds its list as `commits`, and 404 for any other path. It ends its answer
    for the path `cut_short` before the answer is complete."""

    def __init__(self, answers: dict[str, object], cut_short: str | None = None):
        self._answers = answers
        self._cut_short = cut_short
        self.tokens: set[str | None] = set()
        self.url = ""

    @contextmanager
    def running(self) -> Generator["FakeGitHub"]:
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                path, _, query = self.path.partition("?")
                fake.tokens.add(self.headers.get("Authorization"))
                if path not in fake._answers:
                    self.send_response(404)
                    self.end_headers()
                    self.wfile.write(b'{"message": "Not Found"}')
                    return
                answer = fake._answers[path]
                page = int(dict(part.split("=") for part in query.split("&")).get("page", 1)) if query else 1
                if isinstance(answer, list):
                    answer = cast(list[object], answer)[(page - 1) * 100 : page * 100]
                elif isinstance(answer, dict) and isinstance(cast(dict[str, object], answer).get("commits"), list):
                    commits = cast(dict[str, list[object]], answer)["commits"]
                    answer = {"commits": commits[(page - 1) * 100 : page * 100]}
                body = json.dumps(answer).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body) + (1000 if path == fake._cut_short else 0)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{server.server_port}"
        thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True)
        thread.start()
        try:
            yield self
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
