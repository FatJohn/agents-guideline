# Changelog

只記行為變更：規則、skill、agent 合約、rubric、hook、使用者會執行的腳本、安裝步驟或設定片段，以及需要使用者動手的事。純措辭、量測報告、內部重構不記。按日期分段，新的在上；本 repo 沒有版本號。2026-11-26 開始記錄，之前的變更看 `git log`。

複本安裝（Windows、不能提權的機器）的每一筆都隱含同一個動作：pull 後重跑 `python scripts/sync-profile.py --apply --update`，下面不再逐筆重複。

本檔是唯一來源：本檔在 main 上有變動時，`.github/workflows/changelog-release.yml` 把最上面的日期段發成 GitHub Release（tag `changes-<日期>`，同一天再改就更新同一則）。release 是自動鏡像，不要手動編輯，要改就改本檔。

## 2027-01-02

- **全域入口與本機事實檔瘦身**（#281）：Claude 入口刪掉和 skill description 重複的路由列，以及平台或設定已承接的文字，兩平台的六條邊界不變；主力 Mac 與 Windows 的本機事實檔只留會改變 agent 行為的句子，Orca、記憶同步、port 5000 的經過與設定細節改到 `docs/hosts-detail.md` 查。四個檔的大小上限下修到現在的大小。symlink 安裝 pull 後，新開的 session 生效，無需動手。
- **寫給 verifier 的 brief 要交代沒送驗的上游驗收條件**（#280）：本 session 收到的 brief 與它指向的票裡，講產出內容或實際執行結果的條件沒列進驗收條件時，逐條一句寫原因與去向；流程步驟與等使用者確認的不必列，delta 輪只寫有變的。Claude 端在 handoff skill 的 brief 卡，Codex 端在 `delegation-templates.md` 的一般與高風險驗收模板。無需動手。
- **每個 PR 與每次 push 到 main 都會自動跑本 repo 的測試**（#279）：新增 workflow `.github/workflows/tests.yml`，在 macOS runner 跑專案規格「測試」段的三組指令，只改文件的 PR 也照跑。目前不是必過檢查，紅了仍能 merge。無需動手。
- **在任何目錄用 `gh` 寫本 repo 的 issue 與 PR，都會擋非公開專案真名**（#278）：`block-gh-private-names.sh` 原本只在設了名單的 clone 裡檢查，現在目標（`-R`、`GH_REPO`、issue 或 PR 的網址）是本 repo 就用本 repo 的名單檢查，在私有專案或非 git 目錄裡也一樣；指令裡任何地方出現本 repo 的 `owner/repo`（明確的本機路徑除外）也會檢查。其他寫到別的 repo 的指令不受影響。仍不檢查：在別的目錄裡、目標的 owner/repo 執行前讀不到且指令沒完整寫出本 repo 名稱，以及複本安裝時的別的目錄。已登記這支 hook 的 symlink 安裝 pull 後即生效。
- **常駐檔與共用 skill 本文超過大小上限時測試會變紅**（#276）：兩平台的入口、路由卡、`judgment.md` 條數、本機事實檔與每份共用 skill 本文的上限都記在 `tests/size-ceilings.json`，超過、或新 skill 沒登記就失敗；做法是先日落審查降回去，或調高並寫一行理由（入口、路由卡、judgment 調高要先問使用者）。Claude 入口目前已超標，凍結在現在的大小，由 #263 處理。只影響在本 repo 改規則的 session，無需動手。
- **修改本制度時，檢查接手一條規則就要同一次刪掉重述它的文字**（#274）：`maintain-guideline` 的標準修改流程多一步，新增或擴充 hook、腳本、測試去判定規則時適用；只留何時叫用、怎麼讀輸出、機器判不了的判斷，其餘沒刪的在 PR 寫理由。刪之前照新增的 `docs/skill-ablation.md` 用 `claude -p` 比對新舊兩版，行為變差就還原。「先問使用者」的權限不變。只影響在本 repo 改規則的 session，無需動手。
- **移除 `scripts/parallel-usage.py`**（#273）：它要量的實作型 subagent 已在 2026-10-29 移除，之後報的群組其實是 review 與查詢。要看派工平行度改用 `usage-review` skill；`dispatch-usage.py` 不受影響。無需動手。
- **用 `gh` 寫 issue 與 PR 內文前會擋下非公開專案真名**（#271）：新增選配 hook `block-gh-private-names.sh`，在設了 `privateNames.file` 的 clone 裡用 `gh` 對本 repo 建立或修改 issue、PR、留言、review 時，標題或內文含名單裡的名稱就擋下。執行前讀不到的內文（管線、重導向、同一條指令裡由別的程式產生的檔等）也會擋，改成先把檔寫好再用 `--body-file`，或用 heredoc。要生效得自己把 `docs/install.md`「選配：用 `gh` 送出前擋專案真名」的片段加進 `~/.claude/settings.json`。Codex 端沒有這支 hook。
- **換手沿用目前 session 的 model 與 effort**（#255）：`launch-takeover.py` 沒帶 `--model` 或 `--effort` 時，接手 session 各自沿用目前正在用的值（中途換過的以換過之後的為準），不再固定開成 Opus medium。輸出多了 `model=`、`effort=`；讀不到目前值時用預設值，並以 `not-inherited=` 標出是哪一項；`unconfirmed=model` 表示 model 可能是換掉之前的。起 issue session 與旁支 session 的預設值不變。symlink 安裝 pull 後即生效。

## 2027-01-01

- **盤點 session 讀票時會被提醒把 brief 派給 `brief-writer`**（#253）：新增選配 hook `brief-writer-nudge.sh`，盤點 session 讀 ClickUp 票或跑 `gh issue view` 時注入一句提醒，不擋呼叫，同一個 session 20 分鐘最多一次；issue session 與 subagent 不提醒。要生效得自己把 `docs/install.md`「選配：盤點 session 寫 brief 派 brief-writer 的提醒」的片段加進 `~/.claude/settings.json`。
- **盤點 session compact 後會看到你寫卡之後說過的話**（#252）：Claude 的盤點 session compact 後，注入會從 session 紀錄檔逐字列出寫交接卡前 10 分鐘到 compact 之間你說的話，以及你當時在答的提問；授權改認「交接卡，或這份清單」。讀不全、被截斷或放不下的會標出來並重新問你。已知限制：別的 session 用 `orca terminal send` 打進分頁的字分不出來，會一起列出。工作 session 與 Codex 不變。symlink 安裝 pull 後即生效。

## 2026-12-31

- **PR、issue 與留言附圖改用 `gh` 的 `--attach` 上傳，不開瀏覽器**（#251）：寫法在 `create-pr` skill 2.7「附圖」，`ticket-format` skill 指過去。`gh pr create --help` 沒列 `--attach` 時要升級 `gh`（2.108.0 有）。symlink 安裝 pull 後即生效。

## 2026-12-30

- **文件開頭不再寫「讀者：」**（#250）：`writing-principles` skill 把型別改放進 HTML 註解 `<!-- 型別：入口 -->`，首段直接講這是什麼。檢查腳本不再要求讀者行，舊文件留著的只列提示、不計 FAIL。自己的 repo 有放 `check_docs.py` 副本時，換成新版才能拿掉讀者行。

## 2026-12-29

- **Codex 退出檢查會核對指令來源與分頁身分**（#249）：Orca 暫缺程序狀態時，符合條件才重查一次。程序被替換、分頁資料矛盾或仍無法確認狀態時，保留分頁。無需改設定。

- **Codex 主對話可選配換手提醒**（#248）：達到換手門檻時，若仍有未做的階段，提醒寫交接卡並啟動接手 session。請同步安裝後依 `docs/install.md` 追加 `PostToolUse` hook，並在 `/hooks` 信任它。

- **Codex model routing 改由角色設定與 runtime 決定**（#247）：dispatch／delegation 規則不再寫死 model 版本，named role 讀安裝的 agent TOML，direct fallback 讀 CLI header；`sol_verifier` 更新為目前可用的 `gpt-6.2-sol`。pull 後重跑 `python3 scripts/sync-codex-agents.py --apply --update` 同步實體 agent TOML。

## 2026-12-28

