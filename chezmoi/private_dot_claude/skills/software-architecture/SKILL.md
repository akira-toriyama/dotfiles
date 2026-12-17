---
name: software-architecture
description: macOS アプリ（Swift/AppKit/SwiftUI）の architecture を設計・構成するときに使う — Clean Architecture、DDD、ports & adapters、層分け、依存の規則、domain event、設計としての並行性。自前の方法論を抽出したもの（macOS アプリ限定）。
---

# macOS アプリの architecture — 自前の方法論

ネイティブの macOS アプリ（Swift/AppKit または SwiftUI）を、差し替えられる OS の backend の上で、純粋なロジックの core が複数の UI の面を動かす形に構成するための、再利用できる方法論。本番で使っている window manager のコードベースから抽出した。型の名前は一般化し、原則はそのまま残した。**範囲 = macOS アプリ**（言語を問わない汎用のものではない）。

## 層分けと依存の規則

アプリを 3 つの層に分け、*同じ純粋な core が複数の UI の面を動かし*、*同じ UI が複数の backend の上で動く*ようにする:

- **Core** — 純粋なロジックだけ: domain の状態、規則、engine、**port の protocol**、event の型。値としての OS のプリミティブ（`CGRect` のような幾何の型）はかまわない。**UI framework、backend、OS とのやり取りは置かない**。
- **Adapter** — ちょうど 1 つの OS/framework の backend を包み、backend 固有の型が現れてよい**唯一の**場所。adapter は複数あってよいが、backend の型は自分の module から出さない。
- **View** — GUI だけを持ち、薄く保ち、業務のロジックを持たない。**port の protocol** と話し、具体的な adapter とは話さない。

依存の規則（Clean Architecture / Hexagonal）: **ソースコードの依存は常に内側**、Core の protocol に向く。Adapter と View は Core に依存し、Core は外側の何にも依存しない。

- **「層をまたぐのは、いつも protocol が欠けているということ」。** 判定: ある型が境界を越えて届く必要があるなら、port を導入する — 型を漏らさない。
- **継ぎ目で、backend に中立な model の型に変換する。** View と controller は、adapter の内部の型を決して見ない。

### なぜ 2 層でなく 3 層か

価値は 3 つの異なる場面で現れる — どれも起こりそうにないなら、3 つ目の層は要らないかもしれない。どれか 1 つでも起こりうるなら、残す:

1. **テストの面** — Core は UI framework なしで全体を動かせる。adapter は、用意した event の流れを与える契約テストを受ける。view は薄いまま。
2. **backend の差し替え** — 新しい adapter は stub から始め、どの view も壊さずに段階的に育つ。古い adapter を退役させるのは、1 つの module の差し替えで済む。*view は port しか知らないから*。
3. **1 つの状態に複数の view** — 各 view は、同じ model の 1 つの面。新しい view は、Core にも Adapter にも触れずに差し込める。

## UI toolkit: 既定は最上位、逃げ道は閉じ込める

**View** 層がどの UI framework を import するかは architecture の選択であって、view ごとの気まぐれではない。既定は**最も上位の toolkit**（macOS では SwiftUI）にし、下位のもの（AppKit）は、**名前を付けた少数の必須の floor に閉じ込めた逃げ道**として扱う — floor とは、上位の toolkit が本当に届かない箇所。

