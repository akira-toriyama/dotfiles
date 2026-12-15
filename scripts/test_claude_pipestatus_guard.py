"""Verdicts of claude-pipestatus-guard.

The guard refuses a Bash call in which zsh would expand bash's PIPESTATUS, and
lets through every call in which the name reaches bash, or nobody, unexpanded.
Each case is a shape taken from the transcripts the guard was replayed over
(its header has the counts), cut down to the part that decides the verdict.
"""

from __future__ import annotations

import json
import os
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-pipestatus-guard"


def run_guard(stdin: str, shell: str = "/bin/zsh") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT)],
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": os.environ["PATH"], "SHELL": shell},
    )


def bash_call(command: str) -> str:
    return json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})


def verdict(p: subprocess.CompletedProcess[str]) -> str | None:
    """The hook's decision; None when it printed nothing, which allows."""
    if not p.stdout:
        return None
    decision = json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"]
    assert isinstance(decision, str)
    return decision


class Refuses(unittest.TestCase):
    def refused(self, command: str) -> None:
        p = run_guard(bash_call(command))
        self.assertEqual(p.returncode, 0, command)
        self.assertEqual(verdict(p), "deny", command)
        reason = json.loads(p.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("${pipestatus[1]}", reason)
        self.assertIn("<<'EOF'", reason)

    def test_the_common_shape(self) -> None:
        self.refused('./package.sh 2>&1 | tail -6; echo "exit=${PIPESTATUS[0]}"')

    def test_a_later_stage_and_the_whole_array(self) -> None:
        self.refused('a | b | c; echo "rc=${PIPESTATUS[1]}"')
        self.refused('a | b; echo "all: ${PIPESTATUS[*]}"')

    def test_outside_any_quotes(self) -> None:
        self.refused("make 2>&1 | tail -4; rc=${PIPESTATUS[0]}")
        self.refused("a | b; echo $PIPESTATUS")

    def test_as_the_fallback_of_the_zsh_spelling(self) -> None:
        self.refused('a | b; echo "rc=${pipestatus[1]:-${PIPESTATUS[0]}}"')

    def test_inside_a_command_substitution_in_double_quotes(self) -> None:
        self.refused('echo "last: $(a | tail -1; echo ${PIPESTATUS[0]})"')

    def test_after_a_double_quoted_apostrophe(self) -> None:
        self.refused('echo "don\'t stop"; a | b; echo "rc=${PIPESTATUS[0]}"')

    def test_after_a_comment_with_an_apostrophe(self) -> None:
        self.refused('# don\'t trust $?\na | b; echo "rc=${PIPESTATUS[0]}"')

    def test_after_a_quoted_heredoc_has_ended(self) -> None:
        self.refused(
            "python3 - <<'EOF'\nprint('it''s fine')\nEOF\n"
            'make lint 2>&1 | tail -40; echo "make exit ${PIPESTATUS[0]}"'
        )

    def test_on_the_line_that_opens_a_heredoc(self) -> None:
        self.refused("a | b; cat <<'EOF' > \"$d/${PIPESTATUS[0]}\"\nbody\nEOF")

    def test_in_a_heredoc_that_zsh_expands(self) -> None:
        self.refused("cat > run.sh <<EOF\na | b; echo rc=${PIPESTATUS[0]}\nEOF")

    def test_after_a_shift_that_is_not_a_heredoc(self) -> None:
        self.refused('n=$((1 << 4))\na | b; echo "rc=${PIPESTATUS[0]}"')


class Allows(unittest.TestCase):
    def allowed(self, command: str) -> None:
        p = run_guard(bash_call(command))
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""), command)

    def test_the_zsh_spelling(self) -> None:
        self.allowed('a | b; echo "rc=${pipestatus[1]}"')

    def test_a_single_quoted_argument_for_bash(self) -> None:
        self.allowed("bash -c 'a | head -1; echo ${PIPESTATUS[0]}'")
        self.allowed(
            "docker run --rm img bash -c '\nt | tail; echo \"rc=${PIPESTATUS[0]}\"\n'"
        )

    def test_an_escaped_reference_in_double_quotes(self) -> None:
        self.allowed('bash -c "a | head -1; echo exit=\\${PIPESTATUS[0]}"')

    def test_single_quotes_inside_a_substitution_inside_double_quotes(self) -> None:
        self.allowed("echo \"raw: $(bash -c 'a | head -1; echo ${PIPESTATUS[0]}')\"")

    def test_a_script_written_through_a_quoted_heredoc(self) -> None:
        self.allowed(
            "cat > run.sh <<'EOF'\n#!/bin/bash\n# it's bash\n"
            'a | b; echo "rc=${PIPESTATUS[0]}"\nEOF\nbash run.sh'
        )
        self.allowed('cat > run.sh <<\\EOF\necho "${PIPESTATUS[0]}"\nEOF')
        self.allowed('bash <<-"EOF"\n\ta | b; echo "${PIPESTATUS[0]}"\n\tEOF')

    def test_an_escaped_reference_in_a_heredoc_that_zsh_expands(self) -> None:
        self.allowed(
            'cat > run.sh <<EOF\n$1 | sed x; echo "rc=\\${PIPESTATUS[0]}"\nEOF'
        )

    def test_the_second_of_two_heredocs_on_one_line(self) -> None:
        self.allowed("cat <<'A' <<'B'\none\nA\necho ${PIPESTATUS[0]}\nB")

    def test_a_bare_mention(self) -> None:
        self.allowed("grep -rn PIPESTATUS scripts/")
        self.allowed("git commit -m 'refuse ${PIPESTATUS[0]} in zsh'")

    def test_the_escape_marker(self) -> None:
        self.allowed('CLAUDE_ALLOW_PIPESTATUS=1 a | b; echo "${PIPESTATUS[0]}"')

    def test_a_shell_that_is_not_zsh(self) -> None:
        p = run_guard(bash_call('a | b; echo "${PIPESTATUS[0]}"'), shell="/bin/bash")
        self.assertEqual((p.returncode, verdict(p)), (0, None))

    def test_another_tool(self) -> None:
        p = run_guard(
            json.dumps(
                {"tool_name": "Write", "tool_input": {"content": "${PIPESTATUS[0]}"}}
            )
        )
        self.assertEqual((p.returncode, verdict(p)), (0, None))

    def test_input_that_is_not_json(self) -> None:
        p = run_guard("PIPESTATUS but not json")
        self.assertEqual((p.returncode, verdict(p)), (0, None))


if __name__ == "__main__":
    unittest.main()