- **完整 two-parent merge 的 worktree 交付判定**（#247）：`worktree-clean-check.py` 在隔離 temporary bare object repo 中驗證精確 parents 與完整 merge tree；config、attributes、merge driver、template 注入及所有重建失敗均維持 fail closed，避免同檔不同區段的變更被誤判為已保存。
- **Claude 換手改跑 `scripts/launch-takeover.py`，舊分頁不再漏改名**（#246）：腳本開接手分頁、確認提示送達，再把舊 session 改名為【已交接】；沒確認成功時，同一條指令加 `--terminal`、`--session` 接續，不會多開分頁。手打 `orca terminal create` 起名稱帶 `(2)` 這類編號的 `claude` 會被 `require-issue-session-model.sh` 擋下，訊息附腳本指令。旁支 session 與 Codex 照舊。symlink 安裝 pull 後即生效，已開著的 session 也適用。
- **新增 `mobile-simulator` skill 與 `sim.sh`，agent 開模擬器都走它；另有選配 hook 擋下自己建模擬器**（#244，macOS）：iOS 用既有的 iPhone 17e，被別的 session 占用時才臨時建備用機；Android 現建一台最新正式版、繁體中文、可用電腦鍵盤的；`sim.sh stop` 收掉後只留 iPhone 17e 與一份最新的 Android 映像。以前留下的用 `sim.sh list` 看、`sim.sh delete` 指名刪。pull 後重跑 `docs/install.md` 的主安裝指令連結新 skill；要擋自建，再把 `block-adhoc-simulator.sh` 登記進 `~/.claude/settings.json`（`docs/install.md`「選配：擋自己建模擬器」）。
- **Codex issue session 清理前新增退出檢查**（#241）：清理仍開著的 Codex issue worktree 前，先以唯讀、fail-closed 的 `scripts/codex-exit-check.py` 綁定 inventory／target terminal、physical checkout、brief 關聯、canonical rollout session ID、完整 transcript 與 process ownership；通過後仍須由原流程 read-back `/exit` 結果並重跑完整 checker。未知狀態、其他 terminal、detached daemon、待 tool 或無法唯一綁定時保留，不提供公開 PID bypass，也不自動送 `/exit` 或刪除資源。
- **Codex 退出檢查綁定原始派工**（#245）：明確取得 `agentWait`，以 target session writer lock 與 transcript 的原始 `UserMessage` 核對 session；變動後 prompt、重用 process、非 canonical brief、後續 user prompt 與不明 transcript 邊界會 fail closed。

## 2026-12-26

- **新增 `agl` 指令，負責安裝、檢查、更新和執行常用腳本**（#239）：`agl install` 先預覽、加 `--apply` 才寫入；`agl doctor` 只檢查不改，逐項列出問題與修法；`agl update` 把主 checkout 快轉到 origin/main，再重跑這台需要的同步。`docs/install.md` 的手抄安裝指令換成它，舊的裝法不受影響，原本的腳本照舊可用。要用就 pull 後跑一次 `python3 <REPO>/scripts/agl.py install --apply`，會在 `~/.local/bin` 建立 `agl`。需要 Python 3.11 以上；Windows 還沒實跑過。
- **issue brief 給腳本讀的欄位改放檔案開頭的 frontmatter**（#238）：`issue`、`base_ref`、`report_to` 三個欄位寫在第一行的 `---` 與下一個 `---` 之間，範本在 worktree-session §2「brief 開頭」。寫錯或跟 `--issue` 不同時，`launch-issue-session.py` 在建 worktree 前就停下並指出行號。沒有 frontmatter 的舊 brief 照舊讀，不必改。symlink 安裝 pull 後生效；已經開著的盤點 session 照舊寫法寫的 brief 仍可用。
- **專案規則跟全域規則衝突時，agent 會在回報指出**（#237）：照舊以專案規則為準、不停下來等，只多一兩句說明哪一條衝突、照了哪邊。commit 訊息的語言與格式、全域本來就寫以專案為準的項目、專案寫明的刻意例外、只是較細的規定不提。Claude 與 Codex 兩邊都有；Codex 端的回報還沒實跑驗證。symlink 安裝 pull 後新開的 session 生效。
- **Codex brief 草稿改用有界分流**（#236）：簡單單票、已有資料或缺少可確認的 named role／runtime evidence 時由主對話直接寫；需要查資料的多票同批只派一個 named `brief_writer`，重查詢單票才派；不設固定 token、檔案數或字數門檻。Claude 的 brief-writer 與其他入口不變。
- **寫或改 ADR 時也會載入 `writing-principles`**（#235）：skill 說明原本把 ADR 列為不適用，agent 讀不到「事實更正與局部調整直接改正文、推翻才開新 ADR」這條。現在會載入，但 ADR 只套這一條，其他原則與檢查腳本照舊不套；專案自己的 ADR 規則仍優先。symlink 安裝 pull 後新開的 session 生效。
- **Codex 盤點可在 compact 後提醒重讀自己的交接卡與票佇列**（#234）。依 `docs/install.md` 安裝並手動登記、信任選配 hook，按 handoff §4 加上盤點標記。舊授權不延續。
- **Codex 盤點分開存交接卡，查票與草稿可交給 `brief_writer`**（#233）。授權仍由主對話填寫，換手門檻不變。入口補上整份規則檢查與 zsh 指引。執行 `python3 scripts/sync-codex-agents.py --apply` 後另開 session。

- **盤點 session 的 issue brief 改由 `brief-writer` 查資料並寫草稿**（#232）：新 agent（Sonnet、high）讀票與 source、寫好草稿，盤點 session 讀一遍、填授權段再起 session，查到的原文不再留在盤點 session 的 context。資料已經在 context 裡時照舊自己寫；Codex 不變。symlink 安裝 pull 後要補一條連結：`ln -s ~/Projects/FatJohn/agents-guideline/global/claude/agents/brief-writer.md ~/.claude/agents/brief-writer.md`（repo 放別處就換掉前面的路徑），或重跑 `docs/install.md` 的主安裝指令。沒裝時盤點 session 照舊自己寫。

## 2026-12-25

- **新增整理專案 `AGENTS.md`／`CLAUDE.md` 的檢查清單**（#231）：對 session 說「幫我檢查某 repo 的 AGENTS.md」，它會照 [docs/agents-md-tidy.md](docs/agents-md-tidy.md) 先出盤點報告，列出哪些段落可以搬到按需讀的文件、哪些「開工先讀」太大、哪些過時或矛盾，你選了才改。要稽核程式碼規則時照舊走 `agent-rules`。symlink 安裝 pull 後新開的 session 生效。
- **`result-check.py --template` 直接印交付檔格式**（#230）：印出可直接填的 `result.json` 模板與會被擋的寫法，在哪個目錄都能跑，issue session 不必再翻 `worktree-session` 的 SKILL.md 查格式；盤點 session 寫的 brief 會附上這個指令。檢查的判定不變。symlink 安裝 pull 後即生效；已開著的 session 照原本的方式寫也會過。
- **Claude Code 背景服務在跑時，清 worktree 照樣刪宣告的暫存副本**（#227）：以前只要把一個 session 放到背景，`scratch-clean.py` 之後每次都保留暫存副本。現在背景服務自己的 process，以及移到背景、還沒跑過任何一輪、查得到原 session 的 session 不再擋；其他查不到暫存目錄的 session 照舊擋。刪除前一刻也會重查一次開著的 session。以前保留下來的副本不會自動補刪。只在 macOS、Claude Code 2.1.358 實測過，形狀對不上就照舊保留。
- **Bash 工具不再受使用者的 zsh alias 與 glob 報錯影響**（#228）：已登記的 `controller-context.sh` 多往 `CLAUDE_ENV_FILE` 寫一行，Claude Code 的 Bash 工具（含 subagent）用 zsh 時不帶使用者的 alias，萬用字元沒有符合的檔案時原樣傳給指令、不再整條不跑。`ll`、`gst` 這類 alias 在 Bash 工具裡因此不能用；你自己開的終端機、bash 環境、Windows 與 Codex 不變。不用改 `settings.json`，symlink 安裝 pull 後新開的 session 生效；移除方式見 `docs/install.md`「SessionStart hook」。
- **盤點 session 的交接卡改存自己的檔**（#226）：Claude 的盤點 session 不論何時寫交接卡（收尾且沒有人接手除外），都寫到主 checkout 的 `.worktrees/handoff/<session 名稱>.md`，同專案的其他 session 寫卡不會再蓋掉它；到門檻的提醒與 compact 後的注入都寫出完整路徑，沒有卡就寫明沒有。工作 session、Codex，以及沒有人接手的收尾照舊存原本的位置。這些卡只在本機、不備份；換手後的舊卡與沒收尾就關掉的分頁留下的卡，由盤點 session 收尾時列出來問你一次再刪。symlink 安裝 pull 後即生效；pull 之前已經寫好卡的盤點 session，compact 後會被告知沒有自己的卡，授權會重新問你，想避免就先請它照新位置重寫一次。
- **盤點 session 到 300K 留在原分頁，不再換 session**（#222）：名稱是 `main-<縮寫>-<MMDD>-<n>` 的 Claude session 到 300K 時，改成更新票佇列檔、寫交接卡後照常繼續，由 auto-compact 處理；compact 後會收到「先重讀交接卡與佇列檔」的注入，使用者的授權只認這一輪寫的卡上的逐字原話，舊卡或沒寫到就重新問你。工作 session 與 Codex 照舊換手，你明說要開新 session 時盤點 session 也照舊換手。symlink 安裝 pull 後即生效；名稱不是這個格式的盤點 session 要先 `/rename` 才適用。
- **usage-review 的 subagent 開始時間改從派工算起**（#223）：以前用紀錄檔的第一筆記錄，牆鐘會算進派工前的時間；`agents`、`reports`、`verifier` 與 `weekly` 的 verifier 輪次改用 Agent 呼叫的時間，`agents` 多 `no_call_agents` 欄（找不到呼叫、仍用第一筆記錄的筆數）。`weekly` 的 `reviews` 表同時修正 code-review fork 漏併的問題，每次 review 的成本會比舊報告高，跟舊期比較要用新版重算基線；不必重跑 extract。

