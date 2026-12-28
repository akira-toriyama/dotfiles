"""Verdicts of claude-private-name-guard.

The line they hold:

  denied : a push to a public repo of akira-toriyama that adds the name of a
           private one, in a line, a path or a commit message: through any
           spelling of the push, in a commit that a later one undoes, and, when
           the call commits first, in a file that is not committed or in the text
           of the call
  allowed: a push that adds no such name, a name that the published default
           branch holds, a private repo or another owner's as the target, a push
           that publishes no commit, a call that rewrites the name away, the
           board's name, a mention, the marker, another tool, broken stdin

The names here are invented. The real ones must not stand in this public repo.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-private-name-guard"

# `drift` is the private repo whose name is an ordinary word.
REPOS = "PUBLIC\tmoss\nPRIVATE\tFern-Ledger\nPRIVATE\tdrift\nPRIVATE\tprojects\n"
NAME = "Fern-Ledger"

# Like the real one, a Go program, it ignores SIGALRM.
FAKE_GH = """#!/bin/sh
echo "$*" >>"$HOME/gh-calls"
[ ! -f "$HOME/gh-hangs" ] || { trap '' ALRM; exec sleep 60; }
[ -f "$HOME/gh-list" ] || exit 1
cat "$HOME/gh-list"
"""


class PrivateNameGuardTest(unittest.TestCase):
    base: tempfile.TemporaryDirectory[str]
    env: dict[str, str]
    template: Path

    @classmethod
    def setUpClass(cls) -> None:
        tools = {name: shutil.which(name) for name in ("bash", "jq", "git", "timeout")}
        missing = [name for name, path in tools.items() if path is None]
        if missing:  # pragma: no cover - the devShell has them
            raise unittest.SkipTest(f"not on PATH: {', '.join(missing)}")
        cls.base = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.base.cleanup)
        # A bin of links: the directory of a real tool can hold the real gh.
        bin_dir = Path(cls.base.name) / "bin"
        bin_dir.mkdir()
        for name, path in tools.items():
            (bin_dir / name).symlink_to(str(path))
        (bin_dir / "gh").write_text(FAKE_GH)
        (bin_dir / "gh").chmod(0o755)
        cls.env = {
            "PATH": os.pathsep.join([str(bin_dir), "/usr/bin", "/bin"]),
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_SYSTEM": "/dev/null",
            **{
                f"GIT_{who}_{key}": value
                for who in ("AUTHOR", "COMMITTER")
                for key, value in (("NAME", "t"), ("EMAIL", "t@example.invalid"))
            },
        }
        # A clone on the branch wo/x, whose published main holds one README.
        cls.template = Path(cls.base.name) / "template"
        cls.template.mkdir()
        (cls.template / "README.md").write_text("# Moss\nMind the Drift.\n")
        for args in (
            "init -q -b main",
            "remote add origin git@github.com:akira-toriyama/moss",
            "add README.md",
            "commit -q -m start",
            "update-ref refs/remotes/origin/main HEAD",
            "switch -q -c wo/x",
        ):
            cls.git_in(cls.template, *args.split())

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(dir=self.base.name)
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        (self.home / "gh-list").write_text(REPOS)
        self.cache = self.home / ".cache" / "claude-private-name-guard" / "repos"
        self.cache.parent.mkdir(parents=True)
        self.cache.write_text(REPOS)
        self.repo = self.make_repo("moss")

    # --- helpers ---

    @classmethod
    def git_in(cls, repo: Path, *args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(repo), *args],
            env=cls.env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    def git(self, *args: str) -> str:
        return self.git_in(self.repo, *args)

    def make_repo(self, name: str, *, owner: str = "akira-toriyama") -> Path:
        repo = self.home / name
        shutil.copytree(self.template, repo)
        url = f"git@github.com:{owner}/{name}"
        self.git_in(repo, "remote", "set-url", "origin", url)
        return repo

    def commit(
        self, file: str, text: str, message: str, *, repo: Path | None = None
    ) -> str:
        repo = repo or self.repo
        path = repo / file
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
        self.git_in(repo, "add", "-A")
        self.git_in(repo, "commit", "-q", "-m", message)
        return self.git_in(repo, "rev-parse", "--short", "HEAD")

    def run_guard(self, stdin: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPT)],
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
            env={**self.env, "HOME": str(self.home)},
        )

    def call(
        self, command: str, *, cwd: Path | None = None
    ) -> subprocess.CompletedProcess[str]:
        payload = {
            "tool_name": "Bash",
            "cwd": str(cwd or self.repo),
            "tool_input": {"command": command},
        }
        return self.run_guard(json.dumps(payload))

    def fake_timeout(self, body: str) -> None:
        """Put a `timeout` in front of the real one, whose path is in $real."""
        real = Path(self.base.name) / "bin" / "timeout"
        fake = self.home / "bin" / "timeout"
        fake.parent.mkdir(exist_ok=True)
        fake.write_text(f"#!/bin/sh\nreal={real}\n{body}\n")
        fake.chmod(0o755)
        path = os.pathsep.join([str(fake.parent), self.env["PATH"]])
        patch = unittest.mock.patch.dict(self.env, PATH=path)
        patch.start()
        self.addCleanup(patch.stop)

    def places(self, command: str, *, cwd: Path | None = None) -> list[str]:
        """Where the refusal says that the names stand."""
        p = self.call(command, cwd=cwd)
        self.assertEqual((p.returncode, p.stdout), (2, ""), f"{command}\n{p.stderr}")
        lines = p.stderr.splitlines()
        return [line.removeprefix("  - ") for line in lines if line.startswith("  - ")]

    def assert_allowed(self, command: str, *, cwd: Path | None = None) -> None:
        p = self.call(command, cwd=cwd)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""), command)

    # --- denied ---

    def test_deny_a_commit_that_adds_the_name_and_say_where(self) -> None:
        sha = self.commit("docs/a.md", f"one\nsee {NAME}'s own\n", "docs")
        p = self.call("git push -u origin wo/x")
        self.assertEqual(p.returncode, 2)
        self.assertIn(f"`{NAME}` を、public の repo `moss` に", p.stderr)
        self.assertIn(f"  - docs/a.md:2（commit {sha}）\n", p.stderr)
        self.assertIn("どの部分も実行されていません", p.stderr)
        self.assertIn("CLAUDE_ALLOW_PRIVATE_NAME=1", p.stderr)

    def test_deny_every_spelling_of_the_push(self) -> None:
        self.commit("a.md", f"{NAME}\n", "docs")
        other = self.home / "elsewhere"
        other.mkdir()
        repo = self.repo
        for command in (
            f"cd {repo} && git push",
            f"cd {repo} && git push -q -u origin wo/x 2>&1 | tail -3",
            f"git -C {repo} push origin HEAD:refs/heads/wo/x",
            f"git -C {repo} push --force-with-lease origin +wo/x",
            f'S="{self.home}"; cd "$S/moss" && git push origin wo/x',
            "git -C ~/moss push origin wo/x wo/y",
            f"(cd {repo}; timeout 60 git push -q origin wo/x)",
            f"for r in none moss; do git -C {self.home}/$r push origin wo/x; done",
            f'cd {repo}; echo "$(git push origin wo/x 2>&1)"',
            f"cd {repo}\nif git push; then echo 'a; b'; fi",
            f'git -C {repo} push git@github.com:akira-toriyama/moss.git "$b"',
        ):
            with self.subTest(command):
                self.assertEqual(len(self.places(command, cwd=other)), 1)

    def test_deny_every_spelling_of_the_name(self) -> None:
        for text in (
            NAME.upper(),
            f"https://github.com/akira-toriyama/{NAME}.git",
            f"`{NAME}`#12",
            f"/w/{NAME}/x",
            f"private の{NAME}の設定",
        ):
            with self.subTest(text):
                self.commit("a.md", f"{text}\n", "docs")
                self.assertEqual(len(self.places("git push")), 1)
                self.git("reset", "-q", "--hard", "origin/main")

    def test_deny_the_name_in_a_message_and_in_a_path(self) -> None:
        sha = self.commit("a.md", "text\n", f"docs\n\nAs {NAME} does.")
        self.assertEqual(self.places("git push"), [f"commit {sha} のメッセージ"])
        self.git("reset", "-q", "--hard", "origin/main")
        # Git prints no `+++` line for an empty file or a binary one.
        for file, text in (("a b.md", "text\n"), (".gitkeep", ""), ("a.png", "\0")):
            with self.subTest(file):
                sha = self.commit(f"{NAME}/{file}", text, "docs")
                place = f"{NAME}/{file} のパス"
                self.assertEqual(self.places("git push"), [f"{place}（commit {sha}）"])
                self.git("reset", "-q", "--soft", "origin/main")
                self.git("reset", "-q")
                self.assertEqual(
                    self.places("git add -A && git commit -qm x && git push"),
                    [f"{place}（まだ commit していない）"],
                )
                shutil.rmtree(self.repo / NAME)

    def test_deny_a_name_that_a_later_commit_takes_out(self) -> None:
        sha = self.commit("a.md", f"{NAME}\n", "docs")
        self.commit("a.md", "a private repo\n", "say it by its nature")
        self.assertEqual(self.places("git push"), [f"a.md:1（commit {sha}）"])

    def test_deny_a_line_that_looks_like_a_diff_header(self) -> None:
        sha = self.commit("a.md", f"++ b/{NAME}\n@@ -1 +1 @@\n{NAME}\n", "docs")
        self.assertEqual(
            self.places("git push"),
            [f"a.md:1（commit {sha}）", f"a.md:3（commit {sha}）"],
        )

    def test_deny_the_first_push_of_a_repo(self) -> None:
        self.commit("a.md", f"{NAME}\n", "docs")
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        # Nothing is published yet, so the word in the README counts too.
        push = "git push -u origin wo/x"
        self.assertEqual(len(self.places(push)), 2)
        self.assertEqual(len(self.places(f"git commit --amend --no-edit; {push}")), 2)

    def test_the_reason_stops_at_eight_places(self) -> None:
        self.commit("a.md", f"{NAME}\n" * 11, "docs")
        places = self.places("git push")
        self.assertEqual((len(places), places[-1]), (9, "ほか 3 か所"))

    # --- denied: the call commits before it pushes ---

    def test_deny_what_the_call_is_about_to_commit(self) -> None:
        push = "git add -A && git commit -qm docs && git push -u origin wo/x"
        (self.repo / "README.md").write_text(f"# Moss\n{NAME}\n")
        self.assertEqual(self.places(push), ["README.md:2（まだ commit していない）"])
        self.git("restore", "README.md")
        (self.repo / "new file.md").write_text(f"one\n{NAME}\n")
        self.assertEqual(self.places(push), ["new file.md:2（まだ commit していない）"])
        self.assertIn("push だけを別の呼び出しに", self.call(push).stderr)

    def test_deny_the_text_that_the_call_writes_and_commits(self) -> None:
        # The form of the call that wrote two of the names of .github#381.
        self.assertEqual(
            self.places(
                "python3 - <<'P'\nopen('a.yml', 'w').write('''\n"
                f"# {NAME} has its own file there.\n''')\nP\n"
                "git add -A && git commit -qm x && git push -u origin wo/x"
            ),
            ["このコマンドの 3 行目"],
        )

    def test_a_rewrite_is_judged_by_the_files_it_leaves(self) -> None:
        amend = "git commit -qa --amend --no-edit && git push --force-with-lease"
        self.commit("a.md", f"{NAME}\n", "docs")
        self.assertEqual(self.places(amend), ["a.md:1（まだ commit していない）"])
        (self.repo / "a.md").write_text("a private repo\n")
        self.assert_allowed(amend)
        self.assertEqual(len(self.places("git push")), 1)

    def test_a_call_that_keeps_the_commits_is_judged_by_them(self) -> None:
        sha = self.commit("a.md", "text\n", f"docs, as {NAME} does")
        for command in (
            "git merge --no-edit origin/main",
            "git pull --rebase origin main",
            "git fetch -q && git rebase -q origin/main",
            "git revert --no-edit HEAD",
            "git commit -qamfix",
        ):
            with self.subTest(command):
                places = self.places(f"{command} && git push")
                self.assertIn(f"commit {sha} のメッセージ", places)
        for command in (
            "git reset -q --hard origin/main",
            "git rebase -qi origin/main",
            "git rebase --autosquash origin/main",
            "git rebase --onto origin/main wo/x~1",
        ):
            with self.subTest(command):
                self.assert_allowed(f"{command} && git push")

    # --- allowed ---

    def test_allow_a_push_without_a_name(self) -> None:
        self.commit("a.md", f"{NAME}-2 my-{NAME} {NAME}_x {NAME}s\n", "docs")
        (self.repo / "note.md").write_text(f"{NAME}\n")
        self.assert_allowed("git push -u origin wo/x")
        self.assert_allowed("git -C /none push; git push origin wo/x")

    def test_allow_a_name_that_the_default_branch_holds(self) -> None:
        self.commit("a.md", "drift\n", "drift")
        self.assert_allowed("git push")
        self.assert_allowed("git commit -am drift && git push")
        # origin/HEAD goes before origin/main.
        self.git("update-ref", "refs/remotes/origin/trunk", "origin/main")
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        self.assertEqual(len(self.places("git push")), 2)
        head = "refs/remotes/origin/HEAD"
        self.git("symbolic-ref", head, "refs/remotes/origin/trunk")
        self.assert_allowed("git push")

    def test_allow_a_change_to_a_file_whose_path_is_public(self) -> None:
        self.commit(f"{NAME}.md", "one\n", "docs")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.commit(f"{NAME}.md", "two\n", "docs")
        self.assert_allowed("git push")

    def test_allow_a_commit_that_the_remote_has(self) -> None:
        self.commit("a.md", f"{NAME}\n", "docs")
        self.git("update-ref", "refs/remotes/origin/wo/x", "HEAD")
        self.commit("b.md", "text\n", "more")
        self.assert_allowed("git push")

    def test_allow_the_name_of_the_board(self) -> None:
        self.commit("a.md", "akira-toriyama/projects\n", "docs (projects t-1)")
        self.assert_allowed("git push")

    def test_allow_a_target_that_is_private_or_of_another_owner(self) -> None:
        private = self.make_repo("fern-ledger")
        foreign = self.make_repo("lichen", owner="someone")
        for repo in (private, foreign):
            self.commit("a.md", f"{NAME} drift\n", "docs", repo=repo)
            self.assert_allowed("git push", cwd=repo)

    def test_the_target_is_read_from_every_form_of_url(self) -> None:
        self.commit("a.md", f"{NAME}\n", "docs")
        for url in (
            "https://github.com/akira-toriyama/moss",
            "ssh://git@github.com/akira-toriyama/moss.git",
            "git@github.com:Akira-Toriyama/moss.git",
        ):
            with self.subTest(url):
                self.git("remote", "set-url", "origin", url)
                self.assertEqual(len(self.places("git push")), 1)

    def test_allow_what_publishes_no_commit(self) -> None:
        self.commit("a.md", f"{NAME}\n", "docs")
        for command in (
            "git push origin --delete wo/x",
            "git push origin :wo/x",
            "git push --dry-run origin wo/x",
            "git push origin main",
            "git stash push -m x",
            "git commit --amend --no-edit",
            "echo git push",
            "grep -rn 'x; git push' docs",
            "cat <<'EOF'\ngit push\nEOF",
            'cd "$UNSET" && git push',
        ):
            with self.subTest(command):
                self.assert_allowed(command)

    def test_allow_the_marker_another_tool_and_broken_stdin(self) -> None:
        self.commit("a.md", f"{NAME}\n", "docs")
        self.assert_allowed("CLAUDE_ALLOW_PRIVATE_NAME=1 git push")
        call = {"cwd": str(self.repo), "tool_input": {"command": "git push"}}
        for stdin in (
            json.dumps({"tool_name": "Read", **call}),
            "{git push",
            '"git push"',
            "",
        ):
            with self.subTest(stdin):
                p = self.run_guard(stdin)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))

    # --- the list of names ---

    def age_cache(self) -> None:
        old = time.time() - 2 * 60 * 60
        os.utime(self.cache, (old, old))

    def gh_calls(self) -> int:
        calls = self.home / "gh-calls"
        return len(calls.read_text().splitlines()) if calls.exists() else 0

    def test_the_list_is_fetched_once_an_hour(self) -> None:
        self.commit("a.md", f"{NAME}\n", "docs")
        self.cache.write_text("PUBLIC\tmoss\nPRIVATE\tdrift\n")
        self.assert_allowed("git push")
        self.assertEqual(self.gh_calls(), 0)
        self.age_cache()
        self.places("git push")
        self.places("git push")
        self.assertEqual(self.gh_calls(), 1)

    def test_an_unknown_target_fetches_the_list(self) -> None:
        new = self.make_repo("newt")
        self.commit("a.md", f"{NAME}\n", "docs", repo=new)
        (self.home / "gh-list").write_text(REPOS + "PRIVATE\tnewt\n")
        self.assert_allowed("git push", cwd=new)
        self.assertEqual(self.gh_calls(), 1)

    def test_an_old_list_serves_when_github_gives_none(self) -> None:
        self.commit("a.md", f"{NAME}\n", "docs")
        for listed in (None, "PUBLIC\tmoss\n"):
            with self.subTest(listed):
                if listed is None:
                    (self.home / "gh-list").unlink()
                else:
                    (self.home / "gh-list").write_text(listed)
                self.age_cache()
                self.assertEqual(len(self.places("git push")), 1)
                self.assertEqual(self.cache.read_text(), REPOS)
        self.assertEqual(os.listdir(self.cache.parent), ["repos"])

    def assert_told(self, command: str, why: str) -> None:
        """The push goes through, and Claude reads why it was not checked."""
        p = self.call(command)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        out = json.loads(p.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        self.assertNotIn("permissionDecision", out)
        self.assertIn(why, out["additionalContext"])
        self.assertIn("push は止めていません", out["additionalContext"])

    def test_without_any_list_the_push_goes_through_and_claude_is_told(self) -> None:
        self.commit("a.md", f"{NAME}\n", "docs")
        self.cache.unlink()
        (self.home / "gh-list").unlink()
        self.assert_told("git push", "名前の一覧を読めません")
        self.assert_allowed("git status")

    # --- the deadlines ---

    # The deadlines of the hook, cut to one second each.
    HASTY = 'shift 3; exec "$real" -k 1 1 "$@"'

    def test_a_gh_that_does_not_answer_is_stopped(self) -> None:
        self.commit("a.md", f"{NAME}\n", "docs")
        (self.home / "gh-hangs").touch()
        self.fake_timeout(self.HASTY)
        self.age_cache()
        self.assertEqual(len(self.places("git push")), 1)
        self.cache.unlink()
        self.assert_told("git push", "名前の一覧を読めません")
        self.assertEqual(self.gh_calls(), 2)

    def test_a_file_that_cannot_be_read_to_its_end_is_given_up(self) -> None:
        # `grep` waits for a writer that never comes. `xargs` started it, so a
        # deadline for `xargs` alone would leave it running.
        os.mkfifo(self.home / "pipe")
        (self.repo / "note.md").symlink_to(self.home / "pipe")
        self.fake_timeout(self.HASTY)
        self.assert_told("git add -A && git commit -qm x && git push", "最後まで読めま")

    def test_a_read_that_is_cut_off_lets_the_push_through_and_claude_is_told(
        self,
    ) -> None:
        (self.repo / "note.md").write_text("text\n")
        for cut in (" log ", " diff ", " xargs "):
            with self.subTest(cut):
                # 124 is the exit code of `timeout` at the deadline.
                self.fake_timeout(
                    f'case " $* " in *"{cut}"*) exit 124 ;; esac\nexec "$real" "$@"'
                )
                push = "git add -A && git commit -qm x && git push"
                self.assert_told(push, "最後まで読めませんでした")

    def test_without_timeout_the_push_goes_through_and_claude_is_told(self) -> None:
        self.commit("a.md", f"{NAME}\n", "docs")
        self.fake_timeout("exit 127")
        self.assert_told("git push", "最後まで読めませんでした")


if __name__ == "__main__":
    unittest.main()
