"""claude-pr-state-guard の判定テスト。

固定する境界:

  止める  : command 位置の `gh pr checks` / `mergeStateStatus` を求める `gh pr view`。
            pipe・redirect・loop・`$(…)`・timeout の内側でも止める（rundiff の hook は
            素の command しか拾わず、1,765 回の test 実行を 1 回も書き換えなかった）
  止めない: 文字列としての言及（grep の pattern・commit message・heredoc の散文）。
            言及の前に `;` や改行があっても、引用符・heredoc・comment の中なら止めない /
            merge 状態を求めない `gh pr view` / prq が PATH に無い / 対象外 tool /
            壊れた stdin / 明示 escape marker

止める側の command は 2026-11-09〜12-15 の transcript に実在した形から取った。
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
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-pr-state-guard"


def bash_call(command: str) -> str:
    return json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})


class PrStateGuardTest(unittest.TestCase):
    def setUp(self) -> None:
        jq = shutil.which("jq")
        if jq is None:  # pragma: no cover - devShell が供給する
            raise unittest.SkipTest("jq not on PATH")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # A bin that holds jq alone: jq's own directory can hold the real prq too.
        jq_bin = Path(self.tmp.name) / "jq-bin"
        jq_bin.mkdir()
        (jq_bin / "jq").symlink_to(jq)
        prq_bin = Path(self.tmp.name) / "prq-bin"
        prq_bin.mkdir()
        fake = prq_bin / "prq"
        fake.write_text("#!/bin/sh\nexit 0\n")
        fake.chmod(0o755)
        self.base_path = os.pathsep.join([str(jq_bin), "/usr/bin", "/bin"])
        self.path_with_prq = os.pathsep.join([str(prq_bin), self.base_path])

    def run_guard(
        self, stdin: str, *, prq: bool = True
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPT)],
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
            env={"PATH": self.path_with_prq if prq else self.base_path},
        )

    def assert_denied(self, command: str) -> None:
        p = self.run_guard(bash_call(command))
        self.assertEqual(p.returncode, 2, command)
        self.assertIn("prq", p.stderr)

    def assert_allowed(self, command: str) -> None:
        p = self.run_guard(bash_call(command))
        self.assertEqual(p.returncode, 0, command)
        self.assertEqual(p.stderr, "")

    # --- 止める側 ---

    def test_deny_bare_checks(self) -> None:
        self.assert_denied("gh pr checks 25")

    def test_deny_checks_behind_a_pipe(self) -> None:
        self.assert_denied("gh pr checks 25 2>&1 | head -12; echo done")

    def test_deny_checks_after_cd(self) -> None:
        self.assert_denied(
            "cd /repo && gh pr checks 17 --watch --interval 15 2>&1 | tail -12"
        )

    def test_deny_checks_inside_a_loop(self) -> None:
        self.assert_denied(
            "for n in 19 20; do gh pr checks $n 2>&1 | awk '{print $2}'; done"
        )

    def test_deny_checks_inside_a_command_substitution(self) -> None:
        self.assert_denied(
            'until [ "$(gh pr checks 457 2>/dev/null | grep -c pending)" = "0" ]; '
            "do sleep 20; done"
        )

    def test_deny_checks_inside_a_subshell(self) -> None:
        self.assert_denied(
            "cd /tmp && (gh pr checks 251 --watch >/dev/null 2>&1 & W=$!; wait $W)"
        )

    def test_deny_checks_under_timeout(self) -> None:
        self.assert_denied("timeout 540 gh pr checks 456 --watch >/dev/null 2>&1")

    def test_deny_checks_under_the_perl_deadline_idiom(self) -> None:
        self.assert_denied(
            "perl -e 'alarm 1200; exec @ARGV' gh pr checks 29 --watch > checks.log"
        )

    def test_deny_checks_after_an_env_prefix(self) -> None:
        self.assert_denied("GH_PAGER= gh pr checks 25")

    def test_deny_view_that_asks_for_the_merge_state(self) -> None:
        self.assert_denied(
            "gh pr view 329 --json state,mergeStateStatus "
            "-q '.state+\" \"+.mergeStateStatus'"
        )

    def test_deny_view_with_the_repo_before_the_fields(self) -> None:
        self.assert_denied(
            "furrow sync 2>&1 | tail -3; gh pr view 120 -R o/r "
            "--json mergeStateStatus,mergeable,state --jq '.'"
        )

    def test_deny_a_call_after_text_that_holds_a_quote_or_a_heredoc_mark(self) -> None:
        # 文章の中の記号を開始と読むと、その後の本物の呼び出しが隠れる
        for text in (
            "# don't wait",
            'echo "don\'t wait"',
            "echo don\\'t wait",
            "echo $'don\\'t wait'",
            "echo 'a <<EOF b'",
            "echo $((1 << 2))",
            "cat <<'EOF'\ndon't wait\nEOF",
            "cat <<-EOF\n\tdon't \"wait\n\tEOF",
        ):
            with self.subTest(text):
                self.assert_denied(f"{text}\ngh pr checks 5 --json name -q '.[].name'")

    def test_deny_a_call_between_a_here_string_and_a_heredoc(self) -> None:
        self.assert_denied("cat <<< EOF\ngh pr checks 5\ncat <<EOF\nx\nEOF")

    def test_deny_a_substitution_in_a_heredoc_that_expands(self) -> None:
        self.assert_denied("cat <<EOF\nit's: $(gh pr checks 5)\nEOF")
        self.assert_denied(
            "cat <<EOF\n$(cd /r; gh pr view 5 --json mergeStateStatus)\nEOF"
        )

    def test_deny_a_substitution_in_double_quotes(self) -> None:
        self.assert_denied("echo \"it's $(cd /r; gh pr checks 5 -q '.x')\"")

    def test_deny_a_call_after_a_subshell_in_a_quoted_substitution(self) -> None:
        self.assert_denied('echo "$( (cd /r; true); gh pr checks 5)"')

    def test_deny_view_with_quoted_fields_and_a_filter(self) -> None:
        self.assert_denied(
            "cd /r; gh pr view 5 --json 'state,mergeStateStatus' "
            "-q '.state | ascii_downcase'"
        )

    def test_deny_text_that_a_shell_runs(self) -> None:
        self.assert_denied("timeout 900 bash -c 'cd /r; gh pr checks 5 --watch'")
        self.assert_denied('zsh -lc "cd /r && gh pr checks 5"')
        self.assert_denied("eval 'cd /r; gh pr checks 5'")
        self.assert_denied("bash <<'EOF'\ncd /r\ngh pr checks 5\nEOF")
        self.assert_denied("bash<<'EOF'\ncd /r\ngh pr checks 5\nEOF")
        self.assert_denied("cat <<'EOF' | sh\ncd /r; gh pr checks 5\nEOF")

    def test_the_reason_names_the_exit_codes_and_the_escape(self) -> None:
        p = self.run_guard(bash_call("gh pr checks 1"))
        for needle in ("exit code", "cifail wait", "CLAUDE_ALLOW_RAW_GH_PR=1"):
            self.assertIn(needle, p.stderr)

    def test_the_reason_names_the_calls_that_pass(self) -> None:
        # 通る形を言わない文では、印の要らない呼び出しにも escape marker が付いた
        p = self.run_guard(bash_call("gh pr view 5 --json title,mergeStateStatus"))
        self.assertEqual(p.returncode, 2)
        for needle in ("`mergeStateStatus` を外せば", "`gh pr diff` は"):
            self.assertIn(needle, p.stderr)
        for command in (
            "gh pr view 5 --json title",
            "gh pr view 5 --comments",
            "gh pr diff 5",
        ):
            with self.subTest(command):
                self.assert_allowed(command)

    # --- 止めない側 ---

    def test_allow_view_of_other_fields(self) -> None:
        self.assert_allowed("gh pr view 17 --json state,mergeCommit,mergedAt")

    def test_allow_view_then_another_command_that_names_the_field(self) -> None:
        # 別 segment の言及は `gh pr view` の field ではない
        self.assert_allowed(
            "gh pr view 17 --json body --jq .body | grep -c mergeStateStatus"
        )

    def test_allow_mention_in_a_grep_pattern(self) -> None:
        self.assert_allowed("grep -rn 'gh pr checks' docs/ scripts/")

    def test_allow_mention_in_markdown_prose(self) -> None:
        self.assert_allowed(
            "git commit -q -F - <<'EOF'\n"
            ":memo:= say when to use prq\n\n"
            "It replaces `gh pr checks` and the `gh pr view --json mergeStateStatus`\n"
            "poll (gh pr checks ran 707 times).\n"
            "EOF"
        )

    def test_allow_heredoc_prose_after_an_operator_or_at_a_line_start(self) -> None:
        for mention in ("gh pr checks", "gh pr view --json mergeStateStatus"):
            for mark in ("<<'EOF'", '<<"EOF"', "<<\\EOF", "<<EOF", "<<-'EOF'"):
                command = (
                    f"furrow note t-1 - {mark}\n"
                    f"It's read; {mention} is not.\n"
                    f"{mention} at the start\n"
                    "EOF\necho done"
                )
                with self.subTest(command):
                    self.assert_allowed(command)

    def test_allow_a_substitution_in_a_heredoc_that_does_not_expand(self) -> None:
        self.assert_allowed("cat <<'EOF'\nrun $(cd /r; gh pr checks 5)\nEOF")

    def test_allow_quoted_prose_after_an_operator_or_at_a_line_start(self) -> None:
        for mention in ("gh pr checks", "gh pr view --json mergeStateStatus"):
            text = f"use prq; {mention} is not read\n{mention} at the start"
            for quoted in (f"'{text}'", f'"{text}"', f"$'it\\'s {text}'"):
                with self.subTest(quoted):
                    self.assert_allowed(f"git commit -m {quoted}")

    def test_allow_a_heredoc_inside_a_quoted_substitution(self) -> None:
        self.assert_allowed(
            "gh pr create --body \"$(cat <<'EOF'\n"
            "It isn't read; gh pr checks 5 is.\n"
            "EOF\n)\" --title 'use prq; gh pr checks 5 is long'"
        )

    def test_allow_mention_in_a_comment(self) -> None:
        self.assert_allowed("prq 5 # not raw; gh pr checks 5 is long")

    def test_allow_other_gh_pr_subcommands(self) -> None:
        self.assert_allowed("gh pr ready 37 && gh pr merge 37 --squash")

    def test_allow_the_escape_marker(self) -> None:
        self.assert_allowed("CLAUDE_ALLOW_RAW_GH_PR=1 gh pr checks 25 --json name,link")

    def test_allow_when_prq_is_not_on_path(self) -> None:
        p = self.run_guard(bash_call("gh pr checks 25"), prq=False)
        self.assertEqual(p.returncode, 0)

    def test_allow_another_tool(self) -> None:
        stdin = json.dumps(
            {"tool_name": "Read", "tool_input": {"file_path": "gh pr checks"}}
        )
        self.assertEqual(self.run_guard(stdin).returncode, 0)

    def test_allow_broken_stdin(self) -> None:
        self.assertEqual(self.run_guard("{not json").returncode, 0)
        self.assertEqual(self.run_guard("").returncode, 0)


if __name__ == "__main__":
    unittest.main()
