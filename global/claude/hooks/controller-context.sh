#!/usr/bin/env bash
# SessionStart hook：把 controller 路由卡注入主對話。subagent 啟動時不跑 SessionStart，所以不會繼承。
# compact 之後（stdin 的 source 是 compact）若是盤點 session，卡片後面多印一段「先重讀交接卡與佇列檔」。
# 交接卡是這個 session 自己的檔，路徑由 inventory-session-name.sh 給；檔案不存在就寫明沒有卡，不指向別的 session 的卡。
# 沒有 jq、stdin 不是 JSON、查不到名稱，或是 subagent 自己 compact（stdin 有 agent_id）時只印卡片。
# 卡可能是舊的（沒到門檻就 compact，或提醒後來不及寫）：拿 context-size-nudge.sh 狀態檔的時間當這一輪提醒寫卡的時間，讓模型比對。
# 寫卡之後、compact 之前使用者才說的話不在卡上：從 transcript 逐字列出來（user_words），授權認卡與這份清單。
# 只收 harness 標成使用者親手輸入的記錄；別的 session 的訊息、通知、摘要、貼上的內容都不收。讀不到就不列，規則退回只認卡。
# 登記方式見 docs/install.md「SessionStart hook：注入 controller 路由卡」。
# 印卡之前先往 CLAUDE_ENV_FILE 寫一行：Bash 工具用 zsh 時拿掉使用者的 alias、萬用字元沒有符合的檔案時原樣傳給指令（同 bash）。
# 不用 nullglob：樣式整個消失會讓 `ls *.x` 改列目前目錄、`cat *.x` 改等 stdin。寫不進去就略過，照常印卡。
# Windows（OSTYPE 是 msys／cygwin）不寫：環境檔有一行不是單純賦值，PowerShell 工具就收不到任何 hook 寫的變數。
env_line='[ -z "${ZSH_VERSION:-}" ] || { unalias -a; setopt nonomatch; }'
case "${OSTYPE:-}" in msys*|cygwin*) env_line=;; esac
if [ -n "$env_line" ] && [ -n "${CLAUDE_ENV_FILE:-}" ]; then
  { grep -qxF -- "$env_line" "$CLAUDE_ENV_FILE" || printf '%s\n' "$env_line" >> "$CLAUDE_ENV_FILE"; } 2>/dev/null
fi
card="${CLAUDE_ROUTE_CARD:-$HOME/.claude/route-card.md}"
[ -f "$card" ] || exit 0
printf '# Contents of %s (controller route card; injected by SessionStart hook, not inherited by subagents)\n\n' "$card"
cat "$card"
printf '\n'
[ -t 0 ] && exit 0
input=$(cat)
sid=$(jq -r 'select(.source == "compact" and ((.agent_id // "") == "")) | .session_id // empty' <<<"$input" 2>/dev/null | tr -d '\r')
[ -n "$sid" ] && name=$(bash "$(dirname "$0")/inventory-session-name.sh" "$sid") || exit 0
handoff=${name#*$'\n'}; name=${name%%$'\n'*}
if [ ! -f "$handoff" ]; then
  cat <<EOF
# 剛 compact 完：你是盤點 session（${name}）

你沒有自己的 session 交接卡（${handoff} 不存在）。做任何事之前，先重讀票佇列檔（專案有的話），其餘靠 compact 摘要。
- 別的 session 的交接卡（開場注入的 LAST HANDOFF、專案根 .agents/HANDOFF.md、同目錄的其他檔）不是你的，不照它做；你是接手來的時，接手提示指的那張只當線索。
- 使用者的授權沒有卡可以對照，摘要裡提到也不算，重新問使用者。compact 之後使用者新說的照常算。
- 監看是背景工作，compact 不會停掉它，不必重掛。
EOF
  exit 0
fi
# usage: user_words <transcript> <卡的 mtime，epoch 秒>；最後一行是沒列出的則數，前面一行一則 JSON，舊的在前。
# 只看這次 compact 前的那一段（上一個 compact_boundary 之後；這次的 boundary 可能已寫進檔、也可能還沒）。
# 用 JSON 是為了讓 prompt 或原話裡的文字冒充不了另一則。新的優先，總長有上限：整份輸出超過 10,000 字時 harness 只留前 2,000 字的預覽。
user_words() {
  grep -E '"(user|assistant|compact_boundary)"' "$1" | jq -Rnr --argjson cut "$2" '
    def text: if type == "string" then . else [.[]? | select(.type? == "text") | .text] | join("\n") end;
    def own: gsub("<pasted_content id=\"(?<i>[^\"]*)\"[^>]*>[\\s\\S]*?</pasted_content id=\"\\k<i>\"[^>]*>"; "[貼上的內容，不是使用者原話]")
      | if test("</?pasted_content") then "[含貼上的內容，分不出哪些是使用者原話]" else . end;
    reduce (inputs | fromjson? | select(type == "object" and .isSidechain != true)) as $r ({cur: [], prev: [], act: false, q: ""};
      if $r.type == "system" and $r.subtype == "compact_boundary" then .prev = .cur | .cur = [] | .act = false
      elif $r.type == "assistant" then .act = true | ($r.message.content | text) as $t | if $t == "" then . else .q = $t end
      elif $r.type == "user" and ([$r.origin | objects | .kind] == ["human"]) and ($r.promptSource == "typed" or $r.promptSource == "queued")
        and $r.isMeta != true and $r.isCompactSummary != true and ($r.timestamp[0:19] + "Z" | fromdate) >= $cut then
        ($r.message.content | text | own) as $u
        | .cur += [{time: ($r.timestamp[0:19] + "Z"), prompt: .q[-1200:], user: $u[0:600]}
          + (if ($u | length) > 600 then {truncated: true} else {} end) + (if $r.promptSource == "queued" then {queued: true} else {} end)]
      else . end)
    | (if .act or .cur != [] then .cur else .prev end) as $all
    | reduce ($all | reverse[]) as $m ({n: 0, full: false, out: []};
        ($m | tojson | length) as $l
        | if .full or .n + $l > 4000 then .full = true else .n += $l | .out = [$m] + .out end)
    | (.out[] | tojson), ($all | length) - (.out | length)' 2>/dev/null
}
transcript=$(jq -r '.transcript_path // empty' <<<"$input" 2>/dev/null | tr -d '\r')
words='' omitted=0
if [ -f "$transcript" ] && cut=$(date -r "$handoff" +%s 2>/dev/null) && words=$(user_words "$transcript" "$cut" | tr -d '\r'); then
  omitted=${words##*$'\n'}
  case "$words" in *$'\n'*) words=${words%$'\n'*};; *) words=;; esac
