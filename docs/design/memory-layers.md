# 記憶機制：各載體收什麼、怎麼整理

> 這些分工只在**寫或讀記憶、交接卡、票佇列檔時**用得到，所以不放每個 session 都會讀到的全域入口。「什麼寫到哪」只寫在本檔；其他檔需要時指過來，不各寫一份。

## 載體

- **自動事件史**：Claude 端由 remember plugin 寫（`now.md`／`recent.md`／`archive.md` 等），用途是續接工作時快速查「上次做到哪」。位置依 plugin 設定：預設在各專案根目錄 `.remember/`，external storage mode 時在 `~/.remember/config.json` 的 `data_dir` 指到的 store、一專案一個 slug 目錄，store 本身是 git repo 時 plugin 會自動 commit／push（本機採哪種見 `global/shared/hosts/<key>.md`）。由 plugin 自動寫，不手寫。Codex 端尚未安裝等價自動時間軸；若需要，第二階段用 Codex hooks 在 `Stop`／`PreCompact` 事件產生摘要。
- **auto-memory（Claude 精選持久記憶）**：Claude Code 內建。目錄是 `~/.claude/projects/<專案slug>/memory/`，或專案設定 `autoMemoryDirectory` 指到的目錄（本機採哪種見 hosts 檔）。`MEMORY.md` 是索引，每個 session 開頭自動載入；主題檔用到才讀。格式（frontmatter、檔名、type）照 Claude Code 內建的記憶指示，本檔不抄，只加下面的分工與整理規則。同一個專案的多個 session（例如各 worktree 的 issue session）可能寫同一個目錄。
- **Codex memories**：`~/.codex/memories/`（`~/.codex/config.toml` 的 `[features] memories = true`），由 Codex 自己產生與合併，全機一份。它不讀 Claude 的 auto-memory，見下面「Codex 不接 Claude 的 auto-memory」。
  - **Chronicle（可選的螢幕脈絡）**：opt-in research preview，用螢幕活動脈絡補充 Codex memories，不新增或取代本節其他載體。它有 rate limit、可能擷取或處理含敏感資訊的畫面，以及畫面內 prompt injection 等風險，因此不預設開啟；啟用前先確認資料邊界與風險承受度。
- **session 交接卡**：兩平台共用 `<REPO>/global/shared/skills/handoff/SKILL.md` §4「session 交接卡」定格式與寫到哪。用途是讓下一個 session 不靠自動記憶也能接上。session 內優先使用平台提供的 plan／task 狀態，不強制在 repo 建 scratchpad。
- **票佇列檔**：一個專案一個檔，每張票一行現況，只有盤點 session 寫。格式、位置與更新時機見 `<REPO>/global/shared/skills/worktree-session/references/queue.md`。
- **repo 文件＝制度層**：跨裝置、可 review，git 是同步機制（本系統即是）。上面幾種多半只在本機或只有一個平台讀得到；要所有 agent 照做的規則寫進 repo。

## 分工：什麼寫到哪

一類資訊只有一個去處。依「寫的時候是哪一列」查表；同一件事兼有兩列的性質時，拆成兩句各寫各的去處。

| 資訊 | 寫到 | 不寫到 |
|---|---|---|
| 1. 使用者的偏好、背景，或使用者對 agent 做法的糾正 | auto-memory（Codex 端是 Codex memories） | 交接卡、佇列檔、repo |
| 2. 某張票被擋在哪、等誰、等使用者回什麼 | 盤點 session：專案有佇列檔寫佇列檔，沒有寫交接卡的「風險／待確認」。issue session：自己的交付檔與交接卡（handoff §4「盤點 session 的卡與票佇列檔」最後一句）。旁支 session 與 subagent：自己的回報 | auto-memory |
| 3. 這個 session 做到一半的動作（未 commit 的改動、在途 subagent、監看、還沒清的 worktree） | 交接卡 | auto-memory、佇列檔 |
| 4. 跨 session 的進行中工作狀態（做到哪、下一步、等誰授權）；屬於某張票的票狀態走第 2 列 | 交接卡 | auto-memory |
| 5. 跨 session 都成立、repo 裡沒有的背景：工作的目標與限制、決定背後的使用者意圖、量測基線、約定的複查日期 | auto-memory，日期寫絕對日期 | 交接卡、佇列檔 |
| 6. 環境 gotcha，依序判、取第一個符合的 | (1) 換一台機器就不會發生：`<REPO>/global/shared/hosts/<key>.md`。(2) 任何機器、任何專案都會踩的除錯或量測陷阱：`<REPO>/docs/debug-environment-first.md`。(3) 其餘（只在某個專案、換機器也會發生）：auto-memory | — |
| 7. 會改變 agent 行為的規則 | repo：跨專案的進本 repo（權限照 `<REPO>/.claude/skills/maintain-guideline/SKILL.md` §1）；單一專案的進該專案的 `CLAUDE.md`／`AGENTS.md`（內容改動先問使用者） | 只寫在 auto-memory 不算數 |

