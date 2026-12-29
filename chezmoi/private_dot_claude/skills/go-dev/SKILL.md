---
name: go-dev
description: Go の CLI/ツール（furrow・cifail・pare の系統）を新しく作る・書く・変更するときに使う — go-template からの作り始め、internal/ の配置、薄い main + Execute()int、cobra と標準ライブラリの使い分け、型付きの exit code の契約、発生源でのエラーの分類、modern idiom / 新しい stdlib API の採否（ついでの modernize の禁止・gopls modernize の使い方と限界）、go.mod の下限と toolchain 行 + govulncheck による supply chain、table/golden/fuzz のテスト（stdlib のみ、testify なし）、glyph の draft を公開して行う release。言語に依存しない CLI の UX の一般則 → cli-app-dev / GitHub・CI の運用 → github-practices。自前の流儀を抽出したもの。
---

# Go の CLI の開発 — 自前の流儀

> furrow・cifail・pare を中心に（modern idiom の節は ridge・rundiff も監査の対象）、akira-toriyama の Go 製の CLI の実際のコードから抽出し、標準的な Go の指針（Effective Go / Go Code Review Comments / go.dev / staticcheck）と突き合わせた **Go の実装の仕組み**。CLI の UX の一般則（引数の文法・exit code の意味・stdout/stderr の分離・設定の読み取り専用・配布の方針）は `cli-app-dev` skill が正典＝ここでは重ねず、「Go のコードとして何を書くか」に専念する。GitHub/CI/release の**運用**の面は `github-practices`。

