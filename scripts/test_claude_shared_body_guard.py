"""Verdicts of claude-shared-body-guard.

The boundary these tests fix:

  denied : a pull request or furrow body that a call in command position reads
           from $TMPDIR, /tmp or /var/folders: through a flag, stdin, `cat` or a
           variable, behind a cd, a pipe, a loop, a line continuation or a title
           that holds shell operators; and a Markdown file that is copied from
           there to a scratchpad
  allowed: a heredoc, a scratchpad, a path outside those directories, a mention
           in quotes, a comment or a heredoc, another command's flag, another
           tool, broken stdin, the marker

Most of the denied commands are shortened from calls in the transcripts of
2026-11-30 to 2026-12-23. Those with `furrow edit --replace` are not: the flag is
newer.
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
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-shared-body-guard"
SCRATCHPAD = "/private/tmp/claude-501/s/560555147673/scratchpad"


def bash_call(command: str) -> str:
    return json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})


class SharedBodyGuardTest(unittest.TestCase):
    def setUp(self) -> None:
        jq = shutil.which("jq")
        if jq is None:  # pragma: no cover - the devShell provides it
            raise unittest.SkipTest("jq not on PATH")
        self.path = os.pathsep.join([str(Path(jq).parent), "/usr/bin", "/bin"])

    def run_guard(
        self, stdin: str, *, path: str | None = None, script: Path = SCRIPT
    ) -> subprocess.CompletedProcess[str]:
        bash = shutil.which("bash") or "/bin/bash"
        return subprocess.run(
            [bash, str(script)],
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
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

    # --- denied: the calls of 2026-12-23 ---

    def test_deny_the_note_that_put_another_task_into_t_r8e2(self) -> None:
        self.assert_denied(
            'cd /w/projects && furrow note t-r8e2 - < "$TMPDIR/note.md"; '
            'echo "note rc=$?"; furrow sync; echo "sync rc=$?"',
            "$TMPDIR/note.md",
        )

    def test_deny_the_copy_that_zmk_vfx_beacon_114_was_opened_with(self) -> None:
        self.assert_denied(
            f"S={SCRATCHPAD}; cp $TMPDIR/body.md $S/pr-body.md && python3 - <<'E'\n"
            "print(1)\nE",
            "$TMPDIR/body.md",
        )

    # --- denied: the other ways to read the body ---

    def test_deny_every_way_furrow_reads_a_body(self) -> None:
        for command in (
            "furrow note t-1 - < $TMPDIR/n.md | tail -3",
            "furrow note t-1 - --prepend <$TMPDIR/n.md",
            'furrow note t-1 --file "$TMPDIR/n.md" && furrow sync',
            'furrow note t-1 "$(cat $TMPDIR/n.md)"',
            "cat $TMPDIR/n.md | furrow note t-1 -",
            'furrow edit e-1 --body-file $TMPDIR/n.md --expect-updated "$(furrow '
            'epic show e-1 --json | jq -r .updated)"',
            'furrow edit e-1 --expect-updated "$(furrow epic show e-1 --json | '
            'jq -r .updated)" --body-file $TMPDIR/n.md',
            "furrow edit t-1 --body - < $TMPDIR/n.md",
            "furrow add 'a title; with (operators)' -e e-1 --body-file $TMPDIR/n.md",
            "furrow done t-1 --note - < $TMPDIR/n.md",
            "furrow note t-1 - 2>&1 < $TMPDIR/n.md",
            "FURROW_DIR=/w/projects/.furrow furrow note t-1 - < $TMPDIR/n.md",
            "for i in a b; do furrow note $i - < $TMPDIR/n.md 2>&1 | tail -1; done",
            "furrow epic add 'the show' --lane someday --body-file $TMPDIR/n.md",
            "furrow epic add 'the show' --body - < $TMPDIR/n.md",
        ):
            with self.subTest(command=command):
                self.assert_denied(command, "$TMPDIR/n.md")

    def test_deny_a_furrow_file_of_replacements_or_tasks(self) -> None:
        for command in (
            "furrow edit t-1 --replace {}",
            "furrow edit t-1 --replace={} --json && furrow sync",
            'furrow edit t-1 --json --replace "{}"',
            "furrow edit t-1 --replace - < {}",
            "furrow add --batch {} --json",
            "furrow add -e e-1 --lane ready --batch={}",
            "furrow add --batch - < {}",
        ):
            for path in ("/tmp/x", "$TMPDIR/x.ndjson"):
                with self.subTest(command=command, path=path):
                    self.assert_denied(command.format(path), path)

    def test_deny_every_way_gh_reads_a_body(self) -> None:
        for command in (
            "gh pr edit 224 --body-file - < $TMPDIR/b.txt; cifail wait --pr 224",
            'gh pr edit 5 --body "$(cat $TMPDIR/b.txt)"',
            'gh pr edit 5 -b "$(<$TMPDIR/b.txt)"',
            'gh pr edit 5 --body "## Summary\n\n$(cat "$TMPDIR/b.txt")"',
            "cat $TMPDIR/b.txt | gh pr create --draft --body-file -",
            'gh pr create --title "$(git log -1 --format=%s | head -1)" '
            "--body-file $TMPDIR/b.txt",
        ):
            with self.subTest(command=command):
                self.assert_denied(command, "$TMPDIR/b.txt")

    def test_deny_a_path_in_a_variable(self) -> None:
        self.assert_denied(
            'f=$TMPDIR/e.md; cp .furrow/bodies/e-1.md "$f"\n'
            'furrow edit e-1 --body-file "$f"',
            "$TMPDIR/e.md",
        )
        self.assert_denied(
            'W="$TMPDIR/w"; B=${W}/b; gh pr edit 237 --body-file $B/body.md',
            "$TMPDIR/w/b/body.md",
        )

    def test_deny_a_copy_to_the_scratchpad(self) -> None:
        for command in (
            f"cp $TMPDIR/pr.md {SCRATCHPAD}/pr.md && gh pr create --body-file "
            f"{SCRATCHPAD}/pr.md",
            f'SP={SCRATCHPAD}; mv "$TMPDIR/pr.md" "$SP/"',
            f"cp -p $TMPDIR/a.txt $TMPDIR/pr.md {SCRATCHPAD}",
        ):
            with self.subTest(command=command):
                self.assert_denied(
                    command, "$TMPDIR/a.txt" if "a.txt" in command else "$TMPDIR/pr.md"
                )
        self.assert_denied(f'cp "$TMPDIR"/b/*.md {SCRATCHPAD}/b/', "$TMPDIR")
        self.assert_denied(
            f'f=$TMPDIR/pr.md\nS={SCRATCHPAD}\ncp "$f" "$S/"', "$TMPDIR/pr.md"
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
        self.assert_denied(
            "bash -c 'cd r; gh pr create --draft \\\n  --body-file /tmp/b.md'",
            "/tmp/b.md",
        )

    def test_deny_a_directory_whose_name_only_starts_like_the_scratchpad(self) -> None:
        path = "$TMPDIR/scratchpad-x/pr.md"
        self.assert_denied(f"gh pr create --body-file {path}", path)

    def test_deny_inside_a_loop_and_a_subshell(self) -> None:
        self.assert_denied(
            "for r in a b; do (cd $r && gh pr create --body-file "
            '"$TMPDIR/prb/$r.md" | tail -1); done',
            "$TMPDIR/prb/$r.md",
        )

    def test_deny_inside_a_command_substitution(self) -> None:
        self.assert_denied("url=$(gh pr create --body-file /tmp/b.md)", "/tmp/b.md")

    def test_the_reason_says_what_was_not_written_and_what_to_do(self) -> None:
        reason = self.reason("gh pr create --body-file /tmp/b.md")
        for needle in (
            "この呼び出しで書くはずだったファイルは、作られていません",
            "本文をもう一度書いて",
            "--body-file - <<'EOF'",
            "furrow note <id> - <<'EOF'",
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
        self.assert_allowed("furrow note t-1 - <<'EOF' && furrow sync\nbody\nEOF")
        self.assert_allowed("furrow edit t-1 --body-file - <<'EOF'\nbody\nEOF")
        self.assert_allowed(f"S={SCRATCHPAD}; furrow note t-1 - < $S/note.md")
        self.assert_allowed(f"S={SCRATCHPAD}\nfurrow edit e-1 --body-file ${{S}}/e.md")

    def test_allow_replacements_or_tasks_from_stdin_or_the_scratchpad(self) -> None:
        line = '{"old": "a", "new": "furrow edit t-1 --replace /tmp/x"}'
        for call in ("furrow edit t-1 --replace", "furrow add --batch"):
            for command in (
                f"{call} - <<'EOF'\n{line}\nEOF",
                f"{call} {SCRATCHPAD}/x.ndjson",
                f'S={SCRATCHPAD}; {call} "$S/x.ndjson" 2>/tmp/err',
                f"{call} x.ndjson > /tmp/out.json",
            ):
                with self.subTest(command=command):
                    self.assert_allowed(command)

    def test_allow_a_path_outside_the_shared_directories(self) -> None:
        self.assert_allowed("gh pr create --body-file ../pr-body.md")
        self.assert_allowed('gh pr create --body-file "$HOME/.cache/x/pr-body.md"')

    def test_allow_a_shared_path_that_is_not_the_body(self) -> None:
        self.assert_allowed(
            "git commit -F $TMPDIR/msg && gh pr create --body-file - < x 2>/tmp/err"
        )
        self.assert_allowed("gh pr edit 5 --title x; git commit -F $TMPDIR/msg")
        self.assert_allowed("gh pr view 5 --json body --jq .body > $TMPDIR/old.md")
        self.assert_allowed("furrow note t-1 done 2>$TMPDIR/err; wc -c < $TMPDIR/err")
        self.assert_allowed("furrow edit t-1 --body-file b.md > $TMPDIR/out.json")
        self.assert_allowed("gh pr edit 5 --title x && cat $TMPDIR/log")
        self.assert_allowed("cat $TMPDIR/log; gh pr edit 5 --add-label reviewed")
        self.assert_allowed("cat $TMPDIR/log 2>&1 & furrow note t-1 done")

    def test_allow_a_copy_that_brings_no_body_to_the_scratchpad(self) -> None:
        self.assert_allowed(f"cp $TMPDIR/a.py {SCRATCHPAD}/a.py; cp a.md b.md")
        self.assert_allowed(f"cp {SCRATCHPAD}/pr.md $TMPDIR/pr.md")
        self.assert_allowed(f"cp {SCRATCHPAD}/a.md {SCRATCHPAD}/b.md")
        self.assert_allowed("cp $TMPDIR/README.md docs/README.md")

    def test_allow_a_mention(self) -> None:
        self.assert_allowed("grep -rn 'gh pr create --body-file /tmp/x' docs/")
        self.assert_allowed(
            "furrow note t-1 - <<'EOF'\n"
            '外の `gh pr create --body-file "$TMPDIR/pr-body.md"` に渡したため。\n'
            "EOF"
        )
        call = "gh pr create --body-file /tmp/x.md"
        for command in (
            f"cat > notes.md <<'EOF'\n{call}\nfirst; {call}\nEOF",
            f"echo 'first; {call}'",
            f'git commit -m "first; {call}"',
            f"true # first; {call}",
            "furrow note t-1 - <<'EOF'\nfurrow note t-2 - < $TMPDIR/note.md\nEOF",
            f"furrow note t-1 - <<'EOF'\ncp /tmp/pr.md {SCRATCHPAD}/pr.md\nEOF",
            'furrow note t-1 "one\nfurrow note t-2 - < $TMPDIR/note.md\ntwo"',
        ):
            with self.subTest(command=command):
                self.assert_allowed(command)

    def test_a_variable_that_holds_itself_ends(self) -> None:
        self.assert_allowed("P=$P$P; P=$P$P; P=$P$P; furrow note t-1 - < /w/tmp/$P")
        script = "S=/w; cd $S; ls $S/a $S/b\n" * 40
        self.assert_allowed(f"cat > {SCRATCHPAD}/x.sh <<'EOF'\n{script}EOF\nfurrow ls")
        self.assert_allowed(f"furrow note t-1 - <<'EOF'\n{script}$TMPDIR\nEOF")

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

    def test_allow_without_the_mask(self) -> None:
        with tempfile.TemporaryDirectory() as alone:
            copy = Path(alone) / SCRIPT.name
            shutil.copy(SCRIPT, copy)
            p = self.run_guard(
                bash_call("gh pr create --body-file /tmp/b.md"), script=copy
            )
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))

    def test_allow_without_jq(self) -> None:
        with tempfile.TemporaryDirectory() as only_cat:
            (Path(only_cat) / "cat").symlink_to(shutil.which("cat") or "/bin/cat")
            p = self.run_guard(
                bash_call("gh pr create --body-file /tmp/b.md"), path=only_cat
            )
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))


if __name__ == "__main__":
    unittest.main()
