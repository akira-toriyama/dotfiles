"""Tests for claude-lead-handover.

What is pinned:
  1. the handover: the exact command of the next lead, the old pane closed only
     after the next lead is `working`, and closed last
  2. a refusal starts no tab and closes nothing: a handover that is not on
     origin, a teammate that is left, a count of teammates that nobody can tell,
     a caller that is not a lead in Rex
  3. once the new tab is open, a failure leaves the old pane open and names the
     new one
  4. the arguments

PATH holds jq, stubs of rex and tmux, and the system directories. The rex stub
logs every call and answers `process` and `program_status` from files; the tmux
stub answers from STUB_TMUX_*. The board is a git clone with a bare origin.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-lead-handover"

OLD = "block:old"
NEW = "block:new"
PID = 4242
DIR = "/Volumes/workspace/github.com/akira-toriyama"
LINE = "e-aaaa の lead を引き継いで続けて。epic の本文の「lead の交代」から読む"
BODY = "# title\n\n## lead の交代\n\n残り: 無い\n"

# Each call is one line of the log, its arguments split by US. The status of the
# new pane is one line of `next` per call, and the last line stays. The old pane
# has no `program_status`, as that of a lead that reports nothing to Rex.
REX_STUB = """#!/bin/bash
printf '%s\\x1f' "$@" >>"$STUB/log"
echo >>"$STUB/log"
case "$1 $2" in
"run -s")
  [ -z "${STUB_RUN_FAILS:-}" ] || { echo 'Error: no server' >&2; exit 4; }
  cat "$STUB/created" ;;
"block call")
  case "$4 $5" in
  "block:old process")
    [ -f "$STUB/own" ] || { echo 'Error: operation not permitted' >&2; exit 4; }
    cat "$STUB/own" ;;
  "block:old program_status") echo '{"records":[]}' ;;
  "block:new program_status")
    status=$(head -n 1 "$STUB/next")
    [ "$(wc -l <"$STUB/next")" -le 1 ] || sed -i.bak 1d "$STUB/next"
    [ "$status" != gone ] || { echo 'Error: block not found' >&2; exit 3; }
    printf '%s\\n' "$status" ;;
  *) echo "unexpected: $*" >&2; exit 99 ;;
  esac ;;
