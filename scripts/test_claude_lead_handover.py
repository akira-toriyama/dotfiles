"""Tests for claude-lead-handover.

What is pinned:
  1. the handover: the task with its label, lane and repo, on origin before the
     new tab opens; the exact command of the next lead; the old pane closed only
     after the next lead is `working`, and closed last
  2. one handover, one task: another open one refuses, and a second run of the
     session that wrote it uses it again
  3. --no-start publishes the task and asks nothing of Rex or tmux
  4. a refusal writes nothing, starts no tab and closes nothing: a file without
     the sections of the lead, a teammate that is left, a count of teammates that
     nobody can tell, a caller that is not a lead in Rex
  5. a failure after the first write leaves the old pane open. Once the new tab is
     open, the error names it
  6. the arguments

PATH holds jq, stubs of furrow, rex and tmux, and the system directories. Each stub
logs its calls. The rex stub answers `process` and `program_status` from files; the
tmux stub answers from STUB_TMUX_*. The furrow stub keeps its board in the files
that furrow keeps it in, in a git clone with a bare origin. Its answers are
shortened from those of v11.0.0-28 and of the v12 branch at aaec2b41 (2026-12-28).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-lead-handover"

OLD = "block:old"
NEW = "block:new"
PID = 4242
DIR = "/Volumes/workspace/github.com/akira-toriyama"
SESSION = "10326724-6b27-43fd-87e7-e753ed7ee4de"
MINE = "t-new1"
LINE = (
    f"e-aaaa の lead を引き継いで続けて。引き継ぎ task は {MINE}。"
    f"`furrow show {MINE}` で読み、"
    f"読んだら `furrow done {MINE} --note '理解した。'` で閉じる"
)
BODY = "# x\n\n## 進み\n\n1/2\n\n## 次の一手\n\n- a\n\n## 人間の答え待ち\n\n- 無し。\n"
DOTFILES = "akira-toriyama/dotfiles"
PROJECTS = "akira-toriyama/projects"

# Each call is one line of the log, its arguments split by US. The status of the
# new pane is one line of `next` per call, and the last line stays. The old pane
# has no `program_status`, as that of a lead that reports nothing to Rex.
REX_STUB = """#!/bin/bash
printf '%s\\x1f' rex "$@" >>"$STUB/log"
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

FURROW_STUB = f"""#!{sys.executable}
import json, os, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

args = sys.argv[1:]
board = Path(os.environ["FURROW_DIR"])
with open(os.environ["STUB"] + "/log", "a", encoding="utf-8") as log:
    log.write("\\x1f".join(["furrow", *args]) + "\\x1f\\n")

def fail(kind, status):
    print(json.dumps({{"error": {{"kind": kind, "exit": status}}}}), file=sys.stderr)
    sys.exit(status)

def flag(name):
    return args[args.index(name) + 1]

def git(*command):
    subprocess.run(["git", *command], cwd=board, check=True, capture_output=True)

if args[0] == "show":
    file = board / "epics" / (args[1] + ".json")
    if not file.exists():
        fail("epic-not-found", 2)
    tasks = [json.loads(f.read_text()) for f in sorted(board.glob("tasks/*.json"))]
    epic = json.loads(file.read_text())
    epic["tasks"] = [task for task in tasks if task["epic"] == args[1]]
    print(json.dumps(epic))
elif args[0] == "add":
    count = len(list(board.glob("tasks/t-new*.json"))) + 1
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    task = {{"id": f"t-new{{count}}", "title": args[1], "lane": flag("--lane")}}
    task |= {{"labels": [flag("-l")], "repos": [flag("-r")], "epic": flag("-e")}}
    task |= {{"created": now}}
    (board / "tasks" / (task["id"] + ".json")).write_text(json.dumps(task))
    body = Path(flag("--body-file")).read_text(encoding="utf-8")
    (board / "bodies" / (task["id"] + ".md")).write_text(body, encoding="utf-8")
    print(json.dumps(task, indent=2))
elif args[0] == "edit":
    body = Path(flag("--body-file")).read_text(encoding="utf-8")
    (board / "bodies" / (args[1] + ".md")).write_text(body, encoding="utf-8")
    print("edited " + args[1])
elif args[0] == "sync":
    print("sync: committed=true pulled=true pushed=true conflict=false")
    if "STUB_SYNC_FAILS" in os.environ:
        fail("sync-push-rejected", 3)
    if "STUB_SYNC_IDLE" not in os.environ:
        git("add", "-A")
        git("commit", "-q", "--allow-empty", "-m", "board")
        git("push", "-q")
"""

