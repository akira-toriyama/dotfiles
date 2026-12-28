"""modify_settings.json の fixture テスト（t-vk0w）。

この script は `~/.claude/settings.json` を **毎 apply 作り直す**経路そのもので、
壊れたときに失うのが permission allowlist —— つまり Claude が確認なしに叩ける
コマンドの一覧。壊れ方が「落ちる」なら気づくが、「静かに削る」は気づけない。
なので、ここで固定するのは生成結果の細部ではなく **絶対に壊してはいけない性質**:

  1. 素通しの fail-safe: jq が無い / 入力が壊れている → stdin をそのまま返す
  2. 非破壊: 既存の allowlist・hook・未知キーを 1 つも失わない
  3. 冪等: 2 回通しても増えない（不動点）
  4. 上書きしない: 既に model / effortLevel があれば尊重する（jq の //=）
  5. $HOME はリテラル: 生成時に展開しない（hook 実行時に Claude が展開する）

PATH は jq だけを通す形に固定して走らせる。script が PATH 上の別の道具を
呼ぶようになっても、手元と CI で別物をテストしないため。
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
SCRIPT = ROOT / "chezmoi" / "private_dot_claude" / "modify_settings.json"

STALE_CHECK = "$HOME/.local/bin/git-stale-check"
WORK_REPORT = "$HOME/.local/bin/claude-work-report-check"
QUOTA_NOTE = "$HOME/.local/bin/claude-quota-note"
PJLINT_NOTE = "$HOME/.local/bin/claude-projects-lint-note"
FANOUT_GUARD = "$HOME/.local/bin/claude-fanout-cwd-guard"
BASH_CWD_GUARD = "$HOME/.local/bin/claude-bash-cwd-guard"
EPIC_GUARD = "$HOME/.local/bin/claude-epic-guard"
LIST_TABLE_NOTE = "$HOME/.local/bin/claude-list-table-note"
CONTEXT_NOTE = "$HOME/.local/bin/claude-context-note"
PIPESTATUS_GUARD = "$HOME/.local/bin/claude-pipestatus-guard"
PR_STATE_GUARD = "$HOME/.local/bin/claude-pr-state-guard"
MODEL_NOTE = "$HOME/.local/bin/claude-model-note"
TELL_PENDING = "$HOME/.local/bin/claude-tell-pending --session-start"
SESSION_ENV = "$HOME/.local/bin/claude-session-env"
RED_MAIN_NOTE = "$HOME/.local/bin/claude-red-main-note"
SHARED_BODY_GUARD = "$HOME/.local/bin/claude-shared-body-guard"
PROSE_LINT = "$HOME/.local/bin/claude-prose-lint"
WO_DELETE_GUARD = "$HOME/.local/bin/claude-wo-delete-guard"
PRIVATE_NAME_GUARD = "$HOME/.local/bin/claude-private-name-guard"
OFF_LIMITS_GUARD = "$HOME/.local/bin/claude-off-limits-guard"
EPIC_TITLE = "$HOME/.local/bin/claude-epic-title"
WO_DELETE_ALLOW = "Bash(git-wo-delete:*)"
PR_MERGE_ALLOW = "Bash(gh pr merge:*)"
FURROW_STATE_DIR = "~/.local/state/furrow"
REF_DELETE_ASKS = [
    "Bash(git *push * --delete *)",
    "Bash(git *push --delete *)",
    "Bash(git *push * -d *)",
    "Bash(git *push -d *)",
    "Bash(git *push * :**)",
]


def jq_only_path() -> str:
    """jq だけを通す PATH。手元と CI で同じ経路を踏ませる。"""
    jq = shutil.which("jq")
    if jq is None:  # pragma: no cover - devShell が供給する
        raise unittest.SkipTest("jq not on PATH")
    return os.pathsep.join([str(Path(jq).parent), "/usr/bin", "/bin"])


def run(
    stdin: str, *, furrow_config: str = "/nonexistent/furrow/config.toml"
) -> subprocess.CompletedProcess[str]:
    """furrow_config defaults to a missing file, so this machine's own furrow
    config never leaks into the result."""
    return subprocess.run(
        ["bash", str(SCRIPT)],
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
        env={
            "PATH": jq_only_path(),
            "HOME": os.environ.get("HOME", "/tmp"),
            "FURROW_CONFIG": furrow_config,
        },
    )


def commands(settings: dict[str, Any], event: str) -> list[str]:
    return [
        h.get("command")
        for entry in settings.get("hooks", {}).get(event, [])
        for h in entry.get("hooks", [])
    ]


class JqIsAvailable(unittest.TestCase):
    def test_jq_is_on_path(self) -> None:
        """jq が無いと下のテストは全部「素通し経路」だけを見て緑になる。
        欠けていることを黙って許すと、このファイルは何も守らなくなる。"""
        self.assertIsNotNone(
            shutil.which("jq"),
            "jq must be supplied by devShells.lint — without it these tests "
            "silently exercise only the pass-through branch",
        )


class FailSafe(unittest.TestCase):
    def test_unparseable_input_is_passed_through_verbatim(self) -> None:
        broken = '{"permissions": {"allow": ["Bash(ls:*)"'
        p = run(broken)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout, broken, "a broken file must not be rewritten")

    def test_a_shape_the_transform_cannot_take_leaves_the_document_untouched(
        self,
    ) -> None:
        """jq cannot append to a hook event that is not an array, nor index a
        hooks, permissions or env that is not an object. The transform used to fail
        with nothing on stdout, and apply would have written that empty output
        over settings.json, allowlist and all (measured 2026-11-27)."""
        shapes: list[dict[str, Any]] = [
            {"hooks": {"SessionStart": "x"}},
            {"hooks": {"PreToolUse": 7}},
            {"hooks": {"PostToolUse": "x"}},
            {"hooks": {"UserPromptSubmit": "x"}},
            {"hooks": []},
            {"permissions": {"allow": "Bash(rg:*)"}},
            {"permissions": {"ask": "Bash(rg:*)"}},
            {"permissions": []},
            {"env": []},
            {"env": "x"},
        ]
        for shape in shapes:
            with self.subTest(shape=shape):
                given = json.dumps({"statusLine": {"type": "command"}, **shape})
                p = run(given)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual(p.stdout, given)

    def test_empty_input_becomes_a_valid_object(self) -> None:
        p = run("")
        self.assertEqual(p.returncode, 0, p.stderr)
        json.loads(p.stdout)


class NeverLoses(unittest.TestCase):
    def test_an_existing_allow_entry_survives(self) -> None:
        given = {"permissions": {"allow": ["Bash(rg:*)", "Read(//tmp/**)"]}}
        got = json.loads(run(json.dumps(given)).stdout)
        for entry in given["permissions"]["allow"]:
            self.assertIn(entry, got["permissions"]["allow"])

    def test_an_existing_ask_entry_survives(self) -> None:
        given = {"permissions": {"ask": ["Bash(gh release delete:*)"]}}
        got = json.loads(run(json.dumps(given)).stdout)
        self.assertIn("Bash(gh release delete:*)", got["permissions"]["ask"])

    def test_a_deny_list_is_untouched(self) -> None:
        given = {"permissions": {"deny": ["Bash(rm:*)"]}}
        got = json.loads(run(json.dumps(given)).stdout)
        self.assertEqual(got["permissions"]["deny"], ["Bash(rm:*)"])

    def test_unknown_keys_pass_through(self) -> None:
        given = {"statusLine": {"type": "command"}, "somethingNew": [1, 2]}
        got = json.loads(run(json.dumps(given)).stdout)
        self.assertEqual(got["statusLine"], given["statusLine"])
        self.assertEqual(got["somethingNew"], given["somethingNew"])

    def test_an_unrelated_hook_survives(self) -> None:
        given = {"hooks": {"SessionStart": [{"hooks": [{"command": "mine"}]}]}}
        got = json.loads(run(json.dumps(given)).stdout)
        self.assertIn("mine", commands(got, "SessionStart"))


class Seeds(unittest.TestCase):
    def test_it_adds_the_session_start_hooks(self) -> None:
        got = json.loads(run("{}").stdout)
        self.assertEqual(
            commands(got, "SessionStart"),
            [STALE_CHECK, MODEL_NOTE, TELL_PENDING, SESSION_ENV, RED_MAIN_NOTE],
        )

    def test_the_model_note_runs_at_session_start_with_a_short_timeout(self) -> None:
        got = json.loads(run("{}").stdout)
        self.assertIn(
            {"hooks": [{"type": "command", "command": MODEL_NOTE, "timeout": 10}]},
            got["hooks"]["SessionStart"],
        )

    def test_the_session_env_runs_at_session_start_with_a_short_timeout(self) -> None:
        """If its registration drops, sessions share $TMPDIR again, and nothing
        shows it until one of them destroys another one's file."""
        got = json.loads(run("{}").stdout)
        self.assertIn(
            {"hooks": [{"type": "command", "command": SESSION_ENV, "timeout": 10}]},
            got["hooks"]["SessionStart"],
        )

    def test_the_red_main_note_runs_at_session_start_with_a_short_timeout(self) -> None:
        """If its registration drops, a red main goes unseen again. The hook gives
        `gh` 5 s, so 10 s lets it say that GitHub did not answer."""
        got = json.loads(run("{}").stdout)
        self.assertIn(
            {"hooks": [{"type": "command", "command": RED_MAIN_NOTE, "timeout": 10}]},
            got["hooks"]["SessionStart"],
        )

    def test_the_model_note_joins_a_live_file_that_has_the_stale_check(self) -> None:
        live = {
            "hooks": {
                "SessionStart": [
                    {"hooks": [{"type": "command", "command": STALE_CHECK}]}
                ]
            }
        }
        got = json.loads(run(json.dumps(live)).stdout)
        self.assertEqual(
            commands(got, "SessionStart"),
            [STALE_CHECK, MODEL_NOTE, TELL_PENDING, SESSION_ENV, RED_MAIN_NOTE],
        )

    def test_it_adds_the_fanout_guard_as_a_pretooluse_hook(self) -> None:
        """A hook that can deny. If its registration drops, every other hook
        keeps working, so nothing would show that it went missing."""
        got = json.loads(run("{}").stdout)
        self.assertIn(FANOUT_GUARD, commands(got, "PreToolUse"))

    def test_the_fanout_guard_matches_only_the_fan_out_tools(self) -> None:
        """matcher が広がると全ツールで git を叩くことになる。"""
        got = json.loads(run("{}").stdout)
        matchers = [
            entry.get("matcher")
            for entry in got["hooks"]["PreToolUse"]
            if any(h.get("command") == FANOUT_GUARD for h in entry.get("hooks", []))
        ]
        self.assertEqual(matchers, ["Task|Agent|Workflow"])

    def test_it_adds_the_bash_cwd_guard_on_bash_with_a_short_timeout(self) -> None:
        """Another deny hook whose silent removal nothing else would reveal.
        Its wait ends by 3 s, so 10 s is headroom, as for the other guards."""
        got = json.loads(run("{}").stdout)
        entries = [
            entry
            for entry in got["hooks"]["PreToolUse"]
            if any(h.get("command") == BASH_CWD_GUARD for h in entry.get("hooks", []))
        ]
        self.assertEqual(
            entries,
            [
                {
                    "matcher": "Bash",
                    "hooks": [
                        {"type": "command", "command": BASH_CWD_GUARD, "timeout": 10}
                    ],
                }
            ],
        )

    def test_it_adds_the_epic_guard_on_bash_with_room_for_a_furrow_read(self) -> None:
        """An ask hook whose silent removal nothing else would reveal. It reads
        the board from furrow, which may rebuild first: 30 s."""
        got = json.loads(run("{}").stdout)
        entries = [
            entry
            for entry in got["hooks"]["PreToolUse"]
            if any(h.get("command") == EPIC_GUARD for h in entry.get("hooks", []))
        ]
        self.assertEqual(
            entries,
            [
                {
                    "matcher": "Bash",
                    "hooks": [
                        {"type": "command", "command": EPIC_GUARD, "timeout": 30}
                    ],
                }
            ],
        )

    def test_it_adds_the_pipestatus_guard_on_bash_with_a_short_timeout(self) -> None:
        """A deny hook whose silent removal nothing else would reveal. It reads
        its payload and nothing else, so 10 s is headroom."""
        got = json.loads(run("{}").stdout)
        entries = [
            entry
            for entry in got["hooks"]["PreToolUse"]
            if any(h.get("command") == PIPESTATUS_GUARD for h in entry.get("hooks", []))
        ]
        self.assertEqual(
            entries,
            [
                {
                    "matcher": "Bash",
                    "hooks": [
                        {"type": "command", "command": PIPESTATUS_GUARD, "timeout": 10}
                    ],
                }
            ],
        )

    def test_it_adds_the_pr_state_guard_on_bash_and_allows_prq(self) -> None:
        """The guard sends a session to prq, so the two are seeded together:
        a guard without the allow rule would trade one call for a prompt."""
        got = json.loads(run("{}").stdout)
        entries = [
            e
            for e in got["hooks"]["PreToolUse"]
            if any(h.get("command") == PR_STATE_GUARD for h in e.get("hooks", []))
        ]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["matcher"], "Bash")
        self.assertIn("Bash(prq:*)", got["permissions"]["allow"])

    def test_it_adds_the_shared_body_guard_on_bash_with_a_short_timeout(self) -> None:
        """A deny hook whose silent removal nothing else would reveal. It reads
        its payload and nothing else, so 10 s is headroom."""
        got = json.loads(run("{}").stdout)
        entries = [
            e
            for e in got["hooks"]["PreToolUse"]
            if any(h.get("command") == SHARED_BODY_GUARD for h in e.get("hooks", []))
        ]
        self.assertEqual(
            entries,
            [
                {
                    "matcher": "Bash",
                    "hooks": [
                        {"type": "command", "command": SHARED_BODY_GUARD, "timeout": 10}
                    ],
                }
            ],
        )

    def test_it_adds_the_private_name_guard_on_bash_with_a_long_timeout(self) -> None:
        """Its silent removal shows only once a name is public. It waits for `gh`
        and for git, up to 30 s together, and a stopped hook lets the push through."""
        got = json.loads(run("{}").stdout)
        entries = [
            e
            for e in got["hooks"]["PreToolUse"]
            if any(h.get("command") == PRIVATE_NAME_GUARD for h in e.get("hooks", []))
        ]
        hook = {"type": "command", "command": PRIVATE_NAME_GUARD, "timeout": 40}
        self.assertEqual(entries, [{"matcher": "Bash", "hooks": [hook]}])

    def test_it_adds_the_off_limits_guard_on_bash_and_the_web_tools(self) -> None:
        """A deny hook whose silent removal nothing else would reveal. Its matcher
        is the one of the handler written by hand that it replaces."""
        got = json.loads(run("{}").stdout)
        entries = [
            e
            for e in got["hooks"]["PreToolUse"]
            if any(h.get("command") == OFF_LIMITS_GUARD for h in e.get("hooks", []))
        ]
        hook = {"type": "command", "command": OFF_LIMITS_GUARD, "timeout": 10}
        self.assertEqual(
            entries, [{"matcher": "Bash|WebFetch|WebSearch", "hooks": [hook]}]
        )

    def test_it_adds_the_wo_delete_guard_on_bash_with_a_short_timeout(self) -> None:
        """A deny hook whose silent removal nothing else would reveal: the ask
        rules would go back to stopping a teammate until the human answers. It
        reads its payload and nothing else, so 10 s is headroom."""
        got = json.loads(run("{}").stdout)
        entries = [
            e
            for e in got["hooks"]["PreToolUse"]
            if any(h.get("command") == WO_DELETE_GUARD for h in e.get("hooks", []))
        ]
        self.assertEqual(
            entries,
            [
                {
                    "matcher": "Bash",
                    "hooks": [
                        {"type": "command", "command": WO_DELETE_GUARD, "timeout": 10}
                    ],
                }
            ],
        )

    def test_it_adds_the_epic_title_at_every_prompt_with_a_short_timeout(self) -> None:
        """The prompt waits for the hook, and the event's own default is 30 s."""
        got = json.loads(run("{}").stdout)
        self.assertEqual(
            got["hooks"]["UserPromptSubmit"],
            [{"hooks": [{"type": "command", "command": EPIC_TITLE, "timeout": 10}]}],
        )

    def test_it_adds_the_context_note_on_every_tool_call(self) -> None:
        """No matcher, so every tool call measures the context; the hook itself
        is silent in a subagent."""
        got = json.loads(run("{}").stdout)
        self.assertIn(
            {"hooks": [{"type": "command", "command": CONTEXT_NOTE, "timeout": 10}]},
            got["hooks"]["PostToolUse"],
        )

    def test_it_lints_prose_after_a_file_is_written(self) -> None:
        got = json.loads(run("{}").stdout)
        self.assertIn(
            {
                "matcher": "Edit|Write|MultiEdit",
                "hooks": [{"type": "command", "command": PROSE_LINT, "timeout": 60}],
            },
            got["hooks"]["PostToolUse"],
        )

    def test_a_live_prose_lint_hook_gets_the_timeout_and_nothing_else_changes(
        self,
    ) -> None:
        """Seeding only when absent would leave a live 20 s as it is, and a hook
        that runs into its timeout loses its findings without a word."""

        def settings(prose_lint: dict[str, Any]) -> dict[str, Any]:
            group = {
                "matcher": "Edit|Write|MultiEdit",
                "hooks": [
                    {"type": "command", "command": PROSE_LINT, **prose_lint},
                    {"type": "command", "command": "mine", "timeout": 5},
                ],
            }
            return {"hooks": {"PostToolUse": [group]}}

        want = json.loads(run(json.dumps(settings({"timeout": 60}))).stdout)
        self.assertIn(
            settings({"timeout": 60})["hooks"]["PostToolUse"][0],
            want["hooks"]["PostToolUse"],
        )
        for live in ({"timeout": 20}, {}):
            with self.subTest(live=live):
                got = json.loads(run(json.dumps(settings(live))).stdout)
                self.assertEqual(got, want)

    def test_a_remote_ref_deletion_is_allowed_only_through_git_wo_delete(self) -> None:
        """An allow rule on `git push origin --delete wo/*` also matched a tag
        that followed the `wo/` ref, and the classifier let a tag deletion pass
        in 4 of 6 calls (both measured 2026-11-30). So the only allow is the
        command that checks the names itself, and no `git push` rule is one."""
        allow = json.loads(run("{}").stdout)["permissions"]["allow"]
        self.assertIn(WO_DELETE_ALLOW, allow)
        self.assertEqual([entry for entry in allow if "push" in entry], [])

    def test_a_pull_request_merge_is_allowed_once(self) -> None:
        """Without the rule, the auto mode classifier stopped a merge. Some live
        files got it by hand before it was seeded, so the seed must not add a
        second one there, nor move the first."""
        seeded = json.loads(run("{}").stdout)["permissions"]["allow"]
        self.assertEqual(seeded.count(PR_MERGE_ALLOW), 1)

        by_hand = ["Bash(rg:*)", PR_MERGE_ALLOW, "Bash(ls:*)"]
        given = json.dumps({"permissions": {"allow": by_hand}})
        got = json.loads(run(given).stdout)["permissions"]["allow"]
        self.assertEqual(got[: len(by_hand)], by_hand)
        self.assertEqual(got.count(PR_MERGE_ALLOW), 1)

    def test_every_git_push_deletion_spelling_asks(self) -> None:
        """The colon rule ends in `:**`: written `:*` it is read as the old
        prefix syntax and matched nothing (measured)."""
        ask = json.loads(run("{}").stdout)["permissions"]["ask"]
        self.assertEqual(ask, REF_DELETE_ASKS)

    def test_no_sandbox_key_is_seeded(self) -> None:
        """Turning the sandbox on or off is the user's, and so is every host,
        socket, path and excluded command. Item 16 seeded one write path for
        furrow's session-warn record, which furrow v11 no longer writes. With
        no furrow config there is no board to add either, so nothing creates
        the key."""
        self.assertNotIn("sandbox", json.loads(run("{}").stdout))

    def test_the_users_own_sandbox_settings_survive(self) -> None:
        given = {
            "sandbox": {
                "enabled": True,
                "network": {"allowedDomains": ["example.com"]},
                "filesystem": {"allowWrite": ["/tmp/build"], "denyRead": ["~/.pgpass"]},
            }
        }
        got = json.loads(run(json.dumps(given)).stdout)["sandbox"]
        self.assertEqual(got, given["sandbox"])

    def test_each_furrow_board_is_writable_in_the_sandbox(self) -> None:
        """A session started in a code repo could not write the board inside
        the sandbox, ran claude-epic-guard's calls outside it, and the sandbox
        prompt stood in for the guard's question (measured 2026-12-17)."""
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.toml"
            cfg.write_text(
                "# fixture\n"
                "[[board]]\n"
                'path        = "/Volumes/w/projects/.furrow"\n'
                'scopes      = ["/Volumes/w"]\n'
                "\n"
                "[[board]]\n"
                'path = "/Volumes/w/other/.furrow"  # second board\n'
                "\n"
                "[[board]]\n"
                'path = "relative/.furrow"\n'
            )
            once = run("{}", furrow_config=str(cfg)).stdout
            twice = run(once, furrow_config=str(cfg)).stdout
        self.assertEqual(
            json.loads(once)["sandbox"]["filesystem"]["allowWrite"],
            ["/Volumes/w/projects/.furrow", "/Volumes/w/other/.furrow"],
        )
        self.assertEqual(json.loads(twice), json.loads(once))

    def test_home_stays_literal(self) -> None:
        """hook の command は Claude が実行時に展開する。生成時に展開すると
        別マシンへ配ったときに他人の $HOME が焼き込まれる。"""
        out = run("{}").stdout
        self.assertIn("$HOME/.local/bin/", out)
        home = os.environ.get("HOME", "")
        if home:
            self.assertNotIn(f"{home}/.local/bin/git-stale-check", out)

    def test_it_seeds_model_and_effort_when_absent(self) -> None:
        got = json.loads(run("{}").stdout)
        self.assertEqual(got["model"], "opus[1m]")
        self.assertEqual(got["effortLevel"], "xhigh")

    def test_it_does_not_override_an_existing_model_or_effort(self) -> None:
        given = {"model": "sonnet", "effortLevel": "low"}
        got = json.loads(run(json.dumps(given)).stdout)
        self.assertEqual(got["model"], "sonnet", "/model must win over the seed")
        self.assertEqual(got["effortLevel"], "low", "/effort must win over the seed")

    def test_no_concrete_model_id_is_seeded(self) -> None:
        """版付き ID を焼くと世代交代で stale になる。"""
        self.assertNotRegex(run("{}").stdout, r"claude-(opus|sonnet|haiku|fable)-[0-9]")

    def test_it_seeds_the_model_of_a_teammate_or_subagent_given_none(self) -> None:
        for given in ({}, {"env": {"DEBUG": "1"}}):
            with self.subTest(given=given):
                got = json.loads(run(json.dumps(given)).stdout)
                self.assertEqual(
                    got["env"],
                    {**given.get("env", {}), "CLAUDE_CODE_SUBAGENT_MODEL": "opus"},
                )

    def test_it_does_not_override_an_existing_subagent_model(self) -> None:
        given = {"env": {"CLAUDE_CODE_SUBAGENT_MODEL": "sonnet", "DEBUG": "1"}}
        got = json.loads(run(json.dumps(given)).stdout)
        self.assertEqual(got["env"], given["env"])

    def test_it_holds_teammate_mode_at_tmux(self) -> None:
        """Unlike model and effortLevel, this key is not the live file's to
        change: every apply gives a teammate a process of its own."""
        for given in ({}, {"teammateMode": "auto"}, {"teammateMode": "in-process"}):
            with self.subTest(given=given):
                got = json.loads(run(json.dumps(given)).stdout)
                self.assertEqual(got["teammateMode"], "tmux")

    def test_it_seeds_the_focus_view_and_no_spinner_tips_when_absent(self) -> None:
        got = json.loads(run("{}").stdout)
        self.assertEqual(got["viewMode"], "focus")
        self.assertIs(got["spinnerTipsEnabled"], False)

    def test_it_does_not_override_an_existing_view_or_tips_choice(self) -> None:
        """The live file keeps a view the user wrote there, and the answer
        `/config` wrote for "Show tips". A seed written with jq's `//=` reads
        a live false as absent, so both booleans are checked."""
        for tips in (True, False):
            with self.subTest(tips=tips):
                given = {"viewMode": "default", "spinnerTipsEnabled": tips}
                got = json.loads(run(json.dumps(given)).stdout)
                self.assertEqual(got["viewMode"], "default")
                self.assertIs(got["spinnerTipsEnabled"], tips)

    def test_it_holds_remote_control_at_startup_off(self) -> None:
        """Every apply turns off the true that an earlier seed wrote, and the
        one that `/config` writes: with it, each teammate connects."""
        for given in (
            {},
            {"remoteControlAtStartup": True},
            {"remoteControlAtStartup": False},
        ):
            with self.subTest(given=given):
                got = json.loads(run(json.dumps(given)).stdout)
                self.assertIs(got["remoteControlAtStartup"], False)


