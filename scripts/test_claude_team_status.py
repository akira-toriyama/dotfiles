"""Tests for claude-team-status.

What is pinned:
  1. one line per teammate, in the order of the config: working, idle, a
     question on the lead's screen, a question in the pane, a dead process
  2. a prompt that a teammate only quotes is no prompt, and an input box whose
     upper border is damaged is no question
  3. the exit status: 0 quiet, 1 unreadable, 2 usage, 3 the human is needed
  4. an unreadable team is never "no teammates": a config that is missing or of
     another shape, a pane that the config does not name, a tmux or ps that
     refuses or is missing. The Bash sandbox is named only inside it
  5. the second read counts, and `--wait` ends on a question, on the last
     teammate's end and on its deadline
  6. a teammate that Claude Code is still starting ends neither, and one that
     never gets its `isActive` is a config of another shape
  7. the usage: `--wait` ends at a mark, Fable's share counts only for a teammate
     on Fable, and a question goes first
  8. an unreadable usage is never "there is room": it says why, leaves the answer
     about the team as it is, and ends `--wait` after three times

ps, tmux, furrow and claude are stubs first on PATH. The screens are what Claude Code
2.1.357 drew on 2026-12-24, with shorter rules. The damaged name is from 2.1.358,
2026-12-28.
"""

from __future__ import annotations

import functools
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-team-status"

LEAD = 4242
SOCKET = f"claude-swarm-{LEAD}"

# Every process of the test sits under the lead.
PS_STUB = """#!/bin/sh
[ -z "${STUB_PS_FAILS:-}" ] || { echo 'ps: Operation not permitted' >&2; exit 1; }
cat "$STUB/ps"
"""

# list-panes answers from the first line of `panes`, and drops it while another
# follows: one line per read, its panes split by ";". The word `none` is a server
# that has ended, `refused` one that the sandbox blocks.
TMUX_STUB = """#!/bin/bash
printf '%s ' "$@" >>"$STUB/tmux"; echo >>"$STUB/tmux"
if [ "$3" = list-panes ]; then
  line=$(head -n 1 "$STUB/panes")
  [ "$(wc -l <"$STUB/panes")" -le 1 ] || sed -i.bak 1d "$STUB/panes"
  case $line in
  none) echo "no server running on /private/tmp/tmux-501/$2" >&2; exit 1 ;;
  refused) echo 'error connecting to x (Operation not permitted)' >&2; exit 1 ;;
  *) tr ';' '\\n' <<<"$line" ;;
  esac
else
  cat "$STUB/screen${6#%}"
fi
"""

FURROW_STUB = """#!/bin/sh
echo "$FURROW_DIR $*" >>"$STUB/furrow"
[ -z "${STUB_FURROW_FAILS:-}" ] || { echo 'no board' >&2; exit 2; }
cat "$STUB/lanes"
"""

# `/usage` puts the file `renewed` in the place of Claude Code's own.
CLAUDE_STUB = """#!/bin/sh
echo "$*" >>"$STUB/claude.log"
[ -z "${STUB_CLAUDE_FAILS:-}" ] || { echo 'Connection error.' >&2; exit 1; }
[ ! -e "$STUB/renewed" ] || cp "$STUB/renewed" "$CLAUDE_CONFIG_DIR/.claude.json"
"""

IN_SANDBOX = {"SANDBOX_RUNTIME": "1"}

NOBODY = "no teammates\n\nusage  week 50.5%  Fable 10%  resets 12-27 07:00\n"

RULE = "─" * 60
TOP = """
 ▐▛███▛█   Claude Code v2.1.357
▝▜██████▀  Opus 5.6 · Claude Ultra

› Message from @team-lead (ctrl+o to expand)
"""


def box(name: str, footer: str = "") -> str:
    """The input box, with the footer below it."""
    label = f" @{name} ─"
    border = RULE[: -len(label)] + label
    return f"{border}\n❯ \n{RULE}\n  ⏵⏵ auto mode on (shift+tab to cycle){footer}\n"


def working(name: str) -> str:
    return TOP + "✽ Determining… (26s)\n\n" + box(name, " · esc to interrupt")


def idle(name: str) -> str:
    return TOP + "⏺ ok\n\n✻ Brewed for 4s · done 11:03\n\n" + box(name)


