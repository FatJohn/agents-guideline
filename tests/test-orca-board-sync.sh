#!/bin/bash
# Offline assertions for orca-board-sync.sh (synthetic stdin JSON and a fake `orca` on PATH; no Orca or claude needed).
# usage: bash tests/test-orca-board-sync.sh [path/to/orca-board-sync.sh]
# default: ../global/claude/hooks/orca-board-sync.sh relative to this file. Needs bash, git and jq.
set -u
HOOK=${1:-$(dirname "$0")/../global/claude/hooks/orca-board-sync.sh}
HOOK=$(cd "$(dirname "$HOOK")" && pwd)/$(basename "$HOOK")
fail=0
check(){ # name condition-exit-status(0=ok)
  if [ "$2" = 0 ]; then echo "PASS  $1"; else echo "FAIL  $1"; fail=$((fail+1)); fi
}
tmp=$(mktemp -d "${TMPDIR:-/tmp}/orca-board-sync.XXXXXX") || exit 1
trap 'rm -rf "$tmp"' EXIT
export ORCA_BOARD_SYNC_STATE="$tmp/state"
LOG="$tmp/orca.log"
mkdir -p "$tmp/bin" "$tmp/nobin"
cat > "$tmp/bin/orca" <<EOF
#!/bin/bash
printf '%s\n' "\$*" >> "$LOG"
[ -z "\${FAKE_ORCA_FAIL:-}" ] || { echo '{"ok":false}'; echo boom >&2; exit 1; }
echo '{"ok":true}'
EOF
chmod +x "$tmp/bin/orca"
for t in jq git bash sed head tr cat cksum mkdir rm printf dirname; do
  p=$(command -v "$t") && ln -sf "$p" "$tmp/nobin/$t"
done
PATH="$tmp/bin:$PATH"

wt="$tmp/wt"; mkdir -p "$wt/.worktrees" "$wt/sub"; git -C "$wt" init -q
wt=$(git -C "$wt" rev-parse --show-toplevel)
R="$wt/.worktrees/result.md"
write_status(){ printf 'Issue: #1\nStatus: %s\nWorktree: %s\n' "$1" "$wt" > "$R"; }
hook(){ # tool file-or-cwd -> runs hook, sets out/rc
  local json
  case "$1" in
    Bash) json=$(jq -n --arg c "$2" '{hook_event_name:"PostToolUse",tool_name:"Bash",cwd:$c,tool_input:{command:"x"}}') ;;
    *) json=$(jq -n --arg t "$1" --arg f "$2" '{hook_event_name:"PostToolUse",tool_name:$t,cwd:"/",tool_input:{file_path:$f}}') ;;
  esac
  out=$(printf '%s' "$json" | bash "$HOOK" 2>&1); rc=$?
}
calls(){ [ -f "$LOG" ] && wc -l < "$LOG" | tr -d ' ' || echo 0; }
last(){ tail -n 1 "$LOG" 2>/dev/null; }
quiet(){ [ "$rc" = 0 ] && [ -z "$out" ]; }

