#!/usr/bin/env bash
# 不是 hook，是 context-size-nudge.sh、controller-context.sh 與 brief-writer-nudge.sh 共用的查詢：usage: inventory-session-name.sh <session-id>
# 該 session 的名稱是盤點格式（main-<縮寫>-<MMDD>-<n>，尾端可帶接手編號 (2)）時印兩行、exit 0：名稱、它自己的交接卡絕對路徑（不管檔案在不在）；其餘一律無輸出、exit 1。
# 名稱格式見 worktree-session references/cli.md「session 名稱」。名稱讀自 ~/.claude/sessions/*.json（Claude Code 內部檔案，格式可能改）。
# 逐檔跑 jq：一個檔壞掉不影響其他檔。同一個 id 有多筆且名稱不一致時當作查不到。
[ -n "${1:-}" ] || exit 1
names=$(for f in "${HOME:-}"/.claude/sessions/*.json; do
  [ -f "$f" ] && jq -r --arg id "$1" 'select(.sessionId? == $id) | .name | tojson' "$f" 2>/dev/null
done | tr -d '\r' | sort -u)
[[ "$names" =~ ^\"(main-[a-z0-9]+-[0-9]{4}-[0-9]+(\([0-9]+\))?)\"$ ]] || exit 1
name=${BASH_REMATCH[1]}
# 卡放主 checkout 的 .worktrees/handoff/（handoff skill §4「盤點 session 的卡存哪」）。用 CLAUDE_PROJECT_DIR 不用 cwd：cwd 會跟著 session 的 cd 跑。
# git 的第一筆 worktree 就是主 checkout；不是 git repo、bare repo 或 submodule（第一筆指到 .git/modules 裡）時用專案目錄本身。
project=${CLAUDE_PROJECT_DIR:-$PWD}
root=$(git -C "$project" worktree list --porcelain 2>/dev/null | sed -n '1s/^worktree //p' | tr -d '\r')
[ -n "$root" ] && [ -e "$root/.git" ] || root=$project
printf '%s\n%s\n' "$name" "$root/.worktrees/handoff/$name.md"
