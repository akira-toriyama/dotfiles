"""Fixture tests for claude-prose-lint (PostToolUse hook).

What is pinned:
  1. the verdict, with the real Vale and textlint of the devShell and this
     repo's own configuration: English and Japanese, each with and without a
     finding, and the exact text that Claude gets
  2. the scope: which files each tool reads, a worktree under .claude/, the
     `files` input of the textlint caller, a symlinked directory, and what is
     left alone (no configuration, another owner's repo, an ignored file,
     another tool, another extension)
  3. a tool that ran and could not check the file is reported
  4. fail-open: a tool that is not on PATH, no jq, invalid stdin -> no output,
     exit 0

The configuration is copied from this repo, so a fleet-sync change that the
tools here cannot read fails these tests.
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
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-prose-lint"
TOOLS = ("jq", "git", "yq", "vale", "textlint")

GOOD_EN = "The repo has a config.\n"
BAD_EN = "Zqax is wrong.\n\nIt is is here, and Zqax again.\n"
GOOD_JA = "# 見本\n\nこの設定を読む。\n"
BAD_JA = "# 見本\n\n来週、見れるようにする。\n"

SPELLING = (
    "'Zqax' is not a known word. Fix the typo, put code in backticks, or add the "
    "word to .github/vale/config/vocabularies/Repo/accept.txt."
)
RA = "- 3 行目 [ja-technical-writing/no-dropping-the-ra] ら抜き言葉を使用しています。"


def head(file: str, count: int) -> str:
    return (
        f"{file} に、CI を赤にする指摘が {count} 件あります。"
        "push する前に直してください。"
    )


class Hook(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.bindir = self.tmp / "bin"
        self.bindir.mkdir()
        for tool in TOOLS:
            found = shutil.which(tool)
            if found is None:
                raise unittest.SkipTest(f"{tool} not on PATH (use the lint devShell)")
            (self.bindir / tool).symlink_to(found)
        self.repo = self.make_repo(self.tmp / "repo")

    def make_repo(
        self, root: Path, origin: str = "git@github.com:akira-toriyama/x.git"
    ) -> Path:
        root.mkdir(parents=True)
        self.git(root, "init", "-q")
        self.git(root, "remote", "add", "origin", origin)
        shutil.copy(ROOT / ".vale.ini", root)
        shutil.copytree(ROOT / ".github" / "vale", root / ".github" / "vale")
        shutil.copy(ROOT / ".github" / "textlint.yml", root / ".github")
        return root

    def git(self, root: Path, *args: str) -> None:
        subprocess.run(["git", "-C", str(root), *args], check=True, env=self.env())

    def env(self) -> dict[str, str]:
        return {
            "PATH": os.pathsep.join([str(self.bindir), "/usr/bin", "/bin"]),
            "HOME": str(self.tmp),
        }

    def write(self, rel: str, text: str, *, root: Path | None = None) -> Path:
        path = (root or self.repo) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_hook(
        self,
        file: Path | str,
        *,
        tool: str = "Write",
        stdin: str | None = None,
        path: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        payload = {"tool_name": tool, "tool_input": {"file_path": str(file)}}
        return subprocess.run(
            ["/bin/bash", str(SCRIPT)],
            input=json.dumps(payload) if stdin is None else stdin,
            capture_output=True,
            encoding="utf-8",
            check=False,
            env=self.env() | ({"PATH": path} if path else {}),
        )

    def assertSilent(self, p: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))

    def assertReason(self, p: subprocess.CompletedProcess[str], *lines: str) -> None:
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        want: dict[str, Any] = {"decision": "block", "reason": "\n".join(lines)}
        self.assertEqual(json.loads(p.stdout), want)


class Verdict(Hook):
    def test_english(self) -> None:
        self.assertSilent(self.run_hook(self.write("docs/good.md", GOOD_EN)))
        self.assertReason(
            self.run_hook(self.write("docs/bad.md", BAD_EN), tool="Edit"),
            head("docs/bad.md", 3),
            f"- 1, 3 行目 [Fleet.Spelling] {SPELLING}",
            "- 3 行目 [Vale.Repetition] 'is' is repeated!",
        )

    def test_japanese(self) -> None:
        self.assertSilent(self.run_hook(self.write("CLAUDE.md", GOOD_JA)))
        self.assertReason(
            self.run_hook(self.write("CLAUDE.md", BAD_JA)),
            head("CLAUDE.md", 1),
            RA,
        )

    def test_only_the_first_twenty_kinds_are_listed(self) -> None:
        words = [f"zq{chr(97 + i)}x" for i in range(23)]
        text = "\n\n".join(f"A {w} here." for w in words) + "\n"
        p = self.run_hook(self.write("docs/many.md", text))
        lines = json.loads(p.stdout)["reason"].split("\n")
        self.assertEqual(lines[0], head("docs/many.md", 23))
        self.assertEqual(len(lines), 22)
        self.assertEqual(lines[-1], "- ほかに 3 種類")

    def test_a_file_that_vale_cannot_read_is_reported(self) -> None:
        text = "---\ndescription: `x` y\n---\n\nText.\n"
        self.assertReason(
            self.run_hook(self.write("docs/front.md", text)),
            "docs/front.md を検査できませんでした。"
            "原因がこのファイルにあれば、直してください。",
            "Vale: yaml: found character that cannot start any token",
        )

    def test_a_textlint_config_that_does_not_load_is_reported(self) -> None:
        self.write(".github/textlint.yml", "rules:\n  no-such-rule: true\n")
        p = self.run_hook(self.write("CLAUDE.md", GOOD_JA))
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertIn("\ntextlint: ", json.loads(p.stdout)["reason"])


class Scope(Hook):
    def test_each_tool_reads_its_own_files(self) -> None:
        """An English error in a document for Claude is not Vale's, and a
        Japanese one in docs/ is not textlint's."""
        self.assertSilent(self.run_hook(self.write("CLAUDE.md", BAD_EN)))
        self.assertSilent(self.run_hook(self.write("docs/ja.md", BAD_JA)))

    def test_a_worktree_under_dot_claude_is_a_repo_of_its_own(self) -> None:
        tree = self.make_repo(self.repo / ".claude" / "worktrees" / "w")
        p = self.run_hook(self.write("docs/bad.md", "Zqax is wrong.\n", root=tree))
        self.assertReason(
            p, head("docs/bad.md", 1), f"- 1 行目 [Fleet.Spelling] {SPELLING}"
        )
        self.assertSilent(self.run_hook(self.write("docs/ja.md", BAD_JA, root=tree)))

    def test_the_callers_files_input_widens_textlint(self) -> None:
        """claude-memory passes '*.md', and its memory directory is reached
        through a symlink."""
        self.write(
            ".github/workflows/textlint.yml",
            "jobs:\n  textlint:\n    uses: x\n    with:\n      files: '*.md'\n",
        )
        path = self.write("projects/a/memo.md", BAD_JA)
        link = self.tmp / "memory"
        link.symlink_to(path.parent)
        self.assertReason(
            self.run_hook(link / "memo.md"), head("projects/a/memo.md", 1), RA
        )

    def test_a_repo_without_the_configuration_is_left_alone(self) -> None:
        shutil.rmtree(self.repo / ".github")
        (self.repo / ".vale.ini").unlink()
        for rel, text in (("docs/bad.md", BAD_EN), ("CLAUDE.md", BAD_JA)):
            with self.subTest(rel=rel):
                self.assertSilent(self.run_hook(self.write(rel, text)))

    def test_another_owners_repo_is_left_alone(self) -> None:
        other = self.make_repo(self.tmp / "other", "https://github.com/someone/x.git")
        self.assertSilent(self.run_hook(self.write("a.md", BAD_EN, root=other)))

    def test_an_ignored_file_is_left_alone(self) -> None:
        self.write(".gitignore", "scratch/\n")
        self.assertSilent(self.run_hook(self.write("scratch/a.md", BAD_EN)))

    def test_other_calls_are_left_alone(self) -> None:
        bad = self.write("docs/bad.md", BAD_EN)
        outside = self.tmp / "outside.md"
        outside.write_text(BAD_EN)
        self.assertSilent(self.run_hook(bad, tool="Read"))
        self.assertSilent(self.run_hook(self.write("docs/bad.txt", BAD_EN)))
        self.assertSilent(self.run_hook(self.repo / "docs" / "gone.md"))
        self.assertSilent(self.run_hook(outside))