## 2026-12-24

- **交接後舊 session 自動改名**（#219）：接手 session 確認啟動後，舊 session 把自己改名為 `【已交接】<原名稱>`，分頁標題、輸入框右上與 statusline 都看得到，避免在舊分頁打字。Codex 端同步（改名指令未實跑）。symlink 安裝 pull 後即生效；讀過舊規則的 session 換手時可能不會改名。

## 2026-12-23

- **接手 session 改用原名加編號**（#218）：`main-ag-1204-1` 換手後是 `main-ag-1204-1(2)`，再換是 `(3)`，號碼最大的就是最新的；新 session 第一行寫「接手自 …」，舊 session 最後一行寫「已交給 …，本分頁可關」。`Report to` 只寫原名並註明送給號碼最大的。Codex 端同步。symlink 安裝 pull 後即生效；已開著的 session 不必改名，讀過舊規則的 session 換手時可能仍沿用同名。
- **`usage-review` 新增 `skills` 子命令**（#217）：列出各 skill 與各檔案的載入次數、同一段 context 內的重複載入，以及估算的寫入與重讀成本。金額由字元數估算，不能當帳單。要動手：舊的資料檔沒有這項紀錄，要用新版 `extract.py` 重跑；其他子命令不受影響。

## 2026-12-22

- **工作流換成 Opus 5.6，啟動 session 改用 `opus` alias**（#215）：issue session、接手與旁支 session 不再寫死 `claude-opus-5-5`；高風險程式碼與使用者回報 bug 的 fresh code review 由 Fable medium 改成 Opus high。要動手：每台機器把 Claude Code 更新到 2.1.354 以上，舊版的 `opus` 仍是 5.5 且不會報錯；`~/.claude/settings.json` 的 `modelSettings` 若有逐版 effort，5.6 要自己補一筆。
- **usage-review 計價表補上 Opus 5.6 與 Sonnet 5.6，更正 Sonnet 5.5 的 cache read**（#215）：Opus 5.6 原本會套到較貴的 Opus 5；Sonnet 5.5 的 cache read 由 $0.20 改為 $0.10，舊期間重算時 Sonnet 成本會變低。不用動手。
- **待決題放在回覆最後，已授權開 PR 時不再預覽**（#215）：`handoff` 與 `worktree-session` 的「等你決定」由回覆最前面移到最後；`create-pr` 在使用者或 brief 已授權開 PR 時直接開，沒授權時照舊預覽並取得同意，只授權開 PR 時 push 仍要先問；`maintain-guideline` 的「不自行 commit」只在沒有授權時適用。不用動手。
- **`worktree-session` 的 description 縮短**（#216）：中文觸發語由逐句例子改成一句情境清單，每次請求少約 220 tokens；在 Opus 5.6 上新舊版對照實跑 54 次沒有看到觸發變差，其他 model 與 Codex 沒測。不用動手；要是發現該載入時沒載入，直接說「用 worktree-session」，並回報那句話。

## 2026-12-21

- **清 issue worktree 時一併刪除交付檔宣告的 repo 外暫存副本**（#214）：`result.json` 多一個必填欄 `Scratch copies`（「無」，或一行一個絕對路徑，含 verifier 的探針目錄），缺了格式檢查與清理檢查都擋。盤點 session 在清理檢查通過、關掉 session 後跑新的 `scripts/scratch-clean.py`，只刪宣告的、通過路徑檢查的目錄，其餘保留並印原因；全域邊界 3 的例外同步加上這一項。要動手：pull 之前就開著的 issue session，交付檔沒有這一欄會被清理檢查擋下，請它補一行；`result.md` 不受影響。沒有 worktree 的 session 留下的暫存目錄仍要自己清。
- **隔離驗證後清理本次建立的暫存副本**（#211）：Claude 和 Codex 會先保留證據，再清理已用完的副本。歸屬不明或仍需使用的資料會保留並交接。既有暫存目錄不會自動清除，使用者無須額外設定。
- **Graphify 路由句限制跨 repo 讀取範圍，接入指南補 Claude Code 權限規則**（#210）：[專案接入指南](docs/graphify-local.md)的路由句加一句「跨 repo 只逐檔讀候選列出的路徑，不對集合根或其他 checkout 搜尋或列目錄」，並新增 `.claude/settings.local.json` 的放行範例（查詢指令與 read 列出的 checkout）。已照舊版接入的專案要動手：把路由句換成新版；用 Claude Code 的再加上權限規則，否則 `-p` 模式讀不到跨 repo 的候選檔。設計文件的試辦門檻分成節省成本與提高完整度兩種採用理由。未使用 Graphify 的專案無須操作。
- **專案可選用本機 Graphify 查詢**（#209）：查詢工具會把候選檔案對應到當前 Git 工作樹，跨 repo 只列出明確指定的讀取位置。採用者依[專案接入指南](docs/graphify-local.md)設定，未使用 Graphify 的專案無須操作。

## 2026-12-20

- **ADR 的事實錯誤與局部調整直接改正文，推翻決策才開新 ADR**（#208）：writing-principles 原則 10 原本要求 ADR 不改寫，過期或寫錯的事實只能在〈狀態〉疊註記。改成引用的事實寫錯或外部現況（路徑、狀態碼、數字、端點）變了、或決策結論不變只改細節時，直接改正文；決策結論改變（整份或部分）才開新 ADR，舊 ADR〈狀態〉寫明被哪份取代、取代範圍並連過去；〈狀態〉不放事實更正。CHANGELOG 仍只追加。不必動手；專案 repo 裡照舊規則寫的副本（`docs/development.md`、`.gemini/styleguide.md` 這類）要各自改。
- **拿掉「接手後由新 session 關掉舊分頁」**（#207）：還原 #194 與 #206。接手提示不再寫 `舊分頁：<handle> pid <pid>` 那一行，新 session 不再關舊分頁，舊 session 交接完請使用者自己關；Codex 端交接卡的 `關舊分頁` 項目與「接手後關舊分頁」步驟一併拿掉；#194 為了配合關分頁而加的「接手前停掉背景工作」也跟著拿掉，盤點 session 換手前停掉監看的規則還在。原因是實際使用時關分頁的行為不穩，先拿掉以免關錯分頁。symlink 安裝 pull 後即生效；已在跑的 session 若讀過舊規則，或已收到帶「舊分頁」那一行的接手提示，仍可能照舊關一次。

## 2026-12-19

- **接手提示自己帶關舊分頁的指示**（#206）：被起的 issue session 接手後不會去讀 `cli.md`，原本提示只帶舊分頁的 handle 與 pid，新 session 不知道要關。Claude 端接手提示的「舊分頁」那一行加上指向 `cli.md`「接手後關舊分頁」的後半句；Codex 端交接卡的 `關舊分頁` 項目加上步驟位置。不必動手；改動前已起的接手 session 不會補關，舊分頁自己關。

## 2026-12-18

