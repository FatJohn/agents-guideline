#!/usr/bin/env bash
# PostToolUse hook：Write／Edit 到檔名是 MEMORY.md 的檔之後量它的大小，達到整理門檻時以 additionalContext 注入一句提醒，不擋工具。
# 門檻與整理規則在 <REPO>/docs/design/memory-layers.md「auto-memory 的整理」；改門檻兩邊一起改。
# 沒有 jq 或 stdin 不是 JSON 時 exit 1（不擋工具，transcript 看得到 hook 沒跑）。
# 登記方式見 docs/install.md「選配：auto-memory 索引整理提醒」。測試：tests/test-memory-size-nudge.sh。
command -v jq >/dev/null 2>&1 || { echo "memory-size-nudge: INACTIVE, jq not found" >&2; exit 1; }
input=$(cat)
file=$(printf '%s' "$input" | jq -r '.tool_input.file_path // ""' 2>/dev/null) || {
  echo "memory-size-nudge: did not run, stdin is not JSON" >&2; exit 1; }
file=${file//$'\r'/}
[ "${file##*/}" = "MEMORY.md" ] || exit 0
[ -f "$file" ] || exit 0

max_bytes=${CLAUDE_MEMORY_NUDGE_BYTES:-20000}
max_lines=${CLAUDE_MEMORY_NUDGE_LINES:-160}
bytes=$(wc -c < "$file" | tr -d ' ')
# 用 awk 數行：最後一行沒有換行時 wc -l 會少算一行，而載入上限是照行數算的。
lines=$(awk 'END{print NR}' "$file")
[ "$bytes" -ge "$max_bytes" ] || [ "$lines" -ge "$max_lines" ] || exit 0

repo=$(readlink "$HOME/.claude/CLAUDE.md" 2>/dev/null)
repo=${repo%/global/claude/CLAUDE.md}
[ -n "$repo" ] || repo="<REPO>"
msg="auto-memory 索引 $file 現在 $bytes bytes／$lines 行，達到整理門檻（$max_bytes bytes 或 $max_lines 行；載入上限 25KB／200 行，超過的部分不會載入）。讀 $repo/docs/design/memory-layers.md「auto-memory 的整理」，照「誰、什麼時候」判斷這個 session 要自己整理，還是只在交付檔 Notes 或回報寫一行。"
jq -n --arg m "$msg" '{hookSpecificOutput: {hookEventName: "PostToolUse", additionalContext: $m}}'
exit 0
