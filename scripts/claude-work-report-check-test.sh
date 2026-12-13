#!/usr/bin/env bash
# Regression tests for the Stop hook
# chezmoi/dot_local/bin/executable_claude-work-report-check.
#
# Run locally: bash scripts/claude-work-report-check-test.sh
# CI: .github/workflows/ci.yml job `hook-scripts-test`.
#
# Contract under test: the hook emits {"decision":"block",...} when (and only
# when) a work-session close is attempted (armed by the retired template
# opener, a やり残し line, or a closed/created counts token) without the two
# verifiable elements — ①a やり残し line carrying a t-xxxx furrow id or the
# literal 「なし」 ②a `closed N / created M` line, with any budget-overrun
# reason on the counts line or the line right after it — or when a bare 「なし」
# sits beside a deferral in the prose (「1 か月後に」, "later", 「来月」) that
# names no furrow id or due. Everything else — including malformed input —
# must allow.
#
# The text under test is the one that reaches the user: when the transcript
# holds a mcp__hearthbot__post_message call in the current turn, the `text` of
# the last one replaces last_assistant_message, and a close that only
# last_assistant_message carries blocks (the last section below).
set -u

script="$(cd "$(dirname "$0")/.." && pwd)/chezmoi/dot_local/bin/executable_claude-work-report-check"
fail=0
n=0

run() { # $1=name  $2=stdin payload  $3=expected: allow|block
  local name=$1 payload=$2 expect=$3 out decision
  out=$(printf '%s' "$payload" | bash "$script")
  if [ -z "$out" ]; then
    decision=allow
  else
    decision=$(printf '%s' "$out" | jq -r '.decision // "allow"' 2>/dev/null) || decision=unparseable
  fi
  n=$((n + 1))
  if [ "$decision" = "$expect" ]; then
    printf '  ✓ %s\n' "$name"
  else
    printf '  ✗ %s — expected %s, got %s (output: %s)\n' "$name" "$expect" "$decision" "$out"
    fail=1
  fi
}

mk() { # $1=last_assistant_message → full hook payload
  jq -n --arg m "$1" '{stop_hook_active: false, last_assistant_message: $m}'
}

run "定型なしの普通の応答 → allow" \
  "$(mk '原因は Authorization ヘッダ欠落でした。修正済みです。')" allow

run "定型 + task ID 列挙 + 増減の実数 → allow" \
  "$(mk '品質担保できる範囲まで作業続けました。
やり残しは task 化済: t-ab3d, t-9kzz
closed 3 / created 1
別セッションで作業お願いします。')" allow

run "定型 + なし + 増減の実数 → allow" \
  "$(mk '品質担保できる範囲まで作業続けました。
やり残しは task 化済: なし
closed 1 / created 0
別セッションで作業お願いします。')" allow

run "opener だけで やり残し宣言行が無い → block" \
  "$(mk '品質担保できる範囲まで作業続けました。以上です。')" block

run "やり残し宣言行に ID も なし も無い → block" \
  "$(mk 'やり残しは task 化済:（あとでやります）')" block

run "なし は宣言行スコープ（他行の「問題なし」では通らない）→ block" \
  "$(mk '品質担保できる範囲まで作業続けました。
やり残しは task 化済: 未起票
テストは問題なしでした。')" block

# ---- 生成予算 (created ≤ closed − 1) ----------------------------------------
# ID が揃っていても board が増え続けるなら収束していない。実数の申告と、超過時の
# 理由を要求する（数え方そのものは hook から検証できない — id 検査と同じ割り切り）。

run "ID はあるが closed/created 行が無い → block" \
  "$(mk '品質担保できる範囲まで作業続けました。
やり残しは task 化済: t-ab3d
別セッションで作業お願いします。')" block

run "created > closed で理由なし → block" \
  "$(mk '品質担保できる範囲まで作業続けました。
やり残しは task 化済: t-ab3d, t-9kzz
closed 1 / created 2
別セッションで作業お願いします。')" block

run "created > closed でも理由が書いてあれば → allow" \
  "$(mk '品質担保できる範囲まで作業続けました。
やり残しは task 化済: t-ab3d, t-9kzz
closed 1 / created 2（理由: 今日の作業が生んだ blocker）
別セッションで作業お願いします。')" allow

