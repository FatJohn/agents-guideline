# 檔案結構

<!-- 型別：參考 -->

> 完整檔案表與各角色的設計說明。`README.md`／`README.zh-TW.md` 的目錄地圖只列頂層目錄，逐檔用途看這裡。安裝對應（哪個檔裝到 `~/.claude`、`~/.codex`、`~/.agents` 的哪裡）在 `docs/install.md`「安裝對應」。

repo 根目錄的 `CLAUDE.md`／`AGENTS.md` 是本 repo 自己的專案規格（怎麼維護這個 repo），內容相同、改一邊同步另一邊，不是全域入口；全域入口在 `global/`。

## Claude 每 session 自動載入

固定 context 成本，只放每次都要的。

| 檔案 | 用途 |
|------|------|
| `global/claude/CLAUDE.md` | 全域入口：邊界六條、路由表、Bootstrap；以 `@~/.claude/host-facts.md` 匯入本機事實（裝在 `~/.claude/CLAUDE.md`） |
| `global/shared/hosts/<key>.md` | 單機事實（身分、驗證能力、環境陷阱），**每台機器只裝自己那份**到 `~/.claude/host-facts.md`；新機器由 AI 照 `docs/new-host.md`「新機器建檔」建檔 |
| `global/shared/rules/judgment.md` | 判斷準則：15 條編號規則（完成的條件、殘留掃描、驗收停止端、可證偽宣稱、放寬防線、除錯前驗環境等），裝在 `~/.claude/rules/`；訂條理由與正反例在 `docs/judgment-rationale.md` |
| `global/claude/route-card.md` | controller 路由卡（何時必須派工、角色表、brief 必含欄位、指向 `docs/dispatch.md`）；由 SessionStart hook 只注入主對話，subagent 不繼承 |

## 按需

不自動載入，用到才讀。