- **第 1 列和第 7 列怎麼分**：使用者說出口的偏好與糾正一律先寫第 1 列。要升成所有 agent（含 Codex、subagent）都照做的規則時另外提案，規則落地後刪掉那則記憶。理由：auto-memory 只有 Claude 主 session 讀得到。
- **第 4 列和第 5 列怎麼分**：做到哪、下一步做什麼寫交接卡；不論做到哪都成立的背景寫 auto-memory。交接卡只承接還沒做完的工作，工作結束後就從卡上移除，所以第 5 列的內容不寫在卡上。
- **第 6 列和第 7 列怎麼分**：環境 gotcha 一律照第 6 列寫，即使它附帶「該怎麼做」；要升成專案規則時照第 1 列的方式另外提案。
- **repo 已經記下的不寫**：merged 的 PR、repo 文件、CHANGELOG、git log 看得到的，三種本機載體都不再寫。
- 自動事件史由 plugin 自動寫，不在這張表裡。

## Codex 不接 Claude 的 auto-memory

結論：不接。Codex 那邊的使用者偏好由 Codex memories 承接；要兩平台都照做的事照上表第 7 列進 repo；跨 session 狀態走交接卡與佇列檔，兩者的格式由兩平台共用的 skill 規定。

實跑證據（2026-12-11，codex-cli 0.174.0）：在本 repo 跑 `codex exec -s read-only`，要它不讀檔、只從 context 抄出一行只存在於這個專案 Claude `MEMORY.md` 的索引行，回答 `NO`。Codex 不會自動讀到 Claude 的 auto-memory。

不接的理由：

- **把 `~/.codex/memories` 指到 Claude 的目錄**：Codex 在那個目錄自己產生 `MEMORY.md`、`memory_summary.md`、`rollout_summaries/`，和 Claude 的索引同名、格式不同。兩個程式會寫同一個檔名。
- **在 Codex 入口加「開場讀 `MEMORY.md`」**：每個 Codex session 多讀最多 25KB；目錄要從各 repo 的 `.claude/settings.local.json` 解出來；內容裡有只對 Claude 成立的工具與做法。換到的只有第 1、5、6 列的專案部分，其中要兩平台都照做的本來就該進 repo。
- **重新評估的時機**：`codex features list` 裡的 `external_agent_memory_import`（2026-12-11 是 `under development`、`false`）變成 stable 時。

## auto-memory 的整理

`MEMORY.md` 只載入前 200 行或 25KB，先到者為準，超過的部分不會載入。內建規則只說錯了就刪；下面補上定期整理。

**門檻**：寫或改記憶之後量一次 `<記憶目錄>/MEMORY.md`：bytes 用 `wc -c < MEMORY.md`，行數用 `awk 'END{print NR}' MEMORY.md`（最後一行沒有換行時 `wc -l` 會少算一行）。達到 20,000 bytes 或 160 行（先到者）就整理，整理到 15,000 bytes 以下且 120 行以下。留約 5KB 給兩次整理之間新增的條目。Claude 端登記了 `global/claude/hooks/memory-size-nudge.sh`（`docs/install.md`「選配：auto-memory 索引整理提醒」）時，Write／Edit 到 `MEMORY.md` 後由它量，到門檻就注入提醒；改門檻兩邊一起改。

**誰、什麼時候**：

- 同一個專案同時只有一個 session 整理。理由：多個 session 寫同一個目錄，大範圍刪改會互相蓋掉。
- 沒有盤點 session 時：量到超過門檻的主 session 在收尾前自己整理。
- 有盤點 session 時：盤點 session 不自己整理，照 `<REPO>/global/shared/skills/worktree-session/SKILL.md` §2 把整理當成改檔工作，寫 brief 起一個 session 專做整理（brief 寫記憶目錄的絕對路徑並指向本節）；前一個整理 session 還沒結束就不再起。
- issue session、旁支 session 與 subagent 不整理（被起來專做整理的那個除外）：可以新增條目，寫完量到超過門檻時在交付檔 `Notes` 或回報寫一行「auto-memory 索引 N bytes／M 行，超過整理門檻」，由盤點 session 起整理 session。

**過期**：條目符合下列任一條就算過期。判不出就不算過期，保留。

1. 內容已經寫進 repo（merged 的 PR、repo 文件、CHANGELOG），而條目沒有 repo 裡沒有的資訊。
2. 描述的工作已經結束（PR 已 merge 或關閉、票已關），條目裡也沒有第 5 列的內容（未到期的複查日期、之後要比對的基線）。PR 狀態用 `gh pr view <n> -R <owner/repo> --json state` 查。
3. 約定的複查日期已過，而且已經有一則較新的條目記下那次複查的結果。
4. 查證後發現是錯的。

**整理步驟**：

1. 刪過期條目：刪主題檔，也刪索引那一行。過期條目裡仍有效的第 5 列句子先搬到相關條目，再刪。
2. 合併同一主題的條目（同一系列的量測、同一件事的多次狀態）成一個主題檔，只留最新結論與仍有效的基線，舊檔刪掉。
3. 索引每行只留連結與一句線索，細節搬進主題檔。
4. 照「門檻」的量法再量一次，確認低於整理後的目標。做完三步仍達不到時，列出索引最長的十行給使用者決定留哪些。
5. 記憶目錄在 git repo 裡時 commit 這個目錄：`git -C <store> add -A <記憶目錄>`，再 `git -C <store> commit -q -m "memory: consolidate <slug>" -- <記憶目錄>`。不 push（全域邊界 3）。

處理只有刪與合併，不搬到封存區：store 是 git repo 時，舊內容在 git log 裡。
