# 運作機制：哪些東西在什麼時刻生效、各裝在哪

<!-- 型別：說明 -->

> 本檔回答「Claude Code 跑起來時，本系統的哪些部分在哪個時刻進入 context 或攔截工具呼叫，它們分別由 repo 的檔案還是本機的 `settings.json` 承載，少了會長什麼樣」。安裝步驟在 `docs/install.md`，逐檔用途在 `docs/repo-layout.md`，量測數字在 `docs/harness-facts.md`，本檔只講機制與邊界。

## 兩半承載：repo 檔與 settings.json

系統由兩半組成，缺任一半都不會報錯，只會靜默退化。

| 承載 | 內容 | 誰管 | 改了怎麼生效 |
|---|---|---|---|
| repo 檔（symlink 進 `~/.claude`、`~/.agents`、`~/.codex`） | 入口、host facts、judgment、路由卡、agent 合約、rubrics、skills、hook **腳本**、ripgreprc、選配的 Codex compact hook | 本 repo，`git` 版控 | symlink 版改 repo 即時生效；複本版要跑 `agl update`（或重跑 `scripts/sync-profile.py --apply --update`） |
| `~/.claude/settings.json`／`~/.codex/hooks.json` | hook **登記**（哪個事件跑哪支腳本）；Claude 另有 `language`、`env.RIPGREP_CONFIG_PATH`、permissions、`model`／`effortLevel`、statusline、plugins | 本機手動；repo 只提供 Claude 的片段與兩平台 `docs/install.md` 的追加說明 | 新開的 session 生效 |

hook 是最容易只裝一半的部分：腳本在 `~/.claude/hooks/` 連上了，但 `settings.json` 沒有對應的 hook 元素，腳本永遠不會被叫到；反過來，`settings.json` 登記了而腳本缺檔，Claude Code 只在 transcript 留一則 hook error、session 照常跑。

## 五個時刻

| 時刻 | 進入什麼 | 承載 | 失效形狀 |
|---|---|---|---|
| session 啟動 | `~/.claude/CLAUDE.md`（含 `@~/.claude/host-facts.md` 匯入）、`~/.claude/rules/judgment.md`、回覆語言 | repo 檔＋`settings.json` 的 `language` | `@import` 缺檔靜默略過；`language` 漏設回預設語言 |
| session 啟動（只有主對話） | controller 路由卡 `~/.claude/route-card.md`，由 `hooks/controller-context.sh` 以 SessionStart hook 的 stdout 注入 | 腳本在 repo、登記在 `settings.json` `hooks.SessionStart` | context 裡沒有以 `# Contents of ` 開頭、含 `route-card.md` 的注入；主對話照常跑但沒有派工路由 |
| 每次工具呼叫 | PreToolUse hook（下節七支）＋ `permissions` 規則 | 腳本在 repo、登記在 `settings.json` `hooks.PreToolUse` | 本該被擋的呼叫直接執行，沒有任何提示 |
| 每次工具呼叫之後（只有主對話） | `context-size-nudge.sh` 量主對話 context，跨過 300K 時注入一句提醒：一般 session 交接，盤點 session 留在原分頁 | 腳本在 repo、登記在 `settings.json` `hooks.PostToolUse` | context 一路長過 300K 都沒有提醒，沒有其他訊號 |
| 派 subagent | `~/.claude/agents/verifier.md` 合約進該 subagent 的 context；`general-purpose`／自訂 agent 繼承全域 `CLAUDE.md` 與 `rules/`，不繼承路由卡；`Explore`／`Plan` 兩者都不繼承 | repo 檔 | 可用 agent 清單裡沒有 `verifier`，Agent 工具報 unknown agent type |
| skill 觸發 | `~/.claude/skills/<name>/SKILL.md`，description 與任務比對到才載入 | repo 檔 | skill 清單沒有該名字；或清單有、但 controller 沒載就照自己的印象做（issue session 旗標事故就是這個形狀，見下節） |

## hooks：各補一條靠自律會漏的規則

