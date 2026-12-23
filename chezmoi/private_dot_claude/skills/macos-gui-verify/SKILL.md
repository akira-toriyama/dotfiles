---
name: macos-gui-verify
description: macOS アプリの GUI の振る舞いを端から端まで検証するときに使う — akira-toriyama の Swift の family のアプリでは、capsule の `make verify PROFILE=<app>`（Tart VM のラボ。family のアプリはすべて rack 済み）が**既定**の経路。ホストで直接使う peekaboo（AX tree の JSON + click/type/press）は、family の外のアプリか、その場限りの確認に使う。Swift/AppKit/SwiftUI のアプリで「UI の変更が本当に効いたか」を確かめるためのもの。
---

# macOS の GUI の検証 — family のアプリは capsule が既定、ホストで直接なら peekaboo

> 出典: エージェント向けの CLI の調査（2026-07-03。採用の task = projects t-c0s2・done）。peekaboo = openclaw/Peekaboo（MIT）、homebrew.nix で宣言済み（`openclaw/tap/peekaboo`）。

## family のアプリの GUI の検証は capsule が既定（Tart VM の検証ラボ）

ホストで直接 GUI を自動化すると、フォーカスや Space を奪い、複数の display の座標と TCC の不安定さで、
結果が揺れる。**akira-toriyama の Swift のアプリの family で「UI の変更が効いたか」を検証するときは、
capsule を既定の経路にする** — ホストで直接 peekaboo（下のループ）を使うのは、
family の外のアプリか、その場限りの手元での 1 回だけの確認に限る。
[capsule](https://github.com/akira-toriyama/capsule)
（local: `/Volumes/workspace/github.com/akira-toriyama/capsule`）。

- **family のアプリは、どれも profile を持つ。** profile の名前と、それぞれが何を確かめるかは、
  capsule の README の [Status の表](https://github.com/akira-toriyama/capsule#status) にある。
  「profile がまだ無いから手で」は、family には成り立たない。関門はアプリの形で決まる。SwiftUI・
  AppKit の control = AX の label / 独自の描画 + 本物の NSWindow = AX の幾何 /
  AX を読むアプリ = 自前の reader を関門に / headless の daemon = 制御の経路 +
  ログ（正典 = capsule の `docs/design.md` §The gate taxonomy）。
- **入口は 1 つのコマンド**（生の tart のループを手で組まない）:

  ```sh
  cd /Volumes/workspace/github.com/akira-toriyama/capsule
  make verify PROFILE=<app>   # ホストで build → clone → :ro で共有 → 操作 → AX で assert → 破棄
  ```

  内訳と設計の判断の正典は、capsule の README / `docs/design.md`。
- 調査に使う 2 つの変数（知らないと、毎回全部やり直しになる）: `CAPSULE_KEEP=1` =
  clone を残し、後から SSH で調べる / `CAPSULE_NO_BUILD=1` = 前回のホストでの build を
  再利用し、driver を速く繰り返す。
- profile は、アプリの `origin/main` を fetch して build する。ほかのものを検証するときは、
  profile の写しを作らず、変数で渡す:
  - `CAPSULE_REF=<ref>`: その ref を build する。push していない branch も選べる。
  - `CAPSULE_NAME=<札>`: 名前を `<profile>-<札>` に分ける。同じ profile を並べて回せる。
  - `CAPSULE_DEPS="sill=<path>"`: 依存を、手元の package に差し替える。
  - `CAPSULE_PATCH=<file>`: わざと壊した build などを、patch で作る。判定は `PASS` ではなく
    `PATCHED BUILD, not the product` になる。
- 対象のアプリの profile が無ければ、profile + driver + fixture の 3 つのファイルを
  書くところから始める（雛形 = `profiles/wand.toml`、手順 = capsule の
  `docs/design.md` §Adding an app）。
- base image が無いマシンでは、先に `make bake`（無人・数分）か、既存のイメージの
  `.tvm` を `make import` する。
- VM は使い捨ての前提 — 中身を壊しても、VM を消してもよい。ホストへの影響は、ほぼ無い。
- capsule の AX の層は、peekaboo ではなく **`capsule-ax-dump`**（生の AX を辿る）。
  SwiftUI（NSHostingView）の subtree は、`inspect-ui` だと子を持たない不透明な
  要素 1 個になる（2026-08-04 に facet で実測 — 下の Electron の注意と同じ種類）。
- 素の `tart` を手で叩くときだけ、`export TART_NO_AUTO_PRUNE=1` が必須
  （`make verify`/`make bake` は自分で設定する。素の `tart clone`/`pull` は、
  OCI の cache を LRU で自動的に刈り込み、ほかの VM を黙って消すことがある）。

## VM への合成キーボードは VNC 経由（2026-08-10/11 に実測・facet #448 の受け入れ）

SSH 経由の合成キーの CGEvent は、VM の中のアプリに**届かない**（マウス系は届く — 非対称）。
キーが要る検証は、`tart run --vnc-experimental` + vncdotool で回す。

- 起動: `TART_NO_AUTO_PRUNE=1 tart run <vm> --no-graphics --vnc-experimental`。
  **stdout をパイプで加工しない**（`| head` は vnc:// の URL とパスワードを飲み込む —
  実績あり）。URL は生の出力から読む。パスワードは run ごとに変わる。
- **すべての vncdo の呼び出しに `--timeout <sec>` が必須**（PreToolUse の hook `claude-vncdo-guard`
  が、欠けた呼び出しを拒む）。timeout 無しの hang で一晩を失った実績が出発点。
- **keysym は小文字**（`key down` / `key enter` / `key space`）。大文字の `key Down` は、
  tart の VNC サーバが相手だと無限に hang する（実測）。これも hook が拒む。
- **Bash 1 回 = vncdo の呼び出し 1 回**に分ける。数珠つなぎの Bash が tool の timeout を
  超えて background に回り、迷子になった実績がある。各操作の後に、capture ですぐ確かめる。
- ただし、**vncdo は接続（呼び出し）ごとに、pointer/修飾キーの状態が独立している** —
  呼び出しをまたいだ `move` は次の `mousedown` に引き継がれず、(0,0) のクリックに
  化ける（2026-08-11 に実測: ⌘drag のつもりが壁紙の ⌘click になり、desktop の表示が発動した）。
  **drag と修飾キー付きの操作は、1 回の呼び出しの中で必ず連鎖させる**:
  `vncdo --timeout 25 -s … keydown super move X Y mousedown 1 move X2 Y2 mouseup 1 keyup super`。
  連鎖の途中に `capture out.png` を挟めば、drag の途中の画面も撮れる。
- **修飾キーの組み合わせ `key super-n` は、修飾キーが落ちて素の `n` になる**（実測）。
  組み合わせは使わず、`keydown super key n keyup super` の連鎖にする — それでも VM の中の
  アプリに cmd+N が届かないことがあり、その場合は SSH の側の `peekaboo menu click --app <App> --item "New"` が確実。マウスも、SSH の側の `capsule-click X Y` は
  pointer の状態の問題と無縁で、VNC より信頼できる（VNC が必須なのはキーだけ）。
- サーバは、実質的に 1 クライアント専用: hang したクライアントが居座ると、後続がすべて
  詰まる。詰まったら、`pkill -f "vncdo -s"` してから撮り直す。
- capture は frame buffer から直接撮るので、TCC は要らない。ホイールは、SSH 経由の `peekaboo scroll`
  でもよい。座標系は、VM の frame buffer の実寸（Retina 2x）。

## 前提（TCC）

この節のコマンドは、Bash のサンドボックスの外で動かす。中では、付与済みの許可も `Not Granted` と出て、責任を持つ
プロセスは空になる。Rex についての事実は、Rex 1.0.1、macOS 26.7.3、peekaboo 3.9.4 での実測（2026-12-23）。

- **Accessibility と Screen Recording は、`Rex Server` に付与する。** macOS は、CLI の許可を、その CLI ではなく
  責任を持つプロセス（responsible process）で判定する。Rex の中の lead と teammate では、どちらもそれが
  `Rex Server`（`com.superlogical.rex.server`）で、`Rex` のアプリではない。peekaboo は `.app` の bundle が無い CLI
  なので、System Settings の一覧に peekaboo という項目は出ない。手元で build し直した binary でも、付与し直す必要は
  ない。
- 責任を持つプロセスは、macOS に聞く。`ps` で親を辿ると、teammate では tmux で止まり、`Rex Server` に着かない:

  ```sh
  python3 -c 'import ctypes,os; l=ctypes.CDLL(None); b=ctypes.create_string_buffer(4096); l.proc_pidpath(l.responsibility_get_pid_responsible_for_pid(os.getpid()),b,4096); print(b.value.decode())'
  ```

- 許可の確認: `peekaboo permissions status --all-sources`（`--json` も使える。`bridge` と `local` の 2 つの source が出る）。
- **付与はユーザーの手番**（macOS に、TCC を付与する API / CLI は無い。`tccutil` は `reset` だけで、
  `TCC.db` は SIP で守られている）。Claude の側にできるのは、**プロンプトを出させること**まで
  ——「System Settings > プライバシーとセキュリティ > 画面収録 で Rex Server を ON」と伝える。
- **付与した後に、`Rex Server` を再起動しない。** どちらの許可も、server を動かしたまま効いた。
  `rex server stop` は、session の中のプログラムをすべて終わらせる（`rex server stop --help`）ので、すべての lead が
  止まる。teammate も一緒に止まる見込み（未検証）。
- 画面収録を付与した後の最初の撮影で、macOS の確認がユーザーの画面にもう一度出た。撮る前に、ユーザーに伝える。
- AI provider の設定（API key）は、自動化の用途には要らない。

## 基本のループ（見る → 選ぶ → 押す）

```sh
# 1) AX ツリーを見る。既定は see（構造化配列が返る唯一の経路。Screen Recording 必須）:
peekaboo see --app "MyApp" --json          # --mode screen で画面全体・--app frontmost も可
peekaboo inspect-ui --app "MyApp" --json   # Screen Recording が無い時だけ。返る形が違う（下記）

# 2) 要素を選ぶ。see は .data.ui_elements[] を返す。is_actionable=true で絞るのが速い:
peekaboo see --app "MyApp" --json | jq -r '.data.ui_elements[] | select(.is_actionable) | "\(.id)\t\(.role)\t\(.label)"'
#    snapshot は .data.snapshot_id、ウィンドウ名は .data.window_title（meta 階層は無い）。
#
#    ★ inspect-ui は構造化配列を返さない — テキスト塊なので jq で select できない:
peekaboo inspect-ui --app "MyApp" --json | jq -r '.data.content[].text'
#    → "elem_8 - \"保存\" - at (100, 200) size 80x24 - desc: \"...\"" 形式。role ごとに
#      グループ化され、非操作要素には [not actionable] が付く。
#    snapshot は .data.meta.snapshot_id、ウィンドウ名は .data.meta.summary.window_title。

# 3) 別プロセスからでも id で操作できる（snapshot 経由で live 再解決）
peekaboo click --on elem_8 [--snapshot <snapshot-id|latest>]
peekaboo type "text" --app MyApp
peekaboo press return / peekaboo hotkey cmd,s / peekaboo set-value / peekaboo perform-action / peekaboo menu
```

### JSON の形（2026-07-27 に両方とも実測・peekaboo 3.9.4）

**`see --json`（成功）** — `.success = true`、`.data` の直下がすべて:

| キー | 中身（実測値の例） |
|---|---|
| `.data.ui_elements[]` | `{id, role, label, role_description, bounds{x,y,width,height}, is_actionable}`。`id` は `elem_8` の形式 |
| `.data.snapshot_id` / `.data.window_title` / `.data.application_name` | `meta` の階層は**無い** |
| `.data.element_count` / `.data.interactable_count` | 画面全体 1 枚で 517 / 400 |
| `.data.ui_map` | `~/.peekaboo/snapshots/<id>/snapshot.json` への**パス**（全量はこの先） |
| `.data.capture_mode` / `.data.is_dialog` / `.data.execution_time` | — |
| `.data.screenshot_raw` / `.data.screenshot_annotated` | **既定は空文字**。画像が要るなら `--path` / `--annotate` |

- **出力は大きい**（画面全体で約 160KB）。素で `cat` せず、jq で絞るか、`--app` で対象を狭める。

**`inspect-ui --json`（成功）** — `see` とは**別の形**。`.success = true` / `.data.isError = false`:

- `.data.meta.snapshot_id` — **`.data.snapshot_id` ではない**
- `.data.meta.{element_count, actionable_count, truncated, used_cache}`
- `.data.meta.summary.{action, target_app, window_title, capture_app, capture_window}`
- `.data.content[].text`（= `.data.text`）— **人が読むためのテキストの塊**。
  **`.data.ui_elements[]` は返らない**ので、jq で直接 select できない。
  絞り込むには、`--max-elements` で減らすか、テキストを grep する。

**失敗** — `.success = false` + `.error.{code, message}`、**exit 1**（成功は 0）。code は、実測で 4 種:

| code | いつ | どちら |
|---|---|---|
| `WINDOW_NOT_FOUND` | アプリは動いているが、ウィンドウが無い | `see` |
| `UNKNOWN_ERROR` | ウィンドウはあるが、**共有できる**ものが無い（Finder のデスクトップだけ、など） | `see` |
| `VALIDATION_ERROR` | 同じ「ウィンドウ無し」の状態 —— **`see` と code が違う** | `inspect-ui` |
| `PERMISSION_ERROR_SCREEN_RECORDING` | Screen Recording が付与されていない | `see` |

- どの message も、**アプリ名がローカライズした名前で来る**（Notes → 「メモ」）ので、文字列の一致に使わない。
- **`--json` の出力が壊れて、jq が落ちることがある**（`debug_logs` の中に、`\'` という
  不正な JSON のエスケープが混じる）。2026-07-27 に `see` で **3 回遭遇**したが、
  同じコマンドを 5 回続けて実行しても**再現しなかった** —— ウィンドウの状態しだいで、
  **確実な再現の条件は未特定**。落ちたら黙って諦めず、まず撮り直す。

- 既定は background での配送（フォーカスを奪わない）。key window が要るときだけ、`--foreground`。
- snapshot が期限切れなら `SNAPSHOT_NOT_FOUND` → 撮り直す。
- **Electron 系は、経路で結果が変わる**（VS Code で実測）: `inspect-ui` は `element_count = 0` +
  「No accessible UI elements found」を返すのに、同じアプリを `see --mode screen` で撮ると、
  **517 要素（うち操作できるもの 400）が取れた**。0 要素は「AX が無い」ではなく、
  **`inspect-ui` の経路で見えていないだけ**なので、`see` に切り替えて確かめる。
- **SwiftUI（NSHostingView）も `inspect-ui` に映らない**（2026-08-04 に facet で実測）:
  subtree の全体が、子を持たない不透明な要素 1 個になる。生の AXUIElement を辿れば、全階層が
  見える（`AXOpaqueProviderGroup` の下に実際の要素がある）ので、アプリの側の AX の欠如と誤診しない。
  capsule の中なら `capsule-ax-dump`、ホストなら生の walk をする薄い Swift の CLI が要る。

## 注意

- **exit code は素の 0/1**（自前の 0/1/2/3 ではない）。エラーの詳細が要るときは、必ず `--json` を付け、stderr ではなく JSON のエラーを読む。
- 要素は、tree の dump が返す `elem_N` の id（+ 必要なら `--snapshot`）で指す。`button 1 of window 1` のような位置の index は、tree が変わると壊れるので使わない。
- Peekaboo が重い、変化が速すぎるなどの実害が出たら、代わりの手 = facet の AX の module で、薄い Swift の CLI を自作する。※以前の仕様の下書きは `~/claude-cli-tools-memo.md` にあったが、**このファイルは今は無い** — 実害が出た時点で task を切り、設計し直すこと。
