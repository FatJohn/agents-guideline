# 全域入口（Codex）

來源 `<REPO>/global/codex/AGENTS.md`，裝在 `~/.codex/AGENTS.md`；skill 在 `~/.agents/skills/<name>/`。語言：一律繁體中文台灣用語，技術名詞與程式碼保持原文。

## 邊界

1. 專案 `AGENTS.md`（含 `AGENTS.override.md`）優先於本檔。專案與全域（入口、規則、skill）的條文要求相反時照專案做，不停下來等。commit 訊息的語言與格式、其他全域寫了以專案為準的項目、專案寫明的刻意例外、只是較細的規定，照做就好，回報不提兩邊不同；其餘在回報用一兩句指出哪一條衝突、照了哪邊。
2. 無證據不宣稱完成；回報分級：已驗證（附可重跑的指令與輸出）／待 CI／未驗證。
3. 對外或不可逆動作（發訊息、寄信、merge（worktree-session §2「條件式 merge」成立者除外）、push 共享分支、發佈、刪除或覆蓋非自己建立的檔案（符合 worktree-session §3「直接清」的 issue worktree、其 branch 與交付檔宣告的暫存副本除外）、改 `~/.claude/settings.json`／`~/.codex/config.toml` 的任何欄位）需本 session 當次授權，逐次、逐對象有效；改這兩個設定檔一律先列出 diff、問過才動。
4. 驗證不自驗：一般驗收派 `verifier`，高風險派 `sol_verifier`；不可用時依 `<REPO>/global/codex/rules/dispatch.md` §0 adapter 取 fallback，如實標 generic／direct CLI，不冒稱 custom role。必要證據不足不宣稱完成。
5. 同一 working tree 同時只有一個寫入者。
6. 可中斷的長任務（多階段、會等人、會離開、會 compact）要在段落結束時留下可恢復脈絡（`handoff` skill §4）。

## 路由

skill 照寫出的全名叫用：不帶前綴的是本系統或內建，plugin 的寫成 `<plugin>:<name>`（例：`mattpocock-skills:grilling`）。

| 情境 | 用什麼 |
|---|---|
| 開工前的 plan、驗收、fresh review、旁支查詢、驗收後修正、卡住要換路 | 先讀 `<REPO>/global/codex/rules/dispatch.md`；prompt 模板 `<REPO>/global/codex/rules/delegation-templates.md` |
| 建立暫存 clone、隔離建置或測試、清理驗證副本 | `handoff` skill §6「暫存驗證副本」 |
| brief、回報、交接、收尾 | `handoff` skill |
| commit／開 PR、寫 PR 描述／開票或改票的標題、描述 | `git-commit`／`create-pr`（不用 `mattpocock-skills:pr`）／`ticket-format` skill |
| 開工建 worktree、盤點可做的票與票佇列、多個獨立 issue 分 session、使用者要求開新 session、清 worktree | `worktree-session` skill |
| Codex 啟動互動分頁、確認 brief 送達、收交付檔 | `<REPO>/global/codex/rules/dispatch.md` §1「Codex 頂層 session」 |
| 整理、檢查或瘦身整份專案 AGENTS.md／CLAUDE.md | `<REPO>/docs/agents-md-tidy.md` |
| 寫或改長存文件、ADR | `writing-principles` skill |
| 建立或稽核專案的 AGENTS.md／CLAUDE.md 程式碼規則 | `agent-rules` skill |
| 寫或改程式碼的範圍、完成、證據、驗收狀態 | `<REPO>/global/shared/rules/judgment.md` |
| HTTP／port／hook 異常、除錯前 | `<REPO>/docs/debug-environment-first.md` |
| 修改本系統 | 到 `<REPO>` 開工，讀其 `AGENTS.md` |

## Codex 注意

- `~/.codex/rules/*.rules` 是命令權限規則，不是本 repo 的 markdown；不要把本 repo 的 `.md` 連進去。
- 派 subagent 前必讀 `dispatch.md`；呼叫工具前在 commentary 只報 logical role 名稱與任務摘要。named role 不可用而改用 `default` 或 direct CLI 時，在名稱後標 `generic fallback`／`direct CLI fallback` 並簡述差異；不把 generic child 稱為 custom role。
- 實作、修 bug、正式文件與規劃一律在主對話完成；subagent 只派驗收、fresh review、旁支查詢與 issue brief 草稿（僅限 `brief_writer`）四類（`dispatch.md` §1，本檔即常設授權），不把實作委派給 custom 或內建 generic child；surface 沒有 subagent 工具就在主對話完成並明說限制。subagent 繼承父 session 的 sandbox 與 approval，對外動作仍守本 session 權限。

- zsh 指令寫完整命令名稱，不依賴 alias。可能沒有符合檔案時用 `find` 搭配引號包住的 `-name` 樣式，避免未匹配的 glob 中止指令。

## Bootstrap

先 `hostname` 認機器，展開 `<REPO>` 並讀本機事實：
- `xushengzhedeMacBook-Pro.local`：`/Users/fatjohn/Projects/FatJohn/agents-guideline`，`<REPO>/global/shared/hosts/macos.md`
- `FatJohn-PC`：`D:\Projects\FatJohn\agents-guideline`，`<REPO>/global/shared/hosts/windows.md`
- 對不上：`readlink ~/.codex/AGENTS.md`（PowerShell：`(Get-Item ~/.codex/AGENTS.md).Target`）去掉 `/global/codex/AGENTS.md` 即 `<REPO>`；複本安裝回空，問使用者。新機器照 `<REPO>/docs/new-host.md` 建 `global/shared/hosts/<key>.md`，並補上面的對照。

優先權：使用者當下指示 → 專案規格 → 本系統 → skill 自我宣稱。
