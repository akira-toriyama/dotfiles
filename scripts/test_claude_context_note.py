"""Fixture tests for claude-context-note (PostToolUse hook).

What is pinned:
  1. the measure: the newest main-loop assistant record's usage, the sum of
     input_tokens, cache_read_input_tokens and cache_creation_input_tokens,
     against the 1,000,000-token window — 20% fires the exact note, one token
     less is silent
  2. the stages: once at 20%, then once per further 5% in one session; a jump
     over a stage fires once; after a drop (a compaction) a stage already
     passed stays silent; sessions are independent; parallel calls fire one
     note between them
  3. what does not count: a subagent's call (agent_id), sidechain records,
     zero-usage records, records older than the last 2 MiB
  4. fail-open: no jq, empty or invalid stdin, no transcript, no usage, a
     session id that is not a file name, an unwritable cache → no output,
     exit 0
  5. upkeep: a note deletes the markers older than 7 days
  6. the thread note: when the record the usage is read from carries
     `projectsSession: true`, the note asks for a new thread through the
     coordinator; any other value of the field gives the session's note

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


def note(pct: int, k: int, *, thread: bool = False) -> str:
    place = "thread" if thread else "session"
    new = "a new thread of this project" if thread else "a new session"
    last = (
        "Last, ask the coordinator of this project to start a new thread with "
        "the instruction `t-xxxx GO`, and tell the user in one line that you "
        "asked. A thread cannot start another thread."
        if thread
        else "Last, show the line to type in the next session: `t-xxxx GO`."
    )
    return (
        f"Your context is at {pct}% ({k}k of 1M tokens), past the 20% line. "
        f"At a clean break, consider handing the work over to {new}. "
        "This is strongly recommended, and the decision is yours.\n"
        f"- If little work remains, finish it in this {place}. "
        "Do not leave work half done.\n"
        "- Do not stop running subagents. "
        "Wait for them to return before you hand over.\n"
        "- To hand over, update the task body as for an interruption: tick its "
        f"checkboxes and leave one line on what the next {place} should do. If "
        f"the work has no task, file one. {last}"
    )


def fired(pct: int, k: int, *, thread: bool = False) -> dict[str, Any]:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": note(pct, k, thread=thread),
        }
    }


def assistant(
    read: int,
    *,
    create: int = 0,
    fresh: int = 0,
    sidechain: bool = False,
    project: object = None,
) -> dict[str, Any]:
    return {
        "type": "assistant",
        "isSidechain": sidechain,
        **({} if project is None else {"projectsSession": project}),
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
        self, read: int, *, session: str = "s-1"
    ) -> subprocess.CompletedProcess[str]:
        self.write(assistant(read))
        return self.run_hook(self.payload(session))

    def assertFired(
        self,
        p: subprocess.CompletedProcess[str],
        pct: int,
        k: int,
        *,
        thread: bool = False,
    ) -> None:
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout), fired(pct, k, thread=thread))

    def assertSilent(self, p: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))


class Measure(Hook):
    def test_twenty_percent_fires_and_one_token_less_is_silent(self) -> None:
        self.assertSilent(self.at(199_999))
        self.assertFired(self.at(200_000), 20, 200)

    def test_the_three_input_fields_are_summed(self) -> None:
        """Any one field stays under 20%; their sum is the context."""
        self.write(assistant(150_000, create=60_000, fresh=3_456))
        self.assertFired(self.run_hook(), 21, 213)

    def test_the_newest_main_loop_record_decides(self) -> None:
        with self.subTest("grown"):
            self.write(assistant(100_000), assistant(213_000))
            self.assertFired(self.run_hook(), 21, 213)
        with self.subTest("dropped"):
            self.write(assistant(213_000), assistant(100_000))
            self.assertSilent(self.run_hook(self.payload("s-2")))

    def test_the_last_two_mebibytes_are_read(self) -> None:
        """The read starts inside a line; that partial line is skipped."""
        big = [filler(100_000) for _ in range(25)]
        with self.subTest("a record after the filler counts"):
            self.write(*big, assistant(213_000))
            self.assertFired(self.run_hook(), 21, 213)
        with self.subTest("a record before 2.5 MB of filler is out of reach"):
            self.write(assistant(213_000), *big)
            self.assertSilent(self.run_hook(self.payload("s-2")))


class Thread(Hook):
    def test_a_project_thread_gets_the_thread_note(self) -> None:
        self.write(assistant(213_000, project=True))
        self.assertFired(self.run_hook(), 21, 213, thread=True)

    def test_the_record_the_usage_is_read_from_decides(self) -> None:
        """A zero-usage record is skipped, and so is its projectsSession."""
        with self.subTest("the newest record with usage is a thread's"):
            self.write(assistant(100_000), assistant(213_000, project=True))
            self.assertFired(self.run_hook(), 21, 213, thread=True)
        with self.subTest("only a skipped record carries the field"):
            self.write(assistant(213_000), assistant(0, project=True))
            self.assertFired(self.run_hook(self.payload("s-2")), 21, 213)

    def test_any_other_value_of_the_field_gives_the_session_note(self) -> None:
        for n, value in enumerate((False, "true", 1, {})):
            with self.subTest(value=value):
                self.write(assistant(213_000, project=value))
                self.assertFired(self.run_hook(self.payload(f"s-{n}")), 21, 213)


class Stages(Hook):
    def test_one_note_per_five_percent(self) -> None:
        self.assertFired(self.at(210_000), 21, 210)
        self.assertSilent(self.at(220_000))
        self.assertSilent(self.at(249_999))
        self.assertFired(self.at(250_000), 25, 250)
        self.assertSilent(self.at(260_000))
        self.assertFired(self.at(312_000), 31, 312)

    def test_a_jump_over_a_stage_fires_once(self) -> None:
        self.assertSilent(self.at(180_000))
        self.assertFired(self.at(270_000), 27, 270)
        self.assertSilent(self.at(280_000))
        self.assertFired(self.at(300_000), 30, 300)

    def test_a_stage_already_passed_stays_silent_after_a_drop(self) -> None:
        self.assertFired(self.at(270_000), 27, 270)
        self.assertSilent(self.at(60_000))
        self.assertSilent(self.at(210_000))
        self.assertSilent(self.at(260_000))
        self.assertFired(self.at(300_000), 30, 300)

    def test_sessions_are_independent(self) -> None:
        self.assertFired(self.at(210_000, session="s-1"), 21, 210)
        self.assertFired(self.at(210_000, session="s-2"), 21, 210)
        self.assertSilent(self.at(210_000, session="s-1"))

    def test_parallel_calls_fire_one_note(self) -> None:
        """Every stdin is written before any output is read, so the hooks run
        at once, as for parallel tool calls."""
        self.write(assistant(213_000))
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
            for _ in range(16)
        ]
        for p in procs:
            assert p.stdin is not None
            p.stdin.write(self.payload())
            p.stdin.close()
        outs = []
        for p in procs:
            assert p.stdout is not None
            with p.stdout:
                outs.append(p.stdout.read())
        self.assertEqual([p.wait() for p in procs], [0] * 16)
        self.assertEqual(len([o for o in outs if o]), 1, outs)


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
        self.assertFired(self.run_hook(), 21, 213)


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


class Upkeep(Hook):
    def test_a_note_deletes_markers_older_than_seven_days(self) -> None:
        self.markers.mkdir(parents=True)
        old = self.markers / "s-old.20"
        recent = self.markers / "s-recent.20"
        old.touch()
        recent.touch()
        ten_days_ago = time.time() - 10 * 86_400
        os.utime(old, (ten_days_ago, ten_days_ago))
        self.assertFired(self.at(213_000), 21, 213)
        self.assertFalse(old.exists())
        self.assertTrue(recent.exists())
        self.assertEqual(
            sorted(p.name for p in self.markers.iterdir()),
            ["s-1.20", "s-recent.20"],
        )


if __name__ == "__main__":
    unittest.main()
