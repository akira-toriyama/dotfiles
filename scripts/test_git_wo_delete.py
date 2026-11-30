"""git-wo-delete のテスト。

この command は permission rule で **確認なしに通る唯一の remote ref 削除** なので、
固定するのは「通してよい範囲の外へ出ない」こと: wo/ 以外の名前・tag・origin に無い
名前が 1 つでも混ざれば何も消さない。remote は tmp の bare repo。
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parent.parent
    / "chezmoi"
    / "dot_local"
    / "bin"
    / "executable_git-wo-delete"
)

GIT_ENV = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
}


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, **GIT_ENV},
    ).stdout


class Fixture(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.remote = root / "remote.git"
        self.work = root / "work"
        git(root, "init", "-q", "--bare", "-b", "main", str(self.remote))
        git(root, "init", "-q", "-b", "main", str(self.work))
        git(self.work, "remote", "add", "origin", str(self.remote))
        git(self.work, "commit", "-q", "--allow-empty", "-m", "base")
        self.sha = git(self.work, "rev-parse", "HEAD").strip()
        self.push("refs/heads/main", "refs/heads/wo/a", "refs/heads/wo/b")
        self.push("refs/heads/fix/other", "refs/tags/v1.0.0", "refs/tags/wo/tagged")
        self.before = self.remote_refs()

    def push(self, *refs: str) -> None:
        git(self.work, "push", "-q", "origin", *[f"HEAD:{ref}" for ref in refs])

    def remote_refs(self) -> set[str]:
        return {
            line.split("\t")[1]
            for line in git(self.work, "ls-remote", "origin").splitlines()
        }

    def run_tool(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPT), *args],
            cwd=self.work,
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, **GIT_ENV},
        )

    def assert_nothing_deleted(self) -> None:
        self.assertEqual(self.remote_refs(), self.before)


class Deletes(Fixture):
    def test_one_branch_and_prints_the_way_back(self) -> None:
        p = self.run_tool("wo/a")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout, f"{self.sha} wo/a\n")
        self.assertEqual(self.remote_refs(), self.before - {"refs/heads/wo/a"})

    def test_several_branches_in_one_call(self) -> None:
        p = self.run_tool("wo/a", "wo/b")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout, f"{self.sha} wo/a\n{self.sha} wo/b\n")
        self.assertEqual(
            self.remote_refs(), self.before - {"refs/heads/wo/a", "refs/heads/wo/b"}
        )

    def test_dry_run_deletes_nothing(self) -> None:
        p = self.run_tool("--dry-run", "wo/a")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout, f"would delete {self.sha} wo/a\n")
        self.assert_nothing_deleted()


class StaysInsideThePrefix(Fixture):
    def test_a_name_outside_the_prefix_is_a_usage_error(self) -> None:
        names = [
            "fix/other",
            "main",
            "v1.0.0",
            "refs/heads/wo/a",
            "refs/tags/v1.0.0",
            "wo/",
            "wo",
            "wo/a b",
            "wo/..",
            "wo/a..b",
            "wo/a.lock",
            ":wo/a",
            "+wo/a",
            "wo/*",
        ]
        for name in names:
            with self.subTest(name=name):
                p = self.run_tool(name)
                self.assertEqual(p.returncode, 2, p.stdout)
                self.assertIn("nothing deleted", p.stderr)
                self.assertEqual(p.stdout, "")
                self.assert_nothing_deleted()

    def test_one_bad_name_refuses_the_good_ones_too(self) -> None:
        """The call that deleted a tag under the first design of the permission
        rules: a `wo/` ref followed by a tag (measured 2026-11-30)."""
        for bad in ("v1.0.0", "fix/other"):
            with self.subTest(bad=bad):
                p = self.run_tool("wo/a", bad)
                self.assertEqual(p.returncode, 2, p.stdout)
                self.assert_nothing_deleted()

    def test_a_tag_under_the_prefix_is_out_of_reach(self) -> None:
        """`git push origin --delete wo/tagged` would delete this tag. Here the
        name is looked up under refs/heads only."""
        p = self.run_tool("wo/tagged")
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("not on origin: wo/tagged", p.stderr)
        self.assert_nothing_deleted()

    def test_a_name_missing_on_origin_refuses_the_whole_call(self) -> None:
        p = self.run_tool("wo/a", "wo/gone")
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("not on origin: wo/gone", p.stderr)
        self.assert_nothing_deleted()


class Usage(Fixture):
    def test_no_name_is_a_usage_error(self) -> None:
        for args in ([], ["--dry-run"]):
            with self.subTest(args=args):
                p = self.run_tool(*args)
                self.assertEqual(p.returncode, 2)
                self.assertIn("usage:", p.stderr)
                self.assertEqual(p.stdout, "")

    def test_an_unknown_option_is_refused_wherever_it_stands(self) -> None:
        """No flag may widen the remote or the ref namespace: the allow rule
        covers every argument."""
        for args in (
            ["--force", "wo/a"],
            ["wo/a", "--remote=upstream"],
            ["-d", "wo/a"],
        ):
            with self.subTest(args=args):
                p = self.run_tool(*args)
                self.assertEqual(p.returncode, 2)
                self.assertIn("unknown option", p.stderr)
                self.assert_nothing_deleted()

    def test_help_goes_to_stdout(self) -> None:
        p = self.run_tool("wo/a", "--help")
        self.assertEqual(p.returncode, 0)
        self.assertIn("usage: git-wo-delete", p.stdout)
        self.assert_nothing_deleted()

    def test_outside_a_repository_it_fails_without_a_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as empty:
            p = subprocess.run(
                ["bash", str(SCRIPT), "wo/a"],
                cwd=empty,
                capture_output=True,
                text=True,
                check=False,
                env={**os.environ, **GIT_ENV, "GIT_CEILING_DIRECTORIES": empty},
            )
        self.assertEqual(p.returncode, 1)
        self.assertIn("cannot read origin", p.stderr)


if __name__ == "__main__":
    unittest.main()
