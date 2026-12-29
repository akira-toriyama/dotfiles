"""Tests for claude-task-check.

What is pinned:
  1. a merged task: the merge commit, the branch that holds it, and one request
     to GitHub, also when the board does not know the merge yet
  2. a task that waits for a review: the gate is named apart from the other red
     checks, whether or not the repo requires it
  3. a task that stopped: its worktree and branch are found by the process that
     holds the lock, by the name and by the body, and another task's are not
  4. the body: the text of the sections that a teammate reports or hands over in,
     the newest first when there is no room for all, a command that prints what was
     left out, and only the lines that start with `バグ:`
  5. the tasks that can start: only those with no open dep left
  6. the epic: the verdict and the next step are those of `projects epic-state`
  7. what cannot be read is `unreadable` with exit 1, never `none`, and the rest
     is still printed. A missing login of gh, no network and the Bash sandbox are
     told apart

furrow, projects, prq, gh and ps are stubs first on PATH. git is the real one, on
repositories that the tests make. The answers of prq and gh are shortened from
what they printed on 2026-12-24, and their errors are from 2026-12-27.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-task-check"

# Each stub logs its arguments, and fails when its file with the answer is missing.
# `<name>-status` is the exit status that comes with an answer.
STUB = """#!/bin/sh
echo "$*" >>"$STUB/calls-{name}"
[ -e "$STUB/{file}" ] || {{ cat "$STUB/error" >&2; exit "$(cat "$STUB/status")"; }}
cat "$STUB/{file}"
[ ! -e "$STUB/{name}-status" ] || exit "$(cat "$STUB/{name}-status")"
"""
ERROR = '{"error":{"code":"network","message":"no route to the host"}}'

HEAD = "a" * 40
MERGE = "c" * 40
PULL = "https://github.com/akira-toriyama/dotfiles/pull/545"
OPENED = "- 🚧 `dotfiles#545` opened\n"
MERGED = "- ✅ `dotfiles#545` merged → `done`\n"
GATE = "check: 'review-gate / gate'"
RED = f"{GATE} FAILING -> cifail --run 1 -R akira-toriyama/dotfiles"
SAYS = f"{GATE} says: 76 changed lines exceed the threshold 10 — an agent reviews"


def merged_pull(**change: Any) -> dict[str, Any]:
    history = {"nodes": [{"oid": "d" * 40}, {"oid": MERGE}]}
    return {
        "state": "MERGED",
        "headRefOid": HEAD,
        "headRefName": "wo/topic",
        "headRef": None,
        "mergeCommit": {"oid": MERGE},
        "baseRefName": "main",
        "baseRef": {"target": {"history": history}},
        **change,
    }


class Fixture(unittest.TestCase):
    bindir: Path

    @classmethod
    def setUpClass(cls) -> None:
        # Once for all tests of a class: macOS checks each new executable when it
        # first runs, which took most of the time of a test.
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.bindir = Path(tmp.name)
        for name in ("prq", "gh", "ps", "furrow", "projects"):
            path = cls.bindir / name
            file = f"{name}-$1" if name in ("furrow", "projects") else name
            path.write_text(STUB.format(name=name, file=file), encoding="utf-8")
            path.chmod(0o755)

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # git prints a worktree's real path.
        self.root = Path(tmp.name).resolve()
        self.fails(3, ERROR)
        self.write("ps", "1 /sbin/launchd\n")
        self.write("furrow-ls", "[]")
        self.epic_state("work", "go on: 1 task(s) can be worked on")
        self.task()
        self.repo = self.root / "dotfiles"
        self.git("init", "-q", "-b", "main", str(self.repo), cwd=self.root)
        self.git("commit", "-q", "--allow-empty", "-m", "first")

    def write(self, name: str, text: str) -> None:
        (self.root / name).write_text(text, encoding="utf-8")

    def fails(self, status: int, error: str) -> None:
        """How each stub without an answer fails."""
        self.write("status", str(status))
        self.write("error", error)

    def task(self, body: str = "", **change: Any) -> None:
        value = {
            "id": "t-ab12",
            "title": "dotfiles: a task",
            "lane": "in-progress",
            "epic": "e-aaaa",
            "repos": ["akira-toriyama/dotfiles"],
            "refs": [],
            "body": body,
            **change,
        }
        self.write("furrow-show", json.dumps(value))

    def epic_state(self, state: str | None, step: str) -> None:
        row = {"id": "e-aaaa", "state": state, "next": step}
        self.write("projects-epic-state", json.dumps([row]))

    def prq(self, **change: Any) -> None:
        value = {"state": "CLEAN", "head": HEAD, "blockers": [], **change}
        self.write("prq", json.dumps(value))

    def github(self, pull: dict[str, Any], number: int = 545) -> None:
        repo = {"defaultBranchRef": {"name": "main"}, f"p{number}": pull}
        self.write("gh", json.dumps({"data": {"r0": repo}}))

    def env(self) -> dict[str, str]:
        return {
            "PATH": f"{self.bindir}:{os.environ['PATH']}",
            "HOME": str(self.root),
            "STUB": str(self.root),
            "FURROW_DIR": str(self.root / "projects" / ".furrow"),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.com",
        }

    def git(self, *args: str, cwd: Path | None = None) -> str:
        return subprocess.run(
            ["git", *args],
            cwd=cwd or self.repo,
            env=self.env(),
            capture_output=True,
            encoding="utf-8",
            check=True,
        ).stdout.strip()

    def worktree(self, name: str, branch: str, lock_pid: int = 0) -> Path:
        path = self.repo / ".claude" / "worktrees" / name
        self.git("worktree", "add", "-q", "--no-track", "-b", branch, str(path))
        if lock_pid:
            reason = f"claude session {name} (pid {lock_pid} start Thu Dec 24 2026)"
            self.git("worktree", "lock", "--reason", reason, str(path))
        return path

    def run_tool(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *(args or ("t-ab12",))],
            capture_output=True,
            encoding="utf-8",
            check=False,
            env={**self.env(), **env},
        )

    def rows(
        self, p: subprocess.CompletedProcess[str], status: int = 0
    ) -> dict[str, list[str]]:
        """The rows by label, after checking the exit status."""
        self.assertEqual(p.returncode, status, p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        if status == 0:
            self.assertEqual(p.stderr, "")
        found: dict[str, list[str]] = {}
        label = ""
        for line in p.stdout.splitlines():
            label = line[:9].strip() or label
            found.setdefault(label, []).append(line[10:])
        return found

    def calls(self, name: str) -> list[str]:
        path = self.root / f"calls-{name}"
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


class Merged(Fixture):
    def test_everything_about_a_finished_task(self) -> None:
        self.task(OPENED + MERGED, lane="done")
        self.github(merged_pull())
        p = self.run_tool()
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertEqual(
            p.stdout,
            f"""\
