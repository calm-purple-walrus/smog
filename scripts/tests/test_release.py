"""Release behavior against real Git history and a local GitHub CLI stand-in."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "release.py"


class ReleaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.repo = Path(self.temporary.name)
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Release test")
        self.git("config", "user.email", "release@example.invalid")
        self.commit("old unclassified history")
        workflow = self.repo / ".github/workflows/release.yml"
        workflow.parent.mkdir(parents=True)
        workflow.write_text("name: Release\n")
        self.git("add", ".github/workflows/release.yml")
        self.initial = self.commit("ci: add releases")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.repo, text=True, capture_output=True, check=True).stdout.strip()

    def commit(self, message: str) -> str:
        self.git("commit", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD")

    def run_script(
        self, operation: str, value: str, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), operation, value],
            cwd=self.repo,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )

    def plan(self, sha: str) -> dict[str, object]:
        result = self.run_script("plan", sha)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_first_release_is_initial_version_without_reading_old_messages(self) -> None:
        current = self.initial
        self.assertEqual(self.plan(current), {"tag": "0.1.0", "sha": current})

    def test_compatible_features_and_other_changes_are_patch_releases(self) -> None:
        self.git("tag", "0.1.0")
        for message in ("feat(api): new measure", "fix: correct count", "docs: add examples"):
            with self.subTest(message=message):
                self.git("reset", "--hard", self.initial)
                current = self.commit(message)
                self.assertEqual(self.plan(current)["tag"], "0.1.1")

    def test_breaking_titles_and_footers_increment_minor(self) -> None:
        self.git("tag", "0.1.0")
        for message in (
            "feat!: rename function",
            "refactor(api)!: change arguments",
            "fix: repair parser\n\nBREAKING CHANGE: callers must supply an encoding",
            "fix: repair parser\n\nBREAKING-CHANGE: callers must supply an encoding",
        ):
            with self.subTest(message=message):
                self.git("reset", "--hard", self.initial)
                self.assertEqual(self.plan(self.commit(message))["tag"], "0.2.0")

    def test_each_commit_bumps_even_without_intermediate_releases(self) -> None:
        self.git("tag", "0.1.0")
        self.commit("feat!: replace result format")
        current = self.commit("docs: describe result")
        self.assertEqual(self.plan(current)["tag"], "0.2.1")

    def test_retry_reuses_tag_created_before_release_failed(self) -> None:
        self.git("tag", "0.1.0")
        current = self.commit("fix: resolve issue")
        self.git("tag", "-a", "0.1.1", "-m", "Partial release")
        self.assertEqual(self.plan(current)["tag"], "0.1.1")

    def test_out_of_order_ci_keeps_each_commits_version(self) -> None:
        self.git("tag", "0.1.0")
        older = self.commit("fix: earlier change")
        newer = self.commit("feat: later change")
        self.git("tag", "0.1.2", newer)
        self.assertEqual(self.plan(older)["tag"], "0.1.1")

    def test_old_release_recovery_reuses_its_original_version(self) -> None:
        self.git("tag", "0.1.0")
        older = self.commit("fix: earlier change")
        self.git("tag", "0.1.1")
        self.commit("feat: later change")
        self.git("tag", "0.1.2")
        self.assertEqual(self.plan(older)["tag"], "0.1.1")

    def test_unrelated_latest_tag_fails_instead_of_reusing_version(self) -> None:
        self.git("tag", "0.1.0")
        current = self.commit("fix: main change")
        self.git("checkout", "-b", "other", self.initial)
        self.commit("feat: unrelated change")
        self.git("tag", "0.2.0")
        self.assertNotEqual(self.run_script("plan", current).returncode, 0)

    def test_early_concurrent_runs_get_distinct_initial_versions(self) -> None:
        newer = self.commit("feat: first addition")
        self.assertEqual(self.plan(newer)["tag"], "0.1.1")
        self.assertEqual(self.plan(self.initial)["tag"], "0.1.0")

    def test_tag_collision_fails(self) -> None:
        self.git("tag", "0.1.1")
        current = self.commit("fix: next change")
        self.assertNotEqual(self.run_script("plan", current).returncode, 0)

    def test_title_check_accepts_conventions_and_rejects_other_input(self) -> None:
        for title in ("fix: bug", "feat(api)!: replace function", "docs: installation", "chore(deps): update"):
            self.assertEqual(self.run_script("check-title", title).returncode, 0, title)
        for title in ("Fix a bug", "fix:", "feat: ", "fix: first\nfeat: second"):
            self.assertNotEqual(self.run_script("check-title", title).returncode, 0, title)

    def test_github_read_failure_does_not_attempt_publication(self) -> None:
        bin_dir = self.repo / "bin"
        bin_dir.mkdir()
        gh = bin_dir / "gh"
        gh.write_text("#!/bin/sh\nprintf 'called\\n' >> calls\nexit 1\n")
        gh.chmod(0o755)
        env = dict(os.environ, PATH=str(bin_dir) + os.pathsep + os.environ["PATH"])
        self.assertNotEqual(self.run_script("publish", self.initial, env).returncode, 0)
        self.assertEqual((self.repo / "calls").read_text().splitlines(), ["called"])

    def test_publish_creates_exact_tag_once_and_recovers_existing_tag(self) -> None:
        self.git("tag", "0.1.0")
        current = self.commit("fix: release this commit")
        self.git("tag", "0.1.1")
        bin_dir = self.repo / "bin"
        bin_dir.mkdir()
        gh = bin_dir / "gh"
        gh.write_text(
            "#!/usr/bin/env python3\n"
            "import json, pathlib, sys\n"
            'state = pathlib.Path("github.json")\n'
            "releases = json.loads(state.read_text()) if state.exists() else []\n"
            "args = sys.argv[1:]\n"
            'if "POST" not in args:\n'
            '    print("\\n".join(releases))\n'
            "else:\n"
            '    pathlib.Path("created.json").write_text(json.dumps(args))\n'
            '    tag = next(arg.split("=", 1)[1] for arg in args if arg.startswith("tag_name="))\n'
            "    if tag in releases: sys.exit(2)\n"
            "    releases.append(tag)\n"
            "    state.write_text(json.dumps(releases))\n"
        )
        gh.chmod(0o755)
        env = dict(os.environ, PATH=str(bin_dir) + os.pathsep + os.environ["PATH"])
        for _ in range(2):
            result = self.run_script("publish", current, env)
            self.assertEqual(result.returncode, 0, result.stderr)
        args = json.loads((self.repo / "created.json").read_text())
        self.assertIn("tag_name=0.1.1", args)
        self.assertIn("target_commitish=" + current, args)
        self.assertIn("generate_release_notes=true", args)
        self.assertIn("make_latest=legacy", args)
        self.assertEqual(json.loads((self.repo / "github.json").read_text()), ["0.1.1"])


if __name__ == "__main__":
    unittest.main()
