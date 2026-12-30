"""What the test files of claude-epic-guard share: the stubs of furrow and projects, and
one run of the hook.

The tests are in several files because scripts/run_tests.py runs the files in parallel:
almost all of their time is spent waiting for the hook, which they start more than 500
times.

furrow and projects are replaced by stubs at the head of PATH: the real ones would make
the results depend on this machine's board and its config.
"""

from __future__ import annotations

import atexit
import functools
import json
import os
import resource
import shutil
import subprocess
import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "chezmoi" / "dot_local" / "bin" / "executable_claude-epic-guard"

BOARD = "/Volumes/workspace/github.com/akira-toriyama/projects/.furrow"
OTHER_BOARD = "/Volumes/workspace/github.com/akira-toriyama/other/.furrow"
SCRATCH = "/private/tmp/scratch/.furrow"
CONFIG = f'''# test fixture
[[board]]
path        = "{BOARD}"
scopes      = ["/Volumes/workspace/github.com/akira-toriyama"]

[[board]]
path        = "{OTHER_BOARD}"
'''

# The epic lanes that have a role, as `furrow board --json` prints them: the
# recommended names, and a board that renamed every lane.
RECOMMENDED = {
    "epic_default_lane": "someday",
    "epic_active_lane": "active",
    "epic_done_lane": "achieved",
    "epic_closed_lanes": ["achieved", "dropped"],
}
RENAMED = {
    "epic_default_lane": "later",
    "epic_active_lane": "now",
    "epic_done_lane": "shipped",
    "epic_closed_lanes": ["shipped", "rejected"],
}

# `furrow board --json` の stub。STUB_LOG に、呼ばれた場所・FURROW_BOARD・引数・
# FURROW_DIR を残す。
STUB = """#!/bin/bash
if [ -n "${STUB_LOG:-}" ]; then
  printf '%s|%s|%s|%s\\n' "$PWD" "${FURROW_BOARD:-}" "$*" "${FURROW_DIR:-}" \\
    >>"$STUB_LOG"
fi
if [ "${STUB_EXIT:-0}" != 0 ]; then
  echo '{"error":{"kind":"validation"}}' >&2
  exit "$STUB_EXIT"
fi
if [ "$1 $2" = "epic show" ] && [ -n "${STUB_EPIC:-}" ]; then
  printf '%s\\n' "$STUB_EPIC"
  exit 0
fi
if [ -n "${FURROW_DIR:-}" ]; then
  printf '{"store":"%s","source":"env",%s}\\n' \\
    "${STUB_DIR_STORE:-$STUB_STORE}" "$STUB_LANES"
  exit 0
fi
printf '{"store":"%s","source":"user-config",%s}\\n' "$STUB_STORE" "$STUB_LANES"
"""


# An epic ready to close: its tasks are done, so it takes a slot in no repo, and
# it still belongs to glyph.
GLYPH_EPIC = json.dumps(
    {
        "id": "e-1",
        "lane": "active",
        "repos": ["akira-toriyama/glyph"],
        "slot_repos": [],
    }
)

# The stub of `projects epic-state --json`. It leaves FURROW_DIR, FURROW_BOARD and its
# arguments in STUB_LOG.projects.
PROJECTS_STUB = """#!/bin/bash
printf '%s|%s|%s\\n' "${FURROW_DIR:-}" "${FURROW_BOARD:-}" "$*" >>"$STUB_LOG.projects"
printf '%s\\n' "$STUB_STATES"
exit "${STUB_STATES_EXIT:-0}"
"""


def epic_row(state: str | None, id: str = "e-1", **left: str) -> dict[str, object]:
    """A row of `projects epic-state --json`, with the tasks left as id=lane (`_` for
    the `-` of an id)."""
    return {
        "id": id,
        "title": f"the title of {id}",
        "state": state,
        "next": f"what to do about {id}",
        "left": [
            {"id": task.replace("_", "-"), "title": "a task", "lane": lane}
            for task, lane in left.items()
        ],
    }


CLOSE = "epic の close です: "
CLOSE_SWITCH = "epic の close と active epic の切り替えです: "
SWITCH = "active epic の切り替えです: "
MOVE = "epic の lane の移動です: "
MOVE_SWITCH = "epic の lane の移動と active epic の切り替えです: "
ADD = "既定でない lane に epic を作る操作です: "


# Seconds after which a run of the hook counts as hung. Only a hook that never ends may
# reach it: 8 runs at a time on the efficiency cores alone took up to 47 s each.
# It is the CPU limit of each process too: only bash is killed then, and a jq that loops
# would run on.
HANG = 300


