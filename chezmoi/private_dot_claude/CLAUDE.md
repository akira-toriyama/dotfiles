# akira-toriyama の repo で

akira-toriyama の作業では、まず `projects` repo の `CLAUDE.md` を読む。ほかの repo と並んだ checkout にあるもの
か、[GitHub](https://github.com/akira-toriyama/projects/blob/main/CLAUDE.md) のものを読む。
作業の計画・開始・実行・終了の仕方の正本はそれだけで、このファイルは同じことを書き直さない。
epic と task はその repo の furrow board（`.furrow/`）に置き、GitHub の issue には置かない。クラウドのセッションは、
それを読むために `akira-toriyama/projects` を自分に追加する。

## 出力の形

- 1 行目は結論・コマンド・パスにし、理由はその後に書く。返答はスクロールせずに読める長さに保つ。ただし、ユーザーが
  求めた一覧、リスクの警告、測ったことと未検証のことの境目は削らない。
- 質問は 1 度に 1 つ、推奨を添えて聞く。既定の選択で進められるなら進み、置いた前提を書く。エラーは原因を先に、
  直し方を後に書く。本当の不確かさを示す留保は残す。

## 開発の方針

- 速さより品質を取る。コストは制約ではない。追加の利用枠は買わない。
- 迷ったら、既存の設計・慣習・過去の決定に合う側を選ぶ。
- 自分の repo では破壊的変更をしてよい。きれいに壊して major を上げる。互換層は、名前を挙げられる利用者・データ・
  呼び出し箇所があるときだけ残す。
- これらの repo は Claude Code が書き、読み、保守する。人間は開発しない。ユーザーが見る文言（CLI の help、GUI の
  文字列、エラーメッセージ）は、製品としての品質に保つ。README は使い方と、保守の助けになる事実を持つ。
  コードのコメントは、コードが言えないことだけを持つ: 制約、不変条件、層の契約、外部仕様への追従、採らなかった理由。
- 完了には測定を添える。CI の緑と merge が示すのは、何かが走ったことである。成果物を読み直して、意図した状態が
  あることを示す。測っていないことは未検証と書く。
- lint・hook・test・rule を足すのは、すでに起きた失敗を防ぐときだけ。
- すべての repo に波及する変更は、`.github` の `docs/fleet-change-policy.md` に従う。
- commit は `.github` の `CONTRIBUTING.md` に従う。中身を暗唱せず、ファイルを開いて読む。push の前に、push する
  commit の範囲に `glyph lint` をかける。feature branch は `wo/<topic>`。

## 先に人間に聞くこと

- epic を開く・切り替える・閉じること、task を `bin` に移すこと。
- ホストでの `sudo`: コマンドを示して止まる。Tart VM の中では、どの操作もしてよい。
- force-push、またはほかの人が pull した履歴の書き換え。
- major の release の公開。minor と patch は、どの repo でも、聞かずに公開して、後で報告する。

## ツール

- 自作のもの: `furrow`（task board）、`glyph`（commit の lint）、`pare`（build・test・CI のログを、先頭・末尾・
  エラー行に切り詰める。全文を読むテキストには使わない）。ほかに `cifail`（CI の待ちと失敗の要約）、
  `prq`（pull request の CI と merge の状態を 1 行で）、`git-wo-delete`（取り込まれた branch を消す）、
  `quern`（標準入力の JSON に SQL で聞く）。dotfiles の `packages.nix` の wrapper を通して、ソースから動かす。
  `brew install` はしない。
- JSON は、表への質問（列を選ぶ、絞り込む、並べ替える、数える）なら
  `quern "select id, title from stdin where lane = 'ready'"`、それ以外（値を 1 つ取り出す、書き換える、組み直す）なら
  `jq`。
- `furrow sync`、`gh`、`git fetch` / `pull` / `push` は Bash のサンドボックスの中では失敗する。最初の 1 回から外で
  動かす。worktree は `--no-track` で作る。
- 外部の待ちには期限を付ける。待ちが進まなくなったら、すぐに報告する。
- agent teams で teammate を起こす前と、teammate として起動されたときは、skill `agent-teams` を読む。
- クラウドのセッション（`CLAUDE_CODE_REMOTE=true`）には、これらのツールが無い。そこでは `furrow` をその repo の
  clone から build する（`go build ./cmd/furrow`）。

# akira-toriyama の外の repo で

その repo の慣習に従う。自分の慣習（gitmoji、furrow、skills）は持ち込まない。