| hook | 事件／matcher | 做什麼 | 補的是哪條規則 | 離線測試 |
|---|---|---|---|---|
| `controller-context.sh` | `SessionStart`（無 matcher） | 把路由卡印到 stdout，注入主對話；盤點 session compact 之後另加一段「先重讀交接卡與票佇列檔」，並從 transcript 逐字列出寫卡之後使用者說的話；另往 `CLAUDE_ENV_FILE` 寫一行，拿掉 Bash 工具（zsh）的使用者 alias、放寬 glob | 路由卡只給 controller，subagent 不付這份 context（`docs/harness-facts.md`「controller 專用規則分流」） | `tests/test-controller-context.sh` |
| `block-ci-edit.sh` | `PreToolUse`，`Edit\|Write\|MultiEdit\|NotebookEdit` | 主對話（stdin 沒有 `agent_id`）改 `.github/workflows`／`.github/actions` 時 exit 2 | `docs/dispatch.md` §3「派工合約與回報」：CI／release 設定不靜默自改，先給使用者看 diff | `tests/test-block-ci-edit.sh` |
| `allow-git-c-projects.sh` | `PreToolUse`，`Bash` | 嚴格形狀的 `git -C <projects 下路徑> worktree remove`／`branch -D`／`push`（指令裡不帶強制、刪除 refspec 與其他 option），以及 `status`、`diff`、`log`、`show`、`rev-parse`、`rev-list`、`merge-base`、`ls-files`、`fetch`、`add`、`commit`（旗標限逐子命令清單）回 allow，其餘不表態 | 替代會觸發 Claude Code 警告的 `Bash(git -C * …)` wildcard 規則 | `tests/test-allow-git-c-projects.sh` |
| `require-issue-session-model.sh` | `PreToolUse`，`Bash` | `orca worktree create`／`orca agent launch` 帶 `--agent claude`，`claude -w`（含 `--command "claude -w …"`），或 `orca terminal create --command` 起帶 `-n`／`--name` 的 `claude`，卻缺 `--model` 或 `--effort` 時 exit 2 | worktree-session `references/cli.md`「盤點 session 與 issue session」：issue session 一律帶固定旗標，不隨主對話預設 | `tests/test-require-issue-session-model.sh` |
| `block-adhoc-simulator.sh` | `PreToolUse`，`Bash` | 跑 `simctl create`／`clone`、`avdmanager create avd`、`flutter emulators --create`、`android emulator create` 時 exit 2；前面加 `SIM_ALLOW_CREATE=1` 放行 | mobile-simulator skill「開」：不自己建模擬器，用 `sim.sh` | `tests/test-block-adhoc-simulator.sh` |
| `block-gh-private-names.sh` | `PreToolUse`，`Bash` | 在任何目錄用 `gh` 寫 issue、PR、留言或 review 到本 repo 時（名單取自本 repo clone 的 `privateNames.file`，沒設就不檢查），標題或內文含名單裡的真名、或執行前讀不到內文就 exit 2 | `maintain-guideline` §3：公開 repo 不寫非公開專案真名；commit 閘門看不到 `gh` 送出的內文 | `tests/test-block-gh-private-names.sh` |
| `context-size-nudge.sh` | `PostToolUse`（無 matcher） | 主對話（stdin 沒有 `agent_id`）context 到 300K 時以 `additionalContext` 注入一句交接提醒，每跨一個 100K 級距一次 | `docs/dispatch.md` §6「主對話 context 管理」：≥300K 且還有未做的 phase 就寫交接卡、開新 session；盤點 session 寫好佇列檔與交接卡、留在原分頁 | `tests/test-context-size-nudge.sh` |
| `clickup-doc-nudge.sh` | `PreToolUse`，`mcp__claude_ai_ClickUp__clickup_(get_document_pages\|update_document_page)` | 主對話（stdin 沒有 `agent_id`）讀頁、寫頁時以 `additionalContext` 注入一句省 context 的做法 | 沒有對應的文字規則，提醒內容只在腳本裡（2026-11-27 量測：主對話 ClickUp 單頁 3 萬多字元、寫後整頁讀回造成 context 大跳躍） | `tests/test-clickup-doc-nudge.sh` |
| `brief-writer-nudge.sh` | `PreToolUse`，`Bash\|mcp__claude_ai_ClickUp__clickup_get_task` | 盤點 session 讀票（ClickUp `get_task`、`gh issue view`）時以 `additionalContext` 提醒寫 brief 要派 `brief-writer`，同一個 session 20 分鐘一次 | worktree-session §2「brief 草稿」：不為了寫 brief 去讀票或 source（2026-12-26～2027-01-01 量測：brief-writer 寫 15 份，盤點 session 自己寫約 100 份） | `tests/test-brief-writer-nudge.sh` |
| `memory-size-nudge.sh` | `PostToolUse`，`Write\|Edit\|MultiEdit` | Write／Edit 到 `MEMORY.md` 後，達 20,000 bytes 或 160 行時以 `additionalContext` 注入一句整理提醒 | `docs/design/memory-layers.md`「auto-memory 的整理」：索引到門檻就整理；寫記憶的 session 在其他專案沒有別的入口讀到這一節 | `tests/test-memory-size-nudge.sh` |

