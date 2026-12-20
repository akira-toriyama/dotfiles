---
name: cli-app-dev
description: 言語を問わず、CLI のアプリ/ツールを開発・変更するときに使う — 引数の文法、exit code、stdout/stderr の規律、設定ファイル、配布。言語固有の実装は go-dev（Go）/ mac-app-dev（Swift・macOS）を見る。自前の流儀を抽出したもの。
---

# CLI アプリの開発 — 自前の流儀

> facet（Swift）と furrow・cifail・pare（Go）の CLI の面から抽出した、**言語に依存しない** CLI の UX の知見。言語固有の実装の仕組みは `go-dev`（Go）/ `mac-app-dev`（Swift・macOS）、architecture は `software-architecture`（**macOS アプリ限定** — Go の CLI の構成は `go-dev`）を見る＝二重に管理しない。facet や各 repo に固有のサブコマンドの語彙は含めない。

## 引数の文法と UX
- POSIX/GNU の形: `--long-option`。`--help`/`--version` は、コマンド行のどこに置いても効く。
- **文法を 1 つに決めて、それを守り通す**。値を取る flag は、次のトークンを無条件に消費する＝負の値も通る（`--pos-x -1440`）。値が欠けていたら、はっきりと `exit 2` で失敗する。（例: facet/Swift は `--flag=VALUE` から `--flag VALUE` へ、互換の shim なしで一度に切り替えた。）
- **サブコマンド / 主語-動詞の形**（`tool DOMAIN --verb`）は、平らに並んだ flag の寄せ集めより、規模が大きくなっても保ちやすく、補完も自然になる。flag は、それが影響する動詞の下に置く。
- **正式な形は 1 つ**にし、値を取らない flag を、同義語として作らない。操作ごとに、明示の NAME/値を求める（短縮はユーザーの shell alias の仕事）。
- show/set は冪等にする。切り替えには、別に明示の `--toggle` を用意する（show で切り替えない）。
- 操作を対称にする: 新しい名詞は、表の行と dispatch の case を足すだけにし、名詞ごとの専用の flag を作らない。
- Go では、cobra/pflag が POSIX の文法・`SilenceUsage/Errors`・`ValidArgs`・補完を提供する＝実装は `go-dev`、ここは文法の方針だけ。

## エラー / exit code / ストリーム
- **exit code**: `0`=成功 / `2`=使い方の誤り が、**どのツールにも共通の核**。`1`=ツールの処理の失敗・`3`=内部/IO・`124`=timeout などは、ツールごとの追加のコード。typo や未知の名前では**はっきりと失敗し**（`exit 2` ＋ stderr）、黙って fallback しない。exit code は script や agent が分岐に使う**公開の API なので、意味を安定に保つ**。
- **stdout = パイプに流せる結果 / stderr = 診断・ログ**。正常な経路では、成功を告げる余計な出力をしない（Rule of Silence）。構造化したエラーは JSON でも stderr に出し、message の文字列ではなく field（`code`/`candidates`/`details`）で分岐させる。
- ユーザーが付ける識別子は、厳しい名前の規則で検証する: 空でない・先頭に `-` を置かない・空白や文法の文字（`: = ,`）を含まない。flag に見える値は拒否する（黙って誤って適用されるのを防ぐ）。
- Go の実装（名前付きの `Code` 型・`ExitCode(err)` という 1 つの集約点・`*core.Error` による発生源での分類・`errors.As`）は `go-dev`。

## アーキテクチャ
- **parser を、純粋で切り離した継ぎ目にする**: 純粋な引数の parser（純粋な parse の層。unit test でき、UI を持たない）が、argv を安定した内部の制御の表現に変える。不純な exit/stderr の殻は、I/O の殻の層に置く。文法を変えても、core に触れない。
- 言語ごとの同じ形: Go は `cmd → internal/cli(cobra) → pure core`（`go-dev`）、Swift/macOS は `software-architecture` を見る。ここは継ぎ目の原則だけ。

## 設定ファイル
- 設定ファイルは 1 つ = **読み取り専用の正本**。自動生成・自動書き込み・実行時の上書きの永続化をしない。CLI での上書きは、そのセッション限り。
- 範囲外/未知の値は、既定値に clamp する（typo が壊すのはその 1 つのキーだけで、アプリ全体ではない）。読むときは `effective*` アクセサを通し、生の optional を直接見ない。
- 最上位に裸のキーを置くより、名前付きの `[section]` のブロックにする（各 section が自己完結し、grep で探せる）。
- Go 固有の仕組み（raw と effective の struct の分離・pointer の scalar で省略とゼロを区別・go-toml/v2・XDG のパスの解決・`Lstat` で上書きしない init）は `go-dev`。

## スクリプト / 配布 / 危険
- 状態を変えるスクリプトには `--dry-run`（事前の確認）を付け、`/tmp/<script>.log` に tee する（`--silent` で外せる）。※長く動くサーバの、環境変数で有効にして既定では静かにする形とは、向きが逆。
- **Homebrew の tap で配布する**。release ごとの formula/cask の更新は CI で自動にし、**公開した後に、remote の url/sha が実際に変わったかを目で確かめる**（update-tap は、何も変わっていなくても成功を報告した前例がある）。言語ごとの release の仕組み（Go は GoReleaser の cask＋`glyph notes`。binary の formula は GoReleaser v2 で非推奨）は `go-dev`、GitHub の運用は `github-practices`。
- **黙って壊れる危険**: hotkey の runner（skhd/hammerspoon/chord）は、0 でない exit を握りつぶす → 古い binding が何も言わずに失敗する。文法を変えるときは、すべての binding を確かめ直す。
- **GUI と CLI を分ける**: キーボードショートカットの管理をアプリに入れない。組み合わせられる CLI を出し、skhd/Karabiner/hammerspoon でユーザーに配線してもらう（yabai+skhd の形）。