- **新增共用 skill `k8s-manifest-review`：寫或改 K8s manifest、Dockerfile 之後，或被要求審查時照它做**（#204）：先讀被審 repo 的 `AGENTS.md`／`CLAUDE.md`（讀不到要寫明），對 `kustomize build` 的結果跑 `kubeconform -strict`（加 CRD schema）、`kube-linter`（預設規則）、`hadolint`，工具沒跑不算通過；再由沒參與撰寫的 reviewer 照判斷清單看 probe、resource、selector、secret 與 Dockerfile 和 manifest 之間的 uid、port、寫入路徑，每條附出處。要動手：symlink 安裝的機器重跑 `docs/install.md` 的連結指令，把新 skill 連進 `~/.claude/skills/`、`~/.agents/skills/`（已存在的連結會略過）；工具要另外裝（`brew install kustomize kubeconform kube-linter hadolint`）。
- **PR 收尾先讀 `mergeStateStatus` 再送 merge，已 push 的 branch 用 merge 跟上 base**（#202）：`create-pr` 新增 §2.9，使用者放行 merge 後先讀 `mergeStateStatus`，`CLEAN`／`HAS_HOOKS` 才送，check 還在跑就等完再送，失敗或缺 review 回報；取代原本「merge 時不等 CI、被擋就回報」。§2.10 規定已 push 的 branch 跟上 base 時 merge base、一般 push，不 rebase、不 force push，需要改寫歷史時出授權題由使用者自己執行。條件式 merge 在 `merge-gate.py` exit 0 後也多讀這一次。不用動手。
- **remember 交接檔改走 `write-handoff.sh`，zsh glob 與 alias 撞名寫進環境陷阱**（#200）：handoff skill 的 session 交接卡寫明不要對 SessionStart hook 印的 `Write next handoff to:` 路徑直接 Write／Edit（會被「未讀先寫」擋下），照 `remember:remember` skill 把卡餵給 `write-handoff.sh`。`docs/debug-environment-first.md` 補上含 `*` 的參數要加單引號、可能比對不到時用 `setopt null_glob`，以及指令裡的暫時函式不取撞 alias 的名字；主力 Mac 的本機事實列出短 alias 名。不必手動做什麼。
- **usage-review `human` 不再把啟動提示與對話摘要算成人工訊息，並加每 PR 口徑**（#201）：session 第一則若只指向 brief 檔或交接卡（issue session 的「請讀 <路徑> 並照做」、接手提示）歸 `brief`；對話摘要改看 `isCompactSummary` 欄位，不算人工訊息也不算決策回覆；給 `--prs` 時週表與決策表並列以 merge 的 PR 數為分母的欄。舊的 extract 輸出要重跑 extract 才會套用摘要判法。
- **brief 的授權段預設含 push feature branch 與開 PR**（#197）：盤點 session 寫 brief 時授權段固定加一行 `預設授權：push feature branch、開 PR`，issue session 做到這一步直接做、不再出授權題；使用者對某張票說不要其中一項時，那行只留沒拿掉的那項，兩項都不要就不寫。merge（含條件式 merge）、留言、開票、發版照舊要問。兩平台共用。不必手動做什麼；這之前寫的 brief 沒有這行，照舊會問。
- **接手後由新 session 關掉舊分頁**（#194）：接手 session（context 到門檻自動換手，或使用者說「開新 session 繼續」）在 Orca 裡啟動、讀完交接卡後，由新 session 確認舊 session 閒置、沒有背景工作，再關掉舊分頁；舊 session 要在接手提示多寫一行 `舊分頁：<handle> pid <pid>`，寫卡前先停掉背景工作。旁支 session 不關原分頁，沒有 Orca 時照舊請使用者手動關。Codex 端同步。不必手動做什麼。

## 2026-12-16

- **清 Orca 建的 worktree 後，多檢查主 checkout 有沒有留下沒有 shell 的分頁**（#192）：刪除途中 Orca 自動開的分頁起不了 shell 也不會補起（stablyai/orca#70988），清理步驟改成刪除前記下主 checkout 的分頁，刪完後只把多出來、沒有 shell 的那個換成新分頁，原本就在的分頁不動。自己在 Orca 介面刪 worktree 時不會經過這一步，遇到就關掉該分頁重開。symlink 安裝 pull 後即生效；已在跑的 session 若讀過舊步驟，要開新 session 才會照新做法。

## 2026-12-15

- **Claude 用 Orca 另開 session 時不再留下空分頁**（#191）：接手與旁支 session 改用 `orca terminal create --command "claude -n …"` 啟動（原本用 `orca agent launch`，Orca 1.4.310 偶爾回報失敗卻已開出空的 claude），啟動時就有名稱，不再事後送 `/rename`；啟動回報失敗時先查分頁、確認沒開才重送。`launch-issue-session.py` 也能關掉標題被 shell 主題改成路徑的空 terminal 分頁。symlink 安裝 pull 後即生效；已在跑的 session 若讀過舊規則，要開新 session 才會照新做法。

## 2026-12-13

- **Codex 主對話的換手門檻改成 300K 與視窗 75% 取小的，並附上自己量 context 的指令**（#189）：原本的 300K 比 `gpt-5.6-luna` 的視窗（258,400）還大，session 會先被 auto compact（244,800）。現在 luna 到 193,800、`gpt-6.1-terra` 到 300K 時，controller 寫交接卡並啟動接手 session。指令在 `global/codex/rules/dispatch.md` §1「量主對話 context」，需要 `jq`。Claude 端的 300K 不變。symlink 安裝 pull 後開新 session 即生效，已在跑的 Codex session 不會自己換規則。

- **SHA-256 repo（commit 是 64 碼）也能產驗收戳記、跑條件式 merge 判定與 worktree 清理檢查**（#188）：`fresh_stamp.py`、`merge-gate.py`、`worktree-clean-check.py`、`issue-status.py` 與 usage-review 的 `report.py` 認 64 碼完整 SHA；41–63 碼、65 碼以上照舊擋，SHA-1 repo 的判定不變。`worktree-clean-check.py` 另要求 GitHub 回的 oid 和 worktree HEAD 一樣長。Claude 與 Codex 的 verifier 合約算指紋時固定用受驗 repo 的雜湊演算法，不再受當下目錄影響。symlink 安裝 pull 後即生效，正在跑的 `issue-status.py --watch` 要重掛；Codex 要跑 `python3 scripts/sync-codex-agents.py --apply --update` 重裝 agent TOML。

- **Claude 的旁支查詢一律用 `model: sonnet`，不再派 haiku**（#186）：`Explore`（答案在檔案裡）從 haiku 改成 sonnet，`general-purpose`（要歸納推理或落檔）維持 sonnet；controller 只選 agent 類型。Codex 的 `scanner`／`explorer` 不變。symlink 安裝 pull 後開新 session 即生效，不必動手。

- **Codex 另開或接手 issue 與旁支 session 時固定帶 `gpt-5.6-luna`／`max`**（#183），不再沿用主對話的模型設定；使用者當次點名別的值時照點名的。改用 Codex thread 時只帶工具有提供的參數，帶不了的在回報寫明。接手主對話與新 main 仍沿用 Codex 設定。啟動後從新 session 的 rollout 核對實際 model 與 effort。無需額外設定。

- **Codex 在 Orca 內另開 session 時預設開獨立互動分頁**（#182），同目錄也一樣，使用者指定的容器優先。啟動後核對新分頁、checkout 與提示送達，狀態不明先查原分頁，不重開或改用 thread。無需額外設定。

- **全域規則改用完整名稱指定 skill，第三方開發流程 skill 改由 `mattpocock-skills` plugin 提供**（#181）：不帶前綴的是本系統或內建，plugin 的寫成 `<plugin>:<name>`；程式碼 review 用內建 `code-review`，寫 PR 描述用 `create-pr`。要動手：Claude 跑 `claude plugin install mattpocock-skills@claude-plugins-official --scope user`，刪掉 `~/.claude/skills` 裡指向 `~/.agents/skills` 同名第三方 skill 的 symlink；Codex 已裝該 plugin 的，刪掉 `~/.agents/skills` 裡重複的複本（plugin 沒有的 `resolving-merge-conflicts` 留著）。要硬擋撞名的兩個，在 `~/.claude/settings.json` 的 `permissions.deny` 加 `Skill(mattpocock-skills:code-review)` 與 `Skill(mattpocock-skills:pr)`。

## 2026-12-12

