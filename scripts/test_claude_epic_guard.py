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

furrow is replaced by a stub at the head of PATH: the real one would make the
results depend on this machine's board config.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from collections.abc import Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-epic-guard"

BOARD = "/Volumes/workspace/github.com/akira-toriyama/projects/.furrow"
OTHER_BOARD = "/Volumes/workspace/github.com/akira-toriyama/other/.furrow"
SCRATCH = "/private/tmp/scratch/.furrow"
CONFIG = f'''# test fixture
[[board]]
path        = "{BOARD}"
scopes      = ["/Volumes/workspace/github.com/akira-toriyama"]

[[board]]
path        = "{OTHER_BOARD}"
'''

# The epic lanes that have a role, as `furrow board --json` prints them: the
# recommended names, and a board that renamed every lane.
RECOMMENDED = {
    "epic_default_lane": "someday",
    "epic_active_lane": "active",
    "epic_closed_lanes": ["achieved", "dropped"],
}
RENAMED = {
    "epic_default_lane": "later",
    "epic_active_lane": "now",
    "epic_closed_lanes": ["shipped", "rejected"],
}

# `furrow board --json` の stub。STUB_LOG に、呼ばれた場所・FURROW_BOARD・引数・
# FURROW_DIR を残す。
STUB = """#!/bin/bash
if [ -n "${STUB_LOG:-}" ]; then
  printf '%s|%s|%s|%s\\n' "$PWD" "${FURROW_BOARD:-}" "$*" "${FURROW_DIR:-}" \\
    >>"$STUB_LOG"
fi
if [ "${STUB_EXIT:-0}" != 0 ]; then
  echo '{"error":{"kind":"validation"}}' >&2
  exit "$STUB_EXIT"
fi
if [ "$1 $2" = "epic show" ] && [ -n "${STUB_EPIC:-}" ]; then
  printf '%s\\n' "$STUB_EPIC"
  exit 0
fi
if [ -n "${FURROW_DIR:-}" ]; then
  printf '{"store":"%s","source":"env",%s}\\n' \\
    "${STUB_DIR_STORE:-$STUB_STORE}" "$STUB_LANES"
  exit 0
fi
printf '{"store":"%s","source":"user-config",%s}\\n' "$STUB_STORE" "$STUB_LANES"
"""


# An epic ready to close: its tasks are done, so it takes a slot in no repo, and
# it still belongs to glyph.
GLYPH_EPIC = json.dumps(
    {
        "id": "e-1",
        "lane": "active",
        "repos": ["akira-toriyama/glyph"],
        "slot_repos": [],
    }
)

CLOSE = "epic の close です: "
CLOSE_SWITCH = "epic の close と active epic の切り替えです: "
SWITCH = "active epic の切り替えです: "
MOVE = "epic の lane の移動です: "
MOVE_SWITCH = "epic の lane の移動と active epic の切り替えです: "
ADD = "既定でない lane に epic を作る操作です: "


class Result:
    def __init__(
        self,
        proc: subprocess.CompletedProcess[str],
        log: list[str],
        hooks: list[str] | None = None,
    ) -> None:
        self.proc = proc
        self.log = log
        self.hooks = hooks or []

    @property
    def decision(self) -> str | None:
        if not self.proc.stdout.strip():
            return None
        got = json.loads(self.proc.stdout)["hookSpecificOutput"]["permissionDecision"]
        assert isinstance(got, str)
        return got

    @property
    def reason(self) -> str:
        got = json.loads(self.proc.stdout)["hookSpecificOutput"][
            "permissionDecisionReason"
        ]
        assert isinstance(got, str)
        return got


