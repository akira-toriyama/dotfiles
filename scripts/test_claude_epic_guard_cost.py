"""claude-epic-guard: the CPU time of the longest commands, inside the hook's timeout.

The hook has 30 s. These commands are built to cost the most, and versions of the hook
that were too slow for them are named at each test.

The limits are CPU seconds, not seconds on the clock. On a loaded Mac the hook waits for
a core, and a limit on the clock failed there with nothing wrong: at a load average of
72, a command that uses 4.0 s of CPU time went over its 20 s. Each limit is above what
the command takes on an efficiency core, which needs 2.5 to 4 times the CPU time of a
performance core, and below the limit on the clock that it replaces. A hook that hangs
uses no CPU: the HANG of the harness ends it.
"""

from __future__ import annotations

import unittest

from claude_epic_guard_harness import bash

CALL = "furrow epic done e-1"


class LongCommandsStayInsideTheTimeout(unittest.TestCase):
    def assert_asks_within(self, cpu_seconds: float, command: str) -> None:
        got = bash(command)
        self.assertEqual(got.decision, "ask")
        self.assertLess(got.cpu, cpu_seconds)

    def test_a_long_command_stays_inside_the_hook_timeout(self) -> None:
        """reduce で出力を状態に溜めた版は 100000 字に 21 秒、130000 字で 30 秒の
        timeout を超えた。1 字ずつ出す foreach は長さに比例する。"""
        body = "\n".join(
            f"line {i}: it's text, not furrow epic done" for i in range(4500)
        )
        command = f"cat > notes.md <<'EOF'\n{body}\nEOF\n{CALL}"
        self.assertGreater(len(command), 190_000)
        self.assert_asks_within(16, command)

    def test_a_stack_deeper_than_the_cap_falls_back(self) -> None:
        nest = '"$(echo ' * 300
        self.assert_asks_within(2, f"echo {nest}\n{CALL}")

    def test_marker_characters_and_heredoc_runs_stay_inside_the_timeout(self) -> None:
        """U+0001 を gsub で置き換えた版は 56000 字に 14 秒。1 行に並んだ heredoc を
        shell の語ごとに全部なめた版は、数の 2 乗の時間がかかった。"""
        for command in (
            "\u0001" * 80_000 + f"; {CALL}",
            "sh <<E | " * 8_000 + f"true\n{CALL}",
        ):
            with self.subTest(length=len(command)):
                self.assert_asks_within(11, command)


if __name__ == "__main__":
    unittest.main()
