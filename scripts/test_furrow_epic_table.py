"""Fixture tests for furrow-epic-table.

What is pinned:
  1. the table: header, one row per epic in furrow's order, ▶ on an epic in
     the active lane, finished/total, the icebox members counted per epic (an
     unfiled icebox task, whose `epic` is null, counts nowhere), （常設） on
     an epic in the standing lane, `|` in a title escaped. Which lanes those
     are comes from `furrow board`, never from a lane's name
  2. -r and --all-repos reach `furrow epic ls` verbatim, and neither means no
     scope; the icebox read is the whole board (`--all-repos`) whatever they
     say, because 進捗 counts an epic's members there
  3. a failing furrow read → exit 1, no table, furrow's stderr passed on;
     furrow missing → exit 1 with a message, not a traceback

furrow is a stub first on PATH: the real one would read this machine's board.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_furrow-epic-table"

# Logs each call's argv as [a][b]… so an empty argument stays visible.
STUB = """#!/bin/sh
for a in "$@"; do printf '[%s]' "$a"; done >>"$STUB_LOG"
echo >>"$STUB_LOG"
if [ "${STUB_FAIL:-}" = "$1" ]; then
  echo '{"error":{"kind":"validation","message":"stub refused"}}' >&2
  echo '[]'
  exit 2
fi
case $1 in
epic) cat "$STUB_DIR/epics.json" ;;
board) cat "$STUB_DIR/board.json" ;;
*) cat "$STUB_DIR/icebox.json" ;;
esac
"""

BOARD = {"epic_active_lane": "active", "epic_standing_lane": "standing"}
EPICS = [
    {
        "id": "e-zz01",
        "title": "新 Mac 再現",
        "lane": "active",
        "progress": {"finished": 3, "total": 5},
    },
    {
        "id": "e-aa02",
        "title": "a | b",
        "lane": "someday",
        "progress": {"finished": 0, "total": 2},
    },
    {
        "id": "e-mm03",
        "title": "requests",
        "lane": "standing",
        "progress": {"finished": 42, "total": 43},
    },
]
ICEBOX = [
    {"id": "t-0001", "epic": "e-zz01", "lane": "icebox"},
    {"id": "t-0002", "epic": "e-mm03", "lane": "icebox"},
    {"id": "t-0003", "epic": None, "lane": "icebox"},
    {"id": "t-0004", "epic": "e-zz01", "lane": "icebox"},
]
TABLE = """\
| | id | 進捗 | icebox | タイトル |
|---|---|---|---|---|
| ▶ | e-zz01 | 3/5 | 2 | 新 Mac 再現 |
| | e-aa02 | 0/2 | 0 | a \\| b |
| | e-mm03 | 42/43 | 1 | requests（常設） |
"""


class StubbedFurrow(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        stub = self.dir / "furrow"
        stub.write_text(STUB)
        stub.chmod(0o755)
        self.answer("epics.json", EPICS)
        self.answer("icebox.json", ICEBOX)
        self.answer("board.json", BOARD)
        self.log = self.dir / "calls.log"

    def answer(self, name: str, value: object) -> None:
        (self.dir / name).write_text(
            json.dumps(value, ensure_ascii=False), encoding="utf-8"
        )

    def run_table(
        self, *args: str, fail: str = "", path: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        env = {
            "PATH": path or os.pathsep.join([str(self.dir), "/usr/bin", "/bin"]),
            "STUB_DIR": str(self.dir),
            "STUB_LOG": str(self.log),
            "STUB_FAIL": fail,
        }
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            encoding="utf-8",
            check=False,
            env=env,
        )

    def calls(self) -> list[str]:
        return self.log.read_text().splitlines() if self.log.exists() else []


class Table(StubbedFurrow):
    def test_the_sample_board_prints_the_table(self) -> None:
        p = self.run_table()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout, TABLE)

    def test_the_board_names_the_lanes(self) -> None:
        renamed = {"active": "now", "someday": "active", "standing": "forever"}
        self.answer(
            "epics.json", [e | {"lane": renamed[str(e["lane"])]} for e in EPICS]
        )
        self.answer(
            "board.json", {"epic_active_lane": "now", "epic_standing_lane": "forever"}
        )
        self.assertEqual(self.run_table().stdout, TABLE)

    def test_a_board_without_a_standing_lane_marks_no_epic_as_standing(self) -> None:
        self.answer("epics.json", [e | {"lane": ""} for e in EPICS])
        self.answer("board.json", BOARD | {"epic_standing_lane": ""})
        out = self.run_table().stdout
        self.assertEqual(len(out.splitlines()), 2 + len(EPICS))
        self.assertNotIn("常設", out)


class Scope(StubbedFurrow):
    def test_r_picks_the_epics_and_the_icebox_read_is_board_wide(self) -> None:
        rest = ["[ls][--lane][icebox][--json][--all-repos]", "[board][--json]"]
        cases = {
            (): ["[epic][ls][--json]", *rest],
            ("-r", "akira-toriyama/dotfiles"): [
                "[epic][ls][--json][-r][akira-toriyama/dotfiles]",
                *rest,
            ],
            ("--all-repos",): ["[epic][ls][--json][--all-repos]", *rest],
            ("-r", "glyph", "-r", "pare"): [
                "[epic][ls][--json][-r][glyph][-r][pare]",
                *rest,
            ],
        }
        for args, want in cases.items():
            with self.subTest(args=args):
                self.log.unlink(missing_ok=True)
                p = self.run_table(*args)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual(self.calls(), want)


class Failure(StubbedFurrow):
    def test_a_failing_read_exits_1_with_furrow_stderr(self) -> None:
        # The stub prints [] before failing: the exit status decides, not stdout.
        for read in ("epic", "ls", "board"):
            with self.subTest(failing=read):
                p = self.run_table(fail=read)
                self.assertEqual(p.returncode, 1)
                self.assertEqual(p.stdout, "")
                self.assertIn("stub refused", p.stderr)

    def test_a_missing_furrow_exits_1_without_a_traceback(self) -> None:
        empty = self.dir / "empty"
        empty.mkdir()
        p = self.run_table(path=os.pathsep.join([str(empty), "/usr/bin", "/bin"]))
        self.assertEqual(p.returncode, 1)
        self.assertEqual(p.stdout, "")
        self.assertIn("furrow", p.stderr)
        self.assertNotIn("Traceback", p.stderr)


if __name__ == "__main__":
    unittest.main()
