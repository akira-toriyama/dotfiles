---
name: agent-teams
description: Claude Code の agent teams で、teammate を起こす前（lead）と、teammate として起動されたときに使う — lead を起動する場所、teammate への指示の書き方、自分の worktree への入り方と片付け、結果の返し方。名前を付けない subagent と Workflow には使わない。
---

# agent teams

lead と teammate の手順。手順の理由になる事実、測った版、出典は、dotfiles の
[docs/agent-teams.md](https://github.com/akira-toriyama/dotfiles/blob/main/docs/agent-teams.md) にある。

## lead: teammate を起こす前に

- **tmux の中にいることを確かめる**（`$TMUX` が空でない）。tmux の外だと teammate は in-process になり、自分の
  worktree に入れない。
- **起動する場所**は、epic が変える repo の数で決まる。
  - 1 つの repo で済む epic: その repo の checkout。
  - 複数の repo を直す epic: `/Volumes/workspace/github.com/akira-toriyama/`。
- **指示は、task の id と「`agent-teams` の skill を読む」を基本にする。** 足りないことは、指示ではなく task の本文に
  書く。
- 指示に、同じ repo の別の worktree の path を書かない。hook の `claude-fanout-cwd-guard` が起動を止める。
- Agent の呼び出しに `isolation` を付けない。teammate ではなく subagent になる。

## teammate: ファイルを書き換えるとき

測るだけ・調べるだけなら、worktree は要らない。この節を飛ばして「teammate: 結果を返す」に従う。

### 自分の worktree に入る

1. 自分が pane の teammate であることを確かめる。コマンドは docs の
   [Before a teammate calls `EnterWorktree`](https://github.com/akira-toriyama/dotfiles/blob/main/docs/agent-teams.md#before-a-teammate-calls-enterworktree)
   にある。**in-process の teammate は `EnterWorktree` を呼ばない。** lead まで worktree に移る。
2. 起動した場所が対象の repo でなければ、`cd` でその repo に移り、その repo の `CLAUDE.md` を読む。`cd` しただけでは
   読み込まれない。
3. `git fetch origin` を、サンドボックスの外で実行する。
4. `EnterWorktree` を `name: <topic>` で呼ぶ。
5. `git switch -c wo/<topic>` で branch を作る。`git branch -m` での改名は、サンドボックスの中で失敗する。

pull request と merge の手順は、projects の
[CLAUDE.md](https://github.com/akira-toriyama/projects/blob/main/CLAUDE.md) の 4 節に従う。

### merge の後に片付ける

1. `git fetch origin` の後、自分の変更が `origin/main` に入ったことを、ファイルの中身で確かめる。
2. `ExitWorktree` を `action: "remove"`、`discard_changes: true` で呼ぶ。未コミットのファイルも消えるので、先に
   `git status` を見る。
3. 残った branch を消す。手元は `git branch -D wo/<topic>`、GitHub に残っていれば `git-wo-delete wo/<topic>`。

## teammate: 結果を返す

- 結果は task の本文に書き、`furrow sync -b <id>` で送る。
- 最後の返答は 1 行にする。lead には、最後の返答が丸ごと届く。
- `SendMessage` は、人間に聞くことが出たときだけ使う。最後の返答と両方で報告すると、同じ報告が 2 回届く。