class FailOpen(Hook):
    def test_a_missing_linter_is_skipped_without_a_word(self) -> None:
        for tool, rel, text in (
            ("vale", "docs/bad.md", BAD_EN),
            ("textlint", "CLAUDE.md", BAD_JA),
        ):
            with self.subTest(tool=tool):
                (self.bindir / tool).unlink()
                self.assertSilent(self.run_hook(self.write(rel, text)))

    def test_no_yq_falls_back_to_the_documents_for_claude(self) -> None:
        (self.bindir / "yq").unlink()
        p = self.run_hook(self.write("CLAUDE.md", BAD_JA))
        self.assertReason(p, head("CLAUDE.md", 1), RA)

    def test_no_jq_is_silent(self) -> None:
        """PATH is an empty directory: macOS ships a jq in /usr/bin."""
        empty = self.tmp / "empty"
        empty.mkdir()
        bad = self.write("docs/bad.md", BAD_EN)
        self.assertSilent(self.run_hook(bad, path=str(empty)))

    def test_unparseable_stdin_is_silent(self) -> None:
        for stdin in ("", "not json", "[]", "3", "{}", '{"tool_name": "Write"}'):
            with self.subTest(stdin=stdin):
                self.assertSilent(self.run_hook("", stdin=stdin))


if __name__ == "__main__":
    unittest.main()