各支的性質：

- `context-size-nudge.sh`、`clickup-doc-nudge.sh`、`brief-writer-nudge.sh`、`memory-size-nudge.sh` 只注入提醒、不擋工具；`jq` 不在 PATH 或 stdin 不是 JSON 時 exit 1、不提醒。

- 四支擋板（`block-ci-edit.sh`、`require-issue-session-model.sh`、`block-adhoc-simulator.sh`、`block-gh-private-names.sh`）只擋，不改寫指令；exit 2 的 stderr 訊息會回到模型，裡面寫著規則出處與正確寫法。
- 七支 PreToolUse hook 都 fail-open：`jq` 不在 PATH 或 stdin 不是 JSON 時（`block-gh-private-names.sh` 不用 `jq`，是缺 `python3` 與 `python` 或檢查腳本出錯時；`require-issue-session-model.sh` 另含 `awk` 執行失敗，`block-adhoc-simulator.sh` 另含缺 `perl`）exit 1、不擋也不放行，transcript 看得到 `INACTIVE`／`did not run`。裝完要跑一次離線測試，不能只看檔案存在。
- `require-issue-session-model.sh` 以整條 Bash 指令為單位：任一段命中就整條不放行，前面已經寫好的其他步驟也不會跑；補旗標後整條重送。`--agent claude` 與 `claude -w` 兩種形狀是字面比對，heredoc 或字串裡出現同形狀的文字也會被擋（例如 `rg -n "orca worktree create|claude -w" docs` 的 `|` 會被當成分段），寫文件時用 Write／Edit 工具落地，不經 Bash。`orca terminal create --command "claude -n …"` 這個形狀照 shell 的引號規則拆字，引號參數、註解、heredoc 裡的同形狀文字不算；看不到、會放行的寫法至少有：指令藏在變數裡（`--command "$CMD"`）、再包一層 `bash -c`、`orca` 前面有 `timeout 30` 這類前綴指令或重導向、值寫成 `$'…'`、同一條指令前面有 `1 << 3` 這種算術位移。
- `controller-context.sh` 寫 `CLAUDE_ENV_FILE` 失敗（變數不存在、不可寫）時靜默略過，卡片照印；判定訊號是 Bash 工具裡 `alias | wc -l` 不是 `0`。
- `controller-context.sh` 印卡片不用 `jq`，卡片缺檔時靜默 exit 0、無輸出；唯一的判定訊號是 context 裡有沒有那行注入。compact 後的盤點 session 那一段要用 `jq`，沒有就只印卡片；stdin 有 `agent_id`（subagent 自己 compact）也只印卡片。
- 同一支 hook 的「寫卡之後使用者說的話」讀 transcript 的內部欄位（`origin.kind`、`promptSource`、`queued_command` attachment、AskUserQuestion 對應的 `tool_result`、`parentUuid`／`logicalParentUuid`、`isMeta`、`isSidechain`、`compact_boundary`），Claude Code 改版可能讓它失效；整份讀不到或 jq 失敗時整段不印，規則退回只認交接卡。判定訊號：寫卡之後明明說過話，compact 後的注入卻沒有這一段。分不出來的有兩種，都會被列成使用者打的字：別的 session 用 `orca terminal send` 打進分頁的，與沒有被 harness 加上 `<pasted_content>` 標籤的貼上內容；前者靠注入文字要求模型排除轉述，不是機械擋下。標成 human 但認不出形狀的記錄、解析失敗的行、使用者拒絕的工具呼叫會列成 `unreadable`，要求重問，不默默略過。
- `inventory-session-name.sh` 不是 hook、不登記，是 `context-size-nudge.sh`、`controller-context.sh` 與 `brief-writer-nudge.sh` 共用的查詢：用 session id 從 `~/.claude/sessions/*.json` 查名稱，是盤點格式才印出名稱與它自己的交接卡路徑（`handoff` skill §4「盤點 session 的卡存哪」）。查不到、檔案壞掉、同一個 id 的名稱不一致時，前兩支照一般 session 處理，`brief-writer-nudge.sh` 不提醒。
- `settings.json` 裡還有 Orca 自己登記的 matcher `*` hook（所有事件各一個，指向 `~/.orca/agent-hooks/`），不屬本 repo；追加本系統的 hook 元素時只加、不動它。

