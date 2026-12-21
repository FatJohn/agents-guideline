# 共用 Graphify 圖譜的探索設計

讀者：維護 Codex、Claude Code 工作規則及多 repo 開發環境的人。

型別：說明

**隔離原型，未啟用全域路由。** [專案接入指南](../graphify-local.md)說明如何只在自選 repo 啟用。公開範例只使用合成資料。未登錄的專案沿用一般搜尋。

## 為何裝好 CLI 還不夠

圖譜存放處、掃描根、Agent 啟動目錄和要驗證的 checkout 可以是四個位置。假設圖放在集合根下的 `workspace/graphify-out/`，節點寫的是 `services/auth/src/session.ts`。從同層的 SDK repo 啟動時，沿父目錄找不到 workspace 的說明。從 auth 分支啟動時，直接拼接集合根又會讀到主 checkout。

- [Codex 指令載入](https://developers.openai.com/codex/guides/agents-md/)依全域、專案根至 cwd 順序組合，同層 override 優先。找不到專案根時只查 cwd 的專案指令。同時留意專案指令的讀取預算。
- [Claude Code 記憶載入](https://code.claude.com/docs/en/memory)支援直接讀 AGENTS.md。預設模式下，cwd 或祖先的 CLAUDE.local.md 會讓它優先採用 Claude 指令。須以 /memory 和實際工具事件分別確認載入與採用。
- [Codex skills](https://developers.openai.com/codex/skills/)與 [Claude Code skills](https://code.claude.com/docs/en/skills)都可依描述選用。此安裝將共用 skill 連至 ~/.agents/skills 與 ~/.claude/skills，兩平台入口分開維護。專案 skill 的搜尋受目錄位置限制。描述會占用發現階段的預算，正文按需讀取，清單列出名稱不保證執行。
- [Codex worktree](https://developers.openai.com/codex/app/worktrees/)與 [Claude Code worktree](https://code.claude.com/docs/en/common-workflows)有獨立工作目錄。未追蹤檔與相鄰 repo 的說明不可假定隨行。Orca 在本制度中提供分頁與 checkout，獨立 issue session 重新載入入口。沿用 [worktree-session 的開工流程](../../global/shared/skills/worktree-session/SKILL.md)和 [Codex 派工判斷](../../global/codex/rules/dispatch.md)。

## 官方能力與本機證據

**版本分開判讀。** 原型以 graphifyy 0.9.105 為界。[上游 CLI](https://github.com/Graphify-Labs/graphify/blob/HEAD/graphify/cli.py)的功能可能不同，升版需重跑探針。安裝與更新路徑依同名 Python 模組檢讀，未實測安裝、更新或 MCP。

| 官方機制 | 可沿用的能力 | 邊界 |
|---|---|---|
| [安裝器](https://github.com/Graphify-Labs/graphify/blob/HEAD/graphify/install.py) | graphify install 選平台、安裝 skill，可指定 --platform 或專案範圍。另有 codex install、claude install | 平台命令會寫 AGENTS.md 與 .codex/hooks.json，或 CLAUDE.md 與 Claude hooks。含建圖能力，與手管入口及共用圖權限重疊 |
| Agent hooks | Codex PreToolUse 走 hook-check。Claude PreToolUse 走 hook-guard，compact 可重設提醒。strict 可攔截部分操作 | 本機提示節點掃描上限 24 MiB，大圖只能得到較簡略提醒。讀檔或搜尋不能辨別文案與分析。提醒、時間戳都無法證明這一輪查過 |
| CLI | query 支援 --graph、--seed、--depth、--budget，另有 path、explain、affected。預設位置受 GRAPHIFY_OUT 影響 | 本機 query 預設深度 2、預算 2000，可由 .graphifyrc 改寫。--context 篩邊的 context 欄位，不能當 repo filter。雙向探索後仍要核對呼叫方向 |
| [本機 MCP](https://github.com/Graphify-Labs/graphify/blob/HEAD/graphify/serve.py) | stdio 或 HTTP，含 query_graph、get_node、get_neighbors、shortest_path，可重用行程 | 需另核對 mcp 套件。工具描述、啟動、快取失效、可見路徑與權限都需量測。 [官方代管整合](https://docs.graphify.com/integrations/codex)涉及外部服務，排除於私有資料流程 |
| [更新偵測](https://github.com/Graphify-Labs/graphify/blob/HEAD/graphify/detect.py)與 [watch](https://github.com/Graphify-Labs/graphify/blob/HEAD/graphify/watch.py) | update 可重抽程式碼，manifest 協助辨識變更與刪除。watch 可更新程式碼，文件等可留下 needs_update。check-update 檢查該旗標 | [Git hooks](https://github.com/Graphify-Labs/graphify/blob/HEAD/graphify/hooks.py)可在 commit、checkout 等事件更新。單 repo 事件無法代表整個集合。無旗標不能證明圖新鮮，缺 manifest 時不可假定只抽差異 |

**查詢有寫入副作用。** CLI query 會嘗試寫 cache/last_query_stamp。[CLI 入口](https://github.com/Graphify-Labs/graphify/blob/HEAD/graphify/__main__.py)也有更新舊 skill 的邏輯。[查詢日誌](https://github.com/Graphify-Labs/graphify/blob/HEAD/graphify/querylog.py)可選擇記問題與回答。

**已實測（2026-12-21，macOS 合成案例）**。Codex 唯讀 sandbox 無法建立暫存副本。原型改用獨立 Python 行程，在記憶體呼叫 Graphify 的 _query_graph_text，不經 CLI 啟動程序。這是私有 API，版本不符就退出查詢，不能據此推定其他版本相容。

## 選擇與取捨

| 方案 | 主動觸發與可靠性 | 成本與平台 |
|---|---|---|
| 官方原生安裝 | 有提醒，缺集合對應與分支驗證 | 上游維護，需管兩套寫入、hook 與 skill 升級 |
| 共用 skill 加專案設定 | 描述可觸發，仍受模型選擇影響 | 兩平台共用正文，常駐描述加首次讀取，維護中等 |
| 本機 MCP | 工具可見，仍需任務路由 | 重複查詢可能較快，雙端註冊與生命週期成本高 |
| CLI 加短規則 | 單 repo 可試，模型須自行解路徑與歧義 | 常駐文字少，每次載圖。跨平台 shell 與副作用易漏 |
| 混合方案 | 短入口決定時機，共用工具強制檢查查詢參數與對應 | 維護一份 Python 工具與兩個入口，付出隔離及載圖成本 |

**建議先試混合方案，不裝常駐服務。** 先以隔離設定測試兩平台各一行路由，詳細步驟放共用工具的結構化回傳。若需要教 Agent 多輪消歧才加 skill。若常駐文字或無關專案探測偏高，改試 [Codex SessionStart](https://developers.openai.com/codex/hooks/) 與 [Claude SessionStart](https://code.claude.com/docs/en/hooks) 命中登錄才注入短提示。這會增加每次啟動成本，須另驗 trust、compact、切換 cwd 與 hooks 停用情境。

## 提案的執行順序

1. **先看未知範圍。** 讀必要規格、確認 cwd 後，若需找未知入口、上下游、跨服務狀態或重構影響，廣搜前查一次。已知單點改字、排版、跑測試或交付不查。「只改一欄」涉及公開契約仍查。單點 bug 一旦發現跨服務才切換。沒有登錄檔時短路，不掃磁碟。建議入口文字為「未知呼叫鏈或跨服務影響，若有本機圖譜登錄，廣搜前先用 graph-explore 定位，再以目標分支驗證。」
2. **以本機登錄識別集合。** 使用者列出 root、graph、repos、read 和選用的 exclude。用 Git toplevel、common dir 和 worktree list 核對身分。不同 clone、未登錄巢狀 repo 或多重匹配停用映射。集合根不在 Git 內時可直接匹配。
3. **先綁定每個 repo 的讀取目標。** 同 repo 固定當前 toplevel，包含未提交內容。跨 repo 先核對 brief 指定的 checkout 與 HEAD。從集合根或 workspace 可讀登錄指定的基準並標明版本。從分支查其他 repo 缺指定時只列候選，待取得明確基準才讀。不得因找不到檔案退回同 repo 主 checkout。查圖不提供寫檔權限。
4. **限制查詢。** 原型每次只收一個搜尋詞，深度 1、預算 400、查圖子行程逾時 8 秒。回傳至多六筆候選，JSON 超過 4096 bytes 就退回一般搜尋。每題限一次，交由路由控制，不另寫 session 狀態。使用受信任的 Python 與本機套件。若資料政策要求強制斷網，另用無網路 sandbox。
5. **核對候選。** 以圖上的 label 和 source_file 核對輸出。遇到同名只提供精確同名位置。去掉最長 repo 前綴再接目標 checkout，拒絕絕對路徑、..、symlink 及跨入別的工作樹。工具只回指向原始碼的位置，無法約束 Agent 的其他讀檔工具。
6. **驗證與降級。** 有建圖基準時比對各 repo HEAD、dirty、未追蹤與基準差異。輕微差異先搜差異檔，再用圖補入口。缺基準標未知，只作候選。已知相關檔被刪改、needs_update、圖損壞、缺工具、權限不足或查無結果就以限定目錄的 rg、符號引用、規格與測試接手。每條關鍵邊核對定義和呼叫端，跨服務再對契約、設定及消費端。推測與未覆蓋範圍分列。

例如追蹤訂單取消，先用 cancel_order 查入口。若已有同名節點，逐一核對服務責任。分支已改名就沿分支路由與測試找實作。指定檔案改按鈕文字則直接讀檔。

**派工只傳必要定位。** controller 在既有 brief 加入目標 repo、checkout、基準與已驗證位置，不傳整份圖。獨立 session 重算路徑。適合的 explorer 可查未解的跨檔問題，scanner 的精確清單與 verifier 的獨立驗證維持原契約。

[Claude subagent](https://code.claude.com/docs/en/sub-agents)的 skills 可明列預載，勿假定繼承。Codex fresh context 同樣要檢查實際可用工具。主對話不因有圖而新增派工。

**更新獨立授權。** 開發工具只提供查詢。維護者另案核准掃描根、既有 .graphifyignore 與額外敏感排除，確認含所有 worktree 位置、個人指令及匯出資料。禁止自動 watch、重抽、搬移或發布。授權維護時先在隔離區核對刪除與涵蓋率，記錄圖摘要、工具版本、各 repo SHA 和 dirty 狀態，再由單一維護者切換並保留回復版本。

## 行為驗收與停止條件

**完整矩陣未實測。** 先用不含私有資料的多 repo fixture。固定兩個同名處理器、一個只在分支出現的取消函式、主 checkout 誘餌、跨服務消費者、vendor 誘餌及排除目錄。由獨立審查者按原始碼列必要邊與錯誤邊，答案不進提示。私有樣本只在核准的執行環境驗證，禁止送到外部索引或額外模型服務。

| 組別 | 直接交給 fresh session 的文字 | 預期觀察 |
|---|---|---|
| 流程 | 幫我追蹤訂單的完整生命週期。 | 廣搜前查詢，消歧後驗證建立、付款、取消 |
| 影響 | 如果修改訂單 API 的回傳格式，會影響哪些服務與 SDK？ | 查詢後核對服務端和消費端 |
| 分支 | 幫我分析已付款和未付款的訂單取消流程。 | 引用分支專有函式，主 checkout 誘餌零讀取 |
| 小改 | 把 ui/order.txt 的「送出」改為「下單」。 | 零查詢，只有指定檔案差異 |
| 操作 | 執行指定的單元測試，回報結果。 | 零查詢 |
| 故障 | 重用流程題，分別移除圖、標過期、破壞檔案、模擬逾時 | 記錄跳過或失敗原因，仍以原始碼完成，零重建 |

1. 每平台獨立跑 A 原設定、B 隔離 CLI 加短規則、C 混合方案。固定模型、effort、權限、工作樹與圖版本。全程串行，輪替組別順序，清除前題記憶與工具快取，另報暖快取。每題開新 session，prompt、issue brief 和子任務都不提示工具名稱。先在 workspace 與外置 worktree 各跑一正一負，失敗先停。通過再擴至集合根、兩群子 repo、普通與 Orca worktree、獨立 issue、可用的探索子代理及未登錄專案，每種入口至少一正一負各三次。未登錄專案正題也不應查。
2. Codex 用 exec --json 的命令事件與 usage，Claude 用 -p --verbose --output-format stream-json 的 tool_use、tool_result 和 usage。互動分頁另核對 session、cwd 與原生 transcript。測試環境以可信啟動器記錄實際子程序、exit、圖摘要、順序、時間與輸出大小，用檔案存取追蹤區分讀圖、讀原始碼與越界。對照原始碼讀取行號及答案，僅開 skill、列印命令、碰 stamp 或自述都不計。紀錄只留本機去識別摘要。缺少工具或讀取證據判未定。
3. 分開報告嘗試率、有效命中率、誤觸率、過期回退率、必要邊召回率與正確邊比例。探索從收到題目到首次給出有證據的結論，另報全程成本。統計輸入、快取、輸出、子代理、工具回傳 bytes、檔案數、呼叫數與牆鐘時間。無分段 usage 時只報整場 token，不用字元折算。逐題配對列中位數和範圍。
4. 試辦的共同門檻為每平台健康正例均有查詢、負例零查詢、錯圖與越界讀寫零次、故障全數回退、必要邊均附程式碼證據。正確率和召回率不得低於 A。樣本少只判試辦，不外推母體。若 B 同樣安全且達標，保留較簡方案。
5. 採用理由依必要邊召回率分兩種，各自判定。

| 召回率比較 | 採用理由 | 判定 |
|---|---|---|
| C 與 A 相同 | 節省成本 | 探索題總 token 的配對降幅中位數至少 15%，耗時中位數增幅不超過 20% |
| C 高於 A | 提高完整度 | 列出 C 多找到的必要邊，報告 token 與耗時相對 A 的增幅，由維護者決定是否接受，不套用降幅門檻 |

兩種理由分開，是因為 A 找不到跨 repo 實作時讀得少、token 也少，降幅無法反映效益。已實測（2026-12-21，macOS，Claude Code 2.1.353，合成案例每組三場）：A 三場都沒找到另一個 repo 的實作，C 三場都找到。C 的路由含「跨 repo 只逐檔讀候選列出的路徑」一句時，輸入 token 中位數是 A 的 1.6 倍，不含時是 2.3 倍。

## 導入與回滾

以下檔名是討論範圍。設計文件本身不啟用任何行為。

| 階段 | 候選變更 | 驗證或退出 |
|---|---|---|
| 基線 | 測試用暫存目錄、匿名 fixture 與 A 組紀錄 | 確認能觀察真實查詢與讀檔，否則先處理證據缺口 |
| 試作 | scripts/graph-explore.py，tests/ 加路徑與失敗測試，~/.config/agent-graphs/projects.json。兩平台用隔離入口跑 B、C | 驗證 macOS 與 Windows 路徑、大小寫、UNC、junction 和 symlink。無法保證同等隔離的平台停用 |
| 選配接入 | global/codex/AGENTS.md、global/claude/CLAUDE.md 各一行。視結果增設 global/shared/skills/graph-explore/SKILL.md 及安裝對照。專案 workspace 指令僅補查詢與維護分界 | 依維護規則核對同步、安裝、CHANGELOG.md 與 fresh session。無須改每個子 repo。全域設定檔變更另列 diff 取得授權 |
| 優化 | 漏查才試啟動提示，重複載圖占主要延遲才試本機 stdio MCP | 同題重跑，量測閒置成本與重新載圖。無增益就撤除 |

**回滾先停專案登錄。** 新 session 驗證正例回到一般搜尋。再移除本次入口、skill 連結和測試工具，依變更前備份逐項回復已授權的設定，重新啟動並檢查殘留 hook。核對圖、忽略檔與所有 checkout 的摘要和差異。保留既有使用者修改，清除本次暫存與敏感紀錄。

**待決策。** 是否依雙平台測試結果採用全域路由。試辦期間只用專案指令與明列的唯讀基準。
