"""Fixture tests for claude-context-note (PostToolUse hook).

What is pinned:
  1. the measure: the newest main-loop assistant record's usage, the sum of
     input_tokens, cache_read_input_tokens and cache_creation_input_tokens
  2. the lines: a lead, or a session without a team, gets its exact note to
     write at 200,000 tokens and its exact note to ask for a replacement at
     300,000, and a pane teammate gets its own at 300,000; one token less is
     silent. The role is the record's agentName, whatever agent_type the hook
     input has
  3. one note per crossing: silent above a line until a drop below the role's
     first line (a compaction) and a new crossing, which gives a teammate a
     different note; a lead that passes both lines at once gets the second
     note alone; sessions are independent; parallel calls fire one note
     between them
  4. what does not count: a subagent's call (agent_id), sidechain records,
     zero-usage records, records older than the last 2 MiB
  5. fail-open: no jq, empty or invalid stdin, no transcript, no usage, a
     session id that is not a file name, an unwritable cache → no output,
     exit 0
  6. upkeep: a note deletes the markers older than 7 days

PATH holds jq and the system directories only (tail, mkdir, find). HOME is a
temporary directory, so the markers live there.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-context-note"


def lead_note(man: int, share: int) -> str:
    return (
        f"この会話の context が {man} 万トークンです"
        f"（自動要約が始まる約 36.7 万の {share} 割）。"
        "20 万を超えた会話は、1 時間ほど発言が無いと自動で要約されます。"
        "会話だけにある決定と残りを、それが変える task の本文に書き、"
        "そのまま作業を続けてください。"
        "epic 全体の決定だけは、`furrow note <epic>` で epic の本文に書きます。"
    )


def lead_replace_note(man: int, share: int) -> str:
    return (
        f"この会話の context が {man} 万トークンです"
        f"（自動要約が始まる約 36.7 万の {share} 割）。"
        "30 万を超えたので、lead の交代を人間に申請してください。\n"
        "新しい teammate は起こしません。"
        "動いている teammate がいなければこの turn で、"
        "いれば全員が返ってきた turn で、"
        "agent-teams の skill の「lead: 交代する」の手順で申請します。"
    )


def teammate_note(man: int, share: int) -> str:
    return (
        f"この会話の context が {man} 万トークンです"
        f"（自動要約が始まる約 36.7 万の {share} 割）。"
        "要約の後も、作業はそのまま続けられます。"
        "今のうちに、決めたことと残りを task の本文に書いてください。\n"
        "残りが別の pull request に分かれるなら、そこで lead に返します"
        "（projects の CLAUDE.md の 3 節）。"
    )


def teammate_again_note(man: int, share: int) -> str:
    return (
        f"この会話の context が、要約の後にもう一度 {man} 万トークンになりました"
        f"（自動要約が始まる約 36.7 万の {share} 割）。"
        "1 人には大きすぎる task です。\n"
        "区切りのよいところで残りを task の本文に書き、lead に返してください"
        "（projects の CLAUDE.md の 3 節）。"
    )


def assistant(
    read: int,
    *,
    create: int = 0,
    fresh: int = 0,
    sidechain: bool = False,
    agent: str | None = None,
) -> dict[str, Any]:
    return {
        "type": "assistant",
        "isSidechain": sidechain,
        **({"agentName": agent, "teamName": "session-1"} if agent else {}),
        "message": {
            "model": "claude-opus-5-5",
            "usage": {
                "input_tokens": fresh,
                "cache_read_input_tokens": read,
                "cache_creation_input_tokens": create,
                "output_tokens": 300,
            },
        },
    }


def filler(size: int) -> dict[str, Any]:
    return {"type": "user", "message": {"content": "x" * size}}


class Hook(unittest.TestCase):
    def setUp(self) -> None:
        jq = shutil.which("jq")
        if jq is None:  # pragma: no cover - the devShell supplies it
            raise unittest.SkipTest("jq not on PATH")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(os.path.realpath(tmp.name))
        self.bindir = root / "bin"
        self.bindir.mkdir()
        (self.bindir / "jq").symlink_to(jq)
        self.home = root / "home"
        self.home.mkdir()
        self.markers = self.home / ".cache" / "claude-context-note"
        self.transcript = root / "session.jsonl"
        self.path = os.pathsep.join([str(self.bindir), "/usr/bin", "/bin"])

    def write(self, *records: dict[str, Any] | str) -> None:
        with self.transcript.open("w", encoding="utf-8") as f:
            for r in records:
                f.write((r if isinstance(r, str) else json.dumps(r)) + "\n")

    def payload(self, session: str = "s-1", **extra: Any) -> str:
        return json.dumps(
            {
                "session_id": session,
                "transcript_path": str(self.transcript),
                "hook_event_name": "PostToolUse",
                "tool_name": "Bash",
                **extra,
            }
        )

    def run_hook(
        self, stdin: str | None = None, *, path: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["/bin/bash", str(SCRIPT)],
            input=self.payload() if stdin is None else stdin,
            capture_output=True,
            encoding="utf-8",
            check=False,
            env={"PATH": path or self.path, "HOME": str(self.home)},
        )

    def at(
        self, read: int, *, session: str = "s-1", agent: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        self.write(assistant(read, agent=agent))
        return self.run_hook(self.payload(session))

    def assertFired(self, p: subprocess.CompletedProcess[str], note: str) -> None:
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(
            json.loads(p.stdout),
            {
                "hookSpecificOutput": {
                    "hookEventName": "PostToolUse",
                    "additionalContext": note,
                }
            },
        )

    def assertSilent(self, p: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))


class Measure(Hook):
    def test_the_three_input_fields_are_summed(self) -> None:
        """Any one field stays under the line; their sum is the context."""
        self.write(assistant(150_000, create=60_000, fresh=3_456))
        self.assertFired(self.run_hook(), lead_note(21, 5))

    def test_the_newest_main_loop_record_decides(self) -> None:
        with self.subTest("grown"):
            self.write(assistant(100_000), assistant(213_000))
            self.assertFired(self.run_hook(), lead_note(21, 5))
        with self.subTest("dropped"):
            self.write(assistant(213_000), assistant(100_000))
            self.assertSilent(self.run_hook(self.payload("s-2")))

    def test_the_last_two_mebibytes_are_read(self) -> None:
        """The read starts inside a line; that partial line is skipped."""
        big = [filler(100_000) for _ in range(25)]
        with self.subTest("a record after the filler counts"):
            self.write(*big, assistant(213_000))
            self.assertFired(self.run_hook(), lead_note(21, 5))
        with self.subTest("a record before 2.5 MB of filler is out of reach"):
            self.write(assistant(213_000), *big)
            self.assertSilent(self.run_hook(self.payload("s-2")))


class Lines(Hook):
    def test_a_lead_is_told_at_200k(self) -> None:
        self.assertSilent(self.at(199_999))
        self.assertFired(self.at(200_000), lead_note(20, 5))

    def test_a_lead_is_told_to_ask_for_its_replacement_at_300k(self) -> None:
        self.assertFired(self.at(210_000), lead_note(21, 5))
        self.assertSilent(self.at(299_999))
        self.assertFired(self.at(300_000), lead_replace_note(30, 8))

    def test_a_pane_teammate_is_told_at_300k(self) -> None:
        self.assertSilent(self.at(200_000, agent="t-1-impl"))
        self.assertSilent(self.at(299_999, agent="t-1-impl"))
        self.assertFired(self.at(300_000, agent="t-1-impl"), teammate_note(30, 8))

    def test_agent_type_does_not_make_a_teammate(self) -> None:
        """A person's `claude --agent` session has it, and a pane teammate
        started without a subagent_type does not (both measured)."""
        self.write(assistant(200_000))
        stdin = self.payload(agent_type="general-purpose")
        self.assertFired(self.run_hook(stdin), lead_note(20, 5))

    def test_a_jump_past_the_compaction_point_still_fires(self) -> None:
        self.assertFired(self.at(376_000), lead_replace_note(37, 10))


class Crossings(Hook):
    def test_one_note_above_each_line_of_a_lead(self) -> None:
        self.assertFired(self.at(210_000), lead_note(21, 5))
        for read in (220_000, 250_000, 299_999):
            self.assertSilent(self.at(read))
        self.assertFired(self.at(310_000), lead_replace_note(31, 8))
        for read in (320_000, 366_000):
            self.assertSilent(self.at(read))

    def test_a_lead_that_passes_both_lines_at_once_gets_one_note(self) -> None:
        self.assertFired(self.at(310_000), lead_replace_note(31, 8))
        self.assertSilent(self.at(320_000))

    def test_a_lead_gets_the_same_notes_after_a_compaction(self) -> None:
        for _ in range(3):
            self.assertFired(self.at(205_000), lead_note(20, 5))
            self.assertFired(self.at(301_000), lead_replace_note(30, 8))
            self.assertSilent(self.at(360_000))
            self.assertSilent(self.at(110_000))

    def test_a_lead_is_not_asked_again_without_a_compaction(self) -> None:
        """A drop that stays above the first line is no compaction."""
        self.assertFired(self.at(301_000), lead_replace_note(30, 8))
        self.assertSilent(self.at(250_000))
        self.assertSilent(self.at(302_000))

    def test_a_teammate_gets_another_note_after_a_compaction(self) -> None:
        me = "t-1-impl"
        self.assertFired(self.at(310_000, agent=me), teammate_note(31, 8))
        self.assertSilent(self.at(110_000, agent=me))
        self.assertSilent(self.at(120_000, agent=me))
        self.assertFired(self.at(301_000, agent=me), teammate_again_note(30, 8))
        self.assertSilent(self.at(350_000, agent=me))
        self.assertSilent(self.at(110_000, agent=me))
        self.assertFired(self.at(302_000, agent=me), teammate_again_note(30, 8))

    def test_sessions_are_independent(self) -> None:
        self.assertFired(self.at(210_000, session="s-1"), lead_note(21, 5))
        self.assertFired(self.at(210_000, session="s-2"), lead_note(21, 5))
        self.assertSilent(self.at(210_000, session="s-1"))

    def test_parallel_calls_fire_one_note(self) -> None:
        """Every stdin is written before any output is read, so the hooks run
        at once, as for parallel tool calls."""
        for read in (213_000, 313_000):
            with self.subTest(read=read):
                self.write(assistant(read))
                outs = self.run_at_once(16, self.payload(f"s-{read}"))
                self.assertEqual(len([o for o in outs if o]), 1, outs)

    def run_at_once(self, count: int, stdin: str) -> list[str]:
        env = {"PATH": self.path, "HOME": str(self.home)}
        procs = [
            subprocess.Popen(
                ["/bin/bash", str(SCRIPT)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                encoding="utf-8",
                env=env,
            )
            for _ in range(count)
        ]
        for p in procs:
            assert p.stdin is not None
            p.stdin.write(stdin)
            p.stdin.close()
        outs = []
        for p in procs:
            assert p.stdout is not None
            with p.stdout:
                outs.append(p.stdout.read())
        self.assertEqual([p.wait() for p in procs], [0] * count)
        return outs


class DoesNotCount(Hook):
    def test_a_subagent_call_is_silent(self) -> None:
        """A subagent's transcript_path names the main transcript (measured)."""
        self.write(assistant(300_000))
        stdin = self.payload(agent_id="a3413eae371113351", agent_type="general-purpose")
        self.assertSilent(self.run_hook(stdin))
        self.assertFalse(self.markers.exists())

    def test_sidechain_records_do_not_count(self) -> None:
        self.write(assistant(100_000), assistant(300_000, sidechain=True))
        self.assertSilent(self.run_hook())

    def test_zero_usage_records_do_not_count(self) -> None:
        """A synthetic record (an API error, a usage-limit message) carries 0."""
        self.write(assistant(213_000), assistant(0))
        self.assertFired(self.run_hook(), lead_note(21, 5))


