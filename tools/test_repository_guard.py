"""Regression checks for repository preparation. Only synthetic data in temporary directories."""

import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

GUARD = Path(__file__).with_name("repository_guard.py").resolve()


class Checks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "test@example.org")
        self.git("config", "user.name", "Fixture")
        self.git("config", "commit.gpgsign", "false")
        self.add("README.md", "Test")
        self.git("commit", "-qm", "Initial test commit")

    def launch(self, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env["GIT_CONFIG_NOSYSTEM"] = "1"
        env["GIT_CONFIG_GLOBAL"] = os.devnull
        return subprocess.run(args, cwd=self.repo, env=env, capture_output=True, text=True, encoding="utf8")

    def git(self, *args):
        result = self.launch("git", *args)
        self.assertEqual(result.returncode, 0, result.stderr)

    def add(self, file, body):
        p = self.repo / file
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf8")
        self.git("add", "-f", "--", file)

    def guard(self, *args, blocked=False):
        result = self.launch(sys.executable, "-I", "-X", "utf8", str(GUARD), *args)
        self.assertEqual(result.returncode, int(blocked), result.stderr)
        self.assertIn("BLOCKED" if blocked else "PASS", result.stderr + result.stdout)
        return result

    def test_clean_history(self):
        self.guard()

    def test_ignored_but_staged(self):
        self.add(".gitignore", ".env")
        self.add(".env", "")
        self.guard(blocked=True)

    def test_private_terms_in_exempt_policy(self):
        path = self.base / "exclude.txt"
        token = "synthetic" + "-internal-term"
        path.write_text(token, encoding="utf8")
        self.add("release/policy.toml", token)
        result = self.guard("--terms", str(path), blocked=True)
        self.assertNotIn(token, result.stderr)

    def test_deleted_history_on_other_branch(self):
        self.git("switch", "-qc", "branch")
        self.add("internal/notes.md", "test")
        self.git("commit", "-qm", "temporary file")
        self.git("rm", "-q", "internal/notes.md")
        self.git("commit", "-qm", "remove file")
        self.git("switch", "-q", "main")
        self.guard(blocked=True)

    def test_credential_redaction(self):
        token = "Q" * 32
        self.add("docs/example.md", "FRED_API_KEY=" + token)
        result = self.guard(blocked=True)
        self.assertNotIn(token, result.stderr)

    def test_commit_message(self):
        domain = ".".join(["notion", "com"])
        self.git("commit", "--allow-empty", "-qm", f"https://{domain}/p/test")
        self.guard(blocked=True)

    def bundle(self, pairs, manifest=True):
        path = self.base / "test.zip"
        with zipfile.ZipFile(path, "w") as z:
            rows = []
            for name, data in pairs:
                z.writestr("augur-1.0/" + name, data)
                rows.append(hashlib.sha256(data).hexdigest() + "  " + name)
            if manifest:
                z.writestr("augur-1.0/MANIFEST.sha256", "\n".join(rows) + "\n")
        return ("--archive", str(path), "--sha256", hashlib.sha256(path.read_bytes()).hexdigest())

    def test_compare_committed_bytes(self):
        self.guard(*self.bundle([("README.md", b"Test")]), "--compare-index")
        self.guard(*self.bundle([("README.md", b"Shift")]), "--compare-index", blocked=True)

    def test_digest_and_manifest(self):
        args = self.bundle([("README.md", b"Test")])
        self.guard(*args[:-1], "0" * 64, blocked=True)
        self.guard(*self.bundle([("README.md", b"Test")], manifest=False), blocked=True)

    def test_unsafe_archive_paths(self):
        for name in ("../example", "ReadMe.md", "credentials/key.txt", "data/external/custom.csv", "council/memo.md"):
            with self.subTest(name=name):
                self.guard(*self.bundle([("README.md", b"Test"), (name, b"Test")]), blocked=True)


if __name__ == "__main__":
    unittest.main()
