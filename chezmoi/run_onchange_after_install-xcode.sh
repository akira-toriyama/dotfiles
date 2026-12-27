#!/bin/sh
# Xcode 本体の宣言的インストール。入れ方は xcodes（home/modules/packages.nix 宣言済み、
# aria2 が PATH に居れば自動で分割 DL 加速）に一本化する。
#
# なぜ mas（App Store）ではなく xcodes か:
# ・xcodes は既に home.packages に「Xcode の版管理・install CLI」として宣言済み
#   （t-e77z B-4）。mas ルートは mas の新規宣言 + App Store GUI サインイン +
#   mas 7 が内部で呼ぶ sudo（2026-09-02 実測）と前提が増えるだけで、勝る点が無い。
# ・homebrew.masApps は bootstrapBrewOverride（flake.nix）が恒久的に空へ強制して
#   おり、MAS 経路の宣言は live に届かない（docs/operations.md §3）。
#
# 版は --latest に委ねて「存在」だけ保証する（install-claude-code.sh と同じ
# 「existence を宣言し currency をツールに委ねる」形。Xcode は pin しても macOS 側の
# 最低要求で使えなくなるだけなので、版まで宣言しない）。
#
# 前提: Apple ID 認証は対話（初回は 2FA 入力。以後は keychain のセッションで再認証
# 不要）。
#
# So it installs only where a person can see the question and answer it: with both stdin
# and stdout on a terminal. install.sh, dotfiles-live and Claude's own `chezmoi apply`
# skip it, and the skip must not fail the apply. chezmoi records a skipped run as done
# and does not run it again, so Xcode is then a step by hand: install.sh prints the
# command after `✓ 完了`.
set -e

# xcodes は /Applications/Xcode-<版>.app の名前で入れる（2026-11-09 実測:
# Xcode-27.2.0.app）。素の Xcode.app だけ見ると既存を見逃し、再実行のたびに
# Apple ID を聞く install が走るので、glob で両方の名前を拾う。
set -- /Applications/Xcode*.app
if [ -d "$1" ]; then
  echo "Xcode 既にインストール済み ($1) → skip"
  exit 0
fi

if ! command -v xcodes >/dev/null 2>&1; then
  echo "⚠ xcodes が PATH に無い（darwin-rebuild switch 前？）→ skip。switch 後に手動で: xcodes install --latest --experimental-unxip --select" >&2
  exit 0
fi

# Not stdin alone: with stdout in a log, xcodes waits for the Apple ID and shows nothing.
if [ ! -t 0 ] || [ ! -t 1 ]; then
  echo "⚠ 非対話実行のため Xcode インストールを skip。手動で: xcodes install --latest --experimental-unxip --select" >&2
  exit 0
fi

echo "==> Xcode を xcodes で導入（Apple ID 認証を求められたら入力）"
xcodes install --latest --experimental-unxip --select
