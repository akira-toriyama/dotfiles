<!--
この文書は SKILL.md（英語・正本 — epic-ops skill）の和訳です。人間向け。
最新とは限りません — 基準: 英語版 @ 28d77ca。
同時更新はしない — 人間の指示があった時に、基準 commit からの差分を訳して基準を進める。
-->

---
name: epic-ops
description: active epic の切替または epic を閉じること（furrow epic activate / deactivate / done）を提案する前に使う — revisit が epic_all_done か epic_stuck を示した時、作業していた箱が終わった時、またはその 3 つのコマンドのどれかを実行しようとしている時。Claude が申請してよいのはどの場合だけか、申請が何を載せるか、コマンドが走ると何が起きるかを扱う。
---

# active epic の切替と epic を閉じること

どちらも、どの board でも人間の決定であり、Claude は申請する。このルールを
強制するのは、このページではなく PreToolUse hook `claude-epic-guard` である:
コマンドが走る前に、人間は正確なコマンドを示すダイアログに答える。このページが
持つのは、hook には判定できないことだけ — いつ申請するか、そしてどう申請するか。

| 操作 | コマンド | Claude | 人間 |
|---|---|---|---|
| active epic を切り替える | `furrow epic activate` / `furrow epic deactivate` | 申請する | 決める、ダイアログを承認する |
| epic を閉じる | `furrow epic done` | 申請する | 決める、ダイアログを承認する |

## Claude が申請してよい時

以下の場合だけで、それ以外には無い。申請は意図して稀に保つ: 1 件 1 件が人間への
切替の圧力になる。

| 申請の対象 | board の状態 | 合図 |
|---|---|---|
| 切り替える | active epic のメンバーがすべて done lane にある | revisit `epic_all_done` |
| 切り替える | active epic に未完了のメンバーがあり、Claude はそのどれも進められない: open なものはどれも人間の番か外部待ちであるか、または open なものが無く、残りは done lane の外に置かれている | revisit `epic_stuck` |
| 切り替える | active epic で 3 件以上の task が完了しており、かつ切り替えるほうが明らかに効率的 | なし — 効率の理由を 1 行で添える |
| 切り戻す | 一時的に切り替えた先の箱が終わった | なし — 同じ repo でその前に active だった箱を名指す。履歴からちょうど 1 つに定まらないなら、そう言う |
| 閉じる | メンバーがすべて done lane にある | revisit `epic_all_done` |

repo の `mandate` 箱に入る人間の指示には、activation へ至る独自の経路がある。
その正典は projects `docs/reserved-epics.md` の `mandate` 節。

箱を閉じたものとするのは、Claude がゴールから下す判断ではない: 大きな箱では、
人間がそれでも最後の確認 task を望むことがある。

申請を要しない唯一の閉じ方: `projects repo retire <owner/repo>` は、archived repo
だけに属する箱を閉じる（projects lint `repo-archived`）。archive したのは人間の
決定で、retire はそれを実行に移す（ユーザー決定 2026-11-23）。archived の印が無い
repo に向けたその `--force` は、引き続き人間の判断。

## 申請

メッセージは 1 通、そこで止まる — コマンドは、申請するそのターンでは走らない。

- 操作と、id とタイトルで示す箱
- 実測した状態: lane ごとのメンバー、そして board と突き合わせて数えたゴール
- 切替なら: 次に開く箱（宣言された後継、無ければ前の箱）とその理由

## コマンドの実行

実行するのは、人間が申請に答えた後だけ。続いて出るダイアログが、正確なコマンドを
人間の前に置く。その承認が決定である。

- 断られたら、それは「いいえ」を意味する。再試行しない。また、同じ書き込みに
  別のやり方（script、alias、別のバイナリ）で到達しない。
- サブエージェント内では、hook は訊く代わりに拒む。リクエストは親セッションに返す。