為什麼是 hook 不是規則：規則檔都是 advisory context，模型沒載到或沒照做時沒有任何訊號。`docs/install.md`「Claude Code permissions 要和全域邊界 3 對齊」把這條寫成原則：零例外的事交給 hook。

`require-issue-session-model.sh` 的來歷是直接案例。`cli.md` 寫了旗標規定，但 controller 沒載當時的 parallel-dispatch skill（v4 改名 `worktree-session`），照 host facts 一句沒帶旗標的範例起了四個 issue session，全部拿到 `settings.json` 當時的預設 model。hook 上線後，同形狀的指令在主對話 Bash 被擋：已實測（2026-10-27，主力 Mac）。文件裡每個可複製的 `--agent claude` 範例也都帶齊旗標。

## settings.json 裡本系統依賴的欄位

| 欄位 | 值 | 少了會怎樣 |
|---|---|---|
| `language` | `繁體中文台灣用語` | 回覆掉回預設語言；入口不寫語言段，只靠這裡 |
| `env.RIPGREP_CONFIG_PATH` | `~/.claude/ripgreprc` 的絕對路徑 | Bash 的 `rg` 不帶 `--hidden`，judgment §3 殘留掃描漏 `.claude/`、`.github/` |
| `hooks.SessionStart[]` | `controller-context.sh` 元素 | 主對話沒有路由卡；Bash 工具（zsh）會撞使用者 alias、glob 比對不到時整條不跑 |
| `hooks.PreToolUse[]` | `block-ci-edit.sh`、`allow-git-c-projects.sh`、`require-issue-session-model.sh`、`block-adhoc-simulator.sh`、`block-gh-private-names.sh`、`clickup-doc-nudge.sh`、`brief-writer-nudge.sh` 七個元素 | 對應擋板失效、ClickUp 讀寫與盤點 session 寫 brief 沒有提醒，見上表 |
| `hooks.PostToolUse[]` | `context-size-nudge.sh`、`memory-size-nudge.sh` 元素 | 主對話 context 跨 300K 時沒有提醒；auto-memory 索引到整理門檻時沒有提醒 |
| `permissions` | 本 repo 不管理；原則是 allow 只放可判定唯讀的子命令（`docs/install.md`「Claude Code permissions 要和全域邊界 3 對齊」） | 對外或不可逆動作可能不再逐次確認 |
| `model`／`effortLevel` | 本 repo 不管理；是主對話與**任何沒帶 `--model` 的 `claude` 程序**的預設。v4 起 controller 自己實作，預設 opus／medium；簡單任務用 `/model sonnet` 當次切 | 沒帶旗標起的 session 跟著它變；issue session 由 `require-issue-session-model.sh` 保證帶旗標，不受影響 |

model 的優先序由低到高：全域 `settings.json`、專案層 `.claude/settings.local.json`、CLI 的 `--model`／`--effort` 旗標。旗標蓋過所有 settings 層：已實測（2026-10-27，主力 Mac），settings 設 sonnet／high、旗標給 opus／medium 時，init 訊息與 session jsonl 都是 opus／medium。

## 每個座位的 model 在哪設、怎麼選

每個座位的 model 各有一個設定點，互不影響；選法的原則是：預設給該座位常態工作夠用的 model，單一任務需要更強或更便宜時當次切、不改設定。

