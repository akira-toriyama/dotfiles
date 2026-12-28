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
  超えて background に回り、迷子になった実績がある。各操作の後に、capture（27 の guest では、中で
  `screencapture -x`）ですぐ確かめる。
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
  でもよい。

### VNC の座標

2026-12-28 に、tart 2.42.0 と、capsule の base の clone（macOS 27.3 と 26.5）で測った。

- **VNC の座標は、VNC サーバが持つ画面の中の位置。** 決まった倍率は無いので、x と y を別々に計算する:

  `VNC の座標 = guest の point の座標 × サーバの画面の大きさ ÷ guest の画面の大きさ（point）`

- **サーバの画面の大きさは、`capture` が撮った PNG の大きさ。** ふだんは guest の画面の pixel と同じになる。1024x768
  point の guest では、1x（`tart set --display 1024x768px`）なら point がそのまま VNC の座標で、2x（host が 2x のときの
  `--display 1024x768`）なら 2 倍する。
- **macOS 27 の guest では、VM を起動した後の最初の接続で、サーバの画面が 1280x720 になる**（7 回の起動で 7 回。guest の
  画面が 1024x768 でも 1920x1080 でも同じ）。次の接続では大きさが変わるので、1280x720 からは計算しない。起動したら、
  座標を使う前に `capture` だけの呼び出しをし、PNG が guest の画面の pixel（下のコマンドが出す point × scale）と同じ
  大きさになるまで繰り返す。2 回目の接続でも 1280x720 だったことが 1 回ある。
- **`capture` で始めた呼び出しに、move と click を続けない。** 27 では、10 回のうち 9 回、どちらも guest に届かなかった。
  `move` で始めて、途中に `capture` を挟む形は届いた。
- **27 の `capture` の絵から、押す場所を読まない。** 画面の上半分が 2 倍の大きさで写り、色も違う。正しいのは PNG の大きさ
  だけ。押す場所は、`capsule-ax-dump` が出す point から計算する。画面を見るときは、guest の中で `screencapture -x` を使う。
- 狙った場所に届いたかは、move の後に、guest の中で cursor の位置を読んで確かめる。画面の大きさ（point）と scale も出る:

  ```sh
  ssh … osascript -l JavaScript - <<'EOF'
  ObjC.import("AppKit")
  const s = $.NSScreen.screens.js[0], f = s.frame.size, p = $.NSEvent.mouseLocation;
  `${f.width}x${f.height} pt, scale ${s.backingScaleFactor}, cursor ${Math.round(p.x)} ${Math.round(f.height - p.y)}`
  EOF
  ```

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

## 版を見分ける（4 と 3.9.4）

先に `peekaboo --version` を打つ。この skill の peekaboo のコマンドは 4 の書き方で、3.9.4 では次の表のとおりに
読み替える。この skill のコマンドのうち、表に無いものは、どちらの版でも同じに書ける。

| すること | 4 | 3.9.4 |
|---|---|---|
| 画像なしで AX ツリーを読む | `see --app MyApp --tree --no-screenshot` | `inspect-ui --app MyApp` |
| 修飾キー付きのキーを押す | `press cmd+s --snapshot "$ID"` | `hotkey cmd,s --app MyApp` |
| AX の action を呼ぶ | `action AXPress --on elem_1 --snapshot "$ID" --foreground` | `perform-action --action AXPress --on elem_1 --snapshot "$ID"` |
| ホイールを回す | `scroll --direction down --amount 3 --foreground` | `scroll --direction down --amount 3` |