# 予算は created ≤ closed − 1。等号は「予算内」ではなく超過ちょうどで、ここが
# 2026-08-19 まで素通りしていた（規範を 1 件ぶん常に見逃す off-by-one）。
run "created == closed は予算内ではない（created ≤ closed − 1）→ block" \
  "$(mk '品質担保できる範囲まで作業続けました。
やり残しは task 化済: なし
closed 2 / created 2
別セッションで作業お願いします。')" block

run "created == closed でも理由が書いてあれば → allow" \
  "$(mk 'やり残し: なし
closed 3 / created 3
理由: 今日の作業が生んだ blocker')" allow

# 0/0 だけは免除する。規範を字義どおり読むと closed 0 のとき created ≤ −1 で
# あらゆる起票が違反になるが、0/0 は board を増やしていない。
run "closed 0 / created 0 は免除 → allow" \
  "$(mk 'やり残し: なし
closed 0 / created 0')" allow

# counts は「最後の counts 形」を採る。先頭を採っていた頃は、規約の引用や repo ごとの
# 内訳が本物の宣言を覆い隠して予算 gate も board 照合も黙って通った（2026-08-19 実地）。
run "前方に counts 形の引用があっても締めの数字で判定する → block" \
  "$(mk '規約は closed 5 / created 1 の形です。
やり残し: なし
closed 1 / created 9')" block

run "前方の引用が超過でも、締めが予算内なら → allow" \
  "$(mk '規約は closed 1 / created 9 の形です。
やり残し: なし
closed 5 / created 1')" allow

# 理由行の探索も最後の counts 行に固定する。前方一致に引きずられていた頃は、正しい
# 位置に書いた理由が採用されず false BLOCK になった。
run "前方に counts 形の引用があっても、締めの直後の理由行が効く → allow" \
  "$(mk 'この検査は closed 3 / created 3 のような形を見ます。
やり残し: t-ab3d
closed 1 / created 2
理由: 今日の作業が生んだ blocker')" allow

run "全角混じり・語順どおりなら読める → allow" \
  "$(mk '品質担保できる範囲まで作業続けました。
やり残しは task 化済: t-ab3d
このセッションの増減: closed 4 / created 0
別セッションで作業お願いします。')" allow

# ---- 契約化（2026-07-28 逐語定型の退役）: 文面自由・必須 2 要素 ---------------
# arming は ①旧 opener（後方互換） ②やり残し行 ③counts トークン のいずれか。

run "自由文でも 2 要素が揃っていれば → allow" \
  "$(mk '修正を merge しました。
やり残し: なし
closed 2 / created 0')" allow

run "counts 行だけで やり残し宣言が無い（counts が arm する新経路）→ block" \
  "$(mk '作業完了です。closed 3 / created 1')" block

run "「task」語なしの やり残し行でも arm され、ID/なし が無い → block" \
  "$(mk 'やり残しがあります。次のセッションでやります。')" block

run "超過理由が counts 行の直後の行にあれば → allow" \
  "$(mk 'やり残し: t-ab3d
closed 1 / created 2
理由: 今日の作業が生んだ blocker')" allow

run "超過理由が counts 行から離れた行にしか無い → block" \
  "$(mk '失敗の理由は依存の破損でした。修正済みです。
やり残し: t-ab3d
closed 1 / created 2')" block

run "なし + due を書いても ID が無ければ → block" \
  "$(mk '判定は 1 か月後。waiting task に due 2026-10-10 を付けた。
やり残し: なし
closed 2 / created 0')" block

run "なし + 「1 か月後に」の先送り → block（furrow t-pj06）" \
  "$(mk '有用性の追跡: 1 か月後に grep で refuse 件数を見て、0 件なら guard 削除。
やり残し: なし
closed 2 / created 0')" block

run "やり残しに ID があれば先送り表現は見ない（対応付け不能）→ allow" \
  "$(mk '残りは来月まとめて見る。
やり残し: t-ab3d
closed 2 / created 1')" allow

run "なし + 英語の later → block" \
  "$(mk 'The threshold can be tuned later once numbers exist.
やり残し: なし
closed 1 / created 0')" block

run "なし + 来月 → block" \
  "$(mk '来月の release で様子を見る。
やり残し: なし
closed 1 / created 0')" block

run "なし + 「その後で確認した」（過去の 後で は先送りではない）→ allow" \
  "$(mk 'merge した。その後で main を再読して反映を確認した。
