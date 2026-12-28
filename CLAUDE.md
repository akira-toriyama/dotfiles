# Claude への作業指示（この repo 用）

個人の macOS 環境の dotfiles（aarch64-darwin / user: `tommy`）。
技術スタック: **nix-darwin + home-manager + chezmoi + 1Password**。

## 用語

この repo の正式な用語は [`docs/glossary.md`](docs/glossary.md) に従う。対象は、たとえば次のもの:

- 所有の層（`nix-darwin` / `home-manager` / `chezmoi` / `1Password`）
- chezmoi の prefix（`executable_` / `private_` / `modify_` / `create_` / `encrypted_` / `run_once_` / `run_onchange_`）
- build / apply のコマンド（`darwin-rebuild build/switch` / `chezmoi diff/apply/re-add`）
- 配布（`install.sh` / `aarch64-darwin`）
- 運用（`main` / `feature branch` / `pre-push hook`）

`Don't call it:` の側にある同義語は使わない。
詳細: [docs/reproduction-architecture.md](docs/reproduction-architecture.md) /
Claude Code の agent teams: [docs/agent-teams.md](docs/agent-teams.md) /
運用: [docs/operations.md](docs/operations.md)

**最終目標**: この機械を捨てても、新しい Mac で `install.sh` の 1 コマンドから同等の環境を再現できる状態を保つ。

## 構成（所有の分担 — 絶対の鉄則）

| 領域 | 所有者 | 場所 |
|---|---|---|
| パッケージ（nixpkgs にあるもの） | **home-manager** | `home/modules/packages.nix` |
| GUI / cask / 独自の tap / mas | **nix-darwin homebrew** | `system/modules/homebrew.nix` |
| macOS の defaults | **nix-darwin** | `system/modules/defaults.nix` |
| DSL を持つプログラムの設定（zsh など） | **home-manager** `programs.*` | `home/modules/*.nix` |
| 手で編集する生の dotfiles / バイナリの素材 | **chezmoi** | `chezmoi/dot_*` |
| secret（SSH の鍵 / PAT など） | **1Password** | repo に置かない（読み方は「secret の扱い」の節） |
| Claude への指示 / skills / agents / hooks | **chezmoi** | `chezmoi/private_dot_claude/` + `chezmoi/dot_local/bin/` + `chezmoi/dot_local/lib/claude-hooks/` |

**1 つのファイルに所有者は 1 つ。** Nix と chezmoi が同じファイルを両方で管理してはならない（事故の主な原因）。

## 入れ先を決める流れ

```mermaid
flowchart TD
    Start([何かを足したい]) --> Q1{種類は?}
    Q1 -->|GUI アプリ| Q2{cask の経路}
    Q1 -->|CLI ツール| Q3{nixpkgs に<br/>あるか?}
    Q1 -->|ランタイム<br/>node/python/go など| M[programs.mise.globalConfig.tools]
    Q2 -->|普通の cask| C1[homebrew.casks]
    Q2 -->|独自の tap 経由| C2[homebrew.taps + casks]
    Q2 -->|MAS のみ| C3[homebrew.masApps]
    Q3 -->|ある & 汎用の CLI| N1[home.packages]
    Q3 -->|macOS 専用 / nixpkgs が古い| C4[homebrew.brews]
```

**原則: 迷ったら Nix**（再現性 / Linux との互換 / hash の固定）。GUI や macOS との統合が要るもの（SSH agent / Spotlight / pkg-installer など）を、Nix に無理に入れない。

判断が分かれる例:

| 対象 | 選択 | 理由 |
|---|---|---|
| `_1password-cli` (op) | Nix | CLI で nixpkgs にあり、`op read` と `op-sa` の前提 |
| `1password` GUI | Brew cask | `.app`。SSH agent / op CLI との連携は cask に乗る |
| フォント（`font-*`） | Brew cask | cask はフォントを `~/Library/Fonts` に置くので、Spotlight やほかのアプリから見える |
| `docker` CLI | Brew cask（`docker-desktop`） | アプリ・CLI・`docker compose` が 1 つの cask に入っている |
| `mise` 本体 | home-manager `programs.mise` | `enable = true` で zsh の初期化まで自動で配線される |

