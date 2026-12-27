"""Fixture tests for claude-tell-pending (SessionStart hook).

What is pinned:
  1. the rows: the items of the list below `### 人間に伝えること` in every open
     epic, up to the next heading or the text after the list
  2. which rows count: a row with a destination is left out, an arrow in the
     text of a row that is marked as pending does not settle it, and a doubtful
     form is shown
  3. who gets it: a lead in the checkouts; not a pane teammate, a headless
     session, a subagent or a session elsewhere. By hand nobody is asked
  4. the size: the rows are cut until the output fits what Claude Code hands
     over, and are counted when no width fits
  5. fail-open: no jq, no ps, no board, invalid stdin → no output, exit 0; an
     epic whose file is not JSON is left out alone
  6. the rows of one epic: in full and alone, and what cannot be read is an error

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

HEADING = "### 人間に伝えること"
CAP = 10_000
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
        (self.board / "bodies").mkdir()

    def epic(
        self, id: str, *lines: str, closed: str | None = None, title: str = "a title"
    ) -> None:
        shard = {"id": id, "title": title, "closed": closed}
        (self.board / "epics" / f"{id}.json").write_text(
            json.dumps(shard, indent=2), encoding="utf-8"
        )
        (self.board / "bodies" / f"{id}.md").write_text(
            "\n".join(("# body", "", "- not a row", "", *lines)) + "\n",
            encoding="utf-8",
        )

    def run_hook(
        self,
        *args: str,
        stdin: str | None = None,
        parent: str = LEAD,
        path: str | None = None,
        **payload: Any,
    ) -> subprocess.CompletedProcess[str]:
        fields = {"source": "startup", "cwd": str(self.root / "quern"), **payload}
        return subprocess.run(
            ["/bin/bash", str(SCRIPT), *(args or ("--session-start",))],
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


class Rows(Hook):
    def test_the_rows_stand_under_the_id_and_the_title_of_their_epic(self) -> None:
        self.epic("e-aaaa", HEADING, "", "- バグ: one", "- 要望: two", title="quern: x")
        self.epic("e-bbbb", HEADING, "- 聞く: three", title="glyph: y")
        self.assertEqual(
            self.shown(self.run_hook()),
            "e-aaaa  quern: x\n- バグ: one\n- 要望: two\n\n"
            "e-bbbb  glyph: y\n- 聞く: three",
        )

    def test_a_closed_epic_and_one_without_the_section_are_left_out(self) -> None:
        self.epic("e-aaaa", HEADING, "- one", closed="2026-12-27T00:00:00Z")
        self.epic("e-bbbb", "## 経過", "- two")
        self.epic("e-cccc", f"see `{HEADING}`", "- three")
        self.assertSilent(self.run_hook())

    def test_the_section_ends_at_the_next_heading(self) -> None:
        for heading in ("## 経過", "### 決定", "# x"):
            with self.subTest(heading=heading):
                self.epic("e-aaaa", HEADING, "- one", heading, "- two")
                self.assertEqual(self.shown(self.run_hook()), "e-aaaa  a title\n- one")

    def test_the_section_ends_at_text_below_the_list(self) -> None:
        self.epic("e-aaaa", HEADING, "- one", "", "（2026-12-25 に書いた）", "- two")
        self.assertEqual(self.shown(self.run_hook()), "e-aaaa  a title\n- one")

    def test_text_between_the_heading_and_the_list_is_no_end(self) -> None:
        self.epic("e-aaaa", HEADING, "", "最後の報告で出す。", "", "- one")
        self.assertEqual(self.shown(self.run_hook()), "e-aaaa  a title\n- one")

    def test_the_items_of_a_numbered_list_are_rows(self) -> None:
        self.epic("e-aaaa", HEADING, "1. one", "2. （聞いた → 採る）two", "10. three")
        self.assertEqual(self.shown(self.run_hook()), "e-aaaa  a title\n- one\n- three")

    def test_an_indented_line_belongs_to_the_row_above_it(self) -> None:
        self.epic(
            "e-aaaa",
            *(HEADING, "- one", "  more", "", "  - deeper", "- two", "  → [[t-aaaa]]"),
            *("- three",),
        )
        self.assertEqual(
            self.shown(self.run_hook()),
            "e-aaaa  a title\n- one more - deeper\n- three",
        )


class Destination(Hook):
    def test_a_row_with_a_destination_is_left_out(self) -> None:
        for row in (
            "- バグ: x。 → [[t-aaaa]]（dotfiles/requests）",
            "- 要望: x → task なし: 設計どおり",
            "- （伝えた → 決定 4〜9）x",
            "- （伝えた、task なし）x",
            "- （聞いた → 採る、[[t-aaaa]]）x",
            "- 伝え済み（task なし、[[t-aaaa]] で決める）: x",
        ):
            with self.subTest(row=row):
                self.epic("e-aaaa", HEADING, row)
                self.assertSilent(self.run_hook())

    def test_a_row_without_one_is_shown(self) -> None:
        for row in (
            "- （行き先なし）バグ（[[t-aaaa]]）: x",
            "- （聞いた、12-27 14:33。答え待ち）[[t-aaaa]]: x",
            "- （伝えた、12-27 14:25。人間が打つ）[[t-aaaa]]: x",
            "- 要望（pare、[[t-aaaa]] の本文）: x。推奨: task なし（次でよい）",
            "- 無しで済むかを聞く: x",
        ):
            with self.subTest(row=row):
                self.epic("e-aaaa", HEADING, row)
                self.assertEqual(self.shown(self.run_hook()), f"e-aaaa  a title\n{row}")

    def test_an_arrow_after_a_pending_mark_settles_nothing(self) -> None:
        row = "- （行き先なし）バグ: `a → b` の順が逆になる"
        self.epic("e-aaaa", HEADING, row)
        self.assertEqual(self.shown(self.run_hook()), f"e-aaaa  a title\n{row}")

    def test_an_empty_section_has_no_row(self) -> None:
        for row in ("- 無し。", "- 無し", "- なし（12-27）", "- 無し。5 件は伝えた"):
            with self.subTest(row=row):
                self.epic("e-aaaa", HEADING, row)
                self.assertSilent(self.run_hook())


class Audience(Hook):
    def setUp(self) -> None:
        super().setUp()
        self.epic("e-aaaa", HEADING, "- one")

    def test_a_lead_gets_the_rows_however_the_session_started(self) -> None:
        for source in ("startup", "resume", "clear", "compact"):
            with self.subTest(source=source):
                self.assertIn("- one", self.run_hook(source=source).stdout)

    def test_the_checkouts_are_the_root_and_what_is_below_it(self) -> None:
        for cwd in (f"{self.root}", f"{self.root}/projects"):
            with self.subTest(cwd=cwd):
                self.assertIn("- one", self.run_hook(cwd=cwd).stdout)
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
        self.assertEqual(self.shown(p), "e-aaaa  a title\n- one")


class Size(Hook):
    def test_a_long_row_is_cut_by_characters(self) -> None:
        self.epic("e-aaaa", HEADING, "- " + "あ" * 238, "- " + "い" * 239)
        self.assertEqual(
            self.shown(self.run_hook()),
            "e-aaaa  a title\n- " + "あ" * 238 + "\n- " + "い" * 238 + "…",
        )

    def test_many_rows_are_cut_further_and_none_is_left_out(self) -> None:
        for count in (45, 70, 150):
            with self.subTest(count=count):
                rows = [f"- {n:03} " + "あ" * 300 for n in range(count)]
                self.epic("e-aaaa", HEADING, *rows)
                p = self.run_hook()
                self.assertLess(len(p.stdout), CAP)
                got = self.shown(p).splitlines()[1:]
                self.assertEqual([r[:5] for r in got], [r[:5] for r in rows])

    def test_rows_that_fit_at_no_width_are_counted(self) -> None:
        self.epic("e-aaaa", HEADING, *["- " + "あ" * 300] * 400)
        self.epic("e-bbbb", HEADING, "- one")
        p = self.run_hook()
        self.assertLess(len(p.stdout), CAP)
        self.assertEqual(
            self.shown(p), "- e-aaaa  a title: 400 行\n- e-bbbb  a title: 1 行"
        )


class Checkout(Hook):
    def test_the_output_names_the_last_commit_of_the_board(self) -> None:
        self.epic("e-aaaa", HEADING, "- one")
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
        self.epic("e-aaaa", HEADING, "- one")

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

    def test_an_epic_that_cannot_be_read_leaves_the_others(self) -> None:
        """A shard holds conflict markers while a sync is in conflict."""
        self.epic("e-bbbb", HEADING, "- two")
        self.epic("e-cccc", HEADING, "- three")
        (self.board / "epics" / "e-aaaa.json").write_text("<<<<<<< x\n{}\n")
        (self.board / "epics" / "e-bbbb.json").unlink()
        self.assertEqual(self.shown(self.run_hook()), "e-cccc  a title\n- three")


class OneEpic(Hook):
    def test_its_pending_rows_in_full(self) -> None:
        long = "- " + "あ" * 300
        self.epic("e-aaaa", HEADING, long, "- x → [[t-aaaa]]", "- one", "  more")
        self.epic("e-bbbb", HEADING, "- two")
        p = self.run_hook("e-aaaa")
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertEqual(p.stdout, f"{long}\n- one more\n")

    def test_no_row_and_no_section_print_nothing(self) -> None:
        for lines in ((HEADING, "- 無し。"), ("## 経過", "- one")):
            with self.subTest(lines=lines):
                self.epic("e-aaaa", *lines)
                self.assertSilent(self.run_hook("e-aaaa"))

    def test_what_cannot_be_read_is_an_error(self) -> None:
        self.epic("e-aaaa", HEADING, "- one")
        for args, path in ((("e-zzzz",), None), (("e-aaaa",), str(self.tmp))):
            with self.subTest(args=args, path=path):
                p = self.run_hook(*args, path=path)
                self.assertNotEqual(p.returncode, 0)
                self.assertEqual(p.stdout, "")
                self.assertNotEqual(p.stderr, "")


if __name__ == "__main__":
    unittest.main()