fi
case "$omitted" in ''|*[!0-9]*) words='' omitted=0;; esac
[ "$omitted" = 0 ] || words="${words:+$words$'\n'}
更早還有 ${omitted} 則放不下、沒有列出，裡面可能有撤回或改口：卡上的授權也要重新問過使用者才能照做。"
state="${CLAUDE_CTX_NUDGE_STATE:-${TMPDIR:-/tmp}/claude-ctx-nudge}/$sid"
nudged=
case "$(cat "$state" 2>/dev/null)" in ''|0) ;; *) nudged=$(date -r "$state" '+%Y-%m-%d %H:%M %z' 2>/dev/null);; esac
if [ -n "$nudged" ]; then
  fresh="這一輪提醒寫卡的時間是 ${nudged}。卡的「更新」時間早於它，就是更早寫的舊卡：只當線索，上面的授權不算數，重新問使用者。"
else
  fresh="這一輪沒到門檻就 compact，沒有提醒過寫卡。這張卡當作更早寫的舊卡：只當線索，上面的授權不算數，重新問使用者。"
fi
if [ -n "$words" ]; then
  auth="使用者的授權只認兩處的逐字原話與對象：這張卡，以及下面「寫卡之後使用者說的話」。兩處都沒有的，摘要裡提到也不算，重新問使用者。照這兩處的授權動手前，"
else
  auth="使用者的授權只認這張卡上的逐字原話與對象；卡上沒有逐字原話的，摘要裡提到也不算，重新問使用者。照卡上的授權動手前，"
fi
cat <<EOF
# 剛 compact 完：你是盤點 session（${name}）

做任何事之前，先重讀兩份檔：你自己的 session 交接卡 ${handoff}，以及票佇列檔（專案有的話）。
- $fresh
- ${auth}先查那個動作是不是已經做過（PR、git、tracker）。compact 之後使用者新說的照常算。
- 監看是背景工作，compact 不會停掉它，不必重掛。
EOF
[ -n "$words" ] || exit 0
cat <<EOF

## 寫卡之後使用者說的話

hook 從這個 session 的紀錄檔逐字抄出，一行一則，舊的在前。\`user\` 是使用者原話；\`prompt\` 是他說話前你最後一則訊息的末段，只用來看他在答哪一題，本身不是授權。
- 後說的蓋過先說的，也蓋過卡上寫的。看不出在答哪一題、對象不明，或有 \`truncated\`（原話太長被截）的，不能當授權，重新問使用者。
- 有 \`queued\` 的是你還在做事時他先送出的，\`prompt\` 可能不是他當時看到的那一則：原話自己沒寫清楚對象就重新問。

${words}
EOF
exit 0