| 檔案 | 用途 |
|------|------|
| `docs/dispatch.md` | 驗收、派工與修正：驗證不自驗、修正與驗收輪次、派 verifier／fresh review／查詢型 subagent 的合約與回報、卡住時換路、何時問使用者、主對話 context 管理 |
| `global/shared/skills/handoff/SKILL.md` | 四張固定卡：brief 卡、回報卡、verifier 判定卡、session 交接卡 |
| `global/shared/skills/git-commit/SKILL.md` | commit message 固定格式與 squash merge 標題；專案規格有自己的慣例時以專案為準 |
| `global/shared/skills/create-pr/SKILL.md` | 分析 branch 變更並準備 Pull Request；`scripts/fresh_stamp.py`（純標準庫）依各次 fresh 驗收印出 PR 描述的 `Fresh-verification` 驗收戳記一行 |
| `global/shared/skills/worktree-session/SKILL.md` | 開工預設在 worktree、互相獨立的 issue 一 issue 一頂層 session（盤點 session 的 brief、launch、result 欄位、票佇列檔）、清理；`references/cli.md`（Orca／純 shell／分頁起 issue session 的實測指令、stop 與清理）、`worktree.md`（位置、忽略、清理的證據條件）、`container.md`（容器契約：五個動作、不隨容器變的東西、換容器要動的檔、Orca／shell／Herdr 對照）、`queue.md`（票佇列檔：位置、格式、誰能寫、各事件怎麼改、刪除規則、與 tracker 比對的步驟） |
| `global/shared/skills/writing-principles/SKILL.md` | 長存文件（README、接入指南、設計說明、流程、參考頁、wiki 頁）的 12 條寫作原則；`scripts/check_docs.py`（純標準庫）判機械項，其餘由 verifier 抽樣；`references/sources.md` 收出處短引、`references/examples.md` 收改寫前後片段 |
| `global/shared/skills/agent-rules/SKILL.md` | 替任何專案 repo 建立或稽核 AGENTS.md／CLAUDE.md 的程式碼規則：三層盤點、機械可驗的規則降級成 lint 或 CI 檢查、常駐檔每行能否單獨判斷適用性、單一來源產生索引；`scripts/rules_index.py`（產生索引、回寫常駐檔區塊、核對 reviewer 版本 ID／severity）、`scripts/active_lints_dart.py`（解 `analysis_options.yaml` include 鏈列出啟用 lint）、`scripts/active_lints_android.py`（合併 `lint --show`、Gradle `lint {}` 與 `lint.xml` 列出啟用 issue）、`references/{typescript-eslint,dart-flutter,kotlin-android,swift-ios}.md`（各語言的啟用規則查法與散文規則對應表）、`references/report-template.md`（給人讀的稽核報告結構） |
| `global/shared/skills/layer-audit/SKILL.md` | 唯讀稽核任何 repo 的防線層：結構、機器擋、跑起來驗、文字規則、獨立審查各查有沒有啟用、CI 有沒有跑、違規會不會讓 CI 失敗，輸出狀態與證據、不打分數；`scripts/layer_audit.py`（純標準庫，解析 GitHub Actions 並展開 package scripts／Makefile／shell 腳本）、`agents/openai.yaml`（Codex 端只允許顯式呼叫）；列出啟用規則指向 `agent-rules` 的語言頁 |
| `global/shared/skills/ticket-format/SKILL.md` | ClickUp 票與 GitHub issue 共用的標題與描述格式：標題規則、prefix 與 label 何時加、段落（情況、要做什麼、驗收條件、不含、背景）加五個選填段（重現步驟、設計稿、待決、完成後回報、子票順序）、依賴與母子關係走 tracker 原生欄位、不寫路徑與程式碼片段、括號補充拆句、後續變動寫留言；舊段落名的去處對照表；外部出處在 `references/sources.md`；沒有腳本 |
| `global/shared/skills/k8s-manifest-review/SKILL.md` | 寫或改 K8s manifest、Dockerfile 之後或被要求審查時的步驟：先讀被審 repo 的專案規定（讀不到要寫明，衝突時專案優先）、對展開後的結果跑 `kustomize build`／`kubeconform -strict`（加 CRD schema）／`kube-linter`（預設規則）與 `hadolint`，工具沒跑不算通過；再由沒參與撰寫的 reviewer 照判斷清單（manifest、Dockerfile、兩者之間要對上的值）判，每條結論附出處；不連 cluster；沒有腳本，驗收夾具在 `tests/fixtures/k8s-manifest-review/` |
| `global/shared/skills/mobile-simulator/SKILL.md` | 需要模擬器時怎麼開、怎麼收、怎麼清舊的（macOS）；`scripts/sim.sh`（bash，要 `jq`）：iOS 用 iPhone 17e，被占用時臨時建一台備用機；Android 每個 session 現建一台繁體中文、可用鍵盤的 AVD；`stop` 時刪掉備用機與 AVD，它下載的系統映像只留最新的 |
| `global/shared/skills/verify-recipes/SKILL.md` | 替任何專案 repo 寫使用者視角的驗證食譜（`docs/verify-recipes.md`）：每個使用者看得到的功能一節，固定欄位怎麼走到、驅動、看到什麼算過、陷阱、驗證紀錄；不放實作細節，每條在本機 clone 實跑過才算，至少一節做反向驗證；`agents/openai.yaml`（Codex 端只允許顯式呼叫）；沒有腳本 |
| `global/shared/rubrics/document-quality.md` | 文件類產出的逐條驗收判準（verifier 讀） |
| `global/shared/rubrics/code-change.md` | 程式碼變更的逐條驗收判準（含殘留掃描、作假偵測與失敗路徑） |
| `global/shared/rubrics/research-analysis.md` | 研究與盤點類產出的逐條驗收判準 |
| `global/shared/rubrics/review-findings.md` | review finding 的品質判準（失敗情境、斷言前查證、嚴重度、不要留言的事）；fresh code-review 的 brief 與 Codex `reviewer` 合約引用 |
| `global/claude/agents/verifier.md` | fresh-context 驗收者：含「找碴範圍」與收斂標記；高風險驗收用同一個角色，派工一律顯式 `model: opus`（升 `fable` 的條件見 `docs/dispatch.md` §1『驗證不自驗』） |
| `global/claude/agents/brief-writer.md` | 替盤點 session 查票與 source、寫 issue session 的 brief 草稿（Sonnet high）；只寫草稿，授權段由盤點 session 填 |
| `global/claude/hooks/controller-context.sh` | SessionStart hook，把 `route-card.md` 注入主對話，盤點 session compact 後另加「先重讀交接卡與票佇列檔」與寫卡之後使用者說過的原話；卡片不存在就靜默略過。另往 `CLAUDE_ENV_FILE` 寫一行，讓 Bash 工具的 zsh 不帶使用者 alias、glob 比對不到時不報錯 |
| `global/claude/hooks/block-ci-edit.sh` | PreToolUse hook，擋主對話用 Edit／Write 靜默改 `.github/workflows` 與 `.github/actions`，訊息要求先給使用者看 diff 取授權（選配） |
| `global/claude/hooks/require-issue-session-model.sh` | PreToolUse hook，`orca worktree create`／`orca agent launch` 帶 `--agent claude`、`claude -w` 啟動，或 `orca terminal create --command` 起帶 `-n` 的 `claude`，卻缺 `--model` 或 `--effort` 時擋下，訊息指向 `scripts/launch-issue-session.py`；手打名稱帶 `(<n>)` 的接手啟動一律擋下，訊息指向 `scripts/launch-takeover.py`；規則在 worktree-session `references/cli.md`（選配） |
| `global/claude/hooks/block-adhoc-simulator.sh` | PreToolUse hook，擋主對話與 subagent 自己跑 `simctl create`／`clone`、`avdmanager create avd` 這類建裝置的指令，訊息指向 `mobile-simulator` skill 的 `sim.sh`（選配） |
| `global/claude/hooks/block-gh-private-names.sh` | PreToolUse hook，在任何目錄用 `gh` 寫 issue、PR、留言或 review 到本 repo 時（名單取自本 repo clone 的 `privateNames.file`，沒設就不檢查），標題或內文含名單裡的真名、或執行前讀不到內文就擋下；判斷在 `scripts/private-names-check.py` 的 `gh` 模式（選配） |
| `global/claude/hooks/allow-git-c-projects.sh` | PreToolUse hook，對 `$HOME/Projects/`（或 `GIT_C_ALLOW_ROOT` 指定的根目錄）底下嚴格形狀的 `git -C <path> worktree remove`／`branch -D`／`push`（指令裡不帶強制、刪除 refspec 與其他 option），以及 `status`、`diff`、`log`、`show`、`rev-parse`、`rev-list`、`merge-base`、`ls-files`、`fetch`、`add`、`commit`（旗標限逐子命令清單）回 allow，其餘不表態（選配） |
| `global/claude/hooks/context-size-nudge.sh` | PostToolUse hook，主對話 context 到 300K 時注入一句提醒（一般 session 寫交接卡、開新 session；盤點 session 寫好佇列檔與交接卡、留在原分頁），每跨一個 100K 級距一次；subagent 不提醒（選配） |
| `global/claude/hooks/inventory-session-name.sh` | 不是 hook：`context-size-nudge.sh`、`controller-context.sh` 與 `brief-writer-nudge.sh` 共用的查詢，session id 對應的名稱是盤點格式時印出名稱與它自己的交接卡路徑 |
| `global/claude/hooks/memory-size-nudge.sh` | PostToolUse hook，Write／Edit 到 `MEMORY.md` 後量大小，達 20,000 bytes 或 160 行時注入一句整理提醒，指向 `docs/design/memory-layers.md`（選配） |
| `global/claude/hooks/orca-board-sync.sh` | PostToolUse hook，Write／Edit／Bash 之後讀所在 worktree 的交付檔（`.worktrees/result.json`，過渡期 `result.md`），`Status` 變了就把 Orca 看板欄位設成對應值；沒裝 Orca 或不是 Orca 的 worktree 時靜默（選配） |
| `global/claude/hooks/clickup-doc-nudge.sh` | PreToolUse hook，主對話呼叫 ClickUp 讀頁／寫頁工具時注入一句省 context 的做法（不重讀、不整頁讀回、只新增時用 append 不重送整頁），不擋呼叫；subagent 不提醒（選配） |
| `global/claude/hooks/brief-writer-nudge.sh` | PreToolUse hook，盤點 session 讀票時提醒寫 brief 要派 `brief-writer`，20 分鐘一次，不擋呼叫（選配） |
| `global/claude/config/ripgreprc` | 讓 Bash 的 `rg` 預設 `--hidden` 並排除 `.git`（選配） |
| `global/claude/settings.snippets.json` | 要手動併入 `~/.claude/settings.json` 的 hook 與 `env` 片段，不整檔覆蓋 |

