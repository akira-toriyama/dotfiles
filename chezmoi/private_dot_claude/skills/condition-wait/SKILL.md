---
name: condition-wait
description: 条件を待つときに使う — ログに行が現れる（regex）、TCP のポートが開く、HTTP の endpoint が健全になる、ファイルができる、プロセスが終わる — until/sleep の polling のループを手で書く代わりに。exit code の契約がはっきりした wait4x のレシピと、既知の落とし穴。
---

# 条件待ちは wait4x（until+sleep を手で書かない）

> 出典: エージェント向けの CLI の調査（2026-07-03、実機で検証済み。採用の task = projects t-v1t1・done）。wait4x は nix で宣言済み（packages.nix）。

## exit code の契約

`0` = 条件が成立 ／ **`124` = timeout**（coreutils と互換・確実に見分けられる）／ `1` = その他（使い方のエラーを含む点だけが、自前の規約と違う）。

## ⚠️ 落とし穴 3 点（すべて実機で再現を確認済み）

1. **`-t` を必ず明示する** — 既定の timeout は、たった **10s**。
2. **exec の文字列に `$` を入れない** — wait4x が parse のときに**空の env で展開**して、消える。`$PID` などは、呼び出す shell の側で展開させる（下のレシピ 5 の形は安全）。
3. **exec と `-- 後続コマンド` を併用しない** — 引数が二重に使われるバグがある。後続は shell の `&&` でつなぐ。`--` が使えるのは tcp/http だけ。

## レシピ

```sh
# 1) ログに regex が現れるまで（+ 一致した行を表示）。ログの rotation に強い（poll のたびにファイルを開き直す）
wait4x exec 'grep -qE "READY" /path/app.log' -q -t 60s -i 500ms && grep -m1 -E "READY" /path/app.log

# 2) TCP のポート（tcp/http は `-- 後続` を使える）
wait4x tcp 127.0.0.1:5432 -q -t 60s

# 3) HTTP の健全性（--expect-body-regex / --expect-header / --expect-body-json も使える）
wait4x http http://127.0.0.1:8080/health --expect-status-code 200 -q -t 60s

# 4) ファイルの存在/空でないこと
wait4x exec 'test -s /path/artifact' -q -t 30s

# 5) プロセスの終了を待つ（$PID はこの shell が展開するので安全）
wait4x exec "kill -0 $PID" --invert-check -q -t 300s

# 6) AND の結合は && でつなぐ（CLI の 1 回の呼び出しで AND にできるのは、同じ種類の複数の対象だけ）
wait4x tcp 127.0.0.1:8080 -q -t 60s && wait4x exec 'grep -q ready /path/app.log' -q -t 60s
```

古い定石の `timeout 60 tail -F | grep -m1` は使わない: 素の macOS には `timeout(1)` が無く、一致した後も tail が生き続けて、pipeline が終わらない（SIGPIPE が働かないことを実証済み）。

## 見張っているもの

upstream の PR wait4x#506（`wait4x file FILE --expect-content-regex`）が merge されたら、レシピ 1 は 1 つのコマンドに畳める。
