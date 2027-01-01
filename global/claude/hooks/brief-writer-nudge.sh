#!/usr/bin/env bash
# PreToolUse hook：盤點 session 讀票（ClickUp get_task，或 Bash 的 gh issue view）時，以 additionalContext 提醒寫 brief 要派 brief-writer，不擋呼叫。
# 提醒放在讀票而不是寫檔：寫檔時票與 source 都已經進 context，省不到。同一個 session 20 分鐘內只提醒一次（讀票常一次讀好幾張）。
# 盤點 session 由 inventory-session-name.sh 判；其他 session、subagent（stdin 有 agent_id）、其他工具一律無輸出 exit 0。
# 沒有 jq 或 stdin 不是 JSON 時 exit 1（不擋工具，transcript 看得到 hook 沒跑）。
# 登記方式見 docs/install.md「選配：盤點 session 寫 brief 派 brief-writer 的提醒」。測試：tests/test-brief-writer-nudge.sh。
command -v jq >/dev/null 2>&1 || { echo "brief-writer-nudge: INACTIVE, jq not found" >&2; exit 1; }
input=$(cat)
# command 可能有換行，壓成一個布林欄位再傳出來。
fields=$(printf '%s' "$input" | jq -r '[.agent_id // "", .session_id // "", .tool_name // "", ((.tool_input.command? // "") | tostring | test("\\bgh\\s+issue\\s+view\\b") | tostring)] | join("\u001f")' 2>/dev/null) || {
  echo "brief-writer-nudge: did not run, stdin is not JSON" >&2; exit 1; }
fields=${fields//$'\r'/}
IFS=$'\037' read -r agent_id sid tool gh_view <<EOF
$fields
EOF
[ -z "$agent_id" ] || exit 0
case "$sid" in ''|*[!A-Za-z0-9_-]*) exit 0;; esac
case "$tool:$gh_view" in
  mcp__claude_ai_ClickUp__clickup_get_task:*|Bash:true) ;;
  *) exit 0 ;;
esac

minutes=${CLAUDE_BRIEF_NUDGE_MINUTES:-20}
case "$minutes" in ''|*[!0-9]*) minutes=20;; esac
state_dir=${CLAUDE_BRIEF_NUDGE_STATE:-${TMPDIR:-/tmp}/claude-brief-nudge}
state="$state_dir/$sid"
# -mmin +N 是「超過 N 分鐘」；沒過期就不提醒，也不必去查名稱。
[ -d "$state" ] && [ -z "$(find "$state" -prune -mmin +"$minutes" 2>/dev/null)" ] && exit 0
inventory=$(bash "$(dirname "$0")/inventory-session-name.sh" "$sid") || exit 0
inventory=${inventory%%$'\n'*}
mkdir -p "$state_dir" 2>/dev/null || exit 0
# 只刪過期的：無條件刪會把平行的另一個呼叫剛建好的目錄刪掉，同一則訊息就提醒兩次。
find "$state" -prune -mmin +"$minutes" -exec rmdir {} \; 2>/dev/null
# mkdir 是原子的：同一則訊息平行讀好幾張票時，只有建成目錄的那一個提醒。
mkdir "$state" 2>/dev/null || exit 0

msg="你是盤點 session（${inventory}）。讀票是為了寫 issue brief 的話，就停在這裡：不再讀其他票、留言或 source，改派 brief-writer（Agent 工具，model: sonnet，不帶 effort）去查並寫草稿，同一批票派一個，prompt 帶什麼照 worktree-session skill §2「brief 草稿」。只是盤點狀態、排順序、收結果或回答使用者，就照常讀。brief 要用的內容已經在 context 裡，或只有一句指令、不需要查東西時，照舊自己寫。"
jq -n --arg m "$msg" '{hookSpecificOutput: {hookEventName: "PreToolUse", additionalContext: $m}}'
exit 0
