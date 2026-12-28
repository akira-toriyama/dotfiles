# Script `set` conventions and current state

The shell scripts in this repository were split across 5 different `set` lines (`set -u` / `set -eu` /
`set -e` / `set -euo pipefail` / none). The problem was not the split itself, but that **the criterion for
which one to choose was written down nowhere**. This document holds that criterion, plus the places not
currently guarded by machinery.

The choice of language (Python by default / shell only where Python cannot be guaranteed) is governed by
[CLAUDE.md](../CLAUDE.md). This document is about what comes after shell has been chosen.

## Criterion: it is decided by who the caller is

Whether to add `set -e` is not a matter of taste — it is decided by **who is hurt when it exits non-zero**.

### ① hook / resident — `set -u` only, always `exit 0`

`zsh`'s `chpwd`, Claude's `SessionStart` / `UserPromptSubmit` / `Stop` / `PreToolUse` / `PostToolUse`, launchd residents.

The caller looks at the script's exit code and changes its behavior accordingly. With `errexit` in place,
**a non-zero from normal control flow** (a `grep` miss, a transient `ioreg` failure, a device that has not
appeared yet) aborts the script partway, dirtying the prompt, making session start noisy, or killing the
resident. `nounset` only catches typos in variable names, so keep it.

Applies to: `executable_git-stale-check` / `executable_claude-fanout-cwd-guard` /
`executable_claude-board-shard-guard` / `executable_claude-bash-cwd-guard` /
`executable_claude-epic-guard` / `executable_claude-pipestatus-guard` /
`executable_claude-pr-state-guard` / `executable_claude-vncdo-guard` /
`executable_claude-shared-body-guard` / `executable_claude-wo-delete-guard` /
`executable_claude-private-name-guard` / `executable_claude-off-limits-guard` /
`executable_claude-context-note` / `executable_claude-model-note` /
`executable_claude-prose-lint` / `executable_claude-epic-title` /
`executable_claude-tell-pending` / `executable_claude-session-env` /
`executable_claude-red-main-note` /
`executable_imprint-battery-notify` / `modify_settings.json`.

`modify_settings.json` is the extreme case of this category: on failure it **passes stdin through and exits 0**
(doing nothing is cheaper than writing a broken settings.json).

### ② one-shot execution — stops at the first failure

`install.sh`, `chezmoi/run_*`, `system/modules/scripts/*.sh`, `.githooks/pre-push`,
`executable_claude-lead-handover`.

Things a human, Claude or chezmoi runs explicitly, and which should stop when they fail partway. The shebang
decides the `set` line:

- **bash** — `set -euo pipefail`. If you drop `errexit` or `pipefail`, **write the reason on the spot** (see the
  exceptions below).
- **`#!/bin/sh`** — `set -eu` in a new script, and `set -e` at the least. There is no `pipefail`: `shellcheck`
  refuses it in `sh` (SC3040), and `dash` exits 2 on it. The exit code of a pipe is that of its last command
  only, so a command whose failure must stop the script does not go on the left of a pipe. Assign its output to
  a variable first, as `run_onchange_after_install-claude-code.sh` does with the installer it downloads.

A `run_onchange_` script in which every step is best-effort may have `set -u` only, if it always exits 0
(`run_onchange_after_enable-git-hooks.sh`). When one script exits non-zero, `chezmoi apply` does not run the
scripts after it.

### ③ Nix built-in wrapper — leave it to `writeShellApplication`

For the wrappers in `home/modules/packages.nix`, `writeShellApplication` injects
`errexit` / `nounset` / `pipefail` and runs shellcheck at build time.
Do not write a hand-written `set` line. If you need to drop one, state it explicitly via `bashOptions`.

### When it is OK to drop `pipefail` (real examples)

- `ghq-get-mine`: the upstream `ssh -T` **returns exit 1 even on success**
  ("GitHub does not provide shell access"). The success check via `| grep -q` is
  destroyed by `pipefail`. → `bashOptions = [ "errexit" "nounset" ]`.
- In general, when a non-zero from an upstream pipe stage is part of the normal path. If it can be
  suppressed individually with `|| true`, that takes priority (`check-dotfiles-drift.sh` has 15 of its 17
  in that form, so `pipefail` could be enabled).

### Note on scripts that run through 2 paths

`check-dotfiles-drift.sh` and `add-homebrew.sh` run from **both** launchd (launched directly by `/bin/bash`)
and the `home.packages` wrapper. Injection that only takes effect on the wrapper side makes the two paths
diverge in behavior, so **treat the `set` line in the `.sh` as canonical** and align to it.

## Places not guarded by machinery (as of 2026-12-11)

All shell scripts pass the `shellcheck` / `shfmt` gates in `scripts/lint`
(the canonical target set is `shell_files()` in `scripts/lint`. No copy is kept here — a copy always drifts).

**These have tests**:

