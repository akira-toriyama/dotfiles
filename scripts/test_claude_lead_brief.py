"""Tests for claude-lead-brief.

What is pinned:
  1. the whole output for an epic with a member in every state, and that it costs
     one request to GitHub and one prq for each open pull request
  2. whose a pull request is: GitHub decides whether it was merged, two tasks can
     share one, and a URL in a body names the task's own only in a repo that never
     gets the lines of furrow's `apply`
  3. a worktree whose process is gone is printed, whoever it belongs to
  4. the handover tasks are neither work nor progress
  5. the questions that wait for the human: the tasks of this epic and of
     fleet/question, then the text of the newest handover that is not a task. A
     draft that becomes the next handover brings back that text, and none of the
     lines that the command printed
  6. what cannot be read is 読めなかった with exit 1, never 無し, and the rest is
     still printed

The stubs of furrow, prq, gh and ps, and the repository, are those of the tests of
claude-task-check.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any

from test_claude_task_check import GATE, RED, SAYS, Fixture

BIN = Path(__file__).resolve().parent.parent / "chezmoi" / "dot_local" / "bin"
SCRIPT = BIN / "executable_claude-lead-brief"

SESSION = "10326724-6b27-43fd-87e7-e753ed7ee4de"
PULLS = "https://github.com/akira-toriyama/dotfiles/pull"
NOW = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d", re.MULTILINE)


def merged_at(time: str) -> dict[str, Any]:
    return {"state": "MERGED", "mergedAt": time}


OPEN = {"state": "OPEN", "mergedAt": None}


class Brief(Fixture):
    def setUp(self) -> None:
        super().setUp()
        self.board = self.root / "projects" / ".furrow"
        (self.board / "bodies").mkdir(parents=True)
        self.members: list[dict[str, Any]] = []
        transcript = self.root / ".claude" / "projects" / "-x" / f"{SESSION}.jsonl"
        transcript.parent.mkdir(parents=True)
        # Claude Code writes records without a time first (2.1.358, 2026-12-27).
        first = {"type": "user", "timestamp": "2026-12-27T09:58:25.442Z"}
        later = {"type": "user", "timestamp": "2026-12-27T12:00:00.000Z"}
        records = [{"type": "mode", "mode": "normal"}, first, later]
        transcript.write_text("\n".join(map(json.dumps, records)), encoding="utf-8")

    def env(self) -> dict[str, str]:
        ours = {"CLAUDE_CODE_SESSION_ID": SESSION, "TZ": "Asia/Tokyo"}
        return {**super().env(), **ours}

    def member(self, id: str, lane: str, body: str = "", *blocked_by: str) -> None:
        (self.board / "bodies" / f"{id}.md").write_text(body, encoding="utf-8")
        self.members.append(
            {
                "id": id,
                "title": f"the title of {id}",
                "lane": lane,
                "repos": ["akira-toriyama/dotfiles"],
                "refs": [],
                "blocked_by": list(blocked_by),
                "labels": ["bug"],
            }
        )

    def handover(self, id: str, day: int, *answers: str, lane: str = "done") -> None:
        """A handover of that day in December, with the rows below its heading."""
        text = "\n".join(("# x", "", *answers, ""))
        self.member(id, lane, f"- 🚧 `dotfiles#9` opened\n{text}")
        created = f"2026-12-{day}T00:00:00Z"
        self.members[-1].update(labels=["lead-handover"], created=created)

    def questions(self, *rows: tuple[str, str, str | None]) -> None:
        """What `furrow ls` prints: the id, the epic and the start of each."""
        tasks = [
            {"id": id, "title": f"the title of {id}", "epic": epic, "start": start}
            for id, epic, start in rows
        ]
        self.write("furrow-ls", json.dumps(tasks))

    def answers(self, **pulls: dict[str, Any]) -> None:
        self.write("gh", json.dumps({"data": {"r0": pulls}}))

    def brief(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        done = sum(member["lane"] == "done" for member in self.members)
        progress = {"finished": done, "total": len(self.members)}
        epic = {"id": "e-aaaa", "progress": progress, "tasks": self.members}
        self.write("furrow-show", json.dumps(epic))
        return subprocess.run(
            [sys.executable, str(SCRIPT), *(args or ("e-aaaa",))],
            capture_output=True,
            encoding="utf-8",
            check=False,
            env={**self.env(), **env},
        )

    def sections(
        self, p: subprocess.CompletedProcess[str], status: int = 0
    ) -> dict[str, list[str]]:
        """The rows by the start of their heading, after checking the exit status."""
        self.assertEqual(p.returncode, status, p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        self.assertEqual(p.stderr == "", status == 0, p.stderr)
        found = {}
        for part in p.stdout.split("\n## ")[1:]:
            title, _, rows = part.partition("\n\n")
            found[title.partition("（")[0]] = rows.rstrip("\n").split("\n")
        return found


MERGED = "この lead の始まり"
WAITING = "## 人間の答え待ち"
ASKED = "人間の答え待ち"
LEFT = "の文章で、task でないもの。答えの無い質問は task にし、この行から下を消す:"


class Whole(Brief):
    def test_an_epic_with_a_member_in_every_state(self) -> None:
        self.member("t-aaaa", "in-progress", "- 🚧 `dotfiles#5` opened\n")
        self.member("t-bbbb", "in-progress")
        self.member("t-cccc", "ready")
        self.member("t-dddd", "backlog", "", "t-aaaa", "t-bbbb")
        self.member("t-eeee", "waiting")
        self.member("t-ffff", "done", "- ✅ `dotfiles#4` merged → `done`\n")
        self.member("t-gggg", "done", "- ✅ `dotfiles#3` merged → `done`\n")
        self.answers(
            p5=OPEN,
            p4=merged_at("2026-12-27T10:09:00Z"),
            p3=merged_at("2026-12-27T09:00:00Z"),
        )
        lint = "check: 'lint' FAILING -> cifail --run 2"
        waits = "review 待ち（76 changed lines exceed the threshold 10）"
        self.prq(
            state="BLOCKED",
            draft=True,
            blockers=[RED, lint],
            annotations=[SAYS],
            pending=["build"],
        )
        self.write("ps", "70 claude --agent-id t-aaaa-impl@session-1 --key k\n")
        tree = self.worktree("one", "wo/one", 70)
        (tree / "new").write_text("x", encoding="utf-8")
        self.questions(("t-eeee", "e-aaaa", "2026-12-29T01:00:00Z"))
        self.handover("t-hhhh", 27, "## 次の一手", "- a", WAITING, "", "- one", "- two")
        p = self.brief()
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertEqual(
            NOW.sub("NOW", p.stdout),
            f"""\
