"""claude-epic-guard: the place a call runs in, and the board furrow reports there."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from claude_epic_guard_harness import (
    BOARD,
    SCRATCH,
    Result,
    bash,
)


class ScopeIsTheBoardFurrowReports(unittest.TestCase):
    def test_a_scratch_board_passes(self) -> None:
        got = bash("furrow epic done e-1", store=SCRATCH)
        self.assertIsNone(got.decision)
        self.assertEqual(len(got.log), 1)

    def test_a_copy_of_the_board_passes(self) -> None:
        self.assertIsNone(
            bash("furrow epic done e-1", store="/private/tmp/copy" + BOARD).decision
        )

    def test_no_board_here_passes(self) -> None:
        self.assertIsNone(bash("furrow epic done e-1", furrow_exit=2).decision)

    def test_furrow_is_asked_with_board_json(self) -> None:
        got = bash("furrow epic done e-1")
        self.assertEqual([line.split("|")[2] for line in got.log], ["board --json"])

    def test_furrow_is_asked_from_the_hook_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as where:
            got = bash("furrow epic done e-1", cwd=where)
            self.assertEqual(got.decision, "ask")
            self.assertEqual(
                os.path.realpath(got.log[0].split("|")[0]), os.path.realpath(where)
            )

    def test_a_leading_absolute_cd_wins_over_the_hook_cwd(self) -> None:
        with (
            tempfile.TemporaryDirectory() as where,
            tempfile.TemporaryDirectory() as elsewhere,
        ):
            for lead in (
                f"cd {where}",
                f'cd "{where}"',
                f"cd '{where}'",
                f"cd -- {where}",
            ):
                with self.subTest(lead=lead):
                    got = bash(f"{lead} && furrow epic done e-1", cwd=elsewhere)
                    self.assertEqual(got.decision, "ask")
                    self.assertEqual(
                        os.path.realpath(got.log[0].split("|")[0]),
                        os.path.realpath(where),
                    )

    def test_a_cd_to_a_missing_directory_is_judged_from_its_ancestor(self) -> None:
        with tempfile.TemporaryDirectory() as where:
            got = bash(f"cd {where}/not/made/yet && furrow epic done e-1", cwd="/")
            self.assertEqual(
                os.path.realpath(got.log[0].split("|")[0]), os.path.realpath(where)
            )

    def test_an_inline_furrow_board_reaches_the_read(self) -> None:
        for spelled in ("/x/.furrow", '"/x/.furrow"', "'/x/.furrow'"):
            with self.subTest(spelled=spelled):
                got = bash(f"FURROW_BOARD={spelled} furrow epic done e-1")
                self.assertEqual(got.log[0].split("|")[1], "/x/.furrow")

    def test_an_inline_furrow_dir_reaches_the_read(self) -> None:
        """FURROW_DIR is first in furrow's discovery order: without it the guard
        asked about a fixture and missed the real board named from elsewhere."""
        for spelled in ("/x/.furrow", '"/x/.furrow"', "'/x/.furrow'"):
            with self.subTest(spelled=spelled):
                got = bash(f"FURROW_DIR={spelled} furrow epic done e-1")
                self.assertEqual(got.log[0].split("|")[3], "/x/.furrow")
                self.assertEqual(got.log[0].split("|")[1], "")

    def test_a_leading_cd_ended_by_a_semicolon_or_a_newline_is_followed(self) -> None:
        with (
            tempfile.TemporaryDirectory() as where,
            tempfile.TemporaryDirectory() as elsewhere,
        ):
            for sep in ("; ", "\n"):
                with self.subTest(sep=sep):
                    got = bash(f"cd {where}{sep}furrow epic done e-1", cwd=elsewhere)
                    self.assertEqual(
                        os.path.realpath(got.log[0].split("|")[0]),
                        os.path.realpath(where),
                    )

    def test_a_command_with_its_own_config_home_passes(self) -> None:
        got = bash("XDG_CONFIG_HOME=/private/tmp/rig furrow epic done e-1")
        self.assertIsNone(got.decision)
        self.assertEqual(got.log, [])


class WhereACallRuns(unittest.TestCase):
    """4 回目のレビューと transcript の再生から。シェルに聞かないと分からない場所への
    cd（`cd "$tmp"`、`cd "$(mktemp -d)"`）の後ろの呼び出しを hook の cwd で判定すると、
    scratch board でのドリルに確認が出る。この機械の transcript では、そういう cd の
    後ろの 27 回は全部ドリルだった。"""

    def where_asked(self, got: Result) -> list[str]:
        return [os.path.realpath(line.split("|")[0]) for line in got.log]

    def test_a_cd_that_needs_the_shell_leaves_the_place_unknown(self) -> None:
        for command in (
            'cd "$(mktemp -d)" && furrow init && furrow epic move e-1 active',
            'tmp=$(mktemp -d); cd "$tmp" && furrow epic move e-1 active',
            "cd $E/a && furrow epic done $EID >/dev/null",
            'cd "$S/work"\nfurrow epic move "$C" someday',
            "cd - && furrow epic done e-1",
            "pushd && furrow epic done e-1",
            "popd; furrow epic done e-1",
        ):
            with self.subTest(command=command):
                got = bash(command)
                self.assertIsNone(got.decision)
                self.assertEqual(got.log, [])

    def test_an_absolute_cd_after_an_unknown_one_is_known_again(self) -> None:
        with tempfile.TemporaryDirectory() as where:
            got = bash(
                f'cd "$T" && furrow epic done e-1; cd {where} && furrow epic done e-2'
            )
            self.assertEqual(got.decision, "ask")
            self.assertNotIn("e-1", got.reason)
            self.assertEqual(self.where_asked(got), [os.path.realpath(where)])

    def test_a_directory_made_by_the_same_command_is_judged_from_its_parent(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as base:
            new = f"{base}/drill/board"
            got = bash(
                f"mkdir -p {new} && cd {new} && furrow init"
                " && furrow epic move e-1 active"
            )
            self.assertEqual(self.where_asked(got), [os.path.realpath(base)])

    def test_relative_moves_are_joined(self) -> None:
        with tempfile.TemporaryDirectory() as base:
            (Path(base) / "a" / "b").mkdir(parents=True)
            real = os.path.realpath(base)
            for moves, want in (
                (f"cd {base} && cd a", f"{real}/a"),
                (f"cd {base}/a; cd b; cd ..", f"{real}/a"),
                (f"cd {base}/a/b && cd ../..", real),
            ):
                with self.subTest(moves=moves):
                    got = bash(f"{moves} && furrow epic done e-1")
                    self.assertEqual(self.where_asked(got), [want])

    def test_a_cd_target_is_read_through_a_variable_the_command_assigns(self) -> None:
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as where,
        ):
            real = os.path.realpath(where)
            for command in (
                f'S={where}; cd "$S" || exit 1; furrow epic done e-1',
                f'B={where}; S="$B/not-made"; cd "${{S}}" && furrow epic done e-1',
                f"export REPO='{where}'\ncd $REPO && furrow epic done e-1",
            ):
                with self.subTest(command=command):
                    got = bash(command, cwd=hook)
                    self.assertEqual(got.decision, "ask")
                    self.assertEqual(self.where_asked(got), [real])

    def test_a_case_arm_does_not_end_the_cd_in_front_of_it(self) -> None:
        """drill の定型。case の `)` を group の閉じと数えると cd を捨て、hook の cwd で
        判定して scratch board に確認を出した（transcript の再生で 6 回）。"""
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as where,
        ):
            got = bash(
                f'S={where}; cd "$S" || exit 1\n'
                'case "$Q" in "$S"/*|/private"$S"/*) ;; *) echo ABORT; exit 1;; esac\n'
                'furrow epic move "$A" active >/dev/null 2>&1',
                cwd=hook,
            )
            self.assertEqual(self.where_asked(got), [os.path.realpath(where)])

    def test_a_call_in_a_case_arm_is_a_call(self) -> None:
        got = bash(
            "case $v in close) furrow epic done e-1 ;; *) furrow epic ls ;; esac"
        )
        self.assertEqual(got.decision, "ask")
        self.assertEqual(
            got.reason.split("\n")[0], "epic の close です: furrow epic done e-1"
        )

    def test_home_is_a_known_place(self) -> None:
        got = bash(
            "cd && furrow epic done e-1; cd ~ && furrow epic done e-2;"
            ' cd "$HOME" && furrow epic done e-3'
        )
        self.assertEqual(len(set(self.where_asked(got))), 1)
        self.assertIn("e-3", got.reason)
        self.assertEqual(got.decision, "ask")

    def test_a_cd_that_ended_with_its_subshell_is_not_followed(self) -> None:
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as away,
        ):
            for command in (
                f"(cd {away} && ls) && furrow epic done e-1",
                f"( cd {away} && true ); furrow epic move e-1 active",
                f"pushd {away} && popd && furrow epic done e-1",
                f"pushd {away} >/dev/null; ls; popd >/dev/null; furrow epic done e-1",
            ):
                with self.subTest(command=command):
                    got = bash(command, cwd=hook)
                    self.assertEqual(got.decision, "ask")
                    self.assertEqual(self.where_asked(got), [os.path.realpath(hook)])

    def test_a_cd_behind_a_keyword_is_followed(self) -> None:
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as where,
        ):
            got = bash(f"if cd {where}; then furrow epic done e-1; fi", cwd=hook)
            self.assertEqual(self.where_asked(got), [os.path.realpath(where)])

    def test_places_already_read_are_not_read_again(self) -> None:
        with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
            calls = "; ".join(
                f"cd {one if n % 2 else two} && furrow epic done e-{n}"
                for n in range(40)
            )
            got = bash(calls)
            self.assertEqual(got.decision, "ask")
            self.assertEqual(len(got.log), 2)


class RoundFive(unittest.TestCase):
    """5 回目のレビュー（4 回目の直しだけを見せた）が見つけたもの。"""

    BODY = "furrow epic done e-1"

    def where_asked(self, got: Result) -> list[str]:
        return [os.path.realpath(line.split("|")[0]) for line in got.log]

    def test_a_shell_heredoc_stays_code_whatever_follows_on_the_line(self) -> None:
        """`2>&1` の & や後ろの && ; で shell の印を消し、本文を隠していた。"""
        for intro in (
            "bash <<'EOF' 2>&1 | tail -20",
            "bash <<'EOF' 2>&1 | pare",
            "bash <<'EOF' && echo ok",
            "bash <<'EOF'; echo ok",
            "bash -s <<'EOF' > /tmp/out.txt 2>&1",
            "bash <<EOF &>/dev/null",
            "cat <<EOF | bash 2>&1 | tail",
            "cat <<EOF | grep -v x | sh",
        ):
            with self.subTest(intro=intro):
                self.assertEqual(bash(f"{intro}\n{self.BODY}\nEOF").decision, "ask")

    def test_a_shell_after_the_pipeline_does_not_claim_the_heredoc(self) -> None:
        for intro in (
            "cat > n.md <<EOF; bash -n x.sh",
            "cat > n.md <<EOF || sh -c :",
            "cat > /tmp/x.md <<'EOF' && sh scripts/check.sh",
            "cat > n.md <<EOF & bash x.sh",
            "bash x.sh | cat > n.md <<EOF",
        ):
            with self.subTest(intro=intro):
                got = bash(f"{intro}\n{self.BODY}\nEOF")
                self.assertIsNone(got.decision)
                self.assertEqual(got.log, [])

    def test_a_drill_with_many_moves_still_passes(self) -> None:
        hops = "; ".join(["cd a", "cd ..", "cd b", "cd .."] * 3)
        got = bash(
            f'S=$(mktemp -d); cd "$S"; mkdir a b; {hops}; furrow init && {self.BODY}'
        )
        self.assertIsNone(got.decision)
        self.assertEqual(got.log, [])

    def test_a_cd_inside_a_substitution_moves_the_calls_inside_it_only(self) -> None:
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as where,
        ):
            inside = bash(f"x=$(cd {where} && {self.BODY})", cwd=hook)
            self.assertEqual(self.where_asked(inside), [os.path.realpath(where)])
            after = bash(f"x=$(cd {where} && pwd); {self.BODY}", cwd=hook)
            self.assertEqual(self.where_asked(after), [os.path.realpath(hook)])
            both = bash(f'cd {where}; x="$({self.BODY})"', cwd=hook)
            self.assertEqual(self.where_asked(both), [os.path.realpath(where)])

    def test_cd_targets_as_sessions_write_them(self) -> None:
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as base,
        ):
            (Path(base) / "repo").mkdir()
            real = os.path.realpath(base) + "/repo"
            for move in (
                f'cd "{base}"/repo',
                f'R={base}; cd "$R"/repo',
                f"cd -P {base}/repo",
                f"cd -L -- {base}/repo",
            ):
                with self.subTest(move=move):
                    got = bash(f"{move} && {self.BODY}", cwd=hook)
                    self.assertEqual(self.where_asked(got), [real])

    def test_a_case_arm_inside_a_group_does_not_end_the_cd(self) -> None:
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as where,
        ):
            got = bash(
                f"(cd {where}; case $x in a) echo;; (b) echo;; esac; {self.BODY})",
                cwd=hook,
            )
            self.assertEqual(self.where_asked(got), [os.path.realpath(where)])

    def test_a_hash_after_a_process_substitution_is_not_a_comment(self) -> None:
        self.assertEqual(bash(f"cat <(echo a)#x; {self.BODY}").decision, "ask")
        self.assertEqual(bash(f"diff <({self.BODY}) /dev/null").decision, "ask")

    def test_popd_brings_back_an_unknown_place_as_unknown(self) -> None:
        got = bash(f'cd "$tmp"; pushd sub; popd; {self.BODY}')
        self.assertIsNone(got.decision)
        self.assertEqual(got.log, [])

    def test_a_marker_character_in_the_command_is_plain_text(self) -> None:
        self.assertIsNone(bash(f"echo x\u0001{self.BODY}").decision)
        with tempfile.TemporaryDirectory() as hook:
            got = bash(f"echo x\u0001cd /private/tmp ; {self.BODY}", cwd=hook)
            self.assertEqual(self.where_asked(got), [os.path.realpath(hook)])


class RoundSix(unittest.TestCase):
    """6 回目のレビュー（5 回目の直しだけを見せた）が見つけた、その直し自身の後退。
    括弧は数えるのではなく対応づける。置換（`$( )`、`<( )`、バッククォート）は
    それ自身のコマンド列で、外の pipeline の shell の印を引き継がない。"""

    BODY = "furrow epic done e-1"

    def where_asked(self, got: Result) -> list[str]:
        return [os.path.realpath(line.split("|")[0]) for line in got.log]

    def test_a_group_closed_right_after_esac_ends_its_cd(self) -> None:
        """`esac)` の `)` を case の pattern の終わりと読み、subshell を
        閉じなかった。"""
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as away,
        ):
            group = f"(cd {away}; case $x in a) :;; esac)"
            for command in (
                f"{group}; {self.BODY}",
                f"{group} && {self.BODY}",
                f"{group}\n{self.BODY}",
                f"for i in 1; do {group}; done; {self.BODY}",
            ):
                with self.subTest(command=command):
                    got = bash(command, cwd=hook)
                    self.assertEqual(self.where_asked(got), [os.path.realpath(hook)])

    def test_a_cd_in_a_closed_substitution_does_not_reach_a_later_group(self) -> None:
        """閉じた括弧と開いた括弧の数を比べるだけだと、後ろの group の `(` が前の
        `$( )` の `)` を打ち消し、終わった cd を後ろの呼び出しに効かせた。"""
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as away,
        ):
            for command in (
                f"x=$(cd {away}; pwd); (echo; {self.BODY})",
                f"x=$(cd {away}; pwd); y=$(echo; {self.BODY})",
                f"V=$(cd {away} && git describe 2>/dev/null)\n"
                f'if [ -n "$V" ]; then (set -x; {self.BODY}); fi',
                f'ROOT=$(cd "$S" && pwd); if [ -d x ]; then (echo; {self.BODY}); fi',
                f"x=`echo; cd {away}; pwd`; {self.BODY}",
            ):
                with self.subTest(command=command):
                    got = bash(command, cwd=hook)
                    self.assertEqual(got.decision, "ask")
                    self.assertEqual(self.where_asked(got), [os.path.realpath(hook)])

    def test_a_cd_still_reaches_the_groups_opened_after_it(self) -> None:
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as where,
        ):
            for command in (
                f"(cd {where}; (echo; ({self.BODY})))",
                f"cd {where}; x=$(echo; {self.BODY})",
                f"x=`cd {where} && {self.BODY}`",
            ):
                with self.subTest(command=command):
                    got = bash(command, cwd=hook)
                    self.assertEqual(self.where_asked(got), [os.path.realpath(where)])

    def test_a_cd_target_holding_a_substitution_needs_the_shell(self) -> None:
        """置換の中の `cd "$(dirname "$0")"` を、target の無い cd（= HOME）と
        読んでいた。"""
        idiom = 'ROOT=$(cd "$(dirname "$0")" && pwd)'
        with tempfile.TemporaryDirectory() as hook:
            for command in (
                f"{idiom}\nout=$(set -x; {self.BODY} 2>&1)",
                f"bash <<'EOF'\n{idiom}\n(\n  {self.BODY}\n)\nEOF",
            ):
                with self.subTest(command=command):
                    got = bash(command, cwd=hook)
                    self.assertEqual(self.where_asked(got), [os.path.realpath(hook)])
            inside = bash(f'x=$(cd "$(mktemp -d)" && {self.BODY})', cwd=hook)
            self.assertIsNone(inside.decision)
            self.assertEqual(inside.log, [])

    def test_a_substitution_is_a_command_list_of_its_own(self) -> None:
        heredoc = f"<<'EOF'\n{self.BODY}\nEOF\n"
        for command in (
            f"diff <(bash {heredoc}) expected.txt",
            f'while read -r l; do echo "$l"; done < <(bash {heredoc})',
            f"cat <(sh {heredoc})",
            f"echo $(bash {heredoc})",
            f'X="$(mktemp -d)/x" bash {heredoc}',
            f"cat <<'EOF' | sed \"s/@/$(id -u; true)/\" | bash\n{self.BODY}\nEOF",
        ):
            with self.subTest(command=command):
                self.assertEqual(bash(command).decision, "ask")
        for command in (
            f"bash x.sh <(cat {heredoc})",
            f"sh check.sh <(cat {heredoc}) | tail",
            f'bash scripts/x.sh "$(cat {heredoc})"',
            f"cat <<'EOF' > \"$(bash ./where.sh)/n.md\"\n{self.BODY}\nEOF",
        ):
            with self.subTest(command=command):
                got = bash(command)
                self.assertIsNone(got.decision)
                self.assertEqual(got.log, [])

    def test_a_pipe_or_a_redirection_spelled_with_two_characters(self) -> None:
        """`|&` は pipe、`>|` は redirection。どちらも pipeline を終わらせない。"""
        for intro in ("cat <<'EOF' |& bash", "bash >| /tmp/log <<'EOF'"):
            with self.subTest(intro=intro):
                self.assertEqual(bash(f"{intro}\n{self.BODY}\nEOF").decision, "ask")

    def test_two_heredocs_on_a_line_are_read_in_their_order(self) -> None:
        intro = "cat > n.md <<'B'; bash <<'A'"
        data_first = bash(f"{intro}\n{self.BODY}\nB\necho hi\nA")
        self.assertIsNone(data_first.decision)
        self.assertEqual(data_first.log, [])
        self.assertEqual(bash(f"{intro}\ntext\nB\n{self.BODY}\nA").decision, "ask")

    def test_pushd_n_is_not_followed_to_its_argument(self) -> None:
        """`pushd -n S` は移動しない。hook は `-n` を target と読むので S へは行かず、
        その名前の directory が無ければ hook の cwd で判定する（option として
        読んでいるわけではない）。"""
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as away,
        ):
            got = bash(f"pushd -n {away} >/dev/null; {self.BODY}", cwd=hook)
            self.assertEqual(self.where_asked(got), [os.path.realpath(hook)])

    def test_a_cd_closed_by_a_backtick_leaves_the_next_substitution_alone(
        self,
    ) -> None:
        """7 回目のレビュー。cd の target にバッククォートを含めると、閉じの
        バッククォートの後ろ（inner view では隠した文字で、区切りではない）まで
        target が伸び、次の置換の cd を飲み込んだ。"""
        with (
            tempfile.TemporaryDirectory() as hook,
            tempfile.TemporaryDirectory() as where,
        ):
            got = bash(f"a=`cd /tmp`; b=$(cd {where} && {self.BODY})", cwd=hook)
            self.assertEqual(self.where_asked(got), [os.path.realpath(where)])


if __name__ == "__main__":
    unittest.main()
