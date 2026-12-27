---
name: github-practices
description: 自分の（akira-toriyama の）repo で GitHub の機能を作る・設定するときに使う — 新しい repo の準備、Actions の workflow、reusable/composite action、pull request、release、Dependabot、GitHub Pages。どの項目も、先に読む GitHub の公式 docs を指す。仕事や他人の repo では、代わりにその慣習を尊重する。
---

# GitHub の要所のトリガー（自分 = akira の repo で作業するとき）

外部 / 仕事の repo では、相手の慣習を尊重する。以下は、**自分の repo を作る・設定するとき**に「まず公式 docs を読む」ための索引。

- **新しいリポジトリを作成するとき** → 「Best practices for repositories」を読む。
  https://docs.github.com/en/repositories/creating-and-managing-repositories/best-practices-for-repositories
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