- **Codex 依工作目錄選擇互動 session 的啟動方式**（#179）：使用者要求另開任務且目錄相符時可用原生工具，獨立 issue 各用自己的 worktree，接手盤點時查交付檔與 PR。一般與高風險驗收模板都列出受驗狀態與輪次，symlink 安裝 pull 後開新 session 即可。
- **手打 `orca terminal create --command "claude -n …"` 起 session，漏帶 `--model` 或 `--effort` 會被擋下**（#178）：`require-issue-session-model.sh` 多認這個形狀（含 `--name`），訊息列出缺的旗標並指向 `scripts/launch-issue-session.py`；帶 `-p` 的 `claude`、`claude mcp` 與直接在 Bash 跑的 `claude -n` 照舊放行。`awk` 執行失敗時改為 exit 1 並印訊息，指令照樣放行。已登記這支 hook 的機器 pull 後即生效，不必改 `settings.json`。
- **git 設了 `diff.mnemonicPrefix` 等前綴選項時，驗收戳記也比對得到受驗改動所在的 commit**（#180）：Claude 與 Codex 的 verifier 合約取受驗狀態的指令，和 `create-pr` 的 `scripts/fresh_stamp.py` 都固定加 `--src-prefix=a/ --dst-prefix=b/`，戳記不再多算一個 commit、誤印「未驗收」。沒設前綴選項的機器指紋值不變；設過的機器新舊指紋值不同，已開的 PR 不回頭重算。symlink 安裝 pull 後即生效；Codex 要跑 `python3 scripts/sync-codex-agents.py --apply --update` 重裝 agent TOML。
- **`launch-issue-session.py` 起的 session 在啟動時就有名稱，並可用一條指令同時起多個**（#175）：名稱改由 `claude -n` 帶，不再事後送 `/rename`；結束碼 6 取消，`rename=` 固定印 `at-launch`，其餘結束碼與結果行格式不變。一次起多個 issue 時每個 issue 寫一組完整參數、中間用 `--next` 隔開，各印一行，結束碼取最大的；任一組參數有誤就整批都不起。停在選單、權限確認或信任資料夾的對話框時回 exit 5 並寫明。沒在 Claude Code 信任過的 repo 現在會停在信任對話框，要使用者到該分頁回答一次。symlink 安裝 pull 後即生效，不必動手。
- **`stall-check.py` 不再把只做一輪、改名後已閒置的 session 判成 `turn`**（#172）：`/rename` 生效時補寫在紀錄最後的 isMeta 改名通知，內容只有改名那段 system-reminder、且後面接著 `turn_duration` 或前面緊接 `/rename` 的 local command 時算收尾，狀態改判 `idle`，清理檢查的閒置判定跟著放行；其他 isMeta 訊息、使用者手打同樣字樣的提示照樣判 `turn`。symlink 安裝 pull 後即生效；正在跑的 `issue-status.py --watch` 每次判定都重跑 `stall-check.py`，不必重掛。

## 2026-12-11

- **`launch-issue-session.py` 的啟動提示改成只送一句「請讀 <brief 絕對路徑> 並照做」，由 session 自己讀 brief 檔**（#170）：送達改找這一句，brief 40 行以上也判得出送達並完成改名，不再回 exit 5；補送與 fallback 指令也用同一句。brief 檔讀不到時照舊在建立 worktree 前以 exit 2 結束；`rename=skipped-menu` 的下一步改說 session 可能停在讀檔的權限確認、還沒讀到 brief。symlink 安裝 pull 後即生效。
- **PR rebase 之後，驗收戳記的 `+<n>` 不再把內容沒變的 commit 算成受驗後的改動**（#168）：受驗 SHA 被 rebase 改寫時，`create-pr` 的 `scripts/fresh_stamp.py` 把受驗 SHA 為止屬於 PR 的 commit 依序和 PR branch 開頭的 commit 配對，每一對都 patch-id 相同、而且是無衝突重放的結果，才從對到的最後一個之後算；rebase 時解過衝突、或任何一對判不出相同，照舊全部算進去。受驗 SHA 已在 base 上時改從分岔點找指紋。需要 git 2.40 以上（`git merge-tree --merge-base`），更舊的 git 在 rebase 過的情境會報錯、不印戳記。指令與格式不變；已開的 PR 不回頭重算。symlink 安裝 pull 後即生效。
- **`git-commit` 加上什麼情況要拆 commit 的判準**（#167）：四條要拆（subject 一句寫不完、改名或格式化混著行為改動、單獨取出會壞、驗收後的修正另開 commit）、一條不拆（拆開會壞或少了另一份講不清楚，衝突時它優先），附正反例。merge 一律 squash 的 repo 與專案另有切法規定的 repo 不適用。commit 訊息格式不變。symlink 安裝 pull 後即生效。
- **PR 的驗收戳記改用一支腳本印出，`+<n>` 不再計入 rebase 到較新 base 帶進來的 commit**（#165）：`create-pr` 新增 `scripts/fresh_stamp.py`，開 PR 時給每筆 fresh 驗收的角色、判定、受驗狀態與結案方式（`-e`，依派出順序重複給）加上 `--base "origin/$BASE"`，印出整行 `Fresh-verification: …`；沒做 fresh 驗收給 `--none '<原因>'`。§2.6 的手算步驟換成這個指令。格式不變，現有查詢照用。規則變更：受驗之後已在 PR base 上的 commit 不算進 `+<n>`。symlink 安裝 pull 後即生效。
- **盤點 session 用 `scripts/launch-issue-session.py` 一次起 issue session**（#164）：腳本做完 Orca 登記檢查、`orca worktree create`（固定帶 `--model claude-opus-5-5 --effort medium`）、brief 送達確認（連續兩次只見空提示才補送一次）與 `/rename`，印一行結果；結束碼 0 成功、2 參數錯、3 找不到 orca、4 Orca 登記或建立失敗（3、4 附 fallback 指令）、5 送達判不出來、6 改名未確認。`worktree-session` `references/cli.md`「launch」改成指向腳本，只留怎麼跑、怎麼讀結果、各結束碼怎麼處理。hook `require-issue-session-model.sh` 不變，手打的啟動照擋。symlink 安裝 pull 後即生效，不必動手。
- **記憶、交接卡、票佇列檔的分工收成一處，加上 auto-memory 索引的整理規則與提醒 hook**（#159）：`docs/design/memory-layers.md` 是唯一記載「什麼寫到哪」的地方，`maintain-guideline` §4 與 `handoff` §4 只指向它；跨 session 的進行中工作改成只寫交接卡，不再同時寫成 project 記憶。`MEMORY.md` 達 20,000 bytes 或 160 行就要整理到 15,000 bytes／120 行以下，過期條目只刪或合併；有盤點 session 時由它起一個整理 session。Codex 不接 Claude 的 auto-memory（理由見該文件）。新增選配 hook `memory-size-nudge.sh`：要在 `~/.claude/settings.json` 的 `hooks.PostToolUse` 追加片段才會生效（`docs/install.md`「選配：auto-memory 索引整理提醒」）。
- **`stall-check.py` 在 ISO8859 這類 8-bit locale 下不再因別的 process 的參數帶中文而當掉**（#158）：讀 `ps` 與 `lsof` 的輸出時，UTF-8 解不開的位元組換成替代字元，照常列出 session 狀態；清理檢查因此不會再只因 stall-check 當掉而回「判不出 session 狀態」。`LC_ALL=C` 與 UTF-8 locale 下輸出不變。仍有的限制：這類 locale 下 claude session 的 cwd 本身含非 ASCII 時，該筆的 cwd 顯示成替代字元（本次未修）。symlink 安裝 pull 後即生效。
- **票佇列檔：盤點 session 讀本機的佇列檔回答「接下來可以做什麼」，不重掃 tracker**（#156）：`worktree-session` 新增 `references/queue.md` 與 §2「票佇列檔」段。一個專案一個檔（位置在本機事實「記憶同步載體」的 `queue/<專案>.md`），每張票一行寫 `ready`／`doing`／`blocked`／`waiting-me` 與擋在哪或等誰；只有盤點 session 寫，做完的票刪行；專案有佇列檔時，盤點 session 的交接卡不再寫票的狀態（`handoff` §4）。新增 `scripts/queue-diff.py`：檢查格式，並拿 tracker 回應存成的 JSON 檔印出「檔裡缺的票」與「檔裡多的票」，只在使用者要求或距上次比對滿 7 天時跑。沒有佇列檔的專案行為不變；要用的專案由它的盤點 session 照 `queue.md` 建檔。symlink 安裝 pull 後即生效。
- **清理檢查補三個漏放行：submodule 升版、非 UTF-8 檔名、非 UTF-8 locale 下的中文路徑**（#155）：`worktree-clean-check.py` 比對交付內容時一律帶 `--ignore-submodules=none`，repo 設了 `diff.ignoreSubmodules=all` 時沒進 base 的 gitlink 升版也照擋；交付清單有 UTF-8 解不開的路徑（解碼後含 U+FFFD）時照擋並列出；閒置判定的 lsof 固定跑在 `LC_ALL=C`，路徑先把 `\xNN`／`\\` 逸出解回原字再比對，呼叫端是 `LC_ALL=C`、沒設 locale 或 ISO8859 這類 locale 時，中文路徑 worktree 裡的 process 都照擋。另外兩種會新擋下的情形：檔名本身就含 U+FFFD 字元的交付（判不出是不是解碼換掉的，一律擋），以及路徑含反斜線的 worktree 裡的 process（lsof 把反斜線印成 `\\`，舊版因此看不到）。symlink 安裝 pull 後即生效；正在跑的 `issue-status.py --watch` 要重掛才會用到新的閒置判定。
- **usage-review `human` 的決策項目按題目分授權／範圍外／其餘，另報扣掉前兩類的每 merge 項數**（#154）：`extract.py --human-text` 的人工訊息多存 `prev_text`（上一則人工訊息之後主對話 agent 的全部文字，末 6,000 字）；`decisions` 表多 `auth`、`out_of_scope`、`rest`、`no_question`、`items_per_merge`、`rest_per_merge` 六欄，題目從 `prev_text` 找同號的題、照關鍵字判，原本的欄位不變；`--samples` 多印 `topic:*` 三類「項目 ⇐ 題目」供抽樣核對。週量測比決策題分流前後改用 `rest_per_merge`、`items_per_merge` 並列。舊的 extract 輸出沒有 `prev_text`，所有項目都會落在 `no_question`；下次量測重跑 extract 即可，不必另外動手。