GIT_ENV = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
}


def utc(when: datetime, ms: bool = False) -> str:
    """As the board writes a time, or with `ms`, as a transcript does."""
    if ms:
        return when.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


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
    bindir: Path

    @classmethod
    def setUpClass(cls) -> None:
        # Once for all tests of a class: macOS checks each new executable when it
        # first runs.
        jq = shutil.which("jq")
        if jq is None:  # pragma: no cover - the devShell supplies it
            raise unittest.SkipTest("jq not on PATH")
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.bindir = Path(tmp.name)
        (cls.bindir / "jq").symlink_to(jq)
        stubs = {"rex": REX_STUB, "tmux": TMUX_STUB, "furrow": FURROW_STUB}
        for name, text in stubs.items():
            stub = cls.bindir / name
            stub.write_text(text, encoding="utf-8")
            stub.chmod(0o755)

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.stub = self.root / "stub"
        self.stub.mkdir()
        self.own(front("claude"))
        self.next(status(record("working")))
        self.created({"block_ids": [NEW], "window_id": "window:new"})

        began = datetime.now(UTC) - timedelta(hours=1)
        transcript = self.root / ".claude" / "projects" / "-x" / f"{SESSION}.jsonl"
        transcript.parent.mkdir(parents=True)
        records = [{"type": "mode"}, {"type": "user", "timestamp": utc(began, ms=True)}]
        transcript.write_text("\n".join(map(json.dumps, records)), encoding="utf-8")
        self.file = self.root / "handover.md"
        self.file.write_text(BODY, encoding="utf-8")

        self.repo = self.root / "projects"
        self.board = self.repo / ".furrow"
        for name in ("tasks", "epics", "bodies"):
            (self.board / name).mkdir(parents=True)
        self.epic(DOTFILES)
        self.task("t-aaaa", "ready", DOTFILES)
        self.git("init", "-q", "-b", "main")
        self.git("init", "-q", "--bare", "-b", "main", str(self.root / "origin.git"))
        self.git("remote", "add", "origin", str(self.root / "origin.git"))
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "board")
        self.git("push", "-q", "-u", "origin", "main")

    def epic(self, *repos: str) -> None:
        shard = {"id": "e-aaaa", "repos": repos}
        path = self.board / "epics" / "e-aaaa.json"
        path.write_text(json.dumps(shard), encoding="utf-8")

    def task(self, id: str, lane: str, *repos: str, handover: float = 0) -> None:
        age = timedelta(hours=handover)
        shard = {
            "id": id,
            "lane": lane,
            "epic": "e-aaaa",
            "repos": repos,
            "labels": ["lead-handover"] if handover else ["bug"],
            "created": utc(datetime.now(UTC) - age),
        }
        path = self.board / "tasks" / f"{id}.json"
        path.write_text(json.dumps(shard), encoding="utf-8")

    def git(self, *args: str) -> str:
        p = subprocess.run(
            ["git", *args],
            cwd=self.repo,
            capture_output=True,
            encoding="utf-8",
            check=True,
            env={**os.environ, **GIT_ENV},
        )
        return p.stdout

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
            "HOME": str(self.root),
            "CLAUDE_CONFIG_DIR": None,
            "CLAUDE_CODE_SESSION_ID": SESSION,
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

    def hand_over(
        self, *args: str, env: dict[str, str | None] | None = None
    ) -> subprocess.CompletedProcess[str]:
        return self.run_tool("e-aaaa", "--body-file", str(self.file), *args, env=env)

    def calls(self, program: str = "") -> list[list[str]]:
        log = self.stub / "log"
        if not log.exists():
            return []
        lines = log.read_text(encoding="utf-8").splitlines()
        calls = [line.split("\x1f")[:-1] for line in lines]
        return [call for call in calls if program in ("", call[0])]

    def verbs(self) -> list[str]:
        return [" ".join(call[:2]) for call in self.calls()]

    def handovers(self) -> list[dict[str, Any]]:
        """The handover tasks on origin."""
        self.git("fetch", "-q")
        found = []
        for name in self.git("ls-tree", "--name-only", "-r", "@{u}").splitlines():
            if name.startswith(".furrow/tasks/"):
                task = json.loads(self.git("show", f"@{{u}}:{name}"))
                if "lead-handover" in task["labels"]:
                    found.append(task)
        return found

    def assert_refused(
        self, p: subprocess.CompletedProcess[str], *words: str, code: int = 1
    ) -> None:
        """Nothing was written, started or closed."""
        self.assertEqual(p.returncode, code, p.stderr)
        self.assertEqual(p.stdout, "")
        for word in words:
            self.assertIn(word, p.stderr)
        self.assertLessEqual(set(self.verbs()), {"furrow show", "rex block"})
        self.assertNotIn(["rex", "block", "close", OLD], self.calls())

    def assert_kept(self, p: subprocess.CompletedProcess[str], *words: str) -> None:
        """The new tab was asked for, and the old pane is still open."""
        self.assertEqual(p.returncode, 1, p.stderr)
        for word in words:
            self.assertIn(word, p.stderr)
        self.assertIn("rex run", self.verbs())
        self.assertNotIn(["rex", "block", "close", OLD], self.calls())


