# skill／plugin 選用指引（用到才讀）

> 事實查證日 **2026-08-06**；本檔不常駐，引用前先當場核對。找這類任務有沒有現成 skill／plugin 時讀本檔。

原則：動手前先想「這類問題有沒有現成 skill」，有就用，不要土炮重造；但真正符合任務才叫用（優先權排序依平台見全域 `CLAUDE.md`／`AGENTS.md`）。

- **開發流程**：兩端共用本 repo 的 `docs/debug-environment-first.md`（原為 skill，2026-09-02 降為文件，直接讀檔）；其他 skill 必須以當前 session 公開的清單為準，不跨平台猜名稱。第三方開發流程 skill 主要由 `mattpocock-skills` plugin 提供，兩端各自安裝（Claude：`claude plugin install mattpocock-skills@claude-plugins-official --scope user`；Codex：marketplace `mattpocock`），叫用名都帶前綴，例如 `mattpocock-skills:grilling`、`mattpocock-skills:tdd`（2026-12-13 現查）；例外是 `resolving-merge-conflicts`，plugin 已移除它，仍放在 `~/.agents/skills`、Claude 端靠 symlink 讀，叫用名不帶前綴；當前清單有公開就可依任務叫用，否則依當前可用 skill 或主流程完成。與本系統或內建功能重疊的不用：Claude 的程式碼 review 用內建 `code-review`，不用 `mattpocock-skills:code-review`；PR 描述用 `create-pr`，不用 `mattpocock-skills:pr`；交接用 `handoff`，不用 `mattpocock-skills:handoff`。`skillOverrides` 對 plugin skill 無效；除了指名，Claude 端在 `~/.claude/settings.json` 的 `permissions.deny` 加 `Skill(mattpocock-skills:code-review)` 與 `Skill(mattpocock-skills:pr)` 硬擋（擋叫用，仍列在清單；`mattpocock-skills:implement` 最後叫用 `code-review` 的那步也會被擋）；Codex 可用 `skills.config` 的 `enabled = false` 從清單移除，目前只靠指名。這些 skill 管「執行者怎麼做好一件事」，本系統管「指揮官怎麼調度與驗收」；宣稱完成前由 `<REPO>/global/shared/rules/judgment.md` 第 1 條「完成的三個條件」與 verifier 把關。
- **查網頁／爬資料**：Claude 使用當前 session 公開的 web search／fetch 或已註冊的文件 MCP；Codex 使用自己當前 session 公開的 web／browser 工具。這份跨機器檔不固定暫時的 tool 名稱；每次現查，不把另一平台的名稱直接套用。適合派工時只把結論帶回主對話。
- **產出文件**：兩端都只使用當前 session 公開的文件產出 skill；Claude／Codex 的實際名稱可能不同，以各自當前清單為準，不跨平台猜名稱。
- **寫或改長存文件**：用 `writing-principles` skill（兩端同名），README、接入指南、設計說明、流程、參考頁、wiki 頁都適用，ADR 只套原則 10；寫的人與 verifier 跑同一支 `scripts/check_docs.py`，專案自訂值放專案 AGENTS.md。
- **開票或改票的標題、描述**：用 `ticket-format` skill（兩端同名），ClickUp 票與 GitHub issue 共用標題規則與固定段落；repo 有自己的 issue 範本，或專案規定 prefix、label 時以專案為準。
- **審查 K8s manifest 或 Dockerfile**：用 `k8s-manifest-review` skill（兩端同名），寫或改完、或被要求審查時先跑工具再照判斷清單看；專案規定從被審 repo 的 `AGENTS.md`／`CLAUDE.md` 讀，衝突時專案優先。
- **開 iOS／Android 模擬器**：用 `mobile-simulator` skill（兩端同名，macOS），不自己建裝置；清掉留下的模擬器、AVD、系統映像也用它。
- **稽核 repo 的防線層**：`layer-audit` 只由使用者打 `/layer-audit`（Codex：`$layer-audit`）觸發，查每一層有沒有啟用、進 CI、會讓 CI 失敗；逐條規則的分類走 `agent-rules`。
- **替專案寫驗證食譜**：`verify-recipes` 只由使用者打 `/verify-recipes`（Codex：`$verify-recipes`）觸發，每個使用者看得到的功能寫一節怎麼走到、怎麼驅動、看到什麼算過、陷阱，放目標 repo 的 `docs/verify-recipes.md`。
- **找新工具**：遇到「感覺應該有現成工具」的問題，先查當前平台公開的 skill／plugin／connector 清單；需要安裝或沒有可用入口時再問使用者，找不到才自己寫。
- **Figma 設計稿**：session 內搜不到 `figma-dev-mode-mcp-server` 工具時（plugin 未啟用，或 MCP 未在 session 啟動時註冊；2026-08-06 現查主力 Mac 的 `enabledPlugins` 已無 figma），
  只要 Figma 桌面 App 的 Dev Mode MCP server 在 `127.0.0.1:3845` 有跑，就能用 `curl` 手動走 JSON-RPC
  （initialize → tools/call `get_design_context`／`get_screenshot`／`get_metadata`）直接取設計稿，不必重開 session。

## 已刪除的重複條目

本檔不收下列 4 條，它們在別處已有 canonical：

- 「工具分工」（Memories／handoff／hooks／Chronicle 四層不合併）→ canonical 在 `docs/design/memory-layers.md`。
- 「Codex 收尾交接」（交接檔）→ canonical 在 `docs/design/memory-layers.md` 的「session 交接卡」條。
- 「Claude 派工」「Codex 派工」「外部第二意見／整包委派」→ 純指標，canonical 在 `<REPO>/docs/dispatch.md` 與 `<REPO>/global/codex/rules/dispatch.md`，全域 `CLAUDE.md`／`AGENTS.md` 的路由表也已有路由。

## 停用 plugin

［需使用者動作］長期不用的 plugin 可停用：專案 `.claude/settings.json` 寫 `"enabledPlugins": { "<plugin>@<marketplace>": false }` 可逐專案覆寫全域設定。