"block close") [ -z "${STUB_CLOSE_FAILS:-}" ] || exit 1 ;;
*) echo "unexpected: $*" >&2; exit 99 ;;
esac
"""

TMUX_STUB = """#!/bin/bash
printf '%s ' "$@" >>"$STUB/tmux"
[ -z "${STUB_TMUX_PANES:-}" ] || { printf "$STUB_TMUX_PANES"; exit 0; }
echo "${STUB_TMUX_ERROR:-no server running on /private/tmp/tmux-501/$2}" >&2
exit 1
"""

GIT_ENV = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
}


def record(state: str, pid: int = PID, **extra: Any) -> dict[str, Any]:
    owner = {"pid": pid, "name": "claude"}
    return {"state": state, "app": "claude-code", "owner": owner, **extra}


def front(name: str, pid: int = PID) -> str:
    """What `process` answers: `child` is what Rex started, here a login shell."""
    child = {"pid": 7, "name": "login"}
    return json.dumps({"child": child, "foreground": {"pid": pid, "name": name}}) + "\n"


def status(*records: dict[str, Any]) -> str:
    return json.dumps({"records": list(records)}) + "\n"


class Fixture(unittest.TestCase):
    def setUp(self) -> None:
        jq = shutil.which("jq")
        if jq is None:  # pragma: no cover - the devShell supplies it
            raise unittest.SkipTest("jq not on PATH")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.bindir = self.root / "bin"
        self.bindir.mkdir()
        (self.bindir / "jq").symlink_to(jq)
        for name, text in (("rex", REX_STUB), ("tmux", TMUX_STUB)):
            stub = self.bindir / name
            stub.write_text(text, encoding="utf-8")
            stub.chmod(0o755)
        self.stub = self.root / "stub"
        self.stub.mkdir()
        self.own(front("claude"))
        self.next(status(record("working")))
        self.created({"block_ids": [NEW], "window_id": "window:new"})

        self.repo = self.root / "projects"
        self.board = self.repo / ".furrow"
        (self.board / "bodies").mkdir(parents=True)
        self.body = self.board / "bodies" / "e-aaaa.md"
        self.body.write_text(BODY, encoding="utf-8")
        self.git("init", "-q", "-b", "main")
        self.git("init", "-q", "--bare", "-b", "main", str(self.root / "origin.git"))
        self.git("remote", "add", "origin", str(self.root / "origin.git"))
        self.commit()
        self.git("push", "-q", "-u", "origin", "main")

    def git(self, *args: str) -> None:
        subprocess.run(
            ["git", *args],
            cwd=self.repo,
            capture_output=True,
            check=True,
            env={**os.environ, **GIT_ENV},
        )

    def commit(self) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "board")

    def own(self, answer: str) -> None:
        (self.stub / "own").write_text(answer, encoding="utf-8")

    def next(self, *lines: str) -> None:
        (self.stub / "next").write_text("".join(lines), encoding="utf-8")

    def created(self, answer: object) -> None:
        (self.stub / "created").write_text(json.dumps(answer), encoding="utf-8")

    def run_tool(
        self, *args: str, env: dict[str, str | None] | None = None
    ) -> subprocess.CompletedProcess[str]:
        full: dict[str, str | None] = {
            **os.environ,
            **GIT_ENV,
            "PATH": f"{self.bindir}:/usr/bin:/bin",
            "FURROW_DIR": str(self.board),
            "REX_BLOCK": OLD,
            "STUB": str(self.stub),
            **(env or {}),
        }
        return subprocess.run(
            ["/bin/bash", str(SCRIPT), *args],
            cwd=self.root,
            capture_output=True,
            encoding="utf-8",
            check=False,
            env={k: v for k, v in full.items() if v is not None},
        )

    def calls(self) -> list[list[str]]:
        log = self.stub / "log"
        if not log.exists():
            return []
        lines = log.read_text(encoding="utf-8").splitlines()
        return [line.split("\x1f")[:-1] for line in lines]

    def assert_refused(
        self, p: subprocess.CompletedProcess[str], *words: str, code: int = 1
    ) -> None:
        """Nothing was started and nothing was closed."""
        self.assertEqual(p.returncode, code, p.stderr)
        self.assertEqual(p.stdout, "")
        for word in words:
            self.assertIn(word, p.stderr)
        verbs = [call[:2] for call in self.calls()]
        self.assertNotIn(["run", "-s"], verbs)
        self.assertNotIn(["block", "close"], verbs)

    def assert_kept(self, p: subprocess.CompletedProcess[str], *words: str) -> None:
        """The new tab was asked for, and the old pane is still open."""
        self.assertEqual(p.returncode, 1, p.stderr)
        for word in words:
            self.assertIn(word, p.stderr)
        verbs = [call[:2] for call in self.calls()]
        self.assertIn(["run", "-s"], verbs)
        self.assertNotIn(["block", "close"], verbs)


class Handover(Fixture):
    def test_starts_the_next_lead_then_closes_its_own_pane(self) -> None:
        p = self.run_tool("e-aaaa")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
        claude = ["claude", "--remote-control", "--model", "opus", LINE]
        self.assertEqual(
            self.calls(),
            [
                ["block", "call", "-b", OLD, "process"],
                ["run", "-s", OLD, "-c", DIR, "--json", "--", *claude],
                ["block", "call", "-b", NEW, "program_status"],
                ["block", "close", OLD],
            ],
        )

    def test_the_note_follows_the_line_in_the_same_argument(self) -> None:
        note = "先に t-bbbb を。 'quoted' $HOME"
        p = self.run_tool("e-aaaa", note)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.calls()[1][-1], f"{LINE}。{note}")

    def test_an_empty_note_is_no_note(self) -> None:
        self.assertEqual(self.run_tool("e-aaaa", "").returncode, 0)
        self.assertEqual(self.calls()[1][-1], LINE)

    def test_waits_through_every_state_that_is_not_working(self) -> None:
        teammate = record("working", id="t1")
        self.next(
            "gone\n",
            status(),
            status(record("blocked"), teammate),
            status(teammate),
            status(record("working")),
        )
        p = self.run_tool("e-aaaa")
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        asked = ["block", "call", "-b", NEW, "program_status"]
        self.assertEqual(self.calls()[2:], [asked] * 5 + [["block", "close", OLD]])

    def test_a_stale_socket_and_no_socket_both_mean_no_teammate(self) -> None:
        for error in (
            "no server running on /private/tmp/tmux-501/x",
            "error connecting to /private/tmp/tmux-501/x (No such file or directory)",
        ):
            with self.subTest(error):
                p = self.run_tool("e-aaaa", env={"STUB_TMUX_ERROR": error})
                self.assertEqual(p.returncode, 0, p.stderr)


class RefusesBeforeTheNewTab(Fixture):
    def test_a_teammate_is_left(self) -> None:
        p = self.run_tool("e-aaaa", env={"STUB_TMUX_PANES": "%%0\n%%3\n"})
        self.assert_refused(p, "still have a pane: 2", "TaskStop")
        asked = (self.stub / "tmux").read_text(encoding="utf-8")
        self.assertIn(f"-L claude-swarm-{PID} list-panes -a", asked)

    def test_the_number_of_teammates_is_unknown(self) -> None:
        error = "error connecting to /private/tmp/x (Operation not permitted)"
        p = self.run_tool("e-aaaa", env={"STUB_TMUX_ERROR": error})
        self.assert_refused(p, "cannot tell whether a teammate is left", error)

    def test_no_such_epic(self) -> None:
        self.assert_refused(self.run_tool("e-zzzz"), "no epic e-zzzz")

    def test_the_body_holds_no_handover(self) -> None:
        text = "# title\n\n次は「lead の交代」\n\n### lead の交代\n"
        self.body.write_text(text, encoding="utf-8")
        self.commit()
        self.git("push", "-q")
        self.assert_refused(self.run_tool("e-aaaa"), 'no "## lead の交代" section')

    def test_the_handover_is_not_on_origin_until_it_is_pushed(self) -> None:
        wanted = "`furrow sync --include-body e-aaaa`"
        self.body.write_text(BODY + "- 済んだこと\n", encoding="utf-8")
        self.assert_refused(self.run_tool("e-aaaa"), "not on origin", wanted)
        self.commit()
        self.assert_refused(self.run_tool("e-aaaa"), "not on origin", wanted)
        self.git("push", "-q")
        self.assertEqual(self.run_tool("e-aaaa").returncode, 0)

    def test_the_body_of_a_new_epic_is_not_on_origin(self) -> None:
        new = self.body.with_name("e-bbbb.md")
        new.write_text(BODY, encoding="utf-8")
        self.assert_refused(self.run_tool("e-bbbb"), "not on origin")

    def test_not_in_rex_as_for_a_teammate(self) -> None:
        p = self.run_tool("e-aaaa", env={"REX_BLOCK": None})
        self.assert_refused(p, "REX_BLOCK is not set")
        self.assertEqual(self.calls(), [])

    def test_rex_does_not_answer(self) -> None:
        (self.stub / "own").unlink()
        p = self.run_tool("e-aaaa")
        self.assert_refused(p, "operation not permitted", "outside the sandbox")

    def test_the_program_in_front_is_not_claude_code(self) -> None:
        for answer, name in (
            (front("zsh"), "zsh"),
            ('{"child": null, "foreground": null}\n', "none"),
            ("not json\n", "unknown"),
        ):
            with self.subTest(name):
                self.own(answer)
                p = self.run_tool("e-aaaa")
                self.assert_refused(p, "is not Claude Code", f"names it: {name})")


class KeepsTheOldPane(Fixture):
    def test_the_next_lead_does_not_start_working(self) -> None:
        for line in (status(), status(record("blocked")), "gone\n", "not json\n"):
            with self.subTest(line):
                self.next(line)
                env: dict[str, str | None] = {"CLAUDE_LEAD_HANDOVER_WAIT": "1"}
                p = self.run_tool("e-aaaa", env=env)
                self.assert_kept(
                    p,
                    "within 1 seconds",
                    f"`rex capture -b {NEW} --trim`",
                    f"`rex block close {OLD}`",
                    f"`rex block close {NEW}`",
                )

    def test_rex_opens_no_tab(self) -> None:
        p = self.run_tool("e-aaaa", env={"STUB_RUN_FAILS": "1"})
        self.assert_kept(p, "did not confirm the new tab")

    def test_rex_names_no_pane(self) -> None:
        self.created({"block_ids": []})
        self.assert_kept(self.run_tool("e-aaaa"), "did not confirm the new tab")

    def test_the_old_pane_does_not_close(self) -> None:
        p = self.run_tool("e-aaaa", env={"STUB_CLOSE_FAILS": "1"})
        self.assertEqual(p.returncode, 1)
        self.assertIn(f"works in the new tab, pane {NEW}", p.stderr)
        self.assertIn("Close it by hand", p.stderr)


class Arguments(Fixture):
    def test_a_wrong_call_is_a_usage_error(self) -> None:
        for args in (
            (),
            ("",),
            ("t-aaaa",),
            ("e-aaaa.md",),
            ("../e-aaaa",),
            ("--dry-run", "e-aaaa"),
            ("e-aaaa", "a note", "in two arguments"),
        ):
            with self.subTest(args):
                p = self.run_tool(*args)
                self.assert_refused(p, "usage: claude-lead-handover", code=2)
                self.assertEqual(self.calls(), [])

    def test_help(self) -> None:
        for args in (("--help",), ("e-aaaa", "-h")):
            with self.subTest(args):
                p = self.run_tool(*args)
                self.assertEqual((p.returncode, p.stderr), (0, ""))
                self.assertIn("usage: claude-lead-handover <epic> [<note>]", p.stdout)
                self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()