- 4 で 3.9.4 の名前を打つと、`was removed in v4` と出て exit 1 で終わり、代わりのコマンドが `.error.hint` に入る。
  表に無い古い名前とフラグは、peekaboo の
  [v4-migration.md](https://github.com/openclaw/Peekaboo/blob/main/docs/v4-migration.md) で引く。
- 3.9.4 の daemon は、最後のコマンドの後も 300 秒残る。その間に 4 の `see` を打つと、`CAPTURE_FAILED` で失敗するか、
  返ってこない。`peekaboo daemon stop` で止めてから打ち直す。
- 3.9.4 の書き方は、この Mac と capsule の VM に 3.9.4 が残る間だけ要る。どちらも 4 になったら消す。

この節から「注意」までの版ごとの振る舞いは、断りが無ければ、4.11.1 と 3.9.4 を capsule の base の clone
（macOS 26.5）で 1 つずつ実行して測った（2026-12-27）。

## 基本のループ（見る → 選ぶ → 押す）

```sh
# 1) 見る。see は画像と AX ツリーを取り、Screen Recording が要る。
#    --tree --no-screenshot は AX ツリーだけを読み、Screen Recording が要らない:
peekaboo see --app "MyApp" --json > "$TMPDIR/ui.json"      # --mode screen で画面全体・--app frontmost も可
peekaboo see --app "MyApp" --tree --no-screenshot --json > "$TMPDIR/ui.json"

# 2) 選ぶ。is_actionable=true で絞る（3.9.4 の inspect-ui だけは JSON の形が違う。下の「JSON の形」）:
jq -r '.data.ui_elements[] | select(.is_actionable) | "\(.id)\t\(.role)\t\(.label)"' "$TMPDIR/ui.json"
ID=$(jq -r .data.snapshot_id "$TMPDIR/ui.json")

# 3) 別プロセスからでも、id と snapshot で操作できる。4 では、1 回操作するたびに 1) からやり直す:
peekaboo click --on elem_8 --snapshot "$ID"                # --snapshot を省くと、最新の snapshot を使う
peekaboo set-value "text" --on elem_2 --snapshot "$ID"
peekaboo press return --snapshot "$ID"
peekaboo action AXPress --on elem_1 --snapshot "$ID" --foreground
peekaboo type "text" --app MyApp                           # snapshot は要らない
peekaboo menu click --app MyApp --item "New"               # snapshot は要らない
```

- **4 の snapshot は、1 回操作すると古くなる。** 同じ snapshot でもう 1 回 `click` や `type` を打つと、
  `SNAPSHOT_STALE` で断られる。3.9.4 では、`--snapshot "$ID"` を毎回渡せば、同じ snapshot で続けて操作できる。省くと、
  3.9.4 でも 2 回目から断られる（`click` は `SNAPSHOT_STALE`、`perform-action` は `INVALID_INPUT`）。
- **snapshot が見つからないときは `SNAPSHOT_NOT_FOUND`** になる。どちらの code でも、撮り直す。
- **既定は background での配送**（フォーカスを奪わない）。key window が要るときだけ、`--foreground` を付ける。例外は次の
  2 つ:
  - 4 の `press` は、`--snapshot` も `--foreground` も無いと断られる（`--app` だけでは足りない）。`AXPress` の
    `action` は、`--foreground` が無いと断られる。
  - 3.9.4 の `menu click` は、対象のアプリを前面に出す。4 では出ない。
- **exit 0 は、UI が変わったことの証拠にならない。** 4 の操作の JSON は最上位に `effect` を持ち、`confirmed` は変化を
  確かめたこと、`unverifiable` は送っただけのことを示す。`click`・`press`・`action`・`menu click` は
  `unverifiable` だった。もう一度見て、結果を確かめる。
- **4 の `type` が `could not be verified` で失敗しても、文字は入っていることがある。** 打ち直す前に、欄を見る。

### Screen Recording が無いときにできること

ツリーを読むことは、どちらの版でもできる。その snapshot で操作できるかは、版で違う。

- 3.9.4 では、`inspect-ui` の後の `click --on` が届いた。
- 4 では、`click` と `press --snapshot` が断られる。`set-value`、`action`、`press --app MyApp --foreground` は届いた。
  Screen Recording があれば、画像なしで読んだ snapshot でも `click` が届く。

### 見えないとき

- **普通のウィンドウでない panel は、`see --app` では撮れない**（`shareable window` が無いと出る）。facet の tree の
  panel は、どちらの版でも、画像なしの読み方でなら読めた。
- **SwiftUI（NSHostingView）の中身は、どちらの版でも見える**（facet の tree の見出しと、素の NSHostingView のボタンと
  入力欄で実測）。不透明な要素 1 個しか出なければ、アプリの側の AX の欠如と決めずに、生の AXUIElement を辿って
  確かめる。capsule の中なら `capsule-ax-dump`、ホストなら薄い Swift の CLI が要る。
- **Electron 系は、経路で結果が変わる**（3.9.4 と VS Code で実測。4 は未検証）: `inspect-ui` は `element_count = 0` +
  「No accessible UI elements found」を返すのに、同じアプリを `see --mode screen` で撮ると、
  **517 要素（うち操作できるもの 400）が取れた**。0 要素は「AX が無い」ことを示さないので、`see` に切り替えて
  確かめる。

### JSON の形

**`see --json`（成功）** — `.success = true`、`.data` の直下がすべて。4 の `--tree --no-screenshot --json` も同じ形:

| キー | 中身（実測値の例） |
|---|---|
| `.data.ui_elements[]` | `{id, role, label, role_description, bounds{x,y,width,height}, is_actionable}`。`id` は `elem_8` の形式。4 には `ax_role`・`is_enabled`・`value` もあり、欄の中身を `value` で読める |
| `.data.snapshot_id` / `.data.window_title` / `.data.application_name` | `meta` の階層は**無い** |
| `.data.element_count` / `.data.interactable_count` | 画面全体 1 枚で 517 / 400（3.9.4） |
| `.data.ui_map` | 3.9.4 は `~/.peekaboo/snapshots/<id>/snapshot.json` への**パス**（全量はこの先）。4 は空文字で、`--no-remote` を付けたときだけパスになる |
| `.data.capture_mode` / `.data.is_dialog` / `.data.execution_time` | — |
| `.data.screenshot_raw` / `.data.screenshot_annotated` | **既定は空文字**。画像が要るなら `--path` / `--annotate` |

- **出力は大きい**（3.9.4 の画面全体で約 160KB）。素で `cat` せず、jq で絞るか、`--app` で対象を狭める。

**3.9.4 の `inspect-ui --json`（成功）** — `see` とは**別の形**。`.success = true` / `.data.isError = false`:

- `.data.meta.snapshot_id` — **`.data.snapshot_id` ではない**
- `.data.meta.{element_count, actionable_count, truncated, used_cache}`
- `.data.meta.summary.{action, target_app, window_title, capture_app, capture_window}`
- `.data.content[].text`（= `.data.text`）— **人が読むためのテキストの塊**。role ごとに
  `elem_8 - "保存" - at (100, 200) size 80x24` の形で並び、非操作要素には `[not actionable]` が付く。
  **`.data.ui_elements[]` は返らない**ので、jq で直接 select できない。
  絞り込むには、`--max-elements` で減らすか、テキストを grep する。

**失敗** — `.success = false` + `.error.{code, message}`、**exit 1**（成功は 0）。code は、同じ状態でも版と
コマンドで違う:

| 状態 | 4 の `see` | 4 の `see --tree --no-screenshot` | 3.9.4 の `see` | 3.9.4 の `inspect-ui` |
|---|---|---|---|---|
| アプリは動いているが、ウィンドウが無い | `INTERACTION_FAILED` | `INTERACTION_FAILED` | `WINDOW_NOT_FOUND` | `VALIDATION_ERROR` |
| ウィンドウはあるが、**共有できる**ものが無い（Finder のデスクトップだけ、など） | `INTERACTION_FAILED` | 成功 | `UNKNOWN_ERROR`（`--no-remote` を付けると `WINDOW_NOT_FOUND`） | 成功 |
| Screen Recording だけが無い | `--app` は `WINDOW_NOT_FOUND`、`--mode screen` は `PERMISSION_ERROR_SCREEN_RECORDING` | 成功 | `--app` は `PERMISSION_ERROR_SCREEN_RECORDING`、`--mode screen` は `CAPTURE_FAILED` | 成功 |
| Accessibility だけが無い | `INTERACTION_FAILED` | `ACCESSIBILITY_INCOMPLETE` | `WINDOW_NOT_FOUND` | `VALIDATION_ERROR` |
| どちらの許可も無い | `WINDOW_NOT_FOUND` | `WINDOW_NOT_FOUND` | `PERMISSION_ERROR_SCREEN_RECORDING` | `VALIDATION_ERROR` |

- **許可が無いことは、code に出ないことが多い。** どちらの版でも、`WINDOW_NOT_FOUND` などの、ウィンドウやツリーの失敗に
  見える。ウィンドウを探したり撮り直したりする前に、`peekaboo permissions status --all-sources` で許可を確かめる。
- message には、**アプリ名がローカライズした名前で来る**（Notes → 「メモ」）ことがあるので、文字列の一致に使わない。
- **3.9.4 では、`--json` の出力が壊れて、jq が落ちることがある**（`debug_logs` の中に、`\'` という
  不正な JSON のエスケープが混じる）。2026-07-27 に `see` で **3 回遭遇**したが、
  同じコマンドを 5 回続けて実行しても**再現しなかった** —— ウィンドウの状態しだいで、
  **確実な再現の条件は未特定**。落ちたら黙って諦めず、まず撮り直す。4 で起きるかは未検証。

## 注意

- **この skill のコマンドの exit code は素の 0/1**（自前の 0/1/2/3 ではない）。エラーの詳細が要るときは、必ず `--json` を付け、stderr ではなく JSON のエラーを読む。
- 要素は、tree の dump が返す `elem_N` の id（+ 必要なら `--snapshot`）で指す。`button 1 of window 1` のような位置の index は、tree が変わると壊れるので使わない。
- Peekaboo が重い、変化が速すぎるなどの実害が出たら、代わりの手 = facet の AX の module で、薄い Swift の CLI を自作する。※以前の仕様の下書きは `~/claude-cli-tools-memo.md` にあったが、**このファイルは今は無い** — 実害が出た時点で task を切り、設計し直すこと。