class Handover(Fixture):
    def test_the_task_then_the_next_lead_then_the_old_pane(self) -> None:
        p = self.hand_over()
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
        calls = self.calls()
        title = calls[2].pop(2)
        self.assertRegex(
            title, r"\Ae-aaaa の lead の引き継ぎ（\d{4}-\d\d-\d\d \d\d:\d\d）\Z"
        )
        where = ["-e", "e-aaaa", "-r", DOTFILES, "-l", "lead-handover"]
        body = ["--body-file", str(self.file)]
        claude = ["claude", "--remote-control", "--model", "opus", LINE]
        self.assertEqual(
            calls,
            [
                ["furrow", "show", "e-aaaa", "--json"],
                ["rex", "block", "call", "-b", OLD, "process"],
                ["furrow", "add", *where, "--lane", "ready", *body, "--json"],
                ["furrow", "sync", "--include-body", MINE],
                ["rex", "run", "-s", OLD, "-c", DIR, "--json", "--", *claude],
                ["rex", "block", "call", "-b", NEW, "program_status"],
                ["rex", "block", "close", OLD],
            ],
        )
        self.assertEqual([task["id"] for task in self.handovers()], [MINE])
        self.assertEqual(self.git("show", f"@{{u}}:.furrow/bodies/{MINE}.md"), BODY)

    def test_the_note_follows_the_line_in_the_same_argument(self) -> None:
        note = "先に t-bbbb を。 'quoted' $HOME"
        for args in ((note,), ("--", note)):
            with self.subTest(args):
                p = self.hand_over(*args)
                self.assertEqual(p.returncode, 0, p.stderr)
                line = self.calls("rex")[-3][-1]
                self.assertTrue(line.endswith(f" で閉じる。{note}"), line)
                self.git("rm", "-q", "-f", f".furrow/tasks/{MINE}.json")

    def test_an_empty_note_is_no_note(self) -> None:
        self.assertEqual(self.hand_over("").returncode, 0)
        self.assertEqual(self.calls("rex")[1][-1], LINE)

    def test_the_repo_is_one_that_an_open_task_is_in(self) -> None:
        """The epic names projects, and only what is finished is in it."""
        self.epic(PROJECTS, DOTFILES)
        for id, lane in (("t-bbbb", "done"), ("t-cccc", "bin"), ("t-dddd", "icebox")):
            self.task(id, lane, PROJECTS)
        self.assertEqual(self.hand_over("--no-start").returncode, 0)
        self.assertEqual(self.handovers()[0]["repos"], [DOTFILES])

    def test_on_a_tie_the_repo_is_not_projects(self) -> None:
        self.task("t-aaaa", "ready", DOTFILES, PROJECTS)
        self.assertEqual(self.hand_over("--no-start").returncode, 0)
        self.assertEqual(self.handovers()[0]["repos"], [DOTFILES])

    def test_without_an_open_task_the_repo_is_the_epics(self) -> None:
        self.task("t-aaaa", "done", DOTFILES)
        self.epic(PROJECTS)
        self.assertEqual(self.hand_over("--no-start").returncode, 0)
        self.assertEqual(self.handovers()[0]["repos"], [PROJECTS])

    def test_waits_through_every_state_that_is_not_working(self) -> None:
        teammate = record("working", id="t1")
        self.next(
            "gone\n",
            status(),
            status(record("blocked"), teammate),
            status(teammate),
            status(record("working")),
        )
        p = self.hand_over()
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        asked = ["rex", "block", "call", "-b", NEW, "program_status"]
        self.assertEqual(
            self.calls("rex")[2:], [asked] * 5 + [["rex", "block", "close", OLD]]
        )

    def test_a_stale_socket_and_no_socket_both_mean_no_teammate(self) -> None:
        for error in (
            "no server running on /private/tmp/tmux-501/x",
            "error connecting to /private/tmp/tmux-501/x (No such file or directory)",
        ):
            with self.subTest(error):
                p = self.hand_over(env={"STUB_TMUX_ERROR": error})
                self.assertEqual(p.returncode, 0, p.stderr)


