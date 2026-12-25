#!/bin/bash
# Offline assertions for controller-context.sh (route card path via CLAUDE_ROUTE_CARD, no claude needed).
# usage: bash tests/test-controller-context.sh [path/to/controller-context.sh]
# default: ../global/claude/hooks/controller-context.sh relative to this file. Needs bash and jq.
set -u
HOOK=${1:-$(dirname "$0")/../global/claude/hooks/controller-context.sh}
fail=0
check(){ # name condition-exit-status(0=ok)
  if [ "$2" = 0 ]; then echo "PASS  $1"; else echo "FAIL  $1"; fail=$((fail+1)); fi
}
tmp=$(mktemp -d "${TMPDIR:-/tmp}/controller-context.XXXXXX") || exit 1
trap 'rm -rf "$tmp"' EXIT

# (a) card exists: prefix line naming the file, then the card body, exit 0
printf 'CARD-BODY-LINE1\nCARD-BODY-LINE2\n' > "$tmp/card.md"
out=$(CLAUDE_ROUTE_CARD="$tmp/card.md" bash "$HOOK" </dev/null); rc=$?
check "card exists: exit 0" "$rc"
first=${out%%$'\n'*}
if [ "$first" = "# Contents of $tmp/card.md (controller route card; injected by SessionStart hook, not inherited by subagents)" ]; then ok=0; else ok=1; fi
check "card exists: first line is the prefix" "$ok"
case "$out" in *CARD-BODY-LINE1*CARD-BODY-LINE2*) ok=0;; *) ok=1;; esac
check "card exists: body content" "$ok"
pp=${out%%CARD-BODY-LINE1*}
case "$pp" in *"# Contents of "*) ok=0;; *) ok=1;; esac
check "card exists: prefix before body" "$ok"

# (b) card file does not exist: exit 0, no output
out=$(CLAUDE_ROUTE_CARD="$tmp/nope.md" bash "$HOOK" </dev/null); rc=$?
check "missing card: exit 0" "$rc"
if [ -z "$out" ]; then ok=0; else ok=1; fi
check "missing card: empty output" "$ok"

# (c) the path is a directory, not a file: exit 0, no output
mkdir "$tmp/dir.md"
out=$(CLAUDE_ROUTE_CARD="$tmp/dir.md" bash "$HOOK" </dev/null); rc=$?
check "path is a directory: exit 0" "$rc"
if [ -z "$out" ]; then ok=0; else ok=1; fi
check "path is a directory: empty output" "$ok"

# (d) default path: with HOME pointing at an empty dir and no override, nothing is injected
mkdir "$tmp/home"
out=$(env -u CLAUDE_ROUTE_CARD HOME="$tmp/home" bash "$HOOK" </dev/null); rc=$?
check "default path missing: exit 0" "$rc"
if [ -z "$out" ]; then ok=0; else ok=1; fi
check "default path missing: empty output" "$ok"

# (e) default path: card at $HOME/.claude/route-card.md is found without the override
mkdir -p "$tmp/home/.claude"; printf 'HOME-CARD\n' > "$tmp/home/.claude/route-card.md"
out=$(env -u CLAUDE_ROUTE_CARD HOME="$tmp/home" bash "$HOOK" </dev/null); rc=$?
check "default path present: exit 0" "$rc"
case "$out" in *"# Contents of $tmp/home/.claude/route-card.md (controller route card;"*HOME-CARD*) ok=0;; *) ok=1;; esac
check "default path present: prefix and body" "$ok"

# (f) after a compact, an inventory session gets a re-read notice behind the card; nobody else does
S="$tmp/home/.claude/sessions"; mkdir -p "$S"
printf '{"sessionId":"sid-main","name":"main-ag-1225-1(2)"}' > "$S/1.json"
printf '{"sessionId":"sid-sub","name":"sub-ag-103"}' > "$S/2.json"
plain=$(HOME="$tmp/home" CLAUDE_ROUTE_CARD="$tmp/card.md" bash "$HOOK" </dev/null)
inject(){ printf '%s' "$1" | HOME="$tmp/home" CLAUDE_ROUTE_CARD="$tmp/card.md" CLAUDE_CTX_NUDGE_STATE="$tmp/state" bash "$HOOK"; }
out=$(inject '{"source":"compact","session_id":"sid-main"}'); rc=$?
check "compact, inventory session: exit 0" "$rc"
case "$out" in "$plain"*"你是盤點 session（main-ag-1225-1(2)）"*"先重讀"*"交接卡"*"票佇列檔"*"沒有提醒過寫卡"*"逐字原話"*"重新問使用者"*) ok=0;; *) ok=1;; esac
check "compact, inventory session: card, then the re-read notice" "$ok"
mkdir "$tmp/state"; echo 3 > "$tmp/state/sid-main"; touch -t 202612250930 "$tmp/state/sid-main"
out=$(inject '{"source":"compact","session_id":"sid-main"}')
case "$out" in *"沒有提醒過寫卡"*) ok=1;; *"提醒寫卡的時間是 2026-12-25 09:30 "*) ok=0;; *) ok=1;; esac
check "compact after a nudge: names the nudge time" "$ok"
echo 0 > "$tmp/state/sid-main"
out=$(inject '{"source":"compact","session_id":"sid-main"}')
case "$out" in *"沒有提醒過寫卡"*) ok=0;; *) ok=1;; esac
check "compact with the nudge state reset to 0: says no card was asked for" "$ok"
for j in '{"source":"compact","session_id":"sid-main","agent_id":"a1"}' '{"source":"startup","session_id":"sid-main"}' '{"source":"resume","session_id":"sid-main"}' \
         '{"source":"compact","session_id":"sid-sub"}' '{"source":"compact","session_id":"sid-none"}' '{"source":"compact"}' 'garbage'; do
  out=$(inject "$j"); rc=$?
  [ "$rc" = 0 ] && [ "$out" = "$plain" ]; check "card only: $j" "$?"
done

echo "failures=$fail"; [ "$fail" = 0 ]
