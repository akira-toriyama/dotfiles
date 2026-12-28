"""Tests of the verdict of claude-off-limits-guard.

The line they hold:

  deny : a pattern of the list matches anywhere in the hook's input, in upper or
         lower case: in a command, a URL, a search, the session's directory.
  allow: no pattern matches. Without a list that can be read, every call passes,
         and the message to the user names the file and the command that repairs it.

This repo is public, so the organizations here are made up, and the list is one
that the test writes. The real one is in dotfiles-private.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-off-limits-guard"

LIST = """\
# acme-comment is a comment, not a pattern.

acme[-_]*corp
  # An indented comment, and a line of blanks:
\x20\x20
(globex|initech)-labs
"""


def call(tool: str, cwd: str = "/work", **tool_input: str) -> str:
    # ensure_ascii=False: Claude Code sends the text as UTF-8.
    payload = {"cwd": cwd, "tool_name": tool, "tool_input": tool_input}
    return json.dumps(payload, ensure_ascii=False)


class OffLimitsGuardTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ghq_root = Path(tmp.name)
        self.repo = self.ghq_root / "github.com/akira-toriyama/dotfiles-private"
        self.list = self.repo / "claude-off-limits-guard" / "patterns.txt"
        (self.repo / ".git").mkdir(parents=True)
        self.list.parent.mkdir()
        self.list.write_text(LIST)

    def run_guard(self, stdin: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPT)],
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
            env={"PATH": os.environ["PATH"], "GHQ_ROOT": str(self.ghq_root)},
        )

    def assert_denied(self, stdin: str, name: str) -> None:
        p = self.run_guard(stdin)
        self.assertEqual((p.returncode, p.stdout), (2, ""), stdin)
        self.assertIn(f"`{name}`", p.stderr)
        self.assertIn("2026-08-16", p.stderr)
        self.assertIn("次にすること", p.stderr)

    def assert_silent(self, stdin: str) -> None:
        p = self.run_guard(stdin)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""), stdin)

    def assert_passes_with_a_message(self, stdin: str) -> str:
        p = self.run_guard(stdin)
        self.assertEqual((p.returncode, p.stderr), (0, ""), stdin)
        out: dict[str, Any] = json.loads(p.stdout)
        # No verdict: the permission rules still decide.
        self.assertEqual(list(out), ["systemMessage"])
        message = out["systemMessage"]
        assert isinstance(message, str)
        self.assertIn(str(self.list), message)
        return message

    def test_a_name_in_any_of_the_tools_is_denied(self) -> None:
        self.assert_denied(
            call("Bash", command="gh repo view acme-corp/x"), "acme-corp"
        )
        self.assert_denied(
            call("WebFetch", url="https://github.com/AcmeCorp/x"), "AcmeCorp"
        )
        self.assert_denied(call("WebSearch", query="ACME_CORP sdk"), "ACME_CORP")

    def test_every_pattern_of_the_list_counts_and_is_an_extended_one(self) -> None:
        self.assert_denied(call("Bash", command="cd initech-labs"), "initech-labs")

    def test_the_directory_of_the_session_counts(self) -> None:
        self.assert_denied(
            call("Bash", cwd="/w/github.com/acme-corp/x", command="git log"),
            "acme-corp",
        )

    def test_a_name_after_japanese_text_and_on_a_later_line_is_denied(self) -> None:
        self.assert_denied(
            call("Bash", command="echo 確かめる\ngit clone acme-corp/x"), "acme-corp"
        )

    def test_a_call_without_a_name_passes_in_silence(self) -> None:
        self.assert_silent(call("Bash", command="gh repo view akira-toriyama/furrow"))
        self.assert_silent(call("WebSearch", query="acme の corp"))

    def test_a_comment_and_a_blank_line_are_no_patterns(self) -> None:
        self.assert_silent(call("Bash", command="echo acme-comment"))

    def test_without_the_repo_the_message_names_the_clone(self) -> None:
        self.list.unlink()
        self.list.parent.rmdir()
        (self.repo / ".git").rmdir()
        self.repo.rmdir()
        message = self.assert_passes_with_a_message(
            call("Bash", command="gh repo view acme-corp/x")
        )
        self.assertIn(
            "git clone git@github.com:akira-toriyama/dotfiles-private.git "
            + str(self.repo),
            message,
        )

    def test_without_a_pattern_the_message_names_the_pull(self) -> None:
        """A checkout on an old branch has no list (seen on 2026-12-28)."""
        fix = f"git -C {self.repo} switch main && git -C {self.repo} pull --ff-only"
        self.list.write_text("# only a comment\n\n")
        self.assertIn(fix, self.assert_passes_with_a_message(call("Bash", command="x")))
        self.list.unlink()
        self.assertIn(fix, self.assert_passes_with_a_message(call("Bash", command="x")))

    def test_a_pattern_that_grep_refuses_is_reported(self) -> None:
        self.list.write_text("acme[-_*corp\n")
        message = self.assert_passes_with_a_message(call("Bash", command="ls"))
        self.assertIn("正規表現を直す", message)


if __name__ == "__main__":
    unittest.main()
