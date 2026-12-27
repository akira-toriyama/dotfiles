"""Tests for the hourly fetch of system/modules/scripts/canon-firmware-check.py.

launchd runs it in canon's checkout, where a `git pull` can run at the same
time. The remote is a local bare repository, so no network is used.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "system" / "modules" / "scripts" / "canon-firmware-check.py"

spec = importlib.util.spec_from_file_location("canon_firmware_check", SCRIPT)
assert spec is not None and spec.loader is not None
canon_firmware_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(canon_firmware_check)

ENV = {
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_SYSTEM": "/dev/null",
    # Automatic maintenance would detach and outlive the fetch.
    "GIT_CONFIG_COUNT": "1",
    "GIT_CONFIG_KEY_0": "maintenance.auto",
    "GIT_CONFIG_VALUE_0": "false",
}


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=True
    ).stdout.strip()


class Fetch(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, ENV)
        env.start()
        self.addCleanup(env.stop)
        root = Path(tmp.name)
        self.remote, self.seed = root / "remote.git", root / "seed"
        self.clone = root / "clone"
        git(root, "init", "-q", "--bare", "-b", "main", str(self.remote))
        git(root, "clone", "-q", str(self.remote), str(self.seed))
        self.push("first")
        git(root, "clone", "-q", str(self.remote), str(self.clone))

    def push(self, subject: str) -> str:
        """The new commit on the remote's main."""
        who = ("-c", "user.name=t", "-c", "user.email=t@e")
        git(self.seed, *who, "commit", "-q", "--allow-empty", "-m", subject)
        git(self.seed, "push", "-q", "origin", "HEAD:main")
        return git(self.seed, "rev-parse", "HEAD")

    def test_moves_origin_main_and_leaves_fetch_head_to_a_pull(self) -> None:
        """A `git pull` that overlapped the fetch failed with "Cannot
        fast-forward to multiple branches": both had listed main in
        FETCH_HEAD."""
        checked_out = git(self.clone, "rev-parse", "HEAD")
        pushed = self.push("second")

        with mock.patch.object(canon_firmware_check, "CANON_URL", str(self.remote)):
            self.assertIsNone(canon_firmware_check.fetch(str(self.clone)))

        self.assertEqual(git(self.clone, "rev-parse", "origin/main"), pushed)
        self.assertEqual(git(self.clone, "rev-parse", "HEAD"), checked_out)
        self.assertFalse((self.clone / ".git" / "FETCH_HEAD").exists())


if __name__ == "__main__":
    unittest.main()
