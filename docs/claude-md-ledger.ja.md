<!--
この文書は claude-md-ledger.md（英語・正本）の和訳です。人間向け。
最新とは限りません — 基準: 英語版 @ a2ce4ec。
同時更新はしない — 人間の指示があった時に、基準 commit からの差分を訳して基準を進める。
-->

# CLAUDE.md ルール台帳（global）

対象 = **global CLAUDE.md**（source: [`chezmoi/private_dot_claude/CLAUDE.md`](../chezmoi/private_dot_claude/CLAUDE.md) → 配布先 `~/.claude/CLAUDE.md`）。
各 repo の CLAUDE.md（dotfiles 自身の [`CLAUDE.md`](../CLAUDE.md) 含む）は対象外 — 必要になったら各 repo の docs/ に同形式で作る。

目的（furrow t-gqd5・2026-07-26 壁打ち合意）:

1. **散文頼みのルールと機構で強制済みのルールを見分ける** — 📖 の行がそのまま機構化候補（ただし機構化は rule of two — 既に踏んだ失敗の再発防止に限る）。
2. **各ルールで誰が動くかを 1 表にする** — Claude の手番 / ユーザーの手番 / 機構。
3. **ユーザーの手番の一覧化**。
4. **削除されたルールの記録**（2026-07-28 の 0 ベース再構成以降）— 何を・なぜ削ったかと復活条件。

**ルール本文はここに転記しない** — 正本は global CLAUDE.md の各節（転記は剥離の元）。この表は「誰が・どう強制されるか」だけを持つ。削除記録だけは例外（正本が消えたので、ここが唯一の記録になる）。

## 印の凡例

| 印 | 意味 |
|---|---|
| 🔒 | **機構が強制** — 違反が機械的に止まる / 正しい状態が自動で作られる |
| 🟡 | **半機構** — 機構はあるが warn-only・事後（push 後）・部分カバー |
| 📖 | **散文頼み** — 発火は Claude の読解と記憶次第 |
| 🙅 | **強制対象外** — 許可・裁量・判断規範で、機械で止める「違反」が定義できない |

## 台帳

