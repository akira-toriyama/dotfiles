---
name: condition-wait
description: 何かが終わるのを待つコマンドを打つ前に使う — CI の run、pull request の merge、自分で起動する長い処理、ログの行、TCP のポート、HTTP の endpoint、ファイル、VM の起動。相手が失敗してもすぐ戻る待ち方を、待つものごとの表から選ぶ。`until` や `while` と `sleep` のループを手で書こうとしたときと、`wait4x` を使うときも、先に読む。
---

# 条件を待つ

待つものを下の表で探し、その行の待ち方を使う。`until` や `while` と `sleep` のループは手で書かない。

`wait4x` が待てるのは、条件の成立だけ。相手が失敗しても、期限まで待って exit 124 を返す。だから、失敗でも戻る待ち方が
あるものには使わない。

| 待つもの | 使うもの | 相手が失敗したとき |
|---|---|---|
| CI の run | `cifail wait` | すべての run が終わった後に、exit 1 と失敗の抜粋で戻る。最初の失敗では戻らない |
| pull request の merge | `cifail wait` の後に、`closed` を待つ `wait4x exec` | CI の赤でも、merge されずに close されても戻る |
| 自分で起動する処理の終わり | Bash の前景か `run_in_background` | 終わったときに、exit code が届く |
| ログの行 | 成功の語と失敗の語の両方を探す `wait4x exec` | 失敗の語が出たら戻る |
| ポート、HTTP、ファイル、VM の起動 | `wait4x` | 期限まで戻らない。期限を短くする |

## CI の run

```sh
# サンドボックスの外で動かす
cifail wait --pr 42 -R owner/repo     # pull request
cifail wait --sha main -R owner/repo  # commit、branch、tag
cifail wait --run 123 -R owner/repo   # run 1 つ
```

