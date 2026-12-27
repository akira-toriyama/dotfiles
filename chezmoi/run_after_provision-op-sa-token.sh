#!/bin/sh
# Provision the claude-automation Service Account token to ~/.config/op/claude-sa-token
# (source of truth: 1Password item "claude-sa-token" in the Personal vault).
#
# On a new Mac the first `chezmoi apply` runs before `op signin`, so this script skips there
# without failing, and a later apply has to run it again. chezmoi records a run_onchange_ script
# that skipped as done and never runs it again, so this one is run_after_. chezmoi/.chezmoiignore
# leaves it out once the token file has content, so it never overwrites a token.
#
# Token rotation is manual — rotate on 1Password.com, update the item, then rerun:
#   op read --out-file ~/.config/op/claude-sa-token "op://Personal/claude-sa-token/credential" && chmod 600 ~/.config/op/claude-sa-token
set -eu

TOKEN_FILE="$HOME/.config/op/claude-sa-token"

# Guard must be non-interactive: `op account get` with no account opens /dev/tty
# and prompts "add an account manually? [Y/n]" even with stdout/stderr redirected
# (stdin </dev/null does NOT prevent it — measured on Tart VM 2026-07-19), which
# deadlocks unattended runs (install.sh). `op whoami` fails fast without prompting.
if ! command -v op >/dev/null 2>&1 || ! op whoami >/dev/null 2>&1; then
  echo "op-sa provisioning: op not available/signed in yet — skipping (run op signin, then chezmoi apply in the same terminal)" >&2
  exit 0
fi

mkdir -p "$HOME/.config/op"
umask 077
# --force: an empty token file is there to be replaced, and op would ask first.
if op read --force --out-file "$TOKEN_FILE" "op://Personal/claude-sa-token/credential" >/dev/null 2>&1; then
  chmod 600 "$TOKEN_FILE"
  echo "op-sa provisioning: token written to $TOKEN_FILE" >&2
else
  echo "op-sa provisioning: item claude-sa-token not found in Personal vault — skipping" >&2
fi
