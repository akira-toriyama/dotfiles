"""The pull requests and the worktrees of furrow tasks, for claude-task-check and
claude-lead-brief. Both only read, and each words the answers in its own way.

Where each answer comes from:
  - pull requests: the lines that furrow's `apply` writes into the body (`- 🚧
    `dotfiles#545` opened`), and the task's refs. Some repos never get such a
    line, so for a repo of the task without one, the URLs in the body count.
  - an open pull request: one `prq`. What a merged one became, and which of many
    are open: one GraphQL request for all of them, because prq reads one at a time
    and names neither the merge commit nor the branch.
  - worktrees and branches: git in the checkouts beside the board's repo. Nothing
    records which task they belong to, so `Owned` holds what counts as a sign.

Python 3.9, like the two commands (ruff.toml).

Owned by dotfiles (chezmoi → ~/.local/lib/claude-hooks/furrow_tasks.py).
Tests: those of the two commands.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import subprocess
import sys
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

OWNER = "akira-toriyama"
BOARD = f"/Volumes/workspace/github.com/{OWNER}/projects/.furrow"

SECONDS = 60  # for one command; prq gives up on GitHub by itself after 30
# What to do about a cause that several commands share. Any other failure is told
# in the command's own words alone.
SANDBOX = "the Bash sandbox blocks ps and the network: run this outside the sandbox."
LOGIN = "gh has no login that GitHub accepts: run `gh auth login`, then run this again."
NETWORK = "GitHub could not be reached: check the network, then run this again."
GATE = "'review-gate / gate'"

LINKED = re.compile(r"^- (🚧|✅|🔗) `([^`#\s]+)#(\d+)`", re.MULTILINE)
URL = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")
LOCKED_BY = re.compile(r"\(pid (\d+)")
TEAMMATE = re.compile(r"--agent-id (t-[0-9a-z]+-[^@\s]+)@")
GH_OFFLINE = re.compile(r'Post "https://|error connecting to ')


class CheckFailed(Exception):
    def __init__(self, why: str, advice: str = "") -> None:
        super().__init__(why)
        self.advice = advice


# What reading an answer can raise: the command failed, or its answer has another shape.
UNREADABLE = (CheckFailed, ValueError, KeyError, TypeError)


class Problems:
    """What could not be read, for stderr and the exit status."""

    def __init__(self, prog: str) -> None:
        self.prog = prog
        self.lines: list[str] = []
        self.advice: list[str] = []

    def add(self, what: str, why: Exception) -> None:
        self.lines.append(f"{what}: {why}")
        advice = why.advice if isinstance(why, CheckFailed) else ""
        if advice and advice not in self.advice:
            self.advice.append(advice)

    def show(self) -> int:
        """Print them and return the exit status."""
        sys.stdout.flush()
        if not self.lines:
            return 0
        # Claude Code sets this variable in the sandbox only. There the sandbox also
        # hides the login of gh, so the other advice would be wrong.
        advice = [SANDBOX] if "SANDBOX_RUNTIME" in os.environ else self.advice
        for line in [*self.lines, *advice]:
            print(f"{self.prog}: {line}", file=sys.stderr)
        return 1


def advice_on(name: str, status: int, code: str, why: str) -> str:
    """LOGIN, NETWORK or "". prq names the cause in a code, gh mostly in words."""
    gh = name == "gh"
    if code == "auth" or (gh and (status == 4 or "(HTTP 401)" in why)):
        return LOGIN
    if code in ("network", "timeout") or (gh and GH_OFFLINE.match(why)):
        return NETWORK
    return ""


def run(args: list[str], env: dict[str, str] | None = None) -> str:
    """The stdout of a command; CheckFailed when it fails."""
    try:
        p = subprocess.run(
            args,
            capture_output=True,
            encoding="utf-8",
            check=False,
            env=env,
            timeout=SECONDS,
        )
    except OSError as err:
        raise CheckFailed(f"cannot run {args[0]} ({err.strerror})") from None
    except subprocess.TimeoutExpired:
        raise CheckFailed(f"{args[0]} did not end in {SECONDS} seconds") from None
    # The exit status of prq also grades its verdict: 1 and 2 when the pull request
    # cannot merge now, 3 when a part could not be read. It prints a verdict or, when
    # it failed, nothing (its docs/design.md, 4.4).
    if p.returncode != 0 and not (args[0] == "prq" and p.stdout):
        why = p.stderr.strip() or f"exit {p.returncode}"
        code = ""
        # prq and furrow print an error as JSON. Only prq's has a code.
        with contextlib.suppress(ValueError, KeyError, TypeError):
            error = json.loads(why)["error"]
            why, code = error["message"], error.get("code", "")
        advice = advice_on(args[0], p.returncode, code, why)
        raise CheckFailed(f"{args[0]} failed: {why}", advice)
    return p.stdout


def board_dir() -> Path:
    """FURROW_DIR names another board, as it does for furrow."""
    return Path(os.environ.get("FURROW_DIR") or BOARD)


def ask_board(board: Path, *command: str) -> Any:
    """The JSON of furrow, or of `projects`, which asks furrow."""
    out = run([*command, "--json"], {**os.environ, "FURROW_DIR": str(board)})
    try:
        return json.loads(out)
    except ValueError as err:
        name = " ".join(command[:2])
        raise CheckFailed(f"{name} printed no JSON ({err})") from None


def furrow(board: Path, *args: str) -> Any:
    return ask_board(board, "furrow", *args)


@dataclass
class Pull:
    repo: str
    number: int
    merged: bool = False  # as far as the board knows
    head: str = ""
    branch: str = ""  # known only after the merge
    on_github: bool = False  # the branch, after the merge

    @property
    def url(self) -> str:
        return f"https://github.com/{self.repo}/pull/{self.number}"


def linked(body: str) -> list[tuple[str, str, str]]:
    """The mark, the repo and the number in each line that furrow's `apply` wrote."""
    return [
        (mark, name if "/" in name else f"{OWNER}/{name}", number)
        for mark, name, number in LINKED.findall(body)
    ]