## 配置の決まり

- `.chezmoiroot = chezmoi` — repo の root は Nix flake で、dotfile のソースは `chezmoi/` の下に置く。
- repo の運用のファイル（`README.md` `install.sh` `docs/` `.github/` `CLAUDE.md` など）は `chezmoi/` の**外**にあるので、`$HOME` には適用されない。
- `chezmoi/` の下のスクリプトは、`executable_` prefix で +x を再現する（**CI が強制する**）。
- 例外として、`run_*` / `modify_*` と `.chezmoiscripts/` の下のものは chezmoi 自身が実行するので、prefix は要らない。
- **スクリプトの言語は Python が既定** — 3.13、stdlib のみ、`unittest`、`scripts/` に置く。shell を使うのは、mise の Python 3.13 を保証できない場所だけ: `install.sh`、chezmoi の `run_*` スクリプト、`chezmoi/dot_local/bin/` の下の hook、`.githooks/`、`system/modules/scripts/` の下の launchd スクリプト、Nix に埋め込む wrapper。この一覧は Python を保証できない場所の下限であって、習慣で shell を選ぶ理由ではない — **迷ったら Python**。shell を選んだら、その `set` の行は [docs/scripts-inventory.md](docs/scripts-inventory.md) に従う。

## GitHub / CI

