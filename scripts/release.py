"""Validate squash titles and release the exact commit whose CI passed."""

import argparse
import json
import re
import subprocess
from dataclasses import asdict, dataclass

TITLE = re.compile(r"[a-z][a-z0-9-]*(?:\([^()\r\n]+\))?(!)?: \S[^\r\n]*")
VERSION = re.compile(r"0\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
BREAKING = re.compile(r"^BREAKING(?: CHANGE|-CHANGE):\s*\S", re.MULTILINE)


def command(*args: str) -> str:
    return subprocess.run(args, check=True, text=True, capture_output=True).stdout.strip()


def check_title(title: str) -> None:
    if TITLE.fullmatch(title) is None:
        raise ValueError("Use a conventional title, such as 'fix: correct scoring' or 'feat(api)!: rename a field'")


def is_breaking(message: str) -> bool:
    title = TITLE.fullmatch(message.splitlines()[0])
    return bool((title and title.group(1)) or BREAKING.search(message))


def ancestor(before: str, after: str) -> bool:
    result = subprocess.run(["git", "merge-base", "--is-ancestor", before, after], check=False)
    if result.returncode not in (0, 1):
        raise RuntimeError("Could not compare release commits")
    return result.returncode == 0


@dataclass(frozen=True)
class Release:
    tag: str
    sha: str


def plan(sha: str) -> Release:
    if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha) is None:
        raise ValueError("Release commit must be a full Git commit hash")
    sha = command("git", "rev-parse", "--verify", f"{sha}^{{commit}}")
    bootstrap = command(
        "git",
        "log",
        "--first-parent",
        "--reverse",
        "--diff-filter=A",
        "--format=%H",
        sha,
        "--",
        ".github/workflows/release.yml",
    ).splitlines()
    if not bootstrap:
        raise ValueError("This commit predates the release workflow")
    minor, patch = 1, 0
    commits = command("git", "rev-list", "--first-parent", "--reverse", f"{bootstrap[0]}..{sha}").splitlines()
    for commit in commits:
        if is_breaking(command("git", "show", "-s", "--format=%B", commit)):
            minor, patch = minor + 1, 0
        else:
            patch += 1
    tag = f"0.{minor}.{patch}"
    for existing in command("git", "tag", "--list", "0.*").splitlines():
        if VERSION.fullmatch(existing):
            commit = command("git", "rev-parse", f"refs/tags/{existing}^{{commit}}")
            if existing == tag and commit != sha:
                raise ValueError(f"Tag {tag} already points to another commit")
            if not ancestor(commit, sha) and not ancestor(sha, commit):
                raise ValueError(f"Release {existing} is not on this commit's history")
    return Release(tag, sha)


def publish(sha: str) -> None:
    release = plan(sha)
    existing = command("gh", "api", "--paginate", "repos/{owner}/{repo}/releases", "--jq", ".[].tag_name").splitlines()
    if release.tag in existing:
        print(f"Release {release.tag} already exists")
        return
    print(
        command(
            "gh",
            "api",
            "--method",
            "POST",
            "repos/{owner}/{repo}/releases",
            "-f",
            f"tag_name={release.tag}",
            "-f",
            f"target_commitish={release.sha}",
            "-f",
            f"name={release.tag}",
            "-F",
            "generate_release_notes=true",
            "-f",
            "make_latest=legacy",
            "--jq",
            ".html_url",
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("check-title", "plan", "publish"))
    parser.add_argument("value", help="PR title for check-title; full commit SHA for plan/publish")
    args = parser.parse_args()
    try:
        if args.operation == "check-title":
            check_title(args.value)
        elif args.operation == "plan":
            print(json.dumps(asdict(plan(args.value))))
        else:
            publish(args.value)
    except (ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