def asks_lead(name: str) -> str:
    return f"""{TOP}
  Running the rehearsal command expected to fail
  ⎿  $ furrow epic done e-zzzz
╭{"─" * 58}╮
│ · Waiting for team lead approval                         │
│                                                          │
│ ⏺ @{name}                                            │
│                                                          │
│ Tool:    Bash                                            │
│ Action:  Run the rehearsal command expected to fail      │
│                                                          │
│ Permission request sent to team "session-ff3fb5b1" leader│
╰{"─" * 58}╯

""" + box(name, " · esc to interrupt")


TRUST = f"""{TOP}
  Calling 1 tool, running 1 shell command…

{RULE}
 Claude Code wants to use a worktree of:

 /repos/probe

 You haven't trusted this repository. Is this a directory you created?

 ❯ No, don't use it
   Yes, trust this repository

 enter to confirm · esc to cancel
"""


def wrapped(screen: str, name: str) -> str:
    """`screen` with the end of a colour sequence as text in the border.

    It pushes as many characters into the row of the prompt, where the prompt
    hides the first two.
    """
    label = f" @{name} ─"
    border = RULE[: -len(label)] + "8;38;5;16m" + label
    rest = "❯ " + border[len(RULE) + 2 :]
    return screen.replace(box(name)[: len(RULE) + 3], f"{border[: len(RULE)]}\n{rest}")


def indented(text: str) -> str:
    """Text as Claude Code shows it when a teammate prints or quotes it."""
    return "".join(f"     {line}\n" for line in text.splitlines())


def member(name: str, pane: str, active: Any = True) -> dict[str, Any]:
    return {
        "agentId": f"{name}@session-aaaaaaaa",
        "name": name,
        "tmuxPaneId": pane,
        "isActive": active,
    }


def new_member(name: str, pane: str = "", age: float = 0) -> dict[str, Any]:
    """A teammate that joined `age` seconds ago and has no isActive yet."""
    entry = member(name, pane)
    del entry["isActive"]
    return {**entry, "joinedAt": int((time.time() - age) * 1000)}


def config(*members: dict[str, Any], pid: int = LEAD, at: int = 1) -> dict[str, Any]:
    # The lead's own entry has no isActive.
    lead = {"agentId": "team-lead@x", "name": "team-lead", "tmuxPaneId": "leader"}
    return {
        "leadAgentId": "team-lead@x",
        "leadProcess": {"pid": pid, "claimedAt": at},
        "members": [lead, *members],
    }


def usage(week: Any, fable: float | None = 10, age: float = 0) -> str:
    """What ~/.claude.json holds `age` seconds after Claude Code read the usage."""
    limits = [{"kind": "weekly_all", "scope": None, "percent_precise": week}]
    if fable is not None:
        scope = {"model": {"id": None, "display_name": "Fable"}, "surface": None}
        limits.append(
            {"kind": "weekly_scoped", "scope": scope, "percent_precise": fable}
        )
    for limit in limits:
        limit["resets_at"] = "2026-12-26T22:00:00+00:00"
    cache = {
        "fetchedAtMs": int((time.time() - age) * 1000),
        "utilization": {"limits": limits},
    }
    return json.dumps({"cachedUsageUtilization": cache})


