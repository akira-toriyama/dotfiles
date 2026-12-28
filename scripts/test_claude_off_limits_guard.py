"""Tests of the verdict of claude-off-limits-guard.

The line they hold for an organization that is off limits:

  deny : a pattern of the list matches anywhere in the hook's input, in upper or
         lower case: in a command, a URL, a search, the session's directory.
  allow: no pattern matches. Without a list that can be read, every call passes,
         and the message to the user names the file and the command that repairs it.

And for the user's name and mail address:

  deny : one of them is in what a call sends to an outside service: a URL, a
         search, an argument of curl, wget or gh, an inline script that calls an
         HTTP library.
  allow: it is elsewhere in the command, it is a name that the user publishes, the
         command holds the marker, or the account has no address.

This repo is public, so the organizations and the person here are made up. The
test writes the list and the account file.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-off-limits-guard"

LIST = """\
# acme-comment is a comment, not a pattern.

acme[-_]*corp
  # An indented comment, and a line of blanks:
\x20\x20
(globex|initech)-labs
"""


def call(tool: str, cwd: str = "/work", **tool_input: str) -> str:
    # ensure_ascii=False: Claude Code sends the text as UTF-8.
    payload = {"cwd": cwd, "tool_name": tool, "tool_input": tool_input}
    return json.dumps(payload, ensure_ascii=False)


class GuardCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ghq_root = self.home = Path(tmp.name)
        self.repo = self.ghq_root / "github.com/akira-toriyama/dotfiles-private"
        self.list = self.repo / "claude-off-limits-guard" / "patterns.txt"
        (self.repo / ".git").mkdir(parents=True)
        self.list.parent.mkdir()
        self.list.write_text(LIST)

    def run_guard(self, stdin: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPT)],
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
            env={
                "PATH": os.environ["PATH"],
                "GHQ_ROOT": str(self.ghq_root),
                "HOME": str(self.home),
            },
        )

    def assert_silent(self, stdin: str) -> None:
        p = self.run_guard(stdin)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""), stdin)


class OffLimitsGuardTest(GuardCase):
    def assert_denied(self, stdin: str, name: str) -> None:
        p = self.run_guard(stdin)
        self.assertEqual((p.returncode, p.stdout), (2, ""), stdin)
        self.assertIn(f"`{name}`", p.stderr)
        self.assertIn("2026-08-16", p.stderr)
        self.assertIn("次にすること", p.stderr)

    def assert_passes_with_a_message(self, stdin: str) -> str:
        p = self.run_guard(stdin)
        self.assertEqual((p.returncode, p.stderr), (0, ""), stdin)
        out: dict[str, Any] = json.loads(p.stdout)
        # No verdict: the permission rules still decide.
        self.assertEqual(list(out), ["systemMessage"])
        message = out["systemMessage"]
        assert isinstance(message, str)
        self.assertIn(str(self.list), message)
        return message

    def test_a_name_in_any_of_the_tools_is_denied(self) -> None:
        self.assert_denied(
            call("Bash", command="gh repo view acme-corp/x"), "acme-corp"
        )
        self.assert_denied(
            call("WebFetch", url="https://github.com/AcmeCorp/x"), "AcmeCorp"
        )
        self.assert_denied(call("WebSearch", query="ACME_CORP sdk"), "ACME_CORP")

    def test_every_pattern_of_the_list_counts_and_is_an_extended_one(self) -> None:
        self.assert_denied(call("Bash", command="cd initech-labs"), "initech-labs")

    def test_the_directory_of_the_session_counts(self) -> None:
        self.assert_denied(
            call("Bash", cwd="/w/github.com/acme-corp/x", command="git log"),
            "acme-corp",
        )

    def test_a_name_after_japanese_text_and_on_a_later_line_is_denied(self) -> None:
        self.assert_denied(
            call("Bash", command="echo 確かめる\ngit clone acme-corp/x"), "acme-corp"
        )

    def test_a_call_without_a_name_passes_in_silence(self) -> None:
        self.assert_silent(call("Bash", command="gh repo view akira-toriyama/furrow"))
        self.assert_silent(call("WebSearch", query="acme の corp"))

    def test_a_comment_and_a_blank_line_are_no_patterns(self) -> None:
        self.assert_silent(call("Bash", command="echo acme-comment"))

    def test_without_the_repo_the_message_names_the_clone(self) -> None:
        self.list.unlink()
        self.list.parent.rmdir()
        (self.repo / ".git").rmdir()
        self.repo.rmdir()
        message = self.assert_passes_with_a_message(
            call("Bash", command="gh repo view acme-corp/x")
        )
        self.assertIn(
            "git clone git@github.com:akira-toriyama/dotfiles-private.git "
            + str(self.repo),
            message,
        )

    def test_without_a_pattern_the_message_names_the_pull(self) -> None:
        """A checkout on an old branch has no list (seen on 2026-12-28)."""
        fix = f"git -C {self.repo} switch main && git -C {self.repo} pull --ff-only"
        self.list.write_text("# only a comment\n\n")
        self.assertIn(fix, self.assert_passes_with_a_message(call("Bash", command="x")))
        self.list.unlink()
        self.assertIn(fix, self.assert_passes_with_a_message(call("Bash", command="x")))

    def test_a_pattern_that_grep_refuses_is_reported(self) -> None:
        self.list.write_text("acme[-_*corp\n")
        message = self.assert_passes_with_a_message(call("Bash", command="ls"))
        self.assertIn("正規表現を直す", message)


class UserNameTest(GuardCase):
    def setUp(self) -> None:
        super().setUp()
        self.account("HanakoYamada@example.com")

    def account(self, address: str | None) -> None:
        account = {} if address is None else {"emailAddress": address}
        text = json.dumps({"oauthAccount": account}, indent=2)
        (self.home / ".claude.json").write_text(text)

    def assert_denied(self, stdin: str, name: str) -> None:
        p = self.run_guard(stdin)
        self.assertEqual((p.returncode, p.stdout), (2, ""), stdin)
        self.assertIn(f"`{name}`", p.stderr)
        self.assertIn("次にすること", p.stderr)
        self.assertIn("CLAUDE_ALLOW_USER_NAME=1", p.stderr)

    def assert_command_denied(self, command: str, name: str = "yamada") -> None:
        self.assert_denied(call("Bash", command=command), name)

    def assert_command_allowed(self, command: str) -> None:
        self.assert_silent(call("Bash", command=command))

    def test_the_call_of_2026_12_28_is_denied(self) -> None:
        command = (
            'for n in quern corer; do echo "## $n"\n'
            "echo \"repology: $(curl -s -A '{}' https://repology.org/api/v1/project/$n"
            ' | jq -r \'[.[]|.repo]|join(" ")\')"; done'
        )
        self.assert_command_denied(command.format("name-check (yamada)"))
        self.assert_command_allowed(command.format("cli-name-check"))

    def test_each_argument_of_a_client_counts(self) -> None:
        for command in (
            "curl https://example.org/users/yamada/badges",
            "curl 'https://example.org/?q=a%20Yamada%2Cb'",
            "curl -s -H 'From: yamada_h@example.org' https://example.org",
            'curl -d \'{"by": "Yamada; Inc"}\' https://example.org 2>&1 | jq .',
            "cd /x && /usr/bin/curl -o out 2>&1 -A yamada https://example.org",
            "wget -U 'check (yamada)' https://example.org",
            "timeout 9 gh issue comment 3 --body 'Asked by Yamada.'",
            'curl -d \'{"body": "Hello\\nYamada"}\' https://example.org',
            "bash -c \"curl -A 'check (yamada)' https://example.org\"",
            "bash <<'EOF'\nset -e\ncurl -A yamada https://example.org\nEOF",
        ):
            self.assert_command_denied(command)

    def test_the_address_and_both_of_its_ends_count(self) -> None:
        for text, name in (
            ("hanakoyamada+x@example.com", "hanakoyamada"),
            ("Hanako", "hanako"),
            ("YAMADA", "yamada"),
        ):
            self.assert_command_denied(f"curl -A '{text}' https://example.org", name)

    def test_what_reaches_a_client_from_elsewhere_in_the_command_counts(self) -> None:
        for command in (
            "gh pr create --title x --body-file - <<'EOF' && furrow sync\n"
            "Hello; there\n\nBy Yamada (me).\nEOF",
            "gh pr create --body \"$(cat <<'EOF'\nBy Yamada (me).\nEOF\n)\"",
            "cat <<-EOF | curl -d @- https://example.org\n\tyamada\n\tEOF",
            "echo 'by yamada' | sed 's/a/a/' | curl -d @- https://example.org",
            "UA='check (yamada)'\ncurl -A \"$UA\" https://example.org",
            'ua=\'check (yamada)\'; h="User-Agent: ${ua}"; curl -H "$h" example.org',
            "b=Hello; b+=' Yamada'; curl -d \"$b\" https://example.org",
            "for n in quern yamada; do curl -s https://example.org/$n; done",
            "gh pr create --body-file - <<'PR-BODY'\nBy Yamada.\nPR-BODY",
            "cat <<'EOF' |\nBy Yamada.\nEOF\n  curl -d @- https://example.org",
            'curl -d @- https://example.org <<< "yamada"',
            "bash <<'EOF'\nua='check (yamada)'\ncurl -A \"$ua\" example.org\nEOF",
            "echo yamada | python3 -c 'print(input())' | curl -d @- example.org",
        ):
            self.assert_command_denied(command)

    def test_an_inline_script_that_calls_an_http_library_counts(self) -> None:
        for command in (
            "python3 - <<'EOF'\nimport urllib.request as u\n"
            "u.Request(url, headers={'User-Agent': 'x (yamada)'})\nEOF",
            "python3 -c 'import requests; requests.get(url + \"yamada\")'",
            "node -e 'fetch(\"https://example.org/yamada\").then(console.log)'",
        ):
            self.assert_command_denied(command)
        self.assert_command_allowed(
            "python3 - requests.jsonl <<'EOF'\nprint('yamada' in open(p).read())\nEOF"
        )

    def test_a_web_tool_is_denied_for_what_it_sends(self) -> None:
        url = "https://example.org/users/"
        self.assert_denied(call("WebFetch", url=url + "yamada", prompt="x"), "yamada")
        self.assert_silent(call("WebFetch", url=url, prompt="Is Yamada listed?"))
        self.assert_denied(call("WebSearch", query="山田 yamada cli"), "yamada")
        self.assert_silent(call("WebSearch", query="cli name check"))

    def test_a_name_that_is_not_sent_passes(self) -> None:
        for command in (
            "grep -rniE 'yamada|@example' pack | head; tar czf pack.tgz pack",
            "gh pr edit 3 --title x; grep -rl yamada pack",
            "gh pr view 3 --json body | grep -c yamada",
            'N=yamada; gh release view v1 | grep -F "$N"; echo "$N"',
            "git -c user.email=hanakoyamada@example.com commit -m x && git push",
            "echo 'curl -A yamada https://example.org'",
            "for n in yamada; do grep -r $n pack; done; curl https://example.org",
            "bash <<'EOF'\ncurl https://example.org\ngrep yamada pack\nEOF",
        ):
            self.assert_command_allowed(command)

    def test_other_names_pass(self) -> None:
        for command in (
            "curl -A akira-toriyama -o /Users/tommy/x https://example.org",
            "curl https://example.org/yamadas/mada/hana/hanakotoba",
        ):
            self.assert_command_allowed(command)

    def test_the_marker_passes_in_a_command_only(self) -> None:
        url = "https://example.org/yamada"
        self.assert_command_allowed(f"CLAUDE_ALLOW_USER_NAME=1 curl {url}")
        self.assert_denied(
            call("WebFetch", url=url, prompt="CLAUDE_ALLOW_USER_NAME=1"), "yamada"
        )

    def test_without_a_usable_address_every_call_passes(self) -> None:
        stdin = call("Bash", command="curl -A yamada https://example.org")
        for address in (None, "", "mada@example.com"):
            self.account(address)
            self.assert_silent(stdin)
        (self.home / ".claude.json").unlink()
        self.assert_silent(stdin)

    def test_an_organization_is_still_denied(self) -> None:
        p = self.run_guard(call("Bash", command="grep yamada acme-corp"))
        self.assertEqual(p.returncode, 2)
        self.assertIn("`acme-corp`", p.stderr)


if __name__ == "__main__":
    unittest.main()
