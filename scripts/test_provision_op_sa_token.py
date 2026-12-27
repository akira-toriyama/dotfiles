"""Tests of chezmoi/run_after_provision-op-sa-token.sh with chezmoi/.chezmoiignore.

A new Mac runs its first `chezmoi apply` before `op signin`. As a run_onchange_
script, the one that writes the op-sa token skipped there, was recorded as done,
and never ran again, so the token never came. Both directions have to hold: an
apply after the sign-in writes the token, and after that chezmoi has nothing left
to do.

The source holds only the two files, because applying the real one would run every
script on this machine. A fake `op` on PATH stands in for 1Password.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

CHEZMOI = Path(__file__).resolve().parent.parent / "chezmoi"
FILES = (".chezmoiignore", "run_after_provision-op-sa-token.sh")
FAKE_OP = """#!/bin/sh
echo "$1" >>"$FAKE_OP_DIR/calls"
[ -e "$FAKE_OP_DIR/signed-in" ] || exit 1
[ "$1" = read ] || exit 0
while [ "$1" != --out-file ]; do shift; done
printf 'fake-token' >"$2"
"""


class TestProvisionOpSaToken(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.home = self.tmp / "home"
        self.source = self.tmp / "source"
        self.shim = self.tmp / "bin"
        for directory in (self.home, self.source, self.shim):
            directory.mkdir()
        for name in FILES:
            shutil.copy(CHEZMOI / name, self.source / name)
        op = self.shim / "op"
        op.write_text(FAKE_OP, encoding="utf-8")
        op.chmod(0o755)
        self.token = self.home / ".config/op/claude-sa-token"

    def chezmoi(self, command: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["chezmoi", "--source", str(self.source), command],
            env={
                "HOME": str(self.home),
                "PATH": f"{self.shim}{os.pathsep}{os.environ['PATH']}",
                "TMPDIR": str(self.tmp),
                "FAKE_OP_DIR": str(self.tmp),
            },
            capture_output=True,
            text=True,
            check=False,
        )

    def apply(self) -> None:
        proc = self.chezmoi("apply")
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_an_apply_after_the_sign_in_writes_the_token(self) -> None:
        self.apply()
        self.assertFalse(self.token.exists())
        self.assertIn("provision-op-sa-token.sh", self.chezmoi("status").stdout)

        (self.tmp / "signed-in").touch()
        self.apply()
        self.assertEqual(self.token.read_text(encoding="utf-8"), "fake-token")
        self.assertEqual(self.token.stat().st_mode & 0o777, 0o600)

        calls = (self.tmp / "calls").read_text(encoding="utf-8")
        self.assertEqual(self.chezmoi("status").stdout, "")
        self.assertEqual(self.chezmoi("verify").returncode, 0)
        self.apply()
        self.assertEqual((self.tmp / "calls").read_text(encoding="utf-8"), calls)


if __name__ == "__main__":
    unittest.main()
