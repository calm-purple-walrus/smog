"""The GitHub client: asks GitHub's REST API."""

import http.client
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from typing import cast

from smog.ports import DependencyError

type Json = object


class GitHubError(DependencyError):
    """GitHub could not be asked, or answered something that cannot be read."""


class GitHubClient:
    """Asks the API at `url`, with the token in the environment variable `GITHUB_TOKEN`, or without one."""

    def __init__(self, url: str = "https://api.github.com"):
        self._url = url

    def get(self, path: str, **parameters: str) -> Json:
        """GitHub's answer to a GET of `path`."""
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if token := os.environ.get("GITHUB_TOKEN"):
            headers["Authorization"] = f"Bearer {token}"
        query = f"?{urllib.parse.urlencode(parameters)}" if parameters else ""
        request = urllib.request.Request(f"{self._url}{path}{query}", headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=60) as answer:
                return json.load(answer)
        except urllib.error.HTTPError as error:
            raise GitHubError(f"GitHub answered {error.code} {error.reason} for {path}") from error
        except (OSError, ValueError, http.client.HTTPException) as error:
            raise GitHubError(f"GitHub could not be asked for {path}: {error}") from error

    def pages(self, path: str, within: str | None = None, **parameters: str) -> Iterator[Json]:
        """Every item of the list at `path`, asked for page by page. With `within`, the list is the field of that
        name in each page's answer."""
        page = 1
        while True:
            answer = self.get(path, **parameters, per_page="100", page=str(page))
            if within is not None and isinstance(answer, dict):
                answer = cast(dict[str, Json], answer).get(within)
            if not isinstance(answer, list):
                raise GitHubError(f"GitHub answered {answer!r} where a list belongs")
            items = cast(list[Json], answer)
            yield from items
            if len(items) < 100:
                return
            page += 1
