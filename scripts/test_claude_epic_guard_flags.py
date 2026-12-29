"""claude-epic-guard: its lists of the flags of furrow, against `furrow --help`.

The guard reads the words of a furrow call, so it must know which flags take the next
word as their value. While `--meta` was missing from its lists, `furrow set -q <query>
--meta k=v --lane bin --yes` moved every task of the query into bin without a dialog
(measured with a build of furrow v12, projects t-3ykp). In front of the verb every flag
takes the next word, except the switches of furrow itself, so the guard lists those too.

This file runs the real furrow, and fails without it: a skip would hide that nothing was
compared. CI installs the release that task-lane.yml pins, so a new flag fails the pull
request that moves the pin.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from dataclasses import dataclass, field

from claude_epic_guard_harness import SCRIPT

VERBS = ("move", "set", "add", "epic move", "epic done", "epic add")

# A line of the flags in a --help: `  -q, --query stringArray   text` takes a value, and
# `      --yes[=true|false]   text` is a switch.
FLAG = re.compile(
    r" +(?:(?P<short>-[A-Za-z]), )?(?P<name>--[a-z][a-z-]*)"
    r"(?:(?P<switch>\[=true\|false\])| \S+)  +\S.*"
)

# Where the guard holds its lists.
MOVE_SET_ADD = re.compile(
    r'if \$verb == "move" then (\[[^]]*\])\s*'
    r'elif \$verb == "set" then\s*(\[[^]]*\])\s*else\s*(\[[^]]*\])'
)
EPIC_ADD_OR_OTHER = re.compile(
    r'read_args\(if \$verb == "add"\s*then (\[[^]]*\])\s*else (\[[^]]*\]) end\)'
)
SHORT = re.compile(r'(\{"-[a-z]": [^}]*\}) as \$long')
OF_FURROW_ITSELF = re.compile(r"def flags_in_front:\n.*\|--\(\?:([a-z|-]+)\)\(\?=")


@dataclass
class Flags:
    """The flags of one furrow command, as its --help prints them."""

    takes: set[str] = field(default_factory=set)
    switches: set[str] = field(default_factory=set)
    of_furrow: set[str] = field(default_factory=set)
    short: dict[str, str] = field(default_factory=dict)


def furrow_flags(verb: str) -> Flags:
    if shutil.which("furrow") is None:
        raise AssertionError(
            "furrow is not on PATH, so the guard's flags were compared with nothing."
            " This machine gets it from home-manager, and CI from ci.yml"
        )
    done = subprocess.run(
        ["furrow", *verb.split(), "--help"], capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise AssertionError(f"furrow {verb} --help failed: {done.stderr}")
    flags = Flags()
    listed = re.split(r"^((?:Global )?Flags):\n", done.stdout, flags=re.MULTILINE)[1:]
    for title, lines in zip(listed[::2], listed[1::2], strict=True):
        for line in lines.splitlines():
            if not line.strip():
                continue
            got = FLAG.fullmatch(line)
            if got is None:
                raise AssertionError(f"furrow {verb} --help: cannot read {line!r}")
            (flags.switches if got["switch"] else flags.takes).add(got["name"])
            if title == "Global Flags":
                flags.of_furrow.add(got["name"])
            if got["short"]:
                flags.short[got["short"]] = got["name"]
    return flags


def guard_lists(pattern: re.Pattern[str]) -> tuple[str, ...]:
    found = pattern.search(SCRIPT.read_text())
    if found is None:
        raise AssertionError(f"no longer in {SCRIPT.name}: {pattern.pattern}")
    return found.groups()


class TheGuardKnowsTheFlagsOfFurrow(unittest.TestCase):
    def test_every_flag_that_takes_a_value_is_in_the_lists_of_the_guard(self) -> None:
        """A flag that only the guard has is no problem: furrow refuses the call. The
        release that CI installs lacks the flags added after it."""
        move, set_, add = map(json.loads, guard_lists(MOVE_SET_ADD))
        epic_add, epic_other = map(json.loads, guard_lists(EPIC_ADD_OR_OTHER))
        (short,) = map(json.loads, guard_lists(SHORT))
        (names,) = guard_lists(OF_FURROW_ITSELF)
        of_furrow = {f"--{name}" for name in names.split("|")}
        lists = dict(
            zip(VERBS, (move, set_, add, epic_other, epic_other, epic_add), strict=True)
        )

        wrong: list[str] = []
        for verb in VERBS:
            flags = furrow_flags(verb)
            self.assertIn("--help", flags.switches, f"furrow {verb} --help")
            self.assertTrue(flags.takes, f"furrow {verb} --help")
            has = set(lists[verb])
            wrong += [
                f"furrow {verb}: {name} takes a value, not in its list"
                for name in sorted(flags.takes - has)
            ]
            wrong += [
                f"furrow {verb}: {name} is a switch, but in its list"
                for name in sorted(flags.switches & has)
            ]
            own_switches = flags.of_furrow & flags.switches
            wrong += [
                f"furrow {verb}: {name} is a switch of furrow, not in flags_in_front"
                for name in sorted(own_switches - of_furrow)
            ]
            wrong += [
                f"furrow {verb}: {name} is no switch of furrow, but in flags_in_front"
                for name in sorted(of_furrow - own_switches)
            ]
            wrong += [
                f"furrow {verb}: {letter} is {name}, and {short.get(letter)} in $long"
                for letter, name in flags.short.items()
                if short.get(letter) != name
            ]
        if wrong:
            self.fail("\n" + "\n".join(wrong))


if __name__ == "__main__":
    unittest.main()
