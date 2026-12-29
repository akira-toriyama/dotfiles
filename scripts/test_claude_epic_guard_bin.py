"""claude-epic-guard: the calls that put a task into the lane `bin`."""

from __future__ import annotations

import unittest

from claude_epic_guard_harness import (
    SCRATCH,
    bash,
)

BIN = "task を bin に入れる操作です: "


class AsksBeforeAMoveIntoBin(unittest.TestCase):
    """The three ways into the lane bin (user decision 2026-12-01, projects
    t-021m): a move whose last positional argument is bin, and a set or an add
    whose --lane is bin."""

    def test_the_three_commands_ask_and_are_named(self) -> None:
        for command in (
            "furrow move t-1 bin",
            "furrow set t-1 --lane bin",
            'furrow add "an idea" --lane bin -e e-1',
        ):
            with self.subTest(command=command):
                got = bash(command)
                self.assertEqual(got.decision, "ask")
                self.assertEqual(got.reason.split("\n")[0], BIN + command)

    def test_spellings_of_the_lane(self) -> None:
        for command in (
            "furrow move t-1 t-2 t-3 bin",
            "furrow move t-1 bin --json",
            "furrow move t-1 'bin'",
            "furrow set t-1 --start +1d --lane bin",
            'furrow add "an idea" --start 2026-12-30 --lane bin',
            'furrow move t-1 "bin"',
            "furrow move -- t-1 bin",
            'furrow move t-1 bin --note "rejected on 2026-12-02"',
            'furrow move --note "rejected on 2026-12-02" t-1 bin',
            "furrow move t-1 bin --note -",
            "furrow move t-1 bin >/dev/null",
            "furrow move t-1 bin > out.json",
            "furrow move t-1 bin # rejected on 2026-12-02",
            "furrow set t-1 t-2 --lane bin",
            "furrow set t-1 --lane=bin",
            "furrow set t-1 --lane='bin'",
            "furrow set t-1 '--lane' bin",
            "furrow set t-1 --lane icebox --lane bin",
            "furrow set t-1 --due-shift -1d --lane bin",
            'furrow set t-1 --lane bin --note "a duplicate of t-2"',
            'furrow set t-1 --note "a duplicate of t-2" --lane bin',
            "furrow add --batch ideas.ndjson --lane bin",
            "furrow set t-1 --meta size=3 --lane bin",
            "furrow set t-1 --rm-meta size --lane bin",
            'furrow add "an idea" --meta size=3 --lane bin',
        ):
            with self.subTest(command=command):
                self.assertEqual(bash(command).decision, "ask")

    def test_a_selection_applied_with_yes(self) -> None:
        for command in (
            "furrow move -q 'lane:icebox label:stale' bin --yes",
            "furrow move -q 'repo:glyph' --all-repos bin --yes",
            "furrow set -q 'epic:e-1' --lane bin --yes",
            "furrow set --query='epic:e-1' --lane bin --yes=true",
            "furrow set -q 'epic:e-1' --meta size=3 --lane bin --yes",
            "furrow set -q 'epic:e-1' --rm-meta size --lane bin --yes",
        ):
            with self.subTest(command=command):
                self.assertEqual(bash(command).decision, "ask")

    def test_command_positions_and_binaries(self) -> None:
        for command in (
            "furrow sync && furrow move t-1 bin && furrow sync",
            "out=$(furrow move t-1 bin --json)",
            "xargs -I{} furrow move {} bin",
            "bash <<EOF\nfurrow move t-1 bin\nEOF",
            "go run ./cmd/furrow move t-1 bin",
            "/etc/profiles/per-user/tommy/bin/furrow set t-1 --lane bin",
            "furrow --json move t-1 bin",
        ):
            with self.subTest(command=command):
                self.assertEqual(bash(command).decision, "ask")

    def test_flags_in_front_of_the_verb(self) -> None:
        """Missed before: only `--name=value` was read there. furrow looks for its
        verb first, and skips the word behind each flag, a switch included."""
        for command in (
            "furrow --lane bin set t-1",
            "furrow --note why move t-1 bin",
            'furrow --lane bin add "an idea"',
            "furrow --json --note 'why now' move t-1 bin",
            "furrow -p 5 --lane bin set t-1",
            "furrow -p5 --lane bin set t-1",
            "furrow -q 'id:t-1' move bin --yes",
            "furrow -q-label:a=b --yes=true move bin",
            "furrow --note move move t-1 bin",
            "furrow --clear-due t-1 set --lane bin",
            "furrow --draft x add --lane bin",
        ):
            with self.subTest(command=command):
                got = bash(command)
                self.assertEqual(got.decision, "ask")
                self.assertEqual(got.reason.split("\n")[0], BIN + command)

    def test_every_decision_of_the_command_is_named(self) -> None:
        got = bash("furrow epic done e-1 && furrow move t-1 t-2 bin")
        self.assertEqual(
            got.reason.split("\n")[:2],
            [
                "epic の close です: furrow epic done e-1",
                BIN + "furrow move t-1 t-2 bin",
            ],
        )

    def test_a_subagent_is_denied(self) -> None:
        got = bash("furrow move t-1 bin", agent="a1b2c3")
        self.assertEqual(got.decision, "deny")
        self.assertIn("furrow move t-1 bin", got.reason)
        self.assertIn("task を bin に移すこと", got.reason)
        self.assertIn("親 session", got.reason)

    def test_a_scratch_board_passes(self) -> None:
        got = bash("furrow move t-1 bin", store=SCRATCH)
        self.assertIsNone(got.decision)
        self.assertEqual(len(got.log), 1)