class Fixture(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bindir = self.root / "bin"
        self.bindir.mkdir()
        self.stub("ps", PS_STUB)
        self.stub("tmux", TMUX_STUB)
        self.stub("furrow", FURROW_STUB)
        self.stub("claude", CLAUDE_STUB)
        (self.root / "claude").mkdir()
        self.usage_file = self.root / "claude" / ".claude.json"
        self.usage_file.write_text(usage(50.5), encoding="utf-8")
        self.write("ps", f"{os.getpid()} {LEAD}\n{LEAD} 7\n7 1\n1 0\n")
        self.write("lanes", "[]")

    def stub(self, name: str, text: str) -> None:
        path = self.bindir / name
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)

    def write(self, name: str, text: str) -> None:
        (self.root / name).write_text(text, encoding="utf-8")

    def team(self, value: object, name: str = "session-aaaaaaaa") -> Path:
        path = self.root / "claude" / "teams" / name / "config.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        text = value if isinstance(value, str) else json.dumps(value)
        path.write_text(text, encoding="utf-8")
        return path

    def panes(self, *reads: str) -> None:
        """What each `list-panes` answers; the last answer stays."""
        self.write("panes", "".join(f"{read}\n" for read in reads))

    def one(self, name: str, screen: str, active: bool = True) -> None:
        """A team of one teammate, whose pane shows `screen`."""
        self.team(config(member(name, "%0", active)))
        self.panes("%0 0 98")
        self.write("screen0", screen)

    def env(self, extra: dict[str, str]) -> dict[str, str]:
        # Claude Code can run the tests in its sandbox.
        mine = {k: v for k, v in os.environ.items() if k not in IN_SANDBOX}
        return {
            **mine,
            "PATH": f"{self.bindir}:/usr/bin:/bin",
            "STUB": str(self.root),
            "CLAUDE_CONFIG_DIR": str(self.root / "claude"),
            "FURROW_DIR": "/board",
            # Not a name such as Asia/Tokyo: the CI runner lacks the zone files.
            "TZ": "JST-9",
            "CLAUDE_TEAM_STATUS_SETTLE": "0",
            "CLAUDE_TEAM_STATUS_POLL": "0.05",
            **extra,
        }

    def run_tool(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            encoding="utf-8",
            check=False,
            env=self.env(env),
        )

    def change_during_wait(
        self, change: Callable[[], None], *args: str
    ) -> tuple[int, str]:
        """Run `--wait`, make `change` after its third read; its exit and output."""
        log = self.root / "tmux"
        log.unlink(missing_ok=True)
        # A timeout far above the run time: this machine is often overloaded.
        with subprocess.Popen(
            [sys.executable, str(SCRIPT), "--wait", "5", *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            env=self.env({}),
        ) as tool:
            limit = time.monotonic() + 60
            while time.monotonic() < limit and tool.poll() is None:
                if log.exists() and log.read_text().count("list-panes") >= 3:
                    break
                time.sleep(0.02)
            self.assertIsNone(tool.poll())
            change()
            out, _ = tool.communicate(timeout=120)
        return tool.returncode, out

    def replace(self, path: Path, text: str) -> None:
        """Change a file that the script can be reading."""
        new = self.root / "new"
        new.write_text(text, encoding="utf-8")
        new.replace(path)

    def assert_unreadable(
        self, p: subprocess.CompletedProcess[str], *words: str
    ) -> None:
        self.assertEqual((p.returncode, p.stdout), (1, ""), p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        for word in words:
            self.assertIn(word, p.stderr)

    def states(self, p: subprocess.CompletedProcess[str]) -> list[str]:
        table = p.stdout.split("\n\n")[0].splitlines()
        return [line.split()[2] for line in table[1:]]


class Table(Fixture):
    def test_a_line_for_each_teammate_and_the_questions_below(self) -> None:
        self.team(
            config(
                member("t-aaaa-impl", "%4"),
                member("t-bbbb-review2", "%0", False),
                member("t-cccc-impl", "%2"),
                member("e-dddd-plan", "%3"),
                member("t-eeee-impl", "%5"),
            )
        )
        self.panes("%0 0 98;%2 0 98;%3 0 98;%4 0 98;%5 1 98")
        self.write("screen4", working("t-aaaa-impl"))
        self.write("screen0", idle("t-bbbb-review2"))
        self.write("screen2", asks_lead("t-cccc-impl"))
        self.write("screen3", TRUST)
        lanes = [("t-aaaa", "in-progress"), ("t-bbbb", "ready"), ("t-cccc", "done")]
        self.write("lanes", json.dumps([{"id": i, "lane": n} for i, n in lanes]))
        p = self.run_tool()
        self.assertEqual((p.returncode, p.stderr), (3, ""))
        self.assertEqual(
            p.stdout,
            f"""\
NAME            PANE  STATE      LANE
t-aaaa-impl     %4    working    in-progress
t-bbbb-review2  %0    idle       ready
t-cccc-impl     %2    asks-lead  done
e-dddd-plan     %3    asks-pane  -
t-eeee-impl     %5    dead       ?

usage  week 50.5%  Fable 10%  resets 12-27 07:00

t-cccc-impl waits for an answer on the lead's screen:
  · Waiting for team lead approval
  ⏺ @t-cccc-impl
  Tool:    Bash
  Action:  Run the rehearsal command expected to fail
  Permission request sent to team "session-ff3fb5b1" leader

e-dddd-plan waits for an answer in its own pane. To open it:
  tmux -L {SOCKET} attach -t %3 \\; if -F '#{{window_zoomed_flag}}' '' 'resize-pane -Z'
The pane shows:
   Claude Code wants to use a worktree of:
   /repos/probe
   You haven't trusted this repository. Is this a directory you created?
   ❯ No, don't use it
     Yes, trust this repository
   enter to confirm · esc to cancel
""",
        )
        # The dead teammate's screen is a leftover, so nobody reads it.
        calls = (self.root / "tmux").read_text(encoding="utf-8")
        self.assertNotIn("%5", calls)
        self.assertNotIn("send-keys", calls)
        self.assertEqual(
            (self.root / "furrow").read_text(encoding="utf-8"),
            "/board ls --all-repos -q id:t-aaaa,t-bbbb,t-cccc,t-eeee --json\n",
        )

    def test_nobody_waits(self) -> None:
        self.one("t-aaaa-impl", working("t-aaaa-impl"))
        p = self.run_tool()
        self.assertEqual((p.returncode, self.states(p)), (0, ["working"]))

    def test_no_teammates(self) -> None:
        self.team(config())
        self.panes("none")
        p = self.run_tool()
        self.assertEqual((p.returncode, p.stdout), (0, NOBODY))
        self.assertFalse((self.root / "furrow").exists())

    def test_a_pane_that_closed_is_a_dead_teammate(self) -> None:
        self.team(config(member("t-aaaa-impl", "%0")))
        self.panes("none")
        p = self.run_tool()
        self.assertEqual((p.returncode, self.states(p)), (3, ["dead"]))

    def test_a_quoted_prompt_is_no_prompt(self) -> None:
        name = "t-aaaa-impl"
        quote = indented(asks_lead(name) + TRUST)
        self.one(name, TOP + quote + box(name))
        self.assertEqual(self.states(self.run_tool()), ["working"])

    def test_a_quoted_input_box_does_not_hide_a_question(self) -> None:
        name = "t-aaaa-impl"
        self.one(name, TOP + indented(box(name)) + TRUST)
        self.assertEqual(self.states(self.run_tool()), ["asks-pane"])

    def test_a_damaged_last_column_of_the_input_box_is_no_question(self) -> None:
        name = "t-aaaa-impl"
        for last in ("4", ""):
            for active, state in ((True, "working"), (False, "idle")):
                with self.subTest(last=last, state=state):
                    screen = working(name) if active else idle(name)
                    damaged = screen.replace(f"@{name} ─", f"@{name} {last}")
                    self.assertNotEqual(damaged, screen)
                    self.one(name, damaged, active)
                    p = self.run_tool()
                    self.assertEqual((p.returncode, self.states(p)), (0, [state]))

    def test_a_name_that_wraps_into_the_prompt_is_no_question(self) -> None:
        name = "t-dmc0-review"
        for active, state in ((True, "working"), (False, "idle")):
            with self.subTest(state):
                screen = wrapped(working(name) if active else idle(name), name)
                self.assertIn("─8;38;5;16m @t-dmc\n❯ review ─\n───", screen)
                self.one(name, screen, active)
                p = self.run_tool()
                self.assertEqual((p.returncode, self.states(p)), (0, [state]))

    def test_a_question_below_what_is_left_of_a_damaged_box(self) -> None:
        name = "t-dmc0-review"
        self.one(name, wrapped(working(name), name) + TRUST)
        self.assertEqual(self.states(self.run_tool()), ["asks-pane"])

    def test_a_question_between_two_rules(self) -> None:
        for text in ("Which one?\n❯ 1. This one", "❯ 1. This\n  2. That", "❯ "):
            with self.subTest(text):
                self.one("t-aaaa-impl", f"{TOP}\n{RULE}\n{text}\n{RULE}\n  esc\n")
                self.assertEqual(self.states(self.run_tool()), ["asks-pane"])

    def test_an_idle_teammate_can_have_a_question_in_its_pane(self) -> None:
        self.one("t-aaaa-impl", TRUST, active=False)
        self.assertEqual(self.states(self.run_tool()), ["asks-pane"])

    def test_an_empty_pane_is_starting(self) -> None:
        self.one("t-aaaa-impl", "\n\n\n")
        p = self.run_tool()
        self.assertEqual((p.returncode, self.states(p)), (0, ["starting"]))

    def test_a_pane_with_too_few_rows_asks_for_a_larger_window(self) -> None:
        self.one("t-aaaa-impl", working("t-aaaa-impl"))
        self.panes("%0 0 3")
        p = self.run_tool()
        self.assertEqual((p.returncode, self.states(p)), (1, ["too-short"]))
        self.assertIn(f"tmux -L {SOCKET} resize-window -t claude-swarm", p.stderr)

    def test_the_lane_is_unknown_without_furrow(self) -> None:
        self.one("t-aaaa-impl", working("t-aaaa-impl"))
        p = self.run_tool(STUB_FURROW_FAILS="1")
        self.assertEqual(p.returncode, 0)
        self.assertRegex(p.stdout, r"t-aaaa-impl +%0 +working +\?\n")
        self.assertIn("furrow failed: no board", p.stderr)


class FindsTheTeam(Fixture):
    def test_the_newest_team_of_a_reused_pid(self) -> None:
        self.one("t-aaaa-impl", working("t-aaaa-impl"))
        self.team(config(member("t-aaaa-impl", "%0"), at=2))
        self.team(config(member("t-zzzz-impl", "%9"), at=1), "session-bbbbbbbb")
        p = self.run_tool()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("t-zzzz", p.stdout)

    def test_the_nearest_lead(self) -> None:
        self.one("t-aaaa-impl", working("t-aaaa-impl"))
        self.team(config(pid=7, at=9), "session-bbbbbbbb")
        self.assertIn("t-aaaa-impl", self.run_tool().stdout)

    def test_a_broken_file_of_another_team_is_passed_over(self) -> None:
        self.one("t-aaaa-impl", working("t-aaaa-impl"))
        self.team("{", "session-bbbbbbbb")
        self.assertEqual(self.run_tool().returncode, 0)


class Unreadable(Fixture):
    def test_no_config(self) -> None:
        p = self.run_tool()
        self.assert_unreadable(p, "names a process above this one", "0 files")

    def test_the_team_of_another_lead(self) -> None:
        self.team(config(member("t-aaaa-impl", "%0"), pid=5555))
        self.assert_unreadable(self.run_tool(), "1 files, 0 of them")

    def test_a_config_that_does_not_name_its_lead(self) -> None:
        for value in ("{", "[]", "{}", {"leadProcess": LEAD}):
            with self.subTest(value):
                self.team(value)
                self.assert_unreadable(self.run_tool(), "1 of them not in the known")

    def test_a_member_of_another_shape(self) -> None:
        self.panes("%0 0 98")
        good = member("t-aaaa-impl", "%0")
        cases: list[object] = [
            {k: v for k, v in good.items() if k != "isActive"},
            {**good, "isActive": "yes"},
            {**good, "tmuxPaneId": "in-process"},
            {**good, "tmuxPaneId": None},
            {**good, "tmuxPaneId": ""},
            {**new_member("t-aaaa-impl", "%0"), "tmuxPaneId": "in-process"},
            {**new_member("t-aaaa-impl", "%0"), "joinedAt": "now"},
            "t-aaaa-impl",
        ]
        for case in cases:
            with self.subTest(case):
                path = self.team({**config(), "members": [case]})
                self.assert_unreadable(self.run_tool(), str(path), "known shape")
        for value in (None, 3):
            with self.subTest(value):
                self.team({**config(), "members": value})
                self.assert_unreadable(self.run_tool(), "known shape")

    def test_a_pane_that_the_config_does_not_name(self) -> None:
        self.team(config())
        self.panes("%7 0 98")
        self.assert_unreadable(self.run_tool(), "names no teammate for %7")

    def test_ps_or_tmux_fails(self) -> None:
        """Its own words are the reason. The advice comes in the sandbox only."""
        self.one("t-aaaa-impl", working("t-aaaa-impl"))
        # The system has a ps, so only the stubs may be on PATH.
        self.stub("ps", PS_STUB.replace("cat", "/bin/cat"))
        alone = {"PATH": str(self.bindir)}
        gone = "No such file or directory"
        refused = "Operation not permitted"

        def no_tmux() -> None:
            (self.bindir / "tmux").unlink()

        def no_ps() -> None:
            (self.bindir / "ps").unlink()

        cases: list[tuple[Callable[[], None], dict[str, str], str]] = [
            (
                lambda: self.panes("refused"),
                {},
                f"read the tmux server {SOCKET} (error connecting to x ({refused})).",
            ),
            (
                lambda: None,
                {"STUB_PS_FAILS": "1"},
                f"read the processes (ps: {refused}).",
            ),
            (no_tmux, alone, f"run tmux ({gone})."),
            (no_ps, alone, f"run ps ({gone})."),
        ]
        advice = (
            "claude-team-status: the Bash sandbox blocks ps and tmux: run this"
            " outside the sandbox.\n"
        )
        for fail, env, why in cases:
            fail()
            reason = f"claude-team-status: cannot {why}\n"
            for sandbox, words in (({}, reason), (IN_SANDBOX, reason + advice)):
                with self.subTest(why, sandbox=sandbox):
                    p = self.run_tool(**env, **sandbox)
                    self.assertEqual((p.returncode, p.stdout), (1, ""))
                    self.assertEqual(p.stderr, words)

    def test_in_the_sandbox_another_reason_stands_alone(self) -> None:
        p = self.run_tool(**IN_SANDBOX)
        self.assert_unreadable(p, "0 files")
        self.assertNotIn("sandbox", p.stderr)


class SecondRead(Fixture):
    def test_a_teammate_that_stops_between_two_reads_is_not_dead(self) -> None:
        self.one("t-aaaa-impl", working("t-aaaa-impl"))
        self.panes("none", "%0 0 98")
        self.assertEqual(self.states(self.run_tool()), ["working"])

    def test_a_pane_that_opens_before_the_config_names_it(self) -> None:
        self.one("t-aaaa-impl", working("t-aaaa-impl"))
        self.panes("%0 0 98;%1 0 98", "%0 0 98")
        self.assertEqual(self.run_tool().returncode, 0)


class Starting(Fixture):
    """The entry of a new teammate: first no pane, then no isActive."""

    # What a pane showed on 2.1.358, a moment before the config had isActive.
    FRAME = f"""
 ▐▛███▛█   Claude Code v2.1.358
▝▜██████▀  Opus 5.6 · Claude Ultra

{RULE}
"""

    def team_with(self, new: dict[str, Any]) -> Path:
        self.panes("%0 0 98;%1 0 98")
        self.write("screen0", working("t-aaaa-impl"))
        self.write("screen1", self.FRAME)
        return self.team(config(member("t-aaaa-impl", "%0"), new))

    def test_no_isActive_yet(self) -> None:
        self.team_with(new_member("t-bbbb-impl", "%1"))
        p = self.run_tool()
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertEqual(self.states(p), ["working", "starting"])

    def test_no_pane_yet(self) -> None:
        self.team_with(new_member("t-bbbb-impl"))
        # With and without the pane that the config does not name yet.
        for panes in ("%0 0 98;%1 0 98", "%0 0 98"):
            with self.subTest(panes):
                self.panes(panes)
                p = self.run_tool()
                self.assertEqual((p.returncode, p.stderr), (0, ""))
                self.assertEqual(self.states(p), ["working", "starting"])
                self.assertRegex(p.stdout, r"t-bbbb-impl +- +starting +\?\n")

    def test_wait_goes_on_until_the_teammate_asks(self) -> None:
        def ask() -> None:
            self.replace(self.root / "screen1", TRUST)
            team = config(member("t-aaaa-impl", "%0"), member("t-bbbb-impl", "%1"))
            self.replace(path, json.dumps(team))

        for pane in ("", "%1"):
            with self.subTest(pane):
                path = self.team_with(new_member("t-bbbb-impl", pane))
                code, out = self.change_during_wait(ask)
                self.assertEqual(code, 3)
                self.assertIn("t-bbbb-impl waits for an answer in its own pane", out)

    def test_a_process_that_ends_at_the_start_is_dead(self) -> None:
        self.team_with(new_member("t-bbbb-impl", "%1"))
        self.panes("%0 0 98;%1 1 98")
        p = self.run_tool()
        self.assertEqual((p.returncode, self.states(p)), (3, ["working", "dead"]))

    def test_never_gets_its_isActive(self) -> None:
        self.team_with(new_member("t-bbbb-impl", "%1", age=61))
        self.write("screen1", working("t-bbbb-impl"))
        words = ("known shape", "t-bbbb-impl has no isActive 60 seconds after")
        self.assert_unreadable(self.run_tool(), *words)
        self.assert_unreadable(self.run_tool("--wait", "5"), *words)

    def test_never_gets_its_pane(self) -> None:
        self.team_with(new_member("t-bbbb-impl", age=61))
        words = ("known shape", "tmuxPaneId ''")
        self.assert_unreadable(self.run_tool(), *words)
        self.assert_unreadable(self.run_tool("--wait", "5"), *words)

    def test_a_question_that_keeps_a_teammate_from_starting(self) -> None:
        self.team_with(new_member("t-bbbb-impl", "%1", age=61))
        self.write("screen1", TRUST)
        p = self.run_tool("--wait", "5")
        self.assertEqual((p.returncode, self.states(p)), (3, ["working", "asks-pane"]))


class Wait(Fixture):
    def test_ends_when_a_teammate_waits(self) -> None:
        self.one("t-aaaa-impl", working("t-aaaa-impl"))
        code, out = self.change_during_wait(
            lambda: self.replace(self.root / "screen0", TRUST)
        )
        self.assertEqual(code, 3)
        self.assertIn("t-aaaa-impl waits for an answer in its own pane", out)
        # The lanes are read once, for the report.
        furrow = (self.root / "furrow").read_text(encoding="utf-8")
        self.assertEqual(furrow.count("\n"), 1)

    def test_ends_at_the_deadline(self) -> None:
        self.one("t-aaaa-impl", working("t-aaaa-impl"))
        p = self.run_tool("--wait", "0.01")
        self.assertEqual((p.returncode, self.states(p)), (0, ["working"]))

    def test_ends_when_no_teammate_is_left(self) -> None:
        self.team(config())
        self.panes("none")
        p = self.run_tool("--wait", "5")
        self.assertEqual((p.returncode, p.stdout), (0, NOBODY))

    def test_ends_when_the_team_cannot_be_read(self) -> None:
        self.assert_unreadable(self.run_tool("--wait", "5"), "0 files")


class Usage(Fixture):
    def setUp(self) -> None:
        super().setUp()
        self.one("t-aaaa-impl", working("t-aaaa-impl"))

    def on_fable(self) -> None:
        self.team(config({**member("t-aaaa-impl", "%0"), "model": "fable"}))

    def use(self, *args: Any, **kwargs: Any) -> None:
        self.replace(self.usage_file, usage(*args, **kwargs))

    def claude_calls(self) -> int:
        log = self.root / "claude.log"
        return log.read_text(encoding="utf-8").count("\n") if log.exists() else 0

    def test_the_status_without_wait(self) -> None:
        for week, status in ((94.9, 0), (95, 0), (97.9, 0), (98, 4), (100, 4)):
            with self.subTest(week):
                self.use(week)
                p = self.run_tool()
                self.assertEqual((p.returncode, p.stderr), (status, ""))
                self.assertIn(f"\n\nusage  week {week}%  Fable 10%  resets", p.stdout)
        self.assertEqual(self.claude_calls(), 0)

    def test_wait_ends_when_the_usage_passes_a_mark(self) -> None:
        for before, after in ((94.9, 95), (95, 98), (50, 98.5)):
            with self.subTest(after):
                self.use(before)
                code, out = self.change_during_wait(functools.partial(self.use, after))
                self.assertEqual(code, 4)
                self.assertIn(f"usage  week {after}%", out)

    def test_wait_goes_on_between_the_marks(self) -> None:
        self.use(95)
        p = self.run_tool("--wait", "0.01")
        self.assertEqual((p.returncode, self.states(p)), (0, ["working"]))

    def test_wait_ends_at_once_from_98(self) -> None:
        self.use(98)
        p = self.run_tool("--wait", "5")
        self.assertEqual((p.returncode, self.states(p)), (4, ["working"]))

    def test_until_usage_waits_on_after_98(self) -> None:
        self.use(98.5)
        code, out = self.change_during_wait(lambda: self.use(99), "--until-usage", "99")
        self.assertEqual(code, 4)
        self.assertIn("usage  week 99%", out)

    def test_the_share_of_Fable_counts_for_a_teammate_on_Fable(self) -> None:
        self.use(50, 100)
        self.assertEqual(self.run_tool("--wait", "0.01").returncode, 0)
        self.on_fable()
        self.assertEqual(self.run_tool("--wait", "5").returncode, 4)
        self.use(50, 94)
        code, out = self.change_during_wait(lambda: self.use(50, 95))
        self.assertEqual(code, 4)
        self.assertIn("usage  week 50%  Fable 95%", out)

    def test_no_share_of_Fable(self) -> None:
        self.on_fable()
        self.use(50, None)
        p = self.run_tool()
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertIn("usage  week 50%  Fable -  resets", p.stdout)

    def test_a_question_goes_first(self) -> None:
        self.use(99)
        self.write("screen0", TRUST)
        p = self.run_tool("--wait", "5")
        self.assertEqual((p.returncode, self.states(p)), (3, ["asks-pane"]))
        self.assertIn("usage  week 99%", p.stdout)

    def test_an_old_usage_is_renewed(self) -> None:
        self.use(50, age=601)
        self.write("renewed", usage(98))
        p = self.run_tool("--wait", "5")
        self.assertEqual((p.returncode, p.stderr), (4, ""))
        self.assertIn("usage  week 98%", p.stdout)
        self.assertEqual(
            (self.root / "claude.log").read_text(encoding="utf-8"),
            "-p /usage --safe-mode --no-session-persistence\n",
        )

    def test_an_unreadable_usage(self) -> None:
        nothing: dict[str, str] = {}
        failing = {"STUB_CLAUDE_FAILS": "1"}
        other = json.dumps({"cachedUsageUtilization": {"fetchedAtMs": 1}})
        cases = [
            (usage(50, age=720), nothing, "did not renew", "12 minutes old"),
            (usage(50, age=720), failing, "claude -p /usage", "Connection error."),
            (usage(None), nothing, "known shape", "TypeError"),
            (other, nothing, "known shape", "KeyError: 'utilization'"),
            ("{", nothing, "known shape", "JSONDecodeError"),
        ]
        for text, env, *words in cases:
            with self.subTest(words):
                self.replace(self.usage_file, text)
                for call, status, reasons in (([], 0, 1), (["--wait", "5"], 1, 3)):
                    p = self.run_tool(*call, **env)
                    self.assertEqual(
                        (p.returncode, self.states(p)), (status, ["working"])
                    )
                    self.assertNotIn("usage", p.stdout)
                    self.assertEqual(p.stderr.count("\n"), reasons, p.stderr)
                    for word in ("no usage, because", *words):
                        self.assertIn(word, p.stderr)

    def test_only_three_in_a_row_end_the_wait(self) -> None:
        # Of six calls, the third renews the usage for 5 seconds, and the last
        # one renews it to 98.
        stub = """#!/bin/sh
echo call >>"$STUB/claude.log"
case $(grep -c call "$STUB/claude.log") in
3) week=50 age=595 ;;
6) week=98 age=0 ;;
*) exit 1 ;;
esac
at=$((($(date +%s) - age) * 1000))
sed "s/WEEK/$week/; s/1111/$at/" "$STUB/template" >"$CLAUDE_CONFIG_DIR/.claude.json"
"""
        self.stub("claude", stub)
        template = json.loads(usage("WEEK"))
        template["cachedUsageUtilization"]["fetchedAtMs"] = 1111
        self.write("template", json.dumps(template))
        self.use(50, age=720)
        p = self.run_tool("--wait", "5")
        self.assertEqual((p.returncode, self.claude_calls()), (4, 6), p.stderr)
        self.assertEqual(p.stderr.count("failed: exit 1"), 4)

    def test_one_unreadable_usage_does_not_end_the_wait(self) -> None:
        self.use(50, age=720)

        def renew() -> None:
            self.replace(self.usage_file, usage(50))
            self.replace(self.root / "screen0", TRUST)

        code, out = self.change_during_wait(renew)
        self.assertEqual(code, 3)
        self.assertIn("usage  week 50%", out)


class Arguments(Fixture):
    def test_a_wrong_call_is_a_usage_error(self) -> None:
        for args in (
            ["t-aaaa"],
            ["--wait"],
            ["--wait", "0"],
            ["--wait", "nan"],
            ["--until-usage", "0"],
            ["--until-usage", "101"],
        ):
            with self.subTest(args):
                p = self.run_tool(*args)
                self.assertEqual((p.returncode, p.stdout), (2, ""))
                self.assertIn("usage: claude-team-status", p.stderr)

    def test_help(self) -> None:
        p = self.run_tool("--help")
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertIn("exit status:", p.stdout)


if __name__ == "__main__":
    unittest.main()
