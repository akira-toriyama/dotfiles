"""Fixture tests for claude-epic-guard.

The PreToolUse guard's contract: stop only the Bash calls that make one of the
human's board decisions on a board this machine is configured to use — a
`furrow epic move` or `furrow epic done`, a `furrow epic add` into a lane other
than the one new epics enter, and a `furrow move / set / add` that puts a task
into the lane `bin` — and allow every other call (no output, exit 0). A call is
stopped in one of two ways: an ask in the main session, where the human answers
a dialog, and a deny in a subagent, where nobody can answer and an ask would
stop the subagent for good (the first claude-board-shard-guard did that on
2026-08-19).

A guard that asks about harmless calls gets ignored as a whole, so the allow
side has the most cases.

Pinned here:
  1. A decision on the configured board → ask, only at a command position.
     Text in quotes, in a heredoc body or in a comment is not a command; a
     `$( )` or a backtick span inside double quotes is. A done or a move that
     opens an epic too (--activate) is named as both. What a move is called
     comes from the role the board gives its lane, never from the lane's name.
  2. A subagent (agent_id set) → deny.
  3. Other furrow commands, other lanes, text that only mentions a decision,
     --help, and a selection that only previews → allow.
  4. A board outside the config (scratch, fixture), or a place with no board →
     allow.
  5. The board is furrow's own answer, asked from the hook's cwd or from a
     leading `cd /abs`, with the FURROW_DIR / FURROW_BOARD assigned in front of
     that furrow call.
  6. Fail-open: broken JSON / empty stdin / no furrow / unreadable config → no
     output, exit 0.
  7. A close — a done, or a move into a closed lane of the board — runs
     scripts/pre-epic-done.sh of each repo the epic belongs to whose clone holds
     one; its exit 1 denies the close, any other exit goes on to the dialog.
  8. A decision outside the sandbox (tool_input.dangerouslyDisableSandbox
     true) → deny: there the sandbox prompt stands in for the dialog.
  9. A finish — a done, or a move into the lane a done writes — of an epic for which
     `projects epic-state` gives a verdict other than `close` → deny. Without a verdict
     → ask, and the dialog says when it could not be read.

The tests are in six files, which scripts/run_tests.py runs in parallel. This one has
what the guard answers; _lexer has the text it reads as a call, _place the board a call
writes, _bin the moves into `bin`, and _cost the time that long commands take. _flags
compares the guard's flags with the real furrow. claude_epic_guard_harness.py runs the
hook for them.
"""

from __future__ import annotations

import json
import unittest

from claude_epic_guard_harness import (
    ADD,
    BOARD,
    CLOSE,
    CLOSE_SWITCH,
    GLYPH_EPIC,
    MOVE,
    MOVE_SWITCH,
    OTHER_BOARD,
    RECOMMENDED,
    RENAMED,
    SCRATCH,
    SWITCH,
    Result,
    bash,
    epic_row,
    run,
)


class AsksOnTheConfiguredBoard(unittest.TestCase):
    def test_the_three_commands_ask(self) -> None:
        for command in (
            "furrow epic move e-3vpx active",
            "furrow epic done e-3vpx",
            'furrow epic add "an epic" --lane standing',
        ):
            with self.subTest(command=command):
                got = bash(command)
                self.assertEqual(got.decision, "ask")
                self.assertEqual(got.proc.returncode, 0)

    def test_the_reason_shows_the_command_and_nothing_before_it(self) -> None:
        got = bash(
            'furrow sync && furrow epic move e-3vpx active --note "epic" && furrow sync'
        )
        self.assertEqual(got.decision, "ask")
        self.assertIn(': furrow epic move e-3vpx active --note "epic"\n', got.reason)
        self.assertNotIn("furrow sync", got.reason)

    def test_the_reason_names_the_one_decision_the_command_is(self) -> None:
        for command, want in (
            ("furrow epic move e-1 active --json", SWITCH),
            ("furrow epic move e-1 someday --json", MOVE),
            ("furrow epic move e-1 dropped --json", CLOSE),
            ("furrow epic done e-1 --json", CLOSE),
            ("furrow epic add x --lane standing --json", ADD),
        ):
            with self.subTest(command=command):
                self.assertEqual(
                    bash(command).reason.split("\n")[0], f"{want}{command}"
                )

    def test_a_second_configured_board_asks_too(self) -> None:
        self.assertEqual(
            bash("furrow epic done e-1", store=OTHER_BOARD).decision, "ask"
        )

    def test_command_positions(self) -> None:
        for command in (
            "furrow sync; furrow epic done e-1",
            "furrow sync || furrow epic done e-1",
            "true | furrow epic done e-1",
            "(furrow epic done e-1)",
            "{ furrow epic done e-1; }",
            "out=$(furrow epic done e-1 --json)",
            "furrow sync\nfurrow epic done e-1\nfurrow sync",
            "  furrow   epic   done   e-1  ",
            "furrow epic done e-1 2>&1 | tail -3",
            "furrow epic done e-1",
        ):
            with self.subTest(command=command):
                self.assertEqual(bash(command).decision, "ask")

    def test_other_spellings_of_the_binary(self) -> None:
        for command in (
            "go run ./cmd/furrow epic done e-1",
            "GOTOOLCHAIN=local go run ./cmd/furrow epic done e-1",
            "/etc/profiles/per-user/tommy/bin/furrow epic done e-1",
            "./furrow epic move e-1 active",
            "furrow --json epic done e-1",
            "NO_COLOR=1 furrow epic move e-1 someday",
        ):
            with self.subTest(command=command):
                self.assertEqual(bash(command).decision, "ask")


