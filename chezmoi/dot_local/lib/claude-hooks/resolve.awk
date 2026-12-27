# resolve.awk — prints a Bash command with the variables that the command itself
# sets replaced by their values, for the PreToolUse guards that look at paths:
#
#   … | LC_ALL=C awk -v join=1 -f mask.awk | LC_ALL=C awk -f resolve.awk
#
# From left to right, so a variable counts from the place that sets it. What a
# command prints (f=$(mktemp …)) is not known, and leaves a `$`. A value that
# holds text masked by mask.awk is not kept: a line of a heredoc can read as
# `S=…$S…$S`, and each such line would double the value.
#
# Read by claude-shared-body-guard and claude-tmpdir-guard. Without this file awk
# prints nothing, and both allow the call.

function resolve(s,    out, name, word) {
  while (match(s, /[$]([A-Za-z_][A-Za-z0-9_]*|[{][A-Za-z_][A-Za-z0-9_]*[}])|(^|[ \t;&|({])[A-Za-z_][A-Za-z0-9_]*=/)) {
    out = out substr(s, 1, RSTART - 1)
    word = substr(s, RSTART, RLENGTH)
    s = substr(s, RSTART + RLENGTH)
    name = word
    gsub(/[^A-Za-z0-9_]/, "", name)
    if (word !~ /=$/) {
      out = out (name in value ? value[name] : word)
      continue
    }
    out = out word
    match(s, /^[^ \t;&|()<>]*/)
    word = substr(s, 1, RLENGTH)
    s = substr(s, RLENGTH + 1)
    word = resolve(word)
    out = out word
    gsub(/["\047]/, "", word)
    if (word ~ /\001/) delete value[name]
    else value[name] = word
  }
  return out s
}
{ print resolve($0) }