def run(
    payload: str,
    *,
    store: str = BOARD,
    config: str | None = CONFIG,
    furrow: bool = True,
    furrow_exit: int = 0,
    dir_store: str | None = None,
    lanes: Mapping[str, object] = RECOMMENDED,
    epic: str | None = None,
    hooks: dict[str, int] | None = None,
    hook_reads_stdin: bool = False,
) -> Result:
    jq = shutil.which("jq")
    if jq is None:  # pragma: no cover - devShell が供給する
        raise unittest.SkipTest("jq not on PATH")
    with tempfile.TemporaryDirectory() as tmp:
        # jq だけを通す bin。jq の親ディレクトリをそのまま PATH に入れると、同じ場所に
        # 居る本物の furrow まで通ってしまう。
        bindir = Path(tmp) / "bin"
        bindir.mkdir()
        (bindir / "jq").symlink_to(jq)
        if furrow:
            stub = bindir / "furrow"
            stub.write_text(STUB)
            stub.chmod(0o755)
        log = Path(tmp) / "furrow.log"
        env = {
            "PATH": os.pathsep.join([str(bindir), "/usr/bin", "/bin"]),
            "HOME": tmp,
            "STUB_STORE": store,
            "STUB_EXIT": str(furrow_exit),
            "STUB_LOG": str(log),
            "STUB_LANES": json.dumps(lanes)[1:-1],
        }
        if dir_store is not None:
            env["STUB_DIR_STORE"] = dir_store
        if epic is not None:
            env["STUB_EPIC"] = epic
        clones = Path(tmp) / "clones"
        env["CLAUDE_EPIC_GUARD_CLONES"] = str(clones)
        for repo, code in (hooks or {}).items():
            hook = clones / repo / "scripts" / "pre-epic-done.sh"
            hook.parent.mkdir(parents=True)
            hook.write_text(
                f'echo "$PWD|$*|${{FURROW_DIR:-}}" >>"{log}.hooks"\n'
                + ("cat >/dev/null\n" if hook_reads_stdin else "")
                + f"echo 'hold from {repo}'\nexit {code}\n"
            )
        if config is None:
            env["FURROW_CONFIG"] = str(Path(tmp) / "nonexistent.toml")
        else:
            cfg = Path(tmp) / "config.toml"
            cfg.write_text(config)
            env["FURROW_CONFIG"] = str(cfg)
        proc = subprocess.run(
            ["bash", str(SCRIPT)],
            input=payload,
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
        lines = log.read_text().splitlines() if log.exists() else []
        hooklog = Path(f"{log}.hooks")
        ran = hooklog.read_text().splitlines() if hooklog.exists() else []
        return Result(proc, lines, ran)


def bash(
    command: str,
    *,
    cwd: str = "/",
    agent: str | None = None,
    outside: object = None,
    **kw: object,
) -> Result:
    tool_input: dict[str, object] = {"command": command}
    if outside is not None:
        tool_input["dangerouslyDisableSandbox"] = outside
    payload: dict[str, object] = {
        "tool_name": "Bash",
        "tool_input": tool_input,
        "cwd": cwd,
    }
    if agent is not None:
        payload["agent_id"] = agent
    return run(json.dumps(payload), **kw)  # type: ignore[arg-type]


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


class ScopeIsTheBoardFurrowReports(unittest.TestCase):
    def test_a_scratch_board_passes(self) -> None:
        got = bash("furrow epic done e-1", store=SCRATCH)
        self.assertIsNone(got.decision)
        self.assertEqual(len(got.log), 1)

    def test_a_copy_of_the_board_passes(self) -> None:
        self.assertIsNone(
            bash("furrow epic done e-1", store="/private/tmp/copy" + BOARD).decision
        )

    def test_no_board_here_passes(self) -> None:
        self.assertIsNone(bash("furrow epic done e-1", furrow_exit=2).decision)

    def test_furrow_is_asked_with_board_json(self) -> None:
        got = bash("furrow epic done e-1")
        self.assertEqual([line.split("|")[2] for line in got.log], ["board --json"])

    def test_furrow_is_asked_from_the_hook_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as where:
            got = bash("furrow epic done e-1", cwd=where)
            self.assertEqual(got.decision, "ask")
            self.assertEqual(
                os.path.realpath(got.log[0].split("|")[0]), os.path.realpath(where)
            )

    def test_a_leading_absolute_cd_wins_over_the_hook_cwd(self) -> None:
        with (
            tempfile.TemporaryDirectory() as where,
            tempfile.TemporaryDirectory() as elsewhere,
        ):
            for lead in (
                f"cd {where}",
                f'cd "{where}"',
                f"cd '{where}'",
                f"cd -- {where}",
            ):
                with self.subTest(lead=lead):
                    got = bash(f"{lead} && furrow epic done e-1", cwd=elsewhere)
                    self.assertEqual(got.decision, "ask")
                    self.assertEqual(
                        os.path.realpath(got.log[0].split("|")[0]),
                        os.path.realpath(where),
                    )

    def test_a_cd_to_a_missing_directory_is_judged_from_its_ancestor(self) -> None:
        with tempfile.TemporaryDirectory() as where:
            got = bash(f"cd {where}/not/made/yet && furrow epic done e-1", cwd="/")
            self.assertEqual(
                os.path.realpath(got.log[0].split("|")[0]), os.path.realpath(where)
            )

    def test_an_inline_furrow_board_reaches_the_read(self) -> None:
        for spelled in ("/x/.furrow", '"/x/.furrow"', "'/x/.furrow'"):
            with self.subTest(spelled=spelled):
                got = bash(f"FURROW_BOARD={spelled} furrow epic done e-1")
                self.assertEqual(got.log[0].split("|")[1], "/x/.furrow")

    def test_an_inline_furrow_dir_reaches_the_read(self) -> None:
        """FURROW_DIR is first in furrow's discovery order: without it the guard
        asked about a fixture and missed the real board named from elsewhere."""
        for spelled in ("/x/.furrow", '"/x/.furrow"', "'/x/.furrow'"):
            with self.subTest(spelled=spelled):
                got = bash(f"FURROW_DIR={spelled} furrow epic done e-1")
                self.assertEqual(got.log[0].split("|")[3], "/x/.furrow")
                self.assertEqual(got.log[0].split("|")[1], "")

    def test_a_leading_cd_ended_by_a_semicolon_or_a_newline_is_followed(self) -> None:
        with (
            tempfile.TemporaryDirectory() as where,
            tempfile.TemporaryDirectory() as elsewhere,
        ):
            for sep in ("; ", "\n"):
                with self.subTest(sep=sep):
                    got = bash(f"cd {where}{sep}furrow epic done e-1", cwd=elsewhere)
                    self.assertEqual(
                        os.path.realpath(got.log[0].split("|")[0]),
                        os.path.realpath(where),
                    )

    def test_a_command_with_its_own_config_home_passes(self) -> None:
        got = bash("XDG_CONFIG_HOME=/private/tmp/rig furrow epic done e-1")
        self.assertIsNone(got.decision)
        self.assertEqual(got.log, [])


class QuotedTextIsNotACommand(unittest.TestCase):
    """初版は生の文字列で照合し、引用符の中の区切り文字（; & ` ( と行頭）を
    コマンドの始まりと読んだ。レビューが実物の commit メッセージと task 本文で
    再現した。"""

    def assert_allowed_without_asking_furrow(self, command: str) -> None:
        got = bash(command)
        self.assertIsNone(got.decision, command)
        self.assertEqual(got.proc.stdout, "")
        self.assertEqual(got.log, [], f"furrow was consulted for: {command}")

    def test_mentions_inside_quotes(self) -> None:
        for command in (
            "git commit -m 'asks before `furrow epic move|done` runs'",
            'furrow note t-9cby "applied; furrow epic done e-1 awaits the human"',
            'echo "(furrow epic done e-1 now)"',
            'echo "a & furrow epic done e-1"',
            'git commit -m "subject\n\nfurrow epic done e-1 now asks"',
            "printf '%s\n' 'x' | grep -c ';furrow epic done e-1'",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_a_heredoc_body_is_data(self) -> None:
        for command in (
            "git commit -F - <<'EOF'\nsubject\n\nfurrow epic done e-1 is gated\nEOF",
            "furrow note t-1 -F - <<EOF\nfurrow epic move e-1 active\nEOF\nfurrow sync",
            "cat > msg <<-MSG\n\tfurrow epic done e-1\n\tMSG\ngit commit -F msg",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_a_comment_is_data(self) -> None:
        self.assert_allowed_without_asking_furrow(
            "# later; furrow epic done e-1\nfurrow sync"
        )
        self.assert_allowed_without_asking_furrow(
            "furrow sync # then: furrow epic done e-1"
        )


class CommandPositionsSurviveTheMasking(unittest.TestCase):
    def assert_asks(self, command: str) -> None:
        self.assertEqual(bash(command).decision, "ask", command)

    def test_command_substitution_inside_double_quotes_runs(self) -> None:
        self.assert_asks('out="$(furrow epic done e-1 --json)"')
        self.assert_asks('echo "result: `furrow epic done e-1`"')
        self.assert_asks('echo "$(echo "$(furrow epic done e-1)")"')

    def test_backticks_at_the_top_level_run(self) -> None:
        self.assert_asks("x=`furrow epic done e-1`")

    def test_a_real_command_after_quoted_text(self) -> None:
        self.assert_asks('furrow note t-1 "it\'s fine" && furrow epic done e-1')
        self.assert_asks(
            "furrow note t-1 -F - <<'EOF'\nit's done\nEOF\nfurrow epic done e-1"
        )
        self.assert_asks("# don't forget the epic\nfurrow epic done e-1")
        self.assert_asks("echo 'a) b' && (furrow epic done e-1)")

    def test_a_scan_that_ends_inside_a_quote_falls_back_to_the_raw_text(self) -> None:
        self.assert_asks('echo "never closed; furrow epic done e-1')

    def test_a_heredoc_whose_delimiter_never_comes_masks_nothing(self) -> None:
        self.assert_asks("cat <<EOF\nbody\nfurrow epic done e-1")

    def test_a_here_string_is_not_a_heredoc(self) -> None:
        self.assert_asks("cat <<< word\nfurrow epic done e-1")

    def test_more_spellings(self) -> None:
        for command in (
            "furrow --json=true epic done e-1",
            'MSG="a b" furrow epic done e-1',
            "command furrow epic done e-1",
            "exec furrow epic done e-1",
            "time furrow epic done e-1",
            "furrow \\\n  epic \\\n  done e-1",
            "for e in e-1 e-2; do furrow epic done $e; done",
            "if furrow epic done e-1; then echo ok; fi",
            "furrow sync && ! furrow epic move e-1 someday",
            "step furrow epic done e-1",
            "xargs furrow epic done < ids.txt",
            "sudo env furrow epic done e-1",
        ):
            with self.subTest(command=command):
                self.assert_asks(command)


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


class TheLexerDoesNotHideRealCalls(unittest.TestCase):
    """2 回目のレビューが見つけた見逃し。引用符と heredoc を別々の走査で隠した版は、
    引用符やコメントの中の `<<EOF` を heredoc の始まりと読み、後ろの本物のコマンドを
    隠した。どれも初版（生の文字列で照合）は ask を返していた。"""

    def assert_asks(self, command: str) -> None:
        self.assertEqual(bash(command).decision, "ask", command)

    def test_a_heredoc_marker_inside_a_quote_or_a_comment_starts_nothing(self) -> None:
        self.assert_asks(
            'git commit -m "a <<EOF body"\nfurrow epic done e-1\ncat <<EOF\nx\nEOF'
        )
        self.assert_asks(
            "# body goes in <<EOF below\nfurrow epic done e-1\ncat <<EOF\nnote\nEOF"
        )

    def test_a_heredoc_fed_to_a_shell_is_code(self) -> None:
        for command in (
            "bash <<'EOF'\nfurrow epic done e-1\nEOF",
            "sh -s <<EOF\nset -e\nfurrow epic done e-1\nEOF",
            "sudo /bin/bash <<EOF\nfurrow epic done e-1\nEOF",
        ):
            with self.subTest(command=command):
                self.assert_asks(command)

    def test_quoting_the_first_lexer_lost_track_of(self) -> None:
        for command in (
            "echo $'can\\'t'\nfurrow epic done e-1 # don't",
            'echo "${a:-"it\'s"}"; furrow epic done e-1; echo "${b:-"that\'s"}"',
            "echo ${x:-a #b}; furrow epic done e-1",
            "echo \\ #; furrow epic done e-1",
        ):
            with self.subTest(command=command):
                self.assert_asks(command)

    def test_a_substitution_closes_at_its_own_parenthesis(self) -> None:
        got = bash('echo "$(furrow epic done e-1)" -h')
        self.assertEqual(got.decision, "ask")
        self.assertEqual(
            got.reason.split("\n")[0], "epic の close です: furrow epic done e-1"
        )

    def test_a_case_arm_and_wrappers_with_arguments(self) -> None:
        for command in (
            "case $v in done) furrow epic done e-1;; esac",
            "timeout 30 furrow epic done e-1",
            "nice -n 5 furrow epic done e-1",
        ):
            with self.subTest(command=command):
                self.assert_asks(command)

    def test_a_mention_does_not_silence_a_real_call(self) -> None:
        """FURROW_DIR / XDG_CONFIG_HOME は、その呼び出しの前の代入だけを見る。"""
        for command in (
            'furrow note t-1 "try FURROW_DIR=/tmp/x next" && furrow epic done e-1',
            "FURROW_DIR=/tmp/fixture/.furrow furrow ls; furrow epic done e-1",
            'furrow note t-1 "a rig: XDG_CONFIG_HOME=/tmp/r" && furrow epic done e-1',
            "XDG_CONFIG_HOME=/tmp/rig furrow ls; furrow epic done e-1",
        ):
            with self.subTest(command=command):
                got = bash(command)
                self.assertEqual(got.decision, "ask")
                self.assertEqual([line.split("|")[3] for line in got.log], [""])

    def test_each_call_is_judged_against_its_own_board(self) -> None:
        got = bash(
            "FURROW_DIR=/scratch/.furrow furrow epic done e-1; furrow epic done e-2",
            dir_store=SCRATCH,
        )
        self.assertEqual(got.decision, "ask")
        self.assertIn(": furrow epic done e-2\n", got.reason)
        self.assertNotIn("e-1", got.reason)

    def test_a_long_command_stays_inside_the_hook_timeout(self) -> None:
        """reduce で出力を状態に溜めた版は 100000 字に 21 秒、130000 字で 30 秒の
        timeout を超えた。1 字ずつ出す foreach は長さに比例する。"""
        body = "\n".join(
            f"line {i}: it's text, not furrow epic done" for i in range(4500)
        )
        command = f"cat > notes.md <<'EOF'\n{body}\nEOF\nfurrow epic done e-1"
        self.assertGreater(len(command), 190_000)
        started = time.monotonic()
        got = bash(command)
        self.assertEqual(got.decision, "ask")
        self.assertLess(time.monotonic() - started, 20)

    def test_a_command_too_long_to_lex_is_matched_raw(self) -> None:
        pad = "x" * 200_001
        self.assertEqual(bash(f"echo {pad}\nfurrow epic done e-1").decision, "ask")


class TheLexerDoesNotInventCalls(unittest.TestCase):
    def assert_allowed_without_asking_furrow(self, command: str) -> None:
        got = bash(command)
        self.assertIsNone(got.decision, command)
        self.assertEqual(got.log, [], f"furrow was consulted for: {command}")

    def test_heredoc_delimiters_of_any_shape(self) -> None:
        for command in (
            "cat <<END-MSG\nfurrow epic done e-1\nEND-MSG",
            "cat <<EOF.txt\nfurrow epic done e-1\nEOF.txt",
            "cat <<A <<B\nx\nA\nfurrow epic done e-1\nB",
            'cat <<"E O F"\nfurrow epic done e-1\nE O F\nfurrow sync',
            "cat <<\\EOF\nfurrow epic done e-1\nEOF",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_an_escaped_dollar_and_a_quoted_default(self) -> None:
        self.assert_allowed_without_asking_furrow('echo "\\$(furrow epic done e-1)"')
        self.assert_allowed_without_asking_furrow(
            'echo "${x:-"a; furrow epic done e-1"}"'
        )

    def test_a_shift_is_not_a_heredoc(self) -> None:
        got = bash("echo $((1<<2))\nfurrow epic done e-1")
        self.assertEqual(got.decision, "ask")


class TheDialogShowsTheCommandAsWritten(unittest.TestCase):
    def test_wide_spaces_inside_an_argument_survive(self) -> None:
        got = bash('furrow epic move e-1 active --note "a　b"')
        self.assertIn('--note "a　b"', got.reason)

    def test_text_before_the_command_does_not_shift_the_span(self) -> None:
        got = bash('furrow note t-1 "日本語の本文 🙂" && furrow epic done e-1')
        self.assertEqual(
            got.reason.split("\n")[0], "epic の close です: furrow epic done e-1"
        )


class RoundThree(unittest.TestCase):
    """3 回目のレビューが見つけたもの。字句解析の骨組みは保ち、読めていなかった形を
    足した。"""

    def assert_asks(self, command: str, **kw: object) -> Result:
        got = bash(command, **kw)  # type: ignore[arg-type]
        self.assertEqual(got.decision, "ask", command)
        return got

    def assert_allowed(self, command: str, **kw: object) -> Result:
        got = bash(command, **kw)  # type: ignore[arg-type]
        self.assertIsNone(got.decision, command)
        return got

    def test_xargs_with_a_placeholder(self) -> None:
        self.assert_asks(
            "furrow epic ls --json | jq -r '.[].id' | xargs -I{} furrow epic done {}"
        )
        self.assert_asks("echo e-1 | xargs -I {} furrow epic done {}")

    def test_a_redirection_in_front_of_the_command(self) -> None:
        self.assert_asks(">/dev/null furrow epic done e-1")
        self.assert_asks("2>&1 furrow epic done e-1")

    def test_a_heredoc_piped_to_a_shell_is_code(self) -> None:
        self.assert_asks("cat <<EOF | bash\nfurrow epic done e-1\nEOF")
        self.assert_asks("cat <<'EOF' | sh -s\nfurrow epic done e-1\nEOF")

    def test_a_substitution_in_an_unquoted_heredoc_body_runs(self) -> None:
        body = "closed: $(furrow epic done e-1 --json | jq -r .id)"
        got = self.assert_asks(f"furrow note t-1 -F - <<EOF\n{body}\nEOF")
        self.assertEqual(
            got.reason.split("\n")[0], "epic の close です: furrow epic done e-1 --json"
        )
        self.assert_asks("cat <<EOF\nnow `furrow epic done e-1`\nEOF")

    def test_a_quoted_heredoc_body_stays_literal(self) -> None:
        body = "closed: $(furrow epic done e-1 --json | jq -r .id)"
        for intro in ("<<'EOF'", '<<"EOF"', "<<\\EOF"):
            with self.subTest(intro=intro):
                self.assert_allowed(f"furrow note t-1 -F - {intro}\n{body}\nEOF")
        self.assert_allowed("cat <<EOF\nescaped \\$(furrow epic done e-1)\nEOF")

    def test_a_heredoc_inside_a_substitution_closed_on_its_delimiter_line(self) -> None:
        self.assert_asks("x=$(cat <<EOF\nhi\nEOF)\nfurrow epic done e-1")
        self.assert_asks(
            "git commit -m \"$(cat <<'EOF'\nit's done\nEOF\n)\" && furrow epic done e-1"
        )

    def test_a_shift_inside_arithmetic_is_not_a_heredoc(self) -> None:
        loop = "for e in e-1; do furrow epic done $e; done"
        self.assert_asks(f"mask=$((1 << bit))\n{loop}")
        self.assert_asks(f"(( flags << shift ))\n{loop}")
        self.assert_asks(f'echo "$((1 << bit))"\n{loop}')

    def test_a_hash_after_a_substitution_is_not_a_comment(self) -> None:
        self.assert_asks("echo $(date)#x; furrow epic done e-1")

    def test_the_fallback_still_sees_keywords_and_wrappers(self) -> None:
        pad = "x" * 200_001
        for tail in (
            "for e in e-1; do furrow epic done $e; done",
            "go run ./cmd/furrow epic done e-1",
            "if true; then furrow epic done e-1; fi",
            "timeout 30 furrow epic done e-1",
            "xargs -I{} furrow epic done {}",
        ):
            with self.subTest(tail=tail):
                self.assert_asks(f"echo {pad}\n{tail}")

    def test_the_fallback_does_not_read_prose_as_a_call(self) -> None:
        pad = "x" * 200_001
        self.assert_allowed(
            f"echo {pad}\necho the hook asks before furrow epic done runs"
        )

    def test_a_stack_deeper_than_the_cap_falls_back(self) -> None:
        nest = '"$(echo ' * 300
        started = time.monotonic()
        self.assert_asks(f"echo {nest}\nfurrow epic done e-1")
        self.assertLess(time.monotonic() - started, 10)

    def test_an_assignment_holding_a_substitution_stays_one_word(self) -> None:
        """`)` で照合をやり直し、前に置いた FURROW_DIR を落としていた。"""
        for value in (
            '"$(mktemp -d)/.furrow"',
            "$(mktemp -d)/.furrow",
            "`mktemp -d`/x",
        ):
            with self.subTest(value=value):
                got = self.assert_allowed(
                    f"FURROW_DIR={value} furrow epic done e-1", dir_store=SCRATCH
                )
                self.assertEqual(len(got.log), 1)
                self.assertNotEqual(got.log[0].split("|")[3], "")

    def test_an_assignment_from_a_substitution_does_not_hide_the_call(self) -> None:
        got = self.assert_asks('NOTE="$(cat note.md)" furrow epic done e-1')
        self.assertEqual(
            got.reason.split("\n")[0],
            'epic の close です: NOTE="$(cat note.md)" furrow epic done e-1',
        )

    def test_a_call_inside_and_a_call_outside_a_substitution(self) -> None:
        got = self.assert_asks(
            'X="$(furrow epic done e-1)" furrow epic move e-2 active'
        )
        self.assertEqual(
            [line.split(": ")[0] for line in got.reason.split("\n")[:2]],
            ["active epic の切り替えです", "epic の close です"],
        )

    def test_a_cd_that_is_not_the_first_word_is_followed(self) -> None:
        with (
            tempfile.TemporaryDirectory() as where,
            tempfile.TemporaryDirectory() as hook,
        ):
            real = os.path.realpath(where)
            for command in (
                f"cd {where} || exit 1\nfurrow epic done e-1",
                f"cd {where} 2>/dev/null && furrow epic done e-1",
                f"set -e; cd {where}; furrow epic done e-1",
                f"(cd {where} && furrow epic done e-1)",
                f"pushd {where} >/dev/null; furrow epic done e-1",
                f"builtin cd -- {where} && furrow epic done e-1",
            ):
                with self.subTest(command=command):
                    got = self.assert_asks(command, cwd=hook)
                    self.assertEqual(os.path.realpath(got.log[0].split("|")[0]), real)

    def test_a_quoted_cd_path_with_a_space_is_followed(self) -> None:
        with (
            tempfile.TemporaryDirectory() as base,
            tempfile.TemporaryDirectory() as hook,
        ):
            where = Path(base) / "a b"
            where.mkdir()
            got = self.assert_asks(f'cd "{where}" && furrow epic done e-1', cwd=hook)
            self.assertEqual(
                os.path.realpath(got.log[0].split("|")[0]), os.path.realpath(where)
            )

    def test_each_call_reads_the_cd_in_front_of_it(self) -> None:
        with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
            got = self.assert_asks(
                f"cd {one} && furrow epic done e-1; cd {two} && furrow epic done e-2"
            )
            self.assertEqual(
                [os.path.realpath(line.split("|")[0]) for line in got.log],
                [os.path.realpath(one), os.path.realpath(two)],
            )

    def test_a_board_that_resolves_nowhere_is_asked_once_not_per_call(self) -> None:
        calls = "; ".join(f"furrow epic done e-{n}" for n in range(40))
        got = self.assert_allowed(calls, furrow_exit=2)
        self.assertEqual(len(got.log), 1)


class WhereACallRuns(unittest.TestCase):
    """4 回目のレビューと transcript の再生から。シェルに聞かないと分からない場所への
    cd（`cd "$tmp"`、`cd "$(mktemp -d)"`）の後ろの呼び出しを hook の cwd で判定すると、
    scratch board でのドリルに確認が出る。この機械の transcript では、そういう cd の
    後ろの 27 回は全部ドリルだった。"""

    def where_asked(self, got: Result) -> list[str]:
        return [os.path.realpath(line.split("|")[0]) for line in got.log]

    def test_a_cd_that_needs_the_shell_leaves_the_place_unknown(self) -> None:
        for command in (
            'cd "$(mktemp -d)" && furrow init && furrow epic move e-1 active',
            'tmp=$(mktemp -d); cd "$tmp" && furrow epic move e-1 active',
            "cd $E/a && furrow epic done $EID >/dev/null",
            'cd "$S/work"\nfurrow epic move "$C" someday',
            "cd - && furrow epic done e-1",
            "pushd && furrow epic done e-1",
            "popd; furrow epic done e-1",
        ):
            with self.subTest(command=command):
                got = bash(command)
                self.assertIsNone(got.decision)
                self.assertEqual(got.log, [])

    def test_an_absolute_cd_after_an_unknown_one_is_known_again(self) -> None:
        with tempfile.TemporaryDirectory() as where:
            got = bash(
                f'cd "$T" && furrow epic done e-1; cd {where} && furrow epic done e-2'
            )
            self.assertEqual(got.decision, "ask")
            self.assertNotIn("e-1", got.reason)
            self.assertEqual(self.where_asked(got), [os.path.realpath(where)])

    def test_a_directory_made_by_the_same_command_is_judged_from_its_parent(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as base:
            new = f"{base}/drill/board"
            got = bash(
                f"mkdir -p {new} && cd {new} && furrow init"
                " && furrow epic move e-1 active"
            )
            self.assertEqual(self.where_asked(got), [os.path.realpath(base)])

    def test_relative_moves_are_joined(self) -> None:
        with tempfile.TemporaryDirectory() as base:
            (Path(base) / "a" / "b").mkdir(parents=True)
            real = os.path.realpath(base)
            for moves, want in (
                (f"cd {base} && cd a", f"{real}/a"),
                (f"cd {base}/a; cd b; cd ..", f"{real}/a"),
                (f"cd {base}/a/b && cd ../..", real),
            ):
                with self.subTest(moves=moves):
                    got = bash(f"{moves} && furrow epic done e-1")
                    self.assertEqual(self.where_asked(got), [want])

    def test_a_cd_target_is_read_through_a_variable_the_command_assigns(self) -> None:
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as where,
        ):
            real = os.path.realpath(where)
            for command in (
                f'S={where}; cd "$S" || exit 1; furrow epic done e-1',
                f'B={where}; S="$B/not-made"; cd "${{S}}" && furrow epic done e-1',
                f"export REPO='{where}'\ncd $REPO && furrow epic done e-1",
            ):
                with self.subTest(command=command):
                    got = bash(command, cwd=hook)
                    self.assertEqual(got.decision, "ask")
                    self.assertEqual(self.where_asked(got), [real])

    def test_a_case_arm_does_not_end_the_cd_in_front_of_it(self) -> None:
        """drill の定型。case の `)` を group の閉じと数えると cd を捨て、hook の cwd で
        判定して scratch board に確認を出した（transcript の再生で 6 回）。"""
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as where,
        ):
            got = bash(
                f'S={where}; cd "$S" || exit 1\n'
                'case "$Q" in "$S"/*|/private"$S"/*) ;; *) echo ABORT; exit 1;; esac\n'
                'furrow epic move "$A" active >/dev/null 2>&1',
                cwd=hook,
            )
            self.assertEqual(self.where_asked(got), [os.path.realpath(where)])

    def test_a_call_in_a_case_arm_is_a_call(self) -> None:
        got = bash(
            "case $v in close) furrow epic done e-1 ;; *) furrow epic ls ;; esac"
        )
        self.assertEqual(got.decision, "ask")
        self.assertEqual(
            got.reason.split("\n")[0], "epic の close です: furrow epic done e-1"
        )

    def test_home_is_a_known_place(self) -> None:
        got = bash(
            "cd && furrow epic done e-1; cd ~ && furrow epic done e-2;"
            ' cd "$HOME" && furrow epic done e-3'
        )
        self.assertEqual(len(set(self.where_asked(got))), 1)
        self.assertIn("e-3", got.reason)
        self.assertEqual(got.decision, "ask")

    def test_a_cd_that_ended_with_its_subshell_is_not_followed(self) -> None:
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as away,
        ):
            for command in (
                f"(cd {away} && ls) && furrow epic done e-1",
                f"( cd {away} && true ); furrow epic move e-1 active",
                f"pushd {away} && popd && furrow epic done e-1",
                f"pushd {away} >/dev/null; ls; popd >/dev/null; furrow epic done e-1",
            ):
                with self.subTest(command=command):
                    got = bash(command, cwd=hook)
                    self.assertEqual(got.decision, "ask")
                    self.assertEqual(self.where_asked(got), [os.path.realpath(hook)])

    def test_a_cd_behind_a_keyword_is_followed(self) -> None:
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as where,
        ):
            got = bash(f"if cd {where}; then furrow epic done e-1; fi", cwd=hook)
            self.assertEqual(self.where_asked(got), [os.path.realpath(where)])

    def test_places_already_read_are_not_read_again(self) -> None:
        with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
            calls = "; ".join(
                f"cd {one if n % 2 else two} && furrow epic done e-{n}"
                for n in range(40)
            )
            got = bash(calls)
            self.assertEqual(got.decision, "ask")
            self.assertEqual(len(got.log), 2)


class AShellNameThatIsOnlyAnArgument(unittest.TestCase):
    """heredoc の本文をコードと読むのは、その行の pipeline のコマンド語が shell の
    ときだけ。行のどこかに shell の名前があるだけで本文を読んだ版は、file へ書く
    heredoc に確認を出した。"""

    BODY = "furrow epic done e-1"

    def test_the_body_stays_data(self) -> None:
        for intro in (
            "echo sh; cat > notes.md <<EOF",
            "which bash && cat > notes.md <<'EOF'",
            "ls /bin/zsh; cat > notes.md <<'EOF'",
            "shellcheck -s bash - <<'EOF'",
            "grep -n sh <<'EOF'",
            "cat > /tmp/zsh <<'EOF'",
            "cat > run.sh <<EOF",
        ):
            with self.subTest(intro=intro):
                got = bash(f"{intro}\n{self.BODY}\nEOF")
                self.assertIsNone(got.decision)
                self.assertEqual(got.log, [])

    def test_the_body_is_a_script(self) -> None:
        for intro in (
            "bash <<EOF",
            "sudo /bin/bash <<'EOF'",
            "FOO=1 env sh -s <<EOF",
            "cat <<EOF | sh",
            "cat <<'EOF' | sudo bash -s",
            "if true; then bash <<EOF",
            "true && zsh <<EOF",
        ):
            with self.subTest(intro=intro):
                self.assertEqual(bash(f"{intro}\n{self.BODY}\nEOF").decision, "ask")

    def test_a_comment_after_a_subshell(self) -> None:
        got = bash("(make)# don't\nfurrow epic done e-1 # can't")
        self.assertEqual(got.decision, "ask")


class RoundFive(unittest.TestCase):
    """5 回目のレビュー（4 回目の直しだけを見せた）が見つけたもの。"""

    BODY = "furrow epic done e-1"

    def where_asked(self, got: Result) -> list[str]:
        return [os.path.realpath(line.split("|")[0]) for line in got.log]

    def test_a_shell_heredoc_stays_code_whatever_follows_on_the_line(self) -> None:
        """`2>&1` の & や後ろの && ; で shell の印を消し、本文を隠していた。"""
        for intro in (
            "bash <<'EOF' 2>&1 | tail -20",
            "bash <<'EOF' 2>&1 | pare",
            "bash <<'EOF' && echo ok",
            "bash <<'EOF'; echo ok",
            "bash -s <<'EOF' > /tmp/out.txt 2>&1",
            "bash <<EOF &>/dev/null",
            "cat <<EOF | bash 2>&1 | tail",
            "cat <<EOF | grep -v x | sh",
        ):
            with self.subTest(intro=intro):
                self.assertEqual(bash(f"{intro}\n{self.BODY}\nEOF").decision, "ask")

    def test_a_shell_after_the_pipeline_does_not_claim_the_heredoc(self) -> None:
        for intro in (
            "cat > n.md <<EOF; bash -n x.sh",
            "cat > n.md <<EOF || sh -c :",
            "cat > /tmp/x.md <<'EOF' && sh scripts/check.sh",
            "cat > n.md <<EOF & bash x.sh",
            "bash x.sh | cat > n.md <<EOF",
        ):
            with self.subTest(intro=intro):
                got = bash(f"{intro}\n{self.BODY}\nEOF")
                self.assertIsNone(got.decision)
                self.assertEqual(got.log, [])

    def test_a_drill_with_many_moves_still_passes(self) -> None:
        hops = "; ".join(["cd a", "cd ..", "cd b", "cd .."] * 3)
        got = bash(
            f'S=$(mktemp -d); cd "$S"; mkdir a b; {hops}; furrow init && {self.BODY}'
        )
        self.assertIsNone(got.decision)
        self.assertEqual(got.log, [])

    def test_a_cd_inside_a_substitution_moves_the_calls_inside_it_only(self) -> None:
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as where,
        ):
            inside = bash(f"x=$(cd {where} && {self.BODY})", cwd=hook)
            self.assertEqual(self.where_asked(inside), [os.path.realpath(where)])
            after = bash(f"x=$(cd {where} && pwd); {self.BODY}", cwd=hook)
            self.assertEqual(self.where_asked(after), [os.path.realpath(hook)])
            both = bash(f'cd {where}; x="$({self.BODY})"', cwd=hook)
            self.assertEqual(self.where_asked(both), [os.path.realpath(where)])

    def test_cd_targets_as_sessions_write_them(self) -> None:
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as base,
        ):
            (Path(base) / "repo").mkdir()
            real = os.path.realpath(base) + "/repo"
            for move in (
                f'cd "{base}"/repo',
                f'R={base}; cd "$R"/repo',
                f"cd -P {base}/repo",
                f"cd -L -- {base}/repo",
            ):
                with self.subTest(move=move):
                    got = bash(f"{move} && {self.BODY}", cwd=hook)
                    self.assertEqual(self.where_asked(got), [real])

    def test_a_case_arm_inside_a_group_does_not_end_the_cd(self) -> None:
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as where,
        ):
            got = bash(
                f"(cd {where}; case $x in a) echo;; (b) echo;; esac; {self.BODY})",
                cwd=hook,
            )
            self.assertEqual(self.where_asked(got), [os.path.realpath(where)])

    def test_a_hash_after_a_process_substitution_is_not_a_comment(self) -> None:
        self.assertEqual(bash(f"cat <(echo a)#x; {self.BODY}").decision, "ask")
        self.assertEqual(bash(f"diff <({self.BODY}) /dev/null").decision, "ask")

    def test_popd_brings_back_an_unknown_place_as_unknown(self) -> None:
        got = bash(f'cd "$tmp"; pushd sub; popd; {self.BODY}')
        self.assertIsNone(got.decision)
        self.assertEqual(got.log, [])

    def test_a_marker_character_in_the_command_is_plain_text(self) -> None:
        self.assertIsNone(bash(f"echo x\u0001{self.BODY}").decision)
        with tempfile.TemporaryDirectory() as hook:
            got = bash(f"echo x\u0001cd /private/tmp ; {self.BODY}", cwd=hook)
            self.assertEqual(self.where_asked(got), [os.path.realpath(hook)])


