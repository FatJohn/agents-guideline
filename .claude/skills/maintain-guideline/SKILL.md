---
name: maintain-guideline
description: 修改本工作系統本身時使用——`global/**`（入口、judgment、skills、agents、hooks、rubrics、hosts、Codex rules）、本 repo 的 `CLAUDE.md`／`AGENTS.md`、`docs/lessons.md`，以及各專案 CLAUDE.md／AGENTS.md 的修改權限（內容改動先問）。內含權限分級、兩平台同步矩陣、修改流程、教訓寫回、瘦身與日落條款、路由完整性。動這些檔案之前先讀。專案程式碼規則的建立與稽核走 agent-rules。
---

# 系統維護協議

> 讀者：在本 repo 維護全域制度的 session。本檔是 repo-only skill（`<REPO>/.claude/skills/`），在本 repo 開工時由專案層載入，不裝進全域。
> `<REPO>` 是 repo 的本機絕對路徑：Claude 看 context 的「# 本機事實：」段，或 `readlink ~/.claude/CLAUDE.md` 去掉 `/global/claude/CLAUDE.md`；Codex 照 `global/codex/AGENTS.md` 的 Bootstrap。複本安裝的機器 readlink 回空，問使用者。
> 安裝形狀依機器而異：多數是 symlink（改 repo 即時生效）；不能提權的機器整套是實體檔複本；Codex agent TOML 一律是同步器寫的實體檔。步驟見 `<REPO>/docs/install.md`。

## 1. 檔案清單與權限分級

| 檔案 | 性質 | 可以自行改嗎 |
|------|------|-------------|
| `global/claude/CLAUDE.md`／`global/codex/AGENTS.md` | 全域入口 | ⚠️ 只能加或修路由行，不准把長內容塞回去；邊界六條兩邊同步 |
| `global/claude/route-card.md` | controller 路由卡（SessionStart 注入主對話） | ⚠️ 新增可以；改既有條目先問 |
| `global/shared/rules/judgment.md` | 判斷準則（每 session 常駐） | ⚠️ 新增條目可以；**修改或刪除既有判準要先問使用者** |
| `docs/dispatch.md`、`global/shared/skills/{handoff,git-commit}/SKILL.md`、`global/shared/rubrics/*.md`、`global/codex/rules/{dispatch,delegation-templates}.md` | 系統核心與驗收判準 | ⚠️ 同上 |
| `global/claude/agents/*.md`、`global/codex/agents/*.toml` | agent 定義（角色介面） | ✅ 新角色可加；改既有角色的職責先問 |
| `global/shared/skills/{create-pr,worktree-session,writing-principles,agent-rules,layer-audit,verify-recipes,ticket-format,k8s-manifest-review,mobile-simulator}/` | 其餘共用 skill | ✅ 照 §2 改；改 `description` 要同步入口路由表 |
| `global/shared/hosts/<key>.md` | 單機事實（每台只裝自己那份） | ✅ 新機器可建檔，過時事實可更新；標題以「# 本機事實：」開頭並含 hostname |
| `docs/lessons.md`、`docs/lessons-archive.md` | 教訓日誌與封存 | ✅ 隨時可加；封存**不改寫既有條目原文**（唯一例外：專案真名換代號，見 §3） |
| 本 repo 的 `CLAUDE.md`／`AGENTS.md` | 本 repo 專案規格 | ⚠️ 兩份同內容，改一邊同步另一邊 |
| `.claude/skills/maintain-guideline/SKILL.md`（本檔） | 憲法 | ❌ 動之前先問使用者 |
| 各專案的 CLAUDE.md／AGENTS.md | 專案規格，可能是團隊共用 | ❌ 內容修改先問使用者 |

覺得某條規則不合理：提出來問，不要默默繞過。

### 兩平台同步矩陣