| 座位 | model／effort | 設定點 | 選法 |
|---|---|---|---|
| 主對話（controller） | `settings.json` 的 `model`／`effortLevel`，可被專案 `.claude/settings.local.json` 與 `/model` 蓋過 | 本機 settings，使用者自選 | v4 起 controller 自己實作，預設 opus／medium（2026-10-29 設定）；簡單任務 `/model sonnet` 當次切，不改 settings |
| issue session（獨立 controller） | `opus`／medium | `orca worktree create` 的 `--model`／`--effort` 旗標，`require-issue-session-model.sh` 保證帶齊 | 固定值，寫在 worktree-session `references/cli.md`；要換值改 `scripts/launch-issue-session.py` 的 `DEFAULT_MODEL`，以及 cli.md、container.md、`docs/install.md` 與 hook 訊息裡的同一個值，hook 只檢查有沒有帶；`opus` 是 alias，解析成哪一版由本機 Claude Code 版本決定（見 `docs/harness-facts.md`「Agent 工具 `model` 參數的 alias 對照」） |
| `verifier` | opus／high（2026-11-18 由 medium 調高） | `global/claude/agents/verifier.md` frontmatter | 派工顯式 `model: opus`、不帶 `effort`；升 fable 要使用者當次同意 |
| `brief-writer` | sonnet／high | `global/claude/agents/brief-writer.md` frontmatter | 派工顯式 `model: sonnet`、不帶 `effort`；只替盤點 session 查票與 source、寫 brief 草稿 |
| `Explore`／`general-purpose` | sonnet／opus | Agent 工具的 `model` 參數，依路由卡 | 查詢型一律 sonnet，controller 當次只判 agent 類型：答案在檔案裡用 `Explore`，要歸納推理或落檔用 `general-purpose`；fresh code-review 一律 opus high（2026-11-18 由 medium 調高；高風險程式碼與使用者回報 bug 2026-12-22 由 fable medium 改過來）；skill 等級參數是 `/code-review medium`，與 agent effort 分開（`docs/dispatch.md` §3） |

改主對話的 model 不影響其他座位：issue session 由 hook 保證帶旗標，subagent 由 frontmatter 與路由卡決定。改 `settings.json` 的 `model` 只會動到主對話與其他沒帶旗標的 `claude` 程序。

## 重建一台機器：兩半各要補齊什麼

| 元件 | repo 來源 | 本機位置 | 已裝的判定訊號 |
|---|---|---|---|
| 入口與 host facts | `global/claude/CLAUDE.md`、`global/shared/hosts/<key>.md` | `~/.claude/CLAUDE.md`、`~/.claude/host-facts.md` | `claude -p` 不准用工具時能引出「# 本機事實：」標題與 hostname（`docs/install.md`「安裝 Claude Code」） |
| judgment | `global/shared/rules/` | `~/.claude/rules/` | `ls ~/.claude/rules/` 只有 `judgment.md`（多一個檔就是 v1 殘留） |
| 路由卡＋SessionStart hook | `global/claude/route-card.md`、`global/claude/hooks/controller-context.sh` | `~/.claude/route-card.md`、`~/.claude/hooks/`＋`settings.json` 元素 | 新 session context 有 `# Contents of …route-card.md` |
| PreToolUse hooks | `global/claude/hooks/*.sh` | `~/.claude/hooks/`＋`settings.json` 七個元素 | 七支離線測試 `failures=0`；主對話 Bash 下 `false && orca worktree create --name probe --agent claude --prompt x` 被 hook 擋下（hook 沒裝時 `false` 讓後段不執行，不會真的開 worktree） |
| PostToolUse hook | `global/claude/hooks/context-size-nudge.sh` | `~/.claude/hooks/`＋`settings.json` `hooks.PostToolUse` 元素 | `tests/test-context-size-nudge.sh` `failures=0` |
| agents、rubrics、skills | `global/claude/agents/`、`global/shared/rubrics/`、`global/shared/skills/` | `~/.claude/agents/`、`~/.claude/rubrics/`、`~/.claude/skills/`、`~/.agents/skills/` | 可用 agent 清單有 `verifier`；skill 清單有六個共用 skill |
| ripgreprc | `global/claude/config/ripgreprc` | `~/.claude/ripgreprc`＋`settings.json` `env` | `tests/test-ripgreprc.sh`；Claude Code 的 Bash 裡 `rg` 不帶 `--hidden` 也搜到隱藏目錄 |
| language | `global/claude/settings.snippets.json` | `settings.json` 頂層 | 回覆是繁體中文 |
| Codex 端 | `global/codex/AGENTS.md`、`global/codex/hooks/*.py`、`global/shared/skills/`、`global/codex/agents/*.toml` | `~/.codex/AGENTS.md`、`~/.codex/hooks/*.py`、`~/.agents/skills/`、`~/.codex/agents/`（TOML 由 `scripts/sync-codex-agents.py` 寫成實體檔） | hook 只有在 `~/.codex/hooks.json` 手動追加並經 `/hooks` 信任後才觸發；TOML 檔 bytes 與 repo 一致；named spawn 實際起得來 |