class EveryLaneOfAnEpicIsTheHumans(unittest.TestCase):
    """`furrow epic move` into any lane is asked about, and so is an `epic add`
    into a lane other than the one new epics enter (user decision 2026-12-21,
    projects t-3ykp). Which lane has which role is the board's to say."""

    def test_a_move_into_any_lane_asks(self) -> None:
        for lanes, want in (
            (
                RECOMMENDED,
                {
                    "active": SWITCH,
                    "shortlist": MOVE,
                    "someday": MOVE,
                    "standing": MOVE,
                    "achieved": CLOSE,
                    "dropped": CLOSE,
                },
            ),
            (
                RENAMED,
                {"now": SWITCH, "later": MOVE, "shipped": CLOSE, "active": MOVE},
            ),
        ):
            for lane, line in want.items():
                with self.subTest(lane=lane, lanes=lanes):
                    command = f"furrow epic move e-1 e-2 {lane}"
                    got = bash(command, lanes=lanes)
                    self.assertEqual(got.decision, "ask")
                    self.assertEqual(got.reason.split("\n")[0], line + command)

    def test_a_move_whose_lane_is_not_in_the_text_asks(self) -> None:
        for command in (
            'furrow epic move e-1 "$LANE"',
            "furrow epic move $ARGS",
            "echo e-1 dropped | xargs furrow epic move",
        ):
            with self.subTest(command=command):
                self.assertTrue(bash(command).reason.startswith(MOVE))

    def test_a_move_that_opens_an_epic_names_both(self) -> None:
        for command, want in (
            ("furrow epic move e-1 someday --activate e-2", MOVE_SWITCH),
            ("furrow epic --activate e-2 move e-1 dropped", CLOSE_SWITCH),
            ("furrow epic move e-1 active --activate e-2", SWITCH),
        ):
            with self.subTest(command=command):
                self.assertEqual(bash(command).reason.split("\n")[0], want + command)

    def test_an_add_into_the_lane_of_new_epics_passes(self) -> None:
        for command, lanes in (
            ('furrow epic add "an epic" --lane someday', RECOMMENDED),
            ('furrow epic add "an epic" --lane=later', RENAMED),
            ("furrow epic add x --lane standing --lane someday", RECOMMENDED),
        ):
            with self.subTest(command=command):
                self.assertIsNone(bash(command, lanes=lanes).decision)

    def test_an_add_into_another_lane_asks(self) -> None:
        for command in (
            'furrow epic add "an epic" --lane shortlist',
            'furrow epic add --lane=standing "an epic"',
            'furrow epic add x --goal "a goal" --lane "$LANE"',
            "furrow --lane standing epic add x",
            "furrow epic -l a,b add x --lane standing",
            "furrow epic add x >&2 --lane standing",
            'ID=$(furrow epic add "$(cat title)" --lane standing --json | jq -r .id)',
        ):
            with self.subTest(command=command):
                got = bash(command)
                self.assertEqual(got.decision, "ask")
                self.assertTrue(got.reason.startswith(ADD))
        self.assertEqual(
            bash("furrow epic add x --lane someday", lanes=RENAMED).decision, "ask"
        )

    def test_a_word_that_is_a_value_is_not_the_lane(self) -> None:
        for command in (
            'furrow epic add x --goal "--lane standing"',
            "furrow epic add x --goal --lane",
            "furrow epic add x --body-file --lane standing",
            "furrow epic add x -- --lane standing",
        ):
            with self.subTest(command=command):
                self.assertIsNone(bash(command).decision)


