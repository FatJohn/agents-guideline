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
P="$tmp/proj"; H="$P/.worktrees/handoff"; mkdir -p "$H"   # not a git repo: cards live under the project dir itself
inject(){ printf '%s' "$1" | CLAUDE_PROJECT_DIR="${PROJ:-$P}" HOME="$tmp/home" CLAUDE_ROUTE_CARD="$tmp/card.md" CLAUDE_CTX_NUDGE_STATE="$tmp/state" bash "$HOOK"; }
# no card of its own yet: say so, even when another session's card sits next to it
echo other > "$H/main-ag-1225-1.md"
out=$(inject '{"source":"compact","session_id":"sid-main"}'); rc=$?
check "compact, no card: exit 0" "$rc"
case "$out" in "$plain"*"你是盤點 session（main-ag-1225-1(2)）"*"沒有自己的 session 交接卡（$H/main-ag-1225-1(2).md 不存在）"*"重新問使用者"*) ok=0;; *) ok=1;; esac
check "compact, no card: names the missing path and says there is no card" "$ok"
case "$out" in *"$H/main-ag-1225-1.md"*|*"先重讀兩份檔"*|*"提醒寫卡的時間"*) ok=1;; *) ok=0;; esac
check "compact, no card: does not point at another session's card" "$ok"
echo mine > "$H/main-ag-1225-1(2).md"
out=$(inject '{"source":"compact","session_id":"sid-main"}'); rc=$?
check "compact, inventory session: exit 0" "$rc"
case "$out" in *"你自己的 session 交接卡 $H/main-ag-1225-1(2).md，"*) ok=0;; *) ok=1;; esac
check "compact, inventory session: full path of its own card" "$ok"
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

# (f2) CLAUDE_ENV_FILE: one line, appended once, and stdout/stderr never change whether or not it can be written
E="$tmp/env.sh"; echo 'export KEEP=1' > "$E"
run_env(){ printf '{"source":"%s","session_id":"sid-sub"}' "$2" | CLAUDE_ENV_FILE="$1" HOME="$tmp/home" CLAUDE_ROUTE_CARD="$tmp/card.md" bash "$HOOK" 2>&1; }
for src in startup resume compact; do
  out=$(run_env "$E" "$src"); rc=$?
  [ "$rc" = 0 ] && [ "$out" = "$plain" ]; check "env file, $src: output unchanged" "$?"
done
[ "$(wc -l < "$E" | tr -d ' ')" = 2 ] && [ "$(head -n 1 "$E")" = 'export KEEP=1' ]; check "env file: one line after three runs, existing line kept" "$?"
: > "$tmp/ro.sh"; chmod 444 "$tmp/ro.sh"
for f in "$tmp/ro.sh" "$tmp/no-dir/env.sh" "$tmp/dir.md" ''; do
  out=$(run_env "$f" startup); rc=$?
  [ "$rc" = 0 ] && [ "$out" = "$plain" ]; check "env file not writable (${f#"$tmp"/}): card only, exit 0" "$?"
done
out=$(printf '{}' | env -u CLAUDE_ENV_FILE HOME="$tmp/home" CLAUDE_ROUTE_CARD="$tmp/card.md" bash "$HOOK" 2>&1)
[ "$out" = "$plain" ]; check "env file unset: card only" "$?"
CLAUDE_ENV_FILE="$tmp/env2.sh" CLAUDE_ROUTE_CARD="$tmp/nope.md" bash "$HOOK" </dev/null; [ -s "$tmp/env2.sh" ]; check "env file written even without a card" "$?"
for os in msys cygwin; do
  out=$(OSTYPE=$os run_env "$tmp/win.sh" startup)
  [ "$out" = "$plain" ] && [ ! -e "$tmp/win.sh" ]; check "$os: nothing written, card only" "$?"
done
# same shape as the Bash tool: preamble, then the env file text, then eval of the command
probe='g() { echo hi; }; g; echo '"$tmp"'/none-*.zzz && echo done'
want="hi"$'\n'"$tmp/none-*.zzz"$'\n'"done"
if command -v zsh >/dev/null 2>&1; then
  [ "$(PROBE="$probe" zsh -fc "alias g=git; $(cat "$E")"$'\n: && eval "$PROBE"' 2>&1)" = "$want" ]; check "zsh: alias gone, unmatched glob passed through" "$?"
else echo "SKIP  zsh not installed"; fi
[ "$(PROBE="$probe" bash -c "set -eu; $(cat "$E")"$'\n: && eval "$PROBE"' 2>&1)" = "$want" ]; check "bash: the line is a silent no-op" "$?"
[ "$(bash -c "shopt -s expand_aliases; alias k=true; $(cat "$E")"$'\nalias k' 2>&1)" = "alias k='true'" ]; check "bash: aliases kept" "$?"

# (g) inventory-session-name.sh: the card path belongs to one session name and to the main checkout
Q="$(dirname "$HOOK")/inventory-session-name.sh"
q(){ HOME="$tmp/home" CLAUDE_PROJECT_DIR="$1" bash "$Q" "$2"; }
printf '{"sessionId":"sid-two","name":"main-ag-1225-2"}' > "$S/3.json"
[ "$(q "$P" sid-two)" = "main-ag-1225-2"$'\n'"$H/main-ag-1225-2.md" ]; check "two inventory sessions: a different file for the other name" "$?"
[ -z "$(q "$P" sid-sub)" ]; check "non-inventory name: no card path" "$?"
git init -q "$tmp/repo" && git -C "$tmp/repo" -c user.name=t -c user.email=t@t -c commit.gpgsign=false commit -q --allow-empty -m x && git -C "$tmp/repo" worktree add -q "$tmp/wt" -b wt 2>/dev/null
mkdir "$tmp/repo/sub"; main=$(git -C "$tmp/repo" rev-parse --show-toplevel)
for d in "$tmp/repo" "$tmp/repo/sub" "$tmp/wt"; do
  [ "$(q "$d" sid-main | tail -n 1)" = "$main/.worktrees/handoff/main-ag-1225-1(2).md" ]; check "card path from ${d#"$tmp"/}: main checkout" "$?"
done

echo "failures=$fail"; [ "$fail" = 0 ]