**floor の正式な一覧はここには無い。** 下の規律のとおり、一覧はプロジェクト自身の正本に属する。自前の repo では、共有の UI library **[Sill](https://github.com/akira-toriyama/sill)** がそれにあたる — floor を宣言する前に、その `Package.swift`（library の契約）を確かめる。Sill がその後で覆った floor は、もう floor ではないから。自前の既定（SwiftUI + Sill）は、`mac-app-dev` skill を見る。

1 つの本番のコードベースで観察した floor を、次に挙げる。ここに置くのは、**「必須」が何を意味するかを合わせる目盛りとしてだけ**であって、写す一覧としてではない:

- **IME / テキスト入力の中核** — 上位の入力欄が出さない、marked-text（変換中の文字列）の横取りと、確定前のキーの振り分け（Return / Esc / 矢印）。
- **フォーカスを保つ、アプリをアクティブにしない（non-activating）panel の殻** — 最前面のアプリやメニューバーを奪わずに、key と入力を受ける浮いた window（と、親からはみ出す popup）。*殻*は下位のもので、中身には上位の view を載せる。
- **選択できるリッチテキストの描画** — inline の装飾（code の pill、表 / 引用の罫線）付きで、連続した選択とコピーができるもの。上位のテキストのプリミティブでは、装飾と選択が両立しない。

境界の侵食を防ぐ規律:

- **それらの floor の外で下位の toolkit が要るように*見えた*ら、「たぶん上位のもので可能」と扱う — 広げる前に、spike / MRE で証明する。** floor は証拠で増え、都合では増えない。（「層をまたぐ ⇒ port が欠けている」と同じ形: 下位の toolkit に手を伸ばす ⇒ まず上位の道が無いことを証明する。）
- **逃げ道を使うのは*仕組み*だけで、見た目には使わない。** floor にした widget でも、色 / フォント / レイアウト / データ / エラーの状態は上位に残す。下位の部分は、それ以上分けられない engine（text view の中核、window の殻）だけ。
- **floor の正式な一覧は、方法論ではなくプロジェクトの正本に置く。** *形* — 少数の必須の floor、広げる前に確かめる — は変わらない。正確な一覧は、platform と共有の UI library が進化するにつれて動く。UI の移行を追跡している場所に固定し、そこを参照する。

## Ports & Adapters

**port** は Core の protocol で、外部の能力の 1 つの*軸*を表す（例: backend の port = 状態の問い合わせ + 変更のコマンド + event の流れ。それとは別に、capture/副次的な資源の port）。

- **実装が 1 つでも port を残す。** 本番の adapter が 1 つだけでも、継ぎ目には価値がある: 用意したデータを与える stub/fake に差し替えて、純粋な core を単独でテストできるようにする**テストの継ぎ目**になる。
- **port は backend の軸に沿って分け、恣意的に分けない。** ある能力が*backend の軸*で異なる — 違う OS framework、違う権限/entitlement、任意または版で決まる利用可否 — なら、その能力は自分の port + module に値する。同じ軸 → 同じ adapter。
- **port を framework に中立に保つ。** データを運べる中で*最も中立な*表現（UI framework の image ではなく、中立な image の型）を返し、受け取る。UI framework での包装は view に押し出し、view の module が OS の backend を import しないようにする。
- **変わりうる外部の契約は、すべて port として扱う。** 入力の文法（CLI/args）、wire format、ディスク上の snapshot: Core に*純粋な翻訳器*を置いて、生の外部入力を安定した内部の表現に写し、不純な殻（exit code、stderr、I/O）は外側の client に置く。「parser と文法の関係は、backend の port と backend の関係と同じ: 外の世界が変わる間も、hexagon の内側を安定に保つ継ぎ目」。構文を移行しても、payload は byte 単位で同じに保つ。

## DDD の構成要素

コードがその名前を一度も使わなくても、パターンは当てはまる。短い**対応表**（Clean-Arch / DDD ↔ 自分の module）を持ち、2 つの語彙がずれないようにし、予備知識なしに開き直したときにも意図が残るようにする。

- **Entity** — 同一性を持つ、可変の domain のオブジェクト。
- **Value Object** — 不変の、同一性/スタイル/幾何の値。
- **Aggregate Root** — 子を*所有する* entity（メンバーを所有するコンテナ）。子は root を通して変更する。
- **Repository** — port の protocol。
- **Domain Service** — どの 1 つの entity にも属さない、状態を持たない操作（突き合わせ、幾何の問い合わせ、フォーカスの確定、拡大縮小）。
- **Domain Event** — *非同期の流れで消費する* backend の event の型（「domain event」の節を見る）。
- **Bounded Context** — 1 つの binary = 1 つの context。context の間の翻訳は要らない。
- **Ubiquitous language** — 用語を glossary で管理する。名前の変更は、コードと*同じ変更*で入れる。

## 先送りするもの（YAGNI）と理由

正統な Clean Architecture / MVVM が定める層を、意識して省くことはできる — **ただし、判断を覆す構造上のきっかけを正確に記録し、それが起きるまで蒸し返さない。**

- use case の形が backend の呼び出し（と retry）を包む 1 行の wrapper である間は、**独立した Use Case / Interactor の層を作らない** — 層にしても、100% が定型の記述になる。Controller の中に畳む。**取り出すきっかけ:** 新しい view が入り、**かつ**同じ操作が 2 つ以上の view のコードの経路に現れる。
- AppKit では **ViewModel を作らない**: よく形作られた **view ↔ controller の callback protocol** — 下へは不変の snapshot、上へは意図の callback — が、定型の記述なしにすでに ViewModel の仕事をしている。**きっかけ:** view を複数の window/host で再利用しなければならなくなる。（SwiftUI では損得の計算が違うが、きっかけで考える筋道はそのまま当てはまる。）
- **一般のパターン:** ある層の今の実例が純粋な定型の記述になるなら、その層を先送りする。正確なきっかけ（たいていは「同じロジックが 2 か所以上にある」）に名前を付ける。判断を凍結する（「明示の見直しの回なしに蒸し返さない」）。

## 継ぎ目とテストのしやすさ

- **層の置き場所は、テストのしやすさでも決める。** 純粋な計算 / 純粋なデータの helper は、*呼び出し元が adapter にしか無くても* Core に属する — 移すことで、テストできない OS 依存の単位が、完全に覆われた純粋な単位に変わる。
- **port が差し替えの継ぎ目** — stub を port に適合させ、本物の adapter と入れ替えて、用意したデータで core を動かす。
- **純粋な値の型は、最初の利用者と一緒に 1 つの変更で出す** — 利用者のいない分割をしない — すると、どの merge も単独でテストでき、意味を持つ。
- **内部の構造ではなく、振る舞いに対してテストする** — 結果 / 描画の冪等性での等価を使う。見た目だけの変更で壊れる、ソースの位置に敏感な比較（例: AST の等価）は使わない。

## domain event

OS の通知を、**adapter→core の継ぎ目を渡る domain event** としてモデル化する:

- backend の port は **event の流れ**（中立な domain event の型の、非同期の流れ）を出す — DDD の Domain Event で、生の callback ではなく、反応的に消費する。
- **流れ:** adapter が OS（accessibility / window system の通知、workspace の launch/terminate、…）を観察し、雑音の多い framework 固有の信号を、きれいな中立の event に翻訳して流れに出す。Controller がそれを消費し、Core の状態を突き合わせる。core/controller は、生の OS の通知を決して見ない。
- **observer のライフサイクルは**、小さな再利用できる契約（一貫した `init(onChange:)` / `start()` / `stop()` の形）の裏に**隔離する**。どの observer の型も、同じ形で差し込める。

## architecture の関心事としての並行性

スレッドは後付けではなく、第一級の設計の次元である:

- **可変のサブシステムごとに、直列化の権限を 1 つ。** adapter の可変の状態はすべて 1 つの serial queue に閉じ込め、*すべての*変更**と読み取り**をそこに通す（読み取りも、書き込みとぶつかって壊れる）。これが `@unchecked Sendable` の adapter を健全にする — すべての状態の入口に precondition を置き、閉じ込めを実行時に強制する。
- **actor をまたぐ辺を非循環に保つ。** `main → workQueue` は*常に非同期*にする。`workQueue → main` を*同期*にしてよいのは、main で動かなければならない framework に固定された読み取り（例: 画面の幾何）だけ。main が work queue を待って止まることは無いので、辺は循環しない — どこかに `main → workQueue` の同期が 1 つでもあれば循環が閉じ、deadlock する。
- **領域をまたぐときは不変の値の snapshot を渡し、可変の状態を共有しない。** work queue で状態を確定し、*値の計画*（要素 + frame）を 1 回の受け渡しで、main に閉じた driver に渡す。2 つの時計は状態を共有しない。
- **非 `Sendable` の UI の境界を明示する。** preset/style のデータは純粋な `Sendable` の値（例: hex の `UInt32`）に保ち、非 `Sendable` の framework のオブジェクト（例: 色）を作る*解決後*の側だけを `@MainActor` に縛る。framework のオブジェクトを、main actor の外で解決しない。

## 別の投影は純粋に保つ

同じ domain の状態を*投影*する、直交した 2 つ目の方法（同じ entity の上の、別のまとめ方/レンズ）を足すときは、線を守る:

- **投影と変更の計画の面を、丸ごと純粋な Core に置く** — `project(...)` 関数と `resolve(...) → Plan` 関数 — すると網羅的に unit test でき、view は描画だけに留まる。
- **設定と結果を別の型に保つ** — *宣言した*設定（ユーザーが求めたもの）と、*計算した*描画できるもの（描画したもの）。混同しない。
- **新しいモードが正確に縮退するようにする** — 設定が無いときは、古い既定と byte 単位で同じものに畳まれる。明示の `isActive` 述語の裏に置く。
- **変更は純粋な resolver に通す**: resolver は、意図から実行できる `Plan` を作り、core の不変条件を検証し、不変条件が保てないときは**何もしない計画**（no-op / 元の位置に戻す）を返す。不純な controller は、何かをする計画だけを実行に回す。
- **1 度計算し、N 回描画する** — すべての view が、計算済みの順序付きの一覧を 1 つ消費する。だから、複数の view の強調/選択のロジックは、どの面でも同じになる。

## 範囲の規律: architecture としての非目標

architecture は、作らないと決めたものでもある:

- **越えない能力の境界を最初に名付けて、守る**（sandbox、entitlement、SIP-on、公開 API のみ、注入しない）。「この機能は境界を越えさせるか?」を関門の問いにする — 越える機能は、後付けではなく別の fork になる。これで core は小さく、信頼のモデルは無傷に保たれる。
- **外部のツールの関心事を取り込まず、組み合わせる**（ショートカット、ルールの engine、永続化は外に任せる）。
- **明示して設計に入れない限り、実行時の状態を永続化しない** — 設定は読み取り専用のテンプレートで、実行時の上書きはそのセッション限り。

## architecture を守る横断的な決まり

- **診断も依存の規則を守る** — logging の道具を Core に置き、どの層も層の境界をまたがずに呼べるようにする。
- **対称で、パターンに基づく面** — UI の面を足すには、新しい項目 1 つと、それに合う dispatch の case だけで済むようにする。view ごとの専用の flag を再び持ち込まない。「Core/Adapter に触れずに view を足す」約束は、CLI でも同じ形にする。
- **正規化の継ぎ目は 1 つ** — 未知や範囲外の入力は、拒否せずに既定値に clamp / 正規化する。それを `effective*` アクセサの裏に置き、アクセサを*唯一*認められた読み取りの経路にする。生の optional のフィールドを直接読まない。
- **理由は repo の中に置く** — 対応表、glossary、参考文献の一覧（広い→狭い、言語に中立→言語固有の順）を持ち、貢献者が予備知識なしに repo を開き直しても、意図と ubiquitous language が残るようにする。

## 要約のチェックリスト

1. 3 つの層 — Core（純粋）/ Adapter（それぞれ backend の軸 1 つ）/ View（GUI のみ）。層をまたぐ ⇒ port が欠けている。
2. すべてが内側、Core の protocol を向く。backend の型は adapter から出さない。継ぎ目で変換する。
3. View 層の既定は最上位の UI toolkit（SwiftUI）。下位のもの（AppKit）は、名前を付けた少数の必須の floor に閉じ込める — 広げる前に確かめ、正式な一覧はプロジェクトの正本に置く。
4. 実装が 1 つでも port を残す — それがテストの継ぎ目。
5. port は backend の軸で分ける。framework に中立に保つ（包装は view で）。
6. 変わりうる外部の契約（文法、wire format、snapshot）は、純粋な翻訳器を持つ port として扱う。
7. use case と view model の層は、YAGNI で先送りする。正確なきっかけを記録する。それが起きるまで凍結する。
8. コードはテストのしやすさで置く。値の型は、最初の利用者と一緒に出す。
9. OS の通知は、adapter→core を渡る中立な domain event の流れとしてモデル化する。
10. 可変のサブシステムごとに直列化の権限を 1 つ持ち、すべての出入りをそこに通し、実行時に強制し、actor をまたぐ辺を非循環にする。領域は値の snapshot でまたぐ。
11. 別の投影は純粋に保ち（`project`、`resolve→Plan`）、正確に縮退させ、述語の裏に置く。view は、計算した結果を描画するだけ。
12. 越えない能力の境界を名付けて守る。範囲外の機能は fork であって、選択肢ではない。
13. Clean-Arch/DDD の対応表と glossary を持ち、予備知識なしに開き直しても、意図と言葉が残るようにする。

## 正典の参考文献

- *Hexagonal Architecture (Ports & Adapters)* — Alistair Cockburn
- *Clean Architecture* — Robert C. Martin
- *Domain-Driven Design* — Eric Evans
- *Implementing Domain-Driven Design* — Vaughn Vernon