やり残し: なし
closed 1 / created 0')" allow

run "なし + 「2 日後」の全角数字 → block" \
  "$(mk '２日後に CI の結果を見る。
やり残し: なし
closed 1 / created 0')" block

run "stop_hook_active=true は違反があっても素通し → allow" \
  "$(jq -n '{stop_hook_active: true, last_assistant_message: "やり残しは task 化済:（あとで）"}')" allow

run "壊れた JSON → allow (fail-open)" 'not-json{{' allow

run "last_assistant_message 欠落 → allow (fail-open)" \
  '{"stop_hook_active": false}' allow

# ---- board 実数照合 (furrow t-64tw) ------------------------------------------
# 形式が揃った締めは、board が証言できる範囲で数字の真偽も見る。session 境界は
# transcript 先頭の timestamp、実数は `furrow stats -r '' --since <t0> --json` の
# window。furrow は PATH shim で偽装し、shape 検査と独立に照合だけを試験する。
# 並走セッションで実数が膨らむ側（closed の過少申告・created の過大申告）は
# 通り、嘘の側（closed 過大・created 過少）だけ block になることを両方向で見る。

shimdir=$(mktemp -d)
transcript=$(mktemp)
printf '{"timestamp":"2026-08-02T00:00:00Z","type":"summary"}\n' >"$transcript"

mkshim() { # $1=window JSON (or "ERR" to exit 2)  $2=`furrow show` JSON array (default [])
  if [ "$1" = ERR ]; then
    printf '#!/bin/sh\nexit 2\n' >"$shimdir/furrow"
  else
    # the $1 below is the shim's own, expanded when the shim runs
    # shellcheck disable=SC2016
    printf '#!/bin/sh\ncase "$1" in show) printf %%s '"'"'%s'"'"' ;; *) printf %%s '"'"'{"total":9,"drafts":0,"window":%s}'"'"' ;; esac\n' "${2:-[]}" "$1" >"$shimdir/furrow"
  fi
  chmod +x "$shimdir/furrow"
}

mkt() { # $1=last_assistant_message → payload carrying the transcript
  jq -n --arg m "$1" --arg t "$transcript" \
    '{stop_hook_active: false, last_assistant_message: $m, transcript_path: $t}'
}

close_msg='やり残し: なし
closed 2 / created 0'

mkshim '{"created":0,"closed":2,"created_ids":[],"closed_ids":["t-a1","t-b2"]}'
PATH="$shimdir:$PATH" run "実数一致 → allow" "$(mkt "$close_msg")" allow

mkshim '{"created":0,"closed":1,"created_ids":[],"closed_ids":["t-a1"]}'
PATH="$shimdir:$PATH" run "closed 過大申告（宣言2/実数1）→ block" "$(mkt "$close_msg")" block

# created の実数は「このセッションの transcript に ID が出てくる起票」だけを数える
# (furrow t-2r9a)。`furrow add` は採番した ID を出力するので、自分の起票は transcript
# に残り、並走セッションの起票は残らない。
t0_line='{"timestamp":"2026-08-02T00:00:00Z","type":"summary"}'
win2='{"created":2,"closed":2,"created_ids":["t-x1","t-y2"],"closed_ids":["t-a1","t-b2"]}'
mkshim "$win2"

printf '%s\n{"type":"user","toolUseResult":"added t-x1  one\\nadded t-y2  two"}\n' "$t0_line" >"$transcript"
PATH="$shimdir:$PATH" run "created 過少申告（宣言0/自分の起票2）→ block" "$(mkt "$close_msg")" block

printf '%s\n' "$t0_line" >"$transcript"
PATH="$shimdir:$PATH" run "並走セッションの起票だけ（宣言0/窓2/transcript に ID なし）→ allow" "$(mkt "$close_msg")" allow

printf '%s\n{"type":"user","toolUseResult":"added t-x1  one"}\n' "$t0_line" >"$transcript"
PATH="$shimdir:$PATH" run "自分の起票1 + 並走1（宣言1）→ allow" \
  "$(mkt 'やり残し: なし
closed 2 / created 1')" allow
PATH="$shimdir:$PATH" run "自分の起票1 + 並走1（宣言0）→ block" "$(mkt "$close_msg")" block