- **共用**（`global/shared/**`）：兩個平台裝的是同一個 repo 檔，複製或 symlink 都一樣，改一處兩邊同時生效（複本安裝要重跑 sync-profile）。正文不寫只對單一平台成立的工具名與路徑，平台差異寫進該平台自己的檔。
- **平台專屬**（`global/claude/**`、`global/codex/**`）：不互抄、不互相連結。但入口「邊界」六條與路由表的語意要對齊：改其中一邊時對照另一邊，差異只能是平台措辭與工具名，改完在回報列出對照結果。
- **對照組**：

| Claude | Codex | 對齊什麼 |
|---|---|---|
| `global/claude/CLAUDE.md` | `global/codex/AGENTS.md` | 邊界六條、路由表、Bootstrap |
| `global/claude/agents/verifier.md` | `global/codex/agents/{verifier,sol_verifier}.toml` | 找碴範圍、逐條判定、收斂狀態；Codex 高風險派 `sol_verifier` 是刻意分版 |
| `global/claude/route-card.md`＋`docs/dispatch.md` | `global/codex/rules/dispatch.md` | 派工時機、升檔條件、驗證不自驗 |

沒有對照的檔是刻意的（`global/claude/{hooks,config}`、Codex 的 `delegation-templates.md` 與其餘角色 TOML），理由見 `<REPO>/docs/repo-layout.md`。

## 2. 標準修改流程

1. 確認回退路徑：`git status --short` 應為乾淨，或至少未提交變更是你自己的。**本 repo 有 git 版控，不要 `cp` 出 `.bak` 檔**，回退用 `git diff`。
2. 修改（優先新增段落，少動既有文字）。
3. 驗證：派 fresh-context `verifier` 做 read-back。Claude 端不因高風險升檔，一律顯式帶 `model: opus`（升 `model: fable` 見 `<REPO>/docs/dispatch.md` §1『驗證不自驗』）；Codex 端高風險仍派 `sol_verifier`。驗收條件至少含「與其他 global 檔無矛盾」「引用的路徑與指令存在」「兩平台對照組語意對齊」。
4. 沒有 commit 授權時不自行 commit，提醒使用者 repo 有未 commit 的變更；使用者在本 session 說了 commit、push 或開 PR，或 brief 授權段列了 push 或開 PR，就算有授權。

**新增或修改 skill／agent／rubric 檔時多一步**：在 repo 加檔不等於任何機器已安裝。新 skill 要補進 `<REPO>/docs/install.md` 的安裝清單與 `<REPO>/scripts/sync-profile.py` 的 `SHARED_SKILLS`；Codex agent TOML 跑 `sync-codex-agents.py --apply`（既有差異加 `--update`），read-back 實體檔 bytes。漏掉這步，規則會指向一個叫不出來的名字。
**新增或修改 skill 的 `description` 時再多一步**：用 `claude -p` 各跑 2 句該觸發、2 句近似但不該觸發的任務描述，以 `--output-format stream-json` 的輸出有無 `Skill` 工具呼叫判定載入，不憑回覆內容猜（Claude Code 容易 under-trigger，該用沒用比誤觸發常見）；只改說明正文不改 description 的不必跑。
**複本安裝的機器還要多一步**：平常改完即時生效的檔也要跑 `python <REPO>/scripts/sync-profile.py --apply --update`；否則 repo 改了、跑起來的還是舊的，兩邊都不報錯，`git status` 也乾淨。
**新增或擴充 hook、腳本、測試去判定某條規則時多一步**：同一次修改刪掉 skill、docs、常駐檔裡重述該判定條件的文字，不留到下一輪。
- **留下的只有三種**：何時叫用那個檢查、怎麼讀它的輸出、機器判不了的判斷。其餘沒刪的逐段在 PR 描述寫理由。
- **刪之前**：那個檢查要實跑擋下過一次並附輸出（`<REPO>/global/shared/rules/judgment.md` 9「放寬防線要實跑證據」），沒有就不刪，運作、風險、權限類的防線也不例外；再照 `<REPO>/docs/skill-ablation.md` 對照實跑新舊兩版，行為沒變差才刪，變差的還原。只搬走事故經過或日期、不動行為指示的修改不必對照實跑。
- **權限不放寬**：要刪的文字在 §1 標「先問」的檔裡時先問；刪併清單照 §5 末條先列給使用者確認；刪 `judgment.md`、`docs/dispatch.md`、路由卡的判準仍受 §5「觸發條件只有兩種」約束。還沒得到同意的段落先不刪，在 PR 描述列為待刪。
**行為變更要記進 `<REPO>/CHANGELOG.md`**：PR 改到下列任一項就必記：規則（入口、judgment、route card、`docs/dispatch.md`、`global/codex/rules/`）、skill、agent 合約、rubric、hook、使用者會執行的腳本（`scripts/`）、安裝步驟或設定片段，或 merge 後使用者要動手（改設定、重跑腳本、重掛監看）。純措辭、量測報告、`docs/lessons.md`、內部重構不記。時點：開 PR 拿到編號之後、轉 ready 或請使用者 merge 之前，在同一個 branch 加一筆到當天的日期段（沒有就新開，新的在上）。每筆一兩句，寫改了什麼行為、使用者要做什麼、PR 編號。

