# 查證過的 harness 事實

> 這些是**派工當下**才用得到的 Agent 工具事實，不放在每個 session 常駐的全域入口。`<REPO>/docs/dispatch.md` §3「派工合約與回報」指向這裡。條目沿用重構前的原文（內文裡的指向已改成現行位置），之後的更正見各條內文。
>
> **查證日：2026-08-06。版本更新後重新核對**——這些值會隨 Claude Code／Codex 改版漂移，
> 要宣稱某個參數存在時以當場現查的工具 schema 為準，不引用本檔。

- Agent 呼叫可逐次指定 model 與 effort（`effort` 參數見下方「沒有 frontmatter effort 的 subagent」）；不帶 effort 時由 agent 定義 frontmatter 或 session/workflow 設定控制。
- 主對話（controller）的 model 由 UI 選擇，effort 由 `~/.claude/settings.json` 的 `effortLevel` 設定，Opus 5.5 起改看 `modelSettings` 逐型號值（見下方「沒有 frontmatter effort 的 subagent」）（2026-07-25 核對為 `xhigh`；2026-09-07 複查仍為 `xhigh`，另有 `modelSettings.claude-fable-5-1.effortLevel: high` 的逐型號覆寫；2026-10-09 現查已改為 `medium`，逐型號覆寫為 `claude-opus-5-5: high`、`claude-fable-5-1: medium`——數值會被使用者調整，引用前現查）。**subagent 不指定 `model`、且 agent 定義 frontmatter 也沒寫 `model` 時，繼承主對話的模型**，所以 `<REPO>/docs/dispatch.md` §3「派工合約與回報」與 `<REPO>/global/claude/route-card.md` 各表的 model 欄是顯式 routing 指示，派 `verifier` 一律要寫 `model:`（v4 前的 `worker` 已改成不帶，見本條「更正（2026-09-23 實測）」）。**更正（2026-09-23 實測）**：agent 定義 frontmatter 有寫 `model` 時，不帶參數用的是 frontmatter 的型號、不繼承主對話——`claude -p --model sonnet` 主對話（claude-sonnet-5）不帶 `model` 派 `worker-opus`，subagent transcript 記錄 `claude-opus-5-5`；「繼承主對話」只適用於 frontmatter 沒寫 `model` 的 agent。派 `verifier` 仍照舊顯式寫 `model:`；v4 前的 `worker` 型號與 effort 由其 frontmatter 決定，該角色於 2026-10-29 日落。（原「Max 檔位實作預設 opus、Pro 檔位降回 sonnet」的分檔位規則已刻意放棄。）
- Agent frontmatter 的 `effort` 可填 `low`／`medium`／`high`／`xhigh`／`max`，也可由 session／workflow 控制；實際可用值仍受模型與組織限制。
- **沒有 frontmatter effort 的 subagent**（如 `general-purpose`）：Agent 工具有逐次 `effort` 參數（`low`／`medium`／`high`／`xhigh`／`max`），官方文件：「When you ask Claude to run a non-fork subagent at a specific effort level, it can also pass an `effort` parameter for that invocation. The parameter overrides the `effort` field」，需 v2.1.292 以上（[sub-agents](https://code.claude.com/docs/en/sub-agents.md)）。runtime 可查：Bash 子行程與 hook 會自動帶 `CLAUDE_EFFORT`（「the effort level in effect」，[env-vars](https://code.claude.com/docs/en/env-vars.md)）。**2026-10-09 實測**（2.1.295，主對話 Opus 5.5／`modelSettings.claude-opus-5-5.effortLevel: high`）：`general-purpose`＋`model: opus` 不帶 `effort` → `CLAUDE_EFFORT=high`；帶 `effort: medium` → `medium`。不帶時是繼承主對話還是依 subagent 型號解析 `modelSettings`，這次分不出（兩者同為 Opus 5.5／high），文件也未明寫。session 層的解析順序：`CLAUDE_CODE_EFFORT_LEVEL`／`--effort`／`/effort` → 設定（`modelSettings` 逐型號，「Claude Code resolves each model separately」）→ 模型預設；`~/.claude/settings.json` 的頂層 `effortLevel` 對 Opus 5.5 不算數，project／local／managed 的頂層仍套到每個模型（[model-config](https://code.claude.com/docs/en/model-config.md)、[settings-reference](https://code.claude.com/docs/en/settings-reference.md)）。`/tasks` 只在 subagent 有明確設定 effort 時才顯示。
- `claude-code-guide`——回答 Claude Code / API 本身的問題。不是每個 session 都有（`claude -p` 起的 session 曾缺它，機制未查明），以當下 Agent 工具列出的類型為準。
- 新增 `~/.claude/agents/*.md` 後，已在執行中的 session 不必重開：新增當輪派該名字會回 `Agent type ... not found`，下一個使用者輪次 harness 注入「New agent types are now available」後即可派（2026-09-23 實測，`worker-opus`，n=1）。
- `Monitor` 工具（2026-09-29 在 Claude Code 2.1.284 由工具 schema 現查）：預設是 deferred tool，要先 `ToolSearch` 載入 schema 才能呼叫；背景跑一支 script，**stdout 每一行是一則通知**，script 結束即停止；`timeout_ms` 預設 5 分鐘，上限依 session 而異（同日互動 session 的 schema 寫 cap 1800000ms＝30 分，`claude -p` session 的 schema 寫 cap 600000ms＝10 分，JSON `maximum` 皆為 3600000），以當場 schema 為準；到期要重新掛。只需要一次通知（「CI 跑完告訴我」）時，schema 建議改用 Bash `run_in_background` 加會自己結束的 `until` 迴圈；過濾條件要涵蓋失敗與所有終止狀態，否則當掉和還在跑一樣安靜。用在 CI 等待的做法：`Monitor` 跑一支每 ≤4 分鐘輪詢 `gh pr checks` 的 until 迴圈，成功、失敗與取消都要當終止條件（原寫在已於 v4 刪除的 parallel-dispatch `references/claude-code.md`）。
- Bash `run_in_background`（2026-11-27 在 Claude Code 2.1.332 實跑）：`python3 -c "import time; time.sleep(2400)"` 從 00:34:27 跑到 01:14:27 正常結束（exit 0），中途沒有到期或逾時通知，沒有 `Monitor` 那種 30 分鐘上限；結束時閒置中的 session（最後一輪約 00:39 結束）被 `<task-notification>` 叫醒。通知帶 task id、狀態、輸出檔路徑與一行 summary（Bash 的 description 與 exit code），不帶 stdout，要再讀輸出檔。長時間 n=1，更長的上限沒測。
- Agent frontmatter 的 `model` 可填 `haiku`／`sonnet`／`opus`／`fable`／完整 model ID／`inherit`。
- Claude Code 2.1.222 的 subagent 可使用 `isolation: worktree`（2026-08-06 由 Agent 工具 schema 現查確認該參數仍存在）；需要 blocking 結果時不得只依賴可能因休眠中斷的背景執行。
- `isolation: worktree` 的實際行為（2026-09-12 在 Claude Code 2.1.267 實測＋官方 worktrees 文件）：worktree 建在 `<repo>/.claude/worktrees/<name>/`、branch 名 `worktree-<name>`、從 controller 當下 HEAD 開出；subagent 結束時有改動（commit 或 uncommitted）就保留，無改動則 worktree 與 branch 一起自動刪除；harness 不把路徑回報給 controller，要靠 subagent 自己回報或 `git worktree list`。官方不提供多 worktree 的合併方式。`.claude/worktrees/` 不會自動進 `.gitignore`，全目錄掃描工具會掃進去；本系統以使用者全域 gitignore 的 `**/.claude/worktrees/` 排除內建 isolation 的位置；controller 自建 worktree 另依 `<REPO>/global/shared/skills/worktree-session/references/worktree.md`「所有權與路徑」放 `<repo>/.worktrees/`（2026-09-27 起）。Workflow 工具的 `agent()` 查不到 isolation 參數（未確認支援）。成本量級（2026-09-12，3 片 S／M 平行）：每片 2–4 輪修正＋驗收、共 12 次 agent 呼叫、約 1.6M subagent token、約 100 分鐘。當時的使用流程在已封存的 `<REPO>/docs/reviews/parallel-dispatch-design-2026-09.md`；v4 起平行開發改用頂層 session（`<REPO>/global/shared/skills/worktree-session/SKILL.md`）。
- `TaskStop` 對背景 subagent 的效果（2026-09-22 在 Claude Code 2.1.278 實測，n=1）：subagent 正在執行一個每秒 append 檔案、跑 240 秒的 Bash 呼叫時 `TaskStop`，回報 stopped 當秒檔案停止增長（最後一筆 10:43:51、stop 回報 10:43:52），之後 5 秒與 15 秒 read-back 行數不變，`pgrep` 查無殘留 process——子 process 隨 agent 一起結束，不是只停模型迴圈。未測：`isolation: worktree` 的 subagent、Write／Edit 工具寫到一半。
- subagent 完成通知的 `<usage>` 帶 `subagent_tokens`／`tool_uses`／`duration_ms`（2026-09-18 在 2.1.270–2.1.274 的 session jsonl 現查）；`subagent_tokens` 逐筆對該 agent jsonl 的 `input+cache_creation+cache_read` 核對，等於交回當下的 context 大小（同一 agent 多次交回時逐次遞增），`tool_uses` 是該輪工具呼叫數。
- 2026-09-17 的成本／輪次統計已更正：不再把原 bullet 中的 64%／37%／337K／67% 當政策依據；重算結果、限制與後續量測方法見 [`dispatch-cost-review-2026-09-17.md`](reviews/dispatch-cost-review-2026-09-17.md)。
- Claude agent **沒有 sandbox 欄位**——`verifier` 唯一可寫 repo 外探針目錄、repo 內不寫，仍只靠 tools 清單與指令合約約束，可寫角色（v4 前的 `worker`）更只剩合約在擋，controller 驗收時仍須 read-back `git status` 與 `git stash list` 確認無意外寫入。Codex 的 `verifier`／`sol_verifier` 自 2026-10-05 起為 `workspace-write`：codex-cli 0.160.0 實測 `codex exec --sandbox workspace-write` 可寫 `$TMPDIR`、寫 workspace 外的 `~/` 被拒（operation not permitted）；workspace 內的 `.git/` 也被拒（2026-10-05 實測寫 `.git/` 檔、`git commit`、`git branch` 都是 Operation not permitted），所以 commit／branch／stash 有 sandbox 擋，repo 工作樹檔案（含 tracked 檔）不寫同樣只靠合約。（為什麼 Claude 端只自建 `worker`／`verifier`、不設 Codex `scanner`／`explorer`／`planner` 等價 agent，見 `repo-layout.md`「檔案結構」。）
- Codex CLI 0.154.0 的本 session collaboration surface（2026-09-15 現查）提供 `spawn_agent`、`send_message`、`followup_task`、`list_agents`、`wait_agent`、`interrupt_agent`；`spawn_agent` 沒有 worktree isolation 參數，controller 仍須自己建每片 worktree。官方 [Subagents](https://developers.openai.com/codex/multi-agent) 文件也載明目前 Codex 可 steer、stop 與 close agent threads。工具名稱與可用性會隨 surface 改變，派工時仍現查；v4 起 Codex 只派唯讀與探針角色，用法見 `<REPO>/global/codex/rules/dispatch.md` §0。

## Agent 工具 `model` 參數的 alias 對照

> harness 每 session 已注入同一份 model enum，`docs/dispatch.md` 不重列；但 alias→實際型號的對照全 repo 僅此一處，不可刪。用途定位欄隨路由決策更新。

| 參數值 | 實際型號 | 用途定位 |
|--------|----------|----------|
| `haiku` | claude-haiku-4-5 | 平台可用模型；不列入本制度 active routing |
| `sonnet` | claude-sonnet-5-6（2026-12-22 由 `claude -p --model sonnet --output-format json` 的 `modelUsage` 現查；2026-09-29 為 claude-sonnet-5-5，更早為 claude-sonnet-5） | 掃描、總結、查網頁的讀取車道主力 |
| `opus` | claude-opus-5-6（2026-12-22 由 `claude -p --model opus --output-format json` 的 `modelUsage` 現查；2026-09-23 為 claude-opus-5-5，2026-08-30 為 claude-opus-5） | 主對話、issue session、`verifier`、fresh `code-review` |
| `fable` | claude-fable-5-2（2026-11-10 由 `claude -p --model fable --output-format json` 的 `modelUsage` 現查，是 CLI 的 alias；同日派 `Explore`（`model: fable`），subagent transcript 記為 `"model":"claude-fable-5-2"`。2026-09-29 為 claude-fable-5-1，更早為 claude-fable-5） | 最高階；制度不主動派，verifier 升這一檔要使用者當次同意（`<REPO>/docs/dispatch.md` §1「驗證不自驗」） |

alias 解析成哪一版由本機 Claude Code 版本決定：2026-12-22 同一帳號實跑，2.1.351～2.1.353 的 `opus` 是 claude-opus-5-5，2.1.354 是 claude-opus-5-6；沒更新的機器會繼續跑舊版，不報錯。要宣稱某次派工實際跑在哪個型號，以當場自報的 model ID 為準，不引用本表。

2026-09-26 由 Agent 工具 schema 現查確認只有這四值，2026-08-30 首次記錄。

## 主對話 context 大小怎麼量、cache 何時過期（2026-10-01 實測）

> 窗口 C（2026-09-29 22:51～10-01 09:07）主對話 Opus 5.5 的 session jsonl 量測：1,262 request、$354.64（API 等價）。用途：`<REPO>/docs/dispatch.md` §6「主對話 context 管理」修法的 cache 重讀數據（compact 時機由使用者決定；controller 自己量 context 的指令在本節下方），與 §3「派工合約與回報」的回報長度理由。

- **量主對話自己的 context**（2026-10-01 實測可跑，回 175154）：session-id 取 system prompt 裡 scratchpad 路徑倒數第二段的 UUID（末段是 `scratchpad`），再跑下列指令；三項相加與本檔前段 `subagent_tokens` 那條同一算法，取最後一筆 assistant usage。macOS 沒有 `tac`，用 `tail -r`。

  ```
  tail -r ~/.claude/projects/*/<session-id>.jsonl | jq -c 'select(.type=="assistant" and .message.usage!=null) | .message.usage | (.input_tokens+.cache_read_input_tokens+.cache_creation_input_tokens)' | head -1
  ```
- **PostToolUse hook 的 `additionalContext` 會進主對話 context**（2026-11-10 實測，主力 Mac，Claude Code 2.1.321，scratchpad 目錄 `claude -p --model haiku --settings <只含這個 hook 的 json>`，門檻用 `CLAUDE_CTX_NUDGE_THRESHOLD=1000` 壓低）：請模型連跑兩次 `echo hi`，第一次工具呼叫後模型逐字引出 `context-size-nudge.sh` 注入的那句（開頭「主對話 context 約 33K」），第二次沒有再收到；stream-json 輸出裡該句出現 2 次，都是模型的文字（`assistant` 訊息與 `result` 各一；stream-json 不含 PostToolUse 的 hook 輸出記錄，注入成立的依據是模型逐字引述），狀態檔以 session id 為檔名、內容 `1`。主對話的 hook stdin 帶 `transcript_path`、不帶 `agent_id`。subagent 內不提醒只有離線測試（合成 stdin），未在真 subagent 實跑。
- **PreToolUse hook 對 MCP 工具注入提醒**（2026-11-27 實測，主力 Mac，Claude Code 2.1.332，scratchpad 目錄 `claude -p --settings <只含這個 hook 的 json> --allowedTools <該工具>`）：matcher 寫完整 MCP 工具名（`mcp__claude_ai_ClickUp__clickup_get_user`）或 regex（`mcp__claude_ai_ClickUp__clickup_(get_document_pages|update_document_page)`）都會觸發；hook 輸出 `{"hookSpecificOutput":{"hookEventName":"PreToolUse","additionalContext":…}}`、不帶 `permissionDecision` 時工具照常執行（`get_user` 回正常結果；`get_document_pages` 用不存在的 id 回 `Access denied` 錯誤），注入文字在 session jsonl 是 `attachment.type=="hook_additional_context"`、`hookName` 為 `PreToolUse:<工具名>`，模型逐字引出。hook stdin 的 `tool_name` 是完整 MCP 名，另帶 `mcp_server` 欄位；主對話不帶 `agent_id`。`update_document_page` 那一支只有離線測試，未對寫入工具實跑。
- **prompt cache 為 1h TTL**：窗口 C 的 cache_write 全為 1h、5m 為 0。request 間隔 5–60 分的 137 次全部未過期；間隔 >60 分（71–501 分）的 9 次全部整段重寫，cache_write $40.68（含 cache_read 的 request 總額約 $41）。cache 完整重寫合計 11 次、$45.53；ToolSearch 載入 deferred tool 會改 prefix 而觸發重寫，2 次、$4.52（$45.53 與 $4.52 都是 request 總額口徑）。
- **subagent 的 prompt cache 是 5 分鐘**（2026-10-10 實測，project-f 2026-10-05 19:00～10-10 21:51 CST 的 session jsonl）：subagent request 的 cache_write 全為 5m（74,533,633 token）、1h 為 0；同期主對話全為 1h（22,773,764 token）、5m 為 0。subagent 相鄰 request 間隔超過 5 分後整段重寫 92 次、cache_write $78（API 等價），間隔中位 9.7 分；前一個工具呼叫是 Bash 的 81 次，其中約 43 次是 sleep／輪詢等背景輸出、24 次是前景測試／build／突變、14 次是 codex-companion（啟發式分類），另 11 次發生在 subagent 交回後被續用；最大一例是一個 verifier 每 10 分醒一次、連等 9 次，該 verifier 共 $24、其中 cache_write $14.8。cache 命中時讀取是輸入價 0.1×，5m 寫入是 1.25×，所以等待切成每次 ≤4 分鐘比一次等 10 分鐘便宜；對應規則（預期超過 4 分鐘的指令切成 ≤4 分鐘的輪詢）在 v4 前寫於 worker 合約規則 7，現只剩 `<REPO>/global/claude/agents/verifier.md` 規則 0。 subagent 內前景單獨 `sleep 30`／`sleep 65` 會被 harness 擋（`sleep 5` 可跑），前景 `until` 迴圈內含短 sleep 可跑；本機 macOS 沒有 `timeout` 指令；Bash 工具的 `timeout` 參數到期不會終止指令，而是把它移到背景（永不結束的 `until` 迴圈要手動 `pkill`）（2026-10-10 verifier 實測）。
- **主對話成本拆解**：69% 是 cache_read；context 中位 344K、P90 770K，>400K 的 request 占 62% 成本；最貴 3 個 session 占 82%；前兩名 context 中位 571K／674K、窗口內未 compact，第三名中位 293K、最大 494K、compact 1 次。連續唯讀工具 request（每段第一個以外）369 個、$84.45＝23.8%。subagent 回報中位 5.2K 字，全文留在主對話 context、每輪重讀，占位估 $72.19（20.4%，估算值）。
- **窗口 D：compact 提醒規則沒有執行**（原文）：「2026-10-03 窗口 D：量測提醒 0 次執行，實際 4 次 compact 全由使用者發起，見 `../docs/reviews/worker-sonnet55-trial-2026-09.md`「窗口 D 量測」」。窗口 C 離開 >1h 後 cache 整段重寫的「9 次 $41」見上方 prompt cache 那條。
- **回報字數上限無效**（原文）：「回報全文會留在主對話 context、之後每個 request 重讀（2026-10-01 窗口 C 回報中位 5.2K 字，占位約主對話成本 20%），所以長度靠兩道結構收住，不靠字數上限（窗口 D：brief 寫 2,000 字上限的 23 份回報全部超過，見 `../docs/reviews/worker-sonnet55-trial-2026-09.md`「窗口 D 量測」）：brief 的回報格式只列 controller 下一步決策要用的欄位；欄位以外的內容一律落檔附路徑。」5.2K／20.4% 的算法見上方成本拆解那條。
- **主對話每次工具呼叫都重讀整個 context**（該條已日落；原文，僅更新指向）：「主對話**每一次工具呼叫都是一次完整 context 重讀**，成本隨 context 線性放大：read-back 併成一次 Bash（`git status`＋`rev-parse`＋`diff --stat` 同一則），多檔閱讀與掃 repo 依 `docs/dispatch.md` §3 的旁支查詢派出、只拿結論，不在主對話逐檔 `sed`／`cat`（2026-09-18 實測主對話成本 74% 是 cache 重讀，見 `../docs/reviews/dispatch-cost-review-2026-09-17.md`「2026-09-18 更正」；2026-10-01 窗口 C：主對話 69% 是 cache 重讀，連續唯讀工具 request 占 23.8%，見 `../docs/harness-facts.md`「主對話 context 大小怎麼量、cache 何時過期」）。」日落依據：連續唯讀工具 request 占比窗口 C 23.8%（369 筆）→ 窗口 D 25.5%（571 筆），規則生效期間沒有改善（`../docs/reviews/worker-sonnet55-trial-2026-09.md`「窗口 D 量測」的「規則三：read-back 併批」）；74% 的口徑與機制見 `../docs/reviews/dispatch-cost-review-2026-09-17.md`「2026-09-18 更正」。
- **compact 模擬（窗口 C，不能拿來決定換手門檻）**：「context 超過 T 就 compact 到約 90K」，T=200K 上界省 37%、T=300K 上界省 34%。這是上界，沒計 compact 後重建 context 的成本與在途工作風險；窗口 C 有 62% 的成本在 >400K 的 request，2026-12-18～12-25 的窗口沒有 >400K 的 request。計入重建成本的結果見下一條。
- **換手門檻模擬，計入接手重建成本**（2026-12-25，窗口 2026-12-18 20:33～12-25 20:33 +08:00，本機名稱為 `sub-`／`side-` 的工作 session，不含盤點 session 與未照規則命名的 session；成本是 API 等價，單價取自 `usage-review` 的 `pricing.json`，當天與官方價格頁核對一致）：
  - 實測：41 次接手裡有改檔的 22 次，第一次改檔前的中位數是 11 個 request、$2.68，context 已到 236K。只算開場、交接卡、規則、git diff 與前任碰過的檔案（檔名比對，啟發式），接手重建後的 context 中位數約 174K（全部 41 次；有改檔的 22 次是 187K）。接手與 compact 後的前 15 個 request 成本中位數是 $2.62（40 次）對 $2.38（28 次）。
  - 模擬：把同一批工作鏈照不同門檻重播，300K 的重播值與實際成本差 −1%～+4%。門檻降到 200K，重建到 174K 時貴 22%，樂觀假設只重建到 120K 時仍貴 4.9%。300K 不變、另在計畫定案或實作完成時提早換手，重建到 174K 時試過的門檻（150K～280K）都不省錢，重建到 120K 時最多省 $3（約 0.2%）。
  - 「不換手、只靠 auto-compact」在同一份模擬裡：重建到 174K 時比 300K 換手便宜約 4.6%，重建到 120K 時幾乎打平（貴約 0.3%）。模擬沒計 compact 後多出來的重讀，所以這只表示 300K 換手不是成本最低的做法，不足以據此改規則。
  - 模擬的限制：實際換手點設在門檻加 30K（要先做完目前段落），重建後的大小固定、不隨門檻變。
  - 重算的時機：接手重建後的 context 中位數（全部接手的口徑，本次 174K）降到約 90K（模擬中 200K 與 300K 打平的點）、計畫定案後剩餘 request 的中位數（本次 30）超過 80，或 cache read 相對 cache write 的單價變高。
- **未驗證**：compact 時有在途背景 subagent，其回報是否仍正常送達主對話。
- **subagent 寫報告檔會被擋**（2026-10-01，n=2，general-purpose）：用 Write 把報告寫到 scratchpad 時 harness 回「Subagents should return findings as text, not write report files」。觸發條件（[anthropics/claude-code#44657](https://github.com/anthropics/claude-code/issues/44657)，2026-10-01 查證、本機 2.1.286）：Agent 工具派出的 subagent 寫 `.md` 且檔名以 `report`／`summary`／`findings`／`analysis` 開頭（不分大小寫），與路徑、agent 類型無關；server 端開關，無 settings／環境變數可關。worker 改 repo 內其他檔名不受影響。要長產物落檔時，檔名改用不以這四字開頭的名稱（如 `out-<主題>.md`；2026-10-01 使用者同意此做法），或由 controller 從回報文字存檔。

## Codex 的視窗、auto compact 與自己量 context（2026-12-13 實測，codex-cli 0.177.4）

用途：`<REPO>/global/codex/rules/dispatch.md` §1「量主對話 context」的門檻依據。版本更新後重新核對。

- **觸發點**：沒設定時是 model 原始視窗的 90%。`codex-rs/protocol/src/openai_models.rs`（tag `rust-v0.177.4`）的 `auto_compact_token_limit` 回 `context_window * 9 / 10`。rollout 的 `model_context_window` 是原始視窗再乘 `effective_context_window_percent`（95%），所以換算成回報值是 90/95＝18/19，約 94.7%。
- **各 model 的視窗**（rollout 回報值 → 換算的觸發點）：`gpt-5.6-luna`、`gpt-5.6-terra`、`gpt-6.3-astra` 是 258,400 → 244,800；`gpt-6.1-terra` 是 475,000 → 450,000。issue 與旁支 session 固定用 luna，所以原本的 300K 在那裡到不了。
- **實例**：一份 luna 的 rollout 最後一次請求 241,601，接著一段工具輸出進來就出現 `compacted`。判斷時計入還沒送出的工具輸出，所以 rollout 裡看到的最後一個數字會比觸發點低。
- **可以設定**：`model_auto_compact_token_limit` 只能往下調，程式取它與 90% 兩者較小的；`model_context_window` 可覆寫視窗。本系統不設這兩個鍵。
- **成長速度**：取樣四份 luna rollout（當天三個工作 session，加下一條的換手實跑），用量過視窗一半之後，連續 5 次請求最多長 32,395，連續 10 次最多 63,728，兩個最大值都來自換手實跑。門檻（75%）到觸發點約 51,000，所以每 5 次量一次來得及，每 10 次可能來不及。這是取樣，不是上限。
- **換手實跑**（codex-cli 0.177.4，luna／max，預設視窗，n=1）：session 在 phase 交界量到 `used` 211,599、`handoff` 為 `true`，寫了交接卡、在 Orca 開了接手 session。之後它每 30 秒輪詢接手 session，用量漲到 235,043 才收工，沒有 `compacted`，但離觸發點不到 10,000。規則因此加上「送達確認後就結束這一輪」。
- **改規則後重跑**（同版本與 model，用 `-c model_context_window=140000` 縮小視窗，n=1）：回報視窗 133,000、門檻 99,750、觸發點 126,000。session 在 phase 中途量了兩次，第二次 `used` 95,368、`handoff` 還是 `false`，它判斷剩下的檔讀不完，提早寫交接卡換手；所以這次只證明中途會量、送達後會收工（最高 113,239，沒有 `compacted`），不證明到門檻才觸發。它在 Orca 內用了 `create_thread` 而不是開 Orca 分頁，不符 `dispatch.md`「Codex 頂層 session」第 3 步；規則之後補了指向該節的一句，補完沒有再實跑。
- **兩次實跑的前提**：brief 都明寫開工前先讀 `dispatch.md` §1。被 compact 的那個 session 用量到約 164K 才第一次讀這份規則；沒讀或太晚讀時，門檻改對了也不會觸發，Codex 端沒有 hook 補這一段。

## 被問到 model／effort 時怎麼答

> 這段服務的是「使用者問起時怎麼答」這個罕見場景，不是每個 session 都要的；判準（報呼叫參數、註明 runtime 未驗證）在 `<REPO>/docs/dispatch.md` §3「派工合約與回報」，本節只是細節。2026-10-09 改寫 effort 那句（見句內更正註記）。

被問到 model／effort 時報**呼叫時指定的參數**——那是你自述得出的。**本制度不稽核 subagent 實際跑在哪個 model**：runtime model ID 只能在派工 prompt 裡事前要求 subagent 自報，事後補問不到，而每次派工都加那段話的成本高過它的價值。所以被問時答「呼叫參數是 X，runtime 未驗證」，不要改口說已驗證。effort：呼叫時帶了 `effort` 參數就報該值；沒帶時，有 `~/.claude/agents/<角色>.md` 的角色引其 frontmatter 標「宣告值」，其餘寫「未指定，依 session 設定」；要確認實際值可在 subagent 內跑 `echo $CLAUDE_EFFORT`（2026-10-09 更正：原文寫「Agent 工具沒有 effort 參數、也無法 runtime 自報」，已不成立，見本檔開頭「沒有 frontmatter effort 的 subagent」）；外部模型（`codex:codex-rescue`）model／effort 都寫「不適用」。報制度出處要指得出是 `<REPO>/docs/dispatch.md` 的 §1、§6 或 §5 的哪一條，「範圍明確」這類自由心證不算。

## 常駐內容對 subagent 的可見性、`paths` frontmatter、hook 注入（2026-09-20 實測）

> 實測環境：Claude Code 2.1.278、Windows `FatJohn-PC`，在 scratchpad 臨時專案跑 `claude -p --output-format json`，用帶編號的哨兵字串問模型「context 裡有沒有」。用途：單機事實放 `<REPO>/global/shared/hosts/<key>.md`、經全域入口匯入，而不進常駐規則的依據。Mac 端只補測了匯入與 token 校準（見下方「Mac 補測」），2026-10-17 另補測主表 `general-purpose` 與 `Explore` 兩欄（見下方「Mac 補測可見性」），其餘未在 Mac 實測。

| 內容 | 主對話 | `general-purpose`／`worker`（`~/.claude/agents/` 自訂 agent） | `Explore`／`Plan` |
|---|---|---|---|
| 全域 `CLAUDE.md`、`~/.claude/rules/*.md`、專案 `CLAUDE.md`、專案 `.claude/rules/*.md` | ✅ | ✅（同一個 `<system-reminder>` 區塊；**每派一個就再付一次**） | ❌ 完全沒有（連三條鐵律都沒有） |
| `CLAUDE.md` 的 `@./x.md`、`@~/…/x.md` 匯入 | ✅ launch 時展開 | ✅ | ❌ |
| SessionStart hook 的 stdout／JSON `additionalContext` | ✅（獨立 system 訊息，排在 rules 那批之後、第一則 user message 之前） | ❌ | ❌ |
| SubagentStart hook 的 JSON `additionalContext` | — | ✅ | ✅（文件未列此事件支援 `additionalContext`，實測可用） |

- controller 路由卡（`<REPO>/global/claude/route-card.md`）：主對話 ✅（經 SessionStart hook）、自訂 agent／general-purpose ❌、Explore／Plan ❌（hook 到位後的實測見下節「controller 專用規則分流」）。
- `@import` **缺檔靜默略過**，沒有任何錯誤或提示——靠匯入撐的內容要配哨兵句（全域入口的 Bootstrap 段就是）。`@~/` 家目錄路徑在 Windows 也能展開。
- `.claude/rules/*.md` 的 `paths` frontmatter：glob 只相對專案根目錄比對（`paths: ["C:/Users/**"]` 在 Read 了 `C:\Users\…\src\a.ts` 之後仍不載入）；觸發時機是 **Read 工具讀到符合檔之後**（以「Contents of …\cond.md」訊息附在 Read 結果後），不是 session 開頭，Bash `cat` 不算；`paths: ["**"]` 反而 launch 就載入（等同無條件，原因未查）。**做不了機器分流。**
- `claude -p` 會跑 SessionStart hook；Windows 上 shell-form hook 用 Git Bash 執行（hook 內 `uname -s` 回 `MINGW64_NT`）。
- token 校準：重構前的跨機器規則檔（拆成 `global/shared/hosts/<key>.md` 之前）4,317 bytes 實測 2,083 tokens，**2.07 bytes/token**（中英混排；`claude -p` 預設模型 claude-opus-5）。這台機器空目錄 session 的固定 prompt 是 54,359 tokens，同一批內重跑數字相同。
- 拆分前後的實測（`CLAUDE_CONFIG_DIR` 指到兩個只含 CLAUDE.md＋rules 的隔離設定目錄，背靠背跑）：舊形狀 61,198 → 新形狀 60,895，**Windows 端每 session 省 303 tokens**（丟掉 Mac 段、加回哨兵與對照表後的淨值）；Mac 端丟的是 Windows 段（≈1,265 tokens），估計淨省 ≈870，**未在 Mac 實測**。同一設定隔幾分鐘重跑會漂 7–8k tokens（fresh config dir 自己長出 plugins 目錄），跨時段的絕對數字不能拿來比，只能比背靠背那組。
- **Mac 補測（2026-09-20，`xushengzhedeMacBook-Pro.local`，`claude -p --model sonnet --output-format json`，scratchpad 空目錄背靠背）**：`@~/.claude/host-facts.md` 匯入在 Mac 成立——symlink 建立前問「有沒有『# 本機事實：』標題」回「無」、建立後引出標題；prompt 56,284 → 56,894，`global/shared/hosts/macos.md` 1,185 bytes＝610 tokens（**1.94 bytes/token**）。拆分那個 commit 合進來時 Mac 端沒有裝 `host-facts.md`，當天 14:17 之後的 Mac session 都沒有本機事實，是事後 review 才發現的——**改安裝清單的 commit，另一台機器要等人去裝才生效**。
- 同日常駐 bytes 帳（重構前的全域 `CLAUDE.md`、環境規則檔、跨機器規則檔與 host-facts；`git show <rev>:<file> | wc -c`）：當天第一個 commit 之前 11,631 → 拆分前 13,982（同日 `1673f4d` 把跨機器規則檔從 2,615 加到 4,317）→ 拆分後 Mac 12,324／Windows 13,389 → 同日再精簡 CLAUDE.md（刪掉與 `global/shared/hosts/windows.md` 重複的 Windows 專屬 ⚠️ 段、縮檔頭與段標題，4,792 → 3,959）後 Mac 11,491／Windows 12,599 → 第二輪（CLAUDE.md 常駐檔索引列併成一句、只留「用到才讀」表，3,959 → 3,104；`global/shared/hosts/macos.md` 1,185 → 1,106）後 Mac 10,557／Windows 11,744。**上面「省 303／≈870 tokens」是對拆分前那個當天才長大的基準算的**；對當天開頭算，Mac −1,074 bytes、Windows +113 bytes（Windows 多的是新增的 448／複本安裝事實）。
- `claude -p --allowed-tools "" '<prompt>'` 會把 prompt 吃進 `--allowed-tools`（可變長參數）而報 `Input must be provided`；prompt 用 stdin（`echo … | claude -p …`）或 `<<<`，或把 `--allowed-tools ""` 放在 prompt 之後。
- 附帶：`<REPO>/docs/dispatch.md` §3「派工合約與回報」的「subagent 也會讀到全域規則」只對 general-purpose／worker 成立，Explore／Plan 不成立，該句只指 general-purpose／worker（issue #3）。
- **Mac 補測可見性（2026-10-17，`xushengzhedeMacBook-Pro.local`，scratchpad 空目錄 `claude -p --model sonnet`，主對話派 `Explore` 與 `general-purpose` 各問一次、不准用工具）**：問「有沒有標題含『三條鐵律』的段落」「有沒有以『# 20 — 判斷準則』開頭的內容」「有沒有以『# 本機事實：』開頭的內容」，general-purpose 三題皆「有」且引出 `## 三條鐵律（隨時生效）`，Explore 三題皆「沒有」。上表第一列（全域與專案 `CLAUDE.md`／rules）與 `@import` 那列的 Explore 欄在 Mac 成立；hook 注入各列未在 Mac 重測。

## controller 專用規則分流（2026-10-12 實測，Mac `xushengzhedeMacBook-Pro.local`，Claude Code 2.1.296）

- 量測方法：scratchpad 臨時專案（含專案 CLAUDE.md、`.claude/rules/`、自訂 agent），`claude -p --model sonnet` 派自訂 agent，問哨兵字串並 grep subagent transcript 的注入標記。
- `omitClaudeMd: true`（subagent frontmatter，文件說需 2.1.271+）：transcript 內全域 CLAUDE.md、`~/.claude/rules/` 內的規則檔、host-facts 匯入、專案 CLAUDE.md、專案 `.claude/rules/`、harness 的語言設定段全部 0 命中（對照組全有）；首個 request `cache_creation_input_tokens` 對照組 19,790、omit 1,242（claude-sonnet-5-5）。結論：全有或全無，會連專案規格與語言設定一起丟，不採用。實際專案 CLAUDE.md 的量級：project-a 15,356 bytes、另一公司專案 49,532 bytes。
- `brief-writer` 也不用 `omitClaudeMd`（2026-12-26 對照，Claude Code 2.1.358，`claude -p --agents` 派 Sonnet 5.6／medium，兩張舊票各跑一次）：首個 request 的 context 由 25,559 降到 7,947、34,267 降到 8,299，但整次成本只由 $0.29 降到 $0.25、$0.42 降到 $0.39；省的那份把讀的 commit 記錯（寫成該 clone 的 `origin/main`，實際讀的是派工指定的 commit），也漏掉「改 `settings.json` 要先授權」。各一次，不是通則。
- agent frontmatter 的 `hooks: SubagentStart`（JSON `additionalContext`）實測**沒有**注入（0 命中）；要對 subagent 注入仍只有 settings 層 SubagentStart hook（上表）。
- 近 7 天（2026-10-05～10-12）本機：subagent transcript 984 個，876 個帶全套注入，累計 assistant turn 63,930；Agent 工具派工計數（主對話 jsonl grep `subagent_type`，可能含重複）verifier 646、worker 622、general-purpose 312、Explore 114、Plan 104、codex-rescue 98、worker-opus 78。
- 採用方案：controller 專用的路由卡（`<REPO>/global/claude/route-card.md`）由 SessionStart hook（無 matcher）以 stdout 注入主對話，完整派工細節在 `docs/dispatch.md` 按需讀；subagent 的原生繼承不動。官方文件（hooks.md「SessionStart」、hooks-guide.md「Re-inject context after compaction」）寫 compaction 後會重跑 `compact` 來源的 SessionStart hook 並把輸出加進 compacted context，較早注入的內容只會被摘要。本機核對（2026-12-25，主力 Mac，`~/.claude/projects/*/*.jsonl`）：298 次 `compact_boundary` 前後都有 `SessionStart:compact` 的 `hook_success` 且內容含 `route-card.md`；另以 `claude -p` 帶盤點名稱、只掛這支 hook、`--resume` 送 `/compact`，下一輪模型能逐字引出 compact 後注入的那一段（Claude Code 2.1.358）。compact 前掛的背景 Bash，compact 後仍送達完成通知（同一批 transcript 裡有多筆 `issue-status.py`）。subagent 自己 auto-compact 時也會跑 `SessionStart:compact`（看過一例），路由卡會進到那個 subagent；stdin 是否帶 `agent_id` 是照官方文件的共用欄位，沒有實測。Codex 有 `SessionStart` hook，但本系統沒有採用（見 `docs/design/mechanism.md`「Codex 端的對照」），`global/codex/rules/` 不分流。
- hook 登記後實測（同日，settings.json 追加 `bash "$HOME/.claude/hooks/controller-context.sh"`，scratchpad 專案 `claude -p --model sonnet`）：主對話 transcript 以 `attachment`（`hook_success`）收到以 `# Contents of ` 開頭的注入（hook 輸出的第一行，量測當時注入的是重構前的 controller 專用規則檔），模型能逐字引出該行與其後的檔案標題；派出的自訂 agent transcript 對該標頭 0 命中、對全域 CLAUDE.md 注入 1 命中（原生繼承未受影響）；自訂 agent 首個 request `cache_creation_input_tokens` 由搬移前 19,790 降到 11,402。fresh verifier 獨立重建 probe 專案得到相同結果。
- **上線後現場量測（2026-10-16，`.claude/skills/usage-review` 對本機 jsonl，subagent 首個 request 的 ctx 中位數）**：worker 10-12 33,588 → 10-13 26,299、verifier 34,549 → 25,338、general-purpose 49,304 → 41,081，同一專案（project-f）worker＋verifier 34,229 → 24,523；不繼承 rules 的 Explore 同期 14,425 → 15,173 沒動，排除其他來源。10-10 另有一個全類型都降約 5K 的台階（Explore 20,674 → 16,823），那是當日 plugin 整理，不是分流。以 9,000 tokens／request 乘上分流後 4 天 460 個繼承 rules 的 subagent 共 15,896 個 request 的 5m cache write／read 價格估算，約 $10.5／天（$73／週，API 表價等價）。

## 常用 subagent 類型（`subagent_type`）

> harness 每 session 已注入 agent 清單與描述，`docs/dispatch.md` 不重列；別處沒有而需常駐的事實（general-purpose 是升級車道、verifier 顯式 opus、simplify 是 skill、codex-rescue 的定位）在 `<REPO>/docs/dispatch.md` §3「派工合約與回報」。以下沿用重構前的原文，文中的 §N 已改成 `docs/dispatch.md` 的對應章節。

**常用 subagent 類型**（`subagent_type`）：
- `Explore`——唯讀搜索，掃 repo、找檔案、答「哪裡有 X」。不能改檔。
- `Plan`——出實作計畫、架構取捨。
- `general-purpose`——全工具；v4 起只用於 fresh `code-review` 與要落檔的查詢，顯式指定 model。實作不派 subagent（controller 自做）。
- 本系統自帶 `verifier`（獨立驗收）與 `brief-writer`（替盤點 session 寫 brief 草稿）；派工前讀 `~/.claude/agents/verifier.md` 合約。verifier 顯式 `model: opus`，升 fable 見 `<REPO>/docs/dispatch.md` §1「驗證不自驗」。`worker` 於 v4（2026-10-29）日落。
- 簡化整理剛改過的程式碼——用內建 `simplify` skill（它是 skill，不是 subagent）。
- `codex:codex-rescue`——外部模型（GPT 系，Codex 訂閱，不占 Claude 配額），備用車道，只在使用者當次要外部第二意見或整包委派時用，制度不主動派（`<REPO>/docs/dispatch.md` §3）。
- Explore／Plan 的角色系統指示禁止建立或寫入任何檔案（含 `/tmp`、scratchpad、heredoc 重導向）：2026-10-12 以 Explore（haiku）探針要求用 heredoc 寫 scratchpad 一個檔，agent 回「系統指示明確禁止…未執行」，沒有嘗試繞過；Plan 的角色指示在 claude 2.1.296 binary 的 strings 可見同款條文（READ-ONLY planning task、禁止建 /tmp 檔、禁止 `>`／`>>`／heredoc）。要落檔派 general-purpose；Explore／Plan 的回報長度只能靠 brief 的回報欄位控（`<REPO>/docs/dispatch.md` §3「派工合約與回報」）。
- Explore／Plan 沒有 Agent 工具（2026-10-17，Claude Code 2.1.301）：harness 注入主對話的 agent 類型清單把兩者的工具寫成「All tools except Agent, Artifact, …, Edit, Write, NotebookEdit」，所以它們無法再派 subagent；同版 binary 的 strings 也可見兩者的 `disallowedTools` 含 `Agent`（minify 過，只當旁證）。

## 固定注入：plugin／MCP／skill 清單

> 症狀說明與「為什麼不列舉」的理由放在這裡，不放常駐入口。

**症狀**：plugin 與 MCP server 每 session 注入工具清單、skill 描述與絕對化指令；skill 清單本身就是固定成本，跟用不用得到無關。（當下啟用了哪些 plugin 一律現查 `~/.claude/settings.json` 的 `enabledPlugins`，此處刻意不列舉——列了就會過時，而過時的清單比沒有清單更糟。）

deferred MCP 工具只注入名稱——與任務無關的 schema 不要主動 ToolSearch。

**實測常駐量（2026-10-16，Mac `xushengzhedeMacBook-Pro.local`；原始輸出在當次 session 的 scratchpad，未入 repo）**：量法是比首個 request 的 `cache_creation_input_tokens`＋`cache_read_input_tokens`，用 `claude -p --settings '{"enabledPlugins":{…:false}}'` 切換變因，跑前 `env -u` 清掉 `CLAUDE*` 環境變數。

| 情境 | 首個 request tokens |
|---|---|
| scratchpad 空目錄 `claude -p --model sonnet` | 34,185 |
| 同上，全部 plugin 關閉 | 30,380 |
| 同日互動 session | 62,396 |

- plugin（skill 描述＋hook 注入）合計約 3.8K；單一 plugin 落在 ±1K 雜訊內，remember plugin 的 hook 內容每次不同。
- 互動 session 比 `-p` 多約 28K，來源是 claude.ai connector 的 MCP 工具定義、互動專用工具與 auto memory 索引；這 28K 未再逐類拆開。
- rules 那一層看本檔「controller 專用規則分流」：自訂 agent 首個 request 在 `omitClaudeMd` 下 1,242、全套繼承 19,790、分流後 11,402，差額是 `omitClaudeMd` 會丟掉的全部內容：全域 `CLAUDE.md`＋`rules/`＋匯入＋harness 語言設定段，加上該 probe 專案自帶的專案 `CLAUDE.md` 與 `.claude/rules/`。所以它高於全域 rules 層的實際成本，不能整個當成「拆 rules 能省多少」的基準。
- 同期 30 天 MCP 呼叫數：ClickUp 7,852、Claude Docs 4,784、context7 139，都不是停用候選。檔案 bytes 下降不等於上表數字下降，精簡提案要用同一量法前後比。
