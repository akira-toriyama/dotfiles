"""Tests of dotfiles-live, with the real chezmoi and git in a temporary home.

The command replaces a pull and an apply that people forgot, so two mistakes
matter most: it says that everything is live when something is not, or it
overwrites a file that was edited on the Mac.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_dotfiles-live"
MERGE = "#!/bin/sh\ngrep -v '^key'\necho key 1\n"


class TestDotfilesLive(unittest.TestCase):
    root: Path
    saved: Path
    home: Path
    origin: Path
    author: Path
    checkout: Path
    env: dict[str, str]

    @classmethod
    def setUpClass(cls) -> None:
        # chezmoi records absolute paths, so every test uses the same `root`, and
        # gets it from a copy: git and chezmoi are slow to set it up each time.
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve() / "root"
        cls.saved = cls.root.with_name("saved")
        cls.home = cls.root / "home"
        cls.origin = cls.root / "origin.git"
        cls.author = cls.root / "author"
        cls.checkout = cls.root / "checkout"
        cls.env = {
            "HOME": str(cls.home),
            "PATH": os.environ["PATH"],
            "TMPDIR": str(cls.root),
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        config = cls.home / ".config" / "chezmoi" / "chezmoi.toml"
        config.parent.mkdir(parents=True)
        config.write_text(f'sourceDir = "{cls.checkout}"\n', encoding="utf-8")
        cls.run_ok("git", "init", "-q", "--bare", "-b", "main", str(cls.origin))
        cls.run_ok("git", "clone", "-q", str(cls.origin), str(cls.author))
        cls.merge({".chezmoiroot": "chezmoi\n", "chezmoi/dot_a": "a1\n"})
        cls.run_ok("git", "clone", "-q", str(cls.origin), str(cls.checkout))
        cls.run_ok("chezmoi", "apply")
        cls.root.rename(cls.saved)

    def setUp(self) -> None:
        shutil.copytree(self.saved, self.root, symlinks=True)
        self.addCleanup(shutil.rmtree, self.root)

    @classmethod
    def run_ok(cls, *command: str) -> str:
        done = subprocess.run(
            command, env=cls.env, capture_output=True, text=True, check=False
        )
        if done.returncode != 0:
            raise AssertionError(f"{command}: {done.stderr}")
        return done.stdout.strip()

    def git(self, *args: str) -> str:
        return self.run_ok("git", "-C", str(self.checkout), *args)

    @classmethod
    def commit(cls, repo: Path, files: dict[str, str | None]) -> None:
        for name, text in files.items():
            path = repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if text is None:
                path.unlink()
            else:
                path.write_text(text, encoding="utf-8")
        user = ("-c", "user.name=test", "-c", "user.email=test@example.invalid")
        cls.run_ok("git", "-C", str(repo), "add", "-A")
        cls.run_ok("git", "-C", str(repo), *user, "commit", "-qm", "change")

    @classmethod
    def merge(cls, files: dict[str, str | None]) -> None:
        """Bring files to main on origin. The checkout does not get them."""
        cls.commit(cls.author, files)
        cls.run_ok("git", "-C", str(cls.author), "push", "-q", "origin", "main")

    def live(self, *args: str, code: int) -> tuple[str, str]:
        done = subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        return done.stdout, done.stderr

    def read(self, name: str) -> str:
        return (self.home / name).read_text(encoding="utf-8")

    def write(self, name: str, text: str) -> None:
        (self.home / name).write_text(text, encoding="utf-8")

    # ---- the check ----

    def test_nothing_is_left_when_everything_is_live(self) -> None:
        out, err = self.live(code=0)
        self.assertIn("nothing left", out)
        self.assertEqual(err, "")

    def test_a_missing_apply_is_named_with_the_command(self) -> None:
        self.merge({"chezmoi/dot_a": "a2\n"})
        self.git("pull", "-q")
        out, _ = self.live(code=1)
        self.assertIn("the checkout is 0 commits behind", out)
        self.assertIn("undelivered  ~/.a\n", out)
        self.assertIn("dotfiles-live --apply", out)
        self.assertEqual(self.read(".a"), "a1\n")

    def test_a_checkout_that_is_behind_does_not_hide_the_change(self) -> None:
        self.merge({"chezmoi/dot_a": "a2\n", "chezmoi/dot_b": "b\n"})
        before = self.git("rev-parse", "origin/main")
        out, _ = self.live(code=1)
        self.assertIn("the checkout is 1 commit behind", out)
        self.assertIn("undelivered  ~/.a\n", out)
        self.assertIn("undelivered  ~/.b  (new)\n", out)
        # A `git pull` at the same time fails when one of these two moves.
        self.assertEqual(self.git("rev-parse", "origin/main"), before)
        self.assertFalse((self.checkout / ".git" / "FETCH_HEAD").exists())

    def test_a_pending_script_and_a_removal_are_undelivered(self) -> None:
        self.merge(
            {
                "chezmoi/run_onchange_after_s.sh": "#!/bin/sh\n",
                "chezmoi/dot_a": None,
                "chezmoi/.chezmoiremove": ".a\n",
            }
        )
        out, _ = self.live(code=1)
        self.assertIn("undelivered  ~/s.sh  (script)\n", out)
        self.assertIn("undelivered  ~/.a  (to delete)\n", out)

    def test_a_nix_change_puts_the_switch_before_the_apply(self) -> None:
        self.merge({"chezmoi/dot_a": "a2\n", "home/modules/x.nix": "{ }\n"})
        out, _ = self.live(code=1)
        steps = out[out.index("next:") :].splitlines()[1:]
        self.assertEqual([s.split()[0] for s in steps], ["pull", "switch", "apply"])

    def test_a_change_of_home_alone_needs_no_sudo(self) -> None:
        self.merge({"chezmoi/dot_a": "a2\n", "home/modules/x.nix": "{ }\n"})
        out, _ = self.live(code=1)
        self.assertIn("#home-manager -- switch --flake", out)
        self.assertNotIn("sudo", out)
        self.merge({"system/x.nix": "{ }\n"})
        out, _ = self.live(code=1)
        self.assertIn("sudo /run/current-system/sw/bin/darwin-rebuild switch", out)
        self.assertNotIn("#home-manager", out)

    def test_a_file_that_moves_from_system_to_home_needs_sudo(self) -> None:
        self.merge({"system/x.nix": "{ }\n"})
        self.live("--apply", code=0)
        self.merge({"system/x.nix": None, "home/x.nix": "{ }\n"})
        out, _ = self.live("--apply", code=0)
        self.assertIn("darwin-rebuild switch", out)

    def test_offline_uses_the_last_fetch(self) -> None:
        self.merge({"chezmoi/dot_a": "a2\n"})
        self.git("fetch", "-q")
        self.origin.rename(self.origin.with_name("away.git"))
        out, _ = self.live("--offline", code=1)
        self.assertIn("as last fetched", out)
        self.assertIn("undelivered  ~/.a\n", out)
        out, err = self.live(code=3)
        self.assertEqual(out, "")
        self.assertIn("ls-remote", err)

    def test_offline_and_apply_exclude_each_other(self) -> None:
        self.live("--offline", "--apply", code=2)

    # ---- live edits ----

    def test_apply_stops_at_a_live_edit(self) -> None:
        self.merge(
            {
                "chezmoi/dot_a": "a2\n",
                "chezmoi/dot_b": "b\n",
                "flake.lock": "{}\n",
            }
        )
        self.write(".a", "edited\n")
        out, _ = self.live(code=1)
        self.assertIn("live edit    ~/.a\n", out)
        self.assertNotIn("dotfiles-live --apply", out)
        out, err = self.live("--apply", code=1)
        self.assertIn("live edit    ~/.a\n", out)
        self.assertIn("chezmoi apply --recursive=false ~/.b", out)
        self.assertIn("darwin-rebuild switch", out)
        self.assertIn("Nothing was applied", err)
        self.assertEqual(self.read(".a"), "edited\n")
        self.assertFalse((self.home / ".b").exists())

    def test_the_command_for_the_rest_keeps_the_live_edit(self) -> None:
        # The rest is the directory, which gets another mode. The edit is in it.
        self.merge({"chezmoi/dot_d/b": "b\n"})
        self.live("--apply", code=0)
        self.write(".d/b", "edited\n")
        self.run_ok("chezmoi", "--source", str(self.author), "re-add")
        self.merge({"chezmoi/dot_d/b": None, "chezmoi/private_dot_d/b": "b\n"})
        out, _ = self.live("--apply", code=1)
        self.assertIn("live edit    ~/.d/b\n", out)
        self.run_ok("sh", "-c", out.split("only the rest: ")[1])
        self.assertEqual((self.home / ".d").stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.read(".d/b"), "edited\n")

    def test_a_file_deleted_on_this_mac_is_a_live_edit(self) -> None:
        (self.home / ".a").unlink()
        out, _ = self.live("--apply", code=1)
        self.assertIn("live edit    ~/.a  (deleted on this Mac)\n", out)
        self.assertFalse((self.home / ".a").exists())

    def test_a_file_that_chezmoi_never_wrote_is_a_live_edit(self) -> None:
        # `chezmoi apply` replaces such a file without a question.
        self.write(".b", "mine\n")
        self.merge({"chezmoi/dot_b": "b\n"})
        out, _ = self.live("--apply", code=1)
        self.assertIn("live edit    ~/.b\n", out)
        self.assertEqual(self.read(".b"), "mine\n")

    def test_an_edit_that_waits_in_a_branch_is_a_live_edit(self) -> None:
        # `chezmoi re-add` records the edit as written, so `chezmoi apply` from
        # main would put the old file back without a question.
        self.write(".a", "edited\n")
        self.run_ok("chezmoi", "--source", str(self.author), "re-add")
        self.assertIn("edited", (self.author / "chezmoi" / "dot_a").read_text())
        out, _ = self.live("--apply", code=1)
        self.assertIn("live edit    ~/.a\n", out)
        self.assertEqual(self.read(".a"), "edited\n")

    def test_a_removal_of_unknown_content_is_a_live_edit(self) -> None:
        (self.home / "old").mkdir()
        self.write("old/mine", "mine\n")
        self.merge({"chezmoi/.chezmoiremove": "old\n"})
        out, _ = self.live("--apply", code=1)
        self.assertIn("live edit    ~/old  (to delete)\n", out)
        self.assertEqual(self.read("old/mine"), "mine\n")

    def test_a_directory_that_gets_another_mode_is_not_a_live_edit(self) -> None:
        (self.home / "d").mkdir(mode=0o755)
        self.write("d/mine", "mine\n")
        self.merge({"chezmoi/private_d/b": "b\n"})
        self.live("--apply", code=0)
        self.assertEqual((self.home / "d").stat().st_mode & 0o777, 0o700)

    def test_a_modify_target_keeps_the_edit_and_gets_the_change(self) -> None:
        self.write(".m", "mine\n")
        self.merge({"chezmoi/modify_dot_m": MERGE})
        self.live("--apply", code=0)
        self.assertEqual(self.read(".m"), "mine\nkey 1\n")

    def test_an_edit_made_during_the_apply_is_kept(self) -> None:
        editor = '#!/bin/sh\necho edited >"$HOME/.a"\n'
        self.merge(
            {"chezmoi/dot_a": "a2\n", "chezmoi/run_onchange_before_e.sh": editor}
        )
        out, err = self.live("--apply", code=3)
        self.assertIn("live edit    ~/.a\n", out)
        self.assertIn("`chezmoi apply` failed", err)
        self.assertEqual(self.read(".a"), "edited\n")

    # ---- --apply ----

    def test_apply_pulls_applies_and_reads_again(self) -> None:
        script = '#!/bin/sh\necho ran >"$HOME/ran"\n'
        self.merge(
            {
                "chezmoi/dot_a": "a2\n",
                "chezmoi/dot_d/b": "b\n",
                "chezmoi/run_onchange_after_s.sh": script,
            }
        )
        out, _ = self.live("--apply", code=0)
        for name in ("~/.a", "~/.d/b  (new)", "~/s.sh  (script)"):
            self.assertIn(f"delivered    {name}\n", out)
        self.assertIn("nothing left", out)
        self.assertEqual(self.read(".a"), "a2\n")
        self.assertEqual(self.read(".d/b"), "b\n")
        self.assertEqual(self.read("ran"), "ran\n")
        self.live(code=0)

    def test_an_after_script_runs_after_the_files(self) -> None:
        # `s.sh` sorts before `z`, the file that it reads.
        script = '#!/bin/sh\ncp "$HOME/z" "$HOME/seen"\n'
        self.merge({"chezmoi/z": "z\n", "chezmoi/run_onchange_after_s.sh": script})
        self.live("--apply", code=0)
        self.assertEqual(self.read("seen"), "z\n")

    def test_apply_names_the_switch_that_the_pull_made_due(self) -> None:
        self.merge({"flake.lock": "{}\n"})
        out, _ = self.live("--apply", code=0)
        self.assertIn("darwin-rebuild switch", out)
        self.assertIn("after the switch, run dotfiles-live again", out)

    def test_a_script_that_fails_stays_undelivered(self) -> None:
        self.merge({"chezmoi/run_onchange_after_s.sh": "#!/bin/sh\nexit 1\n"})
        out, err = self.live("--apply", code=3)
        self.assertIn("undelivered  ~/s.sh  (script)\n", out)
        self.assertNotIn("nothing left", out)
        self.assertIn("`chezmoi apply` failed", err)

    def test_apply_refuses_a_checkout_that_is_not_clean_main(self) -> None:
        self.merge({"chezmoi/dot_a": "a2\n"})
        (self.checkout / "chezmoi" / "dot_b").write_text("b\n", encoding="utf-8")
        _, err = self.live("--apply", code=3)
        self.assertIn("uncommitted changes", err)
        self.assertIn("chezmoi/dot_b", err)
        (self.checkout / "chezmoi" / "dot_b").unlink()
        self.git("switch", "-q", "-c", "wo/x")
        _, err = self.live("--apply", code=3)
        self.assertIn("is on wo/x, not on main", err)
        self.assertEqual(self.read(".a"), "a1\n")

    def test_apply_refuses_a_commit_that_is_not_on_origin(self) -> None:
        self.commit(self.checkout, {"chezmoi/dot_a": "local\n"})
        _, err = self.live("--apply", code=3)
        self.assertIn("not on origin/main", err)
        self.assertEqual(self.read(".a"), "a1\n")


if __name__ == "__main__":
    unittest.main()
