"""Fixture tests for claude-tell-pending (SessionStart hook).

What is pinned:
  1. the lines: one for each task with the label `lead-handover` that is not
     finished, with its epic and the commands that read it and close it
  2. who gets them: a lead in the checkouts; not a pane teammate, a headless
     session, a subagent or a session elsewhere. By hand nobody is asked
  3. fail-open: no jq, no ps, no board, invalid stdin → no output, exit 0; a task
     whose file is not JSON is left out alone

PATH holds jq, a stub of ps and the system directories. The stub prints STUB_PS
only when it is asked for the parent of the hook, which is this process.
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
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-tell-pending"

PS_STUB = f"""#!/bin/bash
[ -n "${{STUB_PS:-}}" ] && [ "$*" = "-o args= -p {os.getpid()}" ] || exit 1
printf '%s\\n' "$STUB_PS"
"""
LEAD = "/opt/claude --remote-control --model opus"
TEAMMATE = "/opt/claude --agent-id t-aaaa-impl@session-1 --agent-name t-aaaa-impl"


class Hook(unittest.TestCase):
    def setUp(self) -> None:
        jq = shutil.which("jq")
        if jq is None:  # pragma: no cover - the devShell supplies it
            raise unittest.SkipTest("jq not on PATH")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.bindir = self.tmp / "bin"
        self.bindir.mkdir()
        (self.bindir / "jq").symlink_to(jq)
        ps = self.bindir / "ps"
        ps.write_text(PS_STUB, encoding="utf-8")
        ps.chmod(0o755)
        self.root = self.tmp / "work"
        self.board = self.root / "projects" / ".furrow"
        (self.board / "epics").mkdir(parents=True)
        (self.board / "tasks").mkdir()

    def shard(self, kind: str, id: str, **fields: Any) -> None:
        text = json.dumps({"id": id, **fields}, indent=2, ensure_ascii=False)
        (self.board / kind / f"{id}.json").write_text(text, encoding="utf-8")

    def handover(self, id: str, epic: str, lane: str = "ready", **fields: Any) -> None:
        self.shard("epics", epic, title=f"the title of {epic}")
        fields = {"labels": ["lead-handover"], "title": "a title", **fields}
        self.shard("tasks", id, epic=epic, lane=lane, **fields)

    def run_hook(
        self,
        *,
        stdin: str | None = None,
        parent: str = LEAD,
        path: str | None = None,
        **payload: Any,
    ) -> subprocess.CompletedProcess[str]:
        fields = {"source": "startup", "cwd": str(self.root / "quern"), **payload}
        return subprocess.run(
            ["/bin/bash", str(SCRIPT), "--session-start"],
            input=json.dumps(fields) if stdin is None else stdin,
            capture_output=True,
            encoding="utf-8",
            check=False,
            env={
                "PATH": path or os.pathsep.join([str(self.bindir), "/usr/bin", "/bin"]),
                "HOME": str(self.tmp),
                "CLAUDE_TELL_PENDING_ROOT": str(self.root),
                "STUB_PS": parent,
            },
        )

    def shown(self, p: subprocess.CompletedProcess[str]) -> str:
        """What follows the introduction, which ends at the first empty line."""
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        return p.stdout.partition("\n\n")[2].rstrip("\n")

    def assertSilent(self, p: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))


def line(task: str, epic: str, title: str = "") -> str:
    return (
        f"- {epic}{title and ' ' + title}: `furrow show {task}`"
        f" → `furrow done {task} --note '理解した。'`"
    )


ONE = line("t-aaaa", "e-aaaa", "the title of e-aaaa")


class Lines(Hook):
    def test_one_for_each_open_handover(self) -> None:
        self.handover("t-aaaa", "e-aaaa")
        self.handover("t-bbbb", "e-bbbb", "in-progress", labels=["x", "lead-handover"])
        two = line("t-bbbb", "e-bbbb", "the title of e-bbbb")
        self.assertEqual(self.shown(self.run_hook()), f"{ONE}\n{two}")

    def test_a_finished_handover_and_another_task_are_left_out(self) -> None:
        for n, lane in enumerate(("done", "icebox", "bin")):
            self.handover(f"t-aaa{n}", "e-aaaa", lane)
        self.handover("t-bbbb", "e-aaaa", labels=["bug"], title='"lead-handover"')
        self.assertSilent(self.run_hook())


class Audience(Hook):
    def setUp(self) -> None:
        super().setUp()
        self.handover("t-aaaa", "e-aaaa")

    def test_a_lead_gets_them_however_the_session_started(self) -> None:
        for source in ("startup", "resume", "clear", "compact"):
            with self.subTest(source=source):
                self.assertIn(ONE, self.run_hook(source=source).stdout)

    def test_the_checkouts_are_the_root_and_what_is_below_it(self) -> None:
        for cwd in (f"{self.root}", f"{self.root}/projects"):
            with self.subTest(cwd=cwd):
                self.assertIn(ONE, self.run_hook(cwd=cwd).stdout)
        for cwd in (f"{self.tmp}", f"{self.root}-other", ""):
            with self.subTest(cwd=cwd):
                self.assertSilent(self.run_hook(cwd=cwd))

    def test_a_pane_teammate_and_a_headless_session_are_silent(self) -> None:
        for parent in (TEAMMATE, "claude -p", "claude -p hi", "claude --print hi"):
            with self.subTest(parent=parent):
                self.assertSilent(self.run_hook(parent=parent))

    def test_a_subagent_is_silent(self) -> None:
        self.assertSilent(self.run_hook(agent_id="a-1"))

    def test_by_hand_it_asks_neither_the_input_nor_the_parent(self) -> None:
        p = subprocess.run(
            ["/bin/bash", str(SCRIPT)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            check=False,
            cwd="/",
            env={
                "PATH": os.pathsep.join([str(self.bindir), "/usr/bin", "/bin"]),
                "CLAUDE_TELL_PENDING_ROOT": str(self.root),
            },
        )
        self.assertEqual(self.shown(p), ONE)


class Checkout(Hook):
    def test_the_output_names_the_last_commit_of_the_board(self) -> None:
        self.handover("t-aaaa", "e-aaaa")
        self.assertIn("最後の commit は 不明", self.run_hook().stdout)
        when = "2026-12-27T17:01:00+0900"
        for args in (("init", "-q"), ("commit", "-q", "--allow-empty", "-m", "x")):
            subprocess.run(
                ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                cwd=self.root / "projects",
                check=True,
                env={
                    "PATH": os.environ["PATH"],
                    "HOME": str(self.tmp),
                    "GIT_AUTHOR_DATE": when,
                    "GIT_COMMITTER_DATE": when,
                },
            )
        self.assertIn("最後の commit は 2026-12-27 17:01", self.run_hook().stdout)


class FailOpen(Hook):
    def setUp(self) -> None:
        super().setUp()
        self.handover("t-aaaa", "e-aaaa")

    def test_no_jq_is_silent(self) -> None:
        empty = self.tmp / "nobin"
        empty.mkdir()
        self.assertSilent(self.run_hook(path=str(empty)))

    def test_no_ps_is_silent(self) -> None:
        self.assertSilent(self.run_hook(parent=""))

    def test_no_board_is_silent(self) -> None:
        shutil.rmtree(self.board)
        self.assertSilent(self.run_hook())

    def test_empty_or_invalid_stdin_is_silent(self) -> None:
        for stdin in ("", "not json", '{"cwd": "', "[]", "3", "{}", '{"cwd": 3}'):
            with self.subTest(stdin=stdin):
                self.assertSilent(self.run_hook(stdin=stdin))

    def test_a_file_that_cannot_be_read_leaves_the_others(self) -> None:
        """A shard holds conflict markers while a sync is in conflict."""
        self.handover("t-bbbb", "e-bbbb")
        broken = '<<<<<<< x\n"lead-handover"\n'
        for file in ("tasks/t-aaaa.json", "epics/e-bbbb.json"):
            (self.board / file).write_text(broken, encoding="utf-8")
        self.assertEqual(self.shown(self.run_hook()), line("t-bbbb", "e-bbbb"))


if __name__ == "__main__":
    unittest.main()
