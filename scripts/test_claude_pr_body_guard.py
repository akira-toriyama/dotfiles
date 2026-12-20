"""Verdicts of claude-pr-body-guard.

The boundary these tests fix:

  denied : `gh pr create` / `gh pr edit` in command position that reads its body
           from $TMPDIR, /tmp or /var/folders, behind a cd, a pipe, a loop, a
           line continuation or a title that holds shell operators
  allowed: stdin, a scratchpad, a path outside those directories, a mention in
           prose, another command's -F, another tool, broken stdin, the marker

The denied commands are shortened from calls in the transcripts of 2026-11-30 to
2026-12-20.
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
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-pr-body-guard"
SCRATCHPAD = "/private/tmp/claude-501/s/560555147673/scratchpad"


def bash_call(command: str) -> str:
    return json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})


class PrBodyGuardTest(unittest.TestCase):
    def setUp(self) -> None:
        jq = shutil.which("jq")
        if jq is None:  # pragma: no cover - the devShell provides it
            raise unittest.SkipTest("jq not on PATH")
        self.path = os.pathsep.join([str(Path(jq).parent), "/usr/bin", "/bin"])

    def run_guard(
        self, stdin: str, *, path: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        bash = shutil.which("bash") or "/bin/bash"
        return subprocess.run(
            [bash, str(SCRIPT)],
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
            env={"PATH": path or self.path},
        )

    def reason(self, command: str) -> str:
        p = self.run_guard(bash_call(command))
        self.assertEqual((p.returncode, p.stderr), (0, ""), command)
        self.assertNotEqual(p.stdout, "", f"not denied: {command}")
        out = json.loads(p.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        self.assertEqual(out["permissionDecision"], "deny")
        return str(out["permissionDecisionReason"])

    def assert_denied(self, command: str, path: str) -> None:
        self.assertIn(f": {path}\n", self.reason(command), command)

    def assert_allowed(self, command: str) -> None:
        p = self.run_guard(bash_call(command))
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""), command)

    # --- denied: the two calls of 2026-12-20 that took another session's body ---

    def test_deny_the_edit_that_overwrote_github_343(self) -> None:
        self.assert_denied(
            "python3 - <<'EOF'\nopen(p,'w').write(s[:a]+new+s[b:])\nEOF\n"
            'gh pr edit 343 --repo o/.github --body-file "$TMPDIR/pr-body.md" '
            "2>&1 | tail -1; gh pr view 343 --repo o/.github --json body",
            "$TMPDIR/pr-body.md",
        )

    def test_deny_the_create_that_opened_dotfiles_506_with_another_body(self) -> None:
        self.assert_denied(
            "git push -u origin wo/x 2>&1 | tail -2 && gh pr create --draft "
            '--title "$(git log -1 --format=%s)" --body-file "$TMPDIR/pr-body.md" '
            "2>&1 | tail -1",
            "$TMPDIR/pr-body.md",
        )

    # --- denied: the other spellings ---

    def test_deny_every_shared_directory(self) -> None:
        for path in (
            "$TMPDIR/pr.md",
            "${TMPDIR}/pr.md",
            "${TMPDIR:-/tmp}/pr.md",
            "/tmp/pr.md",
            "/tmp/claude-501/t77bt-review/body-new.md",
            "/private/tmp/claude-501/pr.md",
            "/var/folders/nx/x/T/pr.md",
            "/private/var/folders/nx/x/T/pr.md",
        ):
            for quote in ("", '"'):
                with self.subTest(path=path, quote=quote):
                    self.assert_denied(
                        f"gh pr create --draft --body-file {quote}{path}{quote}", path
                    )

    def test_deny_a_name_that_holds_the_task_id(self) -> None:
        self.assert_denied(
            'gh pr create --body-file "$TMPDIR/t-3exs-pr.md"', "$TMPDIR/t-3exs-pr.md"
        )

    def test_deny_the_short_flag_and_the_equals_sign(self) -> None:
        self.assert_denied("gh pr edit 5 -F $TMPDIR/b.md", "$TMPDIR/b.md")
        self.assert_denied("gh pr create --body-file=/tmp/b.md", "/tmp/b.md")

    def test_deny_behind_a_title_that_holds_shell_operators(self) -> None:
        self.assert_denied(
            'gh pr create --title "a; b | c & d (t-1)" --body-file /tmp/b.md',
            "/tmp/b.md",
        )

    def test_deny_across_a_line_continuation(self) -> None:
        self.assert_denied(
            'gh pr create --repo o/r \\\n  --title "x" \\\n  --body-file /tmp/b.md',
            "/tmp/b.md",
        )

    def test_deny_inside_a_loop_and_a_subshell(self) -> None:
        self.assert_denied(
            "for r in a b; do (cd $r && gh pr create --body-file "
            '"$TMPDIR/prb/$r.md" | tail -1); done',
            "$TMPDIR/prb/$r.md",
        )

    def test_deny_inside_a_command_substitution(self) -> None:
        self.assert_denied("url=$(gh pr create --body-file /tmp/b.md)", "/tmp/b.md")

    def test_the_reason_names_both_replacements_and_the_marker(self) -> None:
        reason = self.reason("gh pr create --body-file /tmp/b.md")
        for needle in (
            "--body-file - <<'EOF'",
            "scratchpad",
            "CLAUDE_ALLOW_SHARED_BODY_FILE=1",
        ):
            self.assertIn(needle, reason)

    # --- allowed ---

    def test_allow_what_the_reason_tells_the_session_to_write(self) -> None:
        self.assert_allowed("gh pr create --draft --body-file - <<'EOF'\nbody\nEOF")
        self.assert_allowed(f"gh pr edit 5 --body-file {SCRATCHPAD}/pr-body.md")
        self.assert_allowed(f'gh pr edit 5 -F "{SCRATCHPAD}/pr-body.md"')
        self.assert_allowed(f'gh pr edit 5 --body-file "{SCRATCHPAD}"/pr-body.md')
        self.assert_allowed(
            'f=$(mktemp "$TMPDIR/pr-body.XXXXXX") && printf body > "$f" && '
            'gh pr edit 5 --body-file "$f"'
        )

    def test_allow_a_path_outside_the_shared_directories(self) -> None:
        self.assert_allowed("gh pr create --body-file ../pr-body.md")
        self.assert_allowed('gh pr create --body-file "$HOME/.cache/x/pr-body.md"')

    def test_allow_a_shared_path_that_is_not_the_body(self) -> None:
        self.assert_allowed(
            "git commit -F $TMPDIR/msg && gh pr create --body-file - < x 2>/tmp/err"
        )
        self.assert_allowed("gh pr edit 5 --title x; git commit -F $TMPDIR/msg")
        self.assert_allowed("gh pr view 5 --json body --jq .body > $TMPDIR/old.md")

    def test_allow_a_mention(self) -> None:
        self.assert_allowed("grep -rn 'gh pr create --body-file /tmp/x' docs/")
        self.assert_allowed(
            "furrow note t-1 - <<'EOF'\n"
            '外の `gh pr create --body-file "$TMPDIR/pr-body.md"` に渡したため。\n'
            "EOF"
        )

    def test_allow_the_marker(self) -> None:
        self.assert_allowed(
            "CLAUDE_ALLOW_SHARED_BODY_FILE=1 gh pr create --body-file /tmp/b.md"
        )

    def test_allow_another_tool_and_broken_stdin(self) -> None:
        call = "gh pr create --body-file /tmp/b.md"
        other = json.dumps({"tool_name": "Write", "tool_input": {"command": call}})
        for stdin in (other, "{gh pr create --body-file /tmp/b.md", ""):
            p = self.run_guard(stdin)
            self.assertEqual((p.returncode, p.stdout), (0, ""), stdin)

    def test_allow_without_jq(self) -> None:
        with tempfile.TemporaryDirectory() as only_cat:
            (Path(only_cat) / "cat").symlink_to(shutil.which("cat") or "/bin/cat")
            p = self.run_guard(
                bash_call("gh pr create --body-file /tmp/b.md"), path=only_cat
            )
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))


if __name__ == "__main__":
    unittest.main()