### 本機設定安全

- 改 `~/.codex/config.toml` 前先備份（不在 git 裡），改後驗證沒有重複的 TOML table。
- commit 前 read-back：`git status --short`、`git diff --cached`、`git stash list`。
- 平行寫入：兩平台見 `<REPO>/global/shared/skills/worktree-session/SKILL.md` §1『開工預設在 worktree』；Codex 另見 `<REPO>/global/codex/rules/dispatch.md` §2『工作目錄與執行安全』。

## 3. 教訓寫回（每次踩坑後）

寫進 `<REPO>/docs/lessons.md`，一行一條：

```
- [YYYY-MM-DD][標籤] 一句情境 → 一句教訓 → 已套用到：{檔名 或「尚未」}
```

教訓日誌留在 repo 當改善依據，**不裝進全域**、不常駐 context。

- **本 repo 是公開 repo，不寫非公開專案的真名**：外部專案標技術領域（`[flutter]`、`[android]`、`[ci]`）或代號（`project-a`、`project-b`…，新專案依序給下一個；代號對照只留本機記憶，不進 repo）；本 repo 自身工作標 `[agents-guideline]`；跨專案通用標 `[global]`。同一規則適用 docs、hosts 紀錄、commit message 與 issue，範例 repo 用 `acme/widgets`。來源追溯依教訓日期回查 `~/.claude/projects/<專案目錄>/*.jsonl`（受 `cleanupPeriodDays` 限制）。commit 當下由 `.githooks/`（`scripts/private-names-check.py`）比對 repo 外的名單擋下，啟用見 `<REPO>/docs/install.md`「本 repo 的 commit 閘門：擋專案真名」；用 `gh` 寫的 issue 與 PR 內文由 `global/claude/hooks/block-gh-private-names.sh` 擋（要登記，見同檔「選配：用 `gh` 送出前擋專案真名」），Codex 與網頁輸入仍靠自律。
- 值得寫的門檻：會讓下個 session 多花 10 分鐘以上，且從 repo／git log 看不出來。
- **情境壓在一行、上限 80 字**：只留「觸發訊號 → 該怎麼做」，事故脈絡留在當時的 PR／commit。
- **活躍教訓硬上限 8 條**：滿 8 條時，先升級或封存一條再記新教訓。
- **同一個坑踩第二次＝升級**：同一類錯出現兩次才算一類。先問使用者，提案由強到弱找去處，上一層做得到就不往下：(1) 改結構讓錯做不出來，例如用單一來源取代手抄清單、刪掉會被照抄的舊寫法；(2) hook、腳本或 CI 檢查擋下，錯誤訊息寫明該改做什麼；(3) 行為測試；(4) 文字規則（`<REPO>/global/shared/rules/judgment.md`、路由卡、入口，或 skill／docs 內文）排最後，只留給機器判不了的判斷題，因為跳過它沒有東西會失敗。提案寫明這一類錯的兩次證據、選了哪一層、為什麼更強的一層不行；新增的檢查要附它在真實舊錯誤上變紅的證據，做法照 `<REPO>/global/shared/rules/judgment.md` 6「修正者的證據」的突變紅／綠。落地時同一次修改更新 `<REPO>/docs/rule-enforcement.md` 的對應列。
- **升級落地後把該條移到 `<REPO>/docs/lessons-archive.md`**，原文全保留、只搬位置；`docs/lessons.md` 只留「尚未」有任何一層承接的條目。