class Result:
    def __init__(
        self,
        proc: subprocess.CompletedProcess[str],
        log: list[str],
        hooks: list[str],
        states: list[str],
        cpu: float,
    ) -> None:
        self.proc = proc
        self.log = log
        self.hooks = hooks
        self.states = states
        self.cpu = cpu

    @property
    def decision(self) -> str | None:
        if not self.proc.stdout.strip():
            return None
        got = json.loads(self.proc.stdout)["hookSpecificOutput"]["permissionDecision"]
        assert isinstance(got, str)
        return got

    @property
    def reason(self) -> str:
        got = json.loads(self.proc.stdout)["hookSpecificOutput"][
            "permissionDecisionReason"
        ]
        assert isinstance(got, str)
        return got


@functools.cache
def bin_dir(furrow: bool, projects: bool) -> Path:
    """The directory at the head of the hook's PATH: jq and the stubs asked for. jq's
    own directory would let the real furrow and projects through, which stand next to
    it.

    One for all the runs of a file: macOS takes about 140 ms to start a script that
    was just written, and 8 ms from its second start on."""
    jq = shutil.which("jq")
    if jq is None:  # pragma: no cover - devShell が供給する
        raise unittest.SkipTest("jq not on PATH")
    tmp = tempfile.TemporaryDirectory()
    atexit.register(tmp.cleanup)
    where = Path(tmp.name)
    (where / "jq").symlink_to(jq)
    for name, text, wanted in (
        ("furrow", STUB, furrow),
        ("projects", PROJECTS_STUB, projects),
    ):
        if wanted:
            stub = where / name
            stub.write_text(text)
            stub.chmod(0o755)
    return where


def children_cpu() -> float:
    """The CPU seconds of every child process waited for so far, their own children
    included."""
    used = resource.getrusage(resource.RUSAGE_CHILDREN)
    return used.ru_utime + used.ru_stime


def run(
    payload: str,
    *,
    store: str = BOARD,
    config: str | None = CONFIG,
    furrow: bool = True,
    furrow_exit: int = 0,
    dir_store: str | None = None,
    lanes: Mapping[str, object] = RECOMMENDED,
    epic: str | None = None,
    hooks: dict[str, int] | None = None,
    hook_reads_stdin: bool = False,
    projects: bool = True,
    states: object = (epic_row("close"),),
    states_exit: int = 0,
) -> Result:
    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "furrow.log"
        env = {
            "PATH": os.pathsep.join(
                [str(bin_dir(furrow, projects)), "/usr/bin", "/bin"]
            ),
            "HOME": tmp,
            "STUB_STORE": store,
            "STUB_EXIT": str(furrow_exit),
            "STUB_LOG": str(log),
            "STUB_LANES": json.dumps(lanes)[1:-1],
            "STUB_STATES": states if isinstance(states, str) else json.dumps(states),
            "STUB_STATES_EXIT": str(states_exit),
        }
        if dir_store is not None:
            env["STUB_DIR_STORE"] = dir_store
        if epic is not None:
            env["STUB_EPIC"] = epic
        clones = Path(tmp) / "clones"
        env["CLAUDE_EPIC_GUARD_CLONES"] = str(clones)
        for repo, code in (hooks or {}).items():
            hook = clones / repo / "scripts" / "pre-epic-done.sh"
            hook.parent.mkdir(parents=True)
            hook.write_text(
                f'echo "$PWD|$*|${{FURROW_DIR:-}}" >>"{log}.hooks"\n'
                + ("cat >/dev/null\n" if hook_reads_stdin else "")
                + f"echo 'hold from {repo}'\nexit {code}\n"
            )
        if config is None:
            env["FURROW_CONFIG"] = str(Path(tmp) / "nonexistent.toml")
        else:
            cfg = Path(tmp) / "config.toml"
            cfg.write_text(config)
            env["FURROW_CONFIG"] = str(cfg)
        before = children_cpu()
        proc = subprocess.run(
            ["bash", str(SCRIPT)],
            input=payload,
            capture_output=True,
            text=True,
            check=False,
            env=env,
            timeout=HANG,
            preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_CPU, (HANG, HANG)),
        )
        cpu = children_cpu() - before
        lines, ran, asked = (
            where.read_text().splitlines() if where.exists() else []
            for where in (log, Path(f"{log}.hooks"), Path(f"{log}.projects"))
        )
        return Result(proc, lines, ran, asked, cpu)


def bash(
    command: str,
    *,
    cwd: str = "/",
    agent: str | None = None,
    outside: object = None,
    **kw: object,
) -> Result:
    tool_input: dict[str, object] = {"command": command}
    if outside is not None:
        tool_input["dangerouslyDisableSandbox"] = outside
    payload: dict[str, object] = {
        "tool_name": "Bash",
        "tool_input": tool_input,
        "cwd": cwd,
    }
    if agent is not None:
        payload["agent_id"] = agent
    return run(json.dumps(payload), **kw)  # type: ignore[arg-type]