class OneTask(Fixture):
    def test_the_open_handover_of_an_earlier_lead_refuses(self) -> None:
        self.task("t-old1", "ready", DOTFILES, handover=2)
        p = self.hand_over()
        read = "`furrow show t-old1`"
        close = "`furrow done t-old1 --note '理解した。'`"
        self.assert_refused(p, "another handover of e-aaaa is still open", read, close)

    def test_a_finished_handover_does_not(self) -> None:
        for lane in ("done", "bin"):
            with self.subTest(lane):
                self.task("t-old1", lane, DOTFILES, handover=2)
                self.assertEqual(self.hand_over("--no-start").returncode, 0)

    def test_after_a_failed_sync_the_same_command_uses_the_same_task(self) -> None:
        p = self.hand_over(env={"STUB_SYNC_FAILS": "1"})
        self.assertEqual((p.returncode, p.stdout), (1, ""))
        self.assertIn("sync-push-rejected", p.stderr)
        self.assertIn(f"the handover {MINE} is not on origin", p.stderr)
        self.assertNotIn("rex run", self.verbs())
        self.assertEqual(self.handovers(), [])
        p = self.hand_over()
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertEqual([task["id"] for task in self.handovers()], [MINE])
        self.assertEqual(self.verbs().count("furrow add"), 1)
        self.assertEqual(self.calls()[-3][-1], LINE)

    def test_a_second_run_replaces_the_text(self) -> None:
        self.assertEqual(self.hand_over("--no-start").returncode, 0)
        self.file.write_text(BODY + "- more\n", encoding="utf-8")
        self.assertEqual(self.hand_over().returncode, 0)
        published = self.git("show", f"@{{u}}:.furrow/bodies/{MINE}.md")
        self.assertEqual(published, BODY + "- more\n")
        self.assertEqual(self.verbs().count("furrow add"), 1)

    def test_two_open_ones_of_this_session_refuse(self) -> None:
        self.task("t-old1", "ready", DOTFILES, handover=0.5)
        self.task("t-old2", "ready", DOTFILES, handover=0.4)
        self.assert_refused(self.hand_over(), "still open: t-old2")

    def test_whose_the_open_one_is_cannot_be_told(self) -> None:
        self.task("t-old1", "ready", DOTFILES, handover=0.5)
        for session in (None, "0" * 8):
            with self.subTest(session):
                p = self.hand_over(env={"CLAUDE_CODE_SESSION_ID": session})
                words = "whether this session wrote the open handover t-old1"
                self.assert_refused(p, words)
                self.assertEqual(p.stderr.count("\n"), 1)


class NoStart(Fixture):
    def test_it_publishes_and_a_later_run_starts_the_next_lead(self) -> None:
        env: dict[str, str | None] = {"REX_BLOCK": None, "STUB_TMUX_PANES": "%%0\n"}
        p = self.hand_over("--no-start", env=env)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertIn(f"{MINE} is on origin", p.stdout)
        self.assertIn("`claude-lead-handover e-aaaa`", p.stdout)
        self.assertEqual(self.verbs(), ["furrow show", "furrow add", "furrow sync"])
        self.assertFalse((self.stub / "tmux").exists())
        self.assertEqual([task["id"] for task in self.handovers()], [MINE])

        p = self.run_tool("e-aaaa")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
        self.assertEqual(self.verbs().count("furrow add"), 1)
        self.assertNotIn("furrow edit", self.verbs())
        self.assertEqual(self.calls("rex")[1][-1], LINE)
        self.assertEqual(self.calls()[-1], ["rex", "block", "close", OLD])


