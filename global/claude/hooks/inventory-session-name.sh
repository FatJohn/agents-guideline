#!/usr/bin/env bash
# 不是 hook，是 context-size-nudge.sh 與 controller-context.sh 共用的查詢：usage: inventory-session-name.sh <session-id>
# 該 session 的名稱是盤點格式（main-<縮寫>-<MMDD>-<n>，尾端可帶接手編號 (2)）時印出名稱、exit 0；其餘一律無輸出、exit 1。
# 名稱格式見 worktree-session references/cli.md「session 名稱」。名稱讀自 ~/.claude/sessions/*.json（Claude Code 內部檔案，格式可能改）。
# 逐檔跑 jq：一個檔壞掉不影響其他檔。同一個 id 有多筆且名稱不一致時當作查不到。
[ -n "${1:-}" ] || exit 1
names=$(for f in "${HOME:-}"/.claude/sessions/*.json; do
  [ -f "$f" ] && jq -r --arg id "$1" 'select(.sessionId? == $id) | .name | tojson' "$f" 2>/dev/null
done | tr -d '\r' | sort -u)
[[ "$names" =~ ^\"(main-[a-z0-9]+-[0-9]{4}-[0-9]+(\([0-9]+\))?)\"$ ]] || exit 1
printf '%s\n' "${BASH_REMATCH[1]}"