class DeniesInASubagent(unittest.TestCase):
    def test_a_subagent_is_denied_not_asked(self) -> None:
        got = bash("furrow epic done e-1", agent="a1b2c3")
        self.assertEqual(got.decision, "deny")
        self.assertIn("furrow epic done e-1", got.reason)
        self.assertIn("親 session", got.reason)

    def test_a_subagent_on_a_scratch_board_passes(self) -> None:
        got = bash("furrow epic done e-1", agent="a1b2c3", store=SCRATCH)
        self.assertIsNone(got.decision)


class DeniesOutsideTheSandbox(unittest.TestCase):
    """Outside the sandbox the harness folded the ask into the sandbox prompt,
    and the human approved an epic switch as a sandbox question (Claude Code
    2.1.351, 2026-12-17)."""

    def test_every_decision_outside_the_sandbox_is_denied(self) -> None:
        for command in (
            "furrow epic move e-1 active",
            "furrow epic move e-1 someday",
            "furrow epic add x --lane standing",
            "furrow epic done e-1",
            "furrow epic done e-1 --activate e-2",
            "furrow move t-1 bin",
        ):
            with self.subTest(command=command):
                got = bash(f"furrow sync && {command}", outside=True)
                self.assertEqual(got.decision, "deny")
                self.assertIn(command, got.reason)
                self.assertIn("dangerouslyDisableSandbox", got.reason)
                self.assertNotIn("furrow sync &&", got.reason)

    def test_inside_the_sandbox_the_human_is_asked(self) -> None:
        for outside in (False, None, "true", 1):
            with self.subTest(outside=outside):
                got = bash("furrow epic move e-1 active", outside=outside)
                self.assertEqual(got.decision, "ask")

    def test_other_calls_outside_the_sandbox_pass(self) -> None:
        for command in ("furrow sync", "furrow move t-1 done", "git push"):
            with self.subTest(command=command):
                self.assertIsNone(bash(command, outside=True).decision)

    def test_a_scratch_board_outside_the_sandbox_passes(self) -> None:
        got = bash("furrow epic done e-1", outside=True, store=SCRATCH)
        self.assertIsNone(got.decision)

    def test_a_subagent_gets_the_subagent_reason(self) -> None:
        got = bash("furrow epic done e-1", agent="a1b2c3", outside=True)
        self.assertEqual(got.decision, "deny")
        self.assertIn("親 session", got.reason)

    def test_a_hold_outranks_the_sandbox(self) -> None:
        got = bash(
            "furrow epic done e-1",
            outside=True,
            epic=GLYPH_EPIC,
            hooks={"akira-toriyama/glyph": 1},
        )
        self.assertEqual(got.decision, "deny")
        self.assertIn("hold from akira-toriyama/glyph", got.reason)


