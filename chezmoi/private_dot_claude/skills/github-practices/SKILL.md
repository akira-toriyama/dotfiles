---
name: github-practices
description: 自分の（akira-toriyama の）repo で GitHub の機能を作る・設定するときに使う — 新しい repo を作る前の名前の調べ方（テンプレートの go-template・swift-template から作るときも、`gh repo create` の前に読む）、新しい repo の準備、Actions の workflow、reusable/composite action、pull request、release、Dependabot、GitHub Pages。どの項目も、先に読む GitHub の公式 docs を指す。仕事や他人の repo では、代わりにその慣習を尊重する。
---

# GitHub の要所のトリガー（自分 = akira の repo で作業するとき）

外部 / 仕事の repo では、相手の慣習を尊重する。以下は、**自分の repo を作る・設定するとき**に「まず公式 docs を読む」ための索引。

- **新しいリポジトリを作成するとき** → 「Best practices for repositories」を読む。
  https://docs.github.com/en/repositories/creating-and-managing-repositories/best-practices-for-repositories
  - **先に、名前が使われていないことを確かめる。** 手順は、下の「新しい repo の名前を決める」にある。
  - **`.github` の [`repos.toml`](https://github.com/akira-toriyama/.github/blob/main/repos.toml) に、その repo の表を足す**。表が無い repo には標準のファイルも基準の設定も届かず、`fleet-sync` などの毎日の run が赤くなる。何も外さないなら、空の表にする。fleet-sync に触らせないなら、同じ変更で `skip-fleet-sync` に理由を書く。
  - private の repo は、名前ではなく id の表にする（`.github` は public）。書き方は `repos.toml` の先頭のコメントにある。
- **GitHub Actions のワークフローを作る/設定するとき** → 「Writing workflows」を読む。
  https://docs.github.com/en/actions/writing-workflows
- **Actions のセキュリティを固めるとき（secrets / permissions / action の SHA のピン留め）** → 「Secure use reference」を読む。
  https://docs.github.com/en/actions/reference/security/secure-use
- **再利用可能ワークフロー（reusable workflow）を作るとき** → 「Reuse workflows」を読む。
  https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows
- **composite action を作るとき** → 「Creating a composite action」を読む。
  https://docs.github.com/en/actions/tutorials/create-actions/create-a-composite-action
- **issue を作成するとき**（Claude が依頼されて書く場合を含む）→ 「Creating an issue」を読む。
  https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/creating-an-issue
  - **タイトルは commit と同じ流儀**: 先頭に gitmoji を付ける（例 `:sparkles: ...`）。GitHub は、issue/PR のタイトルでも `:emoji:` のショートコードをレンダリングする。gitmoji の選び方は、CLAUDE.md の「Commits」節と同じ（固定の対応表は持たない）。
  - **subject も body も英語**。和訳は付けない。commit の規約と同じ。
- **プルリクエストを出すとき** → 「Creating a pull request」を読む。
  https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/proposing-changes-to-your-work-with-pull-requests/creating-a-pull-request
- **リリースを作るとき** → 「Managing releases in a repository」を読む。
  https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository
- **Dependabot を設定するとき** → 「Configuring Dependabot version updates」を読む。
  https://docs.github.com/en/code-security/how-tos/secure-your-supply-chain/secure-your-dependencies/configuring-dependabot-version-updates
- **GitHub Pages を設定するとき** → 「Configuring a publishing source for your GitHub Pages site」を読む。
  https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site

## 新しい repo の名前を決める

`gh repo create` の前に、名前の候補を調べる。go-template か swift-template から作るときも同じ。repo を作った後で
同じ名前の道具が見つかると、repo を消して作り直すことになる。

repo 名は、アプリ名と同じにする。CLI なら、打つ command の名前にする。Mac アプリなら、アプリ名を小文字にする。

1. 候補を複数出す。
2. `repo-name-check <候補>...` に全部の候補を渡して、1 回で調べる。サンドボックスの外で、Bash の `timeout` に 600000 を
   渡して実行する。見る所と見ない所は `repo-name-check --help` にある。表の `unread` は読めなかった所で、空いている
   ことは示さない（exit 1）。その候補だけを、もう一度調べる。
3. 次のどれかに当たる候補は外す。
   - `this Mac`・`Homebrew`・`nixpkgs`・`Debian`・`Repology` のどれかに、同じ名前のものがある。
   - 同じ種類の道具が、同じ名前を使っている。更新が止まっていても外す。
   - 同じ名前の command が、この 1 年に更新されている。
   - Mac アプリを作るなら、`Mac apps` に同じ名前のアプリがある。

   command を入れない library や repo と、1 年より前に更新が止まった別の種類の command だけなら、残してよい。
   `commands unknown` の付いた package は、command を入れるものとして扱う。
4. 残った候補を web でも検索し、同じ分野の製品やサービスの名前なら外す。`repo-name-check` は web を見ない。
5. `repo-name-check` の出力と、候補ごとの残した理由か外した理由を、task か epic の本文に残す。
6. 残った候補から名前を選ぶ。人間が名前を任せていなければ、候補と理由を見せて選んでもらう。repo を作るのは、その後。
