---
name: deliverable-prose
description: akira-toriyama の repo にコミット・公開する文章を書く・書き直す前に使う — 英語の README、docs/ の下のページ、commit メッセージ、pull request の本文と、日本語の CLAUDE.md、skills、agents、rules、hook が Claude に返す文言。それぞれの書き方の規則がどこにあるかと、ほかのどの文書も持たない規則を扱う。会話、furrow の task 本文、コードには使わない。
---

# 成果物の文章

この skill が扱うのは、変更が後に残す文章だけ: コミットする Markdown と hook の文言、commit メッセージ、
pull request の本文。英語のもの（README、docs）も、日本語のもの（CLAUDE.md、skills、agents、rules、hook の文言）
も含む。書き手は、その文章を書く前に規則を読む。

この skill は、ほかのものは何も変えない。ユーザーへの返答と furrow の task 本文は成果物ではない。それらは、
この skill を読み込んだかどうかに関わらず、ユーザーの言語のまま、global CLAUDE.md の「出力の形」に従う。
rules.md を、それらやユーザーが書いたものに当てない。

## 書く前に

1. [rules.md](rules.md) を読む。ほかのどの文書も持たない規則がそこにある。
2. ほかの規則は、それを述べている文書にある。問いに答える文書を読む。

   | 問い | 文書 |
   |---|---|
   | どの言語で書くか、翻訳を残すか | 言語の rule `~/.claude/rules/language.md`（dotfiles の `chezmoi/private_dot_claude/rules/language.md`） |
   | 事実をどこに置くか | [doc-consistency-policy.md](https://github.com/akira-toriyama/.github/blob/main/docs/doc-consistency-policy.md) |
   | commit の subject と pull request のタイトルの文法、振る舞いについての主張が何を引くか | [CONTRIBUTING.md](https://github.com/akira-toriyama/.github/blob/main/CONTRIBUTING.md) と repo の `glyph.toml` |
   | 誰が文章を読むか、README とコードのコメントが何を持つか | global CLAUDE.md の「開発の方針」 |
   | repo の用語 | repo の `docs/glossary.md`（ある場合） |

3. 既存の文書を変える前に、変更の周りの節を読む。単独では正しい文でも、上の文を繰り返したり、上の文と食い違ったり
   することがある。
