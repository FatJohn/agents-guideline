#!/usr/bin/env bash
# SessionStart hook：把 controller 路由卡注入主對話。subagent 啟動時不跑 SessionStart，所以不會繼承。
# compact 之後（stdin 的 source 是 compact）若是盤點 session，卡片後面多印一段「先重讀交接卡與佇列檔」；
# 沒有 jq、stdin 不是 JSON、查不到名稱，或是 subagent 自己 compact（stdin 有 agent_id）時只印卡片。
# 卡可能是舊的（沒到門檻就 compact，或提醒後來不及寫）：拿 context-size-nudge.sh 狀態檔的時間當這一輪提醒寫卡的時間，讓模型比對。
# 登記方式見 docs/install.md「SessionStart hook：注入 controller 路由卡」。
card="${CLAUDE_ROUTE_CARD:-$HOME/.claude/route-card.md}"
[ -f "$card" ] || exit 0
printf '# Contents of %s (controller route card; injected by SessionStart hook, not inherited by subagents)\n\n' "$card"
cat "$card"
printf '\n'
[ -t 0 ] && exit 0
sid=$(jq -r 'select(.source == "compact" and ((.agent_id // "") == "")) | .session_id // empty' 2>/dev/null | tr -d '\r')
[ -n "$sid" ] && name=$(bash "$(dirname "$0")/inventory-session-name.sh" "$sid") || exit 0
state="${CLAUDE_CTX_NUDGE_STATE:-${TMPDIR:-/tmp}/claude-ctx-nudge}/$sid"
nudged=
case "$(cat "$state" 2>/dev/null)" in ''|0) ;; *) nudged=$(date -r "$state" '+%Y-%m-%d %H:%M %z' 2>/dev/null);; esac
if [ -n "$nudged" ]; then
  fresh="這一輪提醒寫卡的時間是 ${nudged}。卡的「更新」時間早於它，就是更早寫的舊卡：只當線索，上面的授權不算數，重新問使用者。"
else
  fresh="這一輪沒到門檻就 compact，沒有提醒過寫卡。找到的卡都當作更早寫的舊卡：只當線索，上面的授權不算數，重新問使用者。"
fi
cat <<EOF
# 剛 compact 完：你是盤點 session（${name}）

做任何事之前，先重讀兩份檔：compact 前寫的 session 交接卡（路徑在摘要裡，或同一批注入的「Write next handoff to:」那行；都沒有就看專案根 .agents/HANDOFF.md），以及票佇列檔（專案有的話）。
- 卡上「所在位置」的 session 名稱不是 ${name}，就是別的 session 寫的（同專案的 session 共用一個檔）：不照它做，改看佇列檔與摘要。
- $fresh
- 使用者的授權只認這張卡上的逐字原話與對象；卡上沒有逐字原話的，摘要裡提到也不算，重新問使用者。照卡上的授權動手前，先查那個動作是不是已經做過（PR、git、tracker）。compact 之後使用者新說的照常算。
- 監看是背景工作，compact 不會停掉它，不必重掛。
EOF
exit 0
