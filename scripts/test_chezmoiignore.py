"""Tests of the azooKey probe in chezmoi/.chezmoiignore.

macOS 27 can deny a terminal another app's data without a prompt, and one
unreadable file stopped the whole `chezmoi apply` before its run_onchange_after_
scripts. Both directions have to hold: a denied container is skipped with one
warning, and any other Mac still gets the table.

The denial is a TCC decision that no test can cause, so a fake `ls` on PATH
answers as the real one does when macOS denies it.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTAINER = "Library/Containers/dev.ensan.inputmethod.azooKeyMac"
TABLE = (
    f"{CONTAINER}/Data/Library/Application Support/azooKeyMac/CustomInputTable"
    "/custom_input_table.tsv"
)
SCRIPT = "configure-azookey.sh"
DENYING_LS = '#!/bin/sh\necho "ls: $1: Operation not permitted" >&2\nexit 1\n'


class TestAzookeyProbe(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "home"
        self.home.mkdir()
        self.shim = Path(tmp.name) / "bin"
        self.shim.mkdir()

    def chezmoi(
        self, *args: str, denied: bool = False
    ) -> subprocess.CompletedProcess[str]:
        path = os.environ["PATH"]
        if denied:
            ls = self.shim / "ls"
            ls.write_text(DENYING_LS, encoding="utf-8")
            ls.chmod(0o755)
            path = f"{self.shim}{os.pathsep}{path}"
        return subprocess.run(
            ["chezmoi", "--source", str(ROOT / "chezmoi"), *args],
            env={"HOME": str(self.home), "PATH": path},
            capture_output=True,
            text=True,
            check=False,
        )

    def managed(self, *, denied: bool = False) -> tuple[list[str], str]:
        proc = self.chezmoi("managed", denied=denied)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout.splitlines(), proc.stderr

    def test_a_denied_container_is_skipped_with_one_warning(self) -> None:
        managed, stderr = self.managed(denied=True)
        self.assertEqual([p for p in managed if "azookey" in p.lower()], [])
        self.assertIn(".claude/CLAUDE.md", managed)
        self.assertEqual(len(stderr.splitlines()), 1, stderr)
        self.assertIn(f"~/{CONTAINER}", stderr)

    def test_without_a_container_the_table_is_managed(self) -> None:
        managed, stderr = self.managed()
        self.assertIn(TABLE, managed)
        self.assertIn(SCRIPT, managed)
        self.assertEqual(stderr, "")

    def test_a_readable_container_is_managed(self) -> None:
        (self.home / CONTAINER / "Data").mkdir(parents=True)
        managed, stderr = self.managed()
        self.assertIn(TABLE, managed)
        self.assertIn(SCRIPT, managed)
        self.assertEqual(stderr, "")

    def test_the_first_apply_after_access_is_allowed_writes_the_table(self) -> None:
        """The scripts stay out of it: they would write to the real machine."""
        (self.home / CONTAINER / "Data").mkdir(parents=True)
        apply = ("apply", "--exclude", "scripts", "--force", str(self.home / "Library"))

        proc = self.chezmoi(*apply, denied=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse((self.home / TABLE).exists())

        proc = self.chezmoi(*apply)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue((self.home / TABLE).exists())


if __name__ == "__main__":
    unittest.main()
