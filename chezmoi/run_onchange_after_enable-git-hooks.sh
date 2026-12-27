#!/bin/sh
# Enables the git hooks of this repo (.githooks/pre-push) in the clone that chezmoi runs from,
# because git never enables a hook that ships inside a clone.
#
# It reaches only the first clone that runs chezmoi apply on a Mac: chezmoi records the script
# as run for the Mac, not for the clone, and runs it again only when this text changes. In any
# other clone, core.hooksPath is set by hand (docs/operations.md §5.11). It is not a run_after_
# script, which would run every time, because chezmoi verify then always fails (§5.7).
set -u

[ -n "${CHEZMOI_SOURCE_DIR:-}" ] || exit 0
repo=$(git -C "$CHEZMOI_SOURCE_DIR" rev-parse --show-toplevel 2>/dev/null) || exit 0
[ -f "$repo/.githooks/pre-push" ] || exit 0

git -C "$repo" config core.hooksPath .githooks 2>/dev/null || true
