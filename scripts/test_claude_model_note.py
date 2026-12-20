"""Fixture tests for claude-model-note (SessionStart hook).

What is pinned:
  1. the trigger: a new session (source "startup") whose input names a Fable
     model gets one line; another model, or an input with no model, gets none
  2. the wording: the line names the default model of
     ~/.claude/settings.json, and says that new sessions start on Fable when
     that default is Fable too
  3. what does not count: a resumed, cleared or compacted session, and a
     subagent's input (agent_id)
  4. fail-open: no jq, empty or invalid stdin → no output, exit 0; a settings
     file that is missing or unparseable leaves the default out of the line;
     no HOME in the environment is not an error

PATH holds jq and the system directories only. HOME is a temporary directory,
so the settings file is the fixture's.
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
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-model-note"

EVERY_SESSION = (
    "This session runs on Fable, and new sessions default to it: the default model "
    'in ~/.claude/settings.json is "{default}". To change the default, run '
    "/model <name>. To switch one session only, press s on a model's row in "
    "/model."
)
THIS_SESSION = (
    "This session runs on Fable. The default model in ~/.claude/settings.json "
    'is "{default}".'
)
NO_DEFAULT = "This session runs on Fable."
ABSENT: Any = object()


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
        (self.home / ".claude").mkdir(parents=True)
        self.settings = self.home / ".claude" / "settings.json"
        self.path = os.pathsep.join([str(self.bindir), "/usr/bin", "/bin"])

    def save(self, settings: dict[str, Any] | str) -> None:
        self.settings.write_text(
            settings if isinstance(settings, str) else json.dumps(settings),
            encoding="utf-8",
        )

    def payload(self, model: Any = "claude-fable-5-2", **extra: Any) -> str:
        fields: dict[str, Any] = {
            "session_id": "s-1",
            "cwd": str(self.home),
            "hook_event_name": "SessionStart",
            "source": "startup",
            **extra,
        }
        if model is not ABSENT:
            fields["model"] = model
        return json.dumps(fields)

    def run_hook(
        self, stdin: str | None = None, *, path: str | None = None, home: bool = True
    ) -> subprocess.CompletedProcess[str]:
        env = {"PATH": path or self.path}
        if home:
            env["HOME"] = str(self.home)
        return subprocess.run(
            ["/bin/bash", str(SCRIPT)],
            input=self.payload() if stdin is None else stdin,
            capture_output=True,
            encoding="utf-8",
            check=False,
            env=env,
        )

    def assertSays(self, p: subprocess.CompletedProcess[str], line: str) -> None:
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout), {"systemMessage": line})

    def assertSilent(self, p: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))


class Trigger(Hook):
    def test_a_new_session_on_fable_gets_one_line(self) -> None:
        self.save({"model": "opus[1m]"})
        p = self.run_hook()
        self.assertSays(p, THIS_SESSION.format(default="opus[1m]"))
        self.assertEqual(p.stdout.count("\n"), 1)

    def test_every_spelling_of_a_fable_model_counts(self) -> None:
        self.save({"model": "opus[1m]"})
        for model in ("fable", "fable[1m]", "claude-fable-5-2", "Claude-Fable-6"):
            with self.subTest(model=model):
                self.assertSays(
                    self.run_hook(self.payload(model)),
                    THIS_SESSION.format(default="opus[1m]"),
                )

    def test_another_model_is_silent_whatever_the_default_is(self) -> None:
        self.save({"model": "fable"})
        for model in ("claude-opus-5-5", "opus[1m]", "claude-sonnet-5-5"):
            with self.subTest(model=model):
                self.assertSilent(self.run_hook(self.payload(model)))

    def test_an_input_with_no_model_is_silent(self) -> None:
        """A headless session's input has no model field."""
        self.save({"model": "fable"})
        for model in (ABSENT, None, 7):
            with self.subTest(model=model):
                self.assertSilent(self.run_hook(self.payload(model)))


class Wording(Hook):
    def test_a_fable_default_says_every_new_session_starts_on_fable(self) -> None:
        for default in ("fable", "Fable", "claude-fable-5-2"):
            with self.subTest(default=default):
                self.save({"model": default})
                self.assertSays(self.run_hook(), EVERY_SESSION.format(default=default))

    def test_another_default_is_named(self) -> None:
        self.save({"model": "sonnet", "effortLevel": "xhigh"})
        self.assertSays(self.run_hook(), THIS_SESSION.format(default="sonnet"))

    def test_a_default_with_a_quote_stays_one_json_string(self) -> None:
        self.save({"model": 'o"pus'})
        self.assertSays(self.run_hook(), THIS_SESSION.format(default='o"pus'))


class DoesNotCount(Hook):
    def test_only_a_new_session_counts(self) -> None:
        self.save({"model": "fable"})
        for source in ("resume", "clear", "compact", "fork", "", None):
            with self.subTest(source=source):
                self.assertSilent(self.run_hook(self.payload(source=source)))

    def test_a_subagent_is_silent(self) -> None:
        self.save({"model": "fable"})
        self.assertSilent(self.run_hook(self.payload(agent_id="a-1")))


class FailOpen(Hook):
    def test_no_jq_is_silent(self) -> None:
        self.save({"model": "fable"})
        empty = self.home / "nobin"
        empty.mkdir()
        self.assertSilent(self.run_hook(path=str(empty)))

    def test_empty_or_invalid_stdin_is_silent(self) -> None:
        self.save({"model": "fable"})
        for stdin in ("", "not json", '{"model": "fab', "[]", "3", "{}"):
            with self.subTest(stdin=stdin):
                self.assertSilent(self.run_hook(stdin))

    def test_no_home_in_the_environment_still_prints_a_line(self) -> None:
        """bash may give HOME a value of its own, so the default that the line
        names is not pinned here: only that the hook neither fails nor writes
        to stderr."""
        self.save({"model": "opus[1m]"})
        p = self.run_hook(home=False)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        line = json.loads(p.stdout)["systemMessage"]
        self.assertTrue(line.startswith(NO_DEFAULT[:-1]), line)

    def test_a_default_that_cannot_be_read_is_left_out(self) -> None:
        self.assertSays(self.run_hook(), NO_DEFAULT)
        for settings in ("not json", "{}", '{"model": 3}', "[]"):
            with self.subTest(settings=settings):
                self.save(settings)
                self.assertSays(self.run_hook(), NO_DEFAULT)


if __name__ == "__main__":
    unittest.main()
