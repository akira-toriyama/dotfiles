<!--
この文書は SKILL.md（英語・正本 — deliverable-prose skill）の和訳です。人間向け。
最新とは限りません — 基準: 英語版 @ a2ce4ec。
同時更新はしない — 人間の指示があった時に、基準 commit からの差分を訳して基準を進める。
-->

---
name: deliverable-prose
description: akira-toriyama の repo が commit または公開する英語の散文 — README、docs/ 配下のページ、CLAUDE.md や SKILL.md、コミットメッセージ、pull request の説明文 — を書く前または言い換える前に使い、その文章を書いていないレビュアーがそれを 1 回読むように、文章が書き上がってまだ push されていない時にもう一度使う。書き方の各ルールがどこにあるか、他のどの文書も持たないルール、レビュアーの起動のしかたを扱う。日本語の文章（会話、furrow の task body）用ではなく、コード用でもない。
---

# 成果物の英語の散文

この skill は 1 種類の文章を扱う: 変更が後に残す英語 — commit された
Markdown、コミットメッセージ、pull request の説明文。書き手はその文章を書く前に
ルールを読み、それを書いていないレビュアーが、push される前にそれを 1 回読む。

この skill はそれ以外の何も変えない。ユーザーへの返信と furrow の task body は成果物ではない。
この skill が読み込まれていてもいなくても、それらはユーザーの言語のまま、
global CLAUDE.md の「Output shape」節に従ったままだ。それらにも、ユーザーが
書くものにも、rules.md を適用しない。

## 書く前に

1. [rules.md](rules.md) を読む。他のどの文書も持たないルールは、そこにある。
2. それ以外のルールはどれも、それを述べる文書に留まる。自分の問いに答える文書を
   読む。

   | 問い | 文書 |
   |---|---|
   | どの言語か、事実がどこに載るか、翻訳を保持するかどうか | [doc-consistency-policy.md](https://github.com/akira-toriyama/.github/blob/main/docs/doc-consistency-policy.md) |
   | commit の subject と pull request のタイトルの文法; 挙動についての主張が何を引用するか | [CONTRIBUTING.md](https://github.com/akira-toriyama/.github/blob/main/CONTRIBUTING.md) と、その repo の `glyph.toml` |
   | 誰がその文章を読むか; README とコードコメントが何を持つか | global CLAUDE.md の「Development policy」節 |
   | その repo の用語 | その repo の `docs/glossary.md`（ある場合） |

3. 既存の文書を変える前に、変更の周りの節を読む。単独では正しい文も、その上の文を
   繰り返したり、それと矛盾したりすることがある。

## レビュアーが別の agent である理由

レビューは、書いたセッションの context を何も持たずに始まる agent が行う。ある文を
書いたセッションは、一度それを正しいと判断した。その文を読み返すと、そのセッションは
また正しいと判断する。書き手自身の context に置かれたルールは、検査ではなく依頼だ。

## レビュー

pull request が受けるレビューは 1 回で、文章が書き上がった時、最初の push の前に
受ける: push していないコミットメッセージは、まだ言い換えられる。同じ pull request
への後の push はレビューを受けない。ただし、その push がレビュー済みの散文を書き直す
場合は除く。散文が commit の subject だけの変更には、レビュアーは付かない。

1. pull request の説明文を scratchpad ディレクトリのファイルに書く。レビュアーは
   そのファイルを読み、`gh pr create --body-file` は同じバイト列を送る。
2. その隣に、変更の diff とコミットメッセージを保存する。レビュアーは shell を
   持たない: ファイルを読む。
3. `prose-reviewer` agent を **1 体** 起動し、下の指示を渡して、ほかには何も
   渡さない — 下書きの履歴も、理由も、どの部分が弱いと思うかの示唆も渡さない。
4. すべての所見を文章と突き合わせる。次の 3 つの場合は所見を落とし、その理由を
   残しておく: 引用が文章の中に無い; 提案された言い回しが事実を足すか、意味を
   変える; 文章が対象外であるか、repo 自身の文書がそれとは違う決め方をしている
   ために、ルールが文章に当てはまらない。
5. 残った所見はすべて適用する。`needs a fact` については、その事実を測るか調べる;
   ユーザーしか知らない事実なら、ユーザーに訊く。測っても調べてもおらず、
   ユーザーから聞いてもいない事実は、決して書かない。
6. pull request の説明文に 1 行足す:
   `Prose review: N findings — A applied, D dropped (the reason for each, in a few words), F needed a fact.`
   各所見は 1 回だけ数える。`needs a fact` の所見は、その後どうなったかに関わらず
   F に数える。

手順が合わない 3 つの場合:

- 変更を直接 push するので pull request が無い: 手順 1 と 6 を飛ばし、手順 6 の
  件数をユーザーに伝える。
- 文章が既に push されている: それでもレビューし、ファイルは新しい commit で直す。
  push 済みのコミットメッセージはそのままにする。
- 最新ではない commit のメッセージへの所見: メッセージはそのままにし、その所見を
  ユーザーに伝える。

## 指示

パスを埋める: repo の中のファイルは repo からの相対パスで、repo の外のファイルは
絶対パスで書く。名指すものが無い行は省く。

```text
Rules: <rules.md beside this skill>
Changed files: <the Markdown files the change touched>
Diff: <the saved diff>
Commit messages: <the saved commit messages>
Pull-request description: <the saved description>
Glossary: <the repo's docs/glossary.md, if it has one>
```

## 2 回目のレビュー、そして top tier

手順 3 の Agent 呼び出しはモデルを指定しない。ただし、task body が既に 2 件以上の
失敗を記録している場合と、ユーザーが top tier を求めた場合は除く。その 2 つの場合、
呼び出しは top tier のモデルを指定し、それがどのモデルかは global CLAUDE.md の
「Model operations」節が述べている。モデルを指定しないときは、`prose-reviewer` の
定義が決める: 定義はレビューするモデルを指定しており、レビュアーがそれより下の
tier で走ることは決してない。

たいていの文章が受けるレビューは 1 回だ。それより多く受けるのは下の順序による
場合だけで、その順序は当てはまらない最初の項目で終わる。

1. レビューの手順 5 が `serious` の所見を適用した: 入力を保存し直し、その結果に
   対して 2 体目の `prose-reviewer` を起動する。
2. 2 回目のレビューが、レビューの手順 4 で落とされない `serious` の所見を返した:
   それを適用し、global CLAUDE.md の「Model operations」節が示す形で、失敗を 1 件
   task body に書く。
3. task body が今や 2 件以上の失敗を記録している: `prose-reviewer` をもう 1 体
   起動し、その Agent 呼び出しで top tier のモデルを指定する。top tier がどの
   モデルかは「Model operations」節が述べている。レビューの手順 4 で落とされない
   ものを適用し、解決できなかった `serious` の所見はどれもユーザーに報告する。

項目 3 は、「Model operations」節が示す形で task body が記録している失敗をすべて
数える: コードか散文かを問わず、その task のどの難所での失敗も、項目 2 が書いた
失敗も。

top tier でのレビューは、その文章にとって最後のレビューだ: その後に続くレビューは
無く、それが失敗を足すこともない。

記録を持つ task が無いときは、項目 2 の後で止め、2 回目のレビューが見つけたものを
ユーザーに伝える。

## まだどの道具も検査しないもの

綴り、文の長さ、繰り返された語は、散文の lint の領分だ。この fleet で英語の散文を
読む lint は、dotfiles の綴りチェック `typos` を除いて無い（2026-11-30 に検索;
lint についての決定は furrow t-d6hq）。レビューもそれらを検査しない: rules.md が
それらを対象外にしている。