class RoundSix(unittest.TestCase):
    """6 回目のレビュー（5 回目の直しだけを見せた）が見つけた、その直し自身の後退。
    括弧は数えるのではなく対応づける。置換（`$( )`、`<( )`、バッククォート）は
    それ自身のコマンド列で、外の pipeline の shell の印を引き継がない。"""

    BODY = "furrow epic done e-1"

    def where_asked(self, got: Result) -> list[str]:
        return [os.path.realpath(line.split("|")[0]) for line in got.log]

    def test_a_group_closed_right_after_esac_ends_its_cd(self) -> None:
        """`esac)` の `)` を case の pattern の終わりと読み、subshell を
        閉じなかった。"""
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as away,
        ):
            group = f"(cd {away}; case $x in a) :;; esac)"
            for command in (
                f"{group}; {self.BODY}",
                f"{group} && {self.BODY}",
                f"{group}\n{self.BODY}",
                f"for i in 1; do {group}; done; {self.BODY}",
            ):
                with self.subTest(command=command):
                    got = bash(command, cwd=hook)
                    self.assertEqual(self.where_asked(got), [os.path.realpath(hook)])

    def test_a_cd_in_a_closed_substitution_does_not_reach_a_later_group(self) -> None:
        """閉じた括弧と開いた括弧の数を比べるだけだと、後ろの group の `(` が前の
        `$( )` の `)` を打ち消し、終わった cd を後ろの呼び出しに効かせた。"""
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as away,
        ):
            for command in (
                f"x=$(cd {away}; pwd); (echo; {self.BODY})",
                f"x=$(cd {away}; pwd); y=$(echo; {self.BODY})",
                f"V=$(cd {away} && git describe 2>/dev/null)\n"
                f'if [ -n "$V" ]; then (set -x; {self.BODY}); fi',
                f'ROOT=$(cd "$S" && pwd); if [ -d x ]; then (echo; {self.BODY}); fi',
                f"x=`echo; cd {away}; pwd`; {self.BODY}",
            ):
                with self.subTest(command=command):
                    got = bash(command, cwd=hook)
                    self.assertEqual(got.decision, "ask")
                    self.assertEqual(self.where_asked(got), [os.path.realpath(hook)])

    def test_a_cd_still_reaches_the_groups_opened_after_it(self) -> None:
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as where,
        ):
            for command in (
                f"(cd {where}; (echo; ({self.BODY})))",
                f"cd {where}; x=$(echo; {self.BODY})",
                f"x=`cd {where} && {self.BODY}`",
            ):
                with self.subTest(command=command):
                    got = bash(command, cwd=hook)
                    self.assertEqual(self.where_asked(got), [os.path.realpath(where)])

    def test_a_cd_target_holding_a_substitution_needs_the_shell(self) -> None:
        """置換の中の `cd "$(dirname "$0")"` を、target の無い cd（= HOME）と
        読んでいた。"""
        idiom = 'ROOT=$(cd "$(dirname "$0")" && pwd)'
        with tempfile.TemporaryDirectory() as hook:
            for command in (
                f"{idiom}\nout=$(set -x; {self.BODY} 2>&1)",
                f"bash <<'EOF'\n{idiom}\n(\n  {self.BODY}\n)\nEOF",
            ):
                with self.subTest(command=command):
                    got = bash(command, cwd=hook)
                    self.assertEqual(self.where_asked(got), [os.path.realpath(hook)])
            inside = bash(f'x=$(cd "$(mktemp -d)" && {self.BODY})', cwd=hook)
            self.assertIsNone(inside.decision)
            self.assertEqual(inside.log, [])

    def test_a_substitution_is_a_command_list_of_its_own(self) -> None:
        heredoc = f"<<'EOF'\n{self.BODY}\nEOF\n"
        for command in (
            f"diff <(bash {heredoc}) expected.txt",
            f'while read -r l; do echo "$l"; done < <(bash {heredoc})',
            f"cat <(sh {heredoc})",
            f"echo $(bash {heredoc})",
            f'X="$(mktemp -d)/x" bash {heredoc}',
            f"cat <<'EOF' | sed \"s/@/$(id -u; true)/\" | bash\n{self.BODY}\nEOF",
        ):
            with self.subTest(command=command):
                self.assertEqual(bash(command).decision, "ask")
        for command in (
            f"bash x.sh <(cat {heredoc})",
            f"sh check.sh <(cat {heredoc}) | tail",
            f'bash scripts/x.sh "$(cat {heredoc})"',
            f"cat <<'EOF' > \"$(bash ./where.sh)/n.md\"\n{self.BODY}\nEOF",
        ):
            with self.subTest(command=command):
                got = bash(command)
                self.assertIsNone(got.decision)
                self.assertEqual(got.log, [])

    def test_a_pipe_or_a_redirection_spelled_with_two_characters(self) -> None:
        """`|&` は pipe、`>|` は redirection。どちらも pipeline を終わらせない。"""
        for intro in ("cat <<'EOF' |& bash", "bash >| /tmp/log <<'EOF'"):
            with self.subTest(intro=intro):
                self.assertEqual(bash(f"{intro}\n{self.BODY}\nEOF").decision, "ask")

    def test_two_heredocs_on_a_line_are_read_in_their_order(self) -> None:
        intro = "cat > n.md <<'B'; bash <<'A'"
        data_first = bash(f"{intro}\n{self.BODY}\nB\necho hi\nA")
        self.assertIsNone(data_first.decision)
        self.assertEqual(data_first.log, [])
        self.assertEqual(bash(f"{intro}\ntext\nB\n{self.BODY}\nA").decision, "ask")

    def test_pushd_n_is_not_followed_to_its_argument(self) -> None:
        """`pushd -n S` は移動しない。hook は `-n` を target と読むので S へは行かず、
        その名前の directory が無ければ hook の cwd で判定する（option として
        読んでいるわけではない）。"""
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as away,
        ):
            got = bash(f"pushd -n {away} >/dev/null; {self.BODY}", cwd=hook)
            self.assertEqual(self.where_asked(got), [os.path.realpath(hook)])

    def test_a_cd_closed_by_a_backtick_leaves_the_next_substitution_alone(
        self,
    ) -> None:
        """7 回目のレビュー。cd の target にバッククォートを含めると、閉じの
        バッククォートの後ろ（inner view では隠した文字で、区切りではない）まで
        target が伸び、次の置換の cd を飲み込んだ。"""
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as where,
        ):
            got = bash(f"a=`cd /tmp`; b=$(cd {where} && {self.BODY})", cwd=hook)
            self.assertEqual(self.where_asked(got), [os.path.realpath(where)])

    def test_marker_characters_and_heredoc_runs_stay_inside_the_timeout(self) -> None:
        """U+0001 を gsub で置き換えた版は 56000 字に 14 秒。1 行に並んだ heredoc を
        shell の語ごとに全部なめた版は、数の 2 乗の時間がかかった。"""
        for command in (
            "\u0001" * 80_000 + f"; {self.BODY}",
            "sh <<E | " * 8_000 + f"true\n{self.BODY}",
        ):
            with self.subTest(length=len(command)):
                started = time.monotonic()
                self.assertEqual(bash(command).decision, "ask")
                self.assertLess(time.monotonic() - started, 12)


