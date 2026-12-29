---
paths:
  - "**/CLAUDE.md"
  - "**/.claude/{rules,skills,agents,hooks}/**"
  - "**/.claude/settings*.json"
  - "**/private_dot_claude/**"
  - "**/dot_local/bin/executable_claude-*"
  - "**/dot_local/lib/claude-hooks/**"
---

# Claude Code 向けのファイルを変えるとき

CLAUDE.md、rules、skills、agents、hooks、settings を変えるときは、変更の種類で確かめ方を選ぶ。

| 変更 | 書く前 | 書いた後 |
|---|---|---|
| Claude Code の仕組みに頼るもの、仕組みを述べるもの: settings のキー、hook の入出力、frontmatter、読み込まれる条件 | 公式 docs の該当ページを読む | 実際に動かす。hook なら、止まる例と通る例の両方 |
| 方針や文言だけのもの（例: 「minor は聞かずに公開」） | 公式 docs は読まなくてよい | 反映後のファイルを読み直す |

- 公式 docs のページの一覧: https://code.claude.com/docs/llms.txt
- 開いていないファイルを Edit したときと、Write で新しいファイルを作ったときは、この rule は書いた後に届く。公式 docs を
  まだ読んでいなければ、そこで読む。