# (a) mapping table, via the Write tool
for pair in "working|in-progress" "awaiting verification|in-progress" "blocked|in-review --unread" \
            "ready for authorization|in-review --unread" "unknown|in-review --unread" "done|completed" "merged|completed"; do
  s=${pair%%|*}; want=${pair#*|}
  write_status "$s"; n=$(calls); hook Write "$R"
  quiet; check "Write '$s': exit 0, no output" "$?"
  [ "$(calls)" = $((n+1)) ] && [ "$(last)" = "worktree set --worktree path:$wt --workspace-status $want --json" ]
  check "Write '$s': orca set $want" "$?"
done

# (b) same Status again: no second orca call
n=$(calls); hook Edit "$R"; [ "$(calls)" = "$n" ]; check "unchanged Status: no orca call" "$?"

# (c) Edit tool and Bash redirect also sync
write_status working; n=$(calls); hook Edit "$R"
[ "$(calls)" = $((n+1)) ] && [ "$(last)" = "worktree set --worktree path:$wt --workspace-status in-progress --json" ]; check "Edit: synced" "$?"
write_status blocked; n=$(calls); hook Bash "$wt/sub"
[ "$(calls)" = $((n+1)) ] && [ "$(last)" = "worktree set --worktree path:$wt --workspace-status in-review --unread --json" ]; check "Bash from a subdirectory: synced" "$?"
quiet; check "Bash: exit 0, no output" "$?"

# (d) Status outside the table: no orca call, no output
for s in finished in-review "ready for authorization（等 merge）" ""; do
  write_status "$s"; n=$(calls); hook Write "$R"
  quiet && [ "$(calls)" = "$n" ]; check "Status '$s': untouched, silent" "$?"
done

# (e) CRLF, trailing spaces and capitals still map
printf 'Issue: #1\r\nStatus: Merged  \r\n' > "$R"; n=$(calls); hook Write "$R"
[ "$(last)" = "worktree set --worktree path:$wt --workspace-status completed --json" ] && [ "$(calls)" = $((n+1)) ]; check "CRLF/trailing space/capital: synced" "$?"

# (f) other files and other tools: no orca call
write_status working; n=$(calls)
hook Write "$wt/notes.md"; quiet && [ "$(calls)" = "$n" ]; check "Write other file: silent, no call" "$?"
hook Read "$R"; quiet && [ "$(calls)" = "$n" ]; check "Read tool: silent, no call" "$?"
hook Bash "$tmp"; quiet && [ "$(calls)" = "$n" ]; check "Bash outside a git repo: silent, no call" "$?"

# (g) result.md removed then rewritten with the previous value: syncs again
write_status merged; hook Write "$R"; rm -f "$R"; hook Bash "$wt"
write_status merged; n=$(calls); hook Bash "$wt"
[ "$(calls)" = $((n+1)) ]; check "result.md recreated: synced again" "$?"

# (h) orca fails (not an Orca worktree): silent, and not retried on every tool call
write_status working; n=$(calls)
out=$(jq -n --arg f "$R" '{tool_name:"Write",tool_input:{file_path:$f}}' | FAKE_ORCA_FAIL=1 bash "$HOOK" 2>&1); rc=$?
quiet && [ "$(calls)" = $((n+1)) ]; check "orca fails: exit 0, no output" "$?"
out=$(jq -n --arg c "$wt" '{tool_name:"Bash",cwd:$c}' | FAKE_ORCA_FAIL=1 bash "$HOOK" 2>&1); rc=$?
quiet && [ "$(calls)" = $((n+1)) ]; check "orca fails: no retry until Status changes" "$?"

# (i) no orca / no jq on PATH: silent exit 0
write_status blocked; n=$(calls)
out=$(jq -n --arg f "$R" '{tool_name:"Write",tool_input:{file_path:$f}}' | PATH="$tmp/nobin" bash "$HOOK" 2>&1); rc=$?
quiet && [ "$(calls)" = "$n" ]; check "orca not installed: silent" "$?"
rm -f "$tmp/nobin/jq"; ln -sf "$tmp/bin/orca" "$tmp/nobin/orca"
out=$(printf '{"tool_name":"Write","tool_input":{"file_path":"%s"}}' "$R" | PATH="$tmp/nobin" bash "$HOOK" 2>&1); rc=$?
quiet && [ "$(calls)" = "$n" ]; check "jq not installed: silent" "$?"

# (j) stdin is not JSON: silent exit 0
out=$(printf 'garbage' | bash "$HOOK" 2>&1); rc=$?
quiet; check "non-JSON stdin: silent exit 0" "$?"

# (k) result.json (issue #127): Status read with jq; both files present -> unknown; broken JSON -> untouched
J="$wt/.worktrees/result.json"
rm -f "$R"
for pair in "done|completed" "working|in-progress" "blocked|in-review --unread"; do
  s=${pair%%|*}; want=${pair#*|}
  jq -n --arg s "$s" --arg w "$wt" '{Issue:"#1",Status:$s,Worktree:$w,Notes:"Status: merged\n多行（全形）"}' > "$J"
  n=$(calls); hook Write "$J"
  quiet && [ "$(calls)" = $((n+1)) ] && [ "$(last)" = "worktree set --worktree path:$wt --workspace-status $want --json" ]
  check "result.json Write '$s': orca set $want" "$?"
done
jq -n '{Status:"working"}' > "$J"; n=$(calls); hook Bash "$wt/sub"
[ "$(calls)" = $((n+1)) ] && [ "$(last)" = "worktree set --worktree path:$wt --workspace-status in-progress --json" ]; check "result.json via Bash: synced" "$?"
write_status done; n=$(calls); hook Write "$R"
quiet && [ "$(calls)" = $((n+1)) ] && [ "$(last)" = "worktree set --worktree path:$wt --workspace-status in-review --unread --json" ]
check "result.json and result.md both present: unknown -> in-review" "$?"
rm -f "$R"
for bad in '{"Status": "working"' '["working"]' '{"Status": 1}' '{"Status": ["done"]}' '{"Status": "Done"}' '{"Status": "done\nx"}'; do
  printf '%s' "$bad" > "$J"; n=$(calls); hook Write "$J"
  quiet && [ "$(calls)" = "$n" ]; check "result.json '$bad': untouched, silent" "$?"
done
rm -f "$J"

echo "failures=$fail"; [ "$fail" = 0 ]