n=$((n + 1))
reason=$(mkt "$close_msg" | PATH="$shimdir:$PATH" bash "$script" | jq -r '.reason // ""')
case "$reason" in
*t-x1*t-y2* | *t-y2*) printf '  ✗ block の文面が並走セッションの ID を名指ししている: %s\n' "$reason" && fail=1 ;;
*"1 件"*t-x1*) printf '  ✓ block の文面は自分の起票だけを数えて名指しする\n' ;;
*) printf '  ✗ block の文面に自分の起票 1 件 (t-x1) が無い: %s\n' "$reason" && fail=1 ;;
esac

sessdir=$(mktemp -d)
printf '%s\n' "$t0_line" >"$sessdir/s.jsonl"
mkdir -p "$sessdir/s/subagents/workflows/wf_1"
printf '{"type":"user","toolUseResult":"added t-y2  two"}\n' >"$sessdir/s/subagents/workflows/wf_1/agent-a.jsonl"
PATH="$shimdir:$PATH" run "subagent の transcript にだけ ID（宣言0）→ block" \
  "$(jq -n --arg m "$close_msg" --arg t "$sessdir/s.jsonl" '{stop_hook_active: false, last_assistant_message: $m, transcript_path: $t}')" block
rm -rf "$sessdir"

printf '%s\n{"type":"user","toolUseResult":"added t-x1  one"}\n' "$t0_line" >"$transcript"
mkshim '{"created":2,"closed":2,"created_ids":["t-x1",".*"],"closed_ids":["t-a1","t-b2"]}'
PATH="$shimdir:$PATH" run "created_ids に ID の字種でない文字 → allow (fail-open)" "$(mkt "$close_msg")" allow

printf '%s\n' "$t0_line" >"$transcript"

mkshim '{"created":0,"closed":3,"created_ids":[],"closed_ids":["t-a1","t-b2","t-c3"]}'
PATH="$shimdir:$PATH" run "closed 過少申告（並走分・宣言2/実数3）→ allow" "$(mkt "$close_msg")" allow

mkshim '{"created":1,"closed":2,"created_ids":["t-x1"],"closed_ids":["t-a1","t-b2"]}'
PATH="$shimdir:$PATH" run "created 過大申告（宣言側が多い）→ allow" \
  "$(mkt 'やり残し: なし
closed 2 / created 1
理由: 今日の作業が生んだ blocker を起票')" allow

mkshim '{"created":0,"closed":2,"created_ids":[],"closed_ids":["t-a1","t-b2"]}'
PATH="$shimdir:$PATH" run "board 照合も締めの counts を見る（前方の引用は実数と突合しない）→ allow" \
  "$(mkt '規約は closed 9 / created 0 の形です。
やり残し: なし
closed 2 / created 0')" allow

# ---- 先送り行の ID は open でなければ追跡ではない (furrow t-pj06) -------------
# 実測の失敗は「閉じる task 自身の ID」を添えた先送りだった。board に聞いて
# closed なら block、open なら allow、聞けなければ fail-open。
win='{"created":0,"closed":2,"created_ids":[],"closed_ids":["t-a1","t-b2"]}'
defer_msg='有用性の追跡: 1 か月後に grep で判定する（t-vwsj に記載）。
やり残し: なし
closed 2 / created 0'

mkshim "$win" '[{"id":"t-vwsj","status":"waiting","closed":null}]'
PATH="$shimdir:$PATH" run "先送り行の ID が open → allow" "$(mkt "$defer_msg")" allow

mkshim "$win" '[{"id":"t-vwsj","status":"done","closed":"2026-09-10T12:39:15Z"}]'
PATH="$shimdir:$PATH" run "先送り行の ID が closed（閉じた task の body に書いた）→ block" "$(mkt "$defer_msg")" block

mkshim "$win" '[]'
PATH="$shimdir:$PATH" run "先送り行の ID が board に無い → block" "$(mkt "$defer_msg")" block

mkshim "$win" '[{"id":"t-vwsj","closed":"2026-09-10T12:39:15Z"},{"id":"t-k2","closed":null}]'
PATH="$shimdir:$PATH" run "複数 ID のうち 1 つでも open → allow" \
  "$(mkt '1 か月後に判定する（t-vwsj と t-k2）。
やり残し: なし
closed 2 / created 0')" allow

