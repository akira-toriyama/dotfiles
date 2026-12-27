"""Fixture tests for claude-session-env (SessionStart hook).

What is pinned, each by running a shell call the way Claude Code does, with the
contents of $CLAUDE_ENV_FILE in front of the command:
  1. a session with a scratchpad: $TMPDIR is the scratchpad, inside the Bash
     sandbox and outside it, also when the hook has run twice (a resumed session)
  2. in the sandbox, GOCACHE is one directory in the $TMPDIR that the sessions
     share, and a value that is already set stays; outside it stays unset
  3. a session with no scratchpad (headless), one whose scratchpad is not
     there, broken stdin and no jq: $TMPDIR stays as it is
  4. what another hook wrote to the file stays
  5. no $CLAUDE_ENV_FILE: no output, exit 0
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-session-env"
SHARED = "/shared-tmp"


class Hook(unittest.TestCase):
    def setUp(self) -> None:
        jq = shutil.which("jq")
        if jq is None:  # pragma: no cover - the devShell supplies it
            raise unittest.SkipTest("jq not on PATH")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = os.pathsep.join([str(Path(jq).parent), "/usr/bin", "/bin"])
        self.env_file = self.root / "sessionstart-hook-1.sh"
        # A blank, so an unquoted path would break the export.
        self.scratchpad = self.root / "s 1" / "scratchpad"
        self.scratchpad.mkdir(parents=True)

    def run_hook(self, stdin: str | None = None, *, path: str | None = None) -> None:
        if stdin is None:
            stdin = json.dumps(
                {"source": "startup", "scratchpad_dir": str(self.scratchpad)}
            )
        env = {"PATH": path or self.path, "CLAUDE_ENV_FILE": str(self.env_file)}
        self.assert_silent(stdin, env)

    def assert_silent(self, stdin: str, env: dict[str, str]) -> None:
        bash = shutil.which("bash") or "/bin/bash"
        p = subprocess.run(
            [bash, str(SCRIPT)],
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
            env=env,
        )
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))

    def call(self, *, sandbox: bool, **extra: str) -> dict[str, str]:
        """The environment that a Bash call of the session sees."""
        env = {"PATH": self.path, "TMPDIR": SHARED, **extra}
        if sandbox:
            env["SANDBOX_RUNTIME"] = "1"
        p = subprocess.run(
            ["/bin/sh", "-euc", self.env_file.read_text() + "\nenv"],
            capture_output=True,
            text=True,
            check=True,
            timeout=20,
            env=env,
        )
        return dict(x.split("=", 1) for x in p.stdout.splitlines() if "=" in x)

    def test_the_tmpdir_is_the_scratchpad_on_both_sides_of_the_sandbox(self) -> None:
        self.run_hook()
        for sandbox in (True, False):
            with self.subTest(sandbox=sandbox):
                self.assertEqual(
                    self.call(sandbox=sandbox)["TMPDIR"], str(self.scratchpad)
                )

    def test_the_go_cache_is_shared_in_the_sandbox_and_default_outside(self) -> None:
        self.run_hook()
        self.assertEqual(self.call(sandbox=True)["GOCACHE"], f"{SHARED}/gocache")
        self.assertNotIn("GOCACHE", self.call(sandbox=False))
        self.assertEqual(self.call(sandbox=True, GOCACHE="/own")["GOCACHE"], "/own")

    def test_a_second_run_changes_nothing(self) -> None:
        self.run_hook()
        once = self.call(sandbox=True)
        self.run_hook()
        self.assertEqual(self.call(sandbox=True), once)

    def test_without_a_usable_scratchpad_the_tmpdir_stays(self) -> None:
        gone = json.dumps({"scratchpad_dir": str(self.root / "gone")})
        for stdin in ('{"source": "startup"}', '{"scratchpad_dir": null}', gone, "{"):
            with self.subTest(stdin=stdin):
                self.env_file.unlink(missing_ok=True)
                self.run_hook(stdin)
                got = self.call(sandbox=True)
                self.assertEqual(
                    (got["TMPDIR"], got["GOCACHE"]), (SHARED, f"{SHARED}/gocache")
                )

    def test_without_jq_the_tmpdir_stays(self) -> None:
        empty = self.root / "bin"
        empty.mkdir()
        self.run_hook(path=str(empty))
        self.assertEqual(self.call(sandbox=True)["TMPDIR"], SHARED)

    def test_what_another_hook_wrote_stays(self) -> None:
        self.env_file.write_text("export NODE_ENV=production\n")
        self.run_hook()
        self.assertEqual(self.call(sandbox=False)["NODE_ENV"], "production")

    def test_without_an_env_file_it_does_nothing(self) -> None:
        self.assert_silent("{}", {"PATH": self.path})


if __name__ == "__main__":
    unittest.main()
