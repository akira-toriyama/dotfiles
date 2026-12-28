# mask.awk — prints a Bash command with the text in it made unmatchable, for the
# PreToolUse guards that look for a call in the command:
#
#   printf '%s\n' "$cmd" | LC_ALL=C awk -f mask.awk
#
# A guard matches a call by its position: the start of a line, or after a shell
# operator. Prose holds both. So inside data, each blank and each of | ; & ( ) < >
# becomes \001, and neither `gh pr` nor an operator before it can match there.
# Data is a quoted string, a comment and a heredoc body. A `$(…)` in double
# quotes, or in a heredoc whose delimiter is not quoted, stays code. One pass
# reads them all, because each can hold the characters that open another one.
#
# In a command that hands text to a shell, that text is code too, and nothing is
# masked: the string of `sh -c` or `eval`, and a heredoc for `sh`.
#
# With -v join=1, what the shell reads as one line is printed as one: a line that
# ends in a backslash goes on in the next one, and a line break inside quotes
# becomes \001.
#
# Known misreadings:
#   - a backtick is not followed: what it runs inside double quotes or a heredoc
#     is masked.
#   - the `)` of a case pattern inside `$(…)` is read as the end of the
#     substitution.
#   - a backslash at the end of the line that holds `<<EOF`, a second heredoc on
#     that line, and `${x/ #/}`.
#
# Read by claude-pr-state-guard, claude-shared-body-guard, claude-private-name-guard
# and claude-off-limits-guard. Without this file awk prints nothing, and they allow
# the call.
#
# `st` is a stack of states, and its last letter is the current one: U code,
# S '…', A $'…', D "…", H a heredoc body, Q a heredoc body behind a quoted
# delimiter.

function top() { return substr(st, length(st)) }
function pop() { st = substr(st, 1, length(st) - 1) }
function put(t) { if (top() != "U") gsub(/[ \t|;&()<>]/, "\001", t); out = out t }
function ends(t) { if (tabs) sub(/^\t+/, "", t); return t == delim }
# Reads the delimiter of a heredoc from w, the text after `<<`. A delimiter that
# never comes means that this is no heredoc: a shift in $((…)), for example.
function announce(w,    k) {
  if (delim != "" || !match(w, /^-?[ \t]*[^ \t;&|()<>]+/)) return
  delim = substr(w, 1, RLENGTH)
  tabs = sub(/^-/, "", delim)
  sub(/^[ \t]+/, "", delim)
  body = gsub(/[\047"\\]/, "", delim) ? "Q" : "H"
  for (k = n + 1; k <= NR; k++) if (ends(line[k])) return
  delim = ""
}

BEGIN {
  sh = "(bash|dash|zsh|sh)"
  to_shell = "(^|[^A-Za-z0-9_.-])(" sh "([ \t]([^|;&]*[ \t])?-[a-z]*c[ \t]|([ \t][^|;&]*)?<<)|eval[ \t])|[|][ \t]*" sh "([ \t]|$)"
}

{ line[NR] = $0 }
$0 ~ to_shell { raw = 1 }

END {
  st = "U"
  for (n = 1; n <= NR; n++) {
    s = line[n]
    if (raw) {
      if (join && sub(/\\$/, "", s)) printf "%s ", s
      else print s
      continue
    }
    if (top() ~ /[HQ]/ && ends(s)) { pop(); delim = ""; print s; continue }
    out = ""
    eol = "\n"
    for (i = 1; i <= length(s); i++) {
      c = substr(s, i, 1)
      q = top()
      before = i > 1 ? substr(s, i - 1, 1) : " "
      if (q == "Q") { put(s); break }
      if (c == "\\" && q != "S") {
        if (join && i == length(s) && q ~ /[UD]/) eol = " "
        else put(substr(s, i, 2))
        i++
        continue
      }
      if (c == "$" && substr(s, i + 1, 1) == "(" && q ~ /[UDH]/) { out = out "$("; i++; st = st "U"; continue }
      if (q == "U" && c == "#" && before ~ /[ \t;&|(]/) { st = st "C"; put(substr(s, i)); pop(); break }
      if (q == "U" && before != "<" && substr(s, i, 2) == "<<") announce(substr(s, i + 2))
      put(c)
      if (c == "\047" && q ~ /[SA]/ || c == "\"" && q == "D" || c == ")" && q == "U" && length(st) > 1) pop()
      else if (q == "U" && c == "\047") st = st (before == "$" ? "A" : "S")
      else if (q == "U" && c == "\"") st = st "D"
      else if (q == "U" && c == "(") st = st "U"
    }
    if (join && top() ~ /[SAD]/) eol = "\001"
    printf "%s%s", out, eol
    if (delim != "" && top() == "U" && st !~ /[HQ]/) st = st body
  }
}
