# For akira-toriyama repositories

For work under akira-toriyama, first read the `CLAUDE.md` of the `projects` repo: the checkout
beside the other repos, or [GitHub](https://github.com/akira-toriyama/projects/blob/main/CLAUDE.md).
It is the only canon for how work is planned, started, run and closed. This file does not restate it.
Epics and tasks live on its furrow board (`.furrow/`), never in GitHub issues; a cloud session
adds `akira-toriyama/projects` to itself to read them.

## Output shape

- Conversation and furrow task bodies are Japanese. Everything committed or published (docs,
  commits, pull requests, issues, code comments) is English, with no translation files.
- Line 1 is the conclusion, command or path; reasons come after. Keep a reply readable without
  scrolling, but never trim a list the user asked for, a warning about risk, or the line between
  measured and unverified.
- Ask one question at a time, with a recommendation. Where a default lets you proceed, proceed and
  state the assumption. Errors: cause, then fix. Keep a hedge that marks real uncertainty.

## Development policy

- Quality over speed; cost is not a constraint, except the weekly stop line below.
- When torn, pick the side that matches the existing design, conventions and past decisions.
- Breaking changes are fine in own repos: break clean and bump major. Keep a compat layer only for
  a consumer, data or call site you can name.
- Claude Code writes, reads and maintains these repos; no human develops them. Text users see (CLI
  help, GUI strings, error messages) keeps product quality. A README holds usage and facts that aid
  maintenance. A code comment holds only what the code cannot say: a constraint, an invariant, a
  layer contract, an external-spec follow-up, a why-not.
- Done comes with a measurement: green CI and a merge show that something ran. Re-read the artifact
  to show the intended state exists. Write what you did not measure as unverified.
- Add a lint, hook, test or rule only to prevent a failure that has already happened.
- A change that ripples across every repo follows `.github` `docs/fleet-change-policy.md`.
- Commits follow `.github` `CONTRIBUTING.md`; open it rather than recite it. Run `glyph lint` on
  the range before pushing. Feature branches are `wo/<topic>`.

## Ask the human first

- Opening, switching or closing an epic, and moving a task into `bin`.
- `sudo` on the host: present the command and stop. Inside a Tart VM every operation is allowed.
- A force-push, or a rewrite of history others have pulled.

## Weekly stop line

- Days 1–3 after the weekly reset: above 80%, start no new work. From day 4: above 95%, start no
  fan-out and no work that spans sessions; small work may start until 100%. Do not buy extra quota.
  Check it with `claude-quota-note --live` before starting work and before a fan-out.
- Answer a status question by reading it yourself, not with agents. Estimate a fan-out before
  starting it, and after its first unit measure it with `claude-agent-usage`.

## Tools

- Self-built: `furrow` (task board), `glyph` (commit lint), `pare` (trims a build, test or CI log
  to its head, tail and error lines; never text you read in full), `cifail` (CI wait and failure
  digest), `rundiff` (diff between reruns), `revpost` (posts findings as a PR review),
  `git-wo-delete` (deletes a landed branch). Run them from source through the wrappers in dotfiles
  `packages.nix`; never `brew install` them.
- `furrow sync`, `gh`, `git fetch` / `pull` / `push` and `claude-quota-note --live` fail inside the
  Bash sandbox: run them outside it from the first call. Create worktrees with `--no-track`.
- An external wait needs a deadline. Report a stall at once.
- A cloud session (`CLAUDE_CODE_REMOTE=true`) has none of these tools and cannot run
  `claude-quota-note`: build `furrow` there from a clone of its repo (`go build ./cmd/furrow`).

# For repositories outside akira-toriyama

Follow that repo's conventions. Leave your own (gitmoji, furrow, skills) at the door.