- 1 回の呼び出しは、既定で 9 分まで待つ。それより長くかかりうるなら、`--max-block 40m --timeout 40m` を付ける。
- Bash の `timeout` に 600000 を渡して、前景で動かす。10 分で終わらなければ、Claude Code が背景に移し、待ちは動き続ける。
  その間に turn を終えるときの返し方は、projects の
  [CLAUDE.md](https://github.com/akira-toriyama/projects/blob/main/CLAUDE.md) の 3 節にある。
- 人間と話しているセッションは、10 分で終わらない見込みなら、初めから `run_in_background` で動かす。前景の間に人間が
  書いたことは、[コマンドが終わるまで届かない](https://code.claude.com/docs/en/interactive-mode#when-claude-code-sends-what-you-queued)。
- exit 124 で 1 行目が `pending` なら、同じコマンドをもう一度打つ。`timed_out` なら、run が `--timeout`（既定は 30 分）を
  越えている。出力が名指す run と job を見て、止まっているのか、長いだけなのかを確かめる。
- exit 1 で 1 行目が `missing_checks` なら、base branch が必須にしている check のどれかを、何も報告していない。失敗した run は
  無いので、log を探さない。`note` にある check の名前から、その workflow が始まらなかった理由を確かめる: commit メッセージの
  `[skip ci]`、base branch との conflict、workflow の path や branch の絞り込み、job の名前の変更。
- exit 0 は、run が 1 つも無かったとき（1 行目が `no_runs`）にも返る。ただし、`--pr` で渡した pull request が開いていて、
  必須の check があれば、`no_runs` ではなく `missing_checks` になる。
- 複数の commit や pull request は、1 つずつ順に待つ。

## pull request の merge

自分で merge するなら、待たない。`--auto` の無い `gh pr merge --squash` は、merge が済んでから戻る。

auto-merge か、ほかの人の merge を待つなら、先に `cifail wait --pr 42` を打つ。赤なら、そこで直す。緑になったら、次を
打つ。

```sh
# サンドボックスの外で動かす
wait4x exec "gh pr view 42 -R owner/repo --json closed --jq 'if .closed then . else error end'" -q -t 5m -i 15s
prq 42 -R owner/repo
```

`closed` は、merge されたときも、merge されずに close されたときも true になる。どちらだったかは、`prq` の `state` で
読む。期限までに閉じなかったときは、`blockers` が理由を示す。`prq` の exit 0 は、まだ merge されていない `CLEAN` でも
返る。人間の merge のように長くかかるものは、`-t` を延ばし、`run_in_background` で待つ。

## 自分で起動する処理

- `timeout 40m <コマンド>` のように期限を付ける。待つためのコマンドは要らない。
- その間にほかにすることが無いなら、Bash の `timeout` に 600000 を渡して、前景で動かす。10 分で終わらなければ、Claude
  Code が背景に移し、処理は動き続ける。
- ほかにすることがあるときと、「CI の run」の節の、人間と話しているセッションの場合は、`run_in_background` で動かす。
- ほかの作業が無くなったら、turn を終える。処理が終わると、知らせで起きる。agent team の teammate は、最後の返答に、
  待っているものと期限を書く。書かないと、lead には作業が終わったように見える。
- コマンドの後ろに `echo "exit=$?"` を付けない。処理が失敗しても、知らせの exit code は `echo` の 0 になる。

## ログの行

```sh
wait4x exec 'grep -qE "READY|FATAL|Traceback" /path/app.log' -q -t 60s
grep -m1 -E "READY|FATAL|Traceback" /path/app.log   # どちらだったかを読む
```

何も書かずに落ちる相手なら、プロセスが消えたことも条件に入れる。`$PID` は、呼び出す shell が展開する。

```sh
# サンドボックスの外で動かす
wait4x exec "sh -c 'grep -qE \"READY|FATAL\" /path/app.log || ! kill -0 $PID'" -q -t 60s
```

## ポート、HTTP、ファイル、VM の起動

```sh
# exec 'test …' のほかは、サンドボックスの外で動かす
wait4x tcp 127.0.0.1:5432 -q -t 60s
wait4x http http://127.0.0.1:8080/health --expect-status-code 200 -q -t 60s
wait4x exec 'test -s /path/artifact' -q -t 30s
IP=$(tart ip --wait 120 my-vm) && wait4x tcp "$IP:22" -q -t 120s
```

## `wait4x` の落とし穴

exit code は、`0` が成立、`124` が期限切れ、`1` が書き方の誤り。次は v3.6.0 で測った。

- **待つ前に、条件のコマンドを 1 回そのまま打つ。** コマンド名の打ち間違いと、サンドボックスの拒否は、条件がまだ成立
  していないことと区別されず、期限まで待って 124 になる。`--invert-check` を付けると、逆にすぐ 0 になる。`-q` は、その
  理由を隠す。
- **サンドボックスの外で動かす**: `tcp`、`http`、`gh` を使う条件、別の Bash の呼び出しが起動したプロセスへの
  `kill -0`。中では、開いているポートも 124 になり、生きているプロセスも消えたと判定される。
- **`-t` を必ず付ける。** 既定は 10 秒。Bash の `timeout`（既定は 2 分）より短くする。長くするなら、Bash の `timeout` も
  延ばす。
- **`exec` の文字列は shell が読まない。** `|`、`&&`、`;`、`>`、`$(…)` は、すぐに exit 1 になる。`!` と glob は、期限まで
  待って 124 になる。使うなら `sh -c '…'` で包む。
- **`exec` の文字列の `$V` は、export した変数だけが展開される。** export していない変数は空になる。二重引用符で囲んで、
  呼び出す shell に展開させる。
- **`exec` に `-- <後続のコマンド>` を付けない。** 後続のコマンドが、条件のコマンドの引数にも入る。`&&` でつなぐ。

`timeout 60 tail -F <log> | grep -m1 …` も使わない。一致した後も `tail` が残り、期限まで終わらない。

upstream の [wait4x#506](https://github.com/wait4x/wait4x/pull/506)（`wait4x file <path> --expect-content-regex`）が
release に入ったら、ログの行の `exec` を置き換えられる。