`verifier.md` 的 name 與 description 會出現在每 session 的可用 agent 清單裡，正文只在該角色被派工時進入 subagent context。

## Codex

Codex 只自動取得 `~/.codex/AGENTS.md` 的路由，依其中條件按需讀下列檔與共用 skill；共用的 `global/shared/**` 與 Claude 側是同一份。

| 檔案 | 用途 |
|------|------|
| `global/codex/AGENTS.md` | Codex 全域入口：與 Claude 入口同組的邊界六條、路由表、Codex 注意事項、Bootstrap |
| `global/codex/rules/dispatch.md` | Codex 調度：六個角色的 mapping、named-first → `default` runtime adapter、controller 開工前的 plan、四類 subagent、卡住換路、驗證不自驗 |
| `global/codex/rules/delegation-templates.md` | A／B／C／F／G／J／L 七份 logical-role 派工模板與共用 adapter envelope |
| `global/codex/hooks/context-nudge.py` | 選配的 `PostToolUse` hook，主對話達到換手門檻時提醒一次 |
| `global/codex/hooks/inventory-session-start.py` | 選配的 `SessionStart` `^compact$` hook：只替有精確 `session_id` 盤點卡的主對話提醒重讀交接卡與票佇列檔；不自動改 `~/.codex/hooks.json` |
| `global/codex/agents/brief_writer.toml` | Terra／high／workspace-write，只新建指定 issue brief 草稿 |
| `global/codex/agents/scanner.toml` | Luna／medium／read-only，答案在檔案裡的精確掃描 |
| `global/codex/agents/explorer.toml` | Terra／medium／read-only，要歸納推理的 repo 探索與外部研究 |
| `global/codex/agents/reviewer.toml` | Terra／high／read-only，程式碼 diff 的 fresh review |
| `global/codex/agents/verifier.toml` | Terra／high／workspace-write（只寫 repo 外探針目錄），一般 fresh-context 驗收 |
| `global/codex/agents/sol_verifier.toml` | Sol／high／workspace-write（只寫 repo 外探針目錄），高風險 fresh-context 驗收 |

