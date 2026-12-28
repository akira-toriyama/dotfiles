"""Fixture tests for claude-epic-title (UserPromptSubmit hook).

What is pinned:
  1. the name: `<repos>:<epics>`, one repo and up to two epics in full, more
     as the first and a count; the owner and a leading `.` of a repo are left
     out
  2. the epics: the ones the human asked to work on, then the ones of the
     tasks whose teammates the session started; an id that is only mentioned
     does not count, nor does a text that no human wrote
  3. a closed epic drops out, and with none left the name stays
  4. never touched: a name that a human gave, a teammate's session, a
     subagent, a session outside the scopes of the board
  5. fail-open: no jq, no ps, invalid stdin, no board, a board file that is
     not JSON → no output, exit 0

PATH holds jq, a stub of ps and the system directories. FURROW_CONFIG names the
fixture's board. The stub prints STUB_PS as the command line of the parent
process; one test runs the real ps.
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
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-epic-title"

PS_STUB = """#!/bin/bash
[ -n "${STUB_PS:-}" ] || exit 1
printf '%s\\n' "$STUB_PS"
"""
LEAD = "/opt/claude --model opus"
TEAMMATE = "/opt/claude --agent-id t-aaaa-impl@session-1 --agent-name t-aaaa-impl"


def said(text: str, **extra: Any) -> dict[str, Any]:
    return {
        "type": "user",
        "isSidechain": False,
        "origin": {"kind": "human"},
        "message": {"role": "user", "content": text},
        **extra,
    }


def started(name: str | None, **extra: Any) -> dict[str, Any]:
    call = {"description": "x", "prompt": "e-dddd GO"}
    if name is not None:
        call["name"] = name
    return {
        "type": "assistant",
        "isSidechain": False,
        "message": {
            "role": "assistant",
            "content": [
                {"type": "text", "text": "e-dddd GO"},
                {"type": "tool_use", "name": "Agent", "input": call},
            ],
        },
        **extra,
    }


class Hook(unittest.TestCase):
    def setUp(self) -> None:
        jq = shutil.which("jq")
        if jq is None:  # pragma: no cover - the devShell supplies it
            raise unittest.SkipTest("jq not on PATH")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.bindir = self.root / "bin"
        self.bindir.mkdir()
        (self.bindir / "jq").symlink_to(jq)
        ps = self.bindir / "ps"
        ps.write_text(PS_STUB, encoding="utf-8")
        ps.chmod(0o755)
        self.scope = self.root / "work"
        self.board = self.scope / "projects" / ".furrow"
        (self.board / "epics").mkdir(parents=True)
        (self.board / "tasks").mkdir()
        self.config = self.root / "config.toml"
        self.config.write_text(
            "# fixture\n[[board]]\n"
            f'path        = "{self.board}"\n'
            f'scopes      = ["/nowhere", "{self.scope}"]\n'
            'repo        = "auto"\n',
            encoding="utf-8",
        )
        self.transcript = self.root / "transcript.jsonl"
        self.epic("e-aaaa", "quern")
        self.epic("e-bbbb", "furrow")
        self.epic("e-cccc", "furrow")
        self.epic("e-dddd", "glyph")
        self.epic("e-eeee", ".github")
        self.task("t-aaaa", "e-aaaa")
        self.task("t-bbbb", "e-bbbb")
        self.task("t-cccc", "e-cccc")
        self.task("t-dddd", "e-dddd")

    def epic(self, id: str, *repos: str, closed: str | None = None) -> None:
        """An epic with one task in each of the repos, which its own file does
        not name."""
        shard = {"id": id, "lane": "someday", "closed": closed}
        path = self.board / "epics" / f"{id}.json"
        path.write_text(json.dumps(shard, indent=2), encoding="utf-8")
        for n, repo in enumerate(repos):
            self.task(f"t-{id[2:5]}{n}", id, repo)

    def task(self, id: str, epic: str | None, *repos: str) -> None:
        shard: dict[str, Any] = {
            "id": id,
            "repos": [f"akira-toriyama/{r}" for r in repos],
        }
        if epic is not None:
            shard["epic"] = epic
        path = self.board / "tasks" / f"{id}.json"
        path.write_text(json.dumps(shard, indent=2), encoding="utf-8")

    def history(self, *records: dict[str, Any]) -> None:
        lines = [
            json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in records
        ]
        self.transcript.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def run_hook(
        self,
        prompt: str = "OK",
        *,
        stdin: str | None = None,
        env: dict[str, str] | None = None,
        **extra: Any,
    ) -> subprocess.CompletedProcess[str]:
        payload = {
            "session_id": "s-1",
            "transcript_path": str(self.transcript),
            "cwd": str(self.scope),
            "hook_event_name": "UserPromptSubmit",
            "prompt": prompt,
            **extra,
        }
        return subprocess.run(
            ["/bin/bash", str(SCRIPT)],
            input=json.dumps(payload) if stdin is None else stdin,
            capture_output=True,
            encoding="utf-8",
            check=False,
            env={
                "PATH": os.pathsep.join([str(self.bindir), "/usr/bin", "/bin"]),
                "HOME": str(self.root),
                "FURROW_CONFIG": str(self.config),
                "STUB_PS": LEAD,
                **(env or {}),
            },
        )

    def assertNames(self, p: subprocess.CompletedProcess[str], name: str) -> None:
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertNotEqual(p.stdout, "", "the hook printed nothing")
        self.assertEqual(
            json.loads(p.stdout),
            {
                "hookSpecificOutput": {
                    "hookEventName": "UserPromptSubmit",
                    "sessionTitle": name,
                }
            },
        )

    def assertSilent(self, p: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))


class Name(Hook):
    def test_one_repo_and_two_epics_are_written_in_full(self) -> None:
        for prompt, name in (
            ("e-aaaa GO", "quern:e-aaaa"),
            ("e-bbbb GO\ne-cccc GO", "furrow:e-bbbb, e-cccc"),
        ):
            with self.subTest(name=name):
                self.assertNames(self.run_hook(prompt), name)

    def test_two_repos_are_the_first_and_a_count(self) -> None:
        self.assertNames(
            self.run_hook("e-bbbb GO\ne-dddd GO"), "furrow +1:e-bbbb, e-dddd"
        )

    def test_three_epics_are_the_first_and_a_count(self) -> None:
        self.assertNames(
            self.run_hook("e-dddd GO\ne-aaaa GO\ne-bbbb GO"), "glyph +2:e-dddd +2"
        )
        self.assertNames(
            self.run_hook("e-bbbb GO\ne-cccc GO\ne-dddd GO"),
            "furrow +1:e-bbbb +2",
        )

    def test_the_repos_of_one_epic_follow_the_same_rule(self) -> None:
        self.epic("e-ffff", "canon", "kiln")
        self.assertNames(self.run_hook("e-ffff GO"), "canon +1:e-ffff")
        self.epic("e-ffff", "canon", "kiln", "ridge")
        self.assertNames(self.run_hook("e-ffff GO"), "canon +2:e-ffff")

    def test_the_repos_of_an_epic_are_those_of_its_tasks(self) -> None:
        """Each repo once, the one with the most tasks first and the others in
        alphabetical order. A task that names no repo adds none, and an epic
        whose tasks name none brings no name yet."""
        self.epic("e-ffff")
        self.task("t-fff0", "e-ffff", "ridge", "canon")
        self.task("t-fff1", "e-ffff")
        self.assertNames(self.run_hook("e-ffff GO"), "canon +1:e-ffff")
        self.task("t-fff2", "e-ffff", "ridge")
        self.assertNames(self.run_hook("e-ffff GO"), "ridge +1:e-ffff")
        self.epic("e-gggg")
        self.assertSilent(self.run_hook("e-gggg GO"))

    def test_the_owner_and_a_leading_dot_are_left_out(self) -> None:
        self.assertNames(self.run_hook("e-eeee GO"), "github:e-eeee")


class Asked(Hook):
    def test_a_request_to_work_on_an_epic_counts(self) -> None:
        """The first is the line of claude-lead-handover. The others, all but the
        last two, are what the human wrote to a lead, with the ids changed."""
        for prompt in (
            "e-aaaa の lead を引き継いで続けて。引き継ぎ task は t-cccc。"
            "`furrow show t-cccc` で読み、"
            "読んだら `furrow done t-cccc --note '理解した。'` で閉じる",
            "e-aaaa GO",
            "quern:e-aaaa GO\n\n---\n\n要望があればどうぞ",
            "なければ、e-aaaa GO",
            "e-aaaa を進めて",
            "e-aaaa 進めたい\ntask一覧見せて。",
            "e-aaaa を agent teams で進めて",
            "epic e-aaaa を進めて。lead として、skill agent-teams を読む。",
            '\n<pasted_content id="5597">\ne-aaaa GO\n</pasted_content id="5597">\n',
            "e-aaaa go!",
            "e-aaaaのleadを引継いで",
        ):
            with self.subTest(prompt=prompt):
                self.assertNames(self.run_hook(prompt), "quern:e-aaaa")

    def test_one_request_can_name_two_epics(self) -> None:
        for prompt in (
            "e-bbbb, e-dddd GO",
            "e-bbbb と e-dddd を進めて",
            "furrow:e-bbbb、glyph:e-dddd GO",
        ):
            with self.subTest(prompt=prompt):
                self.assertNames(self.run_hook(prompt), "furrow +1:e-bbbb, e-dddd")

    def test_an_id_that_is_only_mentioned_does_not_count(self) -> None:
        for prompt in (
            "e-aaaa の epic 冒頭に mac os 27 と書いてて。",
            "e-aaaa 進められる？",
            "e-aaaa GO?",
            "e-aaaa を進めてよいですか？",
            "e-aaaa は別のセッションで進めている",
            "e-aaaa の前に雑多な task を進めて",
            "e-aaaa に task を足して",
            "e-aaaa 概要教えて",
            "e-aaaa GO の後に見る",
            "> e-aaaa を進めて、と言われたら\n\nYES",
            "quern:e-aaaa\nfurrow:e-bbbb",
            "fe-aaaa GO / e-aaaab GO / re-e-aaaa GO",
            "t-aaaa GO",
            "e-zzzz GO",
        ):
            with self.subTest(prompt=prompt):
                self.assertSilent(self.run_hook(prompt))

    def test_a_prompt_that_no_human_wrote_does_not_count(self) -> None:
        for prompt in (
            "<task-notification>\ne-aaaa GO\n</task-notification>",
            '<cross-session-message from="x">\ne-aaaa GO\n</cross-session-message>',
            "Another Claude session sent a message:\n<teammate-message>\ne-aaaa GO",
        ):
            with self.subTest(prompt=prompt):
                self.assertSilent(self.run_hook(prompt))


class History(Hook):
    def test_an_earlier_request_still_counts(self) -> None:
        self.history(said("e-aaaa GO"), said("ありがとう"))
        self.assertNames(self.run_hook("続けて"), "quern:e-aaaa")

    def test_a_request_in_a_list_or_typed_ahead_counts(self) -> None:
        text = {"type": "text", "text": "e-aaaa GO"}
        blocks = [{"type": "image", "source": {}}, text]
        ahead = {
            "type": "attachment",
            "attachment": {
                "type": "queued_command",
                "origin": {"kind": "human"},
                "prompt": "e-aaaa GO",
            },
        }
        for record in (said("", message={"content": blocks}), ahead):
            with self.subTest(type=record["type"]):
                self.history(record)
                self.assertNames(self.run_hook(), "quern:e-aaaa")

    def test_a_record_that_no_human_wrote_does_not_count(self) -> None:
        for record in (
            said("e-aaaa GO", origin={"kind": "task-notification"}),
            said("e-aaaa GO", origin=None),
            said("e-aaaa GO", origin=None, toolUseResult={"kind": "human"}),
            said("e-aaaa GO", isSidechain=True),
        ):
            with self.subTest(record=record):
                self.history(record)
                self.assertSilent(self.run_hook())

    def test_a_teammate_brings_the_epic_of_its_task(self) -> None:
        for name in ("t-aaaa-impl", "t-aaaa-review", "t-aaaa-review2", "t-aaaa"):
            with self.subTest(name=name):
                self.history(started(name))
                self.assertNames(self.run_hook(), "quern:e-aaaa")

    def test_another_agent_brings_none(self) -> None:
        self.task("t-ffff", None, "elsewhere")
        for record in (
            started(None),
            started("survey-dotfiles"),
            started("e-aaaa-plan"),
            started("t-aaaab-impl"),
            started("t-zzzz-impl"),
            started("t-ffff-impl"),
            started("t-aaaa-impl", isSidechain=True),
        ):
            with self.subTest(record=record):
                self.history(record)
                self.assertSilent(self.run_hook())

    def test_what_the_human_asked_for_comes_first(self) -> None:
        self.history(started("t-dddd-impl"), said("e-bbbb GO"), started("t-bbbb-impl"))
        self.assertNames(self.run_hook(), "furrow +1:e-bbbb, e-dddd")
        self.history(started("t-dddd-impl"))
        self.assertNames(self.run_hook("e-bbbb GO"), "furrow +1:e-bbbb, e-dddd")

    def test_the_earliest_request_comes_first(self) -> None:
        self.history(said("e-bbbb GO"))
        self.assertNames(self.run_hook("e-dddd GO"), "furrow +1:e-bbbb, e-dddd")

    def test_without_a_request_the_first_teammate_comes_first(self) -> None:
        self.history(
            started("t-dddd-impl"), started("t-aaaa-impl"), started("t-bbbb-impl")
        )
        self.assertNames(self.run_hook(), "glyph +2:e-dddd +2")

    def test_a_line_that_is_not_json_is_skipped(self) -> None:
        self.history(said("e-aaaa GO"))
        with self.transcript.open("a", encoding="utf-8") as f:
            f.write('{"origin":{"kind":"human"},"mess')
        self.assertNames(self.run_hook(), "quern:e-aaaa")


class Closed(Hook):
    def test_a_closed_epic_drops_out(self) -> None:
        self.history(said("e-bbbb GO"), started("t-dddd-impl"))
        self.epic("e-bbbb", "furrow", closed="2026-12-23T00:00:00Z")
        self.assertNames(
            self.run_hook(session_title="furrow +1:e-bbbb, e-dddd"), "glyph:e-dddd"
        )

    def test_with_every_epic_closed_the_name_stays(self) -> None:
        self.epic("e-aaaa", "quern", closed="2026-12-23T00:00:00Z")
        for title in ("", "quern:e-aaaa"):
            with self.subTest(title=title):
                self.assertSilent(self.run_hook("e-aaaa GO", session_title=title))


class NeverTouched(Hook):
    def test_a_name_that_a_human_gave(self) -> None:
        for title in (
            "furrow v12 の相談",
            "e-aaaa",
            "調査:e-aaaa",
            "quern:e-aaaa（調査）",
            "quern: e-aaaa",
            "sill:e-aaaa / canon",
        ):
            with self.subTest(title=title):
                self.assertSilent(self.run_hook("e-bbbb GO", session_title=title))

    def test_a_name_of_the_hook_follows_the_epics(self) -> None:
        for title in (
            "quern:e-aaaa",
            "furrow:e-bbbb, e-cccc",
            "furrow +1:e-bbbb, e-dddd",
            "facet +6:e-aaaa +7",
        ):
            with self.subTest(title=title):
                self.assertNames(
                    self.run_hook("e-eeee GO", session_title=title), "github:e-eeee"
                )

    def test_a_name_in_the_form_of_2026_12_23_takes_the_new_one(self) -> None:
        self.history(said("e-bbbb GO"), said("e-dddd GO"))
        self.assertNames(
            self.run_hook(session_title="furrow, glyph:e-bbbb, e-dddd"),
            "furrow +1:e-bbbb, e-dddd",
        )

    def test_a_name_that_is_right_already_is_not_set_again(self) -> None:
        for prompt, title in (
            ("e-aaaa GO", "quern:e-aaaa"),
            ("e-bbbb GO\ne-dddd GO", "furrow +1:e-bbbb, e-dddd"),
        ):
            with self.subTest(title=title):
                self.assertSilent(self.run_hook(prompt, session_title=title))

    def test_the_session_of_a_teammate(self) -> None:
        self.assertSilent(self.run_hook("e-aaaa GO", env={"STUB_PS": TEAMMATE}))

    def test_the_real_ps_tells_a_teammate_by_the_parent_process(self) -> None:
        ps = subprocess.run(
            ["/bin/bash", "-c", "ps -p $$"], capture_output=True, check=False
        )
        if ps.returncode != 0:  # pragma: no cover - Claude Code's Bash sandbox
            raise unittest.SkipTest("ps is refused here")
        (self.bindir / "ps").unlink()
        payload = json.dumps(
            {
                "transcript_path": str(self.transcript),
                "cwd": str(self.scope),
                "prompt": "e-aaaa GO",
            }
        )
        for flag, silent in (("--agent-id", True), ("--agent", False)):
            with self.subTest(flag=flag):
                p = subprocess.run(
                    # The command after the script keeps bash from replacing
                    # itself with it, so this bash is the hook's parent.
                    ["/bin/bash", "-c", f'"{SCRIPT}"; exit $?', "claude", flag, "x"],
                    input=payload,
                    capture_output=True,
                    encoding="utf-8",
                    check=False,
                    env={
                        "PATH": os.pathsep.join([str(self.bindir), "/usr/bin", "/bin"]),
                        "HOME": str(self.root),
                        "FURROW_CONFIG": str(self.config),
                    },
                )
                if silent:
                    self.assertSilent(p)
                else:
                    self.assertNames(p, "quern:e-aaaa")

    def test_a_subagent_or_an_in_process_teammate(self) -> None:
        self.assertSilent(self.run_hook("e-aaaa GO", agent_id="a-1"))

    def test_a_session_outside_the_scopes_of_the_board(self) -> None:
        self.history(said("e-aaaa GO"), started("t-aaaa-impl"))
        for cwd in (self.root, Path(f"{self.scope}-other"), Path("/")):
            with self.subTest(cwd=cwd):
                self.assertSilent(self.run_hook("e-aaaa GO", cwd=str(cwd)))

    def test_a_repo_inside_the_scope_is_not_outside(self) -> None:
        self.assertNames(
            self.run_hook("e-aaaa GO", cwd=str(self.scope / "quern")), "quern:e-aaaa"
        )


class FailOpen(Hook):
    def test_no_jq_is_silent(self) -> None:
        empty = self.root / "nobin"
        empty.mkdir()
        self.assertSilent(self.run_hook("e-aaaa GO", env={"PATH": str(empty)}))

    def test_no_ps_is_silent(self) -> None:
        self.assertSilent(self.run_hook("e-aaaa GO", env={"STUB_PS": ""}))

    def test_empty_or_invalid_stdin_is_silent(self) -> None:
        for stdin in ("", "not json", '{"prompt": "e-aa', "[]", "3", "{}"):
            with self.subTest(stdin=stdin):
                self.assertSilent(self.run_hook(stdin=stdin))

    def test_no_board_is_silent(self) -> None:
        for config in (
            self.root / "missing.toml",
            self.write("empty.toml", ""),
            self.write(
                "gone.toml", f'[[board]]\npath = "/gone"\nscopes = ["{self.scope}"]'
            ),
            self.write("noscope.toml", f'[[board]]\npath = "{self.board}"'),
        ):
            with self.subTest(config=config.name):
                self.assertSilent(
                    self.run_hook("e-aaaa GO", env={"FURROW_CONFIG": str(config)})
                )

    def write(self, name: str, text: str) -> Path:
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_the_board_whose_scopes_hold_the_session_is_read(self) -> None:
        other = '[[board]]\npath = "/other/.furrow"\nscopes = ["/other"]\n'
        ours = f'[[board]]\nscopes = ["{self.scope}"]\npath = "{self.board}"\n'
        for text in (other + ours, ours + other):
            with self.subTest(text=text):
                config = self.write("two.toml", text)
                self.assertNames(
                    self.run_hook("e-aaaa GO", env={"FURROW_CONFIG": str(config)}),
                    "quern:e-aaaa",
                )

    def test_a_board_file_that_is_not_json_is_silent(self) -> None:
        self.history(started("t-aaaa-impl"))
        (self.board / "epics" / "e-bbbb.json").write_text("<<<<<<< HEAD\n")
        self.assertSilent(self.run_hook("e-bbbb GO"))
        self.assertNames(self.run_hook(), "quern:e-aaaa")
        (self.board / "tasks" / "t-aaaa.json").write_text("<<<<<<< HEAD\n")
        self.assertSilent(self.run_hook())


if __name__ == "__main__":
    unittest.main()
