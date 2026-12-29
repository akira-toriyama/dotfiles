# 文書の言語

repo にコミット・公開するものは、Claude への指示と用語集だけを日本語で書き、ほかは英語で書く。会話、furrow の
task 本文、メモリは日本語で書く。

| 種類 | 言語 |
|---|---|
| CLAUDE.md（global と各 repo） | 日本語 |
| skills、agents、rules | 日本語 |
| hook が Claude に返す文言 | 日本語 |
| `.headword/*.md`（用語集） | 日本語 |
| README.md | 英語 |
| `docs/*.md` | 英語 |
| コードのコメント | 英語 |
| commit メッセージ | 英語 |
| pull request と issue | 英語 |
| CLI の help とエラーメッセージ | 英語 |
| 会話、furrow の task 本文、メモリ | 日本語 |

- 用語集の見出し（用語の名前）は、訳さずに、コードと文書で使う綴りのまま書く。
- 翻訳ファイルはコミットしない。英語の README や docs は、読むときにその場で訳す。
- 見本の repo と、ほかの人が写すためのテンプレートの repo では、Claude への指示も英語で書く。repo 名の一覧ではなく
  性質で見分ける。見本は、CLAUDE.md の冒頭で自分を worked example と書いている repo。ほかの人が写すための
  テンプレートは、GitHub の template 設定が入っていて、ほかの人がその人の repo を作る手順を README が案内して
  いる repo。自分たちの新しい repo を作るためのテンプレートでは、template 設定が入っていても日本語で書く。
