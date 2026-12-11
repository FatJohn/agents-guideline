#!/bin/bash
# Offline assertions for memory-size-nudge.sh (synthetic stdin JSON, no claude needed).
# usage: bash tests/test-memory-size-nudge.sh [path/to/memory-size-nudge.sh]
# default: ../global/claude/hooks/memory-size-nudge.sh relative to this file. Needs bash and jq.
set -u
HOOK=${1:-$(dirname "$0")/../global/claude/hooks/memory-size-nudge.sh}
fail=0
check(){ # name condition-exit-status(0=ok)
  if [ "$2" = 0 ]; then echo "PASS  $1"; else echo "FAIL  $1"; fail=$((fail+1)); fi
}
tmp=$(mktemp -d "${TMPDIR:-/tmp}/memory-size-nudge.XXXXXX") || exit 1
trap 'rm -rf "$tmp"' EXIT
run(){ # file_path [tool_name]
  printf '{"hook_event_name":"PostToolUse","session_id":"s1","tool_name":"%s","tool_input":{"file_path":"%s"}}' "${2:-Write}" "$1" | bash "$HOOK"
}
nudge_has(){ # output pattern
  printf '%s' "$1" | jq -e --arg p "$2" '.hookSpecificOutput.hookEventName=="PostToolUse" and (.hookSpecificOutput.additionalContext|test($p)) and (.hookSpecificOutput|has("permissionDecision")|not) and (has("decision")|not)' >/dev/null 2>&1
}
mkfile(){ # path bytes-per-line line-count [no-trailing-newline]
  mkdir -p "$(dirname "$1")"
  local line; line=$(printf '%*s' "$(( $2 - 1 ))" '' | tr ' ' x)
  : > "$1"; local i
  for ((i = 1; i <= $3; i++)); do printf '%s\n' "$line" >> "$1"; done
  if [ "${4:-}" = notrail ]; then printf '%s' "$line" >> "$1"; fi
}

# (a) small index: silent exit 0
mkfile "$tmp/small/MEMORY.md" 100 10
out=$(run "$tmp/small/MEMORY.md"); rc=$?
[ "$rc" = 0 ] && [ -z "$out" ]; check "small index: silent" "$?"

# (b) bytes at threshold (20,000 = 100 lines x 200 bytes): nudges, names the size and the doc section
mkfile "$tmp/bytes/MEMORY.md" 200 100
out=$(run "$tmp/bytes/MEMORY.md"); rc=$?
check "bytes at threshold: exit 0" "$rc"
nudge_has "$out" "20000 bytes／100 行"; check "bytes at threshold: reports size" "$?"
nudge_has "$out" "memory-layers.md「auto-memory 的整理」"; check "bytes at threshold: points at the doc section" "$?"
nudge_has "$out" "誰、什麼時候"; check "bytes at threshold: points at who/when" "$?"

# (c) one byte under the byte threshold and under the line threshold: silent
mkfile "$tmp/under/MEMORY.md" 200 99
printf '%*s' 199 '' | tr ' ' y >> "$tmp/under/MEMORY.md"   # 19,999 bytes, 100 lines
out=$(run "$tmp/under/MEMORY.md"); rc=$?
[ "$rc" = 0 ] && [ -z "$out" ]; check "19,999 bytes／100 lines: silent" "$?"

# (d) lines at threshold with few bytes: nudges
mkfile "$tmp/lines/MEMORY.md" 10 160
out=$(run "$tmp/lines/MEMORY.md" Edit)
nudge_has "$out" "／160 行"; check "160 lines (Edit): nudges" "$?"

# (e) 159 newline-terminated lines plus one unterminated line counts as 160
mkfile "$tmp/notrail/MEMORY.md" 10 159 notrail
out=$(run "$tmp/notrail/MEMORY.md")
nudge_has "$out" "／160 行"; check "unterminated last line counted" "$?"

# (f) 159 lines: silent
mkfile "$tmp/l159/MEMORY.md" 10 159
out=$(run "$tmp/l159/MEMORY.md"); rc=$?
[ "$rc" = 0 ] && [ -z "$out" ]; check "159 lines: silent" "$?"

# (g) other file names (topic file, lookalikes) are silent even when large
for name in topic.md memory.md MEMORY.md.bak XMEMORY.md; do
  mkfile "$tmp/other/$name" 200 200
  out=$(run "$tmp/other/$name"); rc=$?
  [ "$rc" = 0 ] && [ -z "$out" ]; check "other file $name: silent" "$?"
done

# (h) missing file and missing file_path: silent
out=$(run "$tmp/nope/MEMORY.md"); rc=$?
[ "$rc" = 0 ] && [ -z "$out" ]; check "missing file: silent" "$?"
out=$(printf '{"tool_name":"Bash","tool_input":{"command":"ls"}}' | bash "$HOOK"); rc=$?
[ "$rc" = 0 ] && [ -z "$out" ]; check "no file_path: silent" "$?"

# (i) env overrides the thresholds
out=$(printf '{"tool_input":{"file_path":"%s"}}' "$tmp/small/MEMORY.md" | CLAUDE_MEMORY_NUDGE_BYTES=500 bash "$HOOK")
nudge_has "$out" "500 bytes"; check "CLAUDE_MEMORY_NUDGE_BYTES lowers the threshold" "$?"

out=$(printf '{"tool_input":{"file_path":"%s"}}' "$tmp/small/MEMORY.md" | CLAUDE_MEMORY_NUDGE_LINES=10 bash "$HOOK")
nudge_has "$out" "／10 行，"; check "CLAUDE_MEMORY_NUDGE_LINES lowers the threshold" "$?"

# (j) CRLF from a native Windows jq is stripped
mkdir "$tmp/bin"; real_jq=$(command -v jq)
printf '#!/bin/bash\n"%s" "$@" | sed "s/$/\\r/"\nexit "${PIPESTATUS[0]}"\n' "$real_jq" > "$tmp/bin/jq"; chmod +x "$tmp/bin/jq"
out=$(printf '{"tool_input":{"file_path":"%s"}}' "$tmp/bytes/MEMORY.md" | PATH="$tmp/bin:$PATH" bash "$HOOK" | tr -d '\r')
nudge_has "$out" "20000 bytes"; check "CRLF jq output: still nudges" "$?"

# (k) stdin is not JSON: exit 1 (hook did not run), no stdout
out=$(printf 'garbage' | bash "$HOOK" 2>/dev/null); rc=$?
[ "$rc" = 1 ]; check "non-JSON stdin: exit 1" "$?"
[ -z "$out" ]; check "non-JSON stdin: no stdout" "$?"

echo "failures=$fail"; [ "$fail" = 0 ]