Codex 的角色選擇、runtime adapter 與卡住換路規則是 `global/codex/rules/dispatch.md` §0–§1 與 §5 的內容，這裡不重述；實作型與規劃型角色於 v4（2026-10-29）日落，已安裝的舊 TOML 由 `scripts/sync-codex-agents.py --apply --prune` 搬進 backup 目錄。TOML 安裝或角色名稱不能取代 runtime evidence；Codex custom role 名稱使用底線，以符合 `spawn_agent.task_name` 的格式限制。

## repo-only

只在本 repo 開工時由專案層載入，不安裝到任何全域位置。

| 檔案 | 用途 |
|------|------|
| `.claude/skills/maintain-guideline/SKILL.md` | 系統維護協議：權限分級、兩平台同步矩陣、修改流程、教訓寫回、瘦身與日落條款、路由完整性 |
| `.claude/skills/usage-review/SKILL.md` | 量 Claude Code 本機 session jsonl 的用量與派工行為（只解析 Claude Code）：`scripts/extract.py` 把 jsonl 正規化成單一 JSON（`references/schema.md` 定義欄位）、`scripts/report.py` 十三個子命令只讀該 JSON，`scripts/pricing.json` 是外置價格表，`references/caveats.md` 收攏已知陷阱 |

## docs、scripts、tests

