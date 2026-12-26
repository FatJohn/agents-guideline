# 全域入口（Claude Code）

來源 `<REPO>/global/claude/CLAUDE.md`，symlink 裝在 `~/.claude/CLAUDE.md`；skill 在 `~/.claude/skills/<name>/`。回覆語言由 `settings.json` 的 `language` 承接（值在 `<REPO>/global/claude/settings.snippets.json`）；技術名詞與程式碼保持原文。

@~/.claude/host-facts.md

## 邊界

1. 專案 `CLAUDE.md` 優先於本檔。專案與全域（入口、規則、skill）的條文要求相反時照專案做，不停下來等。commit 訊息的語言與格式、其他全域寫了以專案為準的項目、專案寫明的刻意例外、只是較細的規定，照做就好，回報不提兩邊不同；其餘在回報用一兩句指出哪一條衝突、照了哪邊。
2. 無證據不宣稱完成；回報分級：已驗證（附可重跑的指令與輸出）／待 CI／未驗證。
3. 對外或不可逆動作（發訊息、寄信、merge（worktree-session §2「條件式 merge」成立者除外）、push 共享分支、發佈、刪除或覆蓋非自己建立的檔案（符合 worktree-session §3「直接清」的 issue worktree、其 branch 與交付檔宣告的暫存副本除外）、改 `~/.claude/settings.json`／`~/.codex/config.toml` 的任何欄位）需本 session 當次授權，逐次、逐對象有效；改這兩個設定檔一律先列出 diff、問過才動。
4. 驗證不自驗：驗收派 fresh-context `verifier`（`<REPO>/docs/dispatch.md` §1）。
5. 同一 working tree 同時只有一個寫入者。
6. 可中斷的長任務（多階段、會等人、會離開、會 compact）要在段落結束時留下可恢復脈絡（`handoff` skill §4）。

## 路由

skill 照寫出的全名叫用：不帶前綴的是本系統或內建，plugin 的寫成 `<plugin>:<name>`（例：`mattpocock-skills:grilling`）。

| 情境 | 用什麼 |
|---|---|
| 開工前的 plan、驗收、fresh review、旁支查詢、驗收後修正、卡住要換路 | 先讀 `<REPO>/docs/dispatch.md` |
| 建立暫存 clone、隔離建置或測試、清理驗證副本 | `handoff` skill §6「暫存驗證副本」 |
| brief、回報、交接、收尾 | `handoff` skill |
| commit／開 PR、寫 PR 描述／開票或改票的標題、描述 | `git-commit`／`create-pr`（不用 `mattpocock-skills:pr`）／`ticket-format` skill |
| 開工建 worktree、盤點可做的票與票佇列、多個獨立 issue 分 session、使用者要求開新 session、清 worktree | `worktree-session` skill |
| 寫或改長存文件、ADR | `writing-principles` skill |
| 建立或稽核專案的 AGENTS.md／CLAUDE.md 程式碼規則 | `agent-rules` skill |
| 寫或改程式碼的範圍、完成、證據、驗收狀態 | `~/.claude/rules/judgment.md` |
| HTTP／port／hook 異常、除錯前 | `<REPO>/docs/debug-environment-first.md` |
| 修改本系統 | 到 `<REPO>` 開工，讀其 `CLAUDE.md` |

## Bootstrap

context 沒有「# 本機事實：」開頭的段落，或其 hostname 與 `hostname` 不符＝未裝或裝錯：`readlink ~/.claude/CLAUDE.md` 去掉 `/global/claude/CLAUDE.md` 即 `<REPO>`，照 `<REPO>/docs/new-host.md` 建 `global/shared/hosts/<key>.md`。

優先權：使用者當下指示 → 專案規格 → 本系統 → skill 自我宣稱。