class AllowsEverythingElse(unittest.TestCase):
    def assert_allowed_without_asking_furrow(self, command: str) -> None:
        got = bash(command)
        self.assertIsNone(got.decision, command)
        self.assertEqual(got.proc.returncode, 0)
        self.assertEqual(got.proc.stdout, "")
        self.assertEqual(got.log, [], f"furrow was consulted for: {command}")

    def test_other_furrow_commands(self) -> None:
        for command in (
            "furrow epic ls --json",
            "furrow epic show e-1",
            'furrow epic add "an epic"',
            'furrow epic add "an epic" --goal "furrow epic done e-1" -l ux',
            "furrow epic set e-1 --successor e-2",
            "furrow epic set e-1 --add-dep e-2",
            "furrow epic rm e-1",
            "furrow done t-9cby",
            "furrow set t-9cby --lane done",
            "furrow revisit --epics",
            "furrow sync && furrow brief",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_help_is_a_read(self) -> None:
        for command in (
            "furrow epic done --help",
            "furrow epic move -h",
            "furrow epic --help",
            "furrow epic done --help 2>&1 | head -20",
            "furrow epic done e-1 --activate e-2 --help",
            "furrow epic move --help",
            "furrow epic add x --lane standing -h",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_text_that_only_mentions_a_command(self) -> None:
        for command in (
            "grep -rn 'furrow epic done' docs",
            'git commit -m "the guard asks before furrow epic done runs"',
            'furrow note t-9cby "next: furrow epic move e-1 active once told"',
            "echo furrow epic done e-1",
            "printf furrow epic done e-1",
            "furrow note t-9cby furrow epic done e-1",
            "furrow sync; echo furrow epic move e-1 active",
            "echo furrow epic --activate e-2 done e-1",
            "furrow --note epic done t-1",
            'rg -n "furrow epic (move|done|add)" .',
            "man furrow-epic-done",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_a_longer_word_is_not_the_command(self) -> None:
        for command in (
            "furrow epic done-ish e-1",
            "furrow epic moved e-1 active",
            "furrow epics done e-1",
        ):
            with self.subTest(command=command):
                self.assertIsNone(bash(command).decision)

    def test_one_help_occurrence_does_not_excuse_a_real_one(self) -> None:
        got = bash("furrow epic done --help; furrow epic done e-1")
        self.assertEqual(got.decision, "ask")
        self.assertIn(": furrow epic done e-1\n", got.reason)

    def test_another_tool_is_not_bash(self) -> None:
        payload = json.dumps(
            {
                "tool_name": "Write",
                "tool_input": {"file_path": "/x", "content": "furrow epic done e-1"},
            }
        )
        self.assertIsNone(run(payload).decision)


class TheReasonNamesWhatRuns(unittest.TestCase):
    def test_the_decision_comes_from_the_verb_not_from_an_argument(self) -> None:
        got = bash('furrow epic move e-2 active --note "after epic done of e-1"')
        self.assertTrue(
            got.reason.startswith(
                "active epic の切り替えです: furrow epic move e-2 active"
            )
        )
        self.assertNotIn("close", got.reason.split("\n")[0].split(": ")[0])

    def test_every_gated_command_of_the_call_is_listed(self) -> None:
        got = bash("furrow epic done e-1 && furrow epic move e-2 active --note next")
        self.assertEqual(
            got.reason.split("\n")[:2],
            [
                "epic の close です: furrow epic done e-1",
                "active epic の切り替えです: furrow epic move e-2 active --note next",
            ],
        )

    def test_a_redirection_cut_off_by_its_ampersand_is_not_shown(self) -> None:
        got = bash("furrow epic done e-1 2>&1 | tail -3")
        self.assertEqual(
            got.reason.split("\n")[0], "epic の close です: furrow epic done e-1"
        )

    def test_a_subagent_is_told_every_command_too(self) -> None:
        got = bash("furrow epic done e-1; furrow epic done e-2", agent="a1")
        self.assertEqual(got.decision, "deny")
        self.assertIn("furrow epic done e-1 / furrow epic done e-2", got.reason)


class ACloseThatOpensAnEpicNamesBoth(unittest.TestCase):
    """`furrow epic done <closed> --activate <next>` closes one epic and opens
    another in one call (furrow#584, projects t-q11z), so its line in the dialog
    names both halves of the decision. Measured with furrow v10.3.0-17-g7d40427
    on a scratch board (2026-12-11), with --reason where v11 has --note, and
    again with furrow v11 (da1de584) on a copy of the board (2026-12-20): each
    spelling asked about here as both closed the epic and switched, and each
    one named as a close alone switched nothing."""

    def assert_named(self, command: str, want: str) -> None:
        got = bash(command)
        self.assertEqual(got.decision, "ask", command)
        self.assertEqual(got.reason.split("\n")[0], want + command)

    def test_spellings_that_close_and_switch(self) -> None:
        for command in (
            "furrow epic done e-1 --activate e-2",
            "furrow epic done --activate e-2 e-1",
            "furrow epic done --activate=e-2 e-1",
            'furrow epic done e-1 --activate e-2 --note "user: e-2 next"',
            "furrow epic done e-1 --json --activate e-2",
            "furrow epic --activate=e-2 done e-1",
            "furrow --activate=e-2 epic done e-1",
            "furrow epic done e-1 --activate '' --activate e-2",
            "furrow epic done e-1 '--activate' e-2",
            'furrow epic done e-1 --activate "$NEXT"',
        ):
            with self.subTest(command=command):
                self.assert_named(command, CLOSE_SWITCH)

    def test_a_value_flag_spaced_in_front_of_the_verb(self) -> None:
        """Missed before: the flags in front of the verb were read only as
        `--name=value`, so these ran without a dialog."""
        for command, want in (
            ("furrow epic --activate e-2 done e-1", CLOSE_SWITCH),
            ("furrow --activate e-2 epic done e-1", CLOSE_SWITCH),
            ('furrow epic --note "x y" --activate e-2 done e-1', CLOSE_SWITCH),
            ("furrow epic --note next move e-2 active", SWITCH),
            ('furrow --note "user: next" epic move e-2 active', SWITCH),
        ):
            with self.subTest(command=command):
                self.assert_named(command, want)

    def test_an_activate_that_furrow_does_not_act_on_leaves_a_close(self) -> None:
        for command in (
            'furrow epic done e-1 --note "--activate e-2"',
            "furrow epic done e-1 --note --activate e-2",
            "furrow epic done e-1 -- --activate e-2",
            "furrow epic done e-1 --activate=",
            "furrow epic done e-1 --activate e-2 --activate ''",
            "furrow epic done e-1 > --activate e-2",
            "furrow epic done e-1 # --activate e-2",
        ):
            with self.subTest(command=command):
                self.assert_named(command, CLOSE)

    def test_the_line_is_cut_where_the_command_ends(self) -> None:
        got = bash(
            "furrow sync && furrow epic done e-1 --activate e-2 2>&1 | tail -3"
            " && echo --activate e-3"
        )
        self.assertEqual(
            got.reason.split("\n")[0],
            CLOSE_SWITCH + "furrow epic done e-1 --activate e-2",
        )

    def test_the_raw_text_fallback_reads_it_too(self) -> None:
        got = bash('furrow epic --activate e-2 done e-1; echo "open')
        self.assertEqual(
            got.reason.split("\n")[0],
            CLOSE_SWITCH + "furrow epic --activate e-2 done e-1",
        )

    def test_a_subagent_is_denied(self) -> None:
        got = bash("furrow epic done e-1 --activate e-2", agent="a1")
        self.assertEqual(got.decision, "deny")
        self.assertIn("furrow epic done e-1 --activate e-2", got.reason)


class TheDialogShowsTheCommandAsWritten(unittest.TestCase):
    def test_wide_spaces_inside_an_argument_survive(self) -> None:
        got = bash('furrow epic move e-1 active --note "a　b"')
        self.assertIn('--note "a　b"', got.reason)

    def test_text_before_the_command_does_not_shift_the_span(self) -> None:
        got = bash('furrow note t-1 "日本語の本文 🙂" && furrow epic done e-1')
        self.assertEqual(
            got.reason.split("\n")[0], "epic の close です: furrow epic done e-1"
        )


class FailsOpen(unittest.TestCase):
    def assert_silent(self, got: Result) -> None:
        self.assertEqual(got.proc.returncode, 0)
        self.assertEqual(got.proc.stdout, "")

    def test_broken_json(self) -> None:
        self.assert_silent(run("{not json"))

    def test_empty_stdin(self) -> None:
        self.assert_silent(run(""))

    def test_no_command(self) -> None:
        self.assert_silent(run(json.dumps({"tool_name": "Bash", "tool_input": {}})))

    def test_a_command_that_is_not_a_string(self) -> None:
        self.assert_silent(
            run(
                json.dumps({"tool_name": "Bash", "tool_input": {"command": ["furrow"]}})
            )
        )

    def test_no_furrow_on_path(self) -> None:
        self.assert_silent(bash("furrow epic done e-1", furrow=False))

    def test_no_readable_config(self) -> None:
        self.assert_silent(bash("furrow epic done e-1", config=None))

    def test_a_config_without_boards(self) -> None:
        self.assert_silent(bash("furrow epic done e-1", config="# empty\n"))

    def test_furrow_reports_no_store(self) -> None:
        self.assert_silent(bash("furrow epic done e-1", store=""))

    def test_no_cwd_in_the_payload(self) -> None:
        payload = json.dumps(
            {"tool_name": "Bash", "tool_input": {"command": "furrow epic done e-1"}}
        )
        self.assertEqual(run(payload).decision, "ask")


class ARepoOfTheEpicMayHoldTheClose(unittest.TestCase):
    """A close runs scripts/pre-epic-done.sh of each repo the epic belongs to
    whose clone holds one (projects t-58cx); its exit 1 denies the close."""

    def test_exit_1_denies_the_close_with_the_script_output(self) -> None:
        got = bash(
            "furrow epic done e-1 --activate e-2",
            epic=GLYPH_EPIC,
            hooks={"akira-toriyama/glyph": 1},
        )
        self.assertEqual(got.decision, "deny")
        self.assertIn("hold from akira-toriyama/glyph", got.reason)
        self.assertEqual(got.hooks, ["/|e-1|"])

    def test_the_epic_id_skips_the_flags_and_their_values(self) -> None:
        for command in (
            "furrow epic done --activate e-2 e-1",
            "furrow epic done --note 'why' e-1 --json",
            "furrow --json epic done 'e-1'",
        ):
            with self.subTest(command=command):
                got = bash(command, epic=GLYPH_EPIC, hooks={"akira-toriyama/glyph": 1})
                self.assertEqual(got.decision, "deny")
                self.assertEqual([h.split("|")[1] for h in got.hooks], ["e-1"])

    def test_the_script_reads_the_board_the_call_writes(self) -> None:
        got = bash(
            "FURROW_DIR=/x/.furrow furrow epic done e-1",
            epic=GLYPH_EPIC,
            dir_store=BOARD,
            hooks={"akira-toriyama/glyph": 1},
        )
        self.assertEqual(got.hooks, ["/|e-1|/x/.furrow"])

    def test_exit_0_goes_on_to_the_dialog(self) -> None:
        got = bash(
            "furrow epic done e-1", epic=GLYPH_EPIC, hooks={"akira-toriyama/glyph": 0}
        )
        self.assertEqual(got.decision, "ask")
        self.assertEqual(len(got.hooks), 1)

    def test_another_failure_is_not_a_hold(self) -> None:
        got = bash(
            "furrow epic done e-1", epic=GLYPH_EPIC, hooks={"akira-toriyama/glyph": 2}
        )
        self.assertEqual(got.decision, "ask")

    def test_a_repo_outside_the_epic_is_not_asked(self) -> None:
        got = bash(
            "furrow epic done e-1",
            epic=json.dumps(
                json.loads(GLYPH_EPIC) | {"repos": ["akira-toriyama/furrow"]}
            ),
            hooks={"akira-toriyama/glyph": 1},
        )
        self.assertEqual(got.decision, "ask")
        self.assertEqual(got.hooks, [])

    def test_a_move_into_a_closed_lane_is_a_close(self) -> None:
        for command, ids in (
            ("furrow epic move e-1 dropped", ["e-1"]),
            ("furrow epic move e-1 e-2 achieved --note why", ["e-1", "e-2"]),
            ("furrow epic move --activate e-9 e-1 'dropped'", ["e-1"]),
            ("furrow epic --note why move -- e-1 dropped", ["e-1"]),
        ):
            with self.subTest(command=command):
                got = bash(command, epic=GLYPH_EPIC, hooks={"akira-toriyama/glyph": 1})
                self.assertEqual(got.decision, "deny")
                self.assertEqual([h.split("|")[1] for h in got.hooks], ids)
                for id in ids:
                    self.assertIn(f"akira-toriyama/glyph ({id}):", got.reason)

    def test_the_board_says_which_lanes_are_closed(self) -> None:
        """A lane means what `furrow board --json` gives it, never its name."""
        for lane, lanes, want in (
            ("shipped", RENAMED, "deny"),
            ("rejected", RENAMED, "deny"),
            ("dropped", RENAMED, "ask"),
            ("shipped", RECOMMENDED, "ask"),
        ):
            with self.subTest(lane=lane, closed=lanes["epic_closed_lanes"]):
                got = bash(
                    f"furrow epic move e-1 {lane}",
                    lanes=lanes,
                    epic=GLYPH_EPIC,
                    hooks={"akira-toriyama/glyph": 1},
                )
                self.assertEqual(got.decision, want)
                self.assertEqual(len(got.hooks), 1 if want == "deny" else 0)

    def test_an_epic_that_is_closed_already_runs_no_script(self) -> None:
        """Renaming a closed lane moves every epic in it to the new name."""
        for command in ("furrow epic move e-1 e-2 achieved", "furrow epic done e-1"):
            with self.subTest(command=command):
                got = bash(
                    command,
                    epic=json.dumps(json.loads(GLYPH_EPIC) | {"lane": "dropped"}),
                    hooks={"akira-toriyama/glyph": 1},
                )
                self.assertEqual(got.decision, "ask")
                self.assertEqual(got.hooks, [])

    def test_a_script_that_reads_stdin_leaves_the_other_repos_theirs(self) -> None:
        repos = ["akira-toriyama/furrow", "akira-toriyama/glyph"]
        got = bash(
            "furrow epic move e-1 e-2 dropped",
            epic=json.dumps(json.loads(GLYPH_EPIC) | {"repos": repos}),
            hooks=dict.fromkeys(repos, 1),
            hook_reads_stdin=True,
        )
        self.assertEqual(
            [h.split("|")[1] for h in got.hooks], ["e-1", "e-1", "e-2", "e-2"]
        )

    def test_a_call_that_closes_nothing_runs_no_script(self) -> None:
        for command in (
            "furrow epic move e-1 active",
            "furrow epic move e-1 someday",
            "furrow epic add x --lane standing",
            "furrow move t-1 bin",
        ):
            with self.subTest(command=command):
                got = bash(command, epic=GLYPH_EPIC, hooks={"akira-toriyama/glyph": 1})
                self.assertEqual(got.decision, "ask")
                self.assertEqual(got.hooks, [])

    def test_a_scratch_board_runs_no_script(self) -> None:
        got = bash(
            "furrow epic done e-1",
            store=SCRATCH,
            epic=GLYPH_EPIC,
            hooks={"akira-toriyama/glyph": 1},
        )
        self.assertIsNone(got.decision)
        self.assertEqual(got.hooks, [])

    def test_a_subagent_is_denied_by_the_hold_too(self) -> None:
        got = bash(
            "furrow epic done e-1",
            agent="a-1",
            epic=GLYPH_EPIC,
            hooks={"akira-toriyama/glyph": 1},
        )
        self.assertEqual(got.decision, "deny")
        self.assertIn("hold from", got.reason)


class AnEpicWithTasksLeftIsNotFinished(unittest.TestCase):
    """The goal of an epic is met only when no task of it is left, a waiting one
    included (user decision 2026-12-30, projects t-z1n0). `projects epic-state` gives
    the verdict, and the guard reads it before the human is asked."""

    UNREAD = "確かめられていません"

    def test_every_verdict_but_close_denies_the_finish(self) -> None:
        for state, want in (
            ("close", "ask"),
            (None, "ask"),
            ("work", "deny"),
            ("wait", "deny"),
            ("icebox", "deny"),
            ("empty", "deny"),
            ("a verdict added later", "deny"),
        ):
            for command in (
                "furrow epic done e-1 --activate e-2",
                "furrow epic move e-1 achieved",
            ):
                with self.subTest(state=state, command=command):
                    got = bash(command, states=[epic_row(state)])
                    self.assertEqual(got.decision, want)
                    self.assertNotIn(self.UNREAD, got.reason)

    def test_the_reason_has_the_verdict_the_tasks_left_and_the_next_step(self) -> None:
        got = bash(
            "furrow epic done e-1",
            states=[epic_row("wait", t_1="waiting", t_2="backlog", t_3="waiting")],
        )
        self.assertIn(
            "e-1「the title of e-1」の判定: wait\n"
            "残っている task: backlog の t-2。waiting の t-1、t-3\n"
            "次にすること: what to do about e-1\n",
            got.reason,
        )
        empty = bash("furrow epic done e-1", states=[epic_row("empty")])
        self.assertIn("残っている task: 無し\n", empty.reason)

    def test_only_the_epics_that_are_not_over_are_named(self) -> None:
        got = bash(
            "furrow epic move e-1 e-2 e-3 achieved",
            states=[
                epic_row("close"),
                epic_row("work", "e-2", t_1="ready"),
                epic_row("icebox", "e-3", t_2="icebox"),
            ],
        )
        self.assertEqual(got.decision, "deny")
        self.assertEqual(len(got.states), 1)
        self.assertNotIn("e-1", got.reason)
        self.assertIn("e-2「", got.reason)
        self.assertIn("e-3「", got.reason)

    def test_the_verdict_is_of_the_board_the_call_writes(self) -> None:
        for command, kw in (
            ("furrow epic done 'e-1'", {}),
            ("FURROW_BOARD=x furrow epic done --note why e-1", {}),
            ("FURROW_DIR=/x furrow epic done e-1", {"dir_store": BOARD}),
        ):
            with self.subTest(command=command):
                got = bash(command, **kw)
                self.assertEqual(got.states, [f"{BOARD}||epic-state --json e-1"])
        other = bash("furrow epic done e-1", store=OTHER_BOARD)
        self.assertEqual(other.states, [f"{OTHER_BOARD}||epic-state --json e-1"])

    def test_the_board_says_which_lane_a_done_writes(self) -> None:
        for lane, lanes, want in (
            ("achieved", RECOMMENDED, "deny"),
            ("dropped", RECOMMENDED, "ask"),
            ("standing", RECOMMENDED, "ask"),
            ("active", RECOMMENDED, "ask"),
            ("shipped", RENAMED, "deny"),
            ("rejected", RENAMED, "ask"),
            ("achieved", RENAMED, "ask"),
        ):
            with self.subTest(lane=lane, done=lanes["epic_done_lane"]):
                got = bash(
                    f"furrow epic move e-1 {lane}",
                    lanes=lanes,
                    states=[epic_row("work", t_1="ready")],
                )
                self.assertEqual(got.decision, want)
                self.assertEqual(len(got.states), 1 if want == "deny" else 0)

    def test_a_verdict_that_cannot_be_read_is_told_to_the_human(self) -> None:
        for name, kw in (
            ("no command", {"projects": False}),
            ("a failure", {"states": "", "states_exit": 2}),
            ("no JSON", {"states": "usage: projects"}),
            ("no row", {"states": []}),
            ("a row without a verdict", {"states": [{"id": "e-1"}]}),
        ):
            with self.subTest(name):
                got = bash("furrow epic done e-1", **kw)
                self.assertEqual(got.decision, "ask")
                lines = got.reason.split("\n")
                self.assertEqual(lines[0], CLOSE + "furrow epic done e-1")
                self.assertIn(self.UNREAD, lines[1])

    def test_an_epic_the_command_does_not_name_is_not_read(self) -> None:
        """Without a name, `projects epic-state` would judge every open epic."""
        for command in (
            "echo e-1 | xargs furrow epic done",
            "echo e-1 | xargs -I{} furrow epic move achieved",
        ):
            with self.subTest(command=command):
                got = bash(command, states=[epic_row("work", t_1="ready")])
                self.assertEqual(got.decision, "ask")
                self.assertEqual(got.states, [])
        got = bash("echo e-1 | xargs furrow epic done")
        self.assertIn(self.UNREAD, got.reason)

    def test_one_finish_that_is_not_in_order_denies_the_whole_call(self) -> None:
        got = bash(
            "furrow epic move e-9 active; furrow epic done e-1",
            states=[epic_row("wait", t_1="waiting")],
        )
        self.assertEqual(got.decision, "deny")
        self.assertEqual(len(got.states), 1)

    def test_it_is_read_before_the_repos_of_the_epic_are_asked(self) -> None:
        got = bash(
            "furrow epic done e-1",
            epic=GLYPH_EPIC,
            hooks={"akira-toriyama/glyph": 1},
            states=[epic_row("work", t_1="ready")],
        )
        self.assertIn("の判定: work", got.reason)
        self.assertEqual(got.hooks, [])

    def test_a_subagent_and_a_call_outside_the_sandbox_get_the_verdict(self) -> None:
        for kw in ({"agent": "a1"}, {"outside": True}):
            with self.subTest(**kw):
                got = bash(
                    "furrow epic done e-1",
                    states=[epic_row("wait", t_1="waiting")],
                    **kw,
                )
                self.assertEqual(got.decision, "deny")
                self.assertIn("の判定: wait", got.reason)

    def test_a_scratch_board_is_not_judged(self) -> None:
        got = bash("furrow epic done e-1", store=SCRATCH, states=[epic_row("work")])
        self.assertIsNone(got.decision)
        self.assertEqual(got.states, [])


if __name__ == "__main__":
    unittest.main()