- **清理檢查放行「PR merge 後 base 又改了同一個檔」與開發工具 daemon**（#149）：`worktree-clean-check.py` 對交付內容與 base 不同的檔，若是這個 branch 改過、PR 的 merge commit 裡它的版本（git 物件）就是 HEAD 的版本，就當成已在 base 的歷史上放行（兩個 PR 先後改 `CHANGELOG.md` 時先 merge 的那個不再被擋，`--user-authorized` 也一樣）；只放寬有 head 等於 HEAD 的 MERGED PR 那條路徑，merge 前 base 已改過同一個檔（merge commit 裡的版本不是 HEAD 的）、同 branch 舊 PR 的檔照擋；只比 git 物件、不模擬 merge，repo 的 merge／diff 設定改寫不了判定；base 把檔改回 branch 之前內容或刪掉的仍擋，訊息寫明像是被 revert。閒置判定另外放行已轉給 launchd 的 `adb` server、`DTServiceHub`、colima 的 `limactl hostagent`／`usernet`、Android 模擬器與它們的子孫（`ssh`、`crashpad_handler`、`netsimd`），條件是整條鏈除了 cwd 沒開 worktree 內的檔；名單外、ppid 1 的背景程序照擋，訊息標 `ppid 1` 並提示要停先問使用者。symlink 安裝 pull 後即生效；`issue-status.py --watch` 第一次判定時載入閒置判定後沿用，正在跑的監看要重掛，才不會對只剩這些 daemon 的 worktree 等滿 15 分才報交付。
- **決策題分流：維持現狀的選項與該直接清的清理不再編成題**（#145）：`handoff` §5 的適用範圍明列 issue session、盤點 session 與主 session 的回覆；符合 `worktree-session` §3「直接清」的 worktree 與 branch 清理照該節清、不問；建議是維持現狀或不動作、與「不回答時」相同、另一選項是 brief 沒要求的新增或改動、且不落高風險側的選擇不算待決，列進「已照建議做，可改」，改回＝做那個動作（建議去做某個動作、範圍外問題、動到既有行為／契約／驗收條件的選擇仍照五條分流）。不必動手。
- **個人 repo 可以條件式 merge：條件全部成立時 issue session 自己 merge**（#144）：邊界 3 加例外，worktree-session skill §2 新增「條件式 merge」段。盤點 session 在 brief 的授權段寫使用者原話與一行 `條件式 merge：#<n>` 標記；issue session 先跑新的 `scripts/merge-gate.py`，exit 0 才用它印的指令（帶 `--match-head-commit`）merge。條件：只限個人 repo、驗收結案在 PR head、不落高風險側、head 上所有 check 通過並靜置 5 分鐘、沒有任何留言。組織 repo、沒有 CI 的 repo、只派 code-review 的 PR 維持親口放行。使用者要撤回時，盤點 session 刪掉標記行。symlink 安裝 pull 後即生效；要用時在盤點 session 對該 issue 說「條件式 merge」。
- **usage-review `weekly` 直接報監看叫醒、主對話按 model 拆帳、判定卡欄位缺漏原因**（#143）：`extract.py` 新增 `sessions[].wakes` 與 request 的 `wake_t`／`wake_kind`，認出 Monitor 事件、Monitor 到期與 `issue-status.py --watch` 背景工作結束三種叫醒；`weekly` 多三張表：`wakes`（各類叫醒的輪數、request、成本、每牆鐘小時與每 PR）、`main_by_family`（主對話各 model family 的成本、占比、session 數）、`invalid_reasons`（`(invalid-fields)` 按缺第二行、沒有欄位、狀態／受驗狀態／輪次不合法、格式不符分組，`verifier` 子命令也有）。週量測報告格式把這三組列為固定項目，`weekly` 加上 `--exclude-project scratchpad`。舊的 extract 輸出沒有叫醒欄位，下次量測重跑 extract 即可，不必另外動手。

## 2026-12-09

- **`ticket-format` 補標題、prefix、label 規則，描述改成先寫情況**（#140）：標題不用規格代號、問題票寫看得到的症狀；prefix 只在同一清單混放多團隊時加，值與 label 清單交給專案規定，label 在 ClickUp 指 Tags；描述段落改成〈情況〉→〈重現步驟〉→〈要做什麼〉→〈驗收條件〉，〈情況〉必寫；括號裡的完整說明拆成獨立句。舊格式票改描述時不整份重排。symlink 安裝 pull 後即生效。
- **usage-review `human` 報表的盤點轉發子計數只認交付檔本身**（#136）：`relays_result_md` 只數提到 `result.md`／`result.json` 且前面沒連著英數、`_`、`.`、`-` 的轉發（可帶 `.worktrees/` 之類的路徑前綴），`research-result.md`、`research_result.json` 這類旁支結果檔不再算進來；轉發本身的判定不變。過去的報表不重算。不必動手。
- **同一天再更新 release 時，tag `changes-<日期>` 移到觸發這次更新的 commit**（#138）：`.github/workflows/changelog-release.yml` 的同日更新分支在改完內文後直接改 tag ref，Releases 頁的內文、tag 與 source code 一致；第一次建立不變。`changes-2026-12-08` 在本 PR merge 後手動移到最後一次改 12-08 段的 commit。不必動手。

## 2026-12-08

