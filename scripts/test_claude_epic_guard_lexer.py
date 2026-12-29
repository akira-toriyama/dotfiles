"""claude-epic-guard: which text of a command its lexer reads as a call."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from claude_epic_guard_harness import (
    SCRATCH,
    Result,
    bash,
)


class QuotedTextIsNotACommand(unittest.TestCase):
    """初版は生の文字列で照合し、引用符の中の区切り文字（; & ` ( と行頭）を
    コマンドの始まりと読んだ。レビューが実物の commit メッセージと task 本文で
    再現した。"""

    def assert_allowed_without_asking_furrow(self, command: str) -> None:
        got = bash(command)
        self.assertIsNone(got.decision, command)
        self.assertEqual(got.proc.stdout, "")
        self.assertEqual(got.log, [], f"furrow was consulted for: {command}")

    def test_mentions_inside_quotes(self) -> None:
        for command in (
            "git commit -m 'asks before `furrow epic move|done` runs'",
            'furrow note t-9cby "applied; furrow epic done e-1 awaits the human"',
            'echo "(furrow epic done e-1 now)"',
            'echo "a & furrow epic done e-1"',
            'git commit -m "subject\n\nfurrow epic done e-1 now asks"',
            "printf '%s\n' 'x' | grep -c ';furrow epic done e-1'",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_a_heredoc_body_is_data(self) -> None:
        for command in (
            "git commit -F - <<'EOF'\nsubject\n\nfurrow epic done e-1 is gated\nEOF",
            "furrow note t-1 -F - <<EOF\nfurrow epic move e-1 active\nEOF\nfurrow sync",
            "cat > msg <<-MSG\n\tfurrow epic done e-1\n\tMSG\ngit commit -F msg",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_a_comment_is_data(self) -> None:
        self.assert_allowed_without_asking_furrow(
            "# later; furrow epic done e-1\nfurrow sync"
        )
        self.assert_allowed_without_asking_furrow(
            "furrow sync # then: furrow epic done e-1"
        )


class CommandPositionsSurviveTheMasking(unittest.TestCase):
    def assert_asks(self, command: str) -> None:
        self.assertEqual(bash(command).decision, "ask", command)

    def test_command_substitution_inside_double_quotes_runs(self) -> None:
        self.assert_asks('out="$(furrow epic done e-1 --json)"')
        self.assert_asks('echo "result: `furrow epic done e-1`"')
        self.assert_asks('echo "$(echo "$(furrow epic done e-1)")"')

    def test_backticks_at_the_top_level_run(self) -> None:
        self.assert_asks("x=`furrow epic done e-1`")

    def test_a_real_command_after_quoted_text(self) -> None:
        self.assert_asks('furrow note t-1 "it\'s fine" && furrow epic done e-1')
        self.assert_asks(
            "furrow note t-1 -F - <<'EOF'\nit's done\nEOF\nfurrow epic done e-1"
        )
        self.assert_asks("# don't forget the epic\nfurrow epic done e-1")
        self.assert_asks("echo 'a) b' && (furrow epic done e-1)")

    def test_a_scan_that_ends_inside_a_quote_falls_back_to_the_raw_text(self) -> None:
        self.assert_asks('echo "never closed; furrow epic done e-1')

    def test_a_heredoc_whose_delimiter_never_comes_masks_nothing(self) -> None:
        self.assert_asks("cat <<EOF\nbody\nfurrow epic done e-1")

    def test_a_here_string_is_not_a_heredoc(self) -> None:
        self.assert_asks("cat <<< word\nfurrow epic done e-1")

    def test_more_spellings(self) -> None:
        for command in (
            "furrow --json=true epic done e-1",
            'MSG="a b" furrow epic done e-1',
            "command furrow epic done e-1",
            "exec furrow epic done e-1",
            "time furrow epic done e-1",
            "furrow \\\n  epic \\\n  done e-1",
            "for e in e-1 e-2; do furrow epic done $e; done",
            "if furrow epic done e-1; then echo ok; fi",
            "furrow sync && ! furrow epic move e-1 someday",
            "step furrow epic done e-1",
            "xargs furrow epic done < ids.txt",
            "sudo env furrow epic done e-1",
        ):
            with self.subTest(command=command):
                self.assert_asks(command)


class TheLexerDoesNotHideRealCalls(unittest.TestCase):
    """2 回目のレビューが見つけた見逃し。引用符と heredoc を別々の走査で隠した版は、
    引用符やコメントの中の `<<EOF` を heredoc の始まりと読み、後ろの本物のコマンドを
    隠した。どれも初版（生の文字列で照合）は ask を返していた。"""

    def assert_asks(self, command: str) -> None:
        self.assertEqual(bash(command).decision, "ask", command)

    def test_a_heredoc_marker_inside_a_quote_or_a_comment_starts_nothing(self) -> None:
        self.assert_asks(
            'git commit -m "a <<EOF body"\nfurrow epic done e-1\ncat <<EOF\nx\nEOF'
        )
        self.assert_asks(
            "# body goes in <<EOF below\nfurrow epic done e-1\ncat <<EOF\nnote\nEOF"
        )

    def test_a_heredoc_fed_to_a_shell_is_code(self) -> None:
        for command in (
            "bash <<'EOF'\nfurrow epic done e-1\nEOF",
            "sh -s <<EOF\nset -e\nfurrow epic done e-1\nEOF",
            "sudo /bin/bash <<EOF\nfurrow epic done e-1\nEOF",
        ):
            with self.subTest(command=command):
                self.assert_asks(command)

    def test_quoting_the_first_lexer_lost_track_of(self) -> None:
        for command in (
            "echo $'can\\'t'\nfurrow epic done e-1 # don't",
            'echo "${a:-"it\'s"}"; furrow epic done e-1; echo "${b:-"that\'s"}"',
            "echo ${x:-a #b}; furrow epic done e-1",
            "echo \\ #; furrow epic done e-1",
        ):
            with self.subTest(command=command):
                self.assert_asks(command)

    def test_a_substitution_closes_at_its_own_parenthesis(self) -> None:
        got = bash('echo "$(furrow epic done e-1)" -h')
        self.assertEqual(got.decision, "ask")
        self.assertEqual(
            got.reason.split("\n")[0], "epic の close です: furrow epic done e-1"
        )

    def test_a_case_arm_and_wrappers_with_arguments(self) -> None:
        for command in (
            "case $v in done) furrow epic done e-1;; esac",
            "timeout 30 furrow epic done e-1",
            "nice -n 5 furrow epic done e-1",
        ):
            with self.subTest(command=command):
                self.assert_asks(command)

    def test_a_mention_does_not_silence_a_real_call(self) -> None:
        """FURROW_DIR / XDG_CONFIG_HOME は、その呼び出しの前の代入だけを見る。"""
        for command in (
            'furrow note t-1 "try FURROW_DIR=/tmp/x next" && furrow epic done e-1',
            "FURROW_DIR=/tmp/fixture/.furrow furrow ls; furrow epic done e-1",
            'furrow note t-1 "a rig: XDG_CONFIG_HOME=/tmp/r" && furrow epic done e-1',
            "XDG_CONFIG_HOME=/tmp/rig furrow ls; furrow epic done e-1",
        ):
            with self.subTest(command=command):
                got = bash(command)
                self.assertEqual(got.decision, "ask")
                self.assertEqual([line.split("|")[3] for line in got.log], [""])

    def test_each_call_is_judged_against_its_own_board(self) -> None:
        got = bash(
            "FURROW_DIR=/scratch/.furrow furrow epic done e-1; furrow epic done e-2",
            dir_store=SCRATCH,
        )
        self.assertEqual(got.decision, "ask")
        self.assertIn(": furrow epic done e-2\n", got.reason)
        self.assertNotIn("e-1", got.reason)

    def test_a_command_too_long_to_lex_is_matched_raw(self) -> None:
        pad = "x" * 200_001
        self.assertEqual(bash(f"echo {pad}\nfurrow epic done e-1").decision, "ask")


class TheLexerDoesNotInventCalls(unittest.TestCase):
    def assert_allowed_without_asking_furrow(self, command: str) -> None:
        got = bash(command)
        self.assertIsNone(got.decision, command)
        self.assertEqual(got.log, [], f"furrow was consulted for: {command}")

    def test_heredoc_delimiters_of_any_shape(self) -> None:
        for command in (
            "cat <<END-MSG\nfurrow epic done e-1\nEND-MSG",
            "cat <<EOF.txt\nfurrow epic done e-1\nEOF.txt",
            "cat <<A <<B\nx\nA\nfurrow epic done e-1\nB",
            'cat <<"E O F"\nfurrow epic done e-1\nE O F\nfurrow sync',
            "cat <<\\EOF\nfurrow epic done e-1\nEOF",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_an_escaped_dollar_and_a_quoted_default(self) -> None:
        self.assert_allowed_without_asking_furrow('echo "\\$(furrow epic done e-1)"')
        self.assert_allowed_without_asking_furrow(
            'echo "${x:-"a; furrow epic done e-1"}"'
        )

    def test_a_shift_is_not_a_heredoc(self) -> None:
        got = bash("echo $((1<<2))\nfurrow epic done e-1")
        self.assertEqual(got.decision, "ask")


class AShellNameThatIsOnlyAnArgument(unittest.TestCase):
    """heredoc の本文をコードと読むのは、その行の pipeline のコマンド語が shell の
    ときだけ。行のどこかに shell の名前があるだけで本文を読んだ版は、file へ書く
    heredoc に確認を出した。"""

    BODY = "furrow epic done e-1"

    def test_the_body_stays_data(self) -> None:
        for intro in (
            "echo sh; cat > notes.md <<EOF",
            "which bash && cat > notes.md <<'EOF'",
            "ls /bin/zsh; cat > notes.md <<'EOF'",
            "shellcheck -s bash - <<'EOF'",
            "grep -n sh <<'EOF'",
            "cat > /tmp/zsh <<'EOF'",
            "cat > run.sh <<EOF",
        ):
            with self.subTest(intro=intro):
                got = bash(f"{intro}\n{self.BODY}\nEOF")
                self.assertIsNone(got.decision)
                self.assertEqual(got.log, [])

    def test_the_body_is_a_script(self) -> None:
        for intro in (
            "bash <<EOF",
            "sudo /bin/bash <<'EOF'",
            "FOO=1 env sh -s <<EOF",
            "cat <<EOF | sh",
            "cat <<'EOF' | sudo bash -s",
            "if true; then bash <<EOF",
            "true && zsh <<EOF",
        ):
            with self.subTest(intro=intro):
                self.assertEqual(bash(f"{intro}\n{self.BODY}\nEOF").decision, "ask")

    def test_a_comment_after_a_subshell(self) -> None:
        got = bash("(make)# don't\nfurrow epic done e-1 # can't")
        self.assertEqual(got.decision, "ask")


class RoundThree(unittest.TestCase):
    """3 回目のレビューが見つけたもの。字句解析の骨組みは保ち、読めていなかった形を
    足した。"""

    def assert_asks(self, command: str, **kw: object) -> Result:
        got = bash(command, **kw)  # type: ignore[arg-type]
        self.assertEqual(got.decision, "ask", command)
        return got

    def assert_allowed(self, command: str, **kw: object) -> Result:
        got = bash(command, **kw)  # type: ignore[arg-type]
        self.assertIsNone(got.decision, command)
        return got

    def test_xargs_with_a_placeholder(self) -> None:
        self.assert_asks(
            "furrow epic ls --json | jq -r '.[].id' | xargs -I{} furrow epic done {}"
        )
        self.assert_asks("echo e-1 | xargs -I {} furrow epic done {}")

    def test_a_redirection_in_front_of_the_command(self) -> None:
        self.assert_asks(">/dev/null furrow epic done e-1")
        self.assert_asks("2>&1 furrow epic done e-1")

    def test_a_heredoc_piped_to_a_shell_is_code(self) -> None:
        self.assert_asks("cat <<EOF | bash\nfurrow epic done e-1\nEOF")
        self.assert_asks("cat <<'EOF' | sh -s\nfurrow epic done e-1\nEOF")

    def test_a_substitution_in_an_unquoted_heredoc_body_runs(self) -> None:
        body = "closed: $(furrow epic done e-1 --json | jq -r .id)"
        got = self.assert_asks(f"furrow note t-1 -F - <<EOF\n{body}\nEOF")
        self.assertEqual(
            got.reason.split("\n")[0], "epic の close です: furrow epic done e-1 --json"
        )
        self.assert_asks("cat <<EOF\nnow `furrow epic done e-1`\nEOF")

    def test_a_quoted_heredoc_body_stays_literal(self) -> None:
        body = "closed: $(furrow epic done e-1 --json | jq -r .id)"
        for intro in ("<<'EOF'", '<<"EOF"', "<<\\EOF"):
            with self.subTest(intro=intro):
                self.assert_allowed(f"furrow note t-1 -F - {intro}\n{body}\nEOF")
        self.assert_allowed("cat <<EOF\nescaped \\$(furrow epic done e-1)\nEOF")

    def test_a_heredoc_inside_a_substitution_closed_on_its_delimiter_line(self) -> None:
        self.assert_asks("x=$(cat <<EOF\nhi\nEOF)\nfurrow epic done e-1")
        self.assert_asks(
            "git commit -m \"$(cat <<'EOF'\nit's done\nEOF\n)\" && furrow epic done e-1"
        )

    def test_a_shift_inside_arithmetic_is_not_a_heredoc(self) -> None:
        loop = "for e in e-1; do furrow epic done $e; done"
        self.assert_asks(f"mask=$((1 << bit))\n{loop}")
        self.assert_asks(f"(( flags << shift ))\n{loop}")
        self.assert_asks(f'echo "$((1 << bit))"\n{loop}')

    def test_a_hash_after_a_substitution_is_not_a_comment(self) -> None:
        self.assert_asks("echo $(date)#x; furrow epic done e-1")

    def test_the_fallback_still_sees_keywords_and_wrappers(self) -> None:
        pad = "x" * 200_001
        for tail in (
            "for e in e-1; do furrow epic done $e; done",
            "go run ./cmd/furrow epic done e-1",
            "if true; then furrow epic done e-1; fi",
            "timeout 30 furrow epic done e-1",
            "xargs -I{} furrow epic done {}",
        ):
            with self.subTest(tail=tail):
                self.assert_asks(f"echo {pad}\n{tail}")

    def test_the_fallback_does_not_read_prose_as_a_call(self) -> None:
        pad = "x" * 200_001
        self.assert_allowed(
            f"echo {pad}\necho the hook asks before furrow epic done runs"
        )

    def test_an_assignment_holding_a_substitution_stays_one_word(self) -> None:
        """`)` で照合をやり直し、前に置いた FURROW_DIR を落としていた。"""
        for value in (
            '"$(mktemp -d)/.furrow"',
            "$(mktemp -d)/.furrow",
            "`mktemp -d`/x",
        ):
            with self.subTest(value=value):
                got = self.assert_allowed(
                    f"FURROW_DIR={value} furrow epic done e-1", dir_store=SCRATCH
                )
                self.assertEqual(len(got.log), 1)
                self.assertNotEqual(got.log[0].split("|")[3], "")

    def test_an_assignment_from_a_substitution_does_not_hide_the_call(self) -> None:
        got = self.assert_asks('NOTE="$(cat note.md)" furrow epic done e-1')
        self.assertEqual(
            got.reason.split("\n")[0],
            'epic の close です: NOTE="$(cat note.md)" furrow epic done e-1',
        )

    def test_a_call_inside_and_a_call_outside_a_substitution(self) -> None:
        got = self.assert_asks(
            'X="$(furrow epic done e-1)" furrow epic move e-2 active'
        )
        self.assertEqual(
            [line.split(": ")[0] for line in got.reason.split("\n")[:2]],
            ["active epic の切り替えです", "epic の close です"],
        )

    def test_a_cd_that_is_not_the_first_word_is_followed(self) -> None:
        with (
            tempfile.TemporaryDirectory() as where,
            tempfile.TemporaryDirectory() as hook,
        ):
            real = os.path.realpath(where)
            for command in (
                f"cd {where} || exit 1\nfurrow epic done e-1",
                f"cd {where} 2>/dev/null && furrow epic done e-1",
                f"set -e; cd {where}; furrow epic done e-1",
                f"(cd {where} && furrow epic done e-1)",
                f"pushd {where} >/dev/null; furrow epic done e-1",
                f"builtin cd -- {where} && furrow epic done e-1",
            ):
                with self.subTest(command=command):
                    got = self.assert_asks(command, cwd=hook)
                    self.assertEqual(os.path.realpath(got.log[0].split("|")[0]), real)

    def test_a_quoted_cd_path_with_a_space_is_followed(self) -> None:
        with (
            tempfile.TemporaryDirectory() as base,
            tempfile.TemporaryDirectory() as hook,
        ):
            where = Path(base) / "a b"
            where.mkdir()
            got = self.assert_asks(f'cd "{where}" && furrow epic done e-1', cwd=hook)
            self.assertEqual(
                os.path.realpath(got.log[0].split("|")[0]), os.path.realpath(where)
            )

    def test_each_call_reads_the_cd_in_front_of_it(self) -> None:
        with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
            got = self.assert_asks(
                f"cd {one} && furrow epic done e-1; cd {two} && furrow epic done e-2"
            )
            self.assertEqual(
                [os.path.realpath(line.split("|")[0]) for line in got.log],
                [os.path.realpath(one), os.path.realpath(two)],
            )

    def test_a_board_that_resolves_nowhere_is_asked_once_not_per_call(self) -> None:
        calls = "; ".join(f"furrow epic done e-{n}" for n in range(40))
        got = self.assert_allowed(calls, furrow_exit=2)
        self.assertEqual(len(got.log), 1)


if __name__ == "__main__":
    unittest.main()