## 4. 記憶寫入規則

每個 session 結束前自查一次：這個 session 有沒有該留下的資訊（使用者的偏好或糾正、跨 session 的工作狀態、工作結束後還要用到的基線、環境 gotcha、新規則）。寫到哪、什麼不寫、auto-memory 怎麼整理，照 `<REPO>/docs/design/memory-layers.md`；能進 repo 的制度照該檔「第 1 列和第 7 列怎麼分」提案進本 repo。

## 5. 瘦身協議

- **tripwire**（觸發審查，不是優化目標）：兩平台的入口、路由卡、judgment、各機器的本機事實檔與每份共用 skill 本文的上限記在 `<REPO>/tests/size-ceilings.json`，超過時 `tests/test_size_ceilings.py` 變紅，訊息寫兩條路；入口、路由卡、judgment 的上限（含已知超標的凍結值）要先問使用者才能調高。走日落審查時，不是砍到剛好低於門檻（門檻被當目標時，最先被砍的是『不算違規』邊界句）；沒碰到也可以瘦身。bytes 是常駐 context 的代理量，不等於 token。使用率用 `python3 <REPO>/scripts/dispatch-usage.py --days 45` 量。
- **硬上限**：judgment 條數（數字同上一條的檔）、活躍教訓 8 條（見 §3）。加一條要先合併或日落一條；合併後總數不超過上限、或整條搬走且不留只剩動詞與檔名的骨架，才算空出名額。每條判準目標 ≤450 bytes：觸發情境、要做什麼、不算違規、指向。機制事實、指令、數字與『不算違規』邊界砍不動而超標**不算違規**，回報實際 bytes；砍到邊界句才是違規。
- **正反例進 rationale**：✅／❌、訂條理由、事故脈絡與鄰條分工說明一律寫在 `<REPO>/docs/judgment-rationale.md` 同編號章節（原句搬入），常駐正文只留判準；判準仍要讓另一個 agent 只憑這句判得了過或不過。要省空間就整條日落或搬走。
- **驗證方法細節進 `<REPO>/docs/debug-environment-first.md`**：各工具的檢查指令、觸發詞、失敗現場寫那裡，judgment 只留一句判準與指向。
- **只在特定情境用到的內容不放常駐**：常駐＝入口、`host-facts`、`rules/judgment.md`（每 session 全文載入，subagent 也付）與 route card（只注入主對話）。維護協議、rubric、封存教訓、派工範例放 skill、rubric 或 docs。
- **單機事實放 `<REPO>/global/shared/hosts/<key>.md`**，由入口 `@~/.claude/host-facts.md` 匯入。匯入缺檔**靜默略過**，所以入口的 Bootstrap 句不能拿掉，它是唯一偵測。
- **新增、改寫或刪除 `global/shared/rules/judgment.md`、`docs/dispatch.md`、`global/claude/route-card.md` 的判準內容，觸發條件只有兩種**：(1) 使用者直接要求**修改判準**——只要求 review 不算，使用者對其中某項說「改」才算該項觸發；(2) `docs/lessons.md` 出現新條目，且寫明情境發生在**本 repo 以外的專案 session**（本 repo 自身工作的教訓標 `[agents-guideline]`，依 §3 踩第二次才算觸發）。主動 review 或瘦身掃描這類沒有事故在前的「可以更好」登記為候選：標題前綴 `candidate:` 開 GitHub issue，開之前先 `gh issue list -R FatJohn/agents-guideline --search 'candidate:'` 查重，已有就補在該 issue 下，不進 judgment。
  **不受本條限制**：(a) 已觸發修改的驗收輪次中 verifier 的發現，照 `<REPO>/global/shared/rules/judgment.md` 7『驗收的停止端』處理；(b) 搬移或改名後的路徑更新與斷鏈修正（§6）；(c) `hosts` 的事實更新。本條只管要不要開一輪修改，不管已開的那一輪怎麼收。