- **usage-review `human` 報表的盤點轉發子計數也認 `result.json`**（#134）：`relays_result_md` 改成數提到 `result.md` 或 `result.json` 的轉發，同一則兩種都提到只算一次；欄名不變。12-08 以前的報表不重算。不必動手。
- **`CHANGELOG.md` 最上面的日期段自動鏡像成 GitHub Release**（#132）：`CHANGELOG.md` 在 main 上有變動時，新增的 workflow `.github/workflows/changelog-release.yml` 用 `scripts/changelog-release.py` 抽出最上面的日期段，發成 tag `changes-<日期>` 的 release，同一天再變動就更新同一則；README 開頭加上 Releases 與本檔的連結。不必動手；想收到通知就在 GitHub 的 Watch 選 Releases。
- **issue session 的交付檔改成 `.worktrees/result.json`，寫完跑 `scripts/result-check.py` 自查**（#131）：`worktree-clean-check.py` 用 Python 內建 JSON 解析，重複 key、模板外的 key、缺必要欄位、值不是字串都擋並指出欄位，值逐字比對；`Notes` 等自由文字不影響判定（要保留的 ignored 檔只認 `Keep ignored` 欄）。`issue-status.py` 與看板 hook 同步改讀。過渡期 `result.md` 照舊判定；兩份同時存在一律擋。2026-12-22 起照 `worktree-session` skill §2 的條件判斷能不能移除 `result.md` 支援。symlink 安裝 pull 後即生效；主 checkout 沒 pull 前，新寫的 `result.json` 會被舊腳本當成沒有交付檔擋下；正在跑的監看要重掛才會讀 `result.json`。
- **verifier 判定卡第二行改成機器可讀的欄位行，usage-review 改讀欄位**（#129）：判定卡第一行 `<狀態>：<下一步>` 不變；第二行固定為 `狀態=<四值之一>; 受驗狀態=<SHA[+指紋]|非 git>; 輪次=<n>`，取代卡尾的受驗狀態行，Claude 與 Codex 的 verifier 同步；delta brief 要寫第幾輪。`usage-review` 的 `verifier` 與 `weekly` 判定、首輪只讀這行，缺或不合法歸 `(invalid-fields)`，舊格式回報全在這類。symlink 安裝 pull 後即生效；Codex 要跑 `python3 scripts/sync-codex-agents.py --apply --update` 重裝 agent TOML。
- **`result.md` 的 `Pending authorization`／`Blocker` 只收「無」「有」，補充寫在 `Open questions`／`Notes`**（#126）：`worktree-clean-check.py` 對這兩欄「無」通過、「有」擋下，其他值以「格式不對」擋下並寫明可填的值；`Blocker` 後面新增的 `Open questions`（待答題號）與 `Notes`（已答的題、範圍外後續、補充）給人看、不判讀，多行與全形標點都不擋。`issue-status.py`、`worktree-session` skill 模板、handoff §5 同步。舊寫法判定不變（整欄只寫「無」照過、其他照擋），已開著的 session 不必改寫。symlink 安裝 pull 後即生效；正在跑的監看要重掛才會套用新的欄位讀法。
- **`issue-status.py --watch` 對等 merge 的 worktree 每 1 分鐘重查 PR**（#125）：`result.md` 自報 `done`、上次查到 OPEN PR 的 worktree，PR 查詢快取滿 60 秒就重查，使用者在 GitHub 上 merge 後約 1 分鐘內報交付；其他 worktree 維持 5 分鐘（共用 `gh` 額度）。symlink 安裝 pull 後即生效；正在跑的監看要重掛才會套用。
- **盤點 session 只要還有沒清的 issue worktree 就一直掛著監看**（#122）：`worktree-session` skill §2 與 `references/cli.md` 把掛監看的條件改成跟角色無關。起了有 worktree 的 session 的那個 session（含旁支 session、沒有交接卡就接手的、使用者說「派出去就好」的）都要掛，只有使用者明說停掉才停。收到 `delivered` 後只要還有沒清的 worktree，就在回覆使用者之前重掛、不問；新 session 開在別的 repo 時加上它的 `--repo`。使用者只給一句指令也照寫 brief 與 `result.md`。旁支 session 收到 `delivered` 照「直接清」清自己起的 worktree。symlink 安裝 pull 後即生效。
- **`result.md` 的 `Pending authorization`／`Blocker` 沒待辦時整欄只寫「無」**（#119）：`worktree-session` skill §2 的模板、說明與 brief 句寫明這兩欄不接括號或延續行、答完的題從欄裡拿掉，已答的題、不在本票範圍的後續與補充說明寫在 `result.md` 最前面、`Issue:` 之前的備註段；`worktree-clean-check.py` 對這兩欄的判定不變，「無（…）」照擋。symlink 安裝 pull 後即生效；已開著的 issue session 下次寫 `result.md` 時照新寫法。
- **`issue-status.py --watch` 等 worktree 閒置才報交付**（#118）：交付時 issue session 還在跑工具、或背景的 `gh run watch` 之類還沒結束（`worktree-clean-check.py` 的閒置判定會擋），監看先不報，閒置了才印 `delivered:`；等滿 15 分仍不閒置（dev server 這類）照報一次並附原因。每筆交付最多叫醒盤點 session 一次，等待計時記在 `~/.cache/issue-status-watch/held.json`、重掛接著算。symlink 安裝 pull 後即生效；正在跑的監看要重掛才會套用。
- **清理檢查不再把檔名含 Credential 的編譯產物當成憑證**（#117）：`worktree-clean-check.py` 對路徑最後一段是 `*.class`／`*.dex`（英數、`_`、`$`）或 Xcode 索引 `records/<ID 末兩碼>/<原始檔>-<ID>` 的檔不比對 `*credential*`，iOS／Flutter build 過的 worktree 不會再因 `ASCredentialIdentity.h-…`、`InternalAuthCredential$Companion.class` 這類檔擋下直接清；其他憑證形狀與目錄名照比，放在 build 目錄裡的 `credentials.json`、`.env`、`*.pem` 照擋。symlink 安裝 pull 後即生效。
- **`issue-status.py --watch` 的交付事件帶上清理檢查指令**（#116）：每行 `delivered:` 尾端接 ` || next: ` 與該 worktree 的 `worktree-clean-check.py` 指令（絕對路徑、不帶 `--user-authorized`），並寫明 exit 0 照 worktree-session skill §3「直接清」收尾、事後回報一行，exit 1 才把原因回報給使用者；沒讀過 skill 的接手盤點 session 也拿得到下一步。單次列表不變。symlink 安裝 pull 後即生效；正在跑的監看要重掛才會帶上。

## 2026-12-05

- **`ticket-format` 要求每個問題寫具體情境與範圍邊界**（#111）：〈要做什麼〉的每個問題先用一個具體例子寫誰、在什麼狀態、做了什麼、會怎樣，規格差異寫在後面；用詞跟實際範圍一樣大，容易被誤以為包含的相鄰情況寫明不會走到。symlink 安裝 pull 後即生效。
- **Orca launch 前要先確認 repo 已登記**（#110）：`worktree-session` 的 `references/cli.md` launch 規則補一條：repo 沒登記時 `orca worktree create` 回 `agent_session_operation_unknown` 且什麼都沒建，帶 `--retry-launch` 重送也一樣；先用 `orca repo show` 查，回 `repo_not_found` 就 `orca repo add --path <repo>` 再重跑 create。同一 PR 把本 repo `CLAUDE.md`／`AGENTS.md` 的 Python 測試指令改成兩條 `python3 -m unittest discover`（收到的測試與 pytest 相同，不必裝 pytest）。symlink 安裝 pull 後即生效。

## 2026-12-04

- **收尾訊號統一為 `result.md` 的 `Status: done`**（#105）：每個被起、有自己 worktree 的 session 都寫 `result.md`，做完就寫 `done`，PR 還開著也一樣；merge 了沒由 `worktree-clean-check.py` 從 PR 與 git 推導（同一個 worktree 的多個 PR、多條 branch 逐條判），merge 後不必回頭改 `result.md`，PR 的 merge 題目不列進 `Pending authorization`。舊值 `merged` 照認，已開著的 session 不必改寫。`issue-status.py --watch` 對 `done` 只在查得到 PR 且沒有 OPEN 時報交付；看板把 `done` 對到 completed。symlink 安裝 pull 後即生效。

- **session 名稱改成看得出所屬 main**（#103）：盤點 session 是 `main-<repo 縮寫>-<MMDD>-<流水號>`，它起的 session 一律 `sub-<repo 縮寫>-<票號或主題>`（取代 `issue-`、`side-`、`takeover-`），接手 session 沿用被接手者的名稱；每份 brief 與接手提示多一行 `Report to: <main 名稱>`，被起的 session 要回訊息時以這行為準。規則在 `worktree-session` 的 `references/cli.md`「session 名稱」。symlink 安裝 pull 後即生效；已開著的 session 不必改名，要換就在該分頁打 `/rename`。

## 2026-12-01

- **Orca 看板欄位改由 hook 跟著 `result.md` 的 Status 自動設定**（#102）：新增 `PostToolUse` hook `hooks/orca-board-sync.sh`，Write、Edit 或 Bash 改了 worktree 的 `.worktrees/result.md` 的 `Status`，就照原對照表設 Orca 看板欄位（等使用者的標未讀）；`worktree-session` 不再要求 issue session 自己跑 `orca worktree set`。**要動手**：把 `global/claude/settings.snippets.json` 裡 matcher 為 `Write|Edit|MultiEdit|Bash` 的那段追加進 `~/.claude/settings.json` 的 `hooks.PostToolUse`（見 `docs/install.md`「選配：result.md 的 Status 同步 Orca 看板」），新開的 session 才會生效；沒登記時看板不會再有人同步。Codex 起的 issue session 沒有對應 hook。

- **移除實驗性的 session-watch mod**（#101）：`mods/session-watch/`、`scripts/session-watch.py` 與其測試已刪；`worktree-session` 的 `references/cli.md` 主 checkout 接手 session 的啟動指令拿掉 `--plugin-dir`，仍用 `claude -n main-<MMDD>` 啟動時命名。已經帶 mod 開著的 session 本身照常運作，但 pull 之後它的 pane 讀不到狀態表腳本，標題會變成「讀取失敗」、只留上一輪的列，不要當成現況看（讀碼推論，未實跑）；照新指令重開就不帶 mod；舊指令的 `--plugin-dir` 指到已刪的路徑時，`claude -p` 照常執行（互動模式未實跑）。之後看各 issue session 狀態用 Orca 側欄、`orca worktree ps`，或 `python3 scripts/issue-status.py --repo <repo>`。主 checkout 若留有被 ignore 的 `mods/session-watch/.claude-plugin/types/`，pull 後手動刪掉 `mods/`。

## 2026-11-30