## 新しい CLI を作るとき
- **`go-template` から作る**: 手順は、その [README](https://github.com/akira-toriyama/go-template#make-a-new-tool) にある。CI・release・`flake.nix`・exit code の契約が、動く形で入っている。名前は、repo を作る前に、`github-practices` の「新しい repo の名前を決める」で調べる。

## modern idiom / 新しい stdlib API — 採り方と、外部の索引に権威を渡さないこと

モデルの知識の境界より新しい stdlib API を採るときの規律。要点は、**外部の索引を書き換えの権威にしない**こと。JetBrains の `modern-go-guidelines` plugin は、2026-08-31 に入れて同じ日に外した（実際のセッションでの発火は 0/3。自前の repo では 1 件を黙って壊し、防いだ失敗は 0 件）。同じ形の索引を再び入れるときも、最初の 3 条（設計・挙動・名指し）が索引より先に効く。

- **設計は既存が勝ち、表現だけは modern が勝つ**: 一貫性が問われるのは層の構成・命名・error の分類であって、stdlib API の綴りではない。modern idiom を採るのは**いま書く行・いま編集する行**だけで、触っていない行を**ついでに modernize するのは禁止**。
- **挙動にはバイトも含まれる**: JSON の出力・並び順・exit code が 1 バイトでも動けば、挙動の変更。置き換えたら、golden を走らせて確かめる。「挙動が変わるなら skip する」を自己申告で済ませない — 壊れた 2 件は、どちらも全テストが緑のまま壊れていた。
- **名指しの禁止**（① は furrow で実測（2026-08-28）／②③ は stdlib の doc から導き、go1.26.5 で挙動を確かめた）:
  - `sort.SliceStable` を `slices.SortFunc` にしない（**`slices.SortStableFunc` だけ**）。furrow の `due.go` でこれをすると、build・vet・gofmt・全 11 package のテスト・golden の 3 系統が緑のまま、`brief --json` の overdue の順が壊れた＝本当のリスクは「壊れても誰も気づかない」こと。踏んだ 2 か所は、furrow t-kvzj / ridge t-5tsh で、各 repo にテストを足して塞いである。
  - `strings.Cut`/`bytes.Cut` に置き換えたら、**`!found` の分岐を残す**（`Index` の -1 の判定を落とすと、区切りが無いときに空文字を正常な値として扱う）。
  - **`t.Context()` を `t.Cleanup` の中で使わない**（理由と回避策は「テスト」の節が正本）。
- **下限（floor）が上がるまで、新しい API は使えない**: 判定は go.mod の **`go` 行**だけ（`toolchain` 行は関係ない＝実測）。どの repo がどちらかは写さず、`grep -h '^go ' */go.mod` で見る（このファイルは、一覧を写して古くした実績を後の節に持っている）。
- **機械の側は `gopls modernize`**（公式の x/tools。型の解析で動くので索引より安全だが、既存のコードしか直せない。v0.23.0 の analyzer は 23 本）:

  ```sh
  GOTOOLCHAIN=local go run golang.org/x/tools/gopls/internal/analysis/modernize/cmd/modernize@v0.23.0 ./...
  ```

  所見は repo の全体に出るが、**適用するのは、いま編集している行に当たる所見だけ**（残りは読むだけ＝ついでの modernize の禁止は、機械の側にも同じく掛かる）。**`check.sh` には入れない**: 2026-08-28 に furrow・ridge・rundiff の計 178 件を監査し、上の「名指しの禁止」に当たる危険な箇所の指摘は 0 件だった＝まだ 1 件も失敗を防いでいないので、機械化の条件を満たさない。要るときに、手で走らせる。畳みたくなったときのための実測が 2 点ある。**所見は stdout でなく stderr に出る**。**この `go run` の形は exit 1** になる。`go run` は子の 0 以外の値を一律 1 に潰し、本当の値は stderr の末尾に `exit status 3` という文字列で出るだけ＝`-eq 3` で判定すると、永遠に発火しない。exit 3 が要るなら、`go install` して binary を直接叩く。nixpkgs の gopls（v0.23.0）に modernize のサブコマンドは無いので、この `go run` が入口。

## 配置とパッケージ（3 本に共通の背骨）
- **`cmd/<bin>/main.go` は 3 行の殻**: package の doc ＋ `func main(){ os.Exit(cli.Execute()) }` だけ。flag もロジックも置かない＝唯一テストできない process の境界（`os.Exit`）を隔離し、その下はすべて return で返すので、unit test できる。`<bin>` = repo の名前（module のパスが `/v2` で終わっても変わらない）。
- **コードは 100% `internal/` の下に置き、export する API はゼロ**。app であって lib ではない＝誰も `go get` で結合できないので、配置を自由に組み替えられる（標準: `internal/` は import の制限が強制される）。
- **純粋な core を 1 つ**: I/O なし・global 変数なし・決定的。名前は仕事で付ける（pare=`budget` / furrow=`core` / cifail=`model`+`extract`）。`util`/`helpers`/`common` のような寄せ集めは禁止（package の名前は振る舞いを表す＝google style）。
- **`internal/cli` は、引数と出力の adapter に徹する**: parse→core を呼ぶ→render→`func Execute() int` で、exit code の契約を持つ。domain のロジックを持たない。
- **引数の解析は、subcommand があるときは cobra、command が 1 つなら標準ライブラリ**（`flag` か、手書きの parse）。cobra を使うときは、command を `cmd_<group>.go`（1 command = 1 つの `newXxxCmd()`）に分け、`root.go` は配線＋Execute だけにする。`go-template` は手書きの parse で、cobra に替えるときに直す所は、その README の [Subcommands](https://github.com/akira-toriyama/go-template#subcommands) にある。
- **port（interface）は core/domain の側で宣言し**、adapter の下位の package（`store/fsstore`=本物・`store/memstore`=テスト用）で実装する。上位は interface に依存し、具体的な adapter には依存しない。※標準の「interface は consumer の側で定義する」から**意図的に外す**（→末尾の「意図的に外す点」）。
- **coordinator は要るときだけ**: 複数の front-end（furrow=CLI＋TUI）や本物の調整があるときにだけ、`internal/app` を**変更の唯一の集約点**として挟む。無ければ入れない＝細かさは問題に合わせる（pare 3pkg / cifail ~8 / furrow ~13）。テンプレートで固定しない。
- **各 package の冒頭の doc comment に、層の役割＋禁止事項を書く**（'no I/O' / 'dependency-free' / 'holds no logic'）＝次のセッションが全部を読まずに層の違反を見抜ける、強制できる仕様。標準の package comment の規約に、自前の禁止事項を上乗せしたもの。
- **build の identity は `internal/version` に隔離する**。`-ldflags -X` で注入し、既定は `"dev"`。ソースに本番の版を書かない。素の `go build` は、`runtime/debug` の VCS の stamp に倒れる＝stamp していない build も識別できる。

## エラーと exit code の対応
- **exit code の契約は、core の名前付きの `Code` int 型＋定数で、1 か所に**定義する。各コードに、「呼び手が何をすべきか」を comment で書く（2=引数を直せ・retry するな / 1=該当なし（空の結果は crash ではない）/ 3=内部-IO）。script や agent が分岐に使う**公開の API＝意味を安定に保つ**（一般則は cli-app-dev）。
- **失敗を理解した地点で、すぐに `*core.Error{Code,Msg,…}` に分類する**（`Usagef`/`APIf`/`Validationf` の 1 行の constructor）。上位で文字列を照合して、導き直さない。※標準の「`%w` で wrap して、呼び手に任せる」から意図的に外す（exit code が製品の契約だから）。
- **すべての error を、`ExitCode(err) int` という 1 つの集約点で解決する**: 型付きのものを拾い、nil→0、未分類（`*core.Error` でないもの）→internal(3)。**usage(2) には決して倒さない**（未分類は、定義により internal）。拾い方は go.mod の下限しだい。**1.26+ で新しく書くとき／その行を編集するときは `errors.AsType[*core.Error](err)`**（out 変数が要らず、`(E, bool)` を返す）。1.25 系は `errors.As`。1.25 に `AsType` は無く、書くと **`go vet` が落ちる** — `errors.AsType requires go1.26 or later (file is go1.25)`。⚠️ `go build` と実行は通ってしまうので、build では気づけない。どちらかは repo の一覧を覚えず、go.mod を見る。⚠️ 既存の `errors.As` は**一括で置き換えない**（上の、ついでの modernize の禁止がそのまま効く）。
- **cobra を使う道具では、最上位に来た素の error を usage(2) にする**（既定が反転する唯一の場所＝Execute の wrapper の中で、`ExitCode` の中ではない）。app/core は必ず `*core.Error` を返す契約なので、素の error = cobra が引数を断ったもの。cobra の無い道具では反転しない＝引数の誤りは自前の parse が usage に分類し、素の error は internal(3) のまま。
- **`%w` で wrap するのは、`errors.Is` で分岐する sentinel を保つときだけ**（furrow の `ErrNonFastForward`＝sync が pull+push を retry すべきかの判定）。それ以外は分類し直して、決定的なコードの対応を保つ。sentinel は `var Err…`、型付きの struct は `Error` の接尾辞（staticcheck ST1005: error の文字列は小文字で、句点なし）。
- 追加のコードは、本物の第 3 の結末があるときだけ、慣例に倣う番号で足す（124=timeout、GNU の timeout に準拠）。意味は comment に書く。判定をすでに stdout に出したなら、error の struct の `Silent` flag で二重の報告を止める。
- **package が 1 つの小さな CLI は縮める**: core の package ではなく、ローカルの `exitError{code,err}`＋`Unwrap()`（pare）＝同じ「発生源で分類し、Execute で集約する」を、ちょうどよい大きさで。

## 設定（Go の実装）※ 読み取り専用・clamp・[section] の**原則**は cli-app-dev
- **状態を持つ app**: 人が編集する TOML を、`pelletier/go-toml/v2` で非公開の `raw` struct（すべて optional・**pointer の scalar**）に decode → 別の、export した effective な `Config` に写す。decode 用の struct を露出しない＝検証が半端な値が漏れない。未知の最上位のキーは無視する＝前方互換がただで手に入る。
- **拒否せずに clamp する**: 未知のキーは無視し、範囲外は既定値に倒して warning を集める。致命的なエラーは、TOML の構文が壊れているときだけ（コマンドのたびに読むファイルを、typo で使えなくしない）。
- **`Load` は `(*Config, []string, error)`**: warning は error とは別の、第一級の経路。ファイルが無いのは成功（`Default()` を返す）で、error は I/O/parse の失敗だけ。
- **0/false が意味を持つ設定の項目は pointer の scalar**（`*int`/`*bool`）＝省略と明示のゼロを区別し、nil だけを既定値に clamp する。
- **既定値はすべて `DefaultX` の var＋単一の `Default()` constructor** に集める（フィールドをまたぐ不変条件を保つ。手で組み立てるのは禁止）。regexp や所属を判定する集合は、末尾の `compile()` で 1 回だけ導き、アクセサ越しに露出する。
- **設定のパスは手で解決する**: `XDG_CONFIG_HOME`（絶対パスのときだけ）→`~/.config`。**`os.UserConfigDir` は使わない**（darwin では `~/Library/Application Support` を返し、~/.config の契約を破る）。パスは cwd を知る app の層で解決し、loader は純粋に保つ。書き込むのは `config init` だけ（`Lstat` で存在を判定する＝壊れた symlink も上書きしない）。
- **状態を持たない filter（cifail/pare）は、設定ファイルを持たない**: 正本は `Default()` の struct で、flag の既定値をそこから与える＝`--help` が本当の既定値を出す。TOML は手間が増えるだけなので、入れない。

## 出力と serialization（Go の実装）※ stream の意味は cli-app-dev
- **stdout=中身 / stderr=診断 を、`out`/`errOut` の package 変数という 1 つの集約点で、構造的に強制する**。素の `fmt.Print*` はゼロ・logging の lib（`log`/`slog`/logrus/zap）もゼロ＝下流の `| jq`/`| grep` を汚さない。
- **JSON は 1 つの helper で決定的に出す**: `SetEscapeHTML(false)`・pretty=2 スペース / ndjson=インデントなし・末尾の改行を削る。`<>&` を含む CI のログや diff を読める形に保ち、ディスク上の encoding と byte 単位で一致させる。domain の型に、ほかの場所で生の `json.Marshal` を呼ばない（golden の round-trip のテストで守る）。
- **nil の slice は `[]` に正規化**してから出す（`null` でなく）＝agent が無条件に index できる。CLI = 安定した、機械向けの API。
- **error の envelope も、JSON なら stderr へ**（stdout の jq を汚さない）。agent には、message の文字列ではなく、構造化した field（`code`/`candidates[]`/`details`）で分岐させる。
- **git/gh を shell で呼ぶときは**、子の stdout/stderr を別の buffer に取り（親に継承させない）、stderr は最も診断に役立つ 1 行に絞る（push なら、`To <url>` の下の `error:`/`fatal:` の行が本命）＝既定で静かに保つ。

## module / toolchain / supply chain
- **`go` directive は下限**（サポートの続いている minor。EOL の版に固定しない）＝nixpkgs が古い go を落としても、source/nix の build が壊れない（標準: go 行は最小の要求＝上限でなく下限 / MVS と整合する）。
- **build の版は、go.mod の `toolchain goX.Y.Z` 行で決める**（`go-template` の形）: `go` 行は下限の minor のまま残し、stdlib の修正は `toolchain` の patch を上げて載せる。`toolchain` 行の無い repo は、別の形（下限だけ＋`go-version: stable`、または patch の版まで上げた下限）で動いている＝go.mod と `build.yml` を読み、その repo の形を保つ。
- **CI は `go-version-file: go.mod` を唯一の出所にする**。⚠️ go.mod に `toolchain` 行があるときは、job レベルの `env: GOTOOLCHAIN: local` を**置かない**（自前の観測: setup-go は go-version-file を先に解決し、`local` を見ると toolchain 行を飛ばして、素の下限を入れる）。`check.sh` と `build.sh` でも付けない（付けると、toolchain 行ではなく PATH の go で build する）。toolchain 行の無い repo では、`GOTOOLCHAIN=local` で実行中の download を止め、実行を決定的にする。
- **直接の依存は最小にし、選んで入れる**: subcommand のある末端の CLI は cobra 1 本＋十数行の go.sum、command が 1 つの CLI は依存 0 から始める。重いもの（TUI など）は、機能が求めるときだけ足す。commit の前に `go mod tidy` をかけ、go.mod/go.sum を commit する（標準）。
- **govulncheck を CI で回す**: ソース（`./...`）に加え、出荷する binary を `-mode binary` でも scan する（到達できる stdlib の脆弱性を、成果物で捕まえる＝`toolchain` の patch を上げる動機）。reflect 経由の経路は source mode では見えず、binary mode は到達しない誤検知を出す。その点を理解して仕分ける。

## テスト
- **stdlib の `testing` だけで、testify は使わない**: `t.Fatalf`/`t.Errorf` に got/want を載せて、手で assert する＝テストの依存がゼロなので、module graph が小さく、govulncheck がきれいで、赤の出力がそれだけで分かる（Google も assert の lib を勧めない。community では意見が分かれる＝末尾の「意図的に外す点」）。
- `t.Fatalf`=続けられない（nil の結果 / setup の失敗）、`t.Errorf`=同じテストで、不変条件を続けて見たいとき。message には必ず、`%q`/`%+v` で問題の値を引用する。
- **table は、本当にパラメータだけが違うときだけ** `t.Run(c.name,…)`。case ごとに専用の setup が要るなら、素の順番に並べた Test にする（table を強制しない）。
- 繰り返す setup は、`t.Helper()` 付きの小さな helper にする（`newStore`/`gitOrSkip`/`run`。1 行目で `t.Helper()`＝失敗の行が呼び手を指す）。fs は `t.TempDir()`、env は `t.Setenv`。**本物のユーザー設定を読む package は、`TestMain` で `XDG_CONFIG_HOME` を空の一時ディレクトリに向けてから `m.Run()`**（実機の設定で、結果が揺れないようにする）。
- **ctx が要るテストは `t.Context()`**（自前の `context.WithCancel`＋`defer cancel()` を書かない）。⚠️ **`t.Cleanup` に登録した関数の中では使わない** — Cleanup の実行の直前に cancel されるので、そこで得た ctx は必ず死んでいる。teardown の側で ctx が要るなら、`context.WithTimeout(context.Background(), …)` を別に作る。
- **golden のテストは `testdata/*.golden.json` に byte 単位で一致させ**、`var update = flag.Bool("update",…)` で作り直す（`go test ./pkg -update`）。golden と対で、決定性のテスト（marshal→parse→re-marshal が byte 単位で一致）を置く。fixture は、順不同 / CJK / nil と値ありの対比で、わざと意地悪にする。
- **純粋な core は `FuzzXxx` で**、不変条件（決して panic しない・予算を厳守・出力は入力の文字どおりの部分集合・件数は負にならない）を検証する。`f.Add` で代表的な corpus を与え、fuzz で作る int は、本番で到達しうる範囲に clamp する。CI では、上限付きの `-fuzztime`（15–30s）を Ubuntu だけで回す。
- **benchmark の主ループは `for b.Loop()`**（`for range b.N` ではない。1.24+ ＝全 repo の下限で使える）＝setup/teardown が計測の区間の外に出て（最初の呼び出しで timer を reset し、false で止める）、`b.ResetTimer()` が要らなくなる。⚠️ **最適化を防ぐ手段としては過信しない**: 効くのは、「引数・戻り値・ループの中で代入した変数を `runtime.KeepAlive` で生かす」ところまで。定数の畳み込みや、ループ不変式の外への移動は防がない（実測: `for b.Loop(){ poly(1.0001) }` は FP 命令 0 本まで畳まれ、空のループと同じになった）。入力を反復ごとに変えるのは、今までどおり benchmark の側の責任。keep-alive は、波括弧の中の文にだけ効く。条件式は、厳密に `b.Loop()` と書く（別名で受けると失われる）。
- 常に **`-race`** を付ける（coverage を見るときは `-covermode=atomic`＋`go tool cover -func | tail -1` を要約に出す。数値の閾値の関門は張らず、参考の情報に留める）。
- **テストの出力を読むときは `<runner> 2>&1 | pare --profile test`**（`go test`/`swift test` の失敗した assertion のブロックを予算の中で丸ごと残し、成功は畳む＝再実行を減らす。正典は CLAUDE.md の「ツール」節の pare の項目 — ここは、使う場所に置いた案内）。
- **mock より本物の依存**: git は `os/exec` で本物を使い、`gitOrSkip`（無ければ `t.Skip`）＋固定した committer の identity を付ける。GitHub API は、`httptest.Server` を client の struct の base/http の field に注入する。bubbletea は teatest で、本物を headless で動かし、frame と store の副作用の両方を assert する。exit code は文字列ではなく `*core.Error`（型付きの struct）で見る（`assertExitCode`＝`errors.As`／1.26+ は `errors.AsType`。`errors.Is` で見る sentinel とは別物）。

## build / release / 配布 ※ 運用の面は github-practices
- **release は、glyph が保つ draft の公開**: 前の release の後に版を上げる commit があれば、`main` への push のたびに、glyph が次の版の draft をその commit に合わせる。続けて `.github` の `actions/go-release` が、archive・`checksums.txt`・Homebrew の cask をその draft に付ける。公開すると tag が付き、`update-tap.yml` が cask を tap に届ける。tag を手で push しない。正本は `.github` の [docs/go-release.md](https://github.com/akira-toriyama/.github/blob/main/docs/go-release.md)＝caller の書き方・repo が持つもの・公開の手順・失敗したときの直し方はそこにあり、ここに写さない。
- **GoReleaser の設定と版は、`actions/go-release` の中に 1 か所**: build の flag、OS と arch の組、cask の quarantine の解除もそこにある。repo に `.goreleaser.yaml` を置かない。すでに `.goreleaser.yaml` のある repo は、自前の release の形で動いている＝その repo の release の workflow を読んで従う。
- **semver も notes も、subject の sigil で決まる**（gitmoji は読み手向けで、版を決めない。文法の正本は repo 自身の `glyph.toml`、その上に立つ規約は .github の CONTRIBUTING.md、機械の検査は `glyph lint`。対応表をここに写さない）。notes は glyph が draft に書くので、CHANGELOG.md を commit しない。
- **`go-template` から作った CLI の入れ方は 3 つ**: Homebrew（tap の cask）、`go install <module>/cmd/<name>@latest`、`nix run github:owner/repo`（自己完結した `flake.nix`）。後の 2 つは source から build する。
- **`scripts/check.sh` で、CI の Go の検査を手元でも走らせる**（`go mod tidy -diff` と `go mod verify` / build / vet / race test / lint / vulncheck / smoke）＝push の前に、Claude が headless で確かめられる。ここで緑でも、CI が緑とは限らない（go-bite ともう一方の OS は CI だけで走る）。CI との違いは、`check.sh` の冒頭に書く（見本は `go-template`）。⚠️ `set -e` の下の drift の検査は、素の `diff` にする（`diff && echo` は、`&&` の左辺が errexit の対象外になり、drift を握りつぶす）。

## style と lint の設定
- **golangci-lint v2 で必ず動かす linter は、CI が決める**: 正本は [`go-ci.yml`](https://github.com/akira-toriyama/.github/blob/main/.github/workflows/go-ci.yml) の `LINT_FLOOR`（一覧をここに写さない）。CI は、それを repo の `.golangci.yml` の組に足して走らせ、`linters.disable` で外した repo を落とす。`go-template` の `check.sh` は足さないので、手元でも同じ組で走るように、`.golangci.yml` の `enable` にも書いてある。
- **linter は外さず、`linters.settings` と `exclusions` で範囲を絞る**（見本は `go-template` の `.golangci.yml`）: errcheck から `fmt.Fprint*` を外す（stdout/stderr への書き込みは best-effort で、broken pipe には打つ手が無い）。gosec は G204（exec の injection）と G304（汚染されたパス）に絞り、問題の無い箇所には理由を付けた `#nosec` を書く。revive の unused-parameter を切る（cobra の `RunE` は `(cmd,args)` の固定の signature）。`_test.go` は errcheck と gosec の対象外にする。
- gofmt/goimports をすべてのファイルにかける。命名は MixedCaps・頭字語をそろえる（`URL`/`ID`/`HTTP`・`ServeHTTP`）・getter に `Get` を付けない・error の文字列は小文字で句点なし＝lint が強制するので、手で議論しない（Go Code Review Comments）。
- **fleet が管理するファイルを、repo ごとに編集しない**（fleet-sync が上書きする）。正本（同期元）は `akira-toriyama/.github` の `fleet/` にある。**対象の正本は `.github/.github/workflows/fleet-sync.yml` の `MANIFEST=` 行** — ここに一覧を写さない。増減は、MANIFEST を読んで確かめる（写した「7 destination」の列挙が、実際の 8 とずれて古くなった実績がある。2026-08-19）。

## 開発の前提 → global CLAUDE.md の「開発の方針」を見る
書き手・読み手・保守者は Claude Code（コメントの規律と、contributor 向けの整備をしないことを含む）。正本は global の「これらの repo は Claude Code が書き、読み、保守する」の項目＝ここに複製しない。

## 自前の流儀が主流の Go から意図的に外す点（知らずに「直さない」）
- **port は core の側で宣言する**（consumer の側ではない）＝状態を持つ app＋差し替えられる fs/mem の adapter という、hexagonal の選択。lib なら、標準（consumer の側で定義）が正しい。
- **error は発生源ですぐに分類する**（`%w` で wrap して後に任せるのではない）＝exit code が製品の契約だから。「error から exit code への変換は Execute の境界で」という点は、標準とも整合する。
- **`t.Parallel()` を使わない**＝cobra の package レベルの flag / `TestMain` での env の固定など、process 全体の状態を共有しているうえ、suite も速い（標準の前提『共有する可変の状態が無い』を満たさない＝見落としではなく、意図）。
- **go-cmp を入れない**＝serialization の不変条件には、golden の byte 単位の一致の方が強い契約で、テストの依存をゼロにする方針もある。serialization でない struct の比較が読めなくなったら、そのとき初めて `cmp.Diff` を検討する。

## 先回りで塞ぐ穴（標準にはあって、自前では薄いもの）
- **`context.Context` の伝播＋`signal.NotifyContext`**: 長く止まる処理（cifail の `wait` は分単位）や git/gh の `os/exec` には、ctx を第一引数で通す。`Execute` で `signal.NotifyContext(ctx, SIGINT, SIGTERM)` から root の ctx を導き、`exec.CommandContext` を使う＝1 度目の Ctrl-C で穏やかに取り消し、2 度目で強制終了（見本は cifail と glyph の `internal/cli/root.go`）。ctx が取り消されたら、すぐに `stop()` を呼ぶ（呼ぶまで、2 度目の Ctrl-C は効かない）。**新しい blocking / subprocess の経路では、先回りして採る**（純粋な filter＝pare には要らない）。
- 検討するもの: Go 1.24 の `tool` directive で、lint・vulncheck の版を再現できるようにする（依存を最小にする方針と比べて決める）。
- 既定では入れないもの: 並行化（入れないことが、Rule of Silence と決定的な出力に合う）。待ち時間が支配的だと測ったときだけ入れる。**入れるときは、stdlib の `wg.Go(func(){…})` が先**（`sync.WaitGroup.Go`。1.25 で追加された＝Go の repo はすべて下限が 1.25 以上なので使える。`Add(1)`/`defer Done()` の書き忘れが無くなり、依存も増えない）。`errgroup` は、**ctx と連動した早期の取り消しか、`SetLimit` による同時数の制限が実際に要るときだけ**（上限の無い goroutine は禁止）。