- **`main` が唯一の恒久の branch**（`rebuild` は 2026-05-27 に吸収して削除した。CI も main に対する 1 本の実行）。作業には短命の feature branch を切り、**PR を通して `main` に squash-merge する**（直接 push はしない）。
- **流れ**: `git checkout -b wo/<topic>` → 論理的な単位で commit → `git push -u origin <branch>` → `gh pr create` → CI 緑 → `gh pr merge --squash`（`--auto` でよい）。実例は [docs/operations.md](docs/operations.md) にある。
- **commit メッセージは gitmoji 駆動**（`<:gitmoji:>[(<scope>)]<sigil> <subject>`。版の信号を運ぶのは sigil で、gitmoji は何も決めない。Conventional の `<type>` の語は廃止した）。規約の正本は .github の [CONTRIBUTING.md](https://github.com/akira-toriyama/.github/blob/main/CONTRIBUTING.md)（[docs/commit-convention.md](docs/commit-convention.md) は fleet が配る案内で、機械の検査は `glyph lint`）。**push の前に: `glyph lint --range origin/main..HEAD`**（履歴には廃止した形式の commit がまだ残っているので、`git log` を手本にしない）。
- **CI の job（[.github/workflows/ci.yml](.github/workflows/ci.yml)、push と PR で起動）**:
  - `nix flake check --no-build` — Nix の型 / eval の検査（Linux runner）
  - `lint` — `scripts/lint` を 1 回で（ruff / mypy --strict / shfmt / shellcheck / actionlint / typos / lychee --offline / gitleaks / `.tmpl` は render した後に shellcheck / code span の中のパスの存在）。**同じコマンドが手元でも動く**: `nix develop .#lint --command scripts/lint`
  - `script test` — `scripts/` の unittest。**同じコマンドが手元でも動く**: `nix develop .#lint --command python3 scripts/run_tests.py`
  - 規約の検査 — `chezmoi/` の下の shebang 付きスクリプトに、`executable_` prefix を強制する（例外: `run_*` / `modify_*` / `.chezmoiscripts/`）
  - `chezmoi templates render` — すべての `.tmpl` を `execute-template` で検証する
- **merge の前に CI の緑を確かめる。** 失敗したら、**新しい commit** で直す（`--amend` / `--force` push / 履歴の書き換えが許されるかの正本は、「作業の絶対ルール」の 4）。
- **push のとき、pre-push hook（[.githooks/pre-push](.githooks/pre-push)）は chezmoi/ に触れる push に `chezmoi verify` をかけ、drift を警告するが push は止めない（警告のみ。2026-07-03 から、Claude が主導する運用のため）。** merge の前は live にまだ無いので、この警告が出るのが普通。live には、merge の後に `dotfiles-live` で届ける。恒久の関門は CI（darwin の build/switch の smoke + chezmoi apply + templates render）と、main の branch protection が担う。詳細 → [docs/operations.md §5.11](docs/operations.md)。

## secret の扱い（必ず守る）

- secret の値（API token / 鍵 / パスワード / PAT など）を print / log / echo すること、**commit メッセージ / コマンドの文字列 / テンプレート**にリテラルとして書くことは、**絶対にしてはならない**。
- secret は必ず**参照で**扱う: `$(op read "op://Vault/Item/field")` / `$(gh auth token)` / `$ENV_VAR`。
- chezmoi のテンプレートで secret を扱うときは `onepasswordRead "op://..."` を使い、`op signin` は済んでいる前提とする。
- **`home.file.*.text` に secret を書かない**（`/nix/store` は誰でも読める）。
- chezmoi に置く secret のファイルには、`private_` prefix（mode 600）か `encrypted_` prefix（age/gpg）が要る。

## 作業の絶対ルール

1. **検証の関門は必ず通す**:
   - chezmoi を編集したら → merge の前は、worktree で `chezmoi --source "$PWD" diff <target>` を打ち、live がどう変わるかを確かめる（`--source` が無いと、worktree ではなく元の checkout と比べる）。反映は merge の後に、サンドボックスの外で `dotfiles-live`、続けて `dotfiles-live --apply`（[docs/operations.md](docs/operations.md) の 4 節）
   - Nix を編集したら → `nix flake check` と `darwin-rebuild build`（非破壊）が通るまで switch しない
2. **`darwin-rebuild switch` は sudo のパスワード入力が要るので、コマンドを示してユーザーに実行してもらう**。`home/` だけの変更には要らない。sudo の要らない `home-manager switch` で、自分で反映する（[docs/operations.md](docs/operations.md) の 4 節）。
3. **生成のパイプラインを再導入しない。** 設定は静的なファイルで表す。
4. **破壊的な git 操作を避ける**: `--force` push / 履歴の書き換え / （push 済みの commit への）`--amend` は、ユーザーの明示の指示なしには禁止。
5. **この repo は Claude 主導（2026-07-03 から）**: 普通の git / gh / chezmoi / PR の操作（branch の作成、commit、push、PR の open/merge、`chezmoi diff`、`dotfiles-live --apply`、`home-manager switch`）は、毎回ユーザーに聞かずに実行してよい。auto mode が `dotfiles-live --apply` か `home-manager switch` を止めたら、別の方法を試さず、同じコマンドを `!` を付けてユーザーに打ってもらう。例外は上のルールにある: ① `darwin-rebuild switch`（sudo）— ルール 2 のとおり、コマンドを示してユーザーに実行してもらう ② 破壊的な git — ルール 4 のとおり、ユーザーの明示の指示があるときだけ ③ 検証の関門（ルール 1）は「聞く」ものではなく「自分で通す」もの。

## 既知の落とし穴（読まずに「直そう」としない）

- `sudo darwin-rebuild` は PATH を引き継がないので、フルパスで書く: **`sudo /run/current-system/sw/bin/darwin-rebuild ...`**。
- Determinate Nix との二重管理を避けるため、**`nix.enable = false`**（host の nix 用に設定済み）。`/etc/nix/nix.custom.conf` には触らない。
- switch した直後の親の shell は `__NIX_DARWIN_SET_ENVIRONMENT_DONE=1` を引き継ぎ、PATH の異常に見える偽陽性を出す。**新しい terminal か、`env -i HOME=$HOME /bin/zsh -l -c '...'` で確かめる**。
- `homebrew.onActivation.cleanup = "none"` はそのままにする。この Mac では `"zap"` に替えない。替えるのは、新しい Mac を作るとき（projects の t-e77z、ユーザーの決定 2026-12-27）。
- `homebrew.masApps` は使っていない（使っている MAS アプリは 0）。宣言しても、flake.nix の `bootstrapBrewOverride`（`lib.mkForce { }`。App Store にサインインしていない bootstrap/CI/VM で switch が失敗しないようにするもの）が live を常に空にする — 「宣言したのに入らない」は不具合ではない。詳細 → [docs/operations.md](docs/operations.md) の 3 節。
- `system.defaults` は **ByHost の domain（`-currentHost`）を書けない**。ディスプレイの配置と Finder の一部の細部は、activationScripts の中の `defaults -currentHost write` 以外に手が無い。
- **TCC/sandbox で守られた** macOS アプリ（Mail / Safari / Calendar など）の defaults は、switch が成功しても黙って適用されない。AI は「直し」を足して追いかけてはならない。
- chezmoi の run スクリプトは **`run_onchange_`**（冪等）を既定にする。`run_once_` は、本当に 1 回きりの bootstrap にだけ使う。
- chord の設定のパス（`dot_config/chord/private_config.toml`）は **4 か所**から指されている: `.tmpl` の `{{ include }}`、`verify-chord-*.yml` の `paths:`、`gen-chord-doc.py`。名前を変えるときは一緒に直す（PR #123 が古い参照を踏んだ）。設定の構文を release 済みの chord より先に進めると、`verify-chord-validate.yml`（tap の chord による厳密な検証）が壊れる。`.tmpl` 自体は読み取り専用で、ほかの repo への副作用は無い。詳細 → [docs/operations.md §5.7](docs/operations.md)。
- AI とユーザーが共有し、編集できるままにしたいファイル（例: `~/.claude/settings.json`）を、home.file に直接書かない（Nix store は immutable なので、AI が編集できなくなる）。**本当の仕組みは chezmoi の `modify_` スクリプト** — [`chezmoi/private_dot_claude/modify_settings.json`](chezmoi/private_dot_claude/modify_settings.json) は live を stdin で受け取り、必要なキーだけを保証し、残りはそのまま通す。`mkOutOfStoreSymlink` はこの repo では **1 か所も**使っていない（測定済み）ので、それを前提にしたものを書かない。

## よく使うコマンド（Claude が推測できないもの）

```sh
# Nix 側（system/packages）
nix flake check --no-build                                                       # eval のみ
nix run .#darwin-rebuild -- build --flake .#default --impure                     # 非破壊の build
nix run .#home-manager -- switch --flake .#default --impure                      # home/ だけを反映する（sudo なし）
sudo /run/current-system/sw/bin/darwin-rebuild switch --flake .#default --impure # 全部を反映する（home/ も）
sudo /run/current-system/sw/bin/darwin-rebuild --rollback                        # 1 世代戻す

# chezmoi 側（手で編集する dotfiles）
chezmoi --source "$PWD" diff <target>                                            # worktree の source ⇔ live（merge の前）
chezmoi --source ./chezmoi execute-template < <file.tmpl>                        # execute-template の検証（CI と同じ）
dotfiles-live                                                                    # origin/main ⇔ live（merge の後。届いていない target と打つコマンド）
dotfiles-live --apply                                                            # pull + その target だけの apply + 読み直し
chezmoi add <path>                                                               # live のファイルを取り込む（chezmoi/ の下へ）

# 1Password（secret の注入は op signin が済んでいる前提）
op read "op://Vault/Item/field"
```

## ロードマップの board

task は [`akira-toriyama/projects`](https://github.com/akira-toriyama/projects) の furrow board にある（`furrow ls -r dotfiles`）。