t-ab12    done  e-aaaa  dotfiles: a task
pr        {PULL}  MERGED  head aaaaaaa  merge ccccccc on main
worktree  none
branch    none
body      {self.root}/projects/.furrow/bodies/t-ab12.md
bug       none
next      none
epic      e-aaaa  work  go on: 1 task(s) can be worked on
""",
        )
        self.assertEqual(self.calls("prq"), [])
        self.assertEqual(sum("api graphql" in c for c in self.calls("gh")), 1)

    def test_a_merge_that_the_board_does_not_know_yet(self) -> None:
        self.task(OPENED)
        self.prq(state="MERGED")
        self.github(merged_pull())
        rows = self.rows(self.run_tool())
        self.assertEqual(
            rows["pr"], [f"{PULL}  MERGED  head aaaaaaa  merge ccccccc on main"]
        )
        self.assertEqual(self.calls("prq"), ["akira-toriyama/dotfiles#545"])

    def test_where_the_merge_commit_is(self) -> None:
        gone = {"target": {"history": {"nodes": [{"oid": "d" * 40}]}}}
        cases: list[tuple[dict[str, Any], str]] = [
            ({"baseRefName": "v12"}, "on v12 (the default branch is main)"),
            ({"baseRef": gone}, "NOT in the newest 100 commits of main"),
            (
                {"baseRefName": "wo/base", "baseRef": None},
                "into wo/base, a branch that is gone (the default branch is main)",
            ),
        ]
        self.task(MERGED)
        for change, where in cases:
            with self.subTest(where=where):
                self.github(merged_pull(**change))
                (row,) = self.rows(self.run_tool())["pr"]
                self.assertTrue(row.endswith(f"  merge ccccccc {where}"), row)

    def test_branches_that_are_left_here_and_on_github(self) -> None:
        self.task(MERGED)
        self.git("branch", "wo/topic")
        self.git("branch", "worktree-topic-review")
        self.git("branch", "wo/other")
        self.github(merged_pull(headRef={"name": "wo/topic"}))
        tip = self.git("rev-parse", "--short=7", "main")
        self.assertEqual(
            self.rows(self.run_tool())["branch"],
            [
                f"dotfiles wo/topic  here at {tip}, not the head aaaaaaa",
                f"dotfiles worktree-topic-review  here at {tip}",
                "dotfiles wo/topic  on GitHub",
            ],
        )

    def test_a_commit_that_the_merge_left_out(self) -> None:
        self.task(MERGED)
        self.github(merged_pull())
        # The branch is gone on GitHub, and `fetch.prune` took its remote ref.
        self.git("switch", "-q", "-c", "wo/topic")
        tip = self.git("rev-parse", "--short=7", "HEAD")
        self.assertEqual(
            self.rows(self.run_tool())["branch"],
            [f"dotfiles wo/topic  here at {tip}, not the head aaaaaaa"],
        )

    def test_a_closed_pull_request_has_no_merge_commit(self) -> None:
        self.task(OPENED)
        self.prq(state="CLOSED")
        rows = self.rows(self.run_tool())
        self.assertEqual(rows["pr"], [f"{PULL}  CLOSED  head aaaaaaa"])


class WaitsForReview(Fixture):
    WAITS = "waits for a review (76 changed lines exceed the threshold 10)"

    def test_a_required_gate(self) -> None:
        self.task(OPENED)
        self.prq(
            state="BLOCKED",
            draft=True,
            blockers=[RED, "check: 'lint' FAILING -> cifail --run 2"],
            annotations=["check: 'lint' says: a word", SAYS],
            pending=["build"],
        )
        self.assertEqual(
            self.rows(self.run_tool())["pr"],
            [
                f"{PULL}  BLOCKED draft  head aaaaaaa  {self.WAITS}",
                "  check: 'lint' FAILING -> cifail --run 2",
                "  pending: build",
            ],
        )
        self.assertEqual(self.calls("gh"), [])

    def test_a_gate_that_the_repo_does_not_require(self) -> None:
        self.task(OPENED)
        self.prq(state="UNSTABLE", non_blocking=[RED], annotations=[SAYS])
        self.assertEqual(
            self.rows(self.run_tool())["pr"],
            [f"{PULL}  UNSTABLE  head aaaaaaa  {self.WAITS}"],
        )

    def test_a_gate_that_still_runs_asks_for_nothing(self) -> None:
        self.task(OPENED)
        self.prq(state="PENDING", blockers=[f"{GATE} PENDING"])
        self.assertEqual(
            self.rows(self.run_tool())["pr"], [f"{PULL}  PENDING  head aaaaaaa"]
        )

    def test_a_commit_that_was_not_pushed(self) -> None:
        self.task(OPENED)
        pushed = self.git("rev-parse", "main")
        self.git("update-ref", "refs/remotes/origin/wo/topic", pushed)
        self.git("switch", "-q", "-c", "wo/topic")
        self.prq(head=pushed)
        # The branch is found by the pull request's head alone.
        (row,) = self.rows(self.run_tool())["branch"]
        self.assertEqual(row, f"dotfiles wo/topic  here at {pushed[:7]}")
        self.git("commit", "-q", "--allow-empty", "-m", "second")
        tip = self.git("rev-parse", "--short=7", "HEAD")
        (row,) = self.rows(self.run_tool())["branch"]
        self.assertEqual(
            row, f"dotfiles wo/topic  here at {tip}, not the head {pushed[:7]}"
        )


class Stopped(Fixture):
    def test_the_worktree_of_a_teammate_that_still_runs(self) -> None:
        self.write(
            "ps",
            "  70 claude --agent-id t-ab12-impl@session-1 --lead-verify-key k\n"
            "  71 claude --agent-id t-zz99-impl@session-1 --lead-verify-key k\n"
            "  72 claude\n",
        )
        mine = self.worktree("one", "wo/one", 70)
        self.worktree("two", "wo/two", 71)
        self.worktree("three", "wo/three", 72)
        (mine / "new").write_text("x", encoding="utf-8")
        p = self.run_tool()
        rows = self.rows(p)
        self.assertEqual(rows["pr"], ["none named in the body or the refs"])
        self.assertEqual(
            rows["worktree"],
            [f"{mine}  wo/one  uncommitted files: 1  in use by t-ab12-impl"],
        )
        self.assertEqual(len(rows["branch"]), 1)
        self.assertTrue(rows["branch"][0].startswith("dotfiles wo/one  here at "))
        self.assertNotIn("key", p.stdout + p.stderr)

    def test_a_worktree_whose_process_is_gone(self) -> None:
        self.task("On `wo/one`.\n")
        one = self.worktree("one", "wo/one", 70)
        two = self.worktree("two", "wo/two", 71)
        three = self.worktree("three", "wo/three", 72)
        (three / ".git").unlink()
        three.rmdir()
        gone = "locked by a process that is gone"
        unknown = "and nothing names its task"
        rows = self.rows(self.run_tool())
        self.assertEqual(
            sorted(rows["worktree"]),
            [
                f"{one}  wo/one  uncommitted files: 0  {gone}",
                f"{three}  wo/three  its folder is gone  {gone}, {unknown}",
                f"{two}  wo/two  uncommitted files: 0  {gone}, {unknown}",
            ],
        )
        self.assertEqual([row.split()[1] for row in rows["branch"]], ["wo/one"])

    def test_the_branch_that_enterworktree_made(self) -> None:
        self.write("ps", "70 claude --agent-id t-ab12-impl@session-1\n")
        path = self.worktree("one", "worktree-one", 70)
        self.git("switch", "-q", "-c", "wo/one", cwd=path)
        self.assertEqual(
            [row.split()[1] for row in self.rows(self.run_tool())["branch"]],
            ["wo/one", "worktree-one"],
        )

    def test_a_name_that_holds_the_id_or_that_the_body_holds(self) -> None:
        self.task("On `wo/said`, from `main`. See also `wo/long-name`.\n")
        names = ("wo/ab12-fix", "t-ab12-old", "wo/said")
        for name in (*names, "wo/said-not", "wo/long", "wo/xab12", "wo/other"):
            self.git("branch", name)
        rows = self.rows(self.run_tool())
        self.assertEqual(
            [row.split()[1] for row in rows["branch"]],
            ["t-ab12-old", "wo/ab12-fix", "wo/said"],
        )
        self.assertEqual(rows["worktree"], ["none"])

    def test_a_detached_worktree_and_one_whose_folder_is_gone(self) -> None:
        kept = self.root / "facet-tab12-main"
        lost = self.root / "facet-ab12"
        for path in (kept, lost):
            self.git("worktree", "add", "-q", "--detach", str(path))
        (lost / ".git").unlink()
        lost.rmdir()
        self.assertEqual(
            sorted(self.rows(self.run_tool())["worktree"]),
            [
                f"{lost}  detached  its folder is gone",
                f"{kept}  detached  uncommitted files: 0",
            ],
        )

    def test_a_repo_without_a_checkout(self) -> None:
        self.task(repos=["akira-toriyama/elsewhere"])
        self.assertEqual(
            self.rows(self.run_tool())["worktree"],
            [f"no checkout of akira-toriyama/elsewhere in {self.root}"],
        )


class Links(Fixture):
    def test_urls_count_only_for_a_repo_without_a_line(self) -> None:
        other = "https://github.com/akira-toriyama/quern/pull/45"
        self.task(
            f"{OPENED}[an old one]({PULL.replace('545', '9')}) and {other}, {other}\n"
            "https://github.com/akira-toriyama/furrow/pull/1\n",
            repos=["akira-toriyama/dotfiles", "akira-toriyama/quern"],
        )
        self.prq()
        self.rows(self.run_tool())
        self.assertEqual(
            self.calls("prq"),
            ["akira-toriyama/dotfiles#545", "akira-toriyama/quern#45"],
        )

    def test_a_ref_is_a_pull_request_of_the_task(self) -> None:
        self.task(refs=[PULL, "https://example.com"])
        self.prq()
        self.rows(self.run_tool())
        self.assertEqual(self.calls("prq"), ["akira-toriyama/dotfiles#545"])

    def test_one_request_for_all_the_merged_ones(self) -> None:
        self.task(MERGED + MERGED.replace("545", "546"))
        repo = {"defaultBranchRef": {"name": "main"}}
        pulls = {"p545": merged_pull(), "p546": merged_pull()}
        self.write("gh", json.dumps({"data": {"r0": {**repo, **pulls}}}))
        self.assertEqual(len(self.rows(self.run_tool())["pr"]), 2)
        self.assertEqual(sum("api graphql" in c for c in self.calls("gh")), 1)


class Body(Fixture):
    def test_sections_and_bugs(self) -> None:
        long = "x" * 200
        lines = [
            "# dotfiles: a task",  # 1
            "The `バグ:` of another task is no bug here.",
            "## 見つけたもの",  # 3, with nothing below it
            "",
            "## 結果の書き方",  # 5
            "text",
            "## 見つけたもの（実装役）",  # 7
            "- バグ（sill、直した）: the first",
            "```sh",
            "# a comment, not a heading",
            "```",
            "### more",
            f"**バグ:** {long}",  # 13
            "",
            "## 結果",  # 15
            "done",
            "- `バグ:` in a code span",  # 17
            "2. **バグ**: in a numbered list",
            "## 結果の続き",  # 19
            "more",
        ]
        self.task("\n".join(lines) + "\n")
        rows = self.rows(self.run_tool())
        self.assertEqual(
            rows["body"][1:],
            [
                "7-13  見つけたもの（実装役）",
                *[f"  {line}" for line in lines[7:13]],
                "15-18  結果",
                *[f"  {line}" for line in lines[15:18]],
                "19-20  結果の続き",
                "  more",
            ],
        )
        self.assertEqual(rows["bug"][0], "8  バグ（sill、直した）: the first")
        self.assertEqual(rows["bug"][1], f"13  {('**バグ:** ' + long)[:140]}…")
        self.assertEqual(
            rows["bug"][2:],
            ["17  `バグ:` in a code span", "18  **バグ**: in a numbered list"],
        )

    def test_which_headings_count(self) -> None:
        # From the bodies on the board, where each teammate words them differently.
        wanted = [
            "結果（t-ab12-impl、2026-12-27）",
            "2 人目の review の結果",
            "review（t-ab12-review、2026-12-27）",
            "2 人目の review（t-ab12-review2、2026-12-27）",
            "review 1 回目（t-ab12-review、2026-12-27）",
            "review の記録（t-ab12-review、2026-12-27）",
            "review 役へ（t-ab12-impl、2026-12-27）",
            "次の review 役に渡すこと",
            "`t-ab12-review2` へ",
            "引き継ぎ（実装役 → review 役、2026-12-27）",
            "引き継ぎ（t-ab12-impl → lead → review 役、2026-12-27）",
            "追記（t-ab12-impl、2026-12-27）: review 待ち",
        ]
        others = [
            "計画",
            "lead から review 役へ（2026-12-27）",
            "review 役へ（lead、2026-12-27）",
            "review に渡す範囲（lead、2026-12-27）",
            "lead の追記（[[t-cd34]] の「見つけたもの」から）",
            "途中の記録（t-ab12-impl、2026-12-27）",
        ]
        titles = wanted + others
        self.task("".join(f"## {title}\ntext\n" for title in titles))
        rows = self.rows(self.run_tool())["body"][1:]
        self.assertEqual(rows[1::2], ["  text"] * len(wanted))
        self.assertEqual([row.partition("  ")[2] for row in rows[::2]], wanted)

    def test_a_section_inside_another_one_is_printed_once(self) -> None:
        self.task("## 結果\n\n### review 役へ\n\ntext\n\n## 計画\n")
        self.assertEqual(
            self.rows(self.run_tool())["body"][1:],
            ["1-5  結果", "  ### review 役へ", "  text"],
        )

    def test_the_newest_sections_get_the_room_first(self) -> None:
        line = "あ" * 1000
        body = ["## 結果", *[line] * 3, "", "## 見つけたもの", line, "b", line]
        body += ["## 引き継ぎ", *[line] * 4]
        self.task("\n".join(body) + "\n")
        path = self.root / "projects" / ".furrow" / "bodies" / "t-ab12.md"
        path.parent.mkdir(parents=True)
        path.write_text("\n".join(body) + "\n", encoding="utf-8")
        rows = self.rows(self.run_tool())["body"]
        self.assertEqual(
            rows[1:-1],
            [
                "1-4  結果",
                "  … 2-4 not shown",
                "6-9  見つけたもの",
                f"  {line}",
                "  b",
                "  … 9-9 not shown",
                "10-14  引き継ぎ",
                *[f"  {line}"] * 4,
            ],
        )
        _, _, command = rows[-1].partition("the rest: ")
        rest = subprocess.run(
            ["sh", "-c", command], capture_output=True, encoding="utf-8", check=True
        )
        self.assertEqual(rest.stdout.splitlines(), [line] * 4)


class Next(Fixture):
    def test_only_a_task_with_no_open_dep_left(self) -> None:
        row = {"lane": "backlog", "epic": "e-aaaa", "title": "x", "blocked_by": []}
        waits = {**row, "id": "t-bbbb", "blocked_by": ["t-cccc"]}
        free = {**row, "id": "t-dddd", "epic": None}
        parked = [{**free, "id": f"t-{x}", "lane": x} for x in ("bin", "icebox")]
        self.write("furrow-ls", json.dumps([waits, free, *parked]))
        rows = self.rows(self.run_tool())
        self.assertEqual(rows["next"], ["t-dddd  backlog  no epic  x"])
        self.assertEqual(
            self.calls("furrow"),
            ["show t-ab12 --json", "ls --all-repos -q depends-on:t-ab12 --json"],
        )


class Epic(Fixture):
    def test_the_verdict_and_the_next_step(self) -> None:
        cases = [
            ("close", "close", "check the goal"),
            ("wait", "wait", "do not ask to close it"),
            (None, "-", "nothing: a standing epic is never closed"),
        ]
        for state, shown, step in cases:
            with self.subTest(state=state):
                self.epic_state(state, step)
                rows = self.rows(self.run_tool())
                self.assertEqual(rows["epic"], [f"e-aaaa  {shown}  {step}"])
        self.assertEqual(
            self.calls("projects"), ["epic-state e-aaaa --json"] * len(cases)
        )

    def test_a_task_without_an_epic(self) -> None:
        self.task(epic=None)
        self.assertEqual(self.rows(self.run_tool())["epic"], ["none"])
        self.assertEqual(self.calls("projects"), [])


class Unreadable(Fixture):
    def test_prq_fails_and_the_rest_is_printed(self) -> None:
        self.task(OPENED + "## 結果\ntext\n")
        p = self.run_tool()
        rows = self.rows(p, 1)
        self.assertEqual(rows["pr"], [f"{PULL}  unreadable"])
        self.assertEqual(rows["branch"], ["unreadable in part"])
        self.assertEqual(rows["body"][1:], ["2-3  結果", "  text"])
        self.assertEqual(rows["next"], ["none"])
        self.assertIn(f"{PULL}: prq failed: no route to the host\n", p.stderr)

    def test_prq_could_not_read_a_part_of_its_verdict(self) -> None:
        self.task(OPENED)
        # prq exits with 3 unless something that it did read blocks the merge.
        for status, state in ((3, "UNSTABLE"), (1, "BLOCKED")):
            with self.subTest(state=state):
                self.prq(state=state, degraded=["required", "threads"])
                self.write("prq-status", str(status))
                p = self.run_tool()
                self.assertEqual(
                    self.rows(p, 1)["pr"],
                    [
                        f"{PULL}  {state}  head aaaaaaa",
                        "  prq could not read: required",
                        "  prq could not read: threads",
                    ],
                )
                why = "prq could not read: required, threads"
                self.assertEqual(p.stderr, f"claude-task-check: {PULL}: {why}\n")

    def test_the_advice_fits_the_cause(self) -> None:
        login = "gh has no login that GitHub accepts: run `gh auth login`,"
        network = "GitHub could not be reached: check the network,"
        refused = 'Post "https://api.github.com/graphql": connection refused'
        # The body, the exit status and stderr of the command that fails, the advice.
        cases: list[tuple[str, int, str, list[str]]] = [
            (MERGED, 4, "please run:  gh auth login", [login]),
            (MERGED, 1, "gh: Bad credentials (HTTP 401)", [login]),
            (OPENED, 3, '{"error":{"code":"auth","message":"Bad"}}', [login]),
            (MERGED, 1, refused, [network]),
            (MERGED, 1, "error connecting to api.github.com", [network]),
            (OPENED + OPENED.replace("545", "546"), 4, ERROR, [network]),
            (OPENED, 4, '{"error":{"code":"timeout","message":"No"}}', [network]),
            (MERGED, 1, "gh: Something went wrong (HTTP 502)", []),
            (OPENED, 3, '{"error":{"code":"saml_blocked","message":"No"}}', []),
        ]
        for body, status, error, advice in cases:
            with self.subTest(error=error):
                self.task(body)
                self.fails(status, error)
                p = self.run_tool()
                self.assertEqual(p.returncode, 1, p.stderr)
                lines = p.stderr.splitlines()
                failed = [line for line in lines if " failed: " in line]
                self.assertEqual(
                    lines[len(failed) :],
                    [f"claude-task-check: {a} then run this again." for a in advice],
                )

    def test_in_the_sandbox_only_the_sandbox_is_named(self) -> None:
        self.task(MERGED)
        self.fails(4, "please run:  gh auth login")
        (self.root / "ps").unlink()
        p = self.run_tool(SANDBOX_RUNTIME="1")
        self.assertEqual(p.returncode, 1)
        self.assertEqual(
            p.stderr.splitlines()[2:],
            [
                "claude-task-check: the Bash sandbox blocks ps and the network:"
                " run this outside the sandbox."
            ],
        )

    def test_github_fails(self) -> None:
        self.task(MERGED)
        rows = self.rows(self.run_tool(), 1)
        self.assertEqual(rows["pr"], [f"{PULL}  merge commit unreadable"])
        self.assertEqual(rows["branch"], ["unreadable in part"])

    def test_github_answers_in_another_shape(self) -> None:
        self.task(MERGED)
        self.write("gh", '{"data": {"r0": null}}')
        rows = self.rows(self.run_tool(), 1)
        self.assertEqual(rows["pr"], [f"{PULL}  merge commit unreadable"])

    def test_the_processes_cannot_be_read(self) -> None:
        (self.root / "ps").unlink()
        rows = self.rows(self.run_tool(), 1)
        self.assertEqual(rows["worktree"], ["unreadable in part"])
        self.assertEqual(rows["branch"], ["none"])

    def test_a_checkout_cannot_be_read(self) -> None:
        (self.repo / ".git" / "HEAD").unlink()
        rows = self.rows(self.run_tool(), 1)
        self.assertEqual(rows["worktree"], ["unreadable in part"])
        self.assertEqual(rows["branch"], ["unreadable in part"])

    def test_the_dependents_cannot_be_read(self) -> None:
        (self.root / "furrow-ls").unlink()
        self.assertEqual(self.rows(self.run_tool(), 1)["next"], ["unreadable"])

    def test_the_epic_cannot_be_read(self) -> None:
        (self.root / "projects-epic-state").unlink()
        for text, why in (
            ("", "projects failed: no route to the host"),
            ("no JSON", "projects epic-state printed no JSON (Expecting value:"),
            ("[]", "not enough values to unpack"),
        ):
            with self.subTest(why=why):
                if text:
                    self.write("projects-epic-state", text)
                p = self.run_tool()
                rows = self.rows(p, 1)
                self.assertEqual(rows["epic"], ["e-aaaa  unreadable"])
                self.assertEqual(rows["next"], ["none"])
                self.assertIn(f"claude-task-check: e-aaaa: {why}", p.stderr)

    def test_a_task_that_furrow_does_not_know(self) -> None:
        (self.root / "furrow-show").unlink()
        p = self.run_tool()
        self.assertEqual((p.returncode, p.stdout), (1, ""))
        self.assertEqual(
            p.stderr,
            "claude-task-check: t-ab12: furrow failed: no route to the host\n",
        )

    def test_wrong_usage(self) -> None:
        for args in (("e-ab12",), ("t-ab12", "t-cd34"), ("t-ab12-impl",)):
            with self.subTest(args=args):
                p = self.run_tool(*args)
                self.assertEqual((p.returncode, p.stdout), (2, ""))


if __name__ == "__main__":
    unittest.main()
