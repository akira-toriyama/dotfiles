"""Tests for the claude-quota-note SessionStart hook.

The hook never reads the real ~/.claude.json: CLAUDE_QUOTA_FILE injects a
fixture and CLAUDE_QUOTA_NOW the clock, and the tests pin the shape of the one
output line and the fail-open contract. --live runs against a fake `claude`
first on PATH.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any

SCRIPT = (
    Path(__file__).resolve().parent.parent
    / "chezmoi"
    / "dot_local"
    / "bin"
    / "executable_claude-quota-note"
)

# 2026-09-24T08:00:00Z — a fixed "now" so the age arithmetic is exact.
NOW = 1_790_236_800
HOUR = 3600
DAY = 24 * HOUR

# The window the inside-window fixtures describe: it resets 2026-09-26T21:59:59Z,
# so day 1 starts 2026-09-19T21:59:59Z and NOW falls on day 5.
RESETS_AT = "2026-09-26T21:59:59.000000+00:00"
RESET = 1_790_459_999
DAY_1 = RESET - 7 * DAY

SYSTEM_PATH = "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"


def run_hook(
    payload: object | str | None,
    *,
    now: int | str | None = None,
    args: tuple[str, ...] = (),
    fake_claude: str | None = None,
    env_extra: dict[str, str] | None = None,
) -> str:
    with tempfile.TemporaryDirectory() as d:
        env = {"HOME": d, "PATH": SYSTEM_PATH}
        if payload is not None:
            f = Path(d) / "claude.json"
            f.write_text(
                payload if isinstance(payload, str) else json.dumps(payload),
                encoding="utf-8",
            )
            env["CLAUDE_QUOTA_FILE"] = str(f)
        if now is not None:
            env["CLAUDE_QUOTA_NOW"] = str(now)
        if fake_claude is not None:
            bindir = Path(d) / "fakebin"
            bindir.mkdir()
            exe = bindir / "claude"
            exe.write_text(fake_claude, encoding="utf-8")
            exe.chmod(0o755)
            env["PATH"] = f"{bindir}:{SYSTEM_PATH}"
        env.update(env_extra or {})
        proc = subprocess.run(
            ["bash", str(SCRIPT), *args],
            env=env,
            capture_output=True,
            text=True,
            check=True,  # the fail-open contract: exit 0 on every input
        )
        return proc.stdout


def fixture(
    weekly: float,
    fable: float,
    *,
    resets_at: str | None = None,
    fetched_ms: int | None = None,
) -> dict[str, object]:
    weekly_all: dict[str, Any] = {"kind": "weekly_all", "percent": weekly}
    fable_scoped: dict[str, Any] = {
        "kind": "weekly_scoped",
        "percent": fable,
        "scope": {"model": {"display_name": "Fable"}},
    }
    if resets_at is not None:
        weekly_all["resets_at"] = resets_at
        fable_scoped["resets_at"] = resets_at
    cache: dict[str, Any] = {"utilization": {"limits": [weekly_all, fable_scoped]}}
    if fetched_ms is not None:
        cache["fetchedAtMs"] = fetched_ms
    return {"cachedUsageUtilization": cache}


class QuotaNote(unittest.TestCase):
    def test_fable_behind_warns(self) -> None:
        out = run_hook(fixture(weekly=62, fable=48))
        self.assertIn("quota: Weekly 62% / Fable 48%", out)
        self.assertIn("Fable 遅行", out)

    def test_invariant_holding_notes_target(self) -> None:
        out = run_hook(fixture(weekly=40, fable=55))
        self.assertIn("quota: Weekly 40% / Fable 55%", out)
        self.assertIn("不変条件充足", out)

    def test_missing_file_is_silent(self) -> None:
        self.assertEqual(run_hook(None), "")

    def test_unexpected_schema_is_silent(self) -> None:
        self.assertEqual(run_hook({"cachedUsageUtilization": {}}), "")

    def test_broken_json_is_silent(self) -> None:
        self.assertEqual(run_hook("not-json{{"), "")


class QuotaNoteFreshness(unittest.TestCase):
    """The cache is what Claude Code saw at its last usage fetch, not a live
    read. Past the window's resets_at the numbers are last week's by
    definition — the 2026-09-24 misroute (t-kk92) read a 7-day-old
    "Fable 100%" as current."""

    def test_past_window_reset_is_stale_not_numbers(self) -> None:
        out = run_hook(
            fixture(
                weekly=99,
                fable=100,
                resets_at="2026-09-19T21:59:59.669466+00:00",
                fetched_ms=1_789_604_112_762,  # 2026-09-17T00:15:12Z
            ),
            now=NOW,
        )
        self.assertIn("quota: stale", out)
        self.assertIn("reset 2026-09-19T21:59:59Z", out)
        self.assertIn("fetched 2026-09-17T00:15:12Z", out)
        self.assertIn("run claude-quota-note --live", out)
        self.assertNotIn("Weekly", out)
        self.assertNotIn("100%", out)
        self.assertNotIn("stop line", out)

    def test_inside_window_carries_fetch_age_in_hours(self) -> None:
        out = run_hook(
            fixture(
                weekly=62,
                fable=48,
                resets_at=RESETS_AT,
                fetched_ms=(NOW - 3 * HOUR) * 1000,
            ),
            now=NOW,
        )
        self.assertIn("quota: Weekly 62% / Fable 48% (fetched 3h ago)", out)
        self.assertIn("Fable 遅行", out)
        self.assertNotIn("stale", out)

    def test_inside_window_age_switches_to_days_at_48h(self) -> None:
        out = run_hook(
            fixture(
                weekly=40,
                fable=55,
                resets_at=RESETS_AT,
                fetched_ms=(NOW - 5 * DAY) * 1000,
            ),
            now=NOW,
        )
        self.assertIn("quota: Weekly 40% / Fable 55% (fetched 5d ago)", out)

    def test_unparseable_reset_falls_open_to_numbers(self) -> None:
        out = run_hook(
            fixture(weekly=62, fable=48, resets_at="soon", fetched_ms=NOW * 1000),
            now=NOW,
        )
        self.assertIn("quota: Weekly 62% / Fable 48% (fetched 0h ago)", out)
        self.assertNotIn("stale", out)
        self.assertNotIn("stop line", out)

    def test_no_freshness_fields_prints_numbers_unchanged(self) -> None:
        out = run_hook(fixture(weekly=62, fable=48), now=NOW)
        self.assertEqual(
            out,
            "quota: Weekly 62% / Fable 48%"
            " — Fable 遅行（不変条件 Fable% ≥ Weekly% 割れ・委譲の敷居を下げる）\n",
        )

    def test_garbage_clock_is_silent(self) -> None:
        self.assertEqual(run_hook(fixture(weekly=62, fable=48), now="abc"), "")


class QuotaNoteStopLine(unittest.TestCase):
    """The day's Weekly stop line (global CLAUDE.md 「Model operations」, user
    decision 2026-12-03): 80% on days 1–3, 95% from day 4, crossed only above
    it. Day 1 is the first 24 hours after resets_at − 7 days."""

    def line(self, weekly: float, now: int) -> str:
        return run_hook(fixture(weekly, 99, resets_at=RESETS_AT), now=now)

    def test_day_1_starts_at_the_window_start(self) -> None:
        self.assertIn("— day 1, stop line 80%: not crossed", self.line(10, DAY_1))

    def test_day_3_ends_one_second_before_day_4(self) -> None:
        self.assertIn("day 3, stop line 80%", self.line(10, DAY_1 + 3 * DAY - 1))
        self.assertIn("day 4, stop line 95%", self.line(10, DAY_1 + 3 * DAY))

    def test_day_7_keeps_the_95_line(self) -> None:
        self.assertIn("day 7, stop line 95%", self.line(10, RESET - 1))

    def test_days_1_to_3_cross_only_above_80(self) -> None:
        self.assertIn("stop line 80%: not crossed", self.line(80, DAY_1 + DAY))
        self.assertIn(
            "— day 2, stop line 80%: crossed (start no new work) —",
            self.line(81, DAY_1 + DAY),
        )

    def test_day_4_on_crosses_only_above_95_and_lets_small_work_start(self) -> None:
        self.assertIn("stop line 95%: not crossed", self.line(95, NOW))
        self.assertIn(
            "— day 5, stop line 95%: crossed (start no fan-out and no work"
            " spanning sessions; small work may start until 100%) —",
            self.line(96, NOW),
        )

    def test_the_clause_sits_between_the_numbers_and_the_invariant(self) -> None:
        out = run_hook(
            fixture(62, 48, resets_at=RESETS_AT, fetched_ms=(NOW - 3 * HOUR) * 1000),
            now=NOW,
        )
        self.assertEqual(
            out,
            "quota: Weekly 62% / Fable 48% (fetched 3h ago)"
            " — day 5, stop line 95%: not crossed"
            " — Fable 遅行（不変条件 Fable% ≥ Weekly% 割れ・委譲の敷居を下げる）\n",
        )

    def test_a_reset_more_than_7_days_ahead_leaves_the_day_out(self) -> None:
        out = self.line(10, DAY_1 - 1)
        self.assertIn("quota: Weekly 10% / Fable 99%", out)
        self.assertNotIn("stop line", out)


FAKE_REFRESH = """#!/bin/sh
pwd > "$FAKE_LOG"
for a in "$@"; do printf '[%s]\\n' "$a" >> "$FAKE_LOG"; done
cat "$FAKE_PAYLOAD" > "$CLAUDE_QUOTA_FILE"
"""


class QuotaNoteLive(unittest.TestCase):
    """--live refreshes the cache with a headless /usage, then prints the line
    from the refreshed cache. A read that fails or hangs is reported, and the
    cached line still follows."""

    def test_the_line_comes_from_the_refreshed_cache(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "args.log"
            fresh = Path(d) / "fresh.json"
            now = DAY_1 + DAY
            fresh.write_text(
                json.dumps(fixture(81, 90, resets_at=RESETS_AT, fetched_ms=now * 1000)),
                encoding="utf-8",
            )
            out = run_hook(
                fixture(
                    40, 50, resets_at=RESETS_AT, fetched_ms=(now - 5 * HOUR) * 1000
                ),
                now=now,
                args=("--live",),
                fake_claude=FAKE_REFRESH,
                env_extra={"FAKE_LOG": str(log), "FAKE_PAYLOAD": str(fresh)},
            )
            self.assertEqual(
                out,
                "quota: Weekly 81% / Fable 90% (fetched 0h ago)"
                " — day 2, stop line 80%: crossed (start no new work)"
                " — 不変条件充足（目標: 約 4 日で Fable 週枠 100%）\n",
            )
            cwd, *argv = log.read_text(encoding="utf-8").splitlines()

        self.assertTrue(cwd.endswith("/.cache/claude-quota-note"), cwd)
        self.assertEqual(argv[:2], ["[-p]", "[/usage]"])
        # No settings: the nested session must not run this SessionStart hook
        # again, nor any other.
        self.assertIn("[--setting-sources]", argv)
        self.assertEqual(argv[argv.index("[--setting-sources]") + 1], "[]")
        self.assertIn("[--no-session-persistence]", argv)
        self.assertIn("[--strict-mcp-config]", argv)

    def test_a_failed_read_is_reported_and_the_cache_follows(self) -> None:
        out = run_hook(
            fixture(40, 50, resets_at=RESETS_AT),
            now=NOW,
            args=("--live",),
            fake_claude="#!/bin/sh\nexit 1\n",
        )
        first, second = out.splitlines()
        self.assertEqual(first, "quota: live read failed — the line below is the cache")
        self.assertTrue(second.startswith("quota: Weekly 40% / Fable 50%"), second)

    def test_an_exit_0_that_leaves_the_cache_alone_is_a_failed_read(self) -> None:
        # Through a dead proxy a headless /usage exits 0 and prints the cached
        # numbers as current, without touching fetchedAtMs (measured
        # 2026-12-03).
        out = run_hook(
            fixture(40, 50, resets_at=RESETS_AT, fetched_ms=(NOW - 5 * HOUR) * 1000),
            now=NOW,
            args=("--live",),
            fake_claude="#!/bin/sh\nexit 0\n",
        )
        first, second = out.splitlines()
        self.assertEqual(first, "quota: live read failed — the line below is the cache")
        self.assertIn("(fetched 5h ago)", second)

    def test_no_claude_on_path_is_a_failed_read(self) -> None:
        out = run_hook(fixture(40, 50), args=("--live",))
        self.assertTrue(out.startswith("quota: live read failed"), out)
        self.assertIn("quota: Weekly 40% / Fable 50%", out)

    def test_a_hung_read_is_killed_at_the_deadline(self) -> None:
        start = time.monotonic()
        out = run_hook(
            fixture(40, 50),
            args=("--live",),
            fake_claude="#!/bin/sh\nexec sleep 30\n",
            env_extra={"CLAUDE_QUOTA_LIVE_DEADLINE": "1"},
        )
        self.assertLess(time.monotonic() - start, 10)
        first, second = out.splitlines()
        self.assertEqual(
            first, "quota: live read timed out — the line below is the cache"
        )
        self.assertTrue(second.startswith("quota: Weekly 40% / Fable 50%"), second)

    def test_the_hook_mode_never_starts_claude(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "args.log"
            run_hook(
                fixture(40, 50),
                fake_claude=FAKE_REFRESH,
                env_extra={"FAKE_LOG": str(log), "FAKE_PAYLOAD": os.devnull},
            )
            self.assertFalse(log.exists())


if __name__ == "__main__":
    unittest.main()