# e-aaaa の lead の引き継ぎ

NOW の時点（`claude-lead-brief` の出力）。

## 進み

2/7 本が終わった（`in-progress` 2、`done` 2、`ready` 1、`backlog` 1、`waiting` 1）。

## 開いている pull request

- [[t-aaaa]] {PULLS}/5: `BLOCKED`、draft、{waits}
  - {lint}
  - 実行中: build

## 残った worktree

- [[t-aaaa]] `{tree}`: `wo/one`、未コミットのファイル 1 個、t-aaaa-impl が使っている

## 残りの task

- 作業中
  - [[t-aaaa]] the title of t-aaaa
  - [[t-bbbb]] the title of t-bbbb
- 今起こせる
  - [[t-cccc]] the title of t-cccc（`ready`）
- `dep` を待っている
  - [[t-dddd]] the title of t-dddd（待っている task: [[t-aaaa]]・[[t-bbbb]]）
- `waiting`
  - [[t-eeee]] the title of t-eeee

## この lead の始まり（12-27 18:58）の後に merge された pull request

- 12-27 19:09 dotfiles#4 [[t-ffff]]

## 人間の答え待ち

- [[t-eeee]] the title of t-eeee（[[e-aaaa]]、`start` 12-29 10:00）

前の引き継ぎ [[t-hhhh]]（`done`）{LEFT}