class Retires(unittest.TestCase):
    """A live settings.json keeps the handlers an earlier seed wrote. Once
    their scripts are gone, each one calls a missing file."""

    def test_a_retired_hook_is_removed_with_the_event_it_emptied(self) -> None:
        given = {
            "hooks": {
                "Stop": [{"hooks": [{"type": "command", "command": WORK_REPORT}]}],
                "UserPromptSubmit": [
                    {"hooks": [{"type": "command", "command": LIST_TABLE_NOTE}]}
                ],
                "SessionStart": [
                    {"hooks": [{"type": "command", "command": PJLINT_NOTE}]},
                    {"hooks": [{"type": "command", "command": QUOTA_NOTE}]},
                ],
            }
        }
        got = json.loads(run(json.dumps(given)).stdout)
        self.assertNotIn("Stop", got["hooks"])
        self.assertEqual(commands(got, "UserPromptSubmit"), [EPIC_TITLE])
        self.assertNotIn(PJLINT_NOTE, commands(got, "SessionStart"))
        self.assertNotIn(QUOTA_NOTE, commands(got, "SessionStart"))
        self.assertIn(STALE_CHECK, commands(got, "SessionStart"))

    def test_the_old_name_of_the_shared_body_guard_is_replaced(self) -> None:
        """Both names in one file would run the old one, which is not there."""
        old = "$HOME/.local/bin/claude-pr-body-guard"
        given = {
            "hooks": {
                "PreToolUse": [
                    {"matcher": "Bash", "hooks": [{"type": "command", "command": old}]}
                ]
            }
        }
        got = json.loads(run(json.dumps(given)).stdout)
        self.assertNotIn(old, commands(got, "PreToolUse"))
        self.assertEqual(commands(got, "PreToolUse").count(SHARED_BODY_GUARD), 1)

    def test_a_handler_beside_a_retired_one_survives(self) -> None:
        given = {
            "hooks": {
                "Stop": [
                    {"hooks": [{"command": WORK_REPORT}, {"command": "mine"}]},
                    {"hooks": [{"command": "other"}]},
                ]
            }
        }
        got = json.loads(run(json.dumps(given)).stdout)
        self.assertEqual(commands(got, "Stop"), ["mine", "other"])

    def test_what_the_rundiff_seed_wrote_is_removed(self) -> None:
        """The shape is the one item 3 wrote, copied from a live file
        (2026-12-15). The tool is gone, so the handler would run nothing and
        the allow rules would match nothing."""
        rundiff_hook = {
            "type": "command",
            "command": "/bin/sh",
            "args": [
                "-c",
                "command -v rundiff >/dev/null 2>&1 && rundiff hook rewrite || exit 0",
            ],
            "timeout": 30,
        }
        given = {
            "permissions": {
                "allow": [
                    "Bash(git status:*)",
                    "Bash(rundiff -- go test:*)",
                    "Bash(rundiff -- pnpm exec eslint:*)",
                    "Bash(gh pr view:*)",
                ]
            },
            "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [rundiff_hook]}]},
        }
        got = json.loads(run(json.dumps(given)).stdout)
        handlers = [
            h for entry in got["hooks"]["PreToolUse"] for h in entry.get("hooks", [])
        ]
        self.assertNotIn("/bin/sh", [h.get("command") for h in handlers])
        self.assertFalse(
            [a for a in got["permissions"]["allow"] if a.startswith("Bash(rundiff")]
        )
        self.assertIn("Bash(gh pr view:*)", got["permissions"]["allow"])
        self.assertIn("Bash(git status:*)", got["permissions"]["allow"])

    def test_another_sh_handler_is_not_taken_for_the_rundiff_one(self) -> None:
        mine = {"type": "command", "command": "/bin/sh", "args": ["-c", "exit 0"]}
        given = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [mine]}]}}
        got = json.loads(run(json.dumps(given)).stdout)
        self.assertIn(mine, got["hooks"]["PreToolUse"][0]["hooks"])

    def test_the_off_limits_handler_written_by_hand_is_replaced(self) -> None:
        """The shape is the live one (2026-12-28), with a made-up organization."""

        def sh(line: str) -> dict[str, Any]:
            args = ["-c", line]
            return {"type": "command", "command": "/bin/sh", "args": args}

        def deny(reason: str) -> str:
            return (
                'INPUT=$(cat); printf "%s" "$INPUT" | grep -qi "acme[-_]*corp" && '
                'printf "%s" "{\\"hookSpecificOutput\\":{\\"hookEventName\\":'
                '\\"PreToolUse\\",\\"permissionDecision\\":\\"deny\\",'
                f'\\"permissionDecisionReason\\":\\"{reason}\\"}}}}" || exit 0'
            )

        inline = sh(
            deny(
                "BLOCKED: acme-corp is off-limits (user directive 2026-08-16) - "
                "no reads, no writes."
            )
        )
        # Another deny handler of the same shape, and one with no args.
        mine = sh(deny("BLOCKED: ask me first."))
        rex = {"type": "command", "command": "/bin/sh -c 'rex session-start || true'"}
        matcher = "Bash|WebFetch|WebSearch"
        for beside in ([], [mine]):
            with self.subTest(beside=beside):
                given = {
                    "hooks": {
                        "PreToolUse": [
                            {"matcher": matcher, "hooks": [inline, *beside]},
                            {"matcher": matcher, "hooks": [mine, rex]},
                        ]
                    }
                }
                got = json.loads(run(json.dumps(given)).stdout)
                groups = got["hooks"]["PreToolUse"]
                handlers = [h for g in groups for h in g["hooks"]]
                self.assertNotIn(inline, handlers)
                self.assertEqual(handlers.count(mine), 1 + len(beside))
                self.assertIn(rex, handlers)
                self.assertEqual(commands(got, "PreToolUse").count(OFF_LIMITS_GUARD), 1)

    def test_the_furrow_state_dir_is_removed_from_the_sandbox(self) -> None:
        """Item 16 seeded it; furrow v11 writes nothing there (t-dqf3)."""
        given = {
            "sandbox": {
                "enabled": True,
                "filesystem": {"allowWrite": ["/tmp/build", FURROW_STATE_DIR]},
            }
        }
        got = json.loads(run(json.dumps(given)).stdout)["sandbox"]
        self.assertEqual(
            got, {"enabled": True, "filesystem": {"allowWrite": ["/tmp/build"]}}
        )

    def test_a_sandbox_key_the_removal_emptied_goes_with_it(self) -> None:
        """The shape item 16 wrote into a file with no sandbox of its own."""
        given = {"sandbox": {"filesystem": {"allowWrite": [FURROW_STATE_DIR]}}}
        self.assertNotIn("sandbox", json.loads(run(json.dumps(given)).stdout))

    def test_a_board_is_added_after_the_furrow_state_dir_is_removed(self) -> None:
        """The live shape after items 16 and 23: the removal must not take the
        board with it, nor the board's seed bring the state dir back."""
        board = "/Volumes/w/projects/.furrow"
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.toml"
            cfg.write_text(f'[[board]]\npath = "{board}"\n')
            for live in ([FURROW_STATE_DIR], [FURROW_STATE_DIR, board]):
                with self.subTest(live=live):
                    given = {"sandbox": {"filesystem": {"allowWrite": live}}}
                    p = run(json.dumps(given), furrow_config=str(cfg))
                    self.assertEqual(
                        json.loads(p.stdout)["sandbox"],
                        {"filesystem": {"allowWrite": [board]}},
                    )

    def test_an_empty_sandbox_key_of_the_users_is_left_alone(self) -> None:
        given: dict[str, Any] = {"sandbox": {"filesystem": {"allowWrite": []}}}
        got = json.loads(run(json.dumps(given)).stdout)
        self.assertEqual(got["sandbox"], given["sandbox"])

    def test_an_event_that_was_already_empty_is_left_alone(self) -> None:
        got = json.loads(run(json.dumps({"hooks": {"Stop": []}})).stdout)
        self.assertEqual(got["hooks"]["Stop"], [])


