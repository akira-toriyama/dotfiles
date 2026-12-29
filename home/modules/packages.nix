{ pkgs, ... }:

let
  proseLint = import ../packages/prose-lint.nix { inherit pkgs; };

  # goBuild: the default `build`, for a Go CLI with its main in ./cmd/<name>.
  goBuild = name: ''
    if command -v go >/dev/null 2>&1; then gobuild=go; gotc=local; else gobuild=${pkgs.go}/bin/go; gotc=auto; fi
    tree="$(mktemp -d "$cache/src.XXXXXX")"
    # EXIT fires when this subshell ends, after a build or a failure.
    trap 'rm -rf "$tree"' EXIT
    srcgit archive --format=tar "$rev" | tar -x -C "$tree"
    # The archive carries no .git, so runtime/debug's VCS stamp is empty and
    # `<tool> version` said only "<tool> dev" — the one identity a drill log
    # or bug report needs is exactly what this wrapper already holds (furrow
    # t-2nwt). Stamp it the way each repo's build.sh does, by -X on
    # <module>/internal/version: Version = `git describe` of the built ref (a
    # release tag, or tag-distance-sha past it; never --dirty, an archived
    # commit cannot be), Commit = the ref's sha, Date = its commit time. All
    # six tools share that package; a -X naming a symbol the tool lacks is
    # dropped by the linker without error (measured 2026-10-13).
    gob() { env -u GOROOT GOTOOLCHAIN="$gotc" "$gobuild" "$@"; }
    version="$(srcgit describe --tags --match 'v[0-9]*' --always "$rev")"
    committed="$(srcgit show -s --format=%cI "$rev")"
    ( cd "$tree" \
      && pkg="$(gob list -m)/internal/version" \
      && gob build -ldflags "-X $pkg.Version=$version -X $pkg.Commit=$rev -X $pkg.Date=$committed" -o "$bin.tmp.$$" ./cmd/${name} \
      && mv -f "$bin.tmp.$$" "$bin" && printf '%s\n' "$rev" > "$bin.rev" ) >&2
  '';

  # swiftBuild: `build` for the CLI of a Swift app (projects t-1xec, 2026-12-22). The
  # wrapper runs the bare executable, as a client of the running app; the app itself is
  # still started as a signed .app bundle by the repo's run.sh or by Homebrew, because
  # macOS ties the Accessibility permission to that signature.
  # A Swift release build from nothing takes minutes (facet 137 s; one merge on top of the
  # last build 56 s), so $tree and its .build stay in the cache and the next build is
  # incremental. read-tree, with an index of its own, rewrites
  # only the files that differ between the two commits; `git archive | tar` would give
  # every file a new mtime, and SwiftPM would compile them all again.
  # The lock covers $tree, which every call shares. A call that finds it taken runs the
  # previous build (the warning after the build says so) instead of queueing behind
  # a compile; with no previous build it waits.
  # swift is the Mac's own, from PATH; CommandLineTools suffices.
  swiftBuild = name: ''
    exec 9> "$cache/lock"
    if [ -x "$bin" ]; then
      /usr/bin/lockf -s -t 0 9 || { echo "another ${name} call is building ''${rev:0:12} now" >&2; exit 75; }
    else
      /usr/bin/lockf -s 9
    fi
    # The call that held the lock may have built this commit.
    if [ -x "$bin" ] && [ "$(cat "$bin.rev" 2>/dev/null || true)" = "$rev" ]; then exit 0; fi
    # SwiftPM runs git for the dependencies, so the caller's repository binding goes too.
    unset "''${repo_env[@]}"
    tree="$cache/src"
    mkdir -p "$tree"
    # Left behind by a killed call; the lock says nobody holds it now.
    rm -f "$tree/.index.lock"
    GIT_INDEX_FILE="$tree/.index" git -C "$src" --work-tree="$tree" read-tree --reset -u "$rev"
    ( cd "$tree" \
      && swift build -c release --product ${name} 9>&- \
      && cp .build/release/${name} "$bin.tmp.$$" \
      && mv -f "$bin.tmp.$$" "$bin" && printf '%s\n' "$rev" > "$bin.rev" ) >&2
  '';

  # sourceBuiltCLI: 自作 CLI を「呼ぶたびに source から最新ビルド」する wrapper。
  # brew/go install のスナップショットは stale 化するので、clone の `main` が動いたら
  # そのコミットを `git archive` で取り出して build（~/.cache へ）し、exec する。
  # 作業ツリー（HEAD）は見ない — 理由は本文のコメント。
  #
  # 6 本が名前以外バイト単位で同一だったので 1 箇所に畳んだ。コピーだったころ、
  # clone 不在ガード（下記）を glyph だけに足して残り 5 本が取り残される事故が起きている
  # ——共通の性質は共通の場所に置く。
  #
  # ・build go は PATH の go（＝mise 管理の toolchain。方針「言語は mise」）。go 不在の
  #   context でのみ ${pkgs.go} に fallback。
  # ・`env -u GOROOT`: a GOROOT from a go of another version stops the build with
  #   `compile: version … does not match go tool version …`. mise exports none
  #   (mise.nix), but the wrapper cannot choose its caller: a session or an app that was
  #   started with one still hands it down.
  # ・GOTOOLCHAIN は primary=local（mise go は "latest" 宣言なので floor を満たす前提。
  #   無断 toolchain DL をしない＝決定的）、fallback=auto（nixpkgs の go は pin が
  #   古くなり得て、go.mod floor 未満だと local ではハードエラー。switch 直後〜
  #   mise ツール導入前の窓で rundiff が PreToolUse hook から全 Bash 呼び出しを
  #   道連れにした実績 t-7t0w。auto なら必要 toolchain を自動取得して build 続行）。
  # ・(cd src) を subshell に閉じて cwd を保つ＝呼び出し元のディレクトリで実行され、
  #   そこの git origin / .furrow-pointer.toml 等の発見が効く。
  # ・出力は一時ファイル→atomic mv（並行起動でも壊れた binary を exec しない）。
  #
  # writeShellApplication は build 時に shellcheck を通し、errexit / nounset /
  # pipefail を先頭に注入する（旧 writeShellScriptBin + 手書き `set -eu` の置換）。
  # The body's one pipe is `git archive | tar`; under pipefail a failed archive
  # stops the build instead of handing tar an empty stream.
  #
  # prelude: shell run first, before any exec, for what one tool alone needs.
  # build: shell that builds commit $rev of $src into "$bin" and "$bin.rev" (goBuild,
  # swiftBuild above). It runs in a subshell with errexit on; exiting non-zero means
  # "not built".
  sourceBuiltCLI = { name, prelude ? "", build ? goBuild name }: pkgs.writeShellApplication {
    inherit name;
    text = prelude + ''
      src=/Volumes/workspace/github.com/akira-toriyama/${name}
      cache="''${XDG_CACHE_HOME:-$HOME/.cache}/${name}"
      bin="$cache/${name}"
      # Nothing moved since the last build: decide it from git's own ref files, with
      # shell builtins and no process. Asking git (below) takes three processes, and chord
      # runs `facet view --open tree` on a hotkey before a Space switch, so the time
      # until the exec is visible. A loose ref file outranks packed-refs, as in git.
      # Anything unexpected (no build yet, no such file, another commit) falls through to git.
      if [ -x "$bin" ] && [ -f "$bin.rev" ]; then
        built="$(< "$bin.rev")"
        loose="$src/.git/refs/remotes/origin/main"
        packed="$src/.git/packed-refs"
        if [ -f "$loose" ]; then
          if [ "$(< "$loose")" = "$built" ]; then exec "$bin" "$@"; fi
        elif [ -n "$built" ] && [ -f "$packed" ] && [[ "$(< "$packed")"$'\n' == *"$built refs/remotes/origin/main"$'\n'* ]]; then
          exec "$bin" "$@"
        fi
      fi
      # clone が無い機械（別 Mac・bootstrap 前・/Volumes/workspace 未マウント）でも
      # wrapper は PATH に居てしまう。素通しすると下の (cd "$src") が失敗し errexit が
      # 生の `cd: ... No such file or directory` のまま非 0 を返す。これは
      # `command -v <tool>` を可用性の判定に使う呼び出し側——glyph の commit-msg hook
      # ——を欺く: コマンドは在るのに必ず失敗する。
      if [ ! -d "$src" ]; then
        if [ -x "$bin" ]; then
          echo "⚠ ${name} の clone が無い ($src)。前回ビルドの $bin で続行 — source 追従が止まっており stale の可能性あり" >&2
          exec "$bin" "$@"
        fi
        # exit 0 で成功を装わない: script 中の `${name} ...` が pass に見える。
        echo "✘ ${name} の clone も前回ビルドも無い ($src)。ghq-get-mine を先に実行（/Volumes/workspace 未マウントなら先にマウント）" >&2
        exit 127
      fi
      # Build the local `main` ref, never the checkout's working tree: another
      # session's feature branch (a schema bump, say) must not become the binary
      # every other session runs (projects t-kqn7, 2026-09-13: repeat-v1 turned
      # every board read-only for an afternoon). `git archive` reads the ref
      # without touching that checkout's HEAD or index. Rebuild when the ref's
      # commit changes, recorded in "$bin.rev". `origin/main` first (every fetch
      # or pull in that checkout advances it; a local `main` only moves when
      # someone checks it out), then `main`, then HEAD (a clone with no remote).
      # Developing the tool itself runs it from its source dir (`go run ./cmd/…`).
      #
      # srcgit: git against $src with the CALLER's repository binding removed.
      # A git hook exports that binding — in a linked worktree GIT_DIR and
      # GIT_INDEX_FILE arrive as absolute paths — and GIT_DIR outranks `-C`:
      # unguarded, `rev-parse origin/main` answered for the caller's repo, never
      # matched "$bin.rev", and the rebuild archived the caller's tree and died
      # on a missing ./cmd/${name}, so every commit-msg / pre-push hook run from
      # a linked worktree failed (projects t-231v; measured again 2026-10-04 in
      # furrow and chord). The names come from git's own list, not a hand-kept
      # one. Scoped to a subshell on purpose: the tool exec'd at the bottom must
      # keep the environment its caller gave it — the caller's repository is
      # the one `glyph lint --stdin` or `furrow` is there to read.
      mapfile -t repo_env < <(git rev-parse --local-env-vars)
      srcgit() ( unset "''${repo_env[@]}"; exec git -C "$src" "$@" )
      ref=origin/main
      srcgit rev-parse -q --verify "$ref^{commit}" >/dev/null 2>&1 || ref=main
      srcgit rev-parse -q --verify "$ref^{commit}" >/dev/null 2>&1 || ref=HEAD
      rev="$(srcgit rev-parse "$ref^{commit}")"
      built="$(cat "$bin.rev" 2>/dev/null || true)"
      if [ ! -x "$bin" ] || [ "$built" != "$rev" ]; then
        # The rebuild runs in a subshell so that its failure can be survived
        # (below). `set -e` is restated inside it: the script turns errexit off
        # to read the status, and bash ignores errexit in a subshell that is
        # the condition of an `if` or an operand of `||`.
        set +e
        (
          set -e
          mkdir -p "$cache"
          ${build}
        )
        status=$?
        set -e
        # A rebuild that fails must not take the tool away while an earlier
        # build is on disk. Claude Code's Bash sandbox makes that failure
        # routine: it denies writes under ~/.cache, so the first sandboxed call
        # after origin/main moved died in mktemp with exit 1 (furrow five times
        # on 2026-12-14, cifail once on 2026-12-15). The next call outside the
        # sandbox rebuilds. Why not let the sandbox write the cache instead:
        # every call, sandboxed or not, execs the binary that directory holds.
        if [ "$status" -ne 0 ]; then
          if [ ! -x "$bin" ]; then
            echo "✘ ${name}: the build of ''${rev:0:12} failed (error above) and $cache holds no earlier build to run" >&2
            exit "$status"
          fi
          echo "⚠ ${name}: could not rebuild at ''${rev:0:12} (error above); running the previous build, of ''${built:0:12}. Expected inside Claude Code's Bash sandbox, where $cache is read-only: the next call outside the sandbox rebuilds." >&2
        fi
      fi
      exec "$bin" "$@"
    '';
  };