class AllowsEveryOtherLane(unittest.TestCase):
    def assert_allowed_without_asking_furrow(self, command: str) -> None:
        got = bash(command)
        self.assertIsNone(got.decision, command)
        self.assertEqual(got.proc.stdout, "")
        self.assertEqual(got.log, [], f"furrow was consulted for: {command}")

    def test_flags_in_front_of_the_verb(self) -> None:
        for command in (
            "furrow --lane ready set t-1",
            "furrow --lane bin --lane ready set t-1",
            "furrow --note bin move t-1 ready",
            "furrow --note why add bin --lane ready",
            "furrow --lane bin ls",
            "furrow --json note move t-1 bin",
            "furrow --note move t-1 bin",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_other_lanes_and_the_way_out_of_bin(self) -> None:
        for command in (
            "furrow move t-1 icebox",
            "furrow move t-1 backlog",
            "furrow set t-1 --lane icebox",
            "furrow set t-1 --lane backlog",
            'furrow add "an idea" --lane icebox -e e-1',
            "furrow done t-1",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_a_bin_that_is_not_the_lane(self) -> None:
        for command in (
            "furrow set t-1 -e bin",
            "furrow set t-1 --add-label bin",
            "furrow set t-1 --lane backlog --add-label bin",
            "furrow set t-1 --lane backlog --note bin",
            "furrow set t-1 --title bin",
            "furrow move t-1 icebox --note bin",
            "furrow add bin --lane backlog",
            "furrow add -- --lane bin",
            "furrow set t-1 --meta --lane=bin",
            "furrow add x --meta --lane=bin",
            "furrow set --meta size=3 --lane bin",
            "furrow add --meta size=3 --lane bin",
            "furrow move bin icebox",
            "furrow move t-1 icebox # not bin",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_reads_that_name_bin(self) -> None:
        for command in (
            "furrow ls --lane bin",
            "furrow ls --lane bin --json | jq length",
            "furrow search bin",
            "furrow sync && ls ~/.local/bin",
            "furrow move t-1 bin --help",
            "furrow move t-1 bin -h",
            "furrow set t-1 --lane bin --help",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_a_lane_spelled_the_way_furrow_v11_refuses(self) -> None:
        """furrow v10 took these; v11 exits 2 on each and writes nothing
        (measured 2026-12-20 with furrow v11 da1de584 on a copy of the
        board)."""
        for command in (
            "furrow set t-1 -s bin",
            "furrow set t-1 --status=bin",
            'furrow add "an idea" -s bin',
            "furrow move t-1 bin --expect-updated 2026-12-02T10:00:00+09:00",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_a_selection_without_yes_only_previews(self) -> None:
        for command in (
            "furrow move -q 'lane:icebox' bin",
            "furrow move -q 'repo:glyph' --all-repos bin",
            "furrow move --query='lane:icebox' bin",
            "furrow set -q 'epic:e-1' --lane bin",
            "furrow set -q 'epic:e-1' --lane bin --yes=false",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_a_move_without_a_task_writes_nothing(self) -> None:
        for command in ("furrow move bin", "furrow move -- bin"):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_a_lane_the_shell_supplies_is_not_read(self) -> None:
        for command in ('furrow move t-1 "$LANE"', "furrow set t-1 --lane ${LANE}"):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_text_that_only_mentions_a_move(self) -> None:
        for command in (
            "git commit -m 'furrow move t-1 bin'",
            'furrow note t-1 "applied for: furrow move t-1 bin"',
            "furrow note t-1 furrow move t-2 bin",
            "echo furrow move t-1 bin",
            "printf furrow set t-1 --lane bin",
            "grep -rn 'furrow move .* bin' docs",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)

    def test_projects_repo_retire_is_not_asked_about(self) -> None:
        """retire moves an archived repo's open tasks into bin through a
        script, and the hook sees only the line that runs the script.
        Archiving the repo was the human's decision; --force, for a repo
        without the archived mark, is the human's call (projects CLAUDE.md,
        section 2)."""
        for command in (
            "projects repo retire akira-toriyama/vista",
            "scripts/projects_cli.py repo retire akira-toriyama/vista --force",
        ):
            with self.subTest(command=command):
                self.assert_allowed_without_asking_furrow(command)


CHECKOUT = "/Volumes/workspace/github.com/akira-toriyama/furrow"


class BinRoundOne(unittest.TestCase):
    """The first adversarial review of the bin half (2026-12-02). The Bash
    tool runs zsh here, and furrow's flags are read as pflag reads them;
    every furrow behaviour below was measured on a scratch board."""

    def test_moves_it_missed_now_ask(self) -> None:
        for command in (
            'furrow note t-1 "x" && { furrow move t-1 bin }',
            "{ furrow move t-1 bin}",
            "for t (t-1 t-2) { furrow move $t bin }",
            "go run ./cmd/furrow/ move t-1 bin",
            "go run ./cmd/furrow/ epic done e-1",
            "/usr/bin/time -h furrow move t-1 bin",
            "furrow set t-1 --lane bin --add-label -h",
            "furrow add --lane bin -- --help",
            "furrow move -q 'id:t-1' bin --yes=1",
            "furrow move -q 'label:stale' bin --yes=T",
            "furrow move t-1 $'bin'",
            "furrow move t-1 ''bin",
            "furrow set t-1 --lane $'bin'",
            'furrow set t-1 --lane="bin"',
            "furrow move t-1 bin >! out.json",
            "furrow move t-1 bin --json >>! log",
            "furrow move t-1 bin {fd}>log",
            "furrow move t-1 bin &> log",
            "furrow set t-1 2>&1 --lane bin",
            "furrow set t-1 --lane >/dev/null bin",
            "furrow move t-1 t-2 \\\n  bin",
            'furrow add "t" --body -- --lane bin',
        ):
            with self.subTest(command=command):
                self.assertEqual(bash(command).decision, "ask")

    def test_writes_furrow_refuses_or_previews_pass(self) -> None:
        for command in (
            "furrow move -q 'label:stale' bin --yes --yes=false",
            "furrow move -q 'id:t-1' t-1 bin --yes",
            "furrow set -q 'id:t-1' t-1 --lane bin --yes",
            "furrow move t-1 bin -",
            "furrow set t-1 --lane bin --help=true",
            "furrow set t-1 -h --lane bin",
            "furrow set t-1 --lane bin 2>&1 --lane icebox",
            "furrow set --lane bin",
            "furrow add --body -- --lane bin",
        ):
            with self.subTest(command=command):
                self.assertIsNone(bash(command).decision)

    def test_a_wrapper_argument_ending_in_furrow_is_skipped(self) -> None:
        """Round two: refusing every word that ends in /furrow as a wrapper
        word lost these. A path-prefixed furrow therefore stays a wrapper
        word, and `~/.local/bin/furrow note <id> furrow move …` is asked about
        (declared in the header)."""
        for command in (
            f"go -C {CHECKOUT} run ./cmd/furrow epic done e-1",
            "env -C ../furrow/ go run ./cmd/furrow epic move e-1 active",
            f"go -C {CHECKOUT} run ./cmd/furrow move t-1 bin",
        ):
            with self.subTest(command=command):
                self.assertEqual(bash(command).decision, "ask")

    def test_a_lane_the_substring_check_cannot_see_passes(self) -> None:
        """Declared blind spot: b, i, n are not adjacent in the text."""
        for command in ("furrow move t-1 b\\in", 'furrow move t-1 "b"in'):
            with self.subTest(command=command):
                self.assertIsNone(bash(command).decision)


class BinRoundTwo(unittest.TestCase):
    """The check of the first fix (2026-12-02), measured the same way."""

    def test_a_move_inside_a_substitution_reads_past_a_nested_one(self) -> None:
        for command in (
            "X=$(furrow set t-1 --note "
            "\"$(furrow show t-1 --json | jq -r '.title')\" --lane bin --json)",
            'OUT=$(furrow move t-1 --note "$(date -u +%FT%TZ)" bin 2>&1)',
            "x=$(furrow move $(furrow ls -q 'id:t-1' --json | jq -r '.[].id') bin)",
            'NEW=$(furrow add "t" --json --body '
            "\"$(cat <<'EOF'\nbody\nEOF\n)\" --lane bin)",
            'furrow add --body-file <(echo body) "Title" --lane bin',
            "furrow --lane=bin set t-1",
            "furrow epic --json done e-1",
        ):
            with self.subTest(command=command):
                self.assertEqual(bash(command).decision, "ask")

    def test_writes_furrow_refuses_pass(self) -> None:
        for command in (
            "furrow move t-1 bin --yes",
            "furrow set t-1 --lane bin --yes",
            "furrow set t-1 --lane bin -hp 5",
            "furrow add -he x --lane bin",
            "furrow -h move t-1 bin",
            "furrow set t-1 --lane bin --note",
            "furrow add x --lane bin --batch",
            "furrow set t-1 --start --lane bin",
            "furrow add --start +1d --lane bin",
        ):
            with self.subTest(command=command):
                self.assertIsNone(bash(command).decision)


if __name__ == "__main__":
    unittest.main()