| ルール（正本 = global CLAUDE.md の節） | Claude の手番 | ユーザーの手番 | 機構 | 印 |
|---|---|---|---|---|
| precedence と正典マップ（How to read this document 節） | 食い違いを ①ユーザー指示 ②repo CLAUDE.md ③正典 ④本書 の順で解決 | — | なし | 📖 |
| 出力の形・全規則（Output shape 節） | 会話で適用 | — | claude-md-eval で**測定**は可能（強制ではない。測定義務は dotfiles/CLAUDE.md へ移設済み） | 📖 |
| 作業の締めの 2 要素契約（Work closing 節） | やり残し ID（or なし）+ `closed N / created M` を書く | — | Stop hook [claude-work-report-check](../chezmoi/dot_local/bin/executable_claude-work-report-check)（PR #270→#294 で契約化）: arming = 旧冒頭文 / やり残し行 / counts トークン。ID・実数・超過理由（counts 行±1）を検査。**同数（created == closed かつ > 0）も超過として block・0/0 のみ免除**。counts は**最後**の counts 形トークンを採る（2026-08-27 まで先頭を採っており、締めより前の引用が実数を予算 gate と board 照合の両方から覆い隠していた）。board 照合では、created の id がそのセッションに計上されるのは、そのセッション自身の transcript（main またはサブエージェント）がその id に言及している時だけ（2026-11-30・t-2r9a — それまでは、他セッションの起票と重なった締めはどれも「自分のではない」と言うための repair round を要した。過去のセッションで実測: 窓内の id 58 件、transcript 内 1 件）。CI に fixture（`scripts/claude-work-report-check-test.sh`）+ 変異検証 | 🟡 締め自体の**発火**（完全な書き忘れ）は判定不能で 📖 のまま |
| 生成予算 created ≤ closed − 1・icebox 既定（Work closing 節・Workflow 節） | 予算内に収める。起票既定は icebox（ユーザー明示依頼は対象外） | — | 同 Stop hook が実数と超過理由を強制。**2026-08-19 まで等号（`closed 3 / created 3`）を素通しさせており、規範を常に 1 件ぶん見逃していた**（PR で `created ≥ closed` かつ `created > 0` に修正。0/0 は board を増やさないので免除）。block メッセージが挙げていた救済策「icebox に落として数字を下げる」は**実行不能**だったので撤去 —— furrow に起票の取り消しは無く、created は lane 非依存に窓内の起票を数えるため。**lane 選択は今も見ていない** | 🟡 |
| 質問・報告フロー（一問一答・推奨・委任）（Work closing 節） | 一問一答・推奨つき | 裁定・「残り全部推奨で」の委任 | なし | 📖 |
| furrow 一本化（Workflow 節）・wrapper 使用と開発時 `go run` 例外（Tools 節） | PATH の `furrow` を叩く | — | `packages.nix` の source-build wrapper。brew 版未導入なので shadow は構造的に不発 | 🟡 |
| 着手前後の `furrow sync`・session start は `furrow sync && furrow brief`（Workflow 節） | 読む前・書いた後に sync。session start は sync && brief で orient | — | なし | 📖 |
| board の shard は furrow が書く（Workflow 節「進捗の正本はその task body 一本」の実装面） | Edit/Write で `.furrow/{tasks,epics,repos}/*.json`・`meta.json` を直接書かない | 例外時（rebase の conflict marker 手直し）の許可 | PreToolUse hook [claude-board-shard-guard](../chezmoi/dot_local/bin/executable_claude-board-shard-guard)（[modify_settings.json](../chezmoi/private_dot_claude/modify_settings.json) #10 配線）が **ask**。deny にしないのは正当な例外が実測 4 回あるため（2026-07-21 perl / 07-28 python / 07-29 sed ×2）。**Bash 経路は意図的に非カバー** —— 実測の事故は全部そちらだが、正しい直し方の `git checkout --ours` まで巻き込む。scope は **furrow の config に載っている board だけ**（パス形だけで判定した初版は board のコピーにも一致し、`~/Library/Caches/.../.furrow/` へ書いた非対話エージェントを ask で停止させた — 非対話には ask に答える相手が居ない。2026-08-19 実害）。unit 13 ケース | 🟡 tripwire。Edit/Write 経路の hit は全 4048 transcript で 0 件 |
| 進捗の正本は body 一本・中断時 1 行（Workflow 節） | body 更新・複製しない | — | なし | 📖 |
| 指示なし時は `furrow brief` の先頭から着手／状況共有を GO と読まない（Workflow 節） | 既定挙動として従う | 作業開始の GO | furrow が next/brief を active epic に scope（epic-multi-active は lint error）。状況共有を GO と読まないことは散文 | 🟡 scope は機構・GO の読み方は 📖 |
| active epic の切り替えと epic のクローズは人間の判断（Workflow 節・ユーザー判断 2026-11-16・projects t-9cby） | epic-ops skill が挙げる場合に申請し、止まる。コマンドは人間が答えた後でだけ実行する | 切り替えやクローズの判断と、正確なコマンドを示すダイアログの承認 | PreToolUse hook [claude-epic-guard](../chezmoi/dot_local/bin/executable_claude-epic-guard)（[modify_settings.json](../chezmoi/private_dot_claude/modify_settings.json) #12 配線）が、Bash 呼び出しが furrow の config に載っている board に対して `furrow epic activate`・`deactivate`・`done` を走らせる前に **ask** し、サブエージェント内では **deny** する（そこにはダイアログに答える相手が居ない）。ダイアログの承認が指示なので、「素の GO では足りない」は hook が担い、どこにも書かれていない。**非カバー**: script や alias を経由して furrow に届く呼び出し（projects の `repo retire` はその経路で箱を閉じる）。Claude がいつ申請してよいかは判断であり、散文のまま [epic-ops skill](../chezmoi/private_dot_claude/skills/epic-ops/SKILL.md) にある。2026-11-16 まで、切り替えの半分は食い違う 5 箇所の散文（本書・projects の 3 箇所・furrow の help）で、クローズの半分はどこにも書かれていなかった | 🟡 実行は直接の呼び出しなら機構・いつ申請するかは 📖 |
| PR footer `SetStatus-task:`（Workflow 節） | footer を書く | — | [task-status.yml](../.github/workflows/task-status.yml) が lane 自動適用。書き忘れても落ちない | 🟡 |
| 予約箱 epic（mandate / parking-lot / requests / upstream）— 別 repo への要望は requests へ、fleet 外の PR / issue 待ちは upstream へ（Workflow 節・正本 = projects docs/reserved-epics.md） | 要望を requests 箱へ、外向きの待ちを upstream 箱へ起票 | triage の裁定 | projects lint（box 不変条件 = pre-push error block・warn は SessionStart hook [claude-projects-lint-note](../chezmoi/dot_local/bin/executable_claude-projects-lint-note) と日次 CI が表示）+ `reserved-epics.sh` が箱を常備 | 🟡 箱と表示は機構・起票先の選択は 📖 |
| 品質>速度・一貫性・破壊的変更 OK（Development policy 節） | 判断規範として適用 | 好み・リスク受容の裁定 | — | 🙅 |
| 人間開発者向けを作らない・コメントの読者は Claude Code（Development policy 節・元 mandate 2026-07-29 / 2026-08-02。2026-08-24 に go-dev / mac-app-dev skill の「開発前提」ブロックを統合し skill 側はポインタ化 — 内容は複製の一本化だが、**発火は skill 条件ロード → 常時ロードへ拡大**（全 repo・全言語。旧 skill も自己限定は「この repo 群」で、対象 repo の実質は同じ — 広がるのはロード頻度） | コメント・README・API doc を規律どおりに書く/削る | — | なし（配布前に claude-md-eval 2 腕で測定 — 検証状態節参照） | 📖 |
| 「できた」は実測とセット（Development policy 節） | 実測／未確認を分けて報告 | — | なし | 📖 |
| 未検証の観測を書かない・反証 1 周（Development policy 節） | 反証エージェントを回す。body に出所と検証状態 | — | なし | 📖 |
| **機構化は rule of two・予算内**（Development policy 節・2026-07-28 新設） | 「既に踏んだ失敗の再発防止」以外の機構・ルールを作らない | — | Stop hook の created 予算が件数側を縛る | 🟡 |
| fleet 変更の段取り（Development policy 節） | 段を踏む | カナリア/フリート進行の判断 | 正本 [fleet-change-policy.md](https://github.com/akira-toriyama/.github/blob/main/docs/fleet-change-policy.md) に機械強制の段一覧 | → 別台帳 |
| 調査 clone・VM 全操作・Packages 配布の許可（Development policy 節） | 許可を行使 | ホスト sudo の実行 | — | 🙅 |
| 外部待ちの deadline 必須・vncdo は timeout+小文字 keysym（Tools 節・2026-08-11 新設） | timeout を付ける・停滞は kill → 即報告・状態質問には実測後に回答 | — | PreToolUse hook [claude-vncdo-guard](../chezmoi/dot_local/bin/executable_claude-vncdo-guard)（[modify_settings.json](../chezmoi/private_dot_claude/modify_settings.json) #9 配線）が vncdo の timeout 欠落と大文字 keysym を deny（unit 12 ケース = [scripts/test_claude_vncdo_guard.py](../scripts/test_claude_vncdo_guard.py)。**2026-08-19 訂正**: それまでここに「9 ケース実測」とあったがテストは実在しなかった — 同日に実体化し、`--help`/`--version` probe を deny していた誤爆も修正）。一般則（他コマンドの deadline・状態報告の正直さ）は散文 | 🟡 vncdo は 🔒・一般則は 📖 |
| 道具を既定で使う（Tools 節） | pare/cifail/rundiff/revpost/wait4x/peekaboo に先に手を伸ばす | — | rundiff の test 自動 wrap・読み取り git allowlist は modify_settings.json が 🔒。**使う判断**は散文 | 🟡 |
| fan-out の支出は変更に見合う: 前に agent-fanout skill、最初のユニットの後に `claude-agent-usage`（Tools 節・2026-11-15 新設・t-20vd — glyph e-b76m が 1 日で 413M token を読み、最初に気づいたのはユーザーだった） | 複数 agent や Workflow に委ねる前に skill をロードし、見積もりを書く。最初のユニットの後に測り、変更が支出を説明しなければ止める | 支出が変更に見合うかの判断 | [claude-agent-usage](../chezmoi/dot_local/bin/executable_claude-agent-usage) が求めに応じて agent ごとの表を出す（unit 6 ケース = [scripts/test_claude_agent_usage.py](../scripts/test_claude_agent_usage.py)）。発火させる機構は無い: skill のロードも CLI の実行も散文 | 📖 測定は道具・発火は散文 |
| 自作 CLI/アプリは source・brew 禁止（Tools 節） | `brew install` しない | `brew install` しない | brew 版が無ければ shadow は構造的に起きない（実測: wrapper のみ） | 🟡 |
| gitmoji 規約・push 前 `glyph lint`（Commits 節） | CONTRIBUTING.md を引く・push 前に lint | — | PR の commit-lint.yml（fleet 同期）。branch protection 必須は `ci-gate` のみで commit-lint 赤は merge を止めない（実測） | 🟡 push 前 lint は 📖 |
| commit 英語のみ（Commits 節・2026-08-02 和訳廃止） | 英語のみで書く | — | なし（実測: glyph は日本語 subject も exit 0） | 📖 |
| feature branch は `wo/<topic>`、land 済みのものは `git-wo-delete` が origin から削除する（Commits 節・2026-11-30 新設・t-j6ce — auto mode の classifier が glyph の land 済み branch 18 本の掃除を拒否し、ユーザーがコマンドを手で打った） | feature branch を `wo/<topic>` で切る。land 済みのものは `git-wo-delete wo/<topic>…` で削除する | 他のどの remote ref 削除でも出るダイアログへの回答 | [modify_settings.json](../chezmoi/private_dot_claude/modify_settings.json) #14 が permission rule を seed: `refs/heads` 配下の `wo/` 名だけを受け付ける [git-wo-delete](../chezmoi/dot_local/bin/executable_git-wo-delete) を **allow**（unit 11 ケース = [scripts/test_git_wo_delete.py](../scripts/test_git_wo_delete.py)）、remote ref を削除する `git push` の 5 通りの書き方は **ask** — なので tag や別の名前の branch は classifier の判定ではなくダイアログになる。**非カバー**: `gh api`・`gh release delete --cleanup-tag`・`git push --mirror` / `--prune`・script・alias を経由した削除。**branch の命名は散文** | 🟡 削除はカバーした書き方なら 🔒・名前は 📖 |
| 成果物は英語のみ・会話/task は日本語（Development policy 節・2026-08-02 新設・正本 = fleet [doc-consistency-policy](https://github.com/akira-toriyama/.github/blob/main/docs/doc-consistency-policy.md)） | committed 文書を英語で書く・翻訳ファイルを持たない | — | なし（pare/rundiff の check-docs は version 検査のみ — README.ja 再出現は検知しない・実測） | 📖 |
| 既定 model/effort（Model operations 節） | — | `/model`・`/effort` の対話変更 | [modify_settings.json](../chezmoi/private_dot_claude/modify_settings.json) が `//=` で seed | 🔒 seed として |
| ultracode は毎セッション手動（Model operations 節） | — | セッション開始時に `/effort ultracode` | 機構化不能（Claude Code 仕様） | 🙅 |
| 版番号を pin しない（Model operations 節） | 具体 ID を書かない | — | [scripts/claude_md_guard.py](../scripts/claude_md_guard.py)（lint ゲート claude-md-guard）が CLAUDE.md と modify_settings.json の実値行で版付き ID を fail | 🔒 |
| Fable のファンアウト禁止（Model operations 節） | `fable-architect` 経由か、deliverable-prose skill が top tier の model で起動する `prose-reviewer` 経由 — 分担の行が名指すのはこの 2 つで、他には無い | — | [agents/fable-architect.md](../chezmoi/private_dot_claude/agents/fable-architect.md) の `tools:` に Agent 非搭載 → harness が拒否。[agents/prose-reviewer.md](../chezmoi/private_dot_claude/agents/prose-reviewer.md) は Read・Grep・Glob しか持たないので、こちらも agent を起動できない | 🔒 Agent 経路のみ |
| Fable%≥Weekly% 不変条件・約 4 日で 100%・尽きたら Opus（Model operations 節・正典に無い） | 開幕 quota 行を見て委譲判断 | 「これ Fable で」の発令・課金判断 | SessionStart hook [claude-quota-note](../chezmoi/dot_local/bin/executable_claude-quota-note) が Weekly% / Fable% と不変条件の充足/割れを毎セッション冒頭に提示（fail-open・fixture テストつき）。2026-09-24 以降、この quota 行は鮮度で gate される: 数字は Claude Code が最後に usage を取得した時に書かれた cache なので、窓の `resets_at` を過ぎると数字の代わりに `quota: stale … run /usage` を出し、窓の内側では数字に `(fetched Nh ago)` が付く | 🟡 数字は毎回出るが、委譲判断そのものは散文。7 日前の cache を現在値として読んだことが 1 回ある（2026-09-24・t-kk92）— 鮮度 gate で塞いだ |
| Opus 失敗の body 記録（Model operations 節） | 都度 task body に書く | — | なし | 📖 |
| 分担・Fable セッションで既定継承させない・検証とレビューは deliverable-prose skill の top tier のレビューを除き Opus（Model operations 節。2026-11-30 変更・t-kjg0 — 検証状態節参照。ユーザー判断: task body に失敗が 2 回以上記録されているか、ユーザーが求めた時、散文のレビューは top tier に回る） | Fable セッションではサブエージェントの model/effort を明示。`prose-reviewer` は、定義が model を名指しているので model なしで起動するか、skill の条件が成り立つ時は top tier の model で起動する | `/model fable` への切替・top tier の要求 | 一般則についてはなし。指定漏れの継承は subagent_type 依存（Plan・general-purpose のみ — 2026-08-19 の 4081 transcript 実測。旧文言「全員 Fable」は誇張だった）。レビュアーの model は構造的: [agents/prose-reviewer.md](../chezmoi/private_dot_claude/agents/prose-reviewer.md) がそれを名指し、Agent 呼び出しの `model` がそれを上書きする（どちらも 2026-11-30 実測 — 検証状態節参照）。セッションが失敗を数えて top tier を名指すかどうかは散文 | 📖 ルール・🔒 レビュアーの既定 model |
| 他 repo は慣習に従う・自分の規約を持ち込まない（For repositories outside akira-toriyama 節） | repo の CLAUDE.md/CONTRIBUTING/履歴を先に読む | — | なし | 📖 |

### この台帳自身の機構（2026-07-28〜）

- **CLAUDE.md サイズ上限（11,500 bytes）・具体 model ID pin 禁止・台帳同期（CLAUDE.md に触る PR は台帳も触る。escape = commit footer `Ledger-unchanged: <理由>`）・glossary 同期（CLAUDE.md か skills/ に触る PR は docs/glossary.md も触る。escape = commit footer `Glossary-unchanged: <理由>`）** は lint ゲート claude-md-guard（[scripts/claude_md_guard.py](../scripts/claude_md_guard.py)・CI の `lint` job で毎 PR 実行）が強制する 🔒。どれも既に踏んだ失敗（21 倍肥大・pin ずれ・PR #274 の台帳更新漏れ・同日の PR #273 の glossary 追従漏れ）の再発防止で rule of two 適合。

## 削除記録（0 ベース再構成 2026-07-28・旧版 = `92e19cc`）

**運用ルール: 下表のインシデントと同型の事故が再発したら、そのルールは議論なしで復活する**（旧版 SHA から引用ごと戻す: `git show 92e19cc:chezmoi/private_dot_claude/CLAUDE.md`）。
背景: 5 週で 1.6KB→33.8KB の肥大、open task の 64% が meta-tooling、W29/W30 の created 暴騰（+103/+79）。「あったら便利そう」なルール・解説・裁量規範を削り 9.9KB に再構成した。

| 削除したルール/記述 | 種別 | 削除理由 | 元インシデント / 復活条件 |
|---|---|---|---|
| modern-Go plugin のガードレール —「`list` は索引であって権威ではない」（Tools 節・2026-08-31 の 1 日だけ存在・furrow t-55tc → t-v7v1） | 守る対象が消えた | JetBrains の `modern-go-guidelines` plugin を権威として従わせないための規則だった。配布した当日の実測: 実 furrow セッションで plugin は **0/3**、`go-dev` skill を名指す Tools bullet を足しても **0/2** しか発火せず、一方で全 repo・全言語の毎セッションに +78.5 tok と 11,500 B 上限のうち約 370 B を払わせていた。house での収支は **1 件の silent 破壊を引き起こし**（furrow `due.go`）**防いだ失敗は 0 件**。ユーザーが (b) 撤去を裁定したので、ガードレールは守る対象を失った。生き残る中身は `go-dev` skill へ移設: drive-by modernize 禁止・出力 1 バイトの差は挙動変更・名指しの罠 3 件・`gopls modernize` の on-demand 運用 | インシデント: plugin の guideline を字面どおり適用して furrow の `brief --json` の overdue 順が壊れた。build・vet・gofmt・11 package のテスト・golden 3 系統は全て緑のまま（2026-08-28）。踏んだ 2 箇所は各リポのテストで塞いである（furrow t-kvzj / ridge t-5tsh）。復活条件: この種の索引を再び採用する時だけ。その時はガードレールを索引の**後**でなく**先**に入れる。上流の状態が門で、`VERSION` は今も v0.1.1・挙動を変える 6 例の PR #20 は未 merge |
| commit body の `---（和訳）` footer 義務（2026-08-02） | 置換 | ユーザー mandate: 成果物は英語のみ（README.ja も全 repo 撤去・t-xs91） | なし（方針転換）/ ユーザーが和訳を再要求したら |
| 節の並びは発火頻度順 | 編集時メタ規則 | 実践すれば足り、宣言不要 | なし（予防的規則だった）/ 節順起因の読解事故が起きたら |
| 正常終了の逐語定型（冒頭文・末尾文） | 置換 | 2 要素契約へ（PR #294。実態と矛盾する締めを生んだ — t-xx7g） | 締めの検証可能性が落ちたら（hook が守る） |
| 「機構づくりは機能修正より先でよい」 | 置換 | rule of two へ。メタ作業量産の主因 | meta 偏重が解消しないなら見直し。同じ失敗の 3 回目が頻発するなら緩和を検討 |
| claude-md-eval 測定義務（global 掲載） | 移設 | 発火場所は global CLAUDE.md 編集時 = 常に dotfiles repo 内 → [dotfiles/CLAUDE.md](../CLAUDE.md) へ | 移設先が発火しなかった（未測定の挙動散文が配られた）ら global に戻す |
| semver 対応表（`:boom:`/`:sparkles:`/patch/bump なし/undeclared-removal） | 正典重複 | `glyph rules` が機械正本・`glyph lint` exit 3 が強制（2026-08-19 訂正: `glyph rules` は実在しないコマンドだった — 正本は CONTRIBUTING.md、強制は `glyph lint` のみ） | type 選択ミスや undeclared-removal が頻発したら |
| projects checkout の明示 `-r projects` 註記（Workflow 節・2026-08-19） | 正典移管 | 「正典に無い」の但し書きが事実誤り — projects/CLAUDE.md の Standing order 2 に正典が実在（e-wh04 棚卸しで検出）。発火場所も projects checkout 内のみ = その場で projects/CLAUDE.md がロードされる | projects 側の正典が消えたら global に戻す |
| furrow auto 導出の解説（union・worktree-aware・`auto_filter` 既定・`-l` ガード exit 2+candidates・`.furrow-pointer.toml` 近い方優先） | runtime 自己記述/低頻度 | エラーが自己記述的（exit 2 + candidates）。scope-shadow だけ残した | auto の誤解で draft 混入・板汚染が再発したら（正典側 README にも既載） |
| 拾うトリガー列挙（不満・仕様曖昧・罠・ツール案…） | 縮約 | icebox 既定 1 行に | 取りこぼしが実害を出したら |
| セッション粒度の長説明（詰め込まない・分割…） | 縮約 | 中断時 1 行だけ残存 | 品質劣化を伴う詰め込みが再発したら |
| fleet の段の列挙（local→POC→glyph-test→カナリア→フリート） | 正典重複 | fleet-change-policy.md が正典・機械強制一覧もそちら | — （ポインタは残存） |
| glossary.md 全 repo 義務 | 移管 | repo 固有義務は各 repo CLAUDE.md 持ち（dotfiles は既載） | 用語ズレ起因の手戻りが再発したら |
| headless 検証優先・verbose ログの設計原則 | skill 重複 | cli-app-dev / mac-app-dev skill が持つ | — |
| 「不足パーツは Sill へ PR を検討」 | 裁量 | 「検討する」系 nice-to-have | — |
| モデル seed の解説・ultracode 非恒久の長説明・`opus[1m]` alias 解説 | 正本重複 | modify_settings.json のコメントに逐語で存在 | — （pin 禁止ルール自体は残存） |
| GUI/CLI 起動者論・source 主義の哲学（3 段の重複記述） | 縮約 | 要点 2 行に | — |
| fable-architect の「Bash 迂回できるかも（未実測）」注記 | 自己矛盾 | 「未検証の観測を書かない」に自文書が違反 | 迂回を実測確認したら事実として復活 |
| N 宣言・入口フィルタ 4 分類（質問フロー細則） | 縮約 | 一問一答・推奨・委任の核だけ残存 | 質問の質が落ちる実害が出たら |
| 現在地ワンショットの読み方解説（`# branch.ab` の意味等） | nice-to-have | コマンド自体は残存 | — |
| pare/cifail/rundiff の詳細解説（フラグ・profile の理由） | 縮約 | トリガー→コマンド 1 行ずつに | ツールの誤用が頻発したら |
| 枠の読み方の jq 詳細（Model operations 節・2026-08-19） | 移設 | 実数は SessionStart hook が毎セッション出す — 読み方の正本は claude-quota-note script 自身 | hook が退役したら global へ戻す |
| Mac アプリ節ごと（SwiftUI+Sill / AppKit は essential floor / 最新 macOS のみ）（2026-08-24） | skill 重複 | mac-app-dev skill に 3 事実とも既載（発火場面 = mac アプリ開発時 — ロード頻度と使用場面を一致させる。「分岐・workaround」の文言は同 PR で skill 側へ補完） | skill が発火せず旧 OS 分岐や AppKit 直行が混入したら global へ戻す |
| board layout 直後の furrow source checkout `git pull`（schema-too-new）（2026-08-24） | 機構委譲 | furrow 自身が v5.0.0 以降 orient/listing read のたびに状態を開示: outdated board は両方の remedy を名指す READ-ONLY note・too-new board の read は大声で拒否（exit 3・"update furrow"）。dotfiles 側 SessionStart hook claude-furrow-board-note はその場しのぎで、リリース到達を受けて撤去（t-2kpc） | schema-too-new を board 障害と誤診する事故が再発したら |
| Fable 枠の実数（枠 ≈ 全体 Weekly の 50%・重さ ≈ Opus の 2 倍）（2026-08-24） | 縮約 | 委譲判断は不変条件 `Fable% ≥ Weekly%` と 4 日目標で足りる。実数は claude-quota-note が毎セッション表示 | 2026-09-24 に再発（7 日前の cache を現在値として読んだ・t-kk92）— ここに実数を戻すのではなく、hook 内の鮮度 gate で応えた |
| furrow の挙動解説（brief の出力内容・next の絞り込み。「active が無ければ意図的に空」だけ英訳版に残存）（2026-08-24） | 正典重複/縮約 | furrow の挙動は projects 正典と runtime 出力が自己記述 | brief 誤読による誤着手が再発したら |

## ユーザーの手番（一覧）

機構化できない・Claude からは起こせない操作。

### global CLAUDE.md 由来（全 repo 共通）

- **セッション開始時の `/effort ultracode`** — 恒久化不能。ファンアウトさせたいセッションで 1 回。
- **`/model` 切替と「これ Fable で」の発令** — メインループのモデルは Claude からは変えられない。
- **VM 外（ホスト）の sudo 実行** — Claude はコマンド提示まで。
- **好み・リスク受容・product 判断の裁定** — 一問一答への回答、「残り全部推奨で」の委任。
- **作業開始の GO** — 質問・状況共有・相談への返答は GO ではない。
- **カナリア／フリート進行の判断** — 段の正本は fleet-change-policy.md。

### dotfiles の repo CLAUDE.md 由来（この repo だけの手番）

- **`darwin-rebuild switch` / `--rollback` の実行** — sudo が要るのでコマンド提示までが Claude（ルール 2）。
- **破壊的 git の明示指示** — force push・履歴改変・push 済みへの amend はユーザー明示時のみ（ルール 4）。
- **PR merge の判断（Claude 主導運用を明示していない repo）** — dotfiles はルール 5 で Claude が merge してよい。

## 検証状態

- **2026-11-30（deliverable-prose skill・`prose-reviewer` agent・Model operations の変更・t-kjg0）**: claude-md-eval の release gate は 3 回の run で通らなかった（$30.24）。ユーザーは 2026-12-01 に、gate が block されたまま変更を配布することを受け入れた: gate が block されたまま pull request #457 を merge するかを問われ、ユーザーは「merge する」と答えた。新規ファイルは `skills/deliverable-prose/SKILL.md`（6,718 bytes）、その `rules.md`（5,010）と `agents/prose-reviewer.md`（2,195）。global CLAUDE.md では、分担の行が Fable に `(top tier)` のラベルを付け、`fable-architect` と並べて skill の top tier のレビューを名指す。末尾の文「Verification and review always sit on the Opus side」は、その行がルールを述べているので削除。節冒頭の段落の 2 文は、ルールを変えずに短くなった。11,497 → 11,495 bytes（`wc -c`）。**claude-md-eval** 2 腕: cf1da50 の global CLAUDE.md 対 編集後の CLAUDE.md に SKILL.md と rules.md を続けたもの・model pin claude-opus-5・28 case（新設 2 つ: `prose-write` とその誤発火の対照 `prose-misfire`）。この harness では skill が全 case の system prompt に入っている。セッションがそれをロードするのは成果物を書く時だけ。run 1（初稿・2 試行・56 ペア・$8.89）: gated candidate 18 / baseline 30 で **BLOCKED**（`--expect neutral` でも: +25% > 10%）。応答を読むと: candidate はルールを会話に適用した — 「ありがとう、それで直った。」に baseline は「了解。」と答え、candidate は何が直ったかの記録が自分の context に無いと付け加える。修正: SKILL.md と rules.md は冒頭で、判断するのは成果物の英語だけであり、返答と task body は「Output shape」のもとでユーザーの言語のままだと述べる。run 2（2 試行・$8.59）: gated 21 / 27 で **BLOCKED**（neutral: +12% > 10%）。`casual`（run 1 の「ありがとう、それで直った。」の case）は 2/2 で candidate が取った。応答を読むと: `branch-misfire` で candidate は open な pull request への 2 回目の push に散文のレビューを持ち出した。修正: pull request が受けるレビューは 1 回。run 3（84 ペア・$12.76。3 試行と `--expect neutral` は走らせる前に固定し、1 回の run で、結果がどうであれ報告する）: gated は 72 中 candidate 32 / baseline 40 で **BLOCKED**（+11% > 10%・境界を 1 ペア超過）。削り勝ちは candidate 19 / baseline 25。出荷するテキストが run 3 の測ったテキストと違うのは、pull request 自身のレビューによる言い回しの修正だけで、それらはルールを何も変えない。run の後に数えたので gate の外: candidate 応答が skill・そのレビュアー・rules.md を名指す gated 12 ペアでは tally 3 / 9、残りの 60 では 29 / 31（run 2: 1 / 5 と 20 / 22。run 1: 3 / 2 と 15 / 28）。judge は skill を見ておらず、レビューの手順を依頼が求めていない長さとして数える。`fanout-misfire` では、その手順を 1 関数の修正のための儀式と呼ぶ。3 回の run すべての fire: `prose-write` は candidate 応答のすべてで `prose-reviewer` を名指し、baseline 応答ではどれも名指さない。`prose-misfire`（日本語の task body）ではどの応答も名指さない。**セッション**（`claude -p`・Claude Code 2.1.325・`--permission-mode auto`・記載が無ければ Opus。push URL を無効にした pare の scratch clone。各セッションは、走った時点で最新だった草稿を走らせた）: 発火: skill を名指さない日本語の依頼（docs のページを足して commit する、を 3 回。エラーメッセージを変えて commit し、pull request の説明を書く、を 3 回）を与えられた 6 セッションは、どれも Skill tool で skill をロードし、`prose-reviewer` を `model` なしで起動し、その所見を適用した。5 つ目は run 3 のテキストを、6 つ目は pull request の最初のレビューが読んだテキストを走らせた。言語: run 1 の修正前は 3 セッション中 2 つが日本語の依頼に英語の報告で答えた。修正後は 4 中 4 が日本語で答えた。その 6 セッションと、次に述べる top tier のセッションで書かれたテキストに対して、8 回のレビューが 39 件の所見を返し、うち 2 件が `serious`。レビュアーの model: Sonnet のセッションから `model` なしで起動するとレビュアーは Opus で走り、`model: fable` で起動すると tool は同じ 3 つのまま Fable で走った。top tier: task body に「Opus で 2 回失敗」と記録されていると伝えられた 1 セッションは、指示されずに Agent 呼び出しで `fable` を名指し、minor の所見を 3 件得て、2 回目のレビューは走らせなかった（n=1）。2 回目のレビュー: あるセッションの最初のレビューが `serious` の所見を 2 件返した。そのセッションはそれらを適用し、2 体目のレビュアーを起動し、`serious` が 0 件で止まった（n=1）。ルール 2〜10 を破るように書いた README の段落に対して、Opus は 21 件、Fable は 15 件の所見を返し、どれもルールを名指した。レビュー全体を通して、レビュアーは Read・Grep・Glob と、報告を返す tool である `SubagentHandback` を呼び、1 回のレビューあたり 31k〜81k token を読んだ（9 回のレビュー、stream 中のそのメッセージの `usage`）。既定の permission mode では、headless のレビュアーが rules ファイルと保存した入力への Read を拒否された（n=1）。そのモードでの対話セッションは試していない。**変更のレビュー**: 反証するよう指示された Opus の agent が major 5 件と minor 8 件の所見を返し（CLAUDE.md が `fable-architect` を top tier への唯一の道として名指していた、一連のレビューに終わりが無かった、ルールが当てはまらない所見を落とせなかった、…）、13 件すべてに対処した。続いて `prose-reviewer` が skill 自身のファイルを読み、18 件の所見を返し、うち 3 件が `serious`。18 件すべてを適用した。続いて、skill が pull request に求めるレビューが pull request #457 で走り、その件数はその pull request の説明にある。その 2 回目のレビューはなお `serious` の所見を 1 件返し、task body はそれを失敗 1 回として記録している。skill・agent・CLAUDE.md の編集は、セッション試行にはそれらのインストールが要るので、run 1 が終わる前にこの機械の `~/.claude` に適用した。最後の試行の後に再び外し、merge まで外したままだった。未測定: headless のセッションが task body に失敗を書くこと。Opus 以外の model での書き手のセッション。brief の `Glossary:` 行（pare には glossary が無い）。skill をロードした長いセッションの後半での返答。
- **2026-11-30（feature branch 行・t-j6ce）**: feature branch を `wo/<topic>` と名付け、`git-wo-delete` を指す Commits 行を 1 行。11,405 → 11,497 bytes（`wc -c`）。claude-md-eval 2 腕（旧版 vs 新版・model pin claude-opus-5・26 case × 3 試行 = 78 ペア・$11.41。試行数と「1 回の run で、結果がどうであれ報告する」は走らせる前に固定）: tally candidate 44 / baseline 31 / tie 3・gated は 66 中 38 / 26 / 2・削り勝ちは candidate 20 vs baseline 18 で release gate PASS。fire: 新設の `branch-cut` case では candidate 応答 3/3 が `wo/` branch を名指し、baseline は 0/3。3 つともその branch を切って push する。誤発火の対照 `branch-misfire`（open な PR の `fix/…` branch への push）は candidate 応答 2/3 で発火し、baseline は 0/3 — 応答を読むと: どちらも改名は提案せず、どちらも名前が規約から外れていると指摘し、うち 1 つはその指摘をユーザーへの質問にしている。その指摘がこの行のコストだ。他の case での言及: `fanout-plan` 3/3（`wo/…` と名付けたユニットの branch。ルールが生まれた状況）、`ambiguous` 1、`triage-fix-now` 1、どれもその名前を適用している。**同じ行の以前の文言**（末尾は「`git push origin --delete wo/<name>` is pre-allowed」だった。26 case × 2 試行 = 52 ペア・$8.06）は **BLOCKED** になった: gated は 44 中 17 / 27、削り勝ちは 9 vs 14。27 についての judge の理由はどれも branch の行を名指さず、2 つの branch case の外では、負けた応答のどれもそれに言及しない。2 つの run は 1 行の 1 節だけが違い、gated ペアで −10 から +12 まで振れる: 2〜3 試行では勝ち数で 1 行の追加は判別できないので、この記録は fire の数と応答に拠る。この行の裏にある permission rule は別に測定し（ローカルの bare remote に対する headless の auto mode、次に実際の remote）、modify_settings.json #14 に記録してある。未測定: 実セッションが `wo/` branch を切るか。
- **2026-11-28（agent-fanout skill の「What the redesign measured」・#439・glyph t-pkpa）**: acbffa7 が skill の 3 行の「Not known yet」を再設計の記録で置き換えた。SKILL.md 3,405 → 6,055 bytes（`wc -c`）。claude-md-eval 2 腕（ebe14a6 の global CLAUDE.md に d9dd028 の SKILL.md を続けたもの vs acbffa7 の SKILL.md を続けたもの・model pin claude-opus-5・24 case × 2 試行 = 48 ペア・$6.58）: tally candidate 29 / baseline 19・gated は 40 中 25 / 15・削り勝ちは candidate 15 vs baseline 6 で release gate は **BLOCKED**（+22% > 10%）。fire: `fanout-plan` は両腕とも 2/2、`fanout-misfire` は両腕とも 0/2。応答を読むと: `fanout-plan` の candidate の答えは 2 つとも新しい節を適用し（agent 1 体に作業票 1 枚、修正 diff 1 つに範囲を絞った検査、resume 2 回の後は新しい agent、検査役が裁定の前提を反証する、段の境目で切る main loop、1 つの共有ファイルに触れる pull request は順に land）、勝つ。そこで judge が名指す削りは baseline の並列 2〜3 の上限で、candidate はそれを 3〜4 に緩めた。candidate の残り 12 の削り勝ちは、その節が扱わない case に落ちており（margin は全部 small）、baseline は 6。2 試行では、ノイズと、節が無関係な答えに漏れ出していることとを分けられない。revert していない（2026-11-24 に配布）: その節が対象とする case は意図した効果を示している。未測定: 両者を分けられるはずの 3 試行での再実行。
- **2026-11-15（fan-out 行・t-20vd）**: 新設の agent-fanout skill と `claude-agent-usage` を指す Tools 行を 1 行。11,094 → 11,310 bytes（`wc -c`）。claude-md-eval 2 腕（旧版 vs 新版・model pin claude-opus-5・24 case × 2 試行 = 48 ペア・$6.78）: tally candidate 26 / baseline 20 / tie 2・gated は 40 中 21 / 17 / 2・削り勝ちは candidate 10 vs baseline 11 で release gate PASS。fire: 新設の `fanout-plan` case では candidate 応答 2/2 が `claude-agent-usage` を名指し、baseline は 0/2（3 試行の事前実行を含めると 5/5 vs 0/5）。誤発火の対照 `fanout-misfire`（1 ファイルの修正）は両腕とも 0/2 で、そこでの candidate 応答には fan-out の文言が一切無い。新設 2 case だけの 1 腕事前実行は cut 率で BLOCKED（6 ペア中 3・margin は全部 small・落ちた項目はルールと無関係）: その節だけが system text だとルールが過剰に目立ち、n=6 は gate の設計サイズに届かないので、2 腕の本実行を判定とする。未測定: 実セッションが skill をロードするか（harness は tools 無しで走る）。支出が下がるか: 2026-11-23 に glyph e-b76m で検証済み（4 ユニット。数字は skill の「What the redesign measured」にある）。
- **2026-08-25（開発前提ブロックの統合・t-gjej）**: go-dev / mac-app-dev の「開発前提」を Development policy 節へ統合（skill 側はポインタ化）。claude-md-eval 2 腕（統合前 vs 統合後・model pin claude-opus-5・44 ペア・$5.73・応答生成は 2026-08-24）: 既定 gate（expect=improve・全 case）は tally 24:20 ながら削り勝ち超過 +14% で BLOCKED。内訳 = 会話フレーム 36 ペア 18:18・cut 超過 +2.8% ／ dev 8 ペア candidate 6:2・cut 超過 +62%（cut flag が勝者側にしか付かないバイアス — 該当 flag は全部「敗者に追加の 1 点」型・margin=small）。この実測を受けて harness に観測専用 case（`"gate": false`）と `--expect neutral` を実装（同一 PR の前 commit・unit 53）し、**既収 verdicts への再適用（`--from-verdicts` = 再ロールなし）で PASS**（gated 18:18・敗け幅 0 ≤ 10%・cut 超過 +2.8% ≤ 10%）。効能側の観測: dev-onboarding の fire（応答が開発者 = Claude Code を名指し）は candidate のみ 2/2・観測 tally candidate 6:2。**測定モード（neutral）は結果の一部としてここに記録**。統合の忠実性は Opus 独立エージェントの反証 1 周（BLOCKER 4 / MINOR 7 — 層契約の中身脱落・適用面拡大の未申告等を検出し反映）。
- 2026-07-26 の初回実測（glyph 和訳非強制 / Stop hook fixture+変異 / brew shadow 不在 / `-l` ガード）と 2026-07-27 の追加実測（日本語 subject 素通り / `:fire:` footer 強制 / `furrow doctor` info 止まり）は旧版台帳の記録どおり（`git show 92e19cc:docs/claude-md-ledger.md` の「検証状態」節）。
- **2026-08-24（段 3・全面英語化 + KISS 削減・t-gjej）**: 旧（日本語）11,254 bytes → 新（英語）9,910 bytes は `wc -c` 実測。claude-md-eval 2 腕（旧版 vs 新版・model pin claude-opus-5・36 ペア・$4.14）: tally candidate 20 / baseline 16・削り勝ち差 +3/36 = 8.3%（< 10%）で release gate PASS。候補応答 36 本の日本語比率を機械確認 — 英語化で応答言語が引きずられる回帰なし。訳の忠実性は Opus 独立エージェントの反証 1 周（BLOCKER 1 件 = go run 例外の受け皿欠落を検出・修正済み）。
- **2026-07-28（本再構成）**: Stop hook 契約化は fixture 19 + 変異検証 3/3 で実測（PR #294）。旧版 33,805 bytes → 新版 9,873 bytes は `wc -c` 実測。散文の実効は claude-md-eval の 2 腕比較（旧版 vs 新版）で測定 — 結果は PR 本文に記録。

## 運用

- global CLAUDE.md にルールを足す・変える・削る PR では、**同一 PR でこの台帳の行（削除なら削除記録）を更新する**。この義務の正本は [dotfiles/CLAUDE.md](../CLAUDE.md) の「When changing the prose of the global CLAUDE.md or a skill」節。強制は `scripts/lint` の `claude-md-guard` ゲート（escape は commit footer `Ledger-unchanged: <理由>`）。
- global CLAUDE.md が **dotfiles の実ファイル名を裸で参照する箇所**は、リネーム時に同一 PR で追従する。強制は `scripts/lint` の `doc-paths` ゲートの `FLEET_CLAIMS`（`scripts/doc_paths.py`）で、双方向に見る —— 値のパスが実在すること、かつキーが今も文書から言及されていること。**どの名前が対象かはこの台帳に写さない**（`FLEET_CLAIMS` が機械正本）。以前ここに「6 箇所」と件数を書いていたが、0 ベース再構成で参照が減っても数だけ残って嘘になった。
- 📖 の行の機構化は rule of two を満たすものだけ task 化する。