- **寫給使用者的回報先分流待決選擇**（#98）：`handoff` 新增 §5「決策題分流」：同時可逆、在 brief 範圍內、有可查依據的建議、不屬於需要當次授權的動作、不落高風險側的選擇直接照建議做，列進回報的「已照建議做，可改」（每項附怎麼改回）；其餘才問，每題帶背景、選項、建議與不回答時的做法，題號固定，放在回報最前面。`worktree-session` §2 的 brief 句與 `result.md` 的 `Pending authorization`／`Blocker` 欄說明改成引用這節（欄位不變），`docs/dispatch.md` §5 與 Codex `rules/dispatch.md` §4 加指向。需要當次授權的動作清單與 brief 授權上限不變。symlink 安裝 pull 後即生效；已寫好、還沒起 session 的 brief 要換成新的 brief 句才會帶到。

- **usage-review 新增 `human` 子命令**（#95）：按週量使用者親手打的訊息數、merge 放行／「做完」／清或關的占比、每個 merge 對應幾則、merge 前等待、編號決策的接受比例、清理檢查分自動與使用者授權的通過率與被擋原因，可選加外部 review 行內留言；extract 要加 `--human-text`（資料檔會含訊息原文，分享前先檢查）。分類是啟發式，口徑和 11-30 一次性腳本不同。repo-only skill，pull 後即生效，不用動手。

- **worktree 收尾不必再等使用者說「做完」**（#96）：`worktree-clean-check.py` 把 idle session 自己的 language server、MCP server（同一個 terminal 前景 process group、沿途執行檔名都是 `HELPER_NAMES`／`HELPER_NAME_RE` 認得的，含 `npx` 起、不帶參數的 `npm exec <套件>`）當成 session 的一部分；Bash 背景工作照擋。`result.md` 的 `Branch`、`Base SHA`、`Candidate SHA`、`Dirty`、`Merged` 改由腳本從 git 與 PR 取，缺或寫錯都不擋（重複或接延續行照擋）；`result.md` 的修改時間早於 PR 的 merge 時間、或早於 worktree HEAD 最後一次移動（commit、切 branch、reset 這類）會擋，同一個 worktree 再 merge 下一個 PR 要重寫；`issue-status.py` 在 `merged` 且 PR head 等於 HEAD 時也不再因這幾欄判 `unknown`。symlink 安裝 pull 後即生效；會在 worktree 裡裝專案層 skill（例如 `impeccable install`）的 repo，要在該 repo 忽略安裝出來的路徑。

- **主 checkout 的盤點 session 名稱改成 `main-<MMDD>`**（無 PR）：原本的 `inventory-<MMDD>` 不好懂；`worktree-session` 的 `references/cli.md` 兩處同步，`issue-`、`takeover-`、`side-` 不變。symlink 安裝 pull 後即生效；已開的 session 不會自動改名，要換就在該分頁打 `/rename main-<MMDD>`。

## 2026-11-27

- **新增共用 skill `ticket-format`**（#90）：開 ClickUp 票、開 GitHub issue、改票描述時載入，描述固定用「要做什麼／驗收條件／不含／背景」四段，加重現步驟、設計稿、待決、完成後回報、子票順序五個選填段；依賴與母子關係走 tracker 原生欄位，後續進度寫留言。symlink 安裝的機器要補建 `~/.claude/skills/ticket-format` 與 `~/.agents/skills/ticket-format` 兩個連結（`docs/install.md` 的 skill 迴圈已含）。
- **新增選配 hook `clickup-doc-nudge.sh`**（#89）：主對話呼叫 ClickUp `get_document_pages`／`update_document_page` 時注入一句提醒（已在 context 的頁不重讀、寫完不整頁讀回、只新增段落時用 append 不重送整頁、要照著實作的規格自己讀原文），不擋呼叫；subagent 不提醒。要生效得自己把 `global/claude/settings.snippets.json` 新增的 `PreToolUse` 元素追加進 `~/.claude/settings.json`（`docs/install.md`「選配：ClickUp 文件頁讀寫提醒」）。
- **usage-review `weekly` 的「機械結案後又派 delta」少算誤判**（#87）：verifier 寫的否定句（「不是機械結案」）與條件句（「如果只改 X，可以機械結案」）不再算成機械結案；下一次 delta 的 brief 要回指上一輪判定（「上一輪 OPEN 的 FAIL…」）才算，同 session 接著做的下一個改動不算。2026-11-18～11-26 窗口從 10 降到 4，判法與剩下的誤差在 `references/caveats.md` 第 21 條。repo-only skill，pull 後即生效，不用動手。
- **日落三條零效果規則**（#86）：`docs/dispatch.md` §4 卡住換路不再派 Fable＋`codex:codex-rescue` 各出方案，換路訊號成立就停下回報使用者並重新定義問題（附不變量與失敗軌跡，與 §2 三輪回報點同一種回報，不等第三輪），Codex `rules/dispatch.md` §5 同步；高風險判斷不再加 codex 第二意見，路由卡移除「獨立第二意見」，`codex:codex-rescue` 只在使用者當次要求時用；文件首輪 verifier brief 不再附「宣稱對照」表（handoff §1、Codex 驗收模板 J／L、judgment 6），製作者自己的逐句對照照舊。量測對照起點＝本 PR 的 merge 時間；下次看文件首輪 OPEN 率是否變化（基線：有帶 49%、沒帶 28%，整體約 30%），以及同根因換層有沒有沒被回報接住、拖到第三輪以上的案例。symlink 安裝 pull 後即生效，不用動手。
- **盤點 session 的監看改用背景 Bash**（#85）：`issue-status.py` 新增 `--exit-on-event`（搭配 `--watch`，印出 `delivered`／`error:` 那一輪後就結束）；`worktree-session` 的 `references/cli.md` 改成用 Bash `run_in_background` 跑它，不再用 `Monitor`，盤點 session 不會每 30 分鐘被到期叫醒重掛。正在掛 Monitor 監看的盤點 session：`TaskStop` 停掉後照新指令重掛一次。Codex 端不變。
- **usage-review 週量測報告固定格式**（#84）：`weekly` 的報告開頭改成計分卡（🟢 變好／🔴 變壞／⚪ 持平／🟡 待觀察，±5% 門檻）與規則表，每個 🔴 要有一列 finding（根因、落點、下次的判定門檻），之後才是結論與數字；格式在 `.claude/skills/usage-review/references/report-format.md`。repo-only skill，pull 後即生效，不用動手。
- **fresh `code-review` 寫明 skill 等級參數**（#83）：`docs/dispatch.md` §3 與路由卡規定派 fresh review 時 prompt 寫 `/code-review medium <目標>`，Opus（`effort: high`）與 Fable（`effort: medium`）都用 `medium`，不跟著 agent `effort` 調。量測對照起點＝本 PR 的 merge 時間（`gh pr view 83 -R FatJohn/agents-guideline --json mergedAt`）；之前的 review 成本混入了 `high` 等級參數這個變因。symlink 安裝 pull 後即生效，不用另外設定。

## 2026-11-26

- **新增本檔與記錄規則**（#82）：之後 PR 改到規則、skill、agent 合約、rubric、hook、使用者會執行的腳本、安裝步驟或設定片段，或 merge 後要使用者動手時，同一個 PR 要在這裡補一筆（門檻與時點見 `.claude/skills/maintain-guideline/SKILL.md` §2）。維護者照做即可，不用另外設定。
- **commit 閘門擋專案真名**（#80）：本 repo 加了 `.githooks/pre-commit`、`commit-msg`，staged 檔案或 commit message 含 repo 外名單裡的名字就擋下。要 commit 本 repo 的維護者：照 `docs/install.md`「本 repo 的 commit 閘門：擋專案真名」設 `core.hooksPath` 與名單路徑；沒設定的 clone 只印一行提示、照常放行。
- **派出去的 session 帶固定名稱**（#81）：issue session、接手、旁支、盤點 session 啟動時命名為 `issue-<issue>`、`takeover-<主題>`、`side-<brief 名>`、`inventory-<MMDD>`（Codex 端只給建議名稱，由使用者自己命名）；`require-issue-session-model.sh` 的 fallback 提示同步改成 `-n issue-<issue>`。symlink 安裝 pull 後即生效；在主 checkout 用 `claude --resume` 找 issue worktree 的 session 要按 `Ctrl+W`。
- **刪除 `v1` tag**（無 PR）：遠端已刪除，舊歷史含非公開專案名稱；`v3` tag 不受影響。新 clone 拿不到 `v1`（`git fetch origin tag v1` 會失敗），但既有 clone 的本機 `v1` 不會因 pull／fetch 消失：在其他機器的 clone 跑 `git tag -d v1`，清掉之前不要跑 `git push --tags`，否則會推回公開 repo。