- one
- two
""",
        )
        self.assertEqual(sum("api graphql" in c for c in self.calls("gh")), 1)
        self.assertEqual(self.calls("prq"), ["akira-toriyama/dotfiles#5"])
        asked = "epic:e-aaaa,fleet/question label:question lane:waiting"
        self.assertEqual(
            self.calls("furrow"),
            [
                "show e-aaaa --json",
                f"ls --all-repos --sort start --reverse -q {asked} --json",
            ],
        )

    def test_an_epic_with_nothing_left(self) -> None:
        self.member("t-aaaa", "done")
        found = self.sections(self.brief())
        self.assertEqual(found.pop("進み"), ["1/1 本が終わった（`done` 1）。"])
        groups = ("作業中", "今起こせる", "`dep` を待っている", "`waiting`")
        self.assertEqual(found.pop("残りの task"), [f"- {g}: 無し" for g in groups])
        self.assertEqual(set(map(tuple, found.values())), {("- 無し。",)})
        self.assertEqual(self.calls("gh") + self.calls("prq"), [])


class WhosePullRequest(Brief):
    def test_github_knows_a_merge_that_the_bodies_do_not(self) -> None:
        self.member("t-aaaa", "done", "- 🚧 `dotfiles#5` opened\n")
        self.member("t-bbbb", "done", "- 🚧 `dotfiles#5` opened\n")
        self.answers(p5=merged_at("2026-12-27T10:09:00Z"))
        found = self.sections(self.brief())
        self.assertEqual(
            found[MERGED], ["- 12-27 19:09 dotfiles#5 [[t-aaaa]]・[[t-bbbb]]"]
        )
        self.assertEqual(found["開いている pull request"], ["- 無し。"])

    def test_the_merged_ones_are_in_the_order_of_their_merges(self) -> None:
        self.member("t-aaaa", "done", "- ✅ `dotfiles#5` merged → `done`\n")
        self.member("t-bbbb", "done", "- ✅ `dotfiles#6` merged → `done`\n")
        self.answers(
            p5=merged_at("2026-12-27T11:00:00Z"), p6=merged_at("2026-12-27T10:00:00Z")
        )
        rows = self.sections(self.brief())[MERGED]
        self.assertEqual([row.split()[3] for row in rows], ["dotfiles#6", "dotfiles#5"])

    def test_a_closed_one_is_neither_open_nor_merged(self) -> None:
        self.member("t-aaaa", "ready", "- 🚧 `dotfiles#5` opened\n")
        self.answers(p5={"state": "CLOSED", "mergedAt": None})
        found = self.sections(self.brief())
        self.assertEqual(found[MERGED], ["- 無し。"])
        self.assertEqual(found["開いている pull request"], ["- 無し。"])

    def test_a_url_in_a_body(self) -> None:
        self.member("t-aaaa", "ready", f"See {PULLS}/5.\n")
        self.prq()
        self.answers(p5=OPEN)
        row = f"- [[t-aaaa]] {PULLS}/5: `CLEAN`"
        found = self.sections(self.brief())
        self.assertEqual(found["開いている pull request"], [row])
        # Another task shows that the repo gets the lines of `apply`.
        self.member("t-bbbb", "done", "- ✅ `dotfiles#4` merged → `done`\n")
        self.answers(p5=OPEN, p4=merged_at("2026-12-27T10:00:00Z"))
        found = self.sections(self.brief())
        self.assertEqual(found["開いている pull request"], ["- 無し。"])

    def test_the_review_gate_alone_is_no_other_red_check(self) -> None:
        self.member("t-aaaa", "in-progress", "- 🚧 `dotfiles#5` opened\n")
        self.answers(p5=OPEN)
        for change, facts in (
            ({"state": "UNSTABLE", "non_blocking": [RED]}, "`UNSTABLE`、review 待ち"),
            ({"state": "PENDING", "blockers": [f"{GATE} PENDING"]}, "`PENDING`"),
        ):
            with self.subTest(facts=facts):
                self.prq(**change)
                rows = self.sections(self.brief())["開いている pull request"]
                self.assertEqual(rows, [f"- [[t-aaaa]] {PULLS}/5: {facts}"])


class Worktrees(Brief):
    def test_one_whose_process_is_gone(self) -> None:
        self.member("t-aaaa", "ready", "On `wo/one`.\n")
        self.member("t-bbbb", "ready")
        self.member("t-cccc", "done")
        one = self.worktree("one", "wo/one", 70)
        two = self.worktree("two", "wo/two", 71)
        self.worktree("three", "wo/three")
        gone = "未コミットのファイル 0 個、使っていたプロセスは無い"
        self.assertEqual(
            sorted(self.sections(self.brief())["残った worktree"]),
            [
                f"- [[t-aaaa]] `{one}`: `wo/one`、{gone}",
                f"- どの task のものか不明 `{two}`: `wo/two`、{gone}",
            ],
        )

    def test_a_repo_without_a_checkout(self) -> None:
        self.member("t-aaaa", "ready")
        self.members[0]["repos"] = ["akira-toriyama/quern"]
        self.assertEqual(
            self.sections(self.brief())["残った worktree"],
            [f"- akira-toriyama/quern の checkout が {self.root} に無い"],
        )


class Questions(Brief):
    def test_the_tasks(self) -> None:
        self.questions(
            ("t-aaaa", "e-ques", "2026-12-28T15:00:00Z"), ("t-bbbb", "e-aaaa", None)
        )
        there = "（fleet/question、`start` 12-29 00:00）"
        here = "（[[e-aaaa]]、`start` 無し）"
        self.assertEqual(
            self.sections(self.brief())[ASKED],
            [
                f"- [[t-aaaa]] the title of t-aaaa{there}",
                f"- [[t-bbbb]] the title of t-bbbb{here}",
            ],
        )

    def test_the_newest_handover_counts_and_none_is_work(self) -> None:
        self.handover("t-old2", 27, WAITING, "- two", "", "### more", "- three", "## z")
        self.handover("t-old1", 26, WAITING, "- one")
        self.member("t-aaaa", "ready")
        self.handover("t-old3", 25, WAITING, "- zero", lane="bin")
        found = self.sections(self.brief())
        head = f"前の引き継ぎ [[t-old2]]（`done`）{LEFT}"
        self.assertEqual(found[ASKED], [head, "", "- two", "", "### more", "- three"])
        self.assertEqual(found["進み"], ["0/1 本が終わった（`ready` 1）。"])
        self.assertNotIn("t-old", "\n".join(found["残りの task"]))
        self.assertEqual(self.calls("gh"), [])

    def test_an_open_handover_that_nobody_has_read(self) -> None:
        self.handover("t-old1", 26, WAITING, "- [[t-aaaa]] を消すか。", lane="ready")
        rows = self.sections(self.brief())[ASKED]
        self.assertEqual(rows[0], f"前の引き継ぎ [[t-old1]]（`ready`）{LEFT}")
        self.assertEqual(rows[1:], ["", "- [[t-aaaa]] を消すか。"])

    def test_a_draft_that_became_the_next_handover(self) -> None:
        self.questions(
            ("t-aaaa", "e-ques", "2026-12-28T15:00:00Z"), ("t-bbbb", "e-aaaa", None)
        )
        self.handover("t-old1", 26, WAITING, "- one", "", "理解した。")
        first = self.brief()
        self.assertIn("- one", self.sections(first)[ASKED])
        # The human has answered both, and nobody has made a task of the text.
        self.questions()
        self.handover("t-old2", 27, first.stdout, "## 次の一手", "", "- x")
        head = f"前の引き継ぎ [[t-old2]]（`done`）{LEFT}"
        self.assertEqual(self.sections(self.brief())[ASKED], [head, "", "- one"])

    def test_a_handover_that_holds_no_text(self) -> None:
        self.questions(("t-aaaa", "e-aaaa", None))
        row = "- [[t-aaaa]] the title of t-aaaa（[[e-aaaa]]、`start` 無し）"
        for day, below in enumerate(((), ("- 無し。",), (row,), ("理解した。",)), 1):
            with self.subTest(below=below):
                self.handover(f"t-old{day}", 10 + day, WAITING, "", *below)
                self.assertEqual(self.sections(self.brief())[ASKED], [row])
        self.questions()
        self.assertEqual(self.sections(self.brief())[ASKED], ["- 無し。"])


class Unreadable(Brief):
    def setUp(self) -> None:
        super().setUp()
        self.member("t-aaaa", "in-progress", "- 🚧 `dotfiles#5` opened\n")
        self.answers(p5=OPEN)
        self.prq()

    def test_github(self) -> None:
        (self.root / "gh").unlink()
        self.fails(1, 'Post "https://api.github.com/graphql": dial tcp: no such host')
        p = self.brief()
        found = self.sections(p, 1)
        self.assertEqual(found["開いている pull request"], ["- 読めなかった"])
        self.assertEqual(found[MERGED], ["- 読めなかった"])
        self.assertEqual(found[ASKED], ["- 無し。"])
        self.assertIn("claude-lead-brief: the pull requests: gh failed: ", p.stderr)
        self.assertIn("claude-lead-brief: GitHub could not be reached", p.stderr)

    def test_one_open_pull_request(self) -> None:
        (self.root / "prq").unlink()
        found = self.sections(self.brief(), 1)
        self.assertEqual(
            found["開いている pull request"],
            [f"- [[t-aaaa]] {PULLS}/5: 読めなかった"],
        )
        self.assertEqual(found[MERGED], ["- 無し。"])

    def test_a_part_of_one_open_pull_request(self) -> None:
        self.prq(degraded=["threads"])
        self.write("prq-status", "3")
        p = self.brief()
        self.assertEqual(
            self.sections(p, 1)["開いている pull request"],
            [
                f"- [[t-aaaa]] {PULLS}/5: `CLEAN`",
                "  - `prq` が読めなかった: threads",
            ],
        )
        self.assertIn(f"{PULLS}/5: prq could not read: threads\n", p.stderr)

    def test_the_start_of_the_lead(self) -> None:
        self.member("t-bbbb", "done", "- ✅ `dotfiles#4` merged → `done`\n")
        self.answers(p5=OPEN, p4=merged_at("2026-12-27T10:00:00Z"))
        for session in ("", "0" * 8):
            with self.subTest(session=session):
                p = self.brief(CLAUDE_CODE_SESSION_ID=session)
                found = self.sections(p, 1)
                self.assertEqual(
                    found[f"{MERGED}の後に merge された pull request"],
                    ["- 読めなかった"],
                )
                self.assertIn("the start of this lead: ", p.stderr)

    def test_the_processes(self) -> None:
        (self.root / "ps").unlink()
        self.worktree("one", "wo/one", 70)
        self.assertEqual(
            self.sections(self.brief(SANDBOX_RUNTIME="1"), 1)["残った worktree"],
            ["- どのプロセスが使っているかは読めなかった"],
        )

    def test_a_checkout(self) -> None:
        self.member("t-bbbb", "ready")
        (self.repo / ".git" / "HEAD").unlink()
        p = self.brief()
        self.assertEqual(
            self.sections(p, 1)["残った worktree"],
            ["- akira-toriyama/dotfiles の worktree は読めなかった"],
        )
        self.assertEqual(p.stderr.count("git failed"), 1)

    def test_the_last_handover(self) -> None:
        self.handover("t-old1", 26, "## z")
        p = self.brief()
        row = "- 前の引き継ぎ [[t-old1]] は読めなかった"
        self.assertEqual(self.sections(p, 1)[ASKED], [row])
        self.assertIn(
            f"claude-lead-brief: t-old1: its body has no `{WAITING}`", p.stderr
        )
        (self.board / "bodies" / "t-old1.md").unlink()
        self.assertEqual(self.sections(self.brief(), 1)[ASKED], [row])

    def test_the_questions(self) -> None:
        self.handover("t-old1", 26, WAITING, "- one")
        (self.root / "furrow-ls").unlink()
        p = self.brief()
        self.assertEqual(
            self.sections(p, 1)[ASKED],
            [
                "- 読めなかった",
                "",
                f"前の引き継ぎ [[t-old1]]（`done`）{LEFT}",
                "",
                "- one",
            ],
        )
        self.assertIn("claude-lead-brief: the questions: furrow failed: ", p.stderr)

    def test_the_epic(self) -> None:
        (self.board / "bodies" / "t-aaaa.md").unlink()
        p = self.brief()
        self.assertEqual((p.returncode, p.stdout), (1, ""))
        self.assertIn("t-aaaa.md", p.stderr)


class Usage(Brief):
    def test_wrong_usage(self) -> None:
        for args in ((), ("t-aaaa",), ("e-aaaa", "e-bbbb"), ("--epic", "e-aaaa")):
            with self.subTest(args=args):
                p = subprocess.run(
                    [sys.executable, str(SCRIPT), *args],
                    capture_output=True,
                    encoding="utf-8",
                    check=False,
                    env=self.env(),
                )
                self.assertEqual((p.returncode, p.stdout), (2, ""))

    def test_the_help_names_the_exit_statuses(self) -> None:
        p = self.brief("--help")
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertIn("exit status:", p.stdout)


if __name__ == "__main__":
    unittest.main()
