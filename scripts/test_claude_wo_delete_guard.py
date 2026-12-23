"""Tests of the verdict of claude-wo-delete-guard.

The line they hold:

  deny : every ref that `git push` deletes on origin is `wo/…`. No spelling
         (`--delete`, `-d`, `:ref`), `-C`, variable, loop, redirect or `$(…)`
         hides it.
  allow: a deletion that names one ref outside `wo/` (the permission rules ask
         the human), a push that deletes nothing, a push whose deletions the
         hook cannot read, a mention in text, no git-wo-delete on PATH, another
         tool, broken stdin, the escape marker.

The denied commands have the forms found in the transcripts of 2026-12-11 to
2026-12-23.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-wo-delete-guard"


def bash_call(command: str) -> str:
    return json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})


class WoDeleteGuardTest(unittest.TestCase):
    def setUp(self) -> None:
        jq = shutil.which("jq")
        if jq is None:  # pragma: no cover - the devShell has it
            raise unittest.SkipTest("jq not on PATH")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # A bin that holds jq alone: jq's own directory can hold the real
        # git-wo-delete too.
        jq_bin = Path(self.tmp.name) / "jq-bin"
        jq_bin.mkdir()
        (jq_bin / "jq").symlink_to(jq)
        tool_bin = Path(self.tmp.name) / "tool-bin"
        tool_bin.mkdir()
        fake = tool_bin / "git-wo-delete"
        fake.write_text("#!/bin/sh\nexit 0\n")
        fake.chmod(0o755)
        self.base_path = os.pathsep.join([str(jq_bin), "/usr/bin", "/bin"])
        self.path_with_tool = os.pathsep.join([str(tool_bin), self.base_path])

    def run_guard(
        self, stdin: str, *, tool: bool = True
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPT)],
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
            env={"PATH": self.path_with_tool if tool else self.base_path},
        )

    def assert_denied(self, command: str, *replacements: str) -> str:
        """The reason names each replacement on a line of its own."""
        p = self.run_guard(bash_call(command))
        self.assertEqual(p.returncode, 2, command)
        lines = [line.strip() for line in p.stderr.splitlines()]
        got = [line.split("（")[0].strip() for line in lines]
        self.assertEqual(
            [line for line in got if line.startswith("git-wo-delete")],
            [f"git-wo-delete {refs}" for refs in replacements],
            command,
        )
        return p.stderr

    def assert_allowed(self, command: str) -> None:
        p = self.run_guard(bash_call(command))
        self.assertEqual(p.returncode, 0, command)
        self.assertEqual(p.stderr, "", command)

    # --- denied ---

    def test_deny_every_spelling_that_deletes_a_wo_branch(self) -> None:
        for command in (
            "git push origin --delete wo/a",
            "git push -q origin --delete wo/a 2>&1 | tail -1",
            "git push --delete origin wo/a",
            "git push -d origin wo/a",
            "git push -qd origin wo/a",
            "git push origin wo/a --delete",
            "git push origin --delete -- wo/a",
            "git push origin --delete refs/heads/wo/a",
            "git push -q origin :wo/a",
            "git push origin +:wo/a",
            "git push -q origin :refs/heads/wo/a --no-verify",
            "git push origin --delete 'wo/a'",
            'git push origin --delete "wo/a" >/dev/null 2>&1',
            "git push origin \\\n  --delete wo/a",
            "/usr/bin/git --no-pager -c core.sshCommand=ssh push origin :wo/a",
        ):
            with self.subTest(command):
                self.assert_denied(command, "wo/a")

    def test_deny_several_branches_and_name_them_all(self) -> None:
        self.assert_denied(
            "git push origin --delete wo/x-none wo/x-patch 2>&1 | tail -5; "
            'echo "push_exit=${pipestatus[1]}"',
            "wo/x-none wo/x-patch",
        )
        self.assert_denied("git push origin :wo/a :wo/b", "wo/a wo/b")
        self.assert_denied(
            "git push origin :wo/a; git push -q origin --delete wo/b", "wo/a", "wo/b"
        )

    def test_deny_a_deletion_beside_a_ref_that_is_pushed(self) -> None:
        self.assert_denied("git push origin HEAD:wo/new :wo/old", "wo/old")
        self.assert_denied(
            "git push --force-with-lease origin wo/new "
            "&& git push origin --delete wo/old",
            "wo/old",
        )

    def test_deny_in_another_repo_and_say_to_move_there(self) -> None:
        reason = self.assert_denied(
            "git -C $R/homebrew-tap push origin --delete wo/a 2>&1 | tail -1", "wo/a"
        )
        self.assertIn("cd $R/homebrew-tap", reason)
        reason = self.assert_denied(
            'git -C "/w/.github/.claude/worktrees/x" push -q origin --delete wo/a',
            "wo/a",
        )
        self.assertIn("cd /w/.github/.claude/worktrees/x", reason)
        self.assertNotIn(
            "`cd", self.assert_denied("git push origin --delete wo/a", "wo/a")
        )

    def test_deny_at_any_command_position(self) -> None:
        for command in (
            "cd /r && gh pr close 33 && git push origin --delete wo/a 2>&1 | tail -1",
            "furrow sync\ngit push origin --delete wo/a",
            "(cd /r; git push origin --delete wo/a)",
            'echo "$(cd /r; git push origin --delete wo/a 2>&1)"',
            "if git push origin --delete wo/a; then echo ok; fi",
            "GIT_SSH_COMMAND='ssh -v' timeout 60 git push origin --delete wo/a",
            "case $x in wo/*) git push origin --delete wo/a ;; esac",
            "git push origin --delete wo/a &",
        ):
            with self.subTest(command):
                self.assert_denied(command, "wo/a")

    def test_deny_a_ref_that_the_call_sets_in_a_variable(self) -> None:
        # The first form is the one that waited 17.3 minutes.
        self.assert_denied(
            "cd /r && for b in wo/old-glob wo/probe; do "
            "git push -q origin --delete $b 2>&1 | grep -v remote; done; git fetch",
            "$b",
        )
        self.assert_denied(
            'for b in wo/x wo/y\ndo\n  git push origin ":${b}"\ndone', "$b"
        )
        self.assert_denied("b=wo/x; git push origin --delete $b", "$b")
        self.assert_denied(
            "for t in x y; do git push origin --delete wo/$t; done", "wo/$t"
        )

    def test_deny_a_call_after_text_that_holds_a_quote_or_a_heredoc_mark(self) -> None:
        # A mark in text, read as an opening one, would hide the call after it.
        for text in (
            "# don't wait",
            'echo "don\'t wait"',
            "echo don\\'t wait",
            "echo $'don\\'t wait'",
            "echo 'a <<EOF b'",
            "echo $((1 << 2)) ${x#\\}} ${y:-${z}} `echo ')'`",
            "cat <<'EOF'\ndon't (wait\nEOF",
            "cat <<-EOF\n\tdon't \"wait\n\tEOF",
            "cat <<A - <<B\nit's\nA\nit's\nB",
            "cat <<< EOF",
            "diff <(git show :x) <(cat y) &>/dev/null",
        ):
            with self.subTest(text):
                self.assert_denied(f"{text}\ngit push origin --delete wo/a", "wo/a")

    def test_the_reason_says_that_nothing_ran_and_names_the_escape(self) -> None:
        reason = self.assert_denied("rm x; git push origin :wo/a", "wo/a")
        self.assertIn("どの部分も実行されていません", reason)
        self.assertIn("CLAUDE_ALLOW_PUSH_DELETE=1", reason)

    # --- allowed ---

    def test_allow_a_deletion_of_anything_else(self) -> None:
        for refs in (
            "--delete probe/names probe/lines",
            "--delete probe/time wo/ci-by-line",
            "--delete wo/a probe/b",
            ":wo/a :refs/tags/wo/a",
            ":refs/tags/apps/wo/v0.0.0",
            "--delete refs/tags/wo/v1",
            "--delete main :wo/a",
            "--delete two/a",
        ):
            with self.subTest(refs):
                self.assert_allowed(f"git push -q origin {refs}")
        self.assert_allowed(
            "git push origin --delete wo/a; git push origin --delete probe/b"
        )
        self.assert_allowed(
            "for b in wo/x probe/y; do git push origin --delete $b; done"
        )

    def test_allow_a_push_that_deletes_nothing(self) -> None:
        for command in (
            "git push -u origin wo/a",
            "git push origin wo/a 2>&1 | tail -2",
            "git push origin HEAD:refs/heads/wo/a",
            "git push origin : && git branch -D wo/a",
            "git push --dry-run origin --delete wo/a",
            "git push && git branch -d wo/a",
            "git branch -d wo/a; git push",
            "git push --delete wo/a",
        ):
            with self.subTest(command):
                self.assert_allowed(command)

    def test_allow_a_deletion_it_cannot_name(self) -> None:
        for command in (
            "git push origin --delete $b # wo/a",
            "b=wo/a; b=$(cat f); git push origin --delete $b",
            "b=wo/a; read -r b <f; git push origin --delete $b",
            "b='wo/a main'; git push origin --delete $b",
            "git push origin --delete wo/a+b",
            "for b in $(git branch -l 'wo/*'); do git push origin --delete $b; done",
            "git push origin --delete wo/$(cat f)",
            "git push origin --delete wo/a $1",
            "git push upstream --delete wo/a",
            "git push git@github.com:o/r.git :wo/a",
            "git push --force-with-lease=wo/a:abc origin :wo/a",
            "git push --prune origin 'refs/heads/wo/*'",
            "git push -o ci.skip origin --delete wo/a",
            "git --git-dir=/r/.git push origin --delete wo/a",
            "git push origin --delete wo/a 'unterminated",
        ):
            with self.subTest(command):
                self.assert_allowed(command)

    def test_allow_a_mention(self) -> None:
        mention = "git push origin --delete wo/a"
        for command in (
            f"grep -rn '{mention}' docs/",
            f"echo {mention}",
            f"git-wo-delete wo/a # not raw; {mention}",
            f'git commit -m "say why;\n{mention}\nwaits"',
            f"cat <<'EOF'\nIt's `{mention}`;\n{mention}\n$({mention})\nEOF",
            f"gh pr create --body \"$(cat <<'EOF'\nIt isn't\n{mention}\nEOF\n)\"",
        ):
            with self.subTest(command):
                self.assert_allowed(command)

    def test_allow_the_replacement_itself(self) -> None:
        self.assert_allowed("git push origin wo/b && git-wo-delete wo/a")

    def test_allow_the_escape_marker(self) -> None:
        self.assert_allowed(
            "git push origin --delete wo/a # CLAUDE_ALLOW_PUSH_DELETE=1"
        )

    def test_allow_when_git_wo_delete_is_not_on_path(self) -> None:
        p = self.run_guard(bash_call("git push origin --delete wo/a"), tool=False)
        self.assertEqual((p.returncode, p.stderr), (0, ""))

    def test_allow_another_tool(self) -> None:
        stdin = json.dumps(
            {
                "tool_name": "Read",
                "tool_input": {"command": "git push origin --delete wo/a"},
            }
        )
        self.assertEqual(self.run_guard(stdin).returncode, 0)

    def test_allow_broken_stdin(self) -> None:
        for stdin in ("{not json", "", "[]", '"git push wo/"'):
            with self.subTest(stdin):
                p = self.run_guard(stdin)
                self.assertEqual((p.returncode, p.stderr), (0, ""))


if __name__ == "__main__":
    unittest.main()
