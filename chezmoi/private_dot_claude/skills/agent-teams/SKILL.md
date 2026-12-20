---
name: agent-teams
description: akira-toriyama の repo で、Claude Code の agent teams の teammate を起こす前（lead）と、teammate として起動されたときに使う — lead を起動する場所、teammate への指示の書き方、自分の worktree への入り方と片付け、結果の返し方。名前を付けない subagent と Workflow には使わない。
---

# agent teams

lead と teammate の手順。手順の理由になる事実、測った版、出典は、dotfiles の
[docs/agent-teams.md](https://github.com/akira-toriyama/dotfiles/blob/main/docs/agent-teams.md) にある。

## lead: teammate を起こす前に

- 次の 2 つを確かめる。どちらかが違えば teammate を起こさず、正しい場所の tmux の中で lead を起動し直すよう人間に頼む。
  - **tmux の中にいる**（`$TMUX` が空でない）。外だと teammate は in-process になり、自分の worktree に入れない。
  - **起動した場所が epic に合っている。** 1 つの repo で済む epic は、その repo の checkout。複数の repo を直す epic は、
    `/Volumes/workspace/github.com/akira-toriyama/`。
- **指示は、task の id と「`agent-teams` の skill を読む」を基本にする。** 足りないことは、指示ではなく task の本文に
  書く。
- 指示に、同じ repo の別の worktree の path を書かない。1 つの repo で起動した lead では、hook の
  `claude-fanout-cwd-guard` が起動を止める。
- Agent の呼び出しに `isolation` を付けない。teammate ではなく subagent になる。

## teammate

task の進め方は、projects の [CLAUDE.md](https://github.com/akira-toriyama/projects/blob/main/CLAUDE.md) の 3 節と
4 節に従う。測るだけ・調べるだけなら worktree は要らないので、「結果を返す」に進む。

### ファイルを書き換える前に、自分の worktree に入る

1. docs の [Before a teammate calls `EnterWorktree`](https://github.com/akira-toriyama/dotfiles/blob/main/docs/agent-teams.md#before-a-teammate-calls-enterworktree)
   のコマンドで、自分が pane の teammate であることを確かめる。**in-process なら `EnterWorktree` を呼ばず**（lead まで
   worktree に移る）、何も書き換えずに、最後の返答で lead に返す。
2. 起動した場所が対象の repo でなければ、`cd` で移り、移れたことを `git rev-parse --show-toplevel` で確かめる。元の場所に
   戻されていたら、1 と同じく lead に返す。
3. `git fetch origin` を、サンドボックスの外で実行する。
4. `EnterWorktree` を `name: <topic>` で呼ぶ。
5. `git switch -c wo/<topic>` で branch を作る。`git branch -m` での改名は、サンドボックスの中で失敗する。
6. 2 で別の repo に移ったなら、worktree の中の `CLAUDE.md` を読む。`cd` しただけでは読み込まれない。

### 結果を返す

- 結果は、pull request があれば merge の前に、task の本文に書き、`furrow sync -b <id>` で送る。
- 最後の返答は 1 行にする。lead には、最後の返答が丸ごと届く。
- `SendMessage` は、人間に聞くことが出たときだけ使う。最後の返答と両方で報告すると、同じ報告が 2 回届く。

### merge の後に片付ける

1. `git fetch origin` の後、自分の変更が `origin/main` に入ったことを、ファイルの中身で確かめる。
2. `git status` で、未コミットのファイルが無いことを確かめる。残っていると 3 で消える。
3. `ExitWorktree` を `action: "remove"`、`discard_changes: true` で呼ぶ。
4. 残った branch を、サンドボックスの外で消す。手元は `git branch -D wo/<topic>`、GitHub に残っていれば
   `git-wo-delete wo/<topic>`。

merge の前に終わって残った worktree は、docs の
[`EnterWorktree` and `ExitWorktree`](https://github.com/akira-toriyama/dotfiles/blob/main/docs/agent-teams.md#enterworktree-and-exitworktree) の方法で消す。