- **日落條款**：多數規則在補償當代模型的弱點（context 上限、自驗偏誤、記憶斷裂）。發現某條「不寫模型也自然做得到」就提案刪除：講風格偏好或通用做事方法的日落，講這個環境具體 gotcha 的保留。
- **對照強制表 `<REPO>/docs/rule-enforcement.md` 的兩個方向**：(1) 規則還在、表上標「注入文字」或「按需文字」、又被重複違反（門檻同 §3：同一類錯第二次），就在同一次修改照 §3 的順序升到更強的一層，並改該列；(2) 規則對應的錯已經被 hook、腳本、測試或設定擋住、文字卻還在，就提案刪掉那段文字；留哪幾種、刪之前要什麼證據、先問誰，照 §2「新增或擴充 hook、腳本、測試去判定某條規則時多一步」，並照下一條比對資訊量。兩個方向動到常駐判準時，仍受上面「觸發條件只有兩種」與 §1 權限約束。
- **判定「這段是重複副本」而要刪掉它之前，逐項比對兩邊的資訊量**：用 `rg` 確認被刪的每個關鍵詞在別處仍有命中才動手。**零命中就是未涵蓋**，沒有「語意已被別處涵蓋」這個自行判斷的例外——要嘛併回 canonical，要嘛明說這個入口是刻意放棄的。併回要落在**語意同一邊**：把「整包委派出去」的入口併進「請它給第二意見」是靜默收窄；判定方法是併回後原條目授權的動作還讀不讀得出來。
- 瘦身是「搬移與合併」不是「重寫」；整檔重寫需使用者同意，刪併清單先列給使用者確認。

## 6. 路由完整性（防斷鏈）

- 搬移或改名被引用的檔案時，同一次修改先用 `rg --hidden -l '<舊檔名>' ~/.claude/ ~/.codex/ ~/.agents/ <REPO>/` 找出所有引用一起改；專案 CLAUDE.md／AGENTS.md 裡的引用照 §1 權限先問再改。
- **改 markdown 標題也會斷鏈**：標題一改，下游的 anchor 連結和「§編號『章節名』」引用就死。改完用 `rg --hidden '檔名#'` 與章節名全 repo 驗存活；寧可用「檔案路徑＋章節名」，不手算 GitHub anchor。
- **跨平台共用的章節指向，逐平台各寫一組編號並附章節名**（「Claude：`<REPO>/docs/dispatch.md` §1『驗證不自驗』；Codex：`<REPO>/global/codex/rules/dispatch.md` §6『驗證語意』」）。兩份編號本來就不同，只寫 §N 會讓另一個平台翻到別節；路徑寫完整，裸檔名從本檔解析不到。
- 定期（或使用者要求時）健檢：派 verifier 對入口與 skill 引用的路徑與指令做存在性檢查。

## 7. 跨專案應用

- 本系統是**環境級**（管「怎麼工作」）；各專案的 CLAUDE.md／AGENTS.md 是**專案規格**（管「寫出什麼樣的東西」）。衝突時專案規格優先。
- 到新專案開工時，先確認該 repo 的可驗證性（能不能本地 build／test？這決定 `<REPO>/global/shared/rules/judgment.md` 1『完成的三個條件』怎麼落地）。
- 專案事實寫進該專案的記憶目錄，不寫進全域。
