"""Tests for build-slot and for the swift that sends Claude's builds to it.

What they pin: no more commands run at once than there are slots, a killed holder
frees its slot, a wait that runs out ends in exit 75, and a fault of the slots
never stops the command. The commands are sleeps and stubs, never a real build.

lockf(1) is part of macOS. On the Linux runner of CI a stand-in with the same
flock(2) call takes its place on PATH, so the queue is tested there too.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parent.parent / "chezmoi" / "dot_local" / "bin"

# `lockf -s -t <seconds> <fd>`, the one form that build-slot uses.
FAKE_LOCKF = f"""#!{sys.executable}
import fcntl, sys, time
end = time.monotonic() + int(sys.argv[3])
while True:
    try:
        fcntl.flock(int(sys.argv[4]), fcntl.LOCK_EX | fcntl.LOCK_NB)
        sys.exit(0)
    except BlockingIOError:
        if time.monotonic() >= end:
            sys.exit(75)
        time.sleep(0.05)
"""

# Long enough for a loaded machine: a test that passes never waits this long.
PATIENCE = 60.0


class Fixture(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.slots = self.root / "slots"
        self.shims = self.root / "shims"
        self.stubs = self.root / "stubs"
        self.shims.mkdir()
        self.stubs.mkdir()
        for name in ("build-slot", "swift"):
            shutil.copy(BIN / f"executable_{name}", self.shims / name)
        if shutil.which("lockf") is None:
            self.stub("lockf", FAKE_LOCKF)
        self.log = self.root / "log"
        self.log.touch()

    def stub(self, name: str, text: str) -> Path:
        path = self.stubs / name
        path.write_text(text)
        path.chmod(0o755)
        return path

    def env(self, **extra: str) -> dict[str, str]:
        base = {
            key: value
            for key, value in os.environ.items()
            if key != "CLAUDECODE" and not key.startswith("BUILD_SLOT")
        }
        path = f"{self.shims}:{self.stubs}:{base['PATH']}"
        return {**base, "PATH": path, "BUILD_SLOT_DIR": str(self.slots), **extra}

    def start(self, *args: str, **extra: str) -> subprocess.Popen[str]:
        proc = subprocess.Popen(
            args,
            env=self.env(**extra),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        self.addCleanup(self.stop, proc)
        return proc

    @staticmethod
    def stop(proc: subprocess.Popen[str]) -> None:
        # macOS answers EPERM for a group in which only a zombie is left.
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()

    def run_tool(self, *args: str, **extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            args,
            env=self.env(**extra),
            capture_output=True,
            text=True,
            check=False,
            timeout=PATIENCE,
        )

    def wait_for_log(self, count: int) -> list[str]:
        end = time.monotonic() + PATIENCE
        while time.monotonic() < end:
            lines = self.log.read_text().splitlines()
            if len(lines) >= count:
                return lines
            time.sleep(0.05)
        raise AssertionError(f"{count} lines did not reach the log: {lines}")

    def hold(self, **extra: str) -> subprocess.Popen[str]:
        """Take a slot with a command that sleeps, and return once it runs."""
        before = len(self.log.read_text().splitlines())
        script = f'echo held >>"{self.log}"; exec sleep 300'
        proc = self.start("build-slot", "sh", "-c", script, **extra)
        self.wait_for_log(before + 1)
        return proc


class QueueTest(Fixture):
    def test_five_commands_never_run_more_than_three_at_once(self) -> None:
        gate = self.root / "gate"
        script = (
            f'echo start >>"{self.log}"; until [ -e "{gate}" ]; do sleep 0.1; done; '
            f'sleep 0.5; echo end >>"{self.log}"'
        )
        procs = [self.start("build-slot", "sh", "-c", script) for _ in range(5)]
        self.wait_for_log(3)
        time.sleep(3)  # both waiters have polled by now, and neither may start
        self.assertEqual(self.log.read_text().splitlines(), ["start"] * 3)
        gate.touch()
        waited = 0
        for proc in procs:
            _, err = proc.communicate(timeout=PATIENCE)
            self.assertEqual(proc.returncode, 0)
            waited += "got a slot after" in err
        running = peak = 0
        for event in self.log.read_text().splitlines():
            running += 1 if event == "start" else -1
            peak = max(peak, running)
        self.assertEqual((waited, peak, running), (2, 3, 0))

    def test_a_killed_holder_frees_its_slot(self) -> None:
        holder = self.hold(BUILD_SLOTS="1")
        os.kill(holder.pid, signal.SIGKILL)
        holder.wait(timeout=PATIENCE)
        done = self.run_tool(
            "build-slot", "echo", "next", BUILD_SLOTS="1", BUILD_SLOT_WAIT="0"
        )
        self.assertEqual((done.returncode, done.stdout), (0, "next\n"))

    def test_a_wait_that_runs_out_names_the_holder_and_exits_75(self) -> None:
        holder = self.hold(BUILD_SLOTS="1")
        done = self.run_tool(
            "build-slot", "echo", "never", BUILD_SLOTS="1", BUILD_SLOT_WAIT="1"
        )
        self.assertEqual((done.returncode, done.stdout), (75, ""))
        self.assertIn("The command has not started yet", done.stderr)
        self.assertIn("did not run (exit 75)", done.stderr)
        self.assertIn(f"slot 1: pid {holder.pid} since", done.stderr)
        self.assertIn("exec sleep 300", done.stderr)

    def test_a_waiter_behind_another_waiter_also_times_out(self) -> None:
        self.hold(BUILD_SLOTS="1")
        first = self.start("build-slot", "true", BUILD_SLOTS="1")
        assert first.stderr is not None
        self.assertIn("waiting up to 1800 s", first.stderr.readline())
        done = self.run_tool(
            "build-slot", "echo", "never", BUILD_SLOTS="1", BUILD_SLOT_WAIT="1"
        )
        self.assertEqual((done.returncode, done.stdout), (75, ""))
        self.assertIsNone(first.poll())

    def test_a_waiter_runs_when_the_holder_ends(self) -> None:
        holder = self.hold(BUILD_SLOTS="1")
        waiter = self.start("build-slot", "echo", "ran", BUILD_SLOTS="1")
        assert waiter.stderr is not None
        self.assertIn("for one of 1 slots", waiter.stderr.readline())
        os.kill(holder.pid, signal.SIGTERM)
        out, err = waiter.communicate(timeout=PATIENCE)
        self.assertEqual((waiter.returncode, out), (0, "ran\n"))
        self.assertIn("got a slot after", err)

    def test_bin_bash_finds_the_second_slot(self) -> None:
        """/bin/bash of macOS is 3.2, and `env bash` finds it on a bare PATH."""
        self.hold()
        tool = str(self.shims / "build-slot")
        done = self.run_tool("/bin/bash", tool, "echo", "ran", BUILD_SLOT_WAIT="0")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "ran\n", ""))

    def test_a_command_in_a_slot_does_not_wait_for_a_second_one(self) -> None:
        done = self.run_tool("build-slot", "build-slot", "echo", "in", BUILD_SLOTS="1")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "in\n", ""))


class CommandTest(Fixture):
    def test_the_command_keeps_its_exit_code_streams_and_arguments(self) -> None:
        script = 'printf "<%s>" "$@"; echo err >&2; exit 7'
        done = self.run_tool("build-slot", "--", "sh", "-c", script, "sh", "a b", "")
        self.assertEqual(done.returncode, 7)
        self.assertEqual((done.stdout, done.stderr), ("<a b><>", "err\n"))

    def test_a_signal_reaches_the_command_itself(self) -> None:
        holder = self.hold()
        os.kill(holder.pid, signal.SIGTERM)
        self.assertEqual(holder.wait(timeout=PATIENCE), -signal.SIGTERM)

    def test_usage(self) -> None:
        self.assertEqual(self.run_tool("build-slot").returncode, 2)
        self.assertEqual(self.run_tool("build-slot", "--nope").returncode, 2)
        self.assertIn("usage:", self.run_tool("build-slot", "--help").stdout)


class FaultTest(Fixture):
    def assert_runs_without_slot(self, reason: str, **extra: str) -> None:
        done = self.run_tool("build-slot", "sh", "-c", "echo ran; exit 3", **extra)
        self.assertEqual((done.returncode, done.stdout), (3, "ran\n"))
        self.assertEqual(len(done.stderr.splitlines()), 1, done.stderr)
        self.assertIn(reason, done.stderr)
        self.assertIn("running without a slot", done.stderr)

    def test_no_directory(self) -> None:
        self.slots.touch()
        self.assert_runs_without_slot("cannot create")

    def test_a_lock_file_that_cannot_be_opened(self) -> None:
        (self.slots / "queue").mkdir(parents=True)
        self.assert_runs_without_slot("cannot write")

    def test_a_slot_file_that_cannot_be_opened(self) -> None:
        (self.slots / "slot-1").mkdir(parents=True)
        self.assert_runs_without_slot("cannot write")

    def test_a_lockf_that_fails(self) -> None:
        self.stub("lockf", "#!/bin/sh\nexit 70\n")
        self.assert_runs_without_slot("lockf failed")

    def test_settings_that_are_not_numbers(self) -> None:
        self.assert_runs_without_slot("BUILD_SLOTS", BUILD_SLOTS="0")
        self.assert_runs_without_slot("BUILD_SLOT_WAIT", BUILD_SLOT_WAIT="soon")


class SwiftTest(Fixture):
    """The stub swift prints its arguments and whether it runs in a slot."""

    def setUp(self) -> None:
        super().setUp()
        self.stub(
            "swift",
            '#!/bin/sh\necho "slot=${BUILD_SLOT_HELD:-no} args=$*"\nexit 5\n',
        )

    def assert_swift(self, slot: str, *args: str, **extra: str) -> None:
        done = self.run_tool("swift", *args, **extra)
        self.assertEqual(
            (done.returncode, done.stdout, done.stderr),
            (5, f"slot={slot} args={' '.join(args)}\n", ""),
        )

    def test_claude_builds_and_tests_in_a_slot(self) -> None:
        self.assert_swift("1", "build", "-c", "release", CLAUDECODE="1")
        self.assert_swift("1", "test", "--filter", "A", CLAUDECODE="1")

    def test_a_build_inside_a_script_takes_a_slot(self) -> None:
        package = self.stub("package.sh", "#!/usr/bin/env bash\nswift build\n")
        done = self.run_tool(str(package), CLAUDECODE="1")
        self.assertEqual(done.stdout, "slot=1 args=build\n")

    def test_the_users_own_terminal_takes_no_slot(self) -> None:
        self.assert_swift("no", "build")
        self.assertFalse(self.slots.exists())

    def test_calls_that_build_nothing_take_no_slot(self) -> None:
        for args in (
            ("--version",),
            ("package", "dump-package"),
            ("build", "-c", "release", "--show-bin-path"),
            ("test", "--help"),
        ):
            with self.subTest(args=args):
                self.assert_swift("no", *args, CLAUDECODE="1")
        self.assert_swift("no", CLAUDECODE="1")

    def test_a_second_copy_on_path_is_not_a_loop(self) -> None:
        copy = self.root / "copy"
        shutil.copytree(self.shims, copy)
        path = f"{self.shims}:{copy}:{self.shims}:{self.env()['PATH']}"
        self.assert_swift("1", "build", CLAUDECODE="1", PATH=path)

    def test_without_build_slot_the_build_runs(self) -> None:
        (self.shims / "build-slot").unlink()
        self.assert_swift("no", "build", CLAUDECODE="1")

    def test_no_other_swift(self) -> None:
        shutil.copy(BIN / "executable_swift", self.stubs / "swift")
        only = self.root / "only"
        only.mkdir()
        shutil.move(self.stubs / "swift", only / "swift")
        bash = shutil.which("bash")
        assert bash is not None
        done = subprocess.run(
            [bash, str(only / "swift"), "build"],
            env={"PATH": str(only)},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(done.returncode, 127)
        self.assertIn("no other swift on PATH", done.stderr)


if __name__ == "__main__":
    unittest.main()