mkshim ERR
PATH="$shimdir:$PATH" run "board に聞けない（furrow exit 2）→ allow (fail-open)" "$(mkt "$defer_msg")" allow

mkshim ERR
PATH="$shimdir:$PATH" run "furrow が exit 2（board 圏外）→ allow (fail-open)" "$(mkt "$close_msg")" allow

mkshim '{"created":0,"closed":1,"created_ids":[],"closed_ids":["t-a1"]}'
run_no_shim_transcript=$(jq -n --arg m "$close_msg" '{stop_hook_active: false, last_assistant_message: $m, transcript_path: "/nonexistent/transcript"}')
PATH="$shimdir:$PATH" run "transcript が読めない → allow (fail-open)" "$run_no_shim_transcript" allow

printf 'no timestamps here\n' >"$transcript"
mkshim '{"created":0,"closed":1,"created_ids":[],"closed_ids":["t-a1"]}'
PATH="$shimdir:$PATH" run "transcript に timestamp が無い → allow (fail-open)" "$(mkt "$close_msg")" allow

# ---- thread: ユーザーに届く文面を検査する (projects t-ef31) --------------------
# Claude Code の project の thread では、ユーザーに届くのは
# mcp__hearthbot__post_message の text だけで、last_assistant_message（地の文）は
# 誰にも届かない。その turn に post があれば最後の 1 通を検査し、地の文は読まない。
# 締めが地の文にしか無ければ block する。turn の境目は、tool_result だけでない最後の
# user record。board 照合は shim で固定する（実数は closed 2 / created 0）。

t_prompt() { # $1=text  $2=isMeta (default false) → a record that starts a turn
  jq -cn --arg c "$1" --argjson meta "${2:-false}" \
    '{type: "user", timestamp: "2026-08-02T00:00:00Z", isMeta: $meta, message: {role: "user", content: $c}}'
}
t_post() { # $1=text  $2=tool name  $3=record type  $4=isSidechain
  jq -cn --arg t "$1" --arg n "${2:-mcp__hearthbot__post_message}" --arg ty "${3:-assistant}" --argjson side "${4:-false}" \
    '{type: $ty, isSidechain: $side, message: {role: "assistant", content: [{type: "tool_use", id: "toolu_1", name: $n, input: {text: $t}}]}}'
}
t_result() {
  jq -cn '{type: "user", message: {role: "user", content: [{type: "tool_result", tool_use_id: "toolu_1", content: "posted"}]}}'
}

plain='結果を送りました。'
no_decl='closed 2 / created 0'
wrong_counts='やり残し: なし
closed 9 / created 0'
win='{"created":0,"closed":2,"created_ids":[],"closed_ids":["t-a1","t-b2"]}'
mkshim "$win"

{
  t_prompt 'wake'
  t_post "$no_decl"
  t_result
} >"$transcript"
PATH="$shimdir:$PATH" run "post の締めに やり残し が無く、地の文に締めが無い → block" "$(mkt "$plain")" block
PATH="$shimdir:$PATH" run "地の文が空でも post の締めは検査する → block" "$(mkt '')" block
PATH="$shimdir:$PATH" run "post に違反があっても stop_hook_active=true は素通し → allow" \
  "$(jq -n --arg t "$transcript" '{stop_hook_active: true, last_assistant_message: "", transcript_path: $t}')" allow

n=$((n + 1))
reason=$(mkt "$plain" | PATH="$shimdir:$PATH" bash "$script" | jq -r '.reason // ""')
case "$reason" in
*mcp__hearthbot__post_message*) printf '  ✓ post を検査した block の文面は、同じ tool で送り直すよう伝える\n' ;;
*) printf '  ✗ post を検査した block の文面に tool の名前が無い: %s\n' "$reason" && fail=1 ;;
esac

{
  t_prompt 'wake'
  t_post "$close_msg"
  t_result
} >"$transcript"
PATH="$shimdir:$PATH" run "post の締めが 2 要素を満たし、地の文に締めが無い → allow" "$(mkt "$plain")" allow
PATH="$shimdir:$PATH" run "post の締めが正しければ、地の文の数字が board と食い違っても読まない → allow" \
  "$(mkt "$wrong_counts")" allow

{
  t_prompt 'wake'
  t_post "$wrong_counts"
  t_result
} >"$transcript"
PATH="$shimdir:$PATH" run "post の数字が board と食い違えば、地の文が正しくても → block" "$(mkt "$close_msg")" block

