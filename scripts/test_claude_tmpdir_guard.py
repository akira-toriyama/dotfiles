"""Verdicts of claude-tmpdir-guard.

The boundary these tests fix:

  denied : a call that writes over, extracts into or removes an entry of a shared
           temporary directory that is there already and that the session has not
           met, on each side of the sandbox; also after the same call was refused
  allowed: a new name; an entry that an earlier call of the session or of its
           subagent names, builds in a loop, or got printed with its path; a
           scratchpad; a read; a mention in quotes or a heredoc; another tool, no
           transcript, broken stdin, the marker

The two incident calls are shortened from the transcripts of 2026-12-23.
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
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-tmpdir-guard"
SESSION = "35de252b-4cd7-4167-9d12-471ae5d309f1"
CALL = "toolu_now"


def use(call: str, command: str) -> dict[str, object]:
    block = {
        "type": "tool_use",
        "id": call,
        "name": "Bash",
        "input": {"command": command},
    }
    return {"type": "assistant", "message": {"content": [block]}}


def result(call: str, text: str, *, error: bool = False) -> dict[str, object]:
    block = {
        "type": "tool_result",
        "tool_use_id": call,
        "content": text,
        "is_error": error,
    }
    return {"type": "user", "message": {"content": [block]}}


class TmpdirGuardTest(unittest.TestCase):
    def setUp(self) -> None:
        jq = shutil.which("jq")
        if jq is None:  # pragma: no cover - the devShell provides it
            raise unittest.SkipTest("jq not on PATH")
        self.path = os.pathsep.join([str(Path(jq).parent), "/usr/bin", "/bin"])
        # /tmp may be a link to /private/tmp; the guard writes paths without it.
        self.home = Path(tempfile.mkdtemp(prefix="tmpdir-guard."))
        self.addCleanup(shutil.rmtree, self.home)
        # $TMPDIR inside the sandbox and outside it.
        self.inside = self.home / "in" / f"claude-{os.getuid()}"
        self.outside = self.home / "out"
        for d in (self.inside, self.outside, self.home / "projects" / "-w-repo"):
            d.mkdir(parents=True)
        self.transcript = self.home / "projects" / "-w-repo" / f"{SESSION}.jsonl"
        self.write_transcript()

    def write_transcript(
        self, *lines: dict[str, object], to: Path | None = None
    ) -> None:
        target = to or self.transcript
        target.parent.mkdir(parents=True, exist_ok=True)
        # Without blanks, as Claude Code writes it.
        target.write_text(
            "".join(json.dumps(line, separators=(",", ":")) + "\n" for line in lines)
        )

    def run_guard(
        self, stdin: str, *, script: Path = SCRIPT
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [shutil.which("bash") or "/bin/bash", str(script)],
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
            env={
                "PATH": self.path,
                "TMPDIR": f"{self.outside}/",
                "CLAUDE_CODE_TMPDIR": str(self.home / "in"),
            },
        )

    def call(
        self, command: str, *, unsandboxed: bool = False, tool: str = "Bash"
    ) -> str:
        tool_input: dict[str, object] = {"command": command}
        if unsandboxed:
            tool_input["dangerouslyDisableSandbox"] = True
        return json.dumps(
            {
                "tool_name": tool,
                "tool_use_id": CALL,
                "transcript_path": str(self.transcript),
                "tool_input": tool_input,
            }
        )

    def shown(self, entry: Path) -> str:
        path = str(entry)
        return (
            path.removeprefix("/private") if path.startswith("/private/tmp/") else path
        )

    def assert_denied(
        self, command: str, *entries: Path, unsandboxed: bool = False
    ) -> None:
        p = self.run_guard(self.call(command, unsandboxed=unsandboxed))
        self.assertEqual((p.returncode, p.stderr), (0, ""), command)
        self.assertNotEqual(p.stdout, "", f"not denied: {command}")
        out = json.loads(p.stdout)["hookSpecificOutput"]
        self.assertEqual(
            (out["hookEventName"], out["permissionDecision"]), ("PreToolUse", "deny")
        )
        named = [
            line[2:]
            for line in out["permissionDecisionReason"].split("\n")
            if line[:2] == "  "
        ]
        self.assertEqual(named, [self.shown(e) for e in entries], command)

    def assert_allowed(self, command: str, *, unsandboxed: bool = False) -> None:
        p = self.run_guard(self.call(command, unsandboxed=unsandboxed))
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""), command)

    def others(self, *names: str, at: Path | None = None) -> list[Path]:
        """Entries that another session made."""
        made = [(at or self.inside) / name for name in names]
        for entry in made:
            entry.write_text("theirs")
        return made

    # --- denied: the two incidents of 2026-12-23 ---

    def test_deny_the_extraction_over_the_quern_copy_of_t_rdph(self) -> None:
        base = self.inside / "base"
        base.mkdir()
        self.assert_denied(
            "mkdir -p $TMPDIR/base && git archive origin/main | tar -x -C $TMPDIR/base "
            "&& git -C /w/facet show origin/main:docs/glossary.md "
            "> $TMPDIR/facet-glossary.md; "
            "wc -l $TMPDIR/facet-glossary.md",
            base,
        )

    def test_deny_the_overwrites_of_t_sx2m(self) -> None:
        old, log = self.others("old", "lint.log")
        self.assert_denied(
            "export GOCACHE=$TMPDIR/gocache GOFLAGS=-buildvcs=false\n"
            "W=$PWD; O=$TMPDIR/old; rm -rf $O; mkdir -p $O && "
            "git archive origin/main | tar x -C $O\n"
            "python3 - \"$O\" <<'E'\nopen(o+'/x','w').write(old)\nE\n"
            "( command -v golangci-lint; nix eval --raw nixpkgs#x 2>&1 | tail -1 ) "
            "> $TMPDIR/lint.log 2>&1 &\n"
            "wait; cat $TMPDIR/lint.log",
            old,
            log,
        )

    # --- denied: the forms of a write ---

    def test_deny_every_way_to_write_over_or_remove(self) -> None:
        (entry,) = self.others("x")
        for command in (
            "make > $TMPDIR/x",
            "make >> ${TMPDIR}/x 2>&1",
            'make &> "$TMPDIR/x"',
            "make 2>$TMPDIR/x",
            "cat > $TMPDIR/x <<'EOF'\nbody\nEOF",
            "make 2>&1 | tee -a $TMPDIR/x | tail -3",
            "cd $TMPDIR && make > x",
            "(cd $TMPDIR/x && unzip /w/a.zip)",
            "cp /w/x $TMPDIR/",
            "cp /w/x $TMPDIR",
            "mv -f /w/a $TMPDIR/x",
            "mv $TMPDIR/x /w/a",
            "if true; then rm -f /w/a $TMPDIR/x; fi",
            "D=$TMPDIR; F=$D/x; rm $F",
            "rm -rf $TMPDIR/x/deep/er",
            "go build -o $TMPDIR/x ./cmd/y",
            "timeout 5 tar xzf /w/a.tgz -C $TMPDIR/x",
            "unzip -q /w/a.zip -d $TMPDIR/x",
            "rsync -a /w/src/ $TMPDIR/x/",
            f"rm {self.inside}/x",
            f"rm {self.inside}//./x",
        ):
            with self.subTest(command=command):
                self.assert_denied(command, entry)

    def test_deny_a_glob_that_reaches_an_entry(self) -> None:
        self.others("m1", "m2")
        self.assert_denied("rm -rf $TMPDIR/m*", self.inside / "m*")
        self.assert_allowed("rm -rf $TMPDIR/n*")
        self.write_transcript(use("a", "make > $TMPDIR/m1"), result("a", ""))
        self.assert_allowed("rm -rf $TMPDIR/m*")
        self.assert_denied("rm -rf $TMPDIR/*", self.inside / "*")

    def test_the_two_sides_of_the_sandbox_are_two_directories(self) -> None:
        (entry,) = self.others("x", at=self.outside)
        self.assert_allowed("make > $TMPDIR/x")
        self.assert_denied("make > $TMPDIR/x", entry, unsandboxed=True)

    # --- the session's own files ---

    def test_allow_a_new_name(self) -> None:
        self.assert_allowed(
            "rm -rf $TMPDIR/old; mkdir $TMPDIR/old && make > $TMPDIR/old/log"
        )

    def test_allow_what_an_earlier_call_names(self) -> None:
        self.others("x")
        for command in (
            "make > $TMPDIR/x",
            "D=$TMPDIR\nmake | tee $D/x",
            'cat "$TMPDIR/x"',
        ):
            with self.subTest(command=command):
                self.write_transcript(
                    use("a", command), result("a", "Exit code 1\nno", error=True)
                )
                self.assert_allowed("rm $TMPDIR/x")

    def test_a_longer_name_is_another_file(self) -> None:
        (entry,) = self.others("old")
        self.write_transcript(
            use("a", "make > $TMPDIR/old.log; cat $TMPDIR/old-2"), result("a", "")
        )
        self.assert_denied("rm $TMPDIR/old", entry)

    def test_allow_a_path_that_an_earlier_result_printed(self) -> None:
        self.others("tmp.Xa1b2C")
        self.write_transcript(
            use("a", "mktemp -d $TMPDIR/tmp.XXXXXX"),
            result("a", f"{self.inside}/tmp.Xa1b2C\n"),
        )
        self.assert_allowed(f"make > {self.inside}/tmp.Xa1b2C/log")

    def test_a_bare_name_in_a_result_is_no_path(self) -> None:
        (entry,) = self.others("old")
        self.write_transcript(
            use("a", "ls $TMPDIR; git ls-files"), result("a", "old\nsrc/old\n")
        )
        self.assert_denied("rm $TMPDIR/old", entry)

    def test_allow_a_name_that_an_earlier_loop_built(self) -> None:
        self.others("run-1", "other")
        self.write_transcript(
            use("a", "for i in 1 2; do make > $TMPDIR/run-$i; done"), result("a", "")
        )
        self.assert_allowed("rm $TMPDIR/run-1")
        self.assert_denied("rm $TMPDIR/other", self.inside / "other")

    def test_allow_what_a_subagent_or_an_earlier_directory_names(self) -> None:
        self.others("x")
        line = use("a", "make > $TMPDIR/x")
        for place in (
            f"{SESSION}/subagents/agent-1.jsonl",
            f"{SESSION}/subagents/workflows/w/agent-2.jsonl",
        ):
            other = self.home / "projects" / "-w-repo-worktree" / place
            with self.subTest(place=place):
                self.write_transcript(line, to=other)
                self.assert_allowed("rm $TMPDIR/x")
                other.unlink()

    def test_deny_what_only_a_refused_call_or_this_call_names(self) -> None:
        (entry,) = self.others("x")
        command = "make > $TMPDIR/x"
        for refusal in (
            f"PreToolUse:Bash hook error: 何も実行していません。\n  {self.inside}/x\n",
            "Permission for this command was denied by the user.",
        ):
            with self.subTest(refusal=refusal):
                self.write_transcript(
                    use("a", command),
                    result("a", refusal, error=True),
                    use(CALL, command),
                )
                self.assert_denied(command, entry)

    def test_another_session_is_not_this_one(self) -> None:
        (entry,) = self.others("x")
        self.write_transcript(
            use("a", "make > $TMPDIR/x"), to=self.transcript.with_name("0c27ebed.jsonl")
        )
        self.assert_denied("make > $TMPDIR/x", entry)

    # --- allowed ---

    def test_allow_what_writes_to_no_shared_entry(self) -> None:
        self.others("x")
        scratchpad = f"{self.inside}/s/262572286424/scratchpad"
        Path(scratchpad).mkdir(parents=True)
        for command in (
            "cat $TMPDIR/x",
            "grep -o /tmp/y $TMPDIR/x < $TMPDIR/x",
            "cp $TMPDIR/x /w/x",
            f"S={scratchpad}; rm -rf $S/x; make > $S/x",
            "echo 'make > $TMPDIR/x'",
            'git commit -m "write; rm $TMPDIR/x"',
            "cat <<'EOF'\nrm $TMPDIR/x\nEOF",
            "make > $OUT/x",
            "for f in a b; do rm $TMPDIR/$f; done",
            "make > /dev/null 2>&1 # $TMPDIR/x",
            "CLAUDE_ALLOW_SHARED_TMP=1 rm $TMPDIR/x",
        ):
            with self.subTest(command=command):
                self.assert_allowed(command)

    def test_allow_another_tool_and_broken_stdin(self) -> None:
        self.others("x")
        for stdin in ("", "{", "TMPDIR", self.call("rm $TMPDIR/x", tool="Write")):
            with self.subTest(stdin=stdin):
                p = self.run_guard(stdin)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))

    def test_allow_without_a_transcript(self) -> None:
        self.others("x")
        self.transcript.unlink()
        self.assert_allowed("rm $TMPDIR/x")

    def test_allow_without_the_library(self) -> None:
        self.others("x")
        alone = self.home / "bin" / "claude-tmpdir-guard"
        alone.parent.mkdir()
        shutil.copy(SCRIPT, alone)
        p = self.run_guard(self.call("rm $TMPDIR/x"), script=alone)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))


if __name__ == "__main__":
    unittest.main()