BIN = "task を bin に入れる操作です: "


class AsksBeforeAMoveIntoBin(unittest.TestCase):
    """The three ways into the lane bin (user decision 2026-12-01, projects
    t-021m): a move whose last positional argument is bin, and a set or an add
    whose --lane is bin."""

    def test_the_three_commands_ask_and_are_named(self) -> None:
        for command in (
            "furrow move t-1 bin",
            "furrow set t-1 --lane bin",
            'furrow add "an idea" --lane bin -e e-1',
        ):
            with self.subTest(command=command):
                got = bash(command)
                self.assertEqual(got.decision, "ask")
                self.assertEqual(got.reason.split("\n")[0], BIN + command)

    def test_spellings_of_the_lane(self) -> None:
        for command in (
            "furrow move t-1 t-2 t-3 bin",
            "furrow move t-1 bin --json",
            "furrow move t-1 'bin'",
            "furrow set t-1 --start +1d --lane bin",
            'furrow add "an idea" --start 2026-12-30 --lane bin',
            'furrow move t-1 "bin"',
            "furrow move -- t-1 bin",
            'furrow move t-1 bin --note "rejected on 2026-12-02"',
            'furrow move --note "rejected on 2026-12-02" t-1 bin',
            "furrow move t-1 bin --note -",
            "furrow move t-1 bin >/dev/null",
            "furrow move t-1 bin > out.json",
            "furrow move t-1 bin # rejected on 2026-12-02",
            "furrow set t-1 t-2 --lane bin",
            "furrow set t-1 --lane=bin",
            "furrow set t-1 --lane='bin'",
            "furrow set t-1 '--lane' bin",
            "furrow set t-1 --lane icebox --lane bin",
            "furrow set t-1 --due-shift -1d --lane bin",
            'furrow set t-1 --lane bin --note "a duplicate of t-2"',
            'furrow set t-1 --note "a duplicate of t-2" --lane bin',
            "furrow add --batch ideas.ndjson --lane bin",
            "furrow set t-1 --meta size=3 --lane bin",
            "furrow set t-1 --rm-meta size --lane bin",
            'furrow add "an idea" --meta size=3 --lane bin',
        ):
            with self.subTest(command=command):
                self.assertEqual(bash(command).decision, "ask")

    def test_a_selection_applied_with_yes(self) -> None:
        for command in (
            "furrow move -q 'lane:icebox label:stale' bin --yes",
            "furrow move -q 'repo:glyph' --all-repos bin --yes",
            "furrow set -q 'epic:e-1' --lane bin --yes",
            "furrow set --query='epic:e-1' --lane bin --yes=true",
            "furrow set -q 'epic:e-1' --meta size=3 --lane bin --yes",
            "furrow set -q 'epic:e-1' --rm-meta size --lane bin --yes",
        ):
            with self.subTest(command=command):
                self.assertEqual(bash(command).decision, "ask")

    def test_command_positions_and_binaries(self) -> None:
        for command in (
            "furrow sync && furrow move t-1 bin && furrow sync",
            "out=$(furrow move t-1 bin --json)",
            "xargs -I{} furrow move {} bin",
            "bash <<EOF\nfurrow move t-1 bin\nEOF",
            "go run ./cmd/furrow move t-1 bin",
            "/etc/profiles/per-user/tommy/bin/furrow set t-1 --lane bin",
            "furrow --json move t-1 bin",
        ):
            with self.subTest(command=command):
                self.assertEqual(bash(command).decision, "ask")

    def test_every_decision_of_the_command_is_named(self) -> None:
        got = bash("furrow epic done e-1 && furrow move t-1 t-2 bin")
        self.assertEqual(
            got.reason.split("\n")[:2],
            [
                "epic の close です: furrow epic done e-1",
                BIN + "furrow move t-1 t-2 bin",
            ],
        )

    def test_a_subagent_is_denied(self) -> None:
        got = bash("furrow move t-1 bin", agent="a1b2c3")
        self.assertEqual(got.decision, "deny")
        self.assertIn("furrow move t-1 bin", got.reason)
        self.assertIn("task を bin に移すこと", got.reason)
        self.assertIn("親 session", got.reason)

    def test_a_scratch_board_passes(self) -> None:
        got = bash("furrow move t-1 bin", store=SCRATCH)
        self.assertIsNone(got.decision)
        self.assertEqual(len(got.log), 1)