class RefusesBeforeTheFirstWrite(Fixture):
    def test_a_teammate_is_left(self) -> None:
        p = self.hand_over(env={"STUB_TMUX_PANES": "%%0\n%%3\n"})
        self.assert_refused(p, "still have a pane: 2", "TaskStop")
        asked = (self.stub / "tmux").read_text(encoding="utf-8")
        self.assertIn(f"-L claude-swarm-{PID} list-panes -a", asked)

    def test_the_number_of_teammates_is_unknown(self) -> None:
        error = "error connecting to /private/tmp/x (Operation not permitted)"
        p = self.hand_over(env={"STUB_TMUX_ERROR": error})
        self.assert_refused(p, "cannot tell whether a teammate is left", error)

    def test_no_such_epic(self) -> None:
        p = self.run_tool("e-zzzz", "--body-file", str(self.file))
        self.assert_refused(p, "epic-not-found", "cannot read e-zzzz")

    def test_no_handover(self) -> None:
        for args in ((), ("--no-start",)):
            with self.subTest(args):
                p = self.run_tool("e-aaaa", *args)
                words = ("has written no handover", "`claude-lead-brief e-aaaa`")
                self.assert_refused(p, *words, "--body-file")

    def test_a_file_without_a_section_that_the_next_lead_needs(self) -> None:
        for heading in ("## 次の一手", "## 人間の答え待ち"):
            with self.subTest(heading):
                text = BODY.replace(heading, f"### {heading}")
                self.file.write_text(text, encoding="utf-8")
                self.assert_refused(self.hand_over(), f'no "{heading}" section')
        self.file.unlink()
        self.assert_refused(self.hand_over(), "no file ")

    def test_not_in_rex_as_for_a_teammate(self) -> None:
        p = self.hand_over(env={"REX_BLOCK": None})
        self.assert_refused(p, "REX_BLOCK is not set")
        self.assertEqual(self.calls("rex"), [])

    def test_rex_does_not_answer(self) -> None:
        (self.stub / "own").unlink()
        p = self.hand_over()
        self.assert_refused(p, "operation not permitted", "outside the sandbox")

    def test_the_program_in_front_is_not_claude_code(self) -> None:
        for answer, name in (
            (front("zsh"), "zsh"),
            ('{"child": null, "foreground": null}\n', "none"),
            ("not json\n", "unknown"),
        ):
            with self.subTest(name):
                self.own(answer)
                p = self.hand_over()
                self.assert_refused(p, "is not Claude Code", f"names it: {name})")


class KeepsTheOldPane(Fixture):
    def test_the_sync_published_nothing(self) -> None:
        p = self.hand_over(env={"STUB_SYNC_IDLE": "1"})
        self.assertEqual(p.returncode, 1)
        self.assertIn(f"{MINE} is not on origin as it stands here", p.stderr)
        self.assertNotIn("rex run", self.verbs())

    def test_the_next_lead_does_not_start_working(self) -> None:
        for line in (status(), status(record("blocked")), "gone\n", "not json\n"):
            with self.subTest(line):
                self.next(line)
                env: dict[str, str | None] = {"CLAUDE_LEAD_HANDOVER_WAIT": "1"}
                p = self.hand_over(env=env)
                self.assert_kept(
                    p,
                    "within 1 seconds",
                    f"`rex capture -b {NEW} --trim`",
                    f"`rex block close {OLD}`",
                    f"`rex block close {NEW}`",
                )

    def test_rex_opens_no_tab(self) -> None:
        p = self.hand_over(env={"STUB_RUN_FAILS": "1"})
        self.assert_kept(p, "did not confirm the new tab")

    def test_rex_names_no_pane(self) -> None:
        self.created({"block_ids": []})
        self.assert_kept(self.hand_over(), "did not confirm the new tab")

    def test_the_old_pane_does_not_close(self) -> None:
        p = self.hand_over(env={"STUB_CLOSE_FAILS": "1"})
        self.assertEqual(p.returncode, 1)
        self.assertIn(f"works in the new tab, pane {NEW}", p.stderr)
        self.assertIn("Close it by hand", p.stderr)


class Arguments(Fixture):
    def test_a_wrong_call_is_a_usage_error(self) -> None:
        for args, why in (
            ((), "is not an epic id"),
            (("",), "is not an epic id"),
            (("t-aaaa",), '"t-aaaa"'),
            (("e-aaaa.md",), '"e-aaaa.md"'),
            (("../e-aaaa",), '"../e-aaaa"'),
            (("--dry-run", "e-aaaa"), "unknown flag: --dry-run"),
            (("e-aaaa", "a note", "in two arguments"), "more than one <note>"),
            (("e-aaaa", "--body-file"), "--body-file needs a file"),
            (("e-aaaa", "--no-start", "a note"), "--no-start starts none"),
        ):
            with self.subTest(args):
                p = self.run_tool(*args)
                usage = "usage: claude-lead-handover"
                self.assert_refused(p, why, usage, code=2)
                self.assertEqual(self.calls(), [])

    def test_help(self) -> None:
        for args in (("--help",), ("e-aaaa", "-h")):
            with self.subTest(args):
                p = self.run_tool(*args)
                self.assertEqual((p.returncode, p.stderr), (0, ""))
                self.assertIn(
                    "usage: claude-lead-handover <epic> --body-file", p.stdout
                )
                self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()