class Idempotent(unittest.TestCase):
    def test_a_second_pass_changes_nothing(self) -> None:
        once = run("{}").stdout
        twice = run(once).stdout
        self.assertEqual(json.loads(once), json.loads(twice))

    def test_hooks_are_not_duplicated(self) -> None:
        settings = run(run("{}").stdout).stdout
        got = json.loads(settings)
        self.assertEqual(commands(got, "SessionStart").count(STALE_CHECK), 1)
        self.assertEqual(commands(got, "SessionStart").count(MODEL_NOTE), 1)
        self.assertEqual(commands(got, "SessionStart").count(TELL_PENDING), 1)
        self.assertEqual(commands(got, "PreToolUse").count(FANOUT_GUARD), 1)
        self.assertEqual(commands(got, "PreToolUse").count(BASH_CWD_GUARD), 1)
        self.assertEqual(commands(got, "PreToolUse").count(EPIC_GUARD), 1)
        self.assertEqual(commands(got, "PreToolUse").count(PIPESTATUS_GUARD), 1)
        self.assertEqual(commands(got, "PreToolUse").count(WO_DELETE_GUARD), 1)
        self.assertEqual(commands(got, "PreToolUse").count(PRIVATE_NAME_GUARD), 1)
        self.assertEqual(commands(got, "PreToolUse").count(OFF_LIMITS_GUARD), 1)
        self.assertEqual(commands(got, "PostToolUse").count(CONTEXT_NOTE), 1)
        self.assertEqual(commands(got, "PostToolUse").count(PROSE_LINT), 1)
        self.assertEqual(commands(got, "UserPromptSubmit"), [EPIC_TITLE])

    def test_allow_entries_are_not_duplicated(self) -> None:
        permissions = json.loads(run(run("{}").stdout).stdout)["permissions"]
        for key in ("allow", "ask"):
            with self.subTest(key=key):
                self.assertEqual(len(permissions[key]), len(set(permissions[key])))

    # 「live の ~/.claude/settings.json が既に不動点である」ことは **ここでは
    # 検査しない**。それは script の契約ではなくこのマシンの状態で、seed 対象の
    # キー（model / effortLevel）を人が消せば当然 apply が書き戻す —— 実際に
    # 2026-08-03 時点の live には model キーが無く、この検査を書いたら落ちた。
    # live↔source の乖離は chezmoi の担当（drift 検出器と t-1px4）。


if __name__ == "__main__":
    unittest.main()
