---
name: mac-app-dev
description: Swift（AppKit/SwiftUI）で macOS アプリを開発・変更・debug するときに使う — AX/AppKit の落とし穴、packaging と code signing/TCC、テストと debug。（architecture と並行性の*設計* → software-architecture skill を見る。）自前の流儀を抽出したもの。
---

# macOS アプリの開発 — 自前の流儀

> facet（Swift の macOS アプリ）から抽出した汎用の知見。facet 固有の型名/domain は含めない。

## 設計・並行性 → `software-architecture` skill を見る
層の分離（Core / Adapter / View）・ports & adapters・DDD・YAGNI による層の判断・**並行性の設計の規則**（serial queue への一元化／actor をまたぐ辺を非循環に／値の snapshot での受け渡し／非 Sendable の境界）は、**`software-architecture` skill** にまとめてある＝二重に管理しない。その skill は、mac アプリの設計のときに自動で発火する。この skill は、以下の **macOS 固有の実装の仕組み**に専念する。

## UI の既定は SwiftUI + Sill（AppKit は floor と古いコードの保守だけ）
- **新しい UI は SwiftUI ＋ [Sill](https://github.com/akira-toriyama/sill)**（共通の UI の基盤。theme の中核と、共有の
  widget の一式を提供する）。**どの library があるかは、Sill の `Package.swift` を読む** ——
  ここにも global CLAUDE.md にも、一覧を書き写さない（写した瞬間にずれ始める。正本は 1 か所）。
- **AppKit を書いてよいのは 2 つだけ**: ① SwiftUI では届かない**必須の floor**（何が floor かの
  判断の基準と規律は `software-architecture` skill。floor の一覧を持つのは Sill の側で、skill ではない）
  ② 既存の AppKit のコードの**保守**。下の落とし穴の節は、この 2 つに効く実装の知識。
- **足りない部品は、アプリの側にその場限りで足す前に、Sill への PR を検討する**（共通にできるものを、
  各アプリに散らさない）。
- OS の対応は**最新の macOS だけ**。古い OS 向けの分岐や回避策は書かない。

## GUI の検証 → `macos-gui-verify` skill を見る

「UI の変更が本当に効いたか」の実機での検証は、**`macos-gui-verify` skill**（peekaboo +
使い捨ての Tart VM のラボ [capsule](https://github.com/akira-toriyama/capsule)）へ。
ホストを乱したくない検証は、capsule の VM の中で回せる。

## AppKit / AX の落とし穴
- agent 型のアプリ: `LSUIElement=true`（Dock に出ない）＋アプリをアクティブにしない panel（non-activating panel）。別の window にフォーカスする**前に** key を返す（クリックで panel が key を握ったまま離さない事故を防ぐ）。
- window の title などは **AX で解決する**（`kAXTitle`・短い TTL のキャッシュ・main の外で）。backend が埋めてくれると仮定しない。
- **flipped の clip view を初日から使う**（flipped でない `NSClipView` では、drag がときどき失敗する）。既知の直しは、先回りして採る。
- drag の状態は、mouseUp ではなく、**backend との往復のフラグ**（確定で clear する）でモデル化する。
- 新しい window は、アプリごとの AX の購読（`kAXWindowCreated`/`kAXFocusedWindowChanged`/`kAXUIElementDestroyed`）＋`NSWorkspace` の launch/terminate で検知する。swizzling はしない。
- ディスプレイの再構成は単一の `didChangeScreenParametersNotification` で処理し、~0.5s の debounce をかけ、画面外の window は最寄りの見えるディスプレイへ snap する。
- private の SkyLight/CGS は、`dlsym` で読み取りだけに使う。Space をまたぐ移動には SIP-off が要る → 公開 API + AX に留めて、SIP-on を保つ。

## packaging / 署名 / build
- **TCC の許可は、署名の identity ＋ bundle id に紐づく** → ad-hoc の署名は、build のたびに許可を失う。**永続の自己署名の証明書 ＋ 固定の bundle id** で、build をまたいで許可を保つ。
- `@main` は名前付きの型にする（`@main enum App` を普通の .swift に置く）。`main.swift` は、実行ターゲットの `@testable import` を壊す。
- 新しい `Sources/*` には `.target`、`Tests/*` には `.testTarget` を必ず付ける。

## テスト / debug
- **`swift build` と `swift test` の両方を手元で通す。** この Mac では Xcode が select されている。CI が CommandLineTools だけでも build する理由と、それを手元で再現するコマンドは、`.github` の [docs/swift-toolchain.md](https://github.com/akira-toriyama/.github/blob/main/docs/swift-toolchain.md) にある。
- GUI のバグ: **理論より先に観察する** — 画面録画からフレームを抜き出して（`ffmpeg -i in.mov -vf fps=3 f_%02d.png`）、PNG を読む。頻繁に通る経路には、環境変数で有効にするログを置く。
- 直しが 2 回以上外れたら、OS の挙動を**使い捨ての、純粋な AppKit の `.executableTarget` の砂場**（アプリに依存しない）に切り出して、OS の設定を A/B で比べる（MRE）。
- 科学的な debug（観察→仮説→実験）＋`git bisect`。きれいな commit が、bisect を安くする。
- ホストに影響する変更や、新しい許可の流れの検証は、**VM**（Tart・APFS-COW の clone + suspend の snapshot）のきれいな環境で確かめる。
- 2 層のログ: 常に出す `Log.line` ＋ 環境変数で有効にする `Log.debug`（無効なときの費用は、bool の判定 1 回）。一時ファイルに書き、有効なときだけ stderr にも写す。

## 開発の前提 → global CLAUDE.md の「開発の方針」を見る
書き手・読み手・保守者は Claude Code（コメントの規律と、contributor 向けの整備をしないことを含む）。正本は global の「これらの repo は Claude Code が書き、読み、保守する」の項目＝ここに複製しない。
