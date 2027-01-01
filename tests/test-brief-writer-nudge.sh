#!/bin/bash
# Offline assertions for brief-writer-nudge.sh (synthetic stdin JSON and a fake HOME, no claude needed).
# usage: bash tests/test-brief-writer-nudge.sh [path/to/brief-writer-nudge.sh]
# default: ../global/claude/hooks/brief-writer-nudge.sh relative to this file. Needs bash and jq.
set -u
HOOK=${1:-$(dirname "$0")/../global/claude/hooks/brief-writer-nudge.sh}
fail=0
check(){ # name condition-exit-status(0=ok)
  if [ "$2" = 0 ]; then echo "PASS  $1"; else echo "FAIL  $1"; fail=$((fail+1)); fi
}
tmp=$(mktemp -d "${TMPDIR:-/tmp}/brief-writer-nudge.XXXXXX") || exit 1
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/home/.claude/sessions"
session(){ jq -n --arg i "$1" --arg n "$2" '{sessionId:$i,name:$n}' > "$tmp/home/.claude/sessions/$1.json"; }
session inv main-ag-0101-1; session inv2 'main-ag-0101-1(2)'; session sub sub-ag-12
CU=mcp__claude_ai_ClickUp__clickup_get_task
run(){ # session tool [command] [agent_id]
  jq -n --arg s "$1" --arg t "$2" --arg c "${3:-}" --arg a "${4:-}" \
    '{hook_event_name:"PreToolUse",session_id:$s,tool_name:$t,tool_input:(if $c=="" then {task_id:"x"} else {command:$c} end)} + (if $a=="" then {} else {agent_id:$a} end)' \
    | HOME="$tmp/home" CLAUDE_BRIEF_NUDGE_STATE="$tmp/state" bash "$HOOK"
}
reset(){ rm -rf "$tmp/state"; }
nudged(){ printf '%s' "$1" | jq -e '.hookSpecificOutput|.hookEventName=="PreToolUse" and (.additionalContext|test("brief-writer")) and (has("permissionDecision")|not)' >/dev/null 2>&1; }
silent(){ # name rc out
  [ "$2" = 0 ] && [ -z "$3" ]; check "$1: silent" "$?"; }

# (a) inventory session reading a ticket: one reminder that names the session and does not block
out=$(run inv "$CU"); rc=$?
check "ClickUp get_task: exit 0" "$rc"
nudged "$out"; check "ClickUp get_task: reminder" "$?"
printf '%s' "$out" | grep -q '盤點 session（main-ag-0101-1）'; check "reminder names the session only" "$?"
printf '%s' "$out" | grep -q 'model: sonnet，不帶 effort'; check "reminder says which model" "$?"
printf '%s' "$out" | grep -q '只是盤點狀態'; check "reminder leaves triage reads alone" "$?"
reset; nudged "$(run inv2 "$CU")"; check "takeover suffix in the name: reminder" "$?"
for c in 'gh issue view 12 -R acme/widgets' $'cd /x\ngh issue view 12 --json body | jq .' 'gh  issue  view 3'; do
  reset; nudged "$(run inv Bash "$c")"; check "Bash reads an issue [${c//$'\n'/ }]: reminder" "$?"
done

# (b) cooldown: silent until it expires, per session
reset; run inv "$CU" >/dev/null
out=$(run inv "$CU"); silent "second read inside the cooldown" "$?" "$out"
nudged "$(run inv2 "$CU")"; check "another session has its own cooldown" "$?"
touch -t "$(date -v-19M +%Y%m%d%H%M.%S 2>/dev/null || date -d '19 minutes ago' +%Y%m%d%H%M.%S)" "$tmp/state/inv"
out=$(run inv "$CU"); silent "19 minutes later" "$?" "$out"
touch -t "$(date -v-22M +%Y%m%d%H%M.%S 2>/dev/null || date -d '22 minutes ago' +%Y%m%d%H%M.%S)" "$tmp/state/inv"
nudged "$(run inv "$CU")"; check "22 minutes later: reminder again" "$?"
out=$(run inv "$CU"); silent "cooldown restarts after the second reminder" "$?" "$out"

# (c) parallel reads in one message: exactly one reminder
reset; for i in 1 2 3 4 5 6; do run inv "$CU" > "$tmp/p$i" & done; wait
n=$(cat "$tmp"/p? | grep -c additionalContext)
check "six parallel reads: one reminder" "$((n-1))"

# (d) everything else is silent and leaves no state behind
reset
out=$(run sub "$CU"); silent "issue session" "$?" "$out"
out=$(run nobody "$CU"); silent "session without a name" "$?" "$out"
out=$(run inv "$CU" '' agent1); silent "subagent" "$?" "$out"
out=$(run ../x "$CU"); silent "session id with a path" "$?" "$out"
for t in "${CU}_comments" mcp__claude_ai_ClickUp__clickup_search "x$CU" Read Agent; do
  out=$(run inv "$t"); silent "other tool $t" "$?" "$out"
done
for c in 'gh issue list' 'gh pr view 12' 'gh issue viewer' 'git status'; do
  out=$(run inv Bash "$c"); silent "Bash [$c]" "$?" "$out"
done
ls -d "$tmp/state" >/dev/null 2>&1 && r=1 || r=0; check "silent cases do not start a cooldown" "$r"

# (e) CRLF from a native Windows jq is stripped
mkdir "$tmp/bin"; real_jq=$(command -v jq)
printf '#!/bin/bash\n"%s" "$@" | sed "s/$/\\r/"\nexit "${PIPESTATUS[0]}"\n' "$real_jq" > "$tmp/bin/jq"; chmod +x "$tmp/bin/jq"
reset; out=$(printf '{"session_id":"inv","tool_name":"Bash","tool_input":{"command":"gh issue view 1"}}' | HOME="$tmp/home" CLAUDE_BRIEF_NUDGE_STATE="$tmp/state" PATH="$tmp/bin:$PATH" bash "$HOOK" | tr -d '\r')
nudged "$out"; check "CRLF jq output: still reminds" "$?"

# (f) stdin is not JSON: exit 1 (hook did not run), no stdout
out=$(printf 'garbage' | bash "$HOOK" 2>/dev/null); rc=$?
[ "$rc" = 1 ]; check "non-JSON stdin: exit 1" "$?"
[ -z "$out" ]; check "non-JSON stdin: no stdout" "$?"

echo "failures=$fail"; [ "$fail" = 0 ]
