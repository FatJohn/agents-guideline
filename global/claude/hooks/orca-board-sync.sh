#!/usr/bin/env bash
# PostToolUse hook：worktree 的交付檔（.worktrees/result.json，過渡期的 result.md）的 Status 變了，就把 Orca 看板欄位設成對應值，issue session 不必自己跑 orca。
# 對照（worktree-session references/cli.md「query status／collect」）：working／awaiting verification→in-progress，
# blocked／ready for authorization／unknown→in-review＋--unread，done（與舊寫法 merged）→completed；其他值不動看板。
# 不變量：任何情況都 exit 0、不輸出（沒裝 orca 或 jq、不是 Orca 的 worktree、orca 失敗都靜默），不能讓 session 中斷或冒錯誤。
# 同一個 worktree 只在 Status 和上次處理過的值不同時才呼叫 orca，處理過的值記在 ORCA_BOARD_SYNC_STATE（預設 ${TMPDIR:-/tmp}/orca-board-sync）。
# 兩份同時存在時當 unknown（清理檢查與 issue-status.py 也不挑一份用）。result.json 的重複 key 等格式問題不在這裡判（看板只給人看）。
# 登記方式見 docs/install.md「選配：交付檔的 Status 同步 Orca 看板」。測試：tests/test-orca-board-sync.sh。
command -v orca >/dev/null 2>&1 || exit 0
command -v jq >/dev/null 2>&1 || exit 0
input=$(cat)
fields=$(printf '%s' "$input" | jq -r '[.tool_name // "", .cwd // "", .tool_input.file_path // ""] | join("\u001f")' 2>/dev/null) || exit 0
fields=${fields//$'\r'/}
IFS=$'\037' read -r tool cwd file <<EOF
$fields
EOF

case "$tool" in
  Write|Edit|MultiEdit)
    case "$file" in
      */.worktrees/result.md) root=${file%/.worktrees/result.md} ;;
      */.worktrees/result.json) root=${file%/.worktrees/result.json} ;;
      *) exit 0 ;;
    esac ;;
  Bash)
    # shell 重導向或 heredoc 寫交付檔沒有路徑可看，只檢查 cwd 所在 worktree 那一份。
    [ -n "$cwd" ] || exit 0
    root=$(git -C "$cwd" rev-parse --show-toplevel 2>/dev/null) || exit 0 ;;
  *) exit 0 ;;
esac
[ -n "$root" ] || exit 0
json="$root/.worktrees/result.json"
md="$root/.worktrees/result.md"

state_dir=${ORCA_BOARD_SYNC_STATE:-${TMPDIR:-/tmp}/orca-board-sync}
key=$(printf '%s' "$root" | cksum | tr ' ' '_')
state="$state_dir/$key"

if [ -f "$json" ] && [ -f "$md" ]; then
  status=unknown
elif [ -f "$json" ]; then
  status=$(jq -r 'if type == "object" and (.Status | type) == "string" and (.Status | test("\n") | not) then .Status else empty end' "$json" 2>/dev/null | head -n 1)  # 逐字比對，與清理檢查相同
elif [ -f "$md" ]; then
  status=$(sed -n 's/^Status:[[:space:]]*//p' "$md" 2>/dev/null | head -n 1 | sed 's/[[:space:]]*$//' | tr '[:upper:]' '[:lower:]')
else
  rm -f "$state" 2>/dev/null; exit 0
fi

unread=
case "$status" in
  working|'awaiting verification') column=in-progress ;;
  blocked|'ready for authorization'|unknown) column=in-review; unread=--unread ;;
  done|merged) column=completed ;;
  *) exit 0 ;;
esac

[ "$(cat "$state" 2>/dev/null)" = "$status" ] && exit 0
# 失敗也記下：不是 Orca 的 worktree 時 orca 每次都失敗，不記就會每個工具呼叫都多跑一次 orca。
mkdir -p "$state_dir" 2>/dev/null && printf '%s' "$status" > "$state" 2>/dev/null
orca worktree set --worktree "path:$root" --workspace-status "$column" $unread --json >/dev/null 2>&1
exit 0
