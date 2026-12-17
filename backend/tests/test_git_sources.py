"""Real Git ref resolution and bounded extraction with a local test transport."""

import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backend.errors import OperationError
from backend.sources import git


class GitSourceTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "source"
        self.repo.mkdir()
        self.cli("init", "--initial-branch=main")
        self.cli("config", "user.name", "Test")
        self.cli("config", "user.email", "test@example.invalid")
        (self.repo / "compose.yaml").write_text(
            "services:\n  web:\n    image: alpine:3.21\n"
        )
        self.cli("add", ".")
        self.cli("commit", "-m", "first")
        self.sha = self.cli("rev-parse", "HEAD").strip()
        self.cli("tag", "-a", "release/v1", "-m", "release")
        self.cli("branch", "feature/example")
        self.source = {"git_url": "https://git.example.com/team/app.git", "ref": "HEAD"}
        original = git.run

        def local(args, directory, env):
            if args[0] in ("fetch", "ls-remote"):
                args = [*args[:-2], str(self.repo), args[-1]]
                env = {**env, "GIT_ALLOW_PROTOCOL": "file"}
            return original(args, directory, env)

        self.transport = patch.object(git, "run", side_effect=local)
        self.transport.start()
        self.addCleanup(self.transport.stop)

    def cli(self, *args):
        return subprocess.check_output(
            ["git", *args], cwd=self.repo, stderr=subprocess.DEVNULL, text=True
        )

    def test_branches_tags_and_commit_ids_checkout_exact_commit(self):
        for index, ref in enumerate(
            [
                "HEAD",
                "feature/example",
                "refs/heads/main",
                "refs/tags/release/v1",
                self.sha,
            ]
        ):
            with self.subTest(ref=ref):
                destination = self.root / str(index)
                destination.mkdir()
                path, sha = git.checkout({**self.source, "ref": ref}, {}, destination)
                self.assertEqual(sha, self.sha)
                self.assertIn("alpine", path.read_text())
                self.assertFalse((destination / ".git").exists())

    def test_tracking_resolves_only_a_branch_and_detects_a_push(self):
        source = {**self.source, "ref": "main", "auto_deploy": True}
        self.assertEqual(git.definition(source, {})["ref"], "refs/heads/main")
        self.assertEqual(git.branch_head(source, {}), self.sha)
        path = self.repo / "compose.yaml"
        path.write_text(path.read_text().replace("3.21", "3.22"))
        self.cli("add", ".")
        self.cli("commit", "-m", "next")
        self.assertEqual(
            git.branch_head(source, {}), self.cli("rev-parse", "HEAD").strip()
        )
        for ref in ("HEAD", self.sha, "refs/tags/release/v1"):
            with (
                self.subTest(ref=ref),
                self.assertRaisesRegex(OperationError, "explicit branch"),
            ):
                git.definition({**source, "ref": ref}, {})
        with self.assertRaises(OperationError):
            git.branch_head({**source, "ref": "release/v1"}, {})

    def test_missing_refs_or_files_and_symlinks_fail(self):
        for ref, path in [("not-a-ref", "compose.yaml"), ("HEAD", "missing.yaml")]:
            with self.assertRaises(OperationError):
                git.checkout(
                    {**self.source, "ref": ref, "git_path": path},
                    {},
                    self.root / "missing",
                )
        (self.repo / "link").symlink_to("/etc/passwd")
        self.cli("add", ".")
        self.cli("commit", "-m", "link")
        with self.assertRaisesRegex(OperationError, "regular files"):
            git.checkout(self.source, {}, self.root / "links")

    def test_unsafe_urls_refs_and_paths_are_rejected(self):
        for field, values in {
            "git_url": [
                "file:///tmp/source",
                "git://example.com/source",
                "https://user:secret@example.com/repo",
                "https://example.com/repo?token=secret",
            ],
            "ref": ["--upload-pack=command", "../main", "main^{tree}", "bad ref"],
            "git_path": ["../compose.yaml", "/etc/passwd", "a\\b"],
        }.items():
            for value in values:
                with (
                    self.subTest(field=field, value=value),
                    self.assertRaises(OperationError),
                ):
                    git.definition({**self.source, field: value}, {})

    def test_retrieval_does_not_inherit_shell_secrets_or_git_configuration(self):
        environments = []
        current = git.run.side_effect

        def record(args, directory, env):
            environments.append(dict(env))
            return current(args, directory, env)

        with (
            patch.dict(
                os.environ,
                {
                    "DECLARACK_PASSWORD": "never-inherit",
                    "GIT_CONFIG_COUNT": "1",
                    "GIT_CONFIG_KEY_0": "core.sshCommand",
                    "GIT_CONFIG_VALUE_0": "unexpected",
                },
            ),
            patch.object(git, "run", side_effect=record),
        ):
            git.checkout(self.source, {}, self.root / "isolated")
        self.assertTrue(environments)
        self.assertTrue(
            all(
                "DECLARACK_PASSWORD" not in env and "GIT_CONFIG_COUNT" not in env
                for env in environments
            )
        )