| 檔案 | 用途 |
|------|------|
| `README.md`／`README.zh-TW.md` | repo 概覽入口（英文／繁體中文，章節對應）：定位、核心概念、安裝入口、目錄地圖 |
| `CHANGELOG.md` | 制度的行為變更紀錄（按日期，附 PR 編號與使用者要做的事），給裝了這套制度的人 pull 後看；記錄門檻與時點見 `.claude/skills/maintain-guideline/SKILL.md` §2；只有中文 |
| `docs/install.md` | 完整安裝步驟：`agl` 指令、Claude Code、Codex、Windows（PowerShell）、實體檔同步版、從 v1 升級、本 repo 的 commit 閘門；只有中文 |
| `docs/new-host.md` | 新機器建檔（5 分鐘探測清單）；只有中文 |
| `docs/design/mechanism.md` | 運作機制說明：五個時刻各載入什麼、各支 hook 補哪條規則、`settings.json` 依賴的欄位、重建一台機器兩半各要補什麼；只有中文 |
| `docs/repo-layout.md` | 本檔 |
| `docs/lessons.md` | 活躍教訓日誌：只留還沒有任何一層承接的條目，不裝進全域 |
| `docs/lessons-archive.md` | 已由結構、hook、腳本、測試或判準文字承接的歷史教訓（保留原文，作為該規則的來歷） |
| `docs/judgment-rationale.md` | `judgment.md` 各條的來歷、理由與正反例 |
| `docs/rule-enforcement.md` | 規則由什麼強制：judgment、路由卡、入口邊界、hook 與腳本閘門各對到 hook／腳本／測試／設定／verifier 合約／文字；`maintain-guideline` §3、§5 用它決定升級或刪文字，`tests/test_rule_enforcement.py` 擋它過時 |
| `scripts/codex-exit-check.py` | Codex issue session 退出前的唯讀、fail-closed 證據檢查；只有完整核對 target 後才讓既有清理 checker 暫時放行精確 PID，不送 `/exit` 或刪除資源 |
| `scripts/worktree-clean-check.py` | 既有 worktree 直接清理的 fail-closed checker；涵蓋交付、PR/base、工作區、隱藏資料、process 與 Claude regression |
| `scripts/scratch-clean.py` | worktree 清理前依 `Scratch copies` 宣告檢查並刪除 repo 外暫存副本 |
| `scripts/tests/test_codex_exit_check.py` | Codex 退出前檢查的 isolated positive／abnormal／fail-closed fixtures |
| `docs/agents-md-tidy.md` | 整理某個專案的 `AGENTS.md`／`CLAUDE.md`：值不值得做的門檻、盤點用的 prompt、改檔的完成條件；由 `agent-rules` skill〈不做〉指過來 |
| `docs/skill-ablation.md` | 刪 skill、docs 或常駐檔的文字前後怎麼用 `claude -p` 對照實跑：載入兩版、寫情境、事先定判定規則、避免互相污染，附可取出的腳本；由 `maintain-guideline` §2 指過來 |
| `docs/debug-environment-first.md` | 除錯前的環境事實檢查清單與量測方法自證陷阱；`judgment.md` 13 只留判準與指向 |
| `docs/harness-facts.md` | 查證過的 harness 事實（model／effort 可填值、`isolation: worktree`、hook 注入等） |
| `docs/hosts-detail.md` | 各機器工具鏈與版本明細（探測快照） |
| `docs/skill-catalog.md` | 各類任務用哪個 skill／plugin，含 Figma 在 MCP 缺席時的 curl fallback |
| `docs/design/memory-layers.md` | 記憶、交接卡、票佇列檔、repo 文件的分工，auto-memory 的整理規則，Codex 不接 auto-memory 的理由 |
| `docs/reviews/codex-named-agent-registration.md` | Codex named agent 實體 TOML 同步、註冊實測差異與限制 |
| `docs/reviews/codex-tooling-audit-*.md` | Codex 的 LSP／語意工具、plugin／skill context 盤點與瘦身 |
| `docs/reviews/orca-cli-probes.md` | worktree-session `references/cli.md` 各條規則背後帶日期的 Orca／Claude CLI 實跑與量測紀錄（原文搬出，現行做法以 cli.md 為準） |
| `docs/reviews/verification-policy-history.md` | 驗收政策的歷史背景與 `fable` 升檔訊號清單 |
| `docs/reviews/` | 帶日期的量測、試行、審查、計畫與 brief，查詢用、不是現行規則：`dispatch-cost-review-*`、`worker-sonnet55-trial-*`、`issue-session-trial-*`、`v3-trial-*`、`v4-*`、`workflow-cost-improvement-brief-*`（派工成本與 model 試行）；`parallel-dispatch-design-*`（2026-09 同 issue 內切片平行的設計，v4 日落）；`codex-tooling-audit-*`、`codex-named-agent-registration`（Codex 工具鏈盤點與 named agent 診斷）；`restructure-plan-*`、`global-policy-ownership-review-*`、`global-rules-token-review-*`、`agents-guideline-self-review-*`（全域規則重構的計畫與輸入審查）；`verification-policy-history`、`verification-round-inventory-*`（驗收政策的歷史背景與輪次盤點）；`ade-survey-*`（issue session 容器的調查：Orca 近況、Herdr 評估、搬移成本與決定）；`decision-triage-ab-*`（`handoff` §5 決策題分流上線前的新舊版夾具對照）；`watch-gap-*`（盤點 session 有沒清的 issue worktree 卻沒有監看的實例、成因與夾具重現）；`superpowers/`（2026-07 的 Codex 路由 plan／spec） |
| `scripts/agl.py` | 給人打的指令入口 `agl`：`install`、`doctor`、`update`，並轉呼叫人會手打的腳本；安裝清單取自 `sync-profile.py`，用法見 `docs/install.md`「agl：安裝、檢查、更新用的指令」 |
| `scripts/sync-profile.py` | 把 `global/` 寫成 `~/.claude`、`~/.codex`、`~/.agents` 的實體檔複本（不能提權的機器用），偵測並列出 v1 舊安裝殘留 |
| `scripts/sync-codex-agents.py` | 把 `global/codex/agents/*.toml` 寫成 `~/.codex/agents` 的實體檔 |
| `scripts/dispatch-usage.py` | 日落審查用：量主對話自寫與派 subagent 的使用率（量法見 `maintain-guideline` §5） |
| `scripts/stall-check.py` | 列出本機每個 claude session 的靜默時間與卡住的位置（盤點 session 用） |
| `scripts/issue-status.py` | 一次列出一或多個 repo 每個 issue worktree 的狀態；`--watch` 持續監看、某個 worktree 交付時才印一行（盤點 session 用，對 repo 唯讀） |
| `scripts/launch-issue-session.py` | 起一個或多個（並行）Claude issue session：Orca 登記檢查、建 worktree、以 `claude -n` 啟動並命名、brief 送達確認，每個 issue 印一行結果（盤點 session 用） |
| `scripts/launch-takeover.py` | Claude session 換手：開接手 session（取編號、沿用目前的 model 與 effort、確認提示送達），再把自己改名為【已交接】，印一行結果；送達判定沿用 `launch-issue-session.py` |
| `scripts/frontmatter.py` | 腳本共用的檔頭解析（`---` 之間每行 `key: value`，其他寫法報行號拒絕），不能單獨執行；目前由 `launch-issue-session.py` 讀 brief 開頭用 |
| `scripts/private-names-check.py`、`.githooks/{pre-commit,commit-msg}` | 本 repo 的 commit 閘門：staged 檔案或 commit message 含 repo 外名單裡的專案真名就擋下（`core.hooksPath` 啟用，見 `docs/install.md`「本 repo 的 commit 閘門：擋專案真名」）；`gh` 模式由 `block-gh-private-names.sh` 呼叫 |
| `scripts/worktree-clean-check.py` | 判定 issue worktree 能不能不問使用者就清（盤點 session 用，唯讀、fail-closed） |
| `scripts/scratch-clean.py` | 清 issue worktree 時，檢查並刪除交付檔 `Scratch copies` 宣告的 repo 外暫存副本（盤點 session 用；先重跑清理檢查，判不出來就保留） |
| `scripts/merge-gate.py` | issue session 在條件式 merge 前跑的判定：授權引用、個人 repo、CI、review 留言、驗收狀態，唯讀 |
| `scripts/result-check.py` | issue session 寫完交付檔（`.worktrees/result.json`）就自己跑的格式檢查，與清理檢查用同一套解析；`--template` 印出可直接填的模板與會被擋的寫法 |
| `scripts/queue-diff.py` | 票佇列檔的格式檢查；給 tracker 回應的 JSON 檔時再印「檔裡缺的票」與「檔裡多的票」（盤點 session 用，唯讀、不連 tracker） |
| `scripts/changelog-release.py`、`.github/workflows/changelog-release.yml` | `CHANGELOG.md` 在 main 上變動時，把最上面的日期段發成或更新 GitHub Release（tag `changes-<日期>`；更新時 tag 移到觸發的 commit） |
| `.github/workflows/tests.yml` | 每個 PR 與每次 push 到 main 都在 macOS runner 跑 `CLAUDE.md`「測試」段的三組指令，不依改動的路徑略過；不是必過檢查 |
| `tests/test_*.py` | `agl.py`、sync 腳本、Codex compact hook、usage-review 腳本、writing-principles 檢查腳本、shell 守門腳本與 commit 閘門（`test_private_names_check.py`，假名夾具）的單元測試；樣本在 `tests/fixtures/writing-principles/`、`tests/fixtures/agent-rules/`，`tests/fixtures/k8s-manifest-review/` 是 `k8s-manifest-review` skill 的手動驗收夾具（沒有自動測試，用法見該目錄的 `README.md`），`tests/fixtures/fresh-stamp/corpus.txt` 是本 repo PR 的驗收戳記原文（`test_create_pr_fresh_stamp.py` 的語料）；`test_layer_audit.py` 的夾具 repo 在測試內建到暫存目錄 |
| `tests/size-ceilings.json` | 常駐檔與共用 skill 本文的大小上限：每檔一行，寫上限、單位、理由，已知超標的另寫凍結大小與處理它的票；`tests/test_size_ceilings.py` 讀它，是上限唯一的出處 |
| `scripts/tests/` | `changelog-release.py`、`issue-status.py`、`launch-issue-session.py`、`launch-takeover.py`、`frontmatter.py`、`stall-check.py`、`worktree-clean-check.py`、`scratch-clean.py`、`result-check.py`、`merge-gate.py`、`queue-diff.py` 的單元測試 |
| `tests/test-*.sh` | hook 與 ripgreprc 的離線斷言（`block-ci-edit.sh`、`allow-git-c-projects.sh`、`require-issue-session-model.sh`、`block-adhoc-simulator.sh`、`block-gh-private-names.sh`、`controller-context.sh`、`context-size-nudge.sh`、`clickup-doc-nudge.sh`、`brief-writer-nudge.sh`、`memory-size-nudge.sh`、`ripgreprc`），以及 `mobile-simulator` 的 `sim.sh`（假的 `xcrun` 與 Android SDK，不碰真的裝置），也由 `tests/test_shell_guards.py` 包進 pytest |