class FailOpen(Hook):
    def test_no_jq_is_silent(self) -> None:
        self.write(assistant(213_000))
        empty = self.home / "nobin"
        empty.mkdir()
        self.assertSilent(self.run_hook(path=str(empty)))

    def test_empty_or_invalid_stdin_is_silent(self) -> None:
        self.write(assistant(213_000))
        for stdin in ("", "not json", '{"session_id": "s', "[]", "3", "{}"):
            with self.subTest(stdin=stdin):
                self.assertSilent(self.run_hook(stdin))

    def test_a_session_id_that_is_not_a_file_name_is_silent(self) -> None:
        self.write(assistant(213_000))
        for sid in ("../escape", "a/b", "", "s 1"):
            with self.subTest(sid=sid):
                self.assertSilent(self.run_hook(self.payload(sid)))
        self.assertFalse((self.home / ".cache").exists())

    def test_no_transcript_or_no_usage_is_silent(self) -> None:
        with self.subTest("no file"):
            self.assertSilent(self.run_hook())
        for records in (
            [],
            ["not json", "{"],
            [{"type": "assistant", "message": {"content": []}}],
            [{"type": "assistant", "message": {"usage": {"input_tokens": "9"}}}],
            [{"type": "user", "message": {"usage": {"input_tokens": 300_000}}}],
        ):
            with self.subTest(records=records):
                self.write(*records)
                self.assertSilent(self.run_hook())

    def test_an_unwritable_cache_is_silent_every_time(self) -> None:
        """No marker means no record of the note: silence, not one per call."""
        (self.home / ".cache").write_text("a file, not a directory")
        self.write(assistant(213_000))
        self.assertSilent(self.run_hook())
        self.assertSilent(self.run_hook())
        self.assertSilent(self.at(313_000))


class Upkeep(Hook):
    def test_a_note_deletes_markers_older_than_seven_days(self) -> None:
        self.markers.mkdir(parents=True)
        old = self.markers / "s-old.over"
        recent = self.markers / "s-recent.again"
        old.touch()
        recent.touch()
        ten_days_ago = time.time() - 10 * 86_400
        os.utime(old, (ten_days_ago, ten_days_ago))
        self.assertFired(self.at(213_000), lead_note(21, 5))
        self.assertFalse(old.exists())
        self.assertTrue(recent.exists())
        self.assertEqual(
            sorted(p.name for p in self.markers.iterdir()),
            ["s-1.over", "s-recent.again"],
        )


if __name__ == "__main__":
    unittest.main()
