---
name: agent-teams
description: akira-toriyama の repo で、Claude Code の agent teams の teammate を起こす前（lead）と、teammate として起動されたときに使う — lead を起動する場所、teammate への指示の書き方、週の使用率で決まる teammate の数、画面に出ない teammate の様子の見方、review 役の起こし方、lead の交代の仕方、実装役と review 役の手順、自分の worktree への入り方と片付け、結果の返し方。名前を付けない subagent と Workflow には使わない。
---

# agent teams

lead と teammate の手順。誰が何をするかの規則は、projects の
[CLAUDE.md](https://github.com/akira-toriyama/projects/blob/main/CLAUDE.md) にある。手順の理由になる事実、測った版、
出典は、dotfiles の [docs/agent-teams.md](https://github.com/akira-toriyama/dotfiles/blob/main/docs/agent-teams.md) に
ある。

## lead: teammate を起こす前に

- 次の 4 つを確かめる。1 つでも違えば teammate を起こさない。初めの 2 つのどちらかが違うときは、lead を起動し直すよう
  人間に頼む。
  - **teammate が別のプロセスになる。** `jq -r .teammateMode ~/.claude/settings.json` が `tmux` を返す。ほかの値だと、
    teammate は lead のプロセスの中で動き、自分の worktree に入れない。そのときは、起動し直す前に `chezmoi apply` も
    頼む。
  - **`/Volumes/workspace/github.com/akira-toriyama` で起動している。** 1 つの repo だけを直す epic でも同じ。
  - **epic が直す repo が、すべて信頼済みである。** docs の
    [Trust in the target repos](https://github.com/akira-toriyama/dotfiles/blob/main/docs/agent-teams.md#trust-in-the-target-repos)
    のコマンドで確かめる。まだの repo があれば、その repo で一度 Claude Code を開いて信頼の確認に答えるよう、人間に
    頼む。Claude は代わりに答えない。
  - **自分が Opus で動いている。** 違えば、Opus に切り替えるよう人間に頼む。
- **週の使用率で、起こす人数を決める。** `claude-team-status` をサンドボックスの外で実行し、`usage` の行の `week` を読む。
  全部の lead を合わせた値である。行が無いのは読めなかったときで、余裕があることは示さない。理由は stderr に出る。

  | `week` | lead がすること |
  |---|---|
  | 95% 未満 | 別々の task の teammate を、並列に起こしてよい |
  | 95% 以上、98% 未満 | 動いている teammate が 0 人になってから、1 人ずつ起こす。review 待ちの task があれば、新しい実装役より先に review 役を起こす |
  | 98% 以上 | 起こさず、teammate が戻るのを待つ。99% でまだ動いていれば、`TaskStop` で止めて、残りを task の本文に書く |

  同じ task の実装役と review 役は、使用率に関係なく、順番に動かす。
- **大きい作業は、始める前に同じ `week` を読み、途中で上限に届きそうならリセットの後に回す。** 消費は見積もらず、task の
  `effort` で代える。

  | `week` | 新しく始めてよいもの |
  |---|---|
  | 80% 未満 | どの epic と task でもよい |
  | 80% 以上、95% 未満 | `effort` が 2 以下の task。3 以上の task と、途中で止まると困るもの（全 repo への展開など）は後に回す |
  | 95% 以上 | 新しい epic は始めない。始めてよい task は上の段と同じで、上の表のとおり 1 人ずつ起こす |

  すでに始めた task は、この表では止めない。後に回すときは、次の 3 つをする。

  1. 次にやる task 1 本だけを、`furrow set <id> --lane waiting --start <日時>` で止める。日時は、`usage` の行の
     `resets` に年を足して、`2027-01-03T07:00` の形で書く。`due` は付けない。
  2. その task の本文の先頭に、`## この task を見つけたセッションへ` を書く: 始める前に確かめること、人間に聞くことと
     その文、最初に打つコマンド。確かめて、まだ始められなければ、`furrow set <id> --start +1d` で 1 日延ばす。
  3. 人間への報告に、いつ、何を始めるかを 1 行で書く。

  日時が過ぎると、`furrow brief` と `furrow lint`（`start-passed`）がその task を出す。引き継ぎ task と、セッションの中の
  予約は要らない。見つけたセッションは、本文の先頭のとおりに始める。
- **渡す task の `dep` が、全部終わっていることを確かめる。** `furrow sync` をサンドボックスの外で実行してから、
  `furrow show <id> --json --no-body | jq -c .blocked_by` を打つ。`[]` なら、全部終わっている。id が出たら、その task が
  終わるまで起こさない。furrow は、`dep` が終わっていない task を `in-progress` に入れる書き込みを断る（exit 2、
  `ready-blocked`）ので、起こしても teammate は task を始められない。
- **指示は、task の id と「`agent-teams` の skill を読む」を基本にする。** 足りないことは、指示ではなく task の本文に
  書く。
- **結論を変えうる決定とユーザーの意向は、起こす前に task の本文に書く。** 作業中の teammate に `SendMessage` で
  送っても、その turn が終わるまで届かない。途中で変わりうるものは、どの段の前に本文を読み直すかも書いておく。
- **Agent の `name` は、CLAUDE.md の 1 節と 3 節の形にする。** teammate は、その末尾から自分の役割を読む。
- **Agent の `model` は、Fable で起こす task にだけ付ける。** 値は `fable`。付けなければ、teammate は Opus で動く。どの task を
  Fable で起こすかは、`usage` の行の `Fable` と `week` で決める。上の段から見て、最初に当たる段に従う。

  | `Fable` | Fable で起こす task |
  |---|---|
  | 95% 以上 | 無し。Opus で足りる task は Opus で起こし、足りない task はリセットまで待つ |
  | `week` より 10 ポイント以上低い | agent `fable-architect` の description の条件に当たる task と、難所かどうか迷った task |
  | それ以外 | description の条件に当たる task だけ |

  簡単な task は、`Fable` が余っていても Opus で起こす。Fable が使う分は `week` にも入る。
- 指示に、対象の repo の worktree の path を書かない。teammate は、自分で作った worktree で作業する。上の場所で起動した
  lead では、hook の `claude-fanout-cwd-guard` はこれを止めない。
- Agent の呼び出しに `isolation` を付けない。teammate ではなく subagent になる。
- Agent が次のどちらかで失敗したら、同じ指示で起こし直す。
  - `Lock file is already being held`: 1 つの応答で 10 人以上を起こすと、一部がこれで失敗する。
  - `respawn pane failed: fork failed: Device not configured`: 原因は不明。2 回続けて失敗し、3 回目で起きたことがある。
    続けて失敗したら、次のコマンドをサンドボックスの外で `run_in_background` で動かし、終わる前（50 秒以内）に起こし直す。
    このコマンドは、空いている端末を 1 つ開いたままにする。

    ```sh
    python3 -c 'import os,time; m,s=os.openpty(); print(os.ttyname(s),flush=True); time.sleep(50)'
    ```

## lead: 画面に出ない teammate の様子を見る

teammate は、lead が作った別の tmux server の pane で動き、人間の画面には出ない。その pane にだけ出る質問には、lead が
見るまで誰も気づかない。`claude-team-status` は、teammate ごとに、名前、pane、状態、task の lane を 1 行ずつ出し、その下に
週の使用率を出す。どの使い方でも、サンドボックスの外で実行する。

- **teammate を起こしたら、`claude-team-status --wait 60` を `run_in_background` で 1 つ動かしておく。** 人間の答えを
  待つ teammate か、プロセスが落ちた teammate が出たとき、週の使用率が 95% か 98% を越えたときに、そこで終わる。どれも
  無いまま 60 分たっても終わるので、動かし直す。
- 今の様子だけを見るときは、引数なしで実行する。

exit 3 は、次のどれかの teammate がいることを示す。Claude Code は失敗として伝えるが、command の失敗ではない。

- `asks-pane`: 答える場所は、その teammate の pane になる。command が出した `tmux … attach …` の 1 行を別の terminal に
  貼って答えるよう、人間に頼む。答えた後は、その terminal を閉じてよい。
- `asks-lead`: 答える場所は lead の画面になる。
- `dead`: teammate のプロセスが無い。`TaskStop` で止め、task の本文と、`claude-task-check <id>` が出す worktree に残った
  ものを見てから起こし直す。

exit 4 は、週の使用率が 95% か 98% を越えたことを示す。始めたときに 98% 以上なら、すぐに exit 4 で終わる。Fable で動く
teammate がいる間は、`Fable` の値でも同じに終わる。`usage` の行を読み、「teammate を起こす前に」の表のとおりにする。`Fable`
の値で終わったのなら、表は Fable の teammate にだけ当てる。その後は、次のどちらかで動かし直す。

- 98% 未満: 同じ `claude-team-status --wait 60`。
- 98% 以上: `claude-team-status --wait 60 --until-usage 99`。99% になると、exit 4 で終わる。

exit 1 は、teammate の様子を読めなかったか、`--wait` の間に使用率を 3 回続けて読めなかったことを示す。理由は、エラーに
書いてある。

人間に頼むときは、会話に書き、同じ応答で `PushNotification` も 1 回呼ぶ。文面には、止まっている teammate の名前と、
答える場所を書く。`Not sent` と返ったら（端末が使用中、通知が切ってある、など）、呼び直さず、会話だけでよい。答えが
済むまで `--wait` はすぐに終わるので、人間が答えた後に動かし直す。

## lead: teammate が返してきたら

「CI 待ち、期限 HH:MM」という返答は、完了ではない。teammate は、背景で動かした待ちが終わると、自分で起きて続ける。止めずに、
次の返答を待つ。待っている間に送った伝言は、すぐに届く。

人間の答えを待っている間に teammate が戻ったら、人間への返答は、済んだことの 1〜2 行と、もう聞いてある質問の題だけにする。
表と理由を付けて聞き直すのは、動いている teammate が 0 人になったときの 1 回だけ。

1. 返ってきた結果を、task の本文と `origin` で確かめる。`furrow sync && claude-task-check <id>` を、サンドボックスの外で
   実行する。pull request とその merge commit が入った branch、残った worktree と branch、本文の結果・見つけたもの・
   review・review 役への引き継ぎの中身、`バグ:` の行、この task を待っていて今始められる task、epic の判定と次にすることが
   出る。この command は返ってきた作業の良し悪しを判断しないので、出た中身は自分で読む。`not shown` の行があれば、
   `the rest:` のコマンドも打つ。exit 1 は、読めなかったものがあることを示す。
2. 作業を終えた teammate を `TaskStop` で止める。実装役も、review のために残さない。review 役は、pull request、branch、
   task の本文から始める。人間の答えを待っている teammate は止めない。`task_id` には teammate の
   名前を渡す。止めるまで、teammate の pane とプロセスは残る。Agent が `no space for a new pane` で失敗したら、結果を
   確かめた teammate を止めてから起こし直す。
3. review 待ち（`pr` の行に `waits for a review` と出る）なら、CLAUDE.md の 4 節に従って、同じ task の次の review 役を
   起こすか、人間に返す。review 役への指示は、実装役への指示と同じ形にする。pull request の URL と引き継ぐことは、
   返してきた teammate が task の本文に書いている。週の使用率のために review 役を起こせないときは、pull request を draft の
   まま置き、リセットの後に起こす。

## lead: 交代する

hook の `claude-context-note` が「lead の交代を人間に申請してください」と会話に出したら、必ず申請する。それが出るまでは、
lead からは申請しない。人間に交代を頼まれたときも、手順は同じ。

交代するかどうかは、人間が決める。断られたら、teammate を起こすことも含めて、今までどおり続ける。次に申請するのは、同じ
注意がもう一度出たとき。

1. 新しい teammate を起こさずに、動いている teammate が 0 人になるのを待つ。lead が終わると、teammate も止まる。
   返ってきた teammate は `TaskStop` で止める。review 待ちで返ってきた task も、次の review 役を起こさない。その pull
   request は、2 の下書きに出る。
2. 引き継ぎの本文を、自分の scratchpad のファイルに書く。
   - 先に、人間に聞いて答えの無い質問を、projects の CLAUDE.md の 3 節のとおり task にする。
   - `furrow sync && claude-lead-brief <epic> > <scratchpad>/handover.md` を、サンドボックスの外で実行する。下書きが
     Markdown で出る: 進み、開いている pull request、残った worktree、残りの task、この lead の始まりの後に merge された
     pull request、人間の答え待ち。exit 1 は、読めなかったものがあることを示す。下書きの「読めなかった」のところは、
     自分で調べて埋める。
   - 下書きの `## 人間の答え待ち` には、label `question` の `waiting` の task が、この epic と `fleet/question` の分だけ
     並ぶ。ほかの epic の質問は、その epic の lead が持つ。task の下に前の引き継ぎの文章が出たら、答えの無い質問を task に
     して下書きを作り直し、作り直した下書きからその文章を消す。
   - 下書きに、command が出さない `## 次の一手` を足す。無いファイルは、4 の command が断る。書くのは、次にすることと
     その理由、pull request の無い済んだこと。task の本文の節を読ませるときは、題だけでなく、そのまま打てる
     `furrow show <id> --section '<見出し>'` を書く。
   - 決まったことは、それが変える task の本文に書く。epic 全体の決定だけは、`furrow note <epic>` で epic の本文に書く。
   - epic の本文に「lead の交代」の節があれば、残すものを下書きか task の本文に移す。
3. 人間に交代を申請する。引き継ぎは task として渡す。その task は、YES の後に 4 の command が作るので、自分では作らない。
   質問は、行うことを 3 つとも名指しする: 「引き継ぎ task を作り、新しいタブで次の lead を起動し、このタブを閉じて、
   lead を交代していいですか？」。auto mode は、人間が何を承認したかを会話から読む。同じメッセージで最後の報告
   （projects の CLAUDE.md の 3 節）をし、「人間の答え待ち」の task の質問を全部入れる。質問は、題ではなく、その task の
   本文の先頭にある。
4. 人間が YES と答えたら、`claude-lead-handover <epic> --body-file <scratchpad>/handover.md` を、サンドボックスの外で
   1 回実行する。YES に一言が添えてあれば、変えずに最後の引数で渡す: `… '<一言>'`。command は、引き継ぎ task を作り、
   board を sync し、次の lead を起動する。次の lead が動き出すと、このタブは会話ごと閉じる。
   - 3 の報告で聞いた質問は、答えが出たものも出なかったものも、command の前に、projects の CLAUDE.md の 3 節のとおりに
     片付ける。1 つでもあれば、`claude-lead-brief <epic>` を打ち直し、引き継ぎのファイルの `## 人間の答え待ち` の節を、
     出たものに入れ替える。前の引き継ぎの文章がまた出たら、また消す。
   - epic の本文に「lead の交代」の節があれば、command の前に消す:
     `furrow edit <epic> --body-file <path> --expect-updated <updated>`。`<updated>` は、本文を読んだときの
     `furrow show <epic> --json` の `updated`。
   - エラーで終わったら、このタブは閉じていない。新しいタブを開く前に断られたのなら、エラーが求めることをして、同じ
     command をもう一度実行する。引き継ぎ task は 2 つにならない。新しいタブを開いた後なら、エラーに書いてある command
     のとおりにする。command が書いていないエラーなら、もう一度は実行せず、そのタブを見るよう人間に頼む。
   - auto mode に止められたら、別の方法を試さず、人間が打つ 1 行を示す:
     `! claude-lead-handover <epic> --body-file <path> ['<一言>']`
   - 引き継ぎを書く時と次の lead を起動する時が離れるなら（furrow の版の切り替えなど）、`--no-start` を付ける。task を
     作って sync するだけで終わる。その後に `claude-lead-handover <epic>` を打つと、その task で次の lead を起動する。

**引き継いだ lead** は、最初に引き継ぎ task を読み、「理解した。」を付けて閉じる: `furrow done <task> --note '理解した。'`、
続けて `furrow sync`。開いたままだと、次の交代を `claude-lead-handover` が断る。人間が手で起動した lead には、hook の
`claude-tell-pending` が、開いている引き継ぎ task を session の始まりに出す。

## teammate

task の進め方は、projects の [CLAUDE.md](https://github.com/akira-toriyama/projects/blob/main/CLAUDE.md) の 3 節と
4 節に従う。

**役割は、自分の名前の末尾で決まる**: `-impl` は実装役、`-review` と `-review2` は review 役、`-plan` は計画役。名前に
役割が無ければ、lead の指示に従う。計画役と、測るだけ・調べるだけの teammate は、worktree が要らないので、
「結果を返す」に進む。

### ファイルを書き換える前に、自分の worktree に入る

1. docs の [Before a teammate calls `EnterWorktree`](https://github.com/akira-toriyama/dotfiles/blob/main/docs/agent-teams.md#before-a-teammate-calls-enterworktree)
   のコマンドで、自分が pane の teammate であることを確かめる。**in-process なら `EnterWorktree` を呼ばず**（lead まで
   worktree に移る）、何も書き換えずに、最後の返答で lead に返す。
2. 起動した場所が対象の repo でなければ、`cd` で移る。移れたことは、`cd` とは別の、次の応答の
   `git rev-parse --show-toplevel` で確かめる。`cd` の入ったコマンドが 0 以外で終わると、そのコマンドの中では移れていても、
   場所は元に戻る。戻っていたら、`cd` だけをもう一度打つ。それでも戻っていたら、1 と同じく lead に返す。
3. `git fetch origin` を、サンドボックスの外で実行する。
4. `EnterWorktree` を呼ぶ。実装役は `name: <topic>`。review 役は、`<topic>` の後に自分の名前の末尾を付ける:
   `name: <topic>-review`。`<topic>` は、pull request の branch `wo/<topic>` から取る
   （`gh pr view <URL> --json headRefName,headRefOid`）。この `--json` に `mergeStateStatus` を足さない。hook の
   `claude-pr-state-guard` が、`&&` や `;` でつないだ残りも含めて、コマンドを丸ごと止める。merge の状態と CI は
   `prq <URL>` で読む。
5. branch に移る。`git branch -m` での改名は、サンドボックスの中で失敗する。
   - 実装役: `git switch -c wo/<topic>` で作る。
   - review 役: `git switch wo/<topic>` で、前の teammate が残した branch に移る。`git rev-parse HEAD` が 4 の
     `headRefOid` と違えば、何も書き換えずに lead に返す。手元に branch が無いと（別の PC で作った branch）、
     サンドボックスの中では upstream の設定を書けずに途中で失敗し、HEAD は `worktree-…` のまま残る。もう一度
     `git switch wo/<topic>` を打てば移れる。upstream は付かないので、push は `git push origin wo/<topic>` で打つ
     （2026-12-26 に測った）。
6. 2 で別の repo に移ったなら、worktree の中の `CLAUDE.md` を読む。`cd` しただけでは読み込まれない。

worktree に入った後は、同じ repo の元の checkout やほかの worktree で git を動かさない。`git -C` でも `cd` の後でも、
Claude Code がコマンドを丸ごと断る。`origin/main` は、worktree の中で読む（`git show origin/main:<path>`）。

### 切れ目ごとに、週の使用率を見る

全部の test の前、CI の後、次の直しに移る前に、次の 1 行を打つ。サンドボックスの中で動く。作業中は lead の伝言が届かない
ので、自分で見る。

```sh
jq -r '.cachedUsageUtilization | "\((now - .fetchedAtMs / 1000) / 60 | floor) min old", (.utilization.limits[] | select(.group == "weekly") | "\(.scope.model.display_name // "week") \(.percent_precise)%")' ~/.claude.json
```

- 読むのは `week` の値。自分が Fable で動いているなら、`Fable` の値も読み、大きいほうで決める。
- **98% 以上なら、新しいことを始めない。** commit と push をし、残りを task の本文に書いて `furrow sync` で送り、「merge の
  前に lead に返す」のとおりに返す。98% 未満なら、ふだんどおり続ける。
- `min old` が 15 より大きいか、値が出なければ、`claude -p "/usage" --safe-mode --no-session-persistence </dev/null` を
  サンドボックスの外で 1 回打ち、`Current week` の行を読む。

### 一時ファイルは自分の scratchpad に置く

一時ファイルは、system prompt が示す自分の scratchpad に置く。Bash の `$TMPDIR` も、hook の `claude-session-env` が
scratchpad に向けている。`/tmp` と `/tmp/claude-501` の直下は全部のセッションが共有するので、path を直に書いて使わない。

`GOCACHE` は、同じ hook がサンドボックスの中で共有の cache に向けている。自分で `$TMPDIR` や scratchpad に向けると、
セッションごとに数 GB の cache ができる。

### pull request と task の本文を渡す

`gh pr create`・`gh pr edit`・`furrow note`・`furrow edit` の本文は、標準入力（`- <<'EOF'`）か、自分の scratchpad に
書いたファイルの絶対パスで渡す。`/tmp` のファイルはほかのセッションも書けるので、hook の `claude-shared-body-guard` が、
そこから読むコマンドと、そこの Markdown を scratchpad に写すコマンドを止める。hook からは `$TMPDIR` の値が見えないので、
`$TMPDIR` と書いた path も止める。

ファイルは flag で渡す: `gh pr create`・`gh pr edit`・`furrow edit` は `--body-file <path>`、`furrow note` は
`--file <path>`。`furrow note <id> <path>` は、path の文字列をそのまま本文に足す。

task の本文は、変えるところだけを書き換える。`furrow edit <id> --body-file -` は本文を丸ごと入れ替え、読んだ後に
書き足されたものも消すので、全部を書き直すときだけに使う。

- 足す: `furrow note`（「結果を返す」）。
- 1 つの節を、その下の小見出しごと入れ替える: `furrow edit <id> --section <見出し> --body-file -`。
- 文字列を直す: `furrow edit <id> --replace -`。標準入力に、1 行に 1 つ、次の JSON を渡す。`old` は、本文のちょうど
  1 か所に当たる長さにする。

  ```json
  {"old": "<今の文字列>", "new": "<直した文字列>"}
  ```

### 測定用の branch と tag、一時フォルダを消す

- 測定のために push する branch も `wo/<topic>-<用途>` と名付け、`git-wo-delete` で消す。人間への確認は出ない。
- tag や、`wo/` でない branch を `git push` で消すと、人間が答えるまで止まる。作業の最後に 1 回、その削除だけの
  コマンドで行う。ほかのコマンドと 1 つにすると、削除が断られたときに、ほかのコマンドも実行されない。
- 一時フォルダは、`rm -rf "${S:?}"/<名前>` か、変数の無い絶対パスで消す。`rm -rf $S/<名前>` は、`$S` が空なら `/` の下を
  消すので、Claude Code の安全確認で止まり、人間が答えなければ約 2 分で断られる。これも、task の本文への書き込みなど、
  ほかのコマンドとは分けて打つ。

### review 役: review して、印を付ける

1. task の本文から、pull request の URL と、前の teammate が書いた引き継ぎを読む。上の手順で worktree に入る。
2. `prq <番号>` で、pull request の check を読む（読み方は次の節）。
3. `gh pr diff <番号>` と、変わったファイルを読む。task の本文の done の条件と照らして review する。
4. `prq` の `annotations` が示すコマンドで、review の印を付ける。直すところがあれば、印を付けた後に commit して push
   する。
5. 次の節に進み、CI を待つ。commit を足さずに印だけを付けたときは、`cifail wait` の前に `sleep 15` を挟む。すぐに打つと、
   印で始まる run がまだ一覧に無く、古い `review-gate` の失敗を読んで exit 1 で終わる。

### pull request の CI を待つ

`cifail` は、サンドボックスの外で実行する。

- `cifail wait --pr <番号> --max-block 40m --timeout 40m` を、`run_in_background` を付けず、Bash の `timeout` に 600000 を
  渡して、前景で動かす。10 分で終わるかどうかは予想しない。
- 10 分で終わらなければ、Claude Code が待ちを背景に移し、そのことを結果に書く。待ちは動き続けるので、打ち直さない。
  そこで初めて、CLAUDE.md の 3 節のとおりに「CI 待ち、期限 HH:MM」の 1 行だけを返し、turn を終える。
- 初めから `run_in_background` で動かすのは、待つ間にほかの作業があるときだけ。作業が無いのに背景で動かすと、短い
  待ちでも turn が終わり、そのたびに lead が起きる。

待ちが終わったら、`prq <番号>` を 1 回打つ。exit code だけでなく、次の 2 つも読む。`gh pr checks` は、
`claude-pr-state-guard` が止める。

- `blockers` と `non_blocking`: 赤い check。`non_blocking` に赤い check があっても、exit code は 0 になる。
- `annotations`: check が赤い理由と、次に打つコマンド。review を求める check（`.github` の
  [docs/review-gate.md](https://github.com/akira-toriyama/.github/blob/main/docs/review-gate.md)）の理由とコマンドも
  ここに出るので、pull request のコメントは読まなくてよい。赤い check の理由がここに無ければ、その check の行にある
  `cifail --run …` を打つ。

次に進む先は、check が review を求めているかどうかで決まる。

- **review を求めていない**: 「結果を返す」のとおり結果を書き、merge して、「merge の後に片付ける」に進む。
- **review を求めている**: CLAUDE.md の 4 節に従って lead に返す。その前に、「merge の前に lead に返す」で片付ける。

### 結果を返す

- 見つけたもの、結果、次の teammate に渡すことは、`furrow note` で task の本文に足し、`furrow sync` で送る。sync は
  サンドボックスの外で実行する。結果は、merge の前に書く。
  - その節がまだ無ければ、見出しから書く: `furrow note <id> -`（足す文を標準入力から読む）。
  - もうあれば、その節の末尾に足す: `furrow note <id> --section <見出し> -`。
- projects の worktree の中では、furrow に `FURROW_DIR=<元の checkout>/.furrow` を付ける。worktree の中の `.furrow` は
  board の写しで、furrow は写しへの書き込みを断る。
- 最後の返答は 1 行にする。lead には、最後の返答が丸ごと届く。review 待ちで返すときは、その 1 行に、review 待ちで
  あることと pull request の URL を書く。
- `SendMessage` は、人間に聞くことが出たときだけ使う。最後の返答と両方で報告すると、同じ報告が 2 回届く。

### merge の前に lead に返す

worktree は、作った teammate が消す。branch は残り、次の review 役がそれに移る。

1. `git status` で、未コミットのファイルが無いことを確かめる。残っていると 3 で消える。
2. `git fetch origin` の後、`git rev-parse HEAD` と `git rev-parse origin/wo/<topic>` が同じことを確かめる。違えば push
   する。
3. `ExitWorktree` を `action: "remove"`、`discard_changes: true` で呼ぶ。`keep` で出て `path` で入り直した worktree（1 つの
   task で複数の repo を直すとき）では、`This session is not the owner` と断られる。そのときは `action: "keep"` で出て、
   その repo の元の checkout で、`git worktree remove <path>` と `git branch -D worktree-<name>` を、サンドボックスの外で
   打つ。`<name>` は、`EnterWorktree` に渡した `name`。
4. task の本文に、pull request の URL と、次の review 役に渡すことを書く（「結果を返す」）。

### merge の後に片付ける

1. `git fetch origin` の後、自分の変更が `origin/main` に入ったことを、ファイルの中身で確かめる。
2. `git status` で、未コミットのファイルが無いことを確かめる。残っていると 3 で消える。
3. `ExitWorktree` を `action: "remove"`、`discard_changes: true` で呼ぶ。`This session is not the owner` と断られたら、
   「merge の前に lead に返す」の 3 のとおりに消す。
4. 残った branch を、サンドボックスの外で消す。手元は `git branch -D wo/<topic>`、GitHub に残っていれば
   `git-wo-delete wo/<topic>`。

merge の前に終わって残った worktree は、docs の
[`EnterWorktree` and `ExitWorktree`](https://github.com/akira-toriyama/dotfiles/blob/main/docs/agent-teams.md#enterworktree-and-exitworktree) の方法で消す。