## 為什麼 Claude 側只自建 verifier 與 brief-writer

Claude 側沒有 `scanner`／`explorer`／`planner` 的等價 custom agent：內建 `Explore`／`Plan`／`general-purpose` 加上逐次指定 `model` 已經涵蓋唯讀掃描與規劃。`verifier` 需要獨立定義檔：驗收要固定綁 `opus`，寫成 standalone agent 才能把 model、effort 與角色合約一起鎖成預設，不靠每次呼叫都記得帶參數。`brief-writer` 需要獨立定義檔：除了鎖 Sonnet high，還要把 ClickUp 工具限在讀取類、把 brief 的固定段落放進角色合約，盤點 session 派工時就不必重講。`worker`（Sonnet 5.5 實作者）於 v4（2026-10-29）日落：controller 自己實作，平行開發改以多個頂層 session 各在自己的 worktree 進行，實作型 subagent 沒有剩餘用途（量測見 `docs/reviews/v4-2026-10.md`）。Agent 工具本身可以逐次帶 `effort`（見 `docs/harness-facts.md`「沒有 frontmatter effort 的 subagent」），所以獨立定義檔的價值是鎖預設，不是補足做不到的事。

## 為什麼 Claude 側沒有派工模板檔

Claude 側的派工合約併在 `docs/dispatch.md` §3『派工合約與回報』與 `handoff` skill §1『brief 卡』，沒有獨立模板檔：填空模板對 Claude 5 世代是重複投入，且範例會窄化探索。Codex 側維持 `global/codex/rules/delegation-templates.md`：它把 approved plan、寫入所有權、驗證命令與回報格式做成可核對欄位，避免 controller 只靠角色名稱推定 child 已取得完整脈絡。