{
  t_prompt 'wake'
  t_post "$plain"
  t_result
} >"$transcript"
PATH="$shimdir:$PATH" run "締めが地の文にだけある（やり残し 無し）→ block" "$(mkt "$no_decl")" block
PATH="$shimdir:$PATH" run "締めが地の文にだけある（2 要素は揃っている）→ block" "$(mkt "$close_msg")" block
PATH="$shimdir:$PATH" run "post にも地の文にも締めが無い → allow" "$(mkt "$plain")" allow

n=$((n + 1))
reason=$(mkt "$close_msg" | PATH="$shimdir:$PATH" bash "$script" | jq -r '.reason // ""')
case "$reason" in
*地の文にだけ*) printf '  ✓ 地の文だけの締めの block は、届いていないことを伝える\n' ;;
*) printf '  ✗ 地の文だけの締めの block の文面が違う: %s\n' "$reason" && fail=1 ;;
esac

{
  t_prompt 'wake'
  t_post "$no_decl"
  t_result
  t_post "$close_msg"
  t_result
} >"$transcript"
PATH="$shimdir:$PATH" run "同じ turn に post が 2 通 → 最後の 1 通で判定（最後が正しい）→ allow" "$(mkt "$plain")" allow

{
  t_prompt 'wake'
  t_post "$close_msg"
  t_result
  t_post "$no_decl"
  t_result
} >"$transcript"
PATH="$shimdir:$PATH" run "同じ turn に post が 2 通 → 最後の 1 通で判定（最後が違反）→ block" "$(mkt "$plain")" block

{
  t_prompt 'wake'
  t_post "$no_decl"
  t_result
  t_prompt 'next wake'
} >"$transcript"
PATH="$shimdir:$PATH" run "前の turn の post は検査しない → allow" "$(mkt "$plain")" allow
PATH="$shimdir:$PATH" run "この turn に post が無ければ地の文を検査する（従来どおり）→ block" "$(mkt "$no_decl")" block

n=$((n + 1))
reason=$(mkt "$no_decl" | PATH="$shimdir:$PATH" bash "$script" | jq -r '.reason // ""')
case "$reason" in
*mcp__hearthbot__post_message*) printf '  ✗ 地の文を検査した block の文面に tool の名前がある: %s\n' "$reason" && fail=1 ;;
*やり残し*) printf '  ✓ 地の文を検査した block の文面は従来のまま\n' ;;
*) printf '  ✗ 地の文を検査した block の文面が空: %s\n' "$reason" && fail=1 ;;
esac

{
  t_prompt 'wake'
  t_post "$no_decl"
  t_result
  t_prompt '<system-reminder>injected</system-reminder>' true
} >"$transcript"
PATH="$shimdir:$PATH" run "post の後に isMeta の user record → そこが境目（地の文を読む側に倒れる）→ allow" "$(mkt "$plain")" allow

{
  t_prompt 'wake'
  t_post "$no_decl" mcp__slack__post_message
  t_result
} >"$transcript"
PATH="$shimdir:$PATH" run "別の MCP server の post_message は読まない → allow" "$(mkt "$plain")" allow

{
  t_prompt 'wake'
  t_post "$no_decl" mcp__hearthbot__post_message api-request-blob
  t_result
} >"$transcript"
PATH="$shimdir:$PATH" run "api-request-blob の中の写しは tool 呼び出しではない → allow" "$(mkt "$plain")" allow

{
  t_prompt 'wake'
  t_post "$no_decl" mcp__hearthbot__post_message assistant true
  t_result
} >"$transcript"
PATH="$shimdir:$PATH" run "sidechain の post は読まない → allow" "$(mkt "$plain")" allow

{
  t_prompt 'wake'
  printf '{"type":"assistant","message":{"content":[{"type":"tool_use","name":"mcp__hearthbot__post_message","input":{"text":"closed 2 / cre\n'
} >"$transcript"
PATH="$shimdir:$PATH" run "post の record が壊れている → 地の文を読む (fail-open) → allow" "$(mkt "$plain")" allow

rm -rf "$shimdir" "$transcript"

echo
if [ "$fail" -eq 0 ]; then
  echo "✅ all $n tests passed"
else
  echo "❌ failure(s) above ($n tests)"
fi
exit "$fail"