「本機位置」欄的檔案與目錄由 `docs/install.md` 的主安裝（`agl install`）一次連好，`agl doctor` 檢查有沒有缺。標「＋`settings.json`」的部分全部要手動追加，片段在 `global/claude/settings.snippets.json`；`tests/test_settings_snippets.py` 保證片段、hook 腳本與 `docs/install.md` 的 JSON 區塊三者一致。

## 不在 repo 管轄、但會影響觀感的東西

- **plugins**（`enabledPlugins`）：各自帶 skill 與 hook，與本系統無關；盤點與瘦身見 `docs/reviews/codex-tooling-audit-2026-10.md`。
- **statusline**（ccstatusline）：`model` 欄讀 Claude Code 餵的 status JSON，反映該 session 實際 model；`thinking-effort` 欄沒拿到 status JSON 的 `effort.level`、該 session 又沒跑過 `/effort` 或 `/model` 時，退回顯示 `settings.json` 的 `effortLevel`，不反映 `--effort` 旗標。要確認某個 session 的 effort，看它 jsonl 的 `"effort"` 欄位。
- **Orca**：`settings.json` 的 matcher `*` hooks 與 `~/.orca/` 由 Orca 安裝；issue session 由 `scripts/launch-issue-session.py` 以 `orca worktree create`＋`orca terminal create --command "claude -n … --model … --effort …"` 起頂層 session（送達以 read-back 判定），旗標語意與 read-back 見 `global/shared/skills/worktree-session/references/cli.md`。Orca 另會以 `orca skills install` 把 `orca-cli`／`orchestration`／`computer-use` 三個 skill 裝進 `~/.agents/skills/` 並 symlink 進各 agent 的 skills 資料夾，其 description 會把 worktree 與交接導向 Orca、與本系統 `handoff` skill 撞觸發詞；本系統不依賴它們，主力 Mac 已刪（見 `docs/hosts-detail.md`「Orca 與其他 session 容器」），新機器裝 Orca 後照做。
- **`settings.json` 的 permissions**：安裝後另行 audit，原則見 `docs/install.md`「Claude Code permissions 要和全域邊界 3 對齊」。

## Codex 端的對照

Codex CLI 有 hook 機制。官方文件 [Hooks](https://developers.openai.com/codex/hooks/) 的事件表列了 `SessionStart`、`PreToolUse`、`PostToolUse`、`UserPromptSubmit`、`Stop`、`SubagentStart` 等；`SessionStart` 可用 `source` matcher 分辨 `startup`、`resume`、`clear`、`compact`、`fork`，hook 的 stdout／JSON `additionalContext` 會回到 session context。

主對話觸發 `PostToolUse` 時，選配的 `context-nudge.py` 會讀取 rollout。用量達到換手門檻時，hook 會注入提醒。它與 compact 後的提醒可分開登記，步驟見 [安裝說明](../install.md)。

本系統提供一支選配的 `global/codex/hooks/inventory-session-start.py`：只有 payload 是主對話的 `SessionStart`、`source=compact`，且主 checkout 下存在與精確 `session_id` 對應、marker 正確的 Codex 盤點卡時，才提醒重讀卡片及票佇列檔。它拒絕 subagent、錯卡、缺卡、symlink、路徑逃逸與權限錯誤，並明確提醒舊卡只作線索、舊授權不延續；錯誤時 fail-open，不阻擋 session。腳本由安裝步驟連到 `~/.codex/hooks/`，但同步腳本不碰 `~/.codex/hooks.json`，必須由使用者依 `docs/install.md` 手動追加 `^compact$` 元素並以 `/hooks` review／trust。

`global/codex/rules/` 仍是不分流的按需文字，subagent 與主對話仍照同一份規則；這支 hook 只補 compact 後的機械提醒，不改既有 context threshold、handoff、brief_writer 條件或 Claude 行為。