def find_pulls(task: dict[str, Any], told: Collection[str] = ()) -> list[Pull]:
    """`told`: the repos known to get the lines of `apply`, from other tasks."""
    pulls: dict[tuple[str, int], Pull] = {}

    def add(repo: str, number: str) -> Pull:
        key = (repo, int(number))
        return pulls.setdefault(key, Pull(*key))

    for mark, repo, number in linked(task["body"]):
        pull = add(repo, number)
        pull.merged = pull.merged or mark != "🚧"
    for ref in task["refs"]:
        for repo, number in URL.findall(ref):
            add(repo, number)
    silent = set(task["repos"]) - {repo for repo, _ in pulls} - set(told)
    for repo, number in URL.findall(task["body"]):
        if repo in silent:
            add(repo, number)
    return list(pulls.values())


@dataclass(frozen=True)
class Verdict:
    """What prq says about an open pull request."""

    state: str
    draft: bool
    # Why the review gate is red, "" when it gives no reason, None when it is not red.
    review: str | None
    red: list[str]  # the other red checks
    pending: list[str]
    unread: list[str]


def ask_prq(pull: Pull, problems: Problems) -> Verdict | None:
    """One prq. After a merge that the board does not know, it only sets `merged`."""
    got = json.loads(run(["prq", f"{pull.repo}#{pull.number}"]))
    state, pull.head = got["state"], got["head"]
    if state == "MERGED":
        pull.merged = True
        return None
    unread = got.get("degraded", [])
    if unread:
        why = CheckFailed(f"prq could not read: {', '.join(unread)}")
        problems.add(pull.url, why)
    red = [*got.get("blockers", []), *got.get("non_blocking", [])]
    review = None
    if any(GATE in line and "FAILING" in line for line in red):
        says = [a for a in got.get("annotations", []) if GATE in a]
        review = says[0].partition(" says: ")[2].partition(" — ")[0] if says else ""
    return Verdict(
        state,
        bool(got.get("draft")),
        review,
        [line for line in red if GATE not in line],
        got.get("pending", []),
        unread,
    )