| script | test |
|---|---|
| `executable_git-stale-check` | `scripts/test_git_stale_check.py` |
| `executable_claude-fanout-cwd-guard` | `scripts/test_claude_fanout_cwd_guard.py` |
| `executable_claude-board-shard-guard` | `scripts/test_claude_board_shard_guard.py` |
| `executable_claude-vncdo-guard` | `scripts/test_claude_vncdo_guard.py` |
| `executable_claude-bash-cwd-guard` | `scripts/test_claude_bash_cwd_guard.py` |
| `executable_claude-epic-guard` | `scripts/test_claude_epic_guard.py` |
| `executable_claude-pipestatus-guard` | `scripts/test_claude_pipestatus_guard.py` |
| `executable_claude-pr-state-guard` | `scripts/test_claude_pr_state_guard.py` |
| `executable_claude-shared-body-guard` | `scripts/test_claude_shared_body_guard.py` |
| `executable_claude-wo-delete-guard` | `scripts/test_claude_wo_delete_guard.py` |
| `executable_claude-private-name-guard` | `scripts/test_claude_private_name_guard.py` |
| `executable_claude-off-limits-guard` | `scripts/test_claude_off_limits_guard.py` |
| `executable_claude-context-note` | `scripts/test_claude_context_note.py` |
| `executable_claude-model-note` | `scripts/test_claude_model_note.py` |
| `executable_claude-prose-lint` | `scripts/test_claude_prose_lint.py` |
| `executable_claude-epic-title` | `scripts/test_claude_epic_title.py` |
| `executable_claude-tell-pending` | `scripts/test_claude_tell_pending.py` |
| `executable_claude-session-env` | `scripts/test_claude_session_env.py` |
| `executable_claude-red-main-note` | `scripts/test_claude_red_main_note.py` |
| `executable_claude-agent-usage` | `scripts/test_claude_agent_usage.py` |
| `executable_claude-lead-handover` | `scripts/test_claude_lead_handover.py` |
| `executable_git-wo-delete` | `scripts/test_git_wo_delete.py` |
| `executable_claude-task-check` | `scripts/test_claude_task_check.py` |
| `executable_claude-lead-brief` | `scripts/test_claude_lead_brief.py` |
| `executable_claude-team-status` | `scripts/test_claude_team_status.py` |
| `executable_furrow-epic-table` | `scripts/test_furrow_epic_table.py` |
| `executable_dotfiles-live` | `scripts/test_dotfiles_live.py` |
| `executable_repo-name-check` | `scripts/test_repo_name_check.py` |
| `run_after_provision-op-sa-token.sh` | `scripts/test_provision_op_sa_token.py` |
| `modify_settings.json` | `scripts/test_modify_settings.py` |
| `brew-bundle-nonfatal.sh` | `scripts/test_brew_bundle_nonfatal.py` |
| `canon-firmware-check.py` | `scripts/test_canon_firmware_check.py` |
| `scripts/doc_paths.py` | `scripts/test_doc_paths.py` |
| `scripts/gen-chord-doc.py` | `scripts/test_gen_chord_doc.py` |
| `scripts/lint` itself | `scripts/test_lint.py` |
| `scripts/run_tests.py` | `scripts/test_run_tests.py` |

`executable_claude-task-check`, `executable_claude-lead-brief`, `executable_claude-team-status`,
`executable_furrow-epic-table`, `executable_dotfiles-live`, `executable_repo-name-check`,
`canon-firmware-check.py`, `scripts/doc_paths.py`, `scripts/gen-chord-doc.py`, `scripts/lint` and
`scripts/run_tests.py` are Python, not shell scripts. They are listed for completeness.
`chezmoi/dot_local/lib/claude-hooks/mask.awk` has no row: the tests of `executable_claude-pr-state-guard`,
`executable_claude-shared-body-guard` and `executable_claude-private-name-guard`, the hooks that read it, cover it.
`chezmoi/dot_local/lib/claude-hooks/furrow_tasks.py` has no row either: the tests of
`executable_claude-task-check` and `executable_claude-lead-brief`, the commands that import it, cover it.

The rest have no tests. This is not a defect list but **a list for setting priorities**; the actual
criterion for adding one follows the global CLAUDE.md rule that a lint, hook, test or rule is added only to
prevent a failure that has already happened. The ones above were all added because they met that criterion
(a hook dying silently goes unnoticed, the permission allowlist gets lost, etc.).

No tests: `.githooks/pre-push` / `executable_op-sa` / `executable_imprint-battery-notify` /
`run_onchange_after_chord-validate.sh.tmpl` / `run_onchange_after_configure-azookey.sh` /
`run_onchange_after_enable-git-hooks.sh` / `run_onchange_after_install-claude-code.sh` /
`run_onchange_after_install-xcode.sh` / `run_onchange_after_mise-install.sh.tmpl` /
`run_onchange_after_register-claude-mcp.sh` / `run_onchange_after_setup-rex-for-claude.sh.tmpl` /
`run_onchange_install-vscode-extensions.sh` /
`install.sh` / `add-homebrew.sh` / `check-dotfiles-drift.sh` / `sprite-daily.sh`.

Only `install.sh` is indirectly guarded — CI's `darwin-rebuild switch smoke` effectively serves as its
integration test.