in
{
  # home-manager 管理のユーザーパッケージ（**非ランタイムの CLI**）。
  # 言語ランタイム（go/node/python/rust 等）は mise に一元化（home/modules/mise.nix の方針）。
  # cask / GUI / カスタム tap は nix-darwin の homebrew モジュール側で管理する。
  home.packages = with pkgs; [
    # === secret / GitHub 基盤（フェーズ2）===
    # 1Password CLI (`op`). Two scripts run it: run_after_provision-op-sa-token.sh
    # fetches the Service Account token once, after an `op signin`, and op-sa then
    # reads secrets with that token, with nobody at the keyboard.
    _1password-cli

    # GitHub CLI: 新PC での auth login（PAT は 1Password 経由で取得）/ repo clone 等の常用
    gh

    # === 常用 CLI（フェーズ4 / nixpkgs にあるものは Nix で管理）===
    chezmoi # dotfiles 管理本体
    ghq     # リポジトリ管理（go get 風 clone）
    jq      # JSON CLI

    # === 開発 util（t-e77z B-4: 未宣言 brew の仕分け宣言）===
    # xcodes: Xcode の版管理・install CLI（Swift 開発の複数 Xcode 運用）。
    # 新機の Xcode 導入もこれを使う: install.sh が `✓ 完了` の後に打つコマンドを出す
    # （mas/masApps ルートは不採用 — chezmoi/run_onchange_after_install-xcode.sh の冒頭参照）
    xcodes
    # aria2: 分割/再開ダウンローダ。xcodes が aria2c を見つけると
    # Xcode DL をこれ経由で高速化するため、xcodes とセットで宣言
    aria2
    # syft: SBOM generator. furrow's scripts/check.sh skips its local release
    # dry-run (goreleaser --snapshot runs syft for the `sboms:` pipe) when syft
    # is not on PATH, so dropping this silently thins that check.
    syft

    # === Claude Code を快適にする CLI ===
    # The Claude Code CLI itself is not here: the official native installer puts it in
    # ~/.local/bin (chezmoi/run_onchange_after_install-claude-code.sh says why). These are
    # the CLIs around it that Claude runs from Bash.
    # ripgrep / fd: Claude Code が Bash で多用する高速検索・ファイル探索。
    # 特に rg は非対話 PATH に無く `rg ...` が落ちていたので宣言して常用可能にする。
    ripgrep
    fd
    # yq-go (バイナリ名 yq): YAML 版 jq。GitHub Actions workflow 等の YAML を
    # 確実にパース・編集する（Python 版 `yq` ではなく mikefarah の Go 版）。
    yq-go
    # hyperfine: コマンドベンチマーク。自作 CLI の性能比較を体感でなく数字で出す。
    hyperfine
    # wait4x: 宣言的な条件待ち（tcp/http/exec 等、timeout つき・exit 124=timeout）。
    # until+sleep の手書きループ撲滅（projects t-v1t1）。使い方の正典は
    # ~/.claude/skills/condition-wait/SKILL.md（落とし穴もそこに記載）。
    wait4x
    # timeout: runs one command with a time limit, and exits 124 when the limit
    # ends it. It is here for a Mac on macOS 26: 26.5 ships none, while 27.3.1 has a
    # BSD one in /usr/bin (measured 2026-12-28). Not coreutils as a whole: its ls, date
    # and stat would come before the BSD ones on PATH, and scripts written for BSD break.
    (linkFarm "timeout" { "bin/timeout" = "${coreutils}/bin/timeout"; })

    # === screen recordings ===
    # ffmpeg cuts a recording into frames, and gifski turns the frames into a GIF.
    # Both are in the recipe of wand's scripts/capture-demo.swift; the mac-app-dev skill
    # and facet's CLAUDE.md use ffmpeg alone. Not Homebrew: its gifski depends on
    # openssl@4, whose post-install failed in each CI run read from 2026-11-24 to
    # 2026-12-12, and made `brew bundle` exit 1. The gifski of nixpkgs brings only
    # the libraries of ffmpeg, so the command needs its own line.
    ffmpeg
    gifski

    # === document typesetting ===
    # typst: compiles documents kept as text (markup plus data files) to PDF.
    # The repos that hold such documents carry no flake of their own, so this
    # is their only source of the compiler.
    typst

    # === lint 基盤（scripts/lint が呼ぶツール群）===
    # For use by name, outside the devShell. `scripts/lint` goes through
    # `nix develop .#lint`: ruff and mypy are only there, so a bare run stops at the
    # first gate. These come from the same flake.lock, but at the versions of the last
    # switch, which can differ from CI's until the next one.
    shellcheck # shell の lint。system/modules/scripts/*.sh 等の自己検証にも使う
    shfmt      # shell の formatter（scripts/lint の shfmt ゲート）
    actionlint # GitHub Actions workflow の静的チェック。push 前にローカルで拾う
    typos      # 散文・コード中の typo 検出
    lychee     # リンク切れ検査（PR は --offline、外部 URL は nightly）
    gitleaks   # commit 済みの秘密検出
    # The two that the Claude Code hook claude-prose-lint runs on a Markdown file
    # right after a Write or Edit. While either is missing, the hook skips it.
    proseLint.vale     # English prose
    proseLint.textlint # Japanese sentences, with the preset that .github/textlint.yml names
    # ruff / mypy はここに置かない: lint スイートの外で単独に叩く用途が無く、
    # devShells.lint の供給で足りている（brew にも入っていない）。

    # === the checks of the other repos ===
    # The scripts/check.sh of furrow, quern and other Go repos skips a tool that is not
    # on PATH, so a run that is green here can go red in CI. CI takes these three not
    # from this flake but from the reusable workflows of akira-toriyama/.github, so the
    # versions differ. One verdict is known to differ: `taplo fmt --check` reads hidden
    # directories such as .furrow/ here and not in CI (0.10.0 against npm's @taplo/cli
    # 0.7.0, measured 2026-12-27).
    # govulncheck fails on a module that needs a newer Go than the one that built
    # govulncheck. The fix is a newer nixpkgs in flake.lock.
    govulncheck # known vulnerabilities that Go code reaches
    zizmor      # security of GitHub Actions workflows
    taplo       # lint and format of TOML

    # === 再現テスト基盤（新 PC install.sh 自動検証）===
    # Tart: Apple Silicon ネイティブの macOS/Linux 仮想化。
    # cirruslabs/macos-sequoia-base イメージで「新 Mac 同然」の VM を立て、
    # install.sh の一発再現を確認できる (GitHub Actions の macos-15 runner も
    # 中身は Tart)。手元再現テストの起点。
    tart

    # === dotfiles drift 運用 helper ===
    # add-homebrew: homebrew.nix の brews/casks(+tap) に 1 行追記 (cask/formula 自動判定)。
    #   末尾で dotfiles-drift-check を呼んで md 再生成 + 通知まで自動。
    # dotfiles-drift-check: drift (homebrew/chezmoi/git) を再チェックして md 再生成 + 通知
    #   (launchd-drift.nix と同一 source)。詳細 md の「削除/install」コマンドに
    #   `&& dotfiles-drift-check` で chain される。
    # source はいずれも system/modules/scripts/*.sh (単一ソース)。
    #
    # この 2 本は wrapper 以外に launchd からも直接起動される
    # (launchd-drift.nix が `/bin/bash <store path>` で叩く)。writeShellApplication
    # が注入する errexit/nounset/pipefail は wrapper 側にしか掛からないので、
    # 2 経路の挙動を一致させるため **.sh 側の `set` 行を正本**に揃えてある
    # (どちらも `set -euo pipefail`)。注入分は同じ内容の二重適用で無害。
    (writeShellApplication {
      name = "add-homebrew";
      text = builtins.readFile ../../system/modules/scripts/add-homebrew.sh;
    })
    (writeShellApplication {
      name = "dotfiles-drift-check";
      text = builtins.readFile ../../system/modules/scripts/check-dotfiles-drift.sh;
    })

    # ghq-get-mine: GitHub 上の自分の active(非 archived)repo を GHQ_ROOT
    # (/Volumes/workspace) へ ghq レイアウトで一括 SSH clone。clone 済みは
    # no-op(冪等・-u なし = 既存 working copy 不可侵)。新 repo 作成後の追従や
    # 新 Mac ブートストラップ (install.sh の df_step ghq-get-mine) で実行。private は含み
    # fork と archived は除外。`--list` は clone せずに対象の一覧だけを出す(install.sh の
    # V5b が期待値に使う)。前提 = gh 認証 (or GITHUB_TOKEN) + GitHub への SSH 疎通。
    # 未整備なら 1 行 warn で fail-fast(SSH の 1Password 整備は projects t-eep4)。
    # pipefail はグローバルには効かせない: 前段の `ssh -T | grep` は ssh -T が
    # 正常時でも exit 1(GitHub does not provide shell access)を返し、grep 一致
    # での成功判定が pipefail だと ssh の非 0 に潰される。終端 fetch のみ変数捕捉で
    # 守る(下記)。errexit/nounset は writeShellApplication の既定どおり効かせる。
    (writeShellApplication {
      name = "ghq-get-mine";
      bashOptions = [ "errexit" "nounset" ];
      text = ''
      case "$*" in
        "" | --list) ;;
        *)
          echo "✘ ghq-get-mine: unknown arguments: $* (usage: ghq-get-mine [--list])" >&2
          exit 2
          ;;
      esac
      if ! ${pkgs.gh}/bin/gh auth status >/dev/null 2>&1; then
        echo "✘ gh 未認証。gh auth login するか GITHUB_TOKEN を設定して再実行" >&2
        exit 1
      fi
      # repo 一覧は一旦変数へ捕捉する。`gh … | ghq get` の直パイプだと終端 ghq の
      # exit code しか見ず、gh が実行時失敗(5xx / rate limit / token 失効)して空
      # stdout を吐いても ghq が空入力を no-op で exit 0 → 「1 件も clone せず成功」を
      # 返し warn も出ない。変数捕捉なら set -e が command-substitution の失敗で中断する。
      # A fork is left out unless it is named here: ghq clones the whole history, and one
      # fork alone (sprites) was 27 GB on 2026-12-28. zmk holds the branches of open
      # upstream pull requests. zmk-config-lantern-check is the public example that the
      # READMEs of zmk-vfx-beacon and zmk-vfx-lantern link to.
      repos="$(${pkgs.gh}/bin/gh repo list akira-toriyama --no-archived --limit 1000 \
        --json nameWithOwner,isFork --jq '.[]
          | select((.isFork | not) or (.nameWithOwner | IN(
              "akira-toriyama/zmk",
              "akira-toriyama/zmk-config-lantern-check"
            )))
          | .nameWithOwner')"
      if [ -z "$repos" ]; then
        echo "✘ gh repo list が空を返した(GitHub API 不調の疑い)。再実行してください" >&2
        exit 1
      fi
      if [ "$*" = --list ]; then
        printf '%s\n' "$repos"
        exit 0
      fi
      if ! ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=5 -T git@github.com 2>&1 \
          | grep -q "successfully authenticated"; then
        echo "✘ GitHub への SSH 認証が未整備(~/.ssh の鍵 / agent を確認して再実行)" >&2
        exit 1
      fi
      root="$(${pkgs.ghq}/bin/ghq root)"
      if [ "$root" != "/Volumes/workspace" ]; then
        echo "✘ ghq root が /Volumes/workspace でない ($root)。darwin-rebuild switch 済みか確認" >&2
        exit 1
      fi
      # ghq root = volume root のため、ghq の walker が macOS の root 所有システム dir
      # (.Spotlight-V100 / .Trashes / .fseventsd) を repo 処理ごとに踏んで warning を
      # 吐く（35 repo × 3 行 = 105 行がログを汚した。t-q77q）。既知 3 パターンだけを
      # stderr から filter する — 他の stderr(clone/exists 進捗・実エラー)は素通し・
      # streaming 維持・pipeline 終端は ghq のままなので exit code も従来どおり。
      # ※ GHQ_ROOT のサブディレクトリ移設は却下: 全 clone のパス churn に加え、
      #   Claude Code の project slug(= cwd パス由来)が全滅し memory 同期が壊れる。
      ghq_noise='/(\.Spotlight-V100|\.Trashes|\.fseventsd): Permission denied'
      printf '%s\n' "$repos" | ${pkgs.ghq}/bin/ghq get -p -P \
        2> >(grep -vE "$ghq_noise" >&2 || :)
      '';
    })

    # link-claude-memory: ~/.claude/projects/<slug>/memory（全 slug）を ghq clone した
    # claude-memory repo の projects/<slug>/ への symlink にする（clone が単一ソース・
    # Claude パスは link）。memory は Claude Code のプロジェクト（作業 cwd）単位なので
    # home slug 1 本の link では他プロジェクトの memory が同期されず初期化で消えた（t-tnc9）。
    # 旧実装は chezmoi run_onchange だったが、chezmoi apply(install.sh stage 1) は
    # clone(stage 2) より先に走る上、run_onchange は exit 0 を「実行済み」と記録して
    # 二度と再実行しない = 新 Mac では構造的に link されなかった（t-8qqz）。
    # clone の後(install.sh --phase2 / 手動)に呼ぶ冪等コマンド。新プロジェクトで memory が
    # 生えたら再実行すれば clone へ移送して link する。
    # 本文にパイプは無いので、注入される pipefail は挙動を変えない。
    (writeShellApplication {
      name = "link-claude-memory";
      text = ''
      proj="$HOME/.claude/projects"
      clone="$(${pkgs.ghq}/bin/ghq root)/github.com/akira-toriyama/claude-memory"
      if [ ! -d "$clone/.git" ]; then
        echo "✘ claude-memory の clone が無い ($clone)。ghq-get-mine を先に実行" >&2
        exit 1
      fi
      fail=0
      # ① 移送: 未 link の real dir を clone へ（copy → 検証 → 置換。両側に実体が
      #   ある slug は推測 merge せず報告だけして続行）
      for m in "$proj"/*/memory; do
        [ -e "$m" ] || continue
        [ -L "$m" ] && continue
        slug=$(basename "$(dirname "$m")")
        if [ -e "$clone/projects/$slug" ]; then
          echo "✘ $slug: local 実 dir と clone 側の両方に実体がある → 手動 merge して再実行" >&2
          fail=1
          continue
        fi
        mkdir -p "$clone/projects"
        cp -R "$m" "$clone/projects/$slug"
        if ! diff -rq "$m" "$clone/projects/$slug" >/dev/null; then
          echo "✘ $slug: clone への copy 検証に失敗（$m は温存）" >&2
          fail=1
          continue
        fi
        rm -rf "$m"
        echo "migrated $slug -> clone（要 commit & push）"
      done
      # ② link: clone に居る全 slug を symlink 化
      for d in "$clone/projects"/*/; do
        [ -d "$d" ] || continue
        slug=$(basename "$d")
        mem="$proj/$slug/memory"
        target="$clone/projects/$slug"
        if [ -L "$mem" ] && [ "$(readlink "$mem")" = "$target" ]; then
          continue
        fi
        if [ -e "$mem" ] && [ ! -L "$mem" ]; then
          echo "✘ $mem が実 dir のまま（①の merge 待ち）→ skip" >&2
          fail=1
          continue
        fi
        mkdir -p "$proj/$slug"
        ln -sfn "$target" "$mem"
        echo "linked $mem -> $target"
      done
      [ "$fail" -eq 0 ] && echo "claude-memory link 完了（全 slug）"
      exit "$fail"
      '';
    })

    # furrow: 開発中の source を常に最新ビルドして PATH のどこからでも叩くラッパ。
    # brew/go install のスナップショットは stale 化するので、呼ぶたびに source が
    # 変わっていれば incremental build（~/.cache に出力）して exec する。
    # ・Which go builds it, and why GOROOT is dropped: the comment on sourceBuiltCLI above.
    # ・GOTOOLCHAIN は primary=local（mise go は "latest" 宣言なので floor を満たす前提。
    #   無断 toolchain DL をしない＝決定的）、fallback=auto（nixpkgs の go は pin が
    #   古くなり得て、go.mod floor 未満だと local ではハードエラー。switch 直後〜
    #   mise ツール導入前の窓で rundiff が PreToolUse hook から全 Bash 呼び出しを
    #   道連れにした実績 t-7t0w。auto なら必要 toolchain を自動取得して build 続行）。
    # ・(cd src) を subshell に閉じて cwd を保つ＝呼び出し元のディレクトリで実行され、
    #   そこの .furrow-pointer.toml 発見が効く
    # ・出力は一時ファイル→atomic mv（並行起動でも壊れた binary を exec しない）
    #
    # The prelude names a Claude Code session to furrow, in FURROW_AS: `furrow
    # sync` writes the name into its commit (as=). All sessions here share one
    # checkout of the board and one git identity, so only that name tells their
    # sync commits apart (projects t-77bt, t-p9sd). It is `cc-` and the first 8
    # characters of the session's id. A FURROW_AS the caller set wins; outside
    # Claude Code nothing is set. A cloud session runs no wrapper, so it has no
    # FURROW_AS unless it exports one.
    (sourceBuiltCLI {
      name = "furrow";
      prelude = ''
        if [ -z "''${FURROW_AS:-}" ] && [ -n "''${CLAUDE_CODE_SESSION_ID:-}" ]; then
          export FURROW_AS="cc-''${CLAUDE_CODE_SESSION_ID:0:8}"
        fi
      '';
    })

    # pare: same always-fresh-from-source wrapper as furrow. pare is a
    # pure stdin→stdout filter, so the (cd src) subshell only scopes the build;
    # the exec runs in the caller's cwd. Rebuilds only when cmd/internal/go.*
    # change; atomic mv so a concurrent invocation never execs a half-built bin.
    (sourceBuiltCLI { name = "pare"; })

    # cifail: furrow と同型の source-build ラッパ（開発中の source を常に最新ビルド）。
    # cifail は呼び出し元 cwd の git origin から owner/repo を導出するので、
    # (cd src) は build 用の subshell に閉じ、exec は呼び出し元 cwd のまま実行する
    # ＝ どの repo checkout の中からでも `cifail` がその repo を対象にできる。
    (sourceBuiltCLI { name = "cifail"; })

    # prq: the same source-build wrapper. One call returns a pull request's CI
    # and merge state as one line. Like cifail it reads the caller's cwd (the
    # git origin, and the current branch when no pull request is named), so
    # the exec runs there. claude-pr-state-guard decides with `command -v prq`
    # whether to send `gh pr checks` here: this wrapper on PATH is what turns
    # that hook on.
    (sourceBuiltCLI { name = "prq"; })

    # quern: the same source-build wrapper. It answers SQL about the JSON on stdin
    # and reads nothing else. ~/.cache/quern also holds what the quern repo's own
    # scripts download (duckdb/, golangci-lint/ and so on), so nothing here may
    # clear that directory as a whole.
    (sourceBuiltCLI { name = "quern"; })

    # glyph: furrow と同型の source-build ラッパ。commit 規約（gitmoji → semver →
    # notes）の正本 CLI で、これが PATH に居ないと規約違反は push して CI が回るまで
    # 分からない（t-g6z9 の事故: scope の大文字 1 文字で commit-lint exit 3 → force-push
    # と CI 再実行 1 往復）。commit 前に `glyph lint --range origin/main..HEAD`。
    # cifail と同じく呼び出し元 cwd の git を読む（--range / --stdin いずれも）ので、
    # (cd src) は build 用 subshell に閉じ exec は呼び出し元 cwd のまま実行する。
    # `glyph hook install` が書く commit-msg hook もこの wrapper を PATH 越しに呼ぶ。
    # ただし hook の graceful degrade は `command -v glyph` で判定するので、wrapper が
    # nix profile に居る限り常に真＝hook 側は clone の有無を知り得ない。したがって
    # clone 欠落時に何が起きるかはこの wrapper の責任で、下の分岐が引き受ける。
    (sourceBuiltCLI { name = "glyph"; })

    # The Swift apps' CLIs: clients of the running app (`facet view --open tree`,
    # `chord config --validate`), and glance, which is only a CLI. The policy and what
    # each repo's install script does beside these wrappers:
    # https://github.com/akira-toriyama/.github/blob/main/docs/app-cli-on-path.md
    (sourceBuiltCLI { name = "facet"; build = swiftBuild "facet"; })
    (sourceBuiltCLI { name = "wand"; build = swiftBuild "wand"; })
    (sourceBuiltCLI { name = "perch"; build = swiftBuild "perch"; })
    (sourceBuiltCLI { name = "chord"; build = swiftBuild "chord"; })
    (sourceBuiltCLI { name = "glance"; build = swiftBuild "glance"; })

    # sprite-sender: the Mac side of the Prospector Dongle's daily sprite swap
    # (zmk-vfx-beacon tools/sprite-sender; canon t-mxb7). Not sourceBuiltCLI,
    # because what runs is a signed .app bundle and not a bare executable. The
    # rule is the same: never the checkout's working tree, because the
    # LaunchAgent (system/modules/sprite-sender.nix) calls this wrapper every
    # morning, and a session's feature branch must not become that run. It archives origin/main's tools/ into
    # ~/.cache/sprite-sender as the clone last fetched it (the wrapper never
    # fetches: a merge reaches the morning run once the clone has fetched
    # it), where package.sh builds and signs
    # SpriteSender.app, and execs the bundle's executable from there. macOS
    # judged the morning run's Bluetooth permission by its responsible
    # process, this wrapper's bash, and not by the app (zmk-vfx-beacon's
    # CLAUDE.md, the TCC log of 2026-11-09). SIGN_IDENTITY names chord-dev,
    # the identity in this Mac's login keychain, so that the app keeps its
    # signature whatever package.sh's default is. swift, git, codesign and
    # security come from /usr/bin, which a LaunchAgent's PATH has
    # (CommandLineTools suffices; no Xcode).
    (writeShellApplication {
      name = "sprite-sender";
      text = ''
        src=/Volumes/workspace/github.com/akira-toriyama/zmk-vfx-beacon
        cache="''${XDG_CACHE_HOME:-$HOME/.cache}/sprite-sender"
        app="$cache/SpriteSender.app"
        bin="$app/Contents/MacOS/sprite-sender"
        if [ ! -d "$src" ]; then
          if [ -x "$bin" ]; then
            echo "⚠ zmk-vfx-beacon の clone が無い ($src)。前回ビルドの $app で続行 — source 追従が止まっており stale の可能性あり" >&2
            exec "$bin" "$@"
          fi
          echo "✘ zmk-vfx-beacon の clone も前回ビルドも無い ($src)。ghq-get-mine を先に実行（/Volumes/workspace 未マウントなら先にマウント）" >&2
          exit 127
        fi
        mapfile -t repo_env < <(git rev-parse --local-env-vars)
        srcgit() ( unset "''${repo_env[@]}"; exec git -C "$src" "$@" )
        ref=origin/main
        srcgit rev-parse -q --verify "$ref^{commit}" >/dev/null 2>&1 || ref=main
        srcgit rev-parse -q --verify "$ref^{commit}" >/dev/null 2>&1 || ref=HEAD
        rev="$(srcgit rev-parse "$ref^{commit}")"
        if [ ! -x "$bin" ] || [ "$(cat "$cache/rev" 2>/dev/null || true)" != "$rev" ]; then
          mkdir -p "$cache"
          tree="$(mktemp -d "$cache/src.XXXXXX")"
          trap 'rm -rf "$tree"' EXIT
          srcgit archive --format=tar "$rev" tools | tar -x -C "$tree"
          ( cd "$tree/tools/sprite-sender" && SIGN_IDENTITY=chord-dev ./package.sh >/dev/null ) >&2
          rm -rf "$app"
          mv "$tree/tools/sprite-sender/SpriteSender.app" "$app"
          printf '%s\n' "$rev" > "$cache/rev"
          rm -rf "$tree"
        fi
        exec "$bin" "$@"
      '';
    })

    # canon-dongle: canon's scripts/dongle.py from outside its checkout — the
    # key LEDs' palette set or asked and their effect picked (the day's with
    # --daily) through the Imprint Dongle, the device list, the firmware
    # check. Python standard library only, on the Command
    # Line Tools' /usr/bin/python3, the interpreter dongle.py's header names as
    # its floor (3.9) and the one a LaunchAgent's PATH resolves: no build, no
    # nix python. Like sprite-sender it never runs the checkout's working tree
    # — the LaunchAgent (system/modules/sprite-sender.nix) calls it every
    # morning after the sprite swap — and archives origin/main's scripts/, as
    # the clone last fetched it (never fetched here, as sprite-sender's), into
    # ~/.cache/canon-dongle, the directory rather than the one file because
    # dongle.py imports stamp.py from beside itself (so no `python3 -I`, which
    # drops that directory from the import path). `check` reads the build's
    # digest through git and so needs a clone, not this archive: give it
    # `--repo <clone>`; its `--ref origin/main` reads the ref, never the tree.
    (writeShellApplication {
      name = "canon-dongle";
      text = ''
        src=/Volumes/workspace/github.com/akira-toriyama/canon
        cache="''${XDG_CACHE_HOME:-$HOME/.cache}/canon-dongle"
        script="$cache/scripts/dongle.py"
        if [ ! -d "$src" ]; then
          if [ -f "$script" ]; then
            echo "⚠ canon の clone が無い ($src)。前回取り出した $script で続行 — source 追従が止まっており stale の可能性あり" >&2
            exec /usr/bin/python3 "$script" "$@"
          fi
          echo "✘ canon の clone も前回の取り出しも無い ($src)。ghq-get-mine を先に実行（/Volumes/workspace 未マウントなら先にマウント）" >&2
          exit 127
        fi
        mapfile -t repo_env < <(git rev-parse --local-env-vars)
        srcgit() ( unset "''${repo_env[@]}"; exec git -C "$src" "$@" )
        ref=origin/main
        srcgit rev-parse -q --verify "$ref^{commit}" >/dev/null 2>&1 || ref=main
        srcgit rev-parse -q --verify "$ref^{commit}" >/dev/null 2>&1 || ref=HEAD
        rev="$(srcgit rev-parse "$ref^{commit}")"
        if [ ! -f "$script" ] || [ "$(cat "$cache/rev" 2>/dev/null || true)" != "$rev" ]; then
          mkdir -p "$cache"
          tree="$(mktemp -d "$cache/src.XXXXXX")"
          trap 'rm -rf "$tree"' EXIT
          srcgit archive --format=tar "$rev" scripts | tar -x -C "$tree"
          rm -rf "$cache/scripts"
          mv "$tree/scripts" "$cache/scripts"
          printf '%s\n' "$rev" > "$cache/rev"
          rm -rf "$tree"
        fi
        exec /usr/bin/python3 "$script" "$@"
      '';
    })

    # projects: board の規約 CLI（projects の scripts/projects_cli.py）を checkout の外から
    # 叩くラッパ。sourceBuiltCLI と同じ「常に source を反映する」性質だけを持たせ、build 段階は
    # 持たない —— 実体が Python stdlib のみで、cache も incremental build も要らないため
    # （＝ Go 用の sourceBuiltCLI には乗せない）。
    # ・cd しない: projects_cli.py は `Path(__file__).resolve().parent.parent` で root を解決し、
    #   sub script を絶対パスで exec し、furrow 呼び出しには自分で cwd=root を渡す。呼び出し元の
    #   cwd に依存する箇所が無いので cd は不要で、呼び出し元の cwd をそのまま保てる
    #   （cwd を保つために subshell を要した furrow 側とは事情が違う）。
    # ・python3 は PATH でなく nixpkgs 固定（go を PATH 優先にする sourceBuiltCLI とは逆）:
    #   go は go.mod の floor に合わせる必要があるが、こちらは版の制約が無い。PATH 優先は
    #   mise の python 未導入の窓（bootstrap 前・switch 直後）で落ちるだけで得が無い。
    # ・clone 不在で素通ししない: `command -v projects` を可用性判定に使う呼び出し側を欺く
    #   （コマンドは在るのに必ず失敗する）。sourceBuiltCLI と同じ理由・同じ exit 127 に揃える。
    #   あちらの「前回ビルドで続行」fallback は build 成果物が無いので存在しない。
    (writeShellApplication {
      name = "projects";
      text = ''
        cli=/Volumes/workspace/github.com/akira-toriyama/projects/scripts/projects_cli.py
        if [ ! -f "$cli" ]; then
          echo "✘ projects の clone が無い ($cli)。ghq-get-mine を先に実行（/Volumes/workspace 未マウントなら先にマウント）" >&2
          exit 127
        fi
        exec ${pkgs.python3}/bin/python3 "$cli" "$@"
      '';
    })

    # jscpd-check: the fleet's duplication measurement from any checkout — the
    # pinned command of .github's docs/jscpd-adoption.md with nothing to
    # retype. That document is the decision record (t-x13w, t-cj3q): jscpd stays
    # an on-demand tool and is never a gate.
    # ・Never wire it into CI or a hook, and never give it a threshold; the
    #   record has the reasons, and the condition that would reverse them.
    # ・The exit status is ALWAYS 0, a usage error included: nothing can gate
    #   on this command, by accident or on purpose. What that costs is paid
    #   on stderr — every route that takes no measurement says so, the ERR
    #   trap included. --fail-on-empty covers the route that jscpd reports as
    #   success with only a warning: no file analysed.
    # ・jscpd's own flags are not passed through, and `--config` points at an
    #   empty file: a .jscpd.json or a package.json "jscpd" key in the current
    #   directory would otherwise bring a threshold, an exit code or other
    #   reporters back in (measured on 5.4.4).
    # ・The report is held and printed at the end. Piped straight through, a
    #   reader that closes early (`| head`) aborts jscpd with exit 134
    #   (measured on 5.4.4), and a finished measurement would be announced as
    #   none. When jscpd fails, the report is dropped: it says "No duplicates
    #   found" for a scan of nothing.
    # ・--since hands jscpd the merge base, not REF: against a REF that moved on
    #   after the branch left it, a copy that REF has since removed is listed
    #   as new (measured on 5.4.4).
    # ・The version is an exact pin and moves only together with that document.
    # ・npx comes from PATH (node is mise's): a tool run on demand does not
    #   bring a nixpkgs node into the closure.
    (writeShellApplication {
      name = "jscpd-check";
      text = ''
        version=5.4.4
        baseline='**/.git/**,**/.claude/**,**/docs/superpowers/plans/**,**/node_modules/**,**/pnpm-lock.yaml,**/Package.resolved,**/go.sum'

        usage() {
          cat <<EOF
        Usage: jscpd-check [--since REF] [--prose] [--waive GLOB]... [PATH]...

        Measure copy-paste duplication under the PATHs (default: the current
        directory) with jscpd $version and the fleet's baseline ignore list, and print
        jscpd's report: every clone, then duplicated lines and tokens per format.

        A clone is a run of 100 or more equal tokens over 5 or more lines, or, marked
        "similar", two functions whose structure scores 0.8 or more. Test files, very
        small functions, shell and Nix are not compared for structure.

        It measures; it does not judge. There is no threshold, and the exit status
        is always 0: this command cannot fail a script or a hook. When it took no
        measurement — a usage error, no npx, jscpd failing, zero files analysed —
        stderr says so. Nothing should gate on it: it calls an old clone new when an
        unrelated edit touches it, and it does not find a copy that has drifted apart.

        Options:
          --since REF    List only the clones that this branch added: those that are not
                         in the merge base of REF and HEAD. Uncommitted files count. So
                         does an old clone whose text the branch changed, by renaming a
                         variable for example. The table still counts every clone.
          --prose        Markdown only, and a clone from 50 tokens and 1 line: the
                         short repeated passage that the code setting is too coarse to
                         report.
          --waive GLOB   Also ignore files matching GLOB; repeat for more. For files
                         alike by construction:
                           canon   --waive 'keymap-drawer/**'
                           chord   --waive 'config.schema.json' --waive 'docs/schema/**'
          -h, --help     Show this help.

        Files are compared only with files under the PATHs. With --since, all PATHs are
        in one git repository.

        No file is analysed when the PATH as typed runs through an ignored name
        (.claude/, node_modules/ — cd into such a directory and run without a PATH),
        when every file there is excluded (the ignore list, a waiver, .gitignore) or
        smaller than one clone, or when nothing there is in a format jscpd reads.

        A jscpd config in the current directory (.jscpd.json, package.json) is not
        read.

        What --prose cannot see:
          - a paraphrase — only near-verbatim repetition is a clone;
          - one text in two languages;
          - a passage of less than about 150 characters, in English or in Japanese: it
            is below 50 tokens, where URLs, table syntax and stock phrases outnumber
            the real repetition.

        The baseline's reasons, and why this is not a gate:
          https://github.com/akira-toriyama/.github/blob/main/docs/jscpd-adoption.md
        EOF
        }

        # Every way out is exit 0. `|| true`: with stderr closed the echo fails,
        # and that must not become the exit status.
        no_measurement() {
          echo "jscpd-check: $1 — no measurement was taken" >&2 || true
          exit 0
        }
        # errexit is injected by writeShellApplication; without this it is a
        # non-zero way out for any step nobody expected to fail.
        set -o errtrace
        trap 'no_measurement "an internal step failed at line $LINENO"' ERR

        prose=0
        since=""
        ignore=$baseline
        paths=()
        while [ $# -gt 0 ]; do
          case "$1" in
            -h | --help)
              usage || true
              exit 0
              ;;
            --prose) prose=1 ;;
            --since)
              [ $# -ge 2 ] && [ -n "$2" ] || no_measurement "--since needs a REF"
              case "$2" in
                -*) no_measurement "--since needs a REF, got '$2'" ;;
              esac
              since=$2
              shift
              ;;
            --waive)
              [ $# -ge 2 ] && [ -n "$2" ] || no_measurement "--waive needs a GLOB"
              case "$2" in
                -*) no_measurement "--waive needs a GLOB, got '$2'" ;;
                *,*) no_measurement "a GLOB cannot contain a comma (jscpd splits its ignore list on them); pass --waive once per pattern" ;;
              esac
              ignore="$ignore,$2"
              shift
              ;;
            --)
              shift
              paths+=("$@")
              break
              ;;
            -*) no_measurement "unknown option '$1' (see --help)" ;;
            *) paths+=("$1") ;;
          esac
          shift
        done
        [ ''${#paths[@]} -gt 0 ] || paths=(.)
        command -v npx >/dev/null 2>&1 || no_measurement "npx is not on PATH (node comes from mise)"

        args=(--config ${pkgs.writeText "jscpd-check-no-config.json" "{}\n"}
          --ignore "$ignore" --fail-on-empty)
        if [ "$prose" -eq 1 ]; then
          args+=(--min-tokens 50 --min-lines 1 --format markdown)
        else
          args+=(--min-tokens 100 --similarity=0.8)
        fi
        if [ -n "$since" ]; then
          # The repository is the first PATH's, not the current directory's, as
          # it is for jscpd.
          dir="''${paths[0]}"
          [ -d "$dir" ] || dir="$(dirname -- "$dir")"
          base="$(git -C "$dir" merge-base "$since" HEAD)" ||
            no_measurement "no merge base of '$since' and HEAD in the repository of '$dir'"
          args+=(--baseline-from-ref "$base" --new-only)
        fi

        rc=0
        report="$(npx --yes "jscpd@$version" "''${args[@]}" -- "''${paths[@]}")" || rc=$?
        [ "$rc" -eq 0 ] || no_measurement "npx jscpd@$version exited $rc"
        # `|| true`: a reader that closed early did not undo the measurement.
        cat <<<"$report" || true
        exit 0
      '';
    })
  ];
}
