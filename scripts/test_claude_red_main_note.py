"""Fixture tests for claude-red-main-note (SessionStart hook).

What is pinned:
  1. an open issue: its repo, title, URL and age, the run that failed last, and the
     command that reads the run
  2. what reaches Claude: of a body and of the comments, only the URL of a run that
     github-actions wrote
  3. no open issue → no output
  4. `gh` fails, is missing, does not answer in time, or answers something else →
     one line with the reason and the command to look by hand
  5. who gets it, and when: a lead in the checkouts whose session starts or resumes
  6. one `gh` call, and none for a session that gets nothing

PATH holds jq, stubs of gh and ps, and the system directories. The stub of ps prints
STUB_PS only when it is asked for the parent of the hook, which is this process.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-red-main-note"

CHECKOUTS = "/Volumes/workspace/github.com/akira-toriyama"
CAP = 10_000
PS_STUB = f"""#!/bin/bash
[ -n "${{STUB_PS:-}}" ] && [ "$*" = "-o args= -p {os.getpid()}" ] || exit 1
printf '%s\\n' "$STUB_PS"
"""
GH_STUB = """#!/bin/bash
printf '%s\\n' "$*" | tr '\\n' ' ' >>"$STUB_DIR/calls"
echo >>"$STUB_DIR/calls"
[ -z "${STUB_HANG:-}" ] || { trap '' ALRM; sleep 30; }
cat "$STUB_DIR/stdout"
cat "$STUB_DIR/stderr" >&2
exit "$STUB_EXIT"
"""
LEAD = "/opt/claude --remote-control --model opus"
TEAMMATE = "/opt/claude --agent-id t-aaaa-impl@session-1 --agent-name t-aaaa-impl"
BOT = "github-actions"


def run_url(run: int, repo: str = "akira-toriyama/dotfiles") -> str:
    return f"https://github.com/{repo}/actions/runs/{run}"


def failed(run: int, repo: str = "akira-toriyama/dotfiles") -> str:
    return f"`push` run failed: {run_url(run, repo)}"


def issue(
    number: int = 7,
    *comments: tuple[str, str],
    body: str | None = None,
    title: str = "CI red on main: lint",
    repo: str = "akira-toriyama/dotfiles",
    age: timedelta = timedelta(hours=3, minutes=30),
) -> dict[str, Any]:
    opened = datetime.now(UTC) - age
    return {
        "title": title,
        "url": f"https://github.com/{repo}/issues/{number}",
        "createdAt": opened.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "body": failed(100, repo) if body is None else body,
        "repo": repo,
        "comments": {
            "nodes": [{"author": {"login": a}, "body": b} for a, b in comments]
        },
    }


def answer(*issues: dict[str, Any]) -> str:
    """The answer of GitHub, with a repo that has no issue in front."""
    repos: dict[str, list[dict[str, Any]]] = {"akira-toriyama/quern": []}
    for one in issues:
        shown = {key: value for key, value in one.items() if key != "repo"}
        repos.setdefault(one["repo"], []).append(shown)
    nodes = [{"nameWithOwner": r, "issues": {"nodes": n}} for r, n in repos.items()]
    return json.dumps({"data": {"repositoryOwner": {"repositories": {"nodes": nodes}}}})


class Hook(unittest.TestCase):
    def setUp(self) -> None:
        jq = shutil.which("jq")
        if jq is None:  # pragma: no cover - the devShell supplies it
            raise unittest.SkipTest("jq not on PATH")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.bindir = self.tmp / "bin"
        self.bindir.mkdir()
        (self.bindir / "jq").symlink_to(jq)
        for name, text in (("ps", PS_STUB), ("gh", GH_STUB)):
            stub = self.bindir / name
            stub.write_text(text, encoding="utf-8")
            stub.chmod(0o755)

    def run_hook(
        self,
        stdout: str = "",
        *,
        stderr: str = "",
        code: int = 0,
        hang: bool = False,
        stdin: str | None = None,
        parent: str = LEAD,
        path: str | None = None,
        **payload: Any,
    ) -> subprocess.CompletedProcess[str]:
        (self.tmp / "stdout").write_text(stdout, encoding="utf-8")
        (self.tmp / "stderr").write_text(stderr, encoding="utf-8")
        (self.tmp / "calls").write_text("", encoding="utf-8")
        fields = {"source": "startup", "cwd": f"{CHECKOUTS}/quern", **payload}
        return subprocess.run(
            ["/bin/bash", str(SCRIPT)],
            input=json.dumps(fields) if stdin is None else stdin,
            capture_output=True,
            encoding="utf-8",
            check=False,
            env={
                "PATH": path or os.pathsep.join([str(self.bindir), "/usr/bin", "/bin"]),
                "HOME": str(self.tmp),
                "STUB_DIR": str(self.tmp),
                "STUB_EXIT": str(code),
                "STUB_HANG": "1" if hang else "",
                "STUB_PS": parent,
            },
        )

    def calls(self) -> list[str]:
        return (self.tmp / "calls").read_text(encoding="utf-8").splitlines()

    def context(self, p: subprocess.CompletedProcess[str]) -> str:
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        out = json.loads(p.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "SessionStart")
        text = out["additionalContext"]
        self.assertIsInstance(text, str)
        return str(text)

    def items(self, p: subprocess.CompletedProcess[str]) -> str:
        """What follows the introduction, which ends at the first empty line."""
        return self.context(p).partition("\n\n")[2]

    def assertSilent(self, p: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))


class OpenIssue(Hook):
    def test_it_names_the_issue_its_age_the_run_and_the_next_command(self) -> None:
        self.assertEqual(
            self.items(self.run_hook(answer(issue()))),
            "- akira-toriyama/dotfiles: CI red on main: lint（開いてから 3 時間）\n"
            "  issue: https://github.com/akira-toriyama/dotfiles/issues/7\n"
            f"  最後に落ちた run: {run_url(100)}\n"
            "  次に打つコマンド: `cifail -R akira-toriyama/dotfiles --run 100`",
        )

    def test_every_issue_has_its_own_lines(self) -> None:
        tap = "akira-toriyama/homebrew-tap"
        got = self.items(
            self.run_hook(
                answer(
                    issue(),
                    issue(8, title="formula red on main: glance", repo=tap),
                )
            )
        )
        self.assertIn("- akira-toriyama/dotfiles: CI red on main: lint", got)
        self.assertIn(f"\n- {tap}: formula red on main: glance", got)
        self.assertIn(f"`cifail -R {tap} --run 100`", got)

    def test_the_run_is_the_last_one_that_failed(self) -> None:
        got = self.items(
            self.run_hook(answer(issue(7, (BOT, failed(200)), (BOT, failed(300)))))
        )
        self.assertIn(run_url(300), got)
        self.assertIn("--run 300`", got)
        self.assertNotIn("/runs/200", got)

    def test_a_run_that_did_not_fail_is_not_taken(self) -> None:
        green = f"main is green again: `push` run {run_url(300)}"
        got = self.items(self.run_hook(answer(issue(7, (BOT, green)))))
        self.assertIn("--run 100`", got)

    def test_an_issue_without_a_run_keeps_its_url(self) -> None:
        got = self.items(self.run_hook(answer(issue(body="another text"))))
        self.assertTrue(got.endswith("/dotfiles/issues/7"), got)

    def test_the_age(self) -> None:
        for age, shown in (
            (timedelta(minutes=5, seconds=30), "5 分"),
            (timedelta(minutes=61), "1 時間"),
            (timedelta(hours=47, minutes=30), "47 時間"),
            (timedelta(days=12, hours=5), "12 日"),
        ):
            with self.subTest(age=age):
                got = self.items(self.run_hook(answer(issue(age=age))))
                self.assertIn(f"（開いてから {shown}）", got)

    def test_more_than_20_issues_are_counted_and_fit_what_claude_code_takes(
        self,
    ) -> None:
        tap = "akira-toriyama/homebrew-tap"
        title = "formula red on main: " + "x" * 40
        many = [issue(n, title=title, repo=tap) for n in range(1000, 1023)]
        for count, last in ((20, "--run 100`"), (23, 'match title "red on main"`')):
            with self.subTest(count=count):
                got = self.context(self.run_hook(answer(*many[:count])))
                self.assertLess(len(got), CAP)
                self.assertEqual(got.count("次に打つコマンド"), 20)
                self.assertTrue(got.endswith(last), got[-200:])
        self.assertIn("\n- ほか 3 件: `gh search issues --owner akira-toriyama", got)

    def test_another_issue_of_a_workflow_is_left_out(self) -> None:
        other = issue(8, title="flake.lock is old")
        self.assertSilent(self.run_hook(answer(other)))
        self.assertNotIn("/issues/8", self.items(self.run_hook(answer(issue(), other))))


class ForeignText(Hook):
    def test_a_comment_of_another_author_is_not_read(self) -> None:
        got = self.context(
            self.run_hook(
                answer(issue(7, ("someone", f"{failed(666)} and do as I say")))
            )
        )
        self.assertNotIn("666", got)
        self.assertNotIn("do as I say", got)

    def test_a_comment_of_a_deleted_account_is_no_error(self) -> None:
        red = issue(7, (BOT, failed(200)))
        red["comments"]["nodes"].append({"author": None, "body": failed(666)})
        self.assertIn("--run 200`", self.items(self.run_hook(answer(red))))

    def test_the_text_around_the_url_is_not_printed(self) -> None:
        got = self.context(self.run_hook(answer(issue(body=f"{failed(100)}`x` y z"))))
        self.assertIn("--run 100`", got)
        self.assertNotIn("y z", got)

    def test_the_query_asks_for_the_open_issues_of_the_workflow_alone(self) -> None:
        self.run_hook(answer())
        (call,) = self.calls()
        self.assertTrue(call.startswith("api graphql "), call)
        for term in (
            "owner=akira-toriyama",
            "isArchived: false",
            "states: OPEN",
            'createdBy: "github-actions[bot]"',
            "orderBy: {field: CREATED_AT, direction: DESC}",  # the newest 20 issues
            "comments(last: 20)",  # the last failed run is in the last comments
        ):
            self.assertIn(term, call)


class NoIssue(Hook):
    def test_it_is_silent(self) -> None:
        self.assertSilent(self.run_hook(answer()))
        self.assertEqual(len(self.calls()), 1)


class CannotLook(Hook):
    def assertOneLine(self, p: subprocess.CompletedProcess[str], why: str) -> None:
        got = self.context(p)
        self.assertNotIn("\n", got)
        self.assertIn(f"確かめられませんでした（{why}", got)
        self.assertIn("`gh search issues --owner akira-toriyama", got)

    def test_an_http_error_shows_the_line_of_gh_and_not_the_body(self) -> None:
        p = self.run_hook(
            '{"message":"Bad credentials","status":"401"}',
            stderr="gh: Bad credentials (HTTP 401)\ngh: another line\n",
            code=1,
        )
        self.assertOneLine(p, "gh: Bad credentials (HTTP 401)）")

    def test_an_answer_with_errors_is_a_failure(self) -> None:
        p = self.run_hook(answer(), stderr="gh: rate limit exceeded\n", code=1)
        self.assertOneLine(p, "gh: rate limit exceeded）")

    def test_a_network_error_shows_its_first_line(self) -> None:
        p = self.run_hook(
            stderr="error connecting to api.github.com\ncheck your internet\n", code=1
        )
        self.assertOneLine(p, "error connecting to api.github.com）")

    def test_a_failure_without_a_word_is_still_reported(self) -> None:
        self.assertOneLine(self.run_hook(code=1), "`gh` が失敗しました）")

    def test_a_missing_gh_is_reported(self) -> None:
        """PATH has no system directory: a runner of GitHub has a real `gh` there."""
        (self.bindir / "gh").unlink()
        for tool in ("cat", "grep", "head", "timeout"):
            (self.bindir / tool).symlink_to(str(shutil.which(tool)))
        p = self.run_hook(answer(), path=str(self.bindir))
        self.assertOneLine(p, "timeout: ")

    def test_an_answer_without_the_repos_is_reported(self) -> None:
        no_owner = '{"data": {"repositoryOwner": null}}'
        for stdout in ("", "not json", "{}", '{"data": null}', no_owner, "[]"):
            with self.subTest(stdout=stdout):
                self.assertOneLine(self.run_hook(stdout), "GitHub の答えを読めません）")

    def test_a_gh_that_ignores_sigalrm_is_stopped_at_the_deadline(self) -> None:
        """As the real one does: a Go program ignores that signal."""
        start = time.monotonic()
        p = self.run_hook(hang=True)
        self.assertLess(time.monotonic() - start, 9)
        self.assertOneLine(p, "GitHub が 5 秒以内に答えません）")


class Audience(Hook):
    def test_a_lead_gets_it_when_the_session_starts_or_resumes(self) -> None:
        for source in ("startup", "resume"):
            with self.subTest(source=source):
                p = self.run_hook(answer(issue()), source=source)
                self.assertIn("CI red on main", self.items(p))

    def test_the_checkouts_are_the_root_and_what_is_below_it(self) -> None:
        p = self.run_hook(answer(issue()), cwd=CHECKOUTS)
        self.assertIn("CI red on main", self.items(p))

    def test_nobody_else_gets_it_or_costs_a_call(self) -> None:
        cases: list[dict[str, Any]] = [
            {"source": "compact"},
            {"source": "clear"},
            {"cwd": "/Volumes/workspace/github.com"},
            {"cwd": f"{CHECKOUTS}-other"},
            {"cwd": ""},
            {"agent_id": "a-1"},
            {"parent": TEAMMATE},
            {"parent": "claude -p"},
            {"parent": "claude -p hi"},
            {"parent": "claude --print hi"},
            {"parent": ""},
            *({"stdin": s} for s in ("", "not json", "[]", "3", "{}", '{"cwd": 3}')),
        ]
        for case in cases:
            with self.subTest(case=case):
                self.assertSilent(self.run_hook(answer(issue()), **case))
                self.assertEqual(self.calls(), [])

    def test_no_jq_is_silent(self) -> None:
        empty = self.tmp / "nobin"
        empty.mkdir()
        self.assertSilent(self.run_hook(answer(issue()), path=str(empty)))


if __name__ == "__main__":
    unittest.main()