class AllowsEveryOtherLane(unittest.TestCase):
    def assert_allowed_without_asking_furrow(self, command: str) -> None:
        got = bash(command)
        self.assertIsNone(got.decision, command)
        self.assertEqual(got.proc.stdout, "")
        self.assertEqual(got.log, [], f"furrow was consulted for: {command}")

    def test_other_lanes_and_the_way_out_of_bin(self) -> None:
        for command in (
            "furrow move t-1 icebox",
            "furrow move t-1 backlog",
            "furrow set t-1 --lane icebox",
            "furrow set t-1 --lane backlog",
            'furrow add "an idea" --lane icebox -e e-1',
            "furrow done t-1",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_a_bin_that_is_not_the_lane(self) -> None:
        for command in (
            "furrow set t-1 -e bin",
            "furrow set t-1 --add-label bin",
            "furrow set t-1 --lane backlog --add-label bin",
            "furrow set t-1 --lane backlog --note bin",
            "furrow set t-1 --title bin",
            "furrow move t-1 icebox --note bin",
            "furrow add bin --lane backlog",
            "furrow add -- --lane bin",
            "furrow set t-1 --meta --lane=bin",
            "furrow add x --meta --lane=bin",
            "furrow set --meta size=3 --lane bin",
            "furrow add --meta size=3 --lane bin",
            "furrow move bin icebox",
            "furrow move t-1 icebox # not bin",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_reads_that_name_bin(self) -> None:
        for command in (
            "furrow ls --lane bin",
            "furrow ls --lane bin --json | jq length",
            "furrow search bin",
            "furrow sync && ls ~/.local/bin",
            "furrow move t-1 bin --help",
            "furrow move t-1 bin -h",
            "furrow set t-1 --lane bin --help",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_a_lane_spelled_the_way_furrow_v11_refuses(self) -> None:
        """furrow v10 took these; v11 exits 2 on each and writes nothing
        (measured 2026-12-20 with furrow v11 da1de584 on a copy of the
        board)."""
        for command in (
            "furrow set t-1 -s bin",
            "furrow set t-1 --status=bin",
            'furrow add "an idea" -s bin',
            "furrow move t-1 bin --expect-updated 2026-12-02T10:00:00+09:00",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_a_selection_without_yes_only_previews(self) -> None:
        for command in (
            "furrow move -q 'lane:icebox' bin",
            "furrow move -q 'repo:glyph' --all-repos bin",
            "furrow move --query='lane:icebox' bin",
            "furrow set -q 'epic:e-1' --lane bin",
            "furrow set -q 'epic:e-1' --lane bin --yes=false",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_a_move_without_a_task_writes_nothing(self) -> None:
        for command in ("furrow move bin", "furrow move -- bin"):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_a_lane_the_shell_supplies_is_not_read(self) -> None:
        for command in ('furrow move t-1 "$LANE"', "furrow set t-1 --lane ${LANE}"):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_text_that_only_mentions_a_move(self) -> None:
        for command in (
            "git commit -m 'furrow move t-1 bin'",
            'furrow note t-1 "applied for: furrow move t-1 bin"',
            "furrow note t-1 furrow move t-2 bin",
            "echo furrow move t-1 bin",
            "printf furrow set t-1 --lane bin",
            "grep -rn 'furrow move .* bin' docs",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_projects_repo_retire_is_not_asked_about(self) -> None:
        """retire moves an archived repo's open tasks into bin through a
        script, and the hook sees only the line that runs the script.
        Archiving the repo was the human's decision; --force, for a repo
        without the archived mark, is the human's call (projects CLAUDE.md,
        section 2)."""
        for command in (
            "projects repo retire akira-toriyama/vista",
            "scripts/projects_cli.py repo retire akira-toriyama/vista --force",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)


CHECKOUT = "/Volumes/workspace/github.com/akira-toriyama/furrow"


class BinRoundOne(unittest.TestCase):
    """The first adversarial review of the bin half (2026-12-02). The Bash
    tool runs zsh here, and furrow's flags are read as pflag reads them;
    every furrow behaviour below was measured on a scratch board."""

    def test_moves_it_missed_now_ask(self) -> None:
        for command in (
            'furrow note t-1 "x" && { furrow move t-1 bin }',
            "{ furrow move t-1 bin}",
            "for t (t-1 t-2) { furrow move $t bin }",
            "go run ./cmd/furrow/ move t-1 bin",
            "go run ./cmd/furrow/ epic done e-1",
            "/usr/bin/time -h furrow move t-1 bin",
            "furrow set t-1 --lane bin --add-label -h",
            "furrow add --lane bin -- --help",
            "furrow move -q 'id:t-1' bin --yes=1",
            "furrow move -q 'label:stale' bin --yes=T",
            "furrow move t-1 $'bin'",
            "furrow move t-1 ''bin",
            "furrow set t-1 --lane $'bin'",
            'furrow set t-1 --lane="bin"',
            "furrow move t-1 bin >! out.json",
            "furrow move t-1 bin --json >>! log",
            "furrow move t-1 bin {fd}>log",
            "furrow move t-1 bin &> log",
            "furrow set t-1 2>&1 --lane bin",
            "furrow set t-1 --lane >/dev/null bin",
            "furrow move t-1 t-2 \\\n  bin",
            'furrow add "t" --body -- --lane bin',
        ):
            with self.subTest(command=command):
                self.assertEqual(bash(command).decision, "ask")

    def test_writes_furrow_refuses_or_previews_pass(self) -> None:
        for command in (
            "furrow move -q 'label:stale' bin --yes --yes=false",
            "furrow move -q 'id:t-1' t-1 bin --yes",
            "furrow set -q 'id:t-1' t-1 --lane bin --yes",
            "furrow move t-1 bin -",
            "furrow set t-1 --lane bin --help=true",
            "furrow set t-1 -h --lane bin",
            "furrow set t-1 --lane bin 2>&1 --lane icebox",
            "furrow set --lane bin",
            "furrow add --body -- --lane bin",
        ):
            with self.subTest(command=command):
                self.assertIsNone(bash(command).decision)

    def test_a_wrapper_argument_ending_in_furrow_is_skipped(self) -> None:
        """Round two: refusing every word that ends in /furrow as a wrapper
        word lost these. A path-prefixed furrow therefore stays a wrapper
        word, and `~/.local/bin/furrow note <id> furrow move …` is asked about
        (declared in the header)."""
        for command in (
            f"go -C {CHECKOUT} run ./cmd/furrow epic done e-1",
            "env -C ../furrow/ go run ./cmd/furrow epic move e-1 active",
            f"go -C {CHECKOUT} run ./cmd/furrow move t-1 bin",
        ):
            with self.subTest(command=command):
                self.assertEqual(bash(command).decision, "ask")

    def test_a_lane_the_substring_check_cannot_see_passes(self) -> None:
        """Declared blind spot: b, i, n are not adjacent in the text."""
        for command in ("furrow move t-1 b\\in", 'furrow move t-1 "b"in'):
            with self.subTest(command=command):
                self.assertIsNone(bash(command).decision)


class BinRoundTwo(unittest.TestCase):
    """The check of the first fix (2026-12-02), measured the same way."""

    def test_a_move_inside_a_substitution_reads_past_a_nested_one(self) -> None:
        for command in (
            "X=$(furrow set t-1 --note "
            "\"$(furrow show t-1 --json | jq -r '.title')\" --lane bin --json)",
            'OUT=$(furrow move t-1 --note "$(date -u +%FT%TZ)" bin 2>&1)',
            "x=$(furrow move $(furrow ls -q 'id:t-1' --json | jq -r '.[].id') bin)",
            'NEW=$(furrow add "t" --json --body '
            "\"$(cat <<'EOF'\nbody\nEOF\n)\" --lane bin)",
            'furrow add --body-file <(echo body) "Title" --lane bin',
            "furrow --lane=bin set t-1",
            "furrow epic --json done e-1",
        ):
            with self.subTest(command=command):
                self.assertEqual(bash(command).decision, "ask")

    def test_writes_furrow_refuses_pass(self) -> None:
        for command in (
            "furrow move t-1 bin --yes",
            "furrow set t-1 --lane bin --yes",
            "furrow set t-1 --lane bin -hp 5",
            "furrow add -he x --lane bin",
            "furrow -h move t-1 bin",
            "furrow set t-1 --lane bin --note",
            "furrow add x --lane bin --batch",
            "furrow set t-1 --start --lane bin",
            "furrow add --start +1d --lane bin",
        ):
            with self.subTest(command=command):
                self.assertIsNone(bash(command).decision)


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


if __name__ == "__main__":
    unittest.main()