def ask_github(
    pulls: list[Pull], fields: str, of_repo: str = ""
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """The repo and the pull request of each of `pulls`, in one GraphQL request."""
    repos = sorted({p.repo for p in pulls})
    parts = []
    for i, repo in enumerate(repos):
        owner, name = repo.split("/")
        numbers = sorted({p.number for p in pulls if p.repo == repo})
        wanted = " ".join(
            f"p{n}: pullRequest(number: {n}) {{ ...pull }}" for n in numbers
        )
        parts.append(
            f'r{i}: repository(owner: "{owner}", name: "{name}")'
            f" {{ {of_repo} {wanted} }}"
        )
    query = f"""\
fragment pull on PullRequest {{ {fields} }}
query {{ {" ".join(parts)} }}"""
    got = json.loads(run(["gh", "api", "graphql", "-f", f"query={query}"]))["data"]
    answers = []
    for p in pulls:
        repo_answer = got[f"r{repos.index(p.repo)}"]
        answers.append((repo_answer, repo_answer[f"p{p.number}"]))
    return answers


class Owned:
    """What counts as a sign that a worktree or a branch belongs to the task."""

    def __init__(self, task: dict[str, Any], pulls: Iterable[Pull]) -> None:
        self.id: str = task["id"]
        self.body: str = task["body"]
        self.heads = {p.head for p in pulls if p.head}
        self.branches: dict[tuple[str, str], set[str]] = {}
        for p in pulls:
            if p.branch:
                self.branches.setdefault((p.repo, p.branch), set()).add(p.head)
        # `wo/hcm3-fixes`, `facet-t190p-main` and `chord-t2yce` name their task.
        tail = re.escape(self.id[2:])
        self.named = re.compile(rf"(?<![0-9a-z])(?:t-?)?{tail}(?![0-9a-z])")

    def branch(self, repo: str, name: str, tips: set[str]) -> bool:
        """By its name, the body, a pull request, or a tip that is one's head."""
        if name.startswith("worktree-"):  # EnterWorktree leaves this one
            topic = re.sub(r"-review2?$", "", name[len("worktree-") :])
            name = f"wo/{topic}"
        if self.named.search(name) or (repo, name) in self.branches:
            return True
        # Not for every branch: a body also names `main`.
        in_body = re.search(rf"(?<![\w/-]){re.escape(name)}(?![\w/-])", self.body)
        return name.startswith("wo/") and bool(in_body or tips & self.heads)


def processes() -> dict[str, str]:
    """The pid of each running process, with the name of a teammate or ""."""
    # The arguments also hold a key, so they are never printed.
    found = {}
    for line in run(["ps", "-axwwo", "pid=,args="]).splitlines():
        pid, _, args = line.strip().partition(" ")
        m = TEAMMATE.search(args)
        found[pid] = m[1] if m else ""
    return found


@dataclass(frozen=True)
class Tree:
    path: Path
    branch: str  # "" when it is detached
    changed: int | None  # uncommitted files; None when its folder is gone
    user: str  # the teammate whose process runs in it
    gone: bool  # the process that locked it is gone
    signed: bool  # something says that it is the task's


@dataclass(frozen=True)
class Branch:
    name: str
    tip: str
    head: str  # of its pull request, when the tip is another commit


def worktrees(checkout: Path) -> list[dict[str, str]]:
    out = run(["git", "-C", str(checkout), "worktree", "list", "--porcelain"])
    found = []
    for block in out.split("\n\n"):
        pairs = (line.partition(" ") for line in block.splitlines())
        entry = {key: value for key, _, value in pairs}
        if entry:
            found.append(entry)
    return found


def read_checkout(
    repo: str, checkout: Path, owned: Owned, running: dict[str, str]
) -> tuple[list[Tree], list[Branch]]:
    """What is left in one repo. A worktree whose process is gone is always in it."""
    git = ["git", "--no-optional-locks", "-C"]
    refs = run(
        [*git, str(checkout), "for-each-ref", "--format=%(objectname) %(refname)"]
        + ["refs/heads", "refs/remotes/origin"]
    )
    local: dict[str, str] = {}
    tips: dict[str, set[str]] = {}
    for line in refs.splitlines():
        sha, _, ref = line.partition(" ")
        name = re.sub(r"^refs/(heads|remotes/origin)/", "", ref)
        tips.setdefault(name, set()).add(sha)
        if ref.startswith("refs/heads/"):
            local[name] = sha
    mine = {name for name in local if owned.branch(repo, name, tips[name])}

    trees = []
    for entry in worktrees(checkout):
        path = Path(entry["worktree"])
        name = entry.get("branch", "").replace("refs/heads/", "", 1)
        lock = LOCKED_BY.search(entry.get("locked", ""))
        user = running.get(lock[1], "") if lock else ""
        # Without its process, nothing leads from a worktree to its teammate.
        gone = lock is not None and bool(running) and lock[1] not in running
        by_teammate = user.startswith(f"{owned.id}-")
        signed = name in mine or by_teammate or bool(owned.named.search(path.name))
        if not (signed or gone):
            continue
        if signed:  # `local` lacks a branch without a commit
            mine |= {name, f"worktree-{path.name}"} & local.keys()
        changed = None
        # git does not call a locked worktree prunable.
        if "prunable" not in entry and path.is_dir():
            status = run([*git, str(path), "status", "--porcelain"])
            changed = len(status.splitlines())
        trees.append(Tree(path, name, changed, user, gone, signed))

    branches = []
    for name in sorted(mine):
        # A head among the tips of this name is the pull request's own branch.
        # After the merge, `git fetch` can have removed the tip that says so.
        theirs = tips[name] & owned.heads or owned.branches.get((repo, name), set())
        differs = bool(theirs) and local[name] not in theirs
        branches.append(Branch(name, local[name], min(theirs) if differs else ""))
    return trees, branches
