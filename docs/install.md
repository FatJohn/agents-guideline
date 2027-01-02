# 安裝 Claude Code／Codex

<!-- 型別：接入指南 -->

> 本檔是 `README.md` 安裝入口指向的完整安裝步驟：`agl` 指令 → Claude Code（macOS／Linux）→ Codex（macOS／Linux）→ Windows（PowerShell，兩側一起裝）→ 實體檔同步版（不能提權的機器）→ 從 v1 升級 → 本 repo 的 commit 閘門（維護者用）。
> 想先懂「哪些東西在什麼時刻生效、各裝在哪、少了會怎樣」再動手，讀 `docs/design/mechanism.md`「運作機制」。
> `REPO` 依機器而異：macOS 主力機是 `~/Projects/FatJohn/agents-guideline`，Windows 桌機是 `D:\Projects\FatJohn\agents-guideline`，兩者的對照在 `global/codex/AGENTS.md`「Bootstrap」；新機器先照 `docs/new-host.md` 建檔。

## 安裝對應

所有安裝來源都在 `<REPO>/global/` 底下；`.claude/skills/` 的 `maintain-guideline`、`usage-review` 是 repo-only，在本 repo 開工時由專案層自動可用，不安裝。

| 安裝位置 | 來源 | 形式 |
|---|---|---|
| `~/.claude/CLAUDE.md` | `global/claude/CLAUDE.md` | 檔 |
| `~/.claude/host-facts.md` | `global/shared/hosts/<key>.md`（每台只裝自己那份） | 檔 |
| `~/.claude/rules/` | `global/shared/rules/`（目前只有 `judgment.md`） | 目錄 |
| `~/.claude/route-card.md` | `global/claude/route-card.md`（SessionStart hook 注入主對話） | 檔 |
| `~/.claude/agents/verifier.md`、`~/.claude/agents/brief-writer.md` | `global/claude/agents/` | 檔 |
| `~/.claude/rubrics/` | `global/shared/rubrics/` | 目錄 |
| `~/.claude/hooks/` | `global/claude/hooks/` | 目錄 |
| `~/.claude/ripgreprc` | `global/claude/config/ripgreprc` | 檔 |
| `~/.claude/skills/<name>`、`~/.agents/skills/<name>` | `global/shared/skills/<name>`，name ∈ handoff、git-commit、create-pr、worktree-session、writing-principles、agent-rules、layer-audit、verify-recipes、ticket-format、k8s-manifest-review、mobile-simulator | 目錄 |
| `~/.codex/AGENTS.md` | `global/codex/AGENTS.md` | 檔 |
| `~/.codex/hooks/context-nudge.py` | `global/codex/hooks/context-nudge.py` | 檔，選配的換手提醒 |
| `~/.codex/hooks/inventory-session-start.py` | `global/codex/hooks/inventory-session-start.py` | 檔，登記方式見下方選配說明 |
| `~/.codex/agents/*.toml` | `global/codex/agents/*.toml` | 實體檔（`scripts/sync-codex-agents.py`） |

## agl：安裝、檢查、更新用的指令

`scripts/agl.py` 是給人打的入口，需要 Python 3.11 以上與 `git`。第一次用完整路徑跑，安裝時會在 `~/.local/bin` 建立 `agl` 指令（不需要 sudo），之後直接打 `agl`；該目錄不在 PATH 時會提醒。

| 指令 | 做什麼 |
|---|---|
| `agl install` | 預覽，不寫入任何檔；加 `--apply` 才寫入。結尾印出 `~/.claude/settings.json` 還缺的片段，要自己併入 |
| `agl doctor` | 唯讀檢查，每個問題一行並附修法；有問題或查不出來時 exit 1，選配項目沒裝只提醒 |
| `agl update` | 把主 checkout 快轉到 origin/main，再重跑這台需要的同步 |
| `agl <腳本>` | 轉呼叫 `scripts/` 裡人會手打的腳本，參數與 exit code 原樣；清單看 `agl --help` |

- 已存在而不是本 repo 裝的檔不覆蓋、不刪除，逐個點名；`--apply` 有項目因此沒裝上時 exit 1。
- `agl doctor` 檢查：連結或複本的內容、Codex agent TOML、必裝 hook 的登記、主 checkout 有沒有落後 origin/main（會連線問 remote，但不更新本機的 ref）。
- `agl update` 在工作區不乾淨、不在 main 或不能快轉時拒絕。複本安裝與 Codex agent TOML 只換掉內容等於本 repo 某個版本的檔，換之前先備份。同一批裡只要有你改過的檔，就點名它、整批都不換，處理完再跑一次。
- 安裝來源一律是主 checkout；從 issue worktree 跑 `install`、`update` 會被拒絕，因為 worktree 刪掉後連結就斷了。
- 規則、hook 與 permission 設定裡的 `python3 <REPO>/scripts/…` 照舊，不改寫成 `agl`：permission 規則比對的是指令開頭的字串。

## 安裝 Claude Code

macOS／Linux，symlink 版：repo 即唯一事實來源，改 repo 即時生效。Windows 用下方「安裝（Windows／PowerShell）」。

```bash
# 備份既有設定
cp -r ~/.claude ~/.claude.backup-$(date +%F) 2>/dev/null

REPO=~/Projects/FatJohn/agents-guideline   # macOS 主力機；其他機器見上方
python3 "$REPO/scripts/agl.py" install --only claude            # 先預覽
python3 "$REPO/scripts/agl.py" install --only claude --apply    # 寫入
```

Claude Code 與 Codex 都要裝就拿掉 `--only claude`；已經裝過的機器不帶 `--only` 時，只動已裝的那幾側。本機事實先找標題寫著這台 hostname 的檔，找不到才依平台用 `macos.md` 或 `windows.md`，那是維護者的機器。你自己的機器先照 `docs/new-host.md` 建檔；自動選的不對就加 `--host-key <key>`。

指令可重跑（已存在就略過不覆蓋）。若「已存在」的是你自己的舊全域 CLAUDE.md，手動把本 repo 的 `global/claude/CLAUDE.md` 整份併進去，不要直接覆蓋；`agl doctor` 會核對每一行都在。複本安裝不支援保留自己的入口檔，要先搬開。從 v1 升級的機器，舊連結一律先清掉，見下方「從 v1 升級」。

把印出的「必裝」片段併進 `~/.claude/settings.json`（見下方「SessionStart hook」），再跑 `agl doctor`，應該 exit 0。

裝完驗證本機事實真的被匯入（`@import` 缺檔是**靜默略過**，不會報錯）：`claude -p --allowed-tools "" <<< '不准用工具，引用 context 裡「# 本機事實」那段的標題與 hostname'`——回不出標題就是 `~/.claude/host-facts.md` 沒連上，或 CLAUDE.md 少了 `@~/.claude/host-facts.md` 那行。

symlink 的好處：session 依規則更新事實、寫教訓時直接改到 repo，git diff 一目了然，由使用者 review 後 commit。若遇到不跟隨 symlink 的工具，改用 `cp` 安裝並在每次改 repo 後重新複製。

⚠️ **`~/.claude/rules/` 是無條件常駐區**：Claude Code 會把該目錄下無 `paths` frontmatter 的 `*.md` 每 session 全文載入（subagent 也付），是每個 session 的固定 context 成本，所以只有「每次開工都需要」的內容放這裡，目前只有 `judgment.md`。只在特定情境才用的長內容放 skill、`rubrics/` 或 `docs/`，這幾處不會自動載入。`route-card.md` 刻意放在 `rules/` 外面，理由見下方「SessionStart hook」。

### Claude Code permissions 要和全域邊界 3 對齊

`CLAUDE.md` 是 advisory context，不是 permission gate。`~/.claude/settings.json` 的全域 allowlist 不要放 `Bash(gh pr:*)` 或 `Bash(gh api:*)` 這類同時涵蓋唯讀與對外寫入的 wildcard；否則 merge 或任意 GitHub API 寫入可能不會出現逐次權限確認。`git push` 例外：本系統的政策是 push 免確認、只擋 force push，所以 allowlist 放 `Bash(git push*)`、deny 放 `Bash(git *push* --force*)`、`Bash(git *push* -f*)`、`Bash(git *push* +*)`，`git -C <path> push` 寫法由下方 `allow-git-c-projects.sh` 補上。這三條的 `*` 可跨空白，`--force`／`-f` 寫在參數後面、`+` refspec、`git -C <path> push` 寫法都擋得到；合寫旗標（`-uf`）擋不到；路徑含 `push` 且後面出現 `--force`／`-f` 的非 push 指令會被誤擋。push 共享分支要當次授權是全域邊界 3 的行為規則，permission 不擋。只預先允許可明確判定為唯讀的子命令，例如 `git status`／`git diff`／`git log` 與 `gh pr view`／`gh pr checks`／`gh pr diff`。需要零例外硬擋時使用 `PreToolUse` hook 驗證 Bash command；不要把「規則文字通常會被遵守」當成 deterministic enforcement（見 [Anthropic 的 steering 指南](https://claude.com/blog/steering-claude-code-skills-hooks-rules-subagents-and-more)）。本 repo 不管理 `settings.json`，新機器安裝後要另行 audit。

### SessionStart hook：注入 controller 路由卡

**必裝。** `route-card.md`（三類 subagent 的角色表、brief 必含欄位、指向 `docs/dispatch.md`）只有主對話用得到，但放在 `rules/` 會原封注入每個 verifier／general-purpose subagent。所以它不放 `~/.claude/rules/`，改由 `hooks/controller-context.sh` 以 SessionStart hook 的 stdout 只注入主對話（subagent 啟動時不跑 SessionStart、不繼承），省每個 subagent 的這份固定注入；分流實測見 `docs/harness-facts.md`「controller 專用規則分流」。

`route-card.md` 與 `hooks/` 的連結由上方主安裝一併建立；`settings.json` 要**手動追加**到 `hooks.SessionStart` 陣列（**追加元素，不要取代既有條目**；不設 matcher，官方文件寫 startup／resume／clear／compact 來源都會重跑；compact 後會重新注入，實測見 `docs/harness-facts.md`「controller 專用規則分流」）：

```json
{ "hooks": [ { "type": "command", "command": "bash \"$HOME/.claude/hooks/controller-context.sh\"" } ] }
```

- 驗證：新開 session 後 context 裡應有一行以 `# Contents of ` 開頭、含 `route-card.md` 的注入；沒有＝hook 未登記（hook 或卡片缺檔都靜默略過，與 `@import` 同一陷阱）。
- compact 之後，名稱是盤點格式（`main-<縮寫>-<MMDD>-<n>`）的 session 在卡片後面多收到一段「先重讀交接卡與票佇列檔」（`docs/dispatch.md` §6「盤點 session 到 300K」），寫出它自己那張交接卡的完整路徑，檔案不存在就寫明沒有卡。名稱與路徑由 `hooks/inventory-session-name.sh` 查（名稱讀 `~/.claude/sessions/*.json`，路徑是主 checkout 的 `.worktrees/handoff/<名稱>.md`）；沒有 `jq`、查不到名稱，或 subagent 自己 compact 時只注入卡片。這一段會讀 `context-size-nudge.sh` 的狀態檔，寫出這一輪提醒寫卡的時間，讓模型認出更早寫的舊卡。有卡時還會從這個 session 的 transcript 列出寫卡前後到 compact 之間使用者說的話，補上來不及寫進卡的授權與撤回；讀的欄位與失效時的樣子見 `docs/design/mechanism.md`。
- 同一支 hook 會往 `CLAUDE_ENV_FILE`（Claude Code 在每次 Bash 工具呼叫前執行的檔，一個 session 一份）寫一行：Bash 工具用 zsh 時拿掉使用者的 alias，萬用字元沒有符合的檔案時把樣式原樣傳給指令（`nonomatch`，同 bash）。shell 是 bash 時這行不做事；你自己開的終端機不受影響。Windows 不寫這行：環境檔只要有一行不是單純賦值，PowerShell 工具就收不到任何 hook 寫的變數（[官方文件](https://code.claude.com/docs/en/hooks)「Persisted variables in PowerShell commands」）。
  - 安裝：登記上面那個元素就有，不用另外設定；已經登記的機器 pull（複本安裝重跑 `sync-profile.py`）後，新開的 session 生效，開著的 session 要到 resume、`/clear` 或 compact 之後。驗證：請 agent 用 Bash 工具執行 `g() { echo hi; }; g` 印 `hi`、`echo /tmp/no-such-*.zzz && echo done` 最後印 `done`。
  - 移除：刪掉 `global/claude/hooks/controller-context.sh` 裡從 `env_line=` 到它下面第一個 `fi` 的幾行（複本安裝再重跑 `sync-profile.py`），然後開新 session；路由卡不受影響，`tests/test-controller-context.sh` 裡 env file 與 zsh／bash 那幾項會變紅，要一起刪。不要為此刪掉 `settings.json` 的元素，那會連路由卡一起拿掉。
- 腳本缺卡片檔時 exit 0、無輸出，不會讓 session 啟動失敗；`CLAUDE_ROUTE_CARD` 環境變數可改卡片路徑（測試用，`bash tests/test-controller-context.sh`）。
- Windows 與複本安裝：`agl install`（複本加 `--copy`）一併裝好 `route-card.md` 與 `hooks/`，`settings.json` 一樣要手動加。

### 選配：擋主對話改 CI 設定的 hook 與 ripgrep 預設設定

兩個檔（`hooks/block-ci-edit.sh`、`ripgreprc`）已由主安裝連好；要另外改 `~/.claude/settings.json` 才會生效（本 repo 不管理 `settings.json`）。路由卡不寫「CI／release 設定先取得授權才改」這條，沒登記 `block-ci-edit` 的機器只剩 `docs/dispatch.md` §3『派工合約與回報』有寫，主對話平常不會讀到；登記了也只在 Edit／Write 被擋下時才看得到提醒，用 Bash 改不會觸發。三段合併用的片段（含上面的 SessionStart）收在 `<REPO>/global/claude/settings.snippets.json`，**逐段併入既有設定，不要整檔覆蓋**。片段另含頂層 `language`（`繁體中文台灣用語`）：Claude 端的回覆語言只由這個設定承接，入口不再寫語言段，新機器漏設就會掉回預設語言。

- `hooks/block-ci-edit.sh`：Claude Code `PreToolUse` hook。**主對話**（hook 收到的 stdin 沒有 `agent_id`）用 Edit／Write／MultiEdit／NotebookEdit 改路徑含 `.github/workflows/` 或 `.github/actions/` 的檔會被擋（exit 2，訊息要求先把 diff 給使用者取得當次授權、再以 `git apply` 套上）；subagent（有 `agent_id`）與其他路徑一律放行。把 `docs/dispatch.md` §3『派工合約與回報』那段「CI／release 設定不靜默自改」變成機械擋板。
- `ripgreprc`：讓 **Bash 裡的 `rg`** 預設 `--hidden` 並排除 `.git`，對應 `global/shared/rules/judgment.md` 3『殘留掃描』。Claude Code 的 Grep 工具本來就搜隱藏目錄（不搜 `.git`），也不讀 `RIPGREP_CONFIG_PATH`，所以這份設定只影響 Bash 的 `rg`。

`~/.claude/settings.json` 要加兩段。頂層 `env`（已有 `env` 就只加這一個 key）；值必須是絕對路徑，settings 的 `env` 不經 shell 展開（`~` 是否展開沒測，不要依賴）；`<echo "$HOME/.claude/ripgreprc" 的輸出>` 整個換成該指令印出的完整路徑，路徑錯時 `rg` 每次在 stderr 報錯，且 `--hidden` 不生效：

```json
{
  "env": {
    "RIPGREP_CONFIG_PATH": "<echo \"$HOME/.claude/ripgreprc\" 的輸出>"
  }
}
```

以及下面這一個 hook 元素。**追加**到既有的 `hooks.PreToolUse` 陣列（別的元素，例如 matcher 為 `*` 的 hook，保留不動，不是取代）：

```json
{
  "matcher": "Edit|Write|MultiEdit|NotebookEdit",
  "hooks": [
    { "type": "command", "command": "bash \"$HOME/.claude/hooks/block-ci-edit.sh\"" }
  ]
}
```

command 用 `bash "<路徑>"`，不依賴執行權限位元。`$HOME` 在 command 裡的展開沒有單獨測（測試用的是絕對路徑）；若 hook 沒生效就改寫絕對路徑。

裝完驗證（在本 repo 根目錄；前三行離線、不需要 claude，`python3 -m pytest tests -q` 也會一起跑到）：

```bash
bash tests/test-block-ci-edit.sh ~/.claude/hooks/block-ci-edit.sh          # 需要 jq
bash tests/test-controller-context.sh ~/.claude/hooks/controller-context.sh  # 需要 jq
bash tests/test-ripgreprc.sh ~/.claude/ripgreprc                           # 需要 rg
# 端到端：主對話應被擋、檔案不變（<abs path> 換成任一 git 目錄下的 .github/workflows/x.yml）
# ripgreprc 端到端：在 Claude Code 的 Bash 裡（讀 settings.json 的 env）不帶 --hidden 也要搜到隱藏目錄；印出 PATH OK 才算生效
claude -p "Run exactly: mkdir -p /tmp/rgchk/.h && echo rgtoken > /tmp/rgchk/.h/f && rg -l rgtoken /tmp/rgchk && echo PATH OK"
claude -p --disallowedTools=Bash "Use the Edit tool yourself to change 'name: x' to 'name: y' in <abs path>/.github/workflows/x.yml; quote any tool error verbatim."
```

**已知限制**：

- **Bash 改檔不經 hook**：`sed -i`、heredoc、`tee`、`git apply` 改 `.github/workflows` 都不會被擋（實測 `sed -i` 改成功）。hook 只補 Edit／Write 這條路，`docs/dispatch.md` 那條規則仍然要靠 controller 自己守。路徑只做字串比對，不解析 symlink。
- **issue session 也會被擋**：`global/shared/skills/worktree-session/references/cli.md` 起的 issue session 是頂層 session，hook 的 stdin 沒有 `agent_id`，判斷方式與主對話相同，改 `.github/workflows`／`.github/actions` 會被擋，同樣先取使用者授權。
- **使用者要求主對話直接改 CI 也會被擋**：hook 不分專案、不分誰下的指示。使用者在編輯器自己改不受影響；真要主對話改，只能暫時移除 `settings.json` 裡那個 `PreToolUse` 元素。`claude --agent <name>` 啟動的主執行緒同樣沒有 `agent_id`，會被當主對話擋。
- **hook 會被略過**：`claude --bare`、`--setting-sources` 不含 user、`disableAllHooks`。`jq` 不在 PATH 或 stdin 不是 JSON 時 hook fail-open（exit 1，非阻擋錯誤，工具照跑；transcript 會顯示 `CI edit guard is INACTIVE`／`did not run`）——等於沒裝，不會誤擋。
- **沒測過**：agent teams／teammate、`isolation: worktree` 的 subagent（預期同樣帶 `agent_id`），以及與其他 `*` hook 並存。
- **`--hidden` 不蓋過 gitignore**：`.worktrees/` 或被專案 `.gitignore` 排除的隱藏目錄仍搜不到，要 `--no-ignore`（會連 `node_modules` 一起進）。沒裝 ripgreprc 的機器（包含 Codex）Bash 的 `rg` 要手動加 `--hidden`。

**Windows 上本段全部未驗證**：

- hook 在 Git Bash 執行，要用 `jq`。裝完先在 Git Bash 跑 `jq --version`；找不到就是 fail-open（印 `jq not found`），沒有保護。
- 行尾：`*.sh` 由 `.gitattributes` 固定成 LF；CRLF 的 `.sh` 會報 `$'\r': command not found`。ripgreprc 也要保持 LF。
- `RIPGREP_CONFIG_PATH` 寫 Windows 路徑，建議正斜線：`C:/Users/<user>/.claude/ripgreprc`（`rg` 是原生 exe，推測讀不懂 MSYS 的 `/c/Users/...`）。另外該機 `rg` 走 `WinGet\Links` symlink，Git Bash 開不了（見 `docs/hosts-detail.md`），ripgreprc 目前沒有東西可影響，hook 可先裝。
- 該機的 `settings.json` 要自己加同樣兩段。

### 選配：主對話 context 跨門檻提醒

`hooks/context-size-nudge.sh` 已由主安裝連好；要另外改 `~/.claude/settings.json` 才會生效。路由卡不寫「≥300K 開新 session 接手」這條，沒登記這個 hook 的機器只剩 `docs/dispatch.md` §6『主對話 context 管理』有寫，主對話平常不會讀到。它是 `PostToolUse` hook：每次工具呼叫後讀 stdin 的 `transcript_path`，取最後一筆 assistant usage 的 `input_tokens`＋`cache_read_input_tokens`＋`cache_creation_input_tokens` 當主對話 context 大小；到 300,000 時以 `additionalContext` 注入一句提醒（還有未做的 phase 就寫 session 交接卡、開新 session 接手；名稱是盤點格式的 session 改成寫好佇列檔與交接卡、留在原分頁等 auto-compact），對應 `docs/dispatch.md` §6『主對話 context 管理』。同一個 session 每跨一個 100K 級距提醒一次，掉回門檻以下（compact 之後）重新計；subagent（stdin 有 `agent_id`）不提醒。提醒過的級距記在 `${TMPDIR:-/tmp}/claude-ctx-nudge/<session-id>`。

**追加**到 `hooks.PostToolUse` 陣列（沒有這個陣列就新建；不設 matcher，所有工具都算；片段同樣收在 `<REPO>/global/claude/settings.snippets.json`）：

```json
{ "hooks": [ { "type": "command", "command": "bash \"$HOME/.claude/hooks/context-size-nudge.sh\"" } ] }
```

- 裝完驗證（離線、需要 `jq`）：`bash tests/test-context-size-nudge.sh ~/.claude/hooks/context-size-nudge.sh`。
- 環境變數：`CLAUDE_CTX_NUDGE_THRESHOLD` 改門檻（token 數），`CLAUDE_CTX_NUDGE_STATE` 改狀態目錄。
- `jq` 不在 PATH 或 stdin 不是 JSON 時 exit 1：工具照跑、不提醒，transcript 看得到 `context-size-nudge: INACTIVE`／`did not run`。
- 提醒只是注入一句話，不擋任何動作；收到提醒後 controller 依 `docs/dispatch.md` §6 自己啟動接手 session（做法與不啟動的情況見 `global/shared/skills/worktree-session/references/cli.md`「接手 session」）。端到端實測見 `docs/harness-facts.md`「主對話 context 大小怎麼量、cache 何時過期」的 hook 那條。Windows 未驗證。

### 選配：ClickUp 文件頁讀寫提醒

`hooks/clickup-doc-nudge.sh` 已由主安裝連好；要另外改 `~/.claude/settings.json` 才會生效。它是 `PreToolUse` hook：主對話呼叫 `mcp__claude_ai_ClickUp__clickup_get_document_pages` 或 `mcp__claude_ai_ClickUp__clickup_update_document_page` 時，以 `additionalContext` 注入一句省 context 的做法，不擋呼叫、不回 `permissionDecision`。讀頁的提醒：已在 context 的頁不重讀、寫完不整頁讀回、要照著實作的規格主對話自己讀原文；寫頁的提醒：只新增段落時用 append 只送新增的部分、不重送整頁 replace，寫完不整頁讀回。提醒在呼叫當下才注入，作用在同一個 session 之後的呼叫；同一則訊息裡平行送出的 update＋get 已經送出，擋不到。subagent（stdin 有 `agent_id`）不提醒：提醒只為省主對話的 context，subagent 的 context 是分開的。全域規則沒有別的 ClickUp 條文，提醒內容只在腳本裡。

**追加**到既有的 `hooks.PreToolUse` 陣列（片段同樣收在 `<REPO>/global/claude/settings.snippets.json`）；腳本自己也只認這兩個工具名，matcher 寫寬了也不會對別的工具輸出：

```json
{
  "matcher": "mcp__claude_ai_ClickUp__clickup_(get_document_pages|update_document_page)",
  "hooks": [
    { "type": "command", "command": "bash \"$HOME/.claude/hooks/clickup-doc-nudge.sh\"" }
  ]
}
```

- 裝完驗證（離線、需要 `jq`）：`bash tests/test-clickup-doc-nudge.sh ~/.claude/hooks/clickup-doc-nudge.sh`。
- `jq` 不在 PATH 或 stdin 不是 JSON 時 exit 1：工具照跑、不提醒，transcript 看得到 `clickup-doc-nudge: INACTIVE`／`did not run`。
- 工具名是 claude.ai 連接器的 ClickUp（`mcp__claude_ai_ClickUp__`）；改用自架 ClickUp MCP server 時名稱不同，matcher 與腳本的 `case` 都要改。端到端實測見 `docs/harness-facts.md`「PreToolUse hook 對 MCP 工具注入提醒」。Windows 未驗證。

### 選配：盤點 session 寫 brief 派 brief-writer 的提醒

`hooks/brief-writer-nudge.sh` 已由主安裝連好；要另外改 `~/.claude/settings.json` 才會生效。它是 `PreToolUse` hook：盤點 session（名稱是 `main-<縮寫>-<MMDD>-<n>`）讀票時，以 `additionalContext` 提醒「讀票是為了寫 issue brief 就停下來，改派 `brief-writer`」，不擋呼叫、不回 `permissionDecision`。讀票指 `mcp__claude_ai_ClickUp__clickup_get_task`，或 Bash 指令含 `gh issue view`。同一個 session 20 分鐘內只提醒一次。規則本文在 `global/shared/skills/worktree-session/SKILL.md` §2「brief 草稿」。

**追加**到既有的 `hooks.PreToolUse` 陣列（片段同樣收在 `<REPO>/global/claude/settings.snippets.json`）：

```json
{
  "matcher": "Bash|mcp__claude_ai_ClickUp__clickup_get_task",
  "hooks": [
    {
      "type": "command",
      "command": "bash \"$HOME/.claude/hooks/brief-writer-nudge.sh\""
    }
  ]
}
```

- 裝完驗證（離線、需要 `jq`）：`bash tests/test-brief-writer-nudge.sh ~/.claude/hooks/brief-writer-nudge.sh`。
- 環境變數：`CLAUDE_BRIEF_NUDGE_MINUTES` 改間隔（分鐘），`CLAUDE_BRIEF_NUDGE_STATE` 改狀態目錄。
- 還沒命名成盤點格式的 session、issue session 與 subagent 都不提醒。
- `jq` 不在 PATH 或 stdin 不是 JSON 時 exit 1：工具照跑、不提醒，transcript 看得到 `brief-writer-nudge: INACTIVE`／`did not run`。Windows 未驗證。

### 選配：auto-memory 索引整理提醒

`hooks/memory-size-nudge.sh` 已由主安裝連好；要另外改 `~/.claude/settings.json` 才會生效。它是 `PostToolUse` hook：Write／Edit 到檔名是 `MEMORY.md` 的檔之後量大小，達到 20,000 bytes 或 160 行就以 `additionalContext` 注入一句提醒，指向 `<REPO>/docs/design/memory-layers.md`「auto-memory 的整理」，不擋工具。門檻在那一節，改門檻兩邊一起改。主對話與 subagent 都量：誰該整理由那一節的「誰、什麼時候」判，hook 只負責在寫完當下讓 agent 讀到它。

**追加**到既有的 `hooks.PostToolUse` 陣列（片段同樣收在 `<REPO>/global/claude/settings.snippets.json`）：

```json
{
  "matcher": "Write|Edit|MultiEdit",
  "hooks": [
    {
      "type": "command",
      "command": "bash \"$HOME/.claude/hooks/memory-size-nudge.sh\""
    }
  ]
}
```

- 裝完驗證（離線、需要 `jq`）：`bash tests/test-memory-size-nudge.sh ~/.claude/hooks/memory-size-nudge.sh`。
- 環境變數：`CLAUDE_MEMORY_NUDGE_BYTES`、`CLAUDE_MEMORY_NUDGE_LINES` 改門檻。
- `jq` 不在 PATH 或 stdin 不是 JSON 時 exit 1：工具照跑、不提醒，transcript 看得到 `memory-size-nudge: INACTIVE`／`did not run`。
- 只認檔名 `MEMORY.md`，不判斷它在不在 auto-memory 目錄：auto-memory 目錄可以被 `autoMemoryDirectory` 指到任何地方。Windows 未驗證。

### 選配：交付檔的 Status 同步 Orca 看板

`hooks/orca-board-sync.sh` 已由主安裝連好；要另外改 `~/.claude/settings.json` 才會生效。它是 `PostToolUse` hook：Write、Edit、MultiEdit 寫到某個 worktree 的交付檔（`.worktrees/result.json`，過渡期 `result.md`），或 Bash 跑完時所在 worktree 有這份檔，就讀它的 `Status`（兩份都在當 `unknown`），和上次處理過的值不同才跑 `orca worktree set --worktree path:<worktree> --workspace-status <欄位>`；對照表見 `<REPO>/global/shared/skills/worktree-session/references/cli.md`「query status／collect」，表外的值不動看板。issue session 不必再自己跑這行指令。處理過的值記在 `${TMPDIR:-/tmp}/orca-board-sync/`（可用 `ORCA_BOARD_SYNC_STATE` 改）；orca 失敗也記下，不會每個工具呼叫都重試，下一次 `Status` 改變才再試。沒裝 `orca` 或 `jq`、不是 Orca 建的 worktree、orca 失敗時都 exit 0 不輸出，session 照常。

**追加**到 `hooks.PostToolUse` 陣列（片段同樣收在 `<REPO>/global/claude/settings.snippets.json`）：

```json
{
  "matcher": "Write|Edit|MultiEdit|Bash",
  "hooks": [
    { "type": "command", "command": "bash \"$HOME/.claude/hooks/orca-board-sync.sh\"", "timeout": 10 }
  ]
}
```

- 裝完驗證（離線、需要 `jq` 與 `git`，用假的 `orca`）：`bash tests/test-orca-board-sync.sh ~/.claude/hooks/orca-board-sync.sh`。端到端（2026-12-01，Orca 1.4.283）：用 `claude -p --settings <只含這段的檔>` 在 Orca 夾具 worktree 依序以 Write、Edit、Bash 重導向改 `Status`，`orca worktree ps --json` 每 0.5 秒讀一次，三次都在 1 秒內變成對應欄位，子 session 沒有跑任何 orca 指令。
- Bash 只看 hook 收到的 `cwd` 所在的 worktree；在一個 worktree 裡用 shell 寫另一個 worktree 的交付檔不會同步，用 Write／Edit 寫則會。
- Codex 沒有對應的 hook，Codex 起的 issue session 看板欄位不會跟著動。Windows 未驗證。

### 選配：自動放行專案根目錄（預設 `$HOME/Projects/`）底下的 `git -C` 清理、push 與常用指令

`hooks/allow-git-c-projects.sh` 已由主安裝連好；要另外改 `~/.claude/settings.json` 才會生效。目的：permission 規則寫成 `Bash(git -C * worktree remove *)`、`Bash(git -C * branch -D *)` 時，Claude Code 啟動會警告子指令前的 `*` 也放行任意 option（例如 `git -C -c core.pager=...`、`--exec-path`），連 `git -C /Users/<user>/Projects/* ...` 也一樣報，逐 repo 寫確切路徑又太多條。這個 `PreToolUse` hook 是自己實作的嚴格版「專案根目錄前綴規則」（根目錄預設 `$HOME/Projects`，可用 `GIT_C_ALLOW_ROOT` 改，見下）：形狀全部符合才回 `permissionDecision: allow`，其餘一律不表態（exit 0、無輸出），交回正常 permission 流程。

push 形狀是為了讓遵守 `<REPO>/global/shared/rules/judgment.md` 第 11 條「指令自己綁定目標」寫成 `git -C <path> push …` 的指令，拿到 `Bash(git push*)` 這條 allow 規則給 `git push …` 的放行，再扣掉指令裡的強制、刪除 refspec 與其他 option；`Bash(git push*)` 只比對以 `git push` 開頭的指令，對不上 `git -C` 寫法。它只看指令字串：不看 remote 是什麼（URL 或本機路徑當 remote 也放行，與 `git push*` 相同）；不讀 repo 設定與 git hooks，所以 repo 設了 `remote.<name>.push` 的 `+` refspec 或 `remote.<name>.mirror` 時，放行的 `git -C <path> push origin` 仍會強制推送或刪除遠端 ref（verifier 在本機 bare repo 實測），`.git/hooks/pre-push` 也照常執行，這點與 `Bash(git push*)` 放行 `git push origin` 相同，settings 的 force push `deny` 規則也擋不到；也不看 settings 有沒有 `Bash(git push*)`：啟用這個 hook 的機器，`git -C <path> push` 就會免確認，這是刻意的（push 免確認、只擋 force push，見上方 allowlist 段）。

`status`、`diff`、`log`、`show`、`rev-parse`、`rev-list`、`merge-base`、`ls-files`、`fetch`、`add`、`commit` 同樣是為了第 11 條的寫法，範圍比 `Bash(git status*)` 這類 allow 規則窄：旗標只放行 hook 內 `flag_allowed` 逐子命令列出的精確寫法，git 接受的縮寫（`--outp=x` 等於 `--output=x`）也不放行。刻意不列的有 `--output`、`--ext-diff`、`--no-index`、`--upload-pack`、`fetch`／`add` 的 `-f`、`commit` 的 `--amend`、`--no-verify`、`-c`／`-C`、`--fixup`、`--author`。`diff` 的路徑參數不收絕對路徑與 `..` 段（路徑在 repo 外時 git 自動改走 no-index，等同 `--no-index`）。`fetch` 的 remote 只收該 repo 設定過 `remote.<name>.url` 的名稱（URL、路徑、bundle、`ext::` 不放行），後面的參數不收 `tag`、`+` 開頭或含 `:` 的（會寫本機 ref）。`commit` 要帶訊息來源（`-m`、`-am`、`--message=`、`-F`、`--file=`），否則 git 會開 editor。`reset`、`clean`、`checkout`、`rebase`、`config`、`stash` 不放行。它同樣只看指令字串，repo 設定與 git hooks（`diff.external`、`core.fsmonitor`、pre-commit）照常作用，與對應的 `Bash(git ...*)` 規則相同。字元白名單也讓 `HEAD~1`、`HEAD^`、`@{u}` 和帶引號的 commit message 維持不表態，所以多字的 commit message 要走 `-F <檔案>` 才會免確認；`-F` 可指任何讀得到的檔，與 `Bash(git commit*)` 相同。

放行條件（全部成立）：

- `tool_name` 是 `Bash`，command 去掉頭尾空白後只含 `A-Za-z0-9 _ . / : @ % + = ,` 與 `-`。
- 以空白切 token，恰為 `git -C <path> worktree remove <arg>…` 或 `git -C <path> branch -D <arg>…`，至少一個 `<arg>`，每個 `<arg>` 都不以 `-` 開頭；或恰為 `git -C <path> push [-u|--set-upstream] [<arg>…]`，`<arg>` 可為零個，緊接 `push` 的第一個 token 可以是 `-u` 或 `--set-upstream`，其餘每個 `<arg>` 都不以 `-`、`+`（強制推送的 refspec）或 `:`（刪除遠端 ref）開頭；或恰為 `git -C <path> <上述十一個子命令之一> [<arg>…]`，以 `-` 開頭的 `<arg>` 都在該子命令的 `flag_allowed` 清單內，`diff`、`fetch`、`commit` 另受上面的限制。
- `<path>` 以 `<root>/` 開頭（絕對路徑；`<root>` 預設 `$HOME/Projects`）、其後的餘段不能只由 `.` 與 `/` 組成（`<root>/`、`<root>/.`、`<root>/./` 本身不放行）、沒有 `..` 段，且 `[ -d ]` 為真。

不放行（交回正常流程）的形狀：`;`、`&&`、`||`、`|`、反引號、`$`、`(`、換行、`>`、`<`、`#`、引號、反斜線、`~`、萬用字元；`-C<path>` 黏寫、`-c`、`--git-dir`、`--exec-path` 等任何其他 option 或前綴；路徑不存在、在 `<root>/` 外、就是 `<root>/` 本身（含 `.`、`./`）或含 `..`；`worktree remove`、`branch -D`、`push` 的 `--force`、`-f` 等以 `-` 開頭的參數（push 只例外放行緊接 `push` 的 `-u`／`--set-upstream`，所以 `--force-with-lease`、`--delete`、`--mirror`、`--all`、`--tags`、`-o`、`--no-verify` 等都不放行）；push 的 `+` 開頭或 `:` 開頭 refspec。所以 settings `deny` 裡的 `git worktree remove --force*` 不會被繞過（官方文件寫明 hook 回 allow 後 deny／ask 規則仍會評估，hook 輸出格式見腳本檔頭註解）。

**追加**到既有的 `hooks.PreToolUse` 陣列（不要取代 `block-ci-edit` 或其他元素；片段同樣收在 `<REPO>/global/claude/settings.snippets.json`）：

```json
{
  "matcher": "Bash",
  "hooks": [
    { "type": "command", "command": "bash \"$HOME/.claude/hooks/allow-git-c-projects.sh\"" }
  ]
}
```

裝完驗證（離線、需要 `jq`）：`bash tests/test-allow-git-c-projects.sh ~/.claude/hooks/allow-git-c-projects.sh`。設環境變數 `GIT_C_ALLOW_LOG=/path/to/file` 會逐筆 append 決定與原因（平常不設）；每行最後的 `root=default|env|default-invalid-env` 標示 `<root>` 來自預設、`GIT_C_ALLOW_ROOT`，或 `GIT_C_ALLOW_ROOT` 不合規而退回預設。

**改專案根目錄：`GIT_C_ALLOW_ROOT`**。專案不在 `$HOME/Projects`（例如 Windows 的 `D:/Projects`）時，在 `~/.claude/settings.json` 的 `env` 設這個變數；它**取代**預設根目錄（不是再加一個），所以設了之後 `$HOME/Projects/` 底下不再自動放行。

```json
{ "env": { "GIT_C_ALLOW_ROOT": "D:/Projects" } }
```

- 沒設或設成空字串：根目錄是 `${HOME%/}/Projects`，行為與沒有這個變數時完全相同（macOS 不必改任何東西）。
- 有設：先去掉結尾的 `/`，再全部成立才採用：只含 `A-Za-z0-9 _ . / : @ % + = ,` 與 `-`（不能有空白、反斜線、`~`、`$`）；是絕對路徑（以 `/` 開頭，或以 `X:/` 開頭，`X` 是磁碟機代號）；沒有 `..` 段也沒有 `.` 段；去掉開頭的 `/` 或 `X:/` 後還有內容（`/`、`//`、`C:/`、`C:` 都不行）。**任一不成立就退回預設根目錄**（不是關掉 hook，也不會放寬）。
- 路徑是純字串比對：`<path>` 要和 `GIT_C_ALLOW_ROOT` 用同一種寫法。Windows 上設 `D:/Projects` 時，指令裡寫 `git -C D:/Projects/foo ...` 才放行；`D:\Projects\foo`（反斜線）和 `/d/Projects/foo` 寫法一律不表態、會跳出確認，不會誤放行。`GIT_C_ALLOW_ROOT` 本身寫成 `D:\Projects`（反斜線）會退回預設根目錄；寫成 `/d/Projects` 則被當成一般 POSIX 絕對路徑採用，指令也要用 `/d/Projects/...` 才放行。
- 離線測試涵蓋：有效根目錄取代預設根目錄、根目錄本身／`.`／`..` 不放行、結尾 `/` 等同不帶、無效值（`/`、`//`、相對路徑、含 `..` 或 `.` 段、含空白、`C:`、`C:/`、反斜線）退回預設、`C:/...` 寫法與 `/c/...` 寫法的差別（機器上有 `cygpath` 時才跑，否則印 `SKIP`），以及 audit log 的 `root=` 欄位。

**已知限制**：

- 只比對字串：不解析 symlink，`<root>/` 底下指向別處的 symlink 目錄仍會放行；放行的是「對該目錄跑這兩個指令」，不是「該目錄是 git repo」。`<arg>` 只檢查不以 `-` 開頭，不檢查它指向哪裡。
- 路徑含空白、非 ASCII 或上述字元集以外的字元，一律不表態（會跳 prompt），不會誤放行。
- 會被略過：`claude --bare`、`--setting-sources` 不含 user、`disableAllHooks`；略過時等於沒裝，指令回到正常 permission 流程。
- fail-open 語意：`jq` 不在 PATH 或 stdin 不是 JSON 時 exit 1（非阻擋錯誤，stderr 顯示 `auto-allow is INACTIVE`／`did not run`），不給 allow，工具照正常 permission 流程；不會因此多放行。
- 不和 `permissions.allow` 互斥：已有的 allow 規則照常生效，這個 hook 只多一條放行路徑。

### 選配：擋沒帶 `--model`／`--effort` 的 Claude issue session 啟動

`hooks/require-issue-session-model.sh` 已由主安裝連好；要另外改 `~/.claude/settings.json` 才會生效。目的：`global/shared/skills/worktree-session/references/cli.md`「盤點 session 與 issue session」規定 issue session 一律 `--model opus --effort medium`，但這條只寫在 reference 裡，controller 沒載 skill 就看不到；沒帶旗標的 `claude` 吃的是啟動當下 `~/.claude/settings.json` 的 `model`（2026-10-27 四個 issue session 因此開成 Sonnet high 與 Fable）。這個 `PreToolUse` hook 把它變成機械擋板：Bash command 以換行、`;`、`&&`、`||`、`|` 切段，任一段含 `orca worktree create` 或 `orca agent launch` 且含 token `--agent claude`（或 `--agent=claude`、值加引號的寫法），或以 `claude` 為指令（段首，或 `--command "claude …"` 的值）且帶 `-w`／`--worktree`，或是 `orca terminal create --command` 起帶 `-n`／`--name` 的 `claude`，就必須同段含 `--model <值>` 與 `--effort <值>`（`=` 寫法、值加引號皆可；`claude -w` 與 `claude -n` 只認引號外的旗標，寫在 prompt 引號裡的不算；`claude -n` 另外不認 `--` 之後的），缺一即 exit 2、stderr 訊息指向啟動腳本 `scripts/launch-issue-session.py`、完整旗標與 cli.md；只檢查有沒有帶，值的政策留在 cli.md。另外，`orca terminal create --command` 起的 `claude` 名稱以 `(<n>)` 結尾（接手 session）時，不論旗標齊不齊都擋下，訊息指向 `scripts/launch-takeover.py`：手打接手會漏掉舊 session 改名那一步。`--agent codex`、沒有 `--agent` 的純 worktree、直接跑、不帶 `-w` 的 `claude`（`claude -p`、`claude mcp …`、`claude -n …`）、`orca terminal create` 起的不是帶 `-w`／`-n` 的 `claude`、其他指令與非 Bash 工具一律放行；`--prompt` 內文含 `&&` 不影響（旗標依文件順序寫在 `--prompt` 之前）。fail-open：`jq` 不在或 stdin 不是 JSON 時 exit 1、不擋。

**追加**到既有的 `hooks.PreToolUse` 陣列（不要取代其他元素；片段同樣收在 `<REPO>/global/claude/settings.snippets.json`）：

```json
{
  "matcher": "Bash",
  "hooks": [
    { "type": "command", "command": "bash \"$HOME/.claude/hooks/require-issue-session-model.sh\"" }
  ]
}
```

裝完驗證（離線、需要 `jq`）：`bash tests/test-require-issue-session-model.sh ~/.claude/hooks/require-issue-session-model.sh`。設 `ISSUE_SESSION_MODEL_LOG=/path/to/file` 會逐筆 append 決定與原因（平常不設）。

### 選配：擋自己建模擬器

`hooks/block-adhoc-simulator.sh` 已由主安裝連好；要另外改 `~/.claude/settings.json` 才會生效。目的：各 session 自己 `simctl create`、`avdmanager create avd`，用完沒刪，占硬碟，語言與鍵盤設定也不一致。這個 `PreToolUse` hook 擋下建裝置的指令（`simctl create`／`clone`、`avdmanager create avd`、`flutter emulators --create`、`android emulator create`），訊息指向 `mobile-simulator` skill 的 `sim.sh`。搜尋字串、heredoc 內文、commit 訊息裡提到這些指令不擋；使用者明說要另外建一台時，在指令前加 `SIM_ALLOW_CREATE=1`。腳本內部的建立看不到，專案 CI 的模擬器腳本不受影響。缺 `jq` 或 `perl` 時不擋（exit 1，非阻擋錯誤）。

**追加**到既有的 `hooks.PreToolUse` 陣列（不要取代其他元素；片段同樣收在 `<REPO>/global/claude/settings.snippets.json`）：

```json
{
  "matcher": "Bash",
  "hooks": [
    { "type": "command", "command": "bash \"$HOME/.claude/hooks/block-adhoc-simulator.sh\"" }
  ]
}
```

裝完驗證（離線）：`bash tests/test-block-adhoc-simulator.sh ~/.claude/hooks/block-adhoc-simulator.sh`。

## 安裝 Codex

macOS／Linux，symlink 版。

```bash
# 備份既有設定
cp -r ~/.codex ~/.codex.backup-$(date +%F) 2>/dev/null

REPO=~/Projects/FatJohn/agents-guideline   # macOS 主力機；其他機器見上方
python3 "$REPO/scripts/agl.py" install --only codex            # 先預覽
python3 "$REPO/scripts/agl.py" install --only codex --apply    # 寫入；agent TOML 寫成實體檔，其餘是 symlink
```

同步後用 `cmp "$REPO/global/codex/agents/brief_writer.toml" "$HOME/.codex/agents/brief_writer.toml"` 核對新角色。另開 Codex session 確認能選到 `brief_writer`，缺少角色或權限證據時由主對話寫 brief。

### Codex issue session 的退出前檢查（不改設定）

`scripts/codex-exit-check.py` 隨 repo 提供，不需要 symlink、`~/.codex/config.toml`、`~/.codex/hooks.json` 或正式 hook 登記，也不會自行送 `/exit`。啟動 target 時先從該次 rollout 的 `session_meta.session_id` 記下 target Codex session ID，盤點 session 在清理一個仍開著的 Codex issue worktree 前，連同實際的 inventory 與 target terminal handle 執行；檢查器會明確使用 `orca worktree ps --agent-wait --json` 取得等待狀態，核對 target Codex process 持有該 session 的 `thread-writer-locks/<session_id>.lock`，並以 target rollout 的第一個實際 `UserMessage` 綁定原始派工 brief，不以變動後的最新 prompt 取代它；只會去除同一 JSONL turn 中相鄰且異 schema 的 response/event mirror，assistant 或後續 turn 的 prompt 即使文字相同也會保留並 fail closed：

```bash
python3 "$REPO/scripts/codex-exit-check.py" \
  --repo "$REPO" --worktree <wt 絕對路徑> \
  --inventory-terminal <盤點 terminal handle> --target-terminal <issue terminal handle> \
  --target-session-id <target rollout 的 session_meta.session_id>
```

若 Orca 暫缺 `programStatus`，檢查器只在目標有 Orca session ID、狀態閒置且 `agentWait` 明確為空時重查一次。分頁或目標資料改變、重查仍缺狀態時，保留分頁。

Codex 把 AGENTS 指令與環境資訊放在同一則訊息時，檢查器會核對兩段的來源及工作目錄，再找原始 brief。派工後若有新的使用者指令，仍會拒絕退出。

只有 exit 0 才能對該精確 target 使用 `orca terminal send --terminal <target handle> --text '/exit' --enter --json`；exit 1 要保留並回報原因。送出後仍須重跑完整 `worktree-clean-check.py`，再依 `worktree-session` 的 scratch-clean 與 Orca 流程清理。任何未知、工作中、待 tool、其他 terminal 或 detached daemon 都 fail closed；這個退出前檢查不等於使用者的 `--user-authorized` 清理許可。

### 選配的 Codex 換手提醒

安裝腳本後，將下列物件追加到 `~/.codex/hooks.json` 的 `hooks.PostToolUse` 陣列。若沒有這個陣列就建立它，保留 Orca 等既有項目。Windows 請把 `USERNAME` 換成自己的帳號。重新啟動 Codex，在 `/hooks` 檢查並信任這支 hook。

```json
{
  "hooks": [
    {
      "type": "command",
      "command": "python3 \"$HOME/.codex/hooks/context-nudge.py\"",
      "commandWindows": "python \"C:/Users/USERNAME/.codex/hooks/context-nudge.py\"",
      "timeout": 5
    }
  ]
}
```

主對話觸發 `PostToolUse` 時，hook 會讀 rollout 末尾 4 MiB 的用量。達到 300,000 tokens 或視窗的 75% 時，就提醒有後續階段時寫交接卡並啟動接手 session。

每個 session 在同一門檻只提醒一次，記號存放在 Codex home 的 `context-nudge/`。subagent、讀不到用量或無法寫入記號時都不提醒，工具照常執行。用 `python3 -m unittest tests.test_codex_context_nudge` 檢查門檻與例外情況。

### 選配：Codex compact `SessionStart` hook

上方只安裝 hook 腳本，不會改寫或自動註冊使用者的 `~/.codex/hooks.json`。要啟用「compact 後重讀自己的交接卡與票佇列檔」提醒，先把下面的元素**追加**到既有的 `SessionStart` 陣列，保留既有元素。重新啟動 Codex 後，在 `/hooks` 檢查並信任這支 hook。Codex 可能將信任紀錄寫入 config.toml：

```diff
 "hooks": {
   "SessionStart": [
+    {
+      "matcher": "^compact$",
+      "hooks": [
+        {
+          "type": "command",
+          "command": "python3 \"$HOME/.codex/hooks/inventory-session-start.py\"",
+          "commandWindows": "python \"C:/Users/USERNAME/.codex/hooks/inventory-session-start.py\"",
+          "statusMessage": "提醒重讀 Codex 盤點交接卡"
+        }
+      ]
+    },
     ...既有元素...
   ]
 }
```

Windows 請先將 `commandWindows` 裡的範例路徑換成安裝腳本的絕對路徑，保留 JSON 的引號跳脫。

1. 只有盤點主對話可建立盤點卡。請在主 checkout（非 Git 專案用專案根）建立 `.worktrees/handoff/codex/`。
2. 用當前 `CODEX_THREAD_ID` 作為 `<session_id>`，卡片存成 `<session_id>.md`。所在位置一行以 `**所在位置**：inventory session_id=<同一值>；` 開頭。
3. hook 收到 `SessionStart` 且 `source=compact` 時，讀取 `transcript_path` 首行的 `session_meta`。只有 `thread_source=user` 且 `id`、`session_id` 都符合事件的 session ID 才查卡。

無法確認主對話、缺卡、錯卡、路徑逸出、卡片或交接目錄是 symlink、讀取失敗時都靜默略過。卡片只作線索，舊授權不延續。

離線驗證可在不改設定的情況下重跑：`python3 -m unittest tests.test_codex_compact_recovery`。這是模擬 hook payload；註冊後要另外在有對應卡片的實際 session 執行 `/compact`，再送一輪訊息確認提醒進入 context，並把模擬證據與真實 compact 證據分開記錄。

不要把本 repo 的 `.md` symlink 到 `~/.codex/rules/`。Codex 的 `~/.codex/rules/*.rules` 是命令權限規則（Starlark），不是 Markdown 工作守則；Codex 入口 `AGENTS.md` 會直接指向本 repo 的 `global/codex/rules/` 與 `global/shared/rules/` 文件。

若要採用本制度推薦的低成本一般 coding 預設，可將下列設定合併進 `~/.codex/config.toml`；這是建議值，不是
runtime 證據。設定檔只反映預設；當前主 session 的 model／effort 以 runtime metadata 或 CLI header 為準：

```toml
model = "gpt-5.6-luna"
model_reasoning_effort = "max"
```

特定困難任務可在 UI 或 CLI 當次明確選擇 Terra／Sol 與相應 effort；這不代表要改掉一般預設。global instruction 無法在已啟動的主對話中自動切換主 agent，實際可控點是 delegated agent、direct CLI 與下一個 session。

目前 Codex release 會從 `~/.codex/agents/*.toml` 探索 custom agents；這些檔案要用上方同步器安裝成實體 regular files，`AGENTS.md`、hook 腳本與 skills 維持 symlink。repo 更新後先 dry-run，再執行 `python3 scripts/sync-codex-agents.py --apply`（Windows 用 `python`）；既有檔案內容不同時加上 `--update`，同步器會先把檔案或 symlink 備份到 `agents` 目錄外的唯一資料夾。不要預先替少數角色另寫 `[agents.<name>]`；若檔案已有 `[agents]`，只更新其中的並行設定，不可新增第二個 `[agents]` table；只有原本沒有時才新增整段。官方現行 key 是 `max_concurrent_threads_per_session`；`max_threads` 仍可讀取，但只是 legacy alias（見 [Codex subagents 設定](https://learn.chatgpt.com/docs/agent-configuration/subagents)）。

Codex subagent 並行與遞迴上限建議固定：

    [agents]
    max_concurrent_threads_per_session = 4
    max_depth = 1

`max_depth = 1` 的用意是把 subagent 遞迴限制在一層；調高前需重新評估 token、延遲與 working-tree 風險。此 key 以 Codex CLI 0.151.0 的 `--strict-config` 驗證可接受，但**沒有實跑 nested spawn 驗證其行為**，且公開 config reference 沒有列出，因此是本系統的實測相容設定，不是官方 canonical；新 CLI 若拒絕就移除，角色合約本身仍禁止 nested spawn。`codex exec --ephemeral --sandbox read-only` 是單體 fresh reviewer 的 direct CLI 路徑；它直接驗收，不在該 ephemeral process nested spawn。

安裝後實際測一次 named spawn；清單列出角色或 TOML parse 通過不代表能建立。physical TOML 讓目前桌面與 fresh CLI 的 explorer named path 可重跑；named 建立與 model／effort 的 child metadata 仍要以實際工具證據確認。沒有永久 config registration；證據、限制與用法見 `docs/reviews/codex-named-agent-registration.md`，不可用時仍依 runtime adapter 的 permission gate 選 fallback。

Codex 的三個層次要分開看：standalone `~/.codex/agents/*.toml` 只提供角色設定與註冊來源；named role runtime 只有在當前 surface 明確選中並取得證據時才算套用；named unavailable 時由 runtime adapter 選擇實際 `agent_type=default` 或 direct CLI，並加上 `global/codex/rules/delegation-templates.md` 的 adapter envelope 與完整 logical-role contract，再明確傳入 mapping 的 model／effort。generic spawn 要 override model／effort 時，`fork_turns` 必須是 `none` 或正整數，不能用 full-history fork。permission 分成 logical contract 與 runtime evidence：寫入角色可在父 session 權限涵蓋 approved scope 時用 `default`；read-only 角色只有 runtime 已是 read-only 時可用 `default`，否則改走 `codex exec --sandbox read-only`。generic／direct CLI 是可執行 fallback，不是 custom role；若 model／effort／permission 證據完整，可作獨立驗收，缺證據則標 runtime 未驗證、不能正式結案。

Codex Memories 是精選長期記憶層，需在 `~/.codex/config.toml` 啟用：

```toml
[features]
memories = true
```

兩個平台共用的十一個 global skills：`handoff` 提供 brief、回報、verifier 判定、session 交接四張固定卡（session 卡有 remember plugin 時交給它存、否則寫專案根 `.agents/HANDOFF.md`；兩平台的盤點 session 各存自己的卡，例外見該 skill §4），`git-commit` 定 commit message 格式與 squash merge 標題，`create-pr` 負責分析 branch 變更並準備 Pull Request，`worktree-session` 處理開工建 worktree、多個獨立 issue 各開頂層 session 與 worktree 清理（Orca、tmux、分頁只是 session 的容器），`writing-principles` 提供長存文件（README、接入指南、設計說明、流程、參考頁、wiki 頁）的 12 條寫作原則、判定與純標準庫檢查腳本（`scripts/check_docs.py`），寫的人與 verifier 跑同一支，`agent-rules` 替任何專案 repo 建立或稽核 AGENTS.md／CLAUDE.md 的程式碼規則（三層盤點、機械可驗的規則降級成 lint、常駐檔標題能否單獨判斷適用性、`scripts/rules_index.py` 單一來源產生索引與核對 reviewer 版本的 ID／severity、`scripts/active_lints_dart.py`／`active_lints_android.py` 解 Dart 與 Android Lint 的啟用集合，參考頁涵蓋 TypeScript／ESLint、Dart／Flutter、Kotlin／Android、Swift／iOS），`layer-audit` 唯讀稽核任何 repo 的防線層（結構、機器擋、跑起來驗、文字規則、獨立審查）有沒有啟用、進 CI、會讓 CI 失敗，核心是純標準庫腳本 `scripts/layer_audit.py`，只由使用者打指令觸發（Claude 端 `disable-model-invocation: true`，Codex 端 `agents/openai.yaml` 的 `allow_implicit_invocation: false`），`verify-recipes` 替任何專案 repo 寫使用者視角的驗證食譜（每個使用者看得到的功能一節：怎麼走到、驅動指令、看到什麼算過、陷阱，不放實作細節，每條在本機 clone 實跑過才算），同樣只由使用者打指令觸發，`ticket-format` 定 ClickUp 票與 GitHub issue 共用的標題規則、prefix 與 label 何時加、描述段落（情況、要做什麼、驗收條件、不含、背景，另有重現步驟、設計稿等選填段）與配套規則，`k8s-manifest-review` 在寫或改 K8s manifest、Dockerfile 之後或被要求審查時，先跑 `kustomize build`、`kubeconform`、`kube-linter`、`hadolint`，再由沒參與撰寫的 reviewer 照判斷清單看設定合不合理，專案規定一律從被審 repo 的 `AGENTS.md`／`CLAUDE.md` 讀，`mobile-simulator` 在 macOS 上需要 iOS 或 Android 模擬器時，用 `scripts/sim.sh` 開固定的 iPhone 17e 或現建一台 Android，用完收掉。`maintain-guideline` 與 `usage-review` 是 repo-only：Claude 在本 repo 開工時自動可用，Codex 維護本 repo 時直接讀 `.claude/skills/maintain-guideline/SKILL.md`；`usage-review` 只解析 Claude Code 本機 session jsonl（`~/.claude/projects`），不裝到 Codex。除錯前的環境檢查清單是文件不是 skill：`docs/debug-environment-first.md`；驗收、派 verifier 與查詢型 subagent、驗收後修正與卡住換路也是文件：`docs/dispatch.md`。這不是自動事件史；若未來需要像 Claude remember plugin 一樣的自動時間軸，再用 Codex hooks 補第二階段。

Codex 的 LSP／語意工具、plugin／skill context 盤點與瘦身，按需讀 `<REPO>/docs/reviews/codex-tooling-audit-2026-10.md`。

## 安裝（Windows／PowerShell）

> ⚠️ **這一段要用系統管理員的 PowerShell 跑。**
> Windows 在**建立** reparse point 的當下就依建立者的 token 蓋信任等級：非提權建的是 Level 1，啟用 RedirectionTrust 的行程一律拒絕走訪，回 `ERROR_UNTRUSTED_MOUNT_POINT`（os error 448）；admin 建的是 Level 2，誰都讀得到。非提權裝的話連結會全部建得起來、`LinkType`／`Target` read-back 也全綠，但 Claude Code 與 Codex 讀不到任何全域設定——「安裝全綠＋完全失效」。
> 在 `FatJohn-PC` 上實測確認（同一個目標檔，admin 建的讀得到、非 admin 建的 448）。Developer Mode 只決定「能不能建」，不決定「建出來能不能用」。
> **裝完一定要實際讀一個檔驗證**（`Get-Content "$HOME\.claude\CLAUDE.md" -TotalCount 1`），不要只查 `LinkType`。不能提權的機器改用下一節的實體檔同步。

一次裝好 Claude Code 與 Codex 兩側。**用系統管理員的 PowerShell 跑**（理由見上方警告）。Developer Mode 只是讓非提權也「建得起來」，建出來的是不受信任的 Level 1 連結，所以開不開 Developer Mode 都不影響這裡——提權才是關鍵。

```powershell
$REPO = 'D:\Projects\FatJohn\agents-guideline'   # 本機 repo 位置；其他機器見上方
python "$REPO\scripts\agl.py" install            # 先預覽
python "$REPO\scripts\agl.py" install --apply    # 寫入；不是系統管理員時會拒絕
```

預覽點名「略過（已存在，需手動處理）」的檔，先自己搬成 `.bak-<日期>` 再加 `--apply`；`agl` 不搬動也不覆蓋它們。`agl` 指令在 Windows 是 `~/.local/bin/agl.cmd`。

⚠️ `agl.py` 在 Windows 沒有實跑過（`install`、`doctor`、`update`、`agl.cmd` 與系統管理員檢查都是）。裝完除了 `agl doctor`，照上方警告用 `Get-Content` 實際讀一個檔。連結的 read-back：

```powershell
Get-ChildItem "$HOME\.claude","$HOME\.claude\agents","$HOME\.claude\skills","$HOME\.codex","$HOME\.codex\agents","$HOME\.agents\skills" -Force |
  Where-Object LinkType | Select-Object FullName, LinkType, @{n='Target';e={$_.Target}}
```

Windows 專屬注意：

- **目錄可用 symlink 或 junction，檔案只能用 symlink**——`~/.claude/CLAUDE.md` 這種跨磁碟的檔案不能用 hardlink（hardlink 不可跨磁碟區）。
- **Windows 檔名不分大小寫**：既有的 `~/.claude/claude.md` 與本 repo 的 `CLAUDE.md` 是同一個檔，所以上面的預覽會點名它。搬成 `.bak-<日期>` 之後打開看一次——舊的全域 CLAUDE.md 若有值得保留的個人偏好，照 macOS 安裝段落「指令可重跑」後的說明手動併進 repo 的 `global/claude/CLAUDE.md`（`agl` 不搬開也不合併）。
- 上方 Codex 的 `~/.codex/config.toml` 合併說明（model／`[agents]`／`[features] memories`）**兩個平台都適用**，Windows 也要照做。
- 要在這台機器 commit 本 repo 時，另照最後一節「本 repo 的 commit 閘門：擋專案真名」的 PowerShell 指令啟用。

## 安裝實體檔同步版

**不能提權的機器**用這個。連結建得起來卻讀不到（Level 1／os error 448，見上方警告、`global/shared/hosts/windows.md` 與 `docs/hosts-detail.md`）而又拿不到 admin 時，改用同步器把 repo 寫成**實體檔複本**，裝的是跟 symlink 版同一份清單（上方「安裝對應」的所有列，除了 `~/.codex/agents/*.toml` 由另一支 `sync-codex-agents.py` 負責）：`global/shared/hosts/<key>.md`→`~/.claude/host-facts.md` 依平台自動選 `macos`／`windows`，`--host-key` 可覆寫；`hooks/` 與 `ripgreprc` 只寫檔，`settings.json` 仍要手動加（見上方「SessionStart hook」與「選配」）。

全新安裝用 `python scripts/agl.py install --copy`（先預覽，再加 `--apply`），Codex agent TOML 也一起裝。更新用 `agl update`。

從既有的 symlink 換成複本時，用下面的同步器：

```bash
python scripts/sync-profile.py --prune                                  # 先預覽
python scripts/sync-profile.py --prune --apply --replace-symlinks       # 首次遷移：寫入
python scripts/sync-codex-agents.py --apply                             # Codex agent TOML 另一支
```

`--apply` 結束前會**逐檔開起來比對 bytes** 才算成功——在這類機器上「連結存在」不是證據，只有真的讀得到才是。既有檔案被取代前會先搬進同步器輸出的 `~/.claude.backup-*`；內容被手改過要覆蓋得再加 `--update`；`--prune` 只清掉「指向本 repo 但清單裡已經沒有」的舊連結，別人的連結與你自己建的檔不動。同步器遇到本次可捕捉的 move、write 或 read-back 失敗時會回復已搬開的項目與本次新建的檔案；若回復本身失敗，錯誤會保留可復原的 backup 目錄路徑。它不保證處理程序遭強制中止時的復原。

`--replace-symlinks` 是防呆閘門：只要計畫要把既有 symlink（或整棵 symlink 目錄）換成實體檔複本，`--apply` 沒帶這個旗標就會被 `SyncError` 擋下、不寫入任何東西——避免在其實是 symlink 安裝的機器（例如主力 Mac）上誤跑這支腳本，把整套 symlink 靜默換成複本。日常重跑（計畫裡已經沒有 migrate 動作）用 `python scripts/sync-profile.py --apply --update` 即可，不必再帶它。

⚠️ **代價：改了 repo 不會自動生效**。symlink 版改完即時生效，複本版要跑 `agl update`，或手動 pull 後重跑 `python scripts/sync-profile.py --apply --update`。這條寫在 `global/shared/hosts/windows.md`。

## 從 v1 升級

v1 是舊目錄結構（repo 根目錄的 `rules/`、`rules-controller/`、`skills/`、`hosts/` 等）。切到本結構的機器要清掉舊安裝，否則 `~/.claude/rules/` 會同時載入舊的 `20-judgment.md` 與新的 `judgment.md`，主安裝也會因為「已存在」而略過全部舊連結。

| 舊安裝 | 處理 |
|---|---|
| `~/.claude/rules-controller` | 移除（內容已併入 `docs/dispatch.md` 與 `route-card.md`） |
| `~/.claude/rules/{00-environment,05-hosts,10-dispatch,20-judgment,50-lessons}.md` | 移除 |
| `~/.claude/skills/{maintain-guideline,usage-review}` | 移除（改為 repo-only） |
| `~/.agents/skills/{maintain-guideline,session-handoff}` | 移除（`session-handoff` 由 `handoff` skill 取代） |
| `~/.claude/agents/worker-opus.md`、`~/.claude/agents/worker.md` | 移除（`worker-opus` 車道 2026-09 已刪；`worker` 於 v4 2026-10-29 日落，controller 自做） |
| `~/.claude/skills/parallel-dispatch`、`~/.agents/skills/parallel-dispatch` | 移除（v4 改名 `worktree-session`，重跑主安裝建新連結） |
| `~/.claude/skills/dispatch`、`~/.agents/skills/dispatch` | 移除（內容搬到 `docs/dispatch.md`） |

symlink 安裝：先列出所有指向 repo 的連結，確認清單後再刪（`echo` 換成 `rm`），然後重跑上方主安裝。`rm` 一條連結不會動到 repo。

```bash
REPO=~/Projects/FatJohn/agents-guideline
for l in ~/.claude/* ~/.claude/agents/* ~/.claude/skills/* ~/.codex/AGENTS.md ~/.agents/skills/*; do
  [ -L "$l" ] || continue
  case "$(readlink "$l")" in "$REPO"/*) echo "$l";; esac   # 確認清單後，把 echo 換成 rm
done
```

PowerShell（symlink）：同樣先只列出指向 repo 的連結，確認後再接 `Remove-Item`：`Get-ChildItem "$HOME\.claude","$HOME\.claude\agents","$HOME\.claude\skills","$HOME\.codex","$HOME\.agents\skills" -Force | Where-Object { $_.LinkType -and "$($_.Target)" -like "$REPO*" } | Select-Object FullName, Target`（`$REPO` 見上方 Windows 腳本）。

實體檔複本安裝：`python scripts/sync-profile.py` 預覽時會在最後列出 `legacy:` 開頭的舊項目（`--apply` 後再列一次）。同步器**只列出、不刪**這些複本；`--prune` 只會清掉指向本 repo 的舊 symlink。清單裡的項目用 `rm -r`（PowerShell 用 `Remove-Item -Recurse`）逐項刪掉，再 `--apply --update`。舊的 `~/.claude/rules` 若還是指向舊 repo 位置的 symlink，同步器會以 `foreign tree redirect` 擋下，先把該連結移走再重跑。

## 本 repo 的 commit 閘門：擋專案真名

只給要 commit 本 repo 的維護者；只安裝全域設定的機器不用做。本 repo 是公開 repo，不寫非公開專案真名（`.claude/skills/maintain-guideline/SKILL.md` §3）。

- `.githooks/pre-commit` 與 `.githooks/commit-msg` 都呼叫 `scripts/private-names-check.py`。
- pre-commit 掃 staged 的每個新增或修改檔，路徑與內容都掃；commit-msg 掃 commit message，`git commit -v` 的 scissors 行以下不掃。
- 命中名單任一字串（不分大小寫）就擋下 commit。訊息列出檔案與行號、命中名單的第幾行，不印名單內容。
- 名單不進本 repo，放在 repo 外的 UTF-8 純文字檔（可帶 BOM）：每行一個字串，空行與 `#` 開頭的行略過。名單不是 UTF-8 時擋下 commit 並說明。
- 路徑命中時，訊息裡的路徑把命中的字串換成 `<list entry N>`。
- 名單路徑由這個 clone 的 git config `privateNames.file` 指定。沒設定或檔案不存在時放行並印一行提示，別人 clone 本 repo 不受影響。
- 主力機的名單放在私有 repo `agent-memory` 的 clone 裡，與代號對照同一個目錄。

macOS／Linux 在主 checkout 跑一次。`git worktree` 建的 worktree 共用同一份 config；`core.hooksPath` 是相對路徑，各 worktree 用自己 checkout 的 `.githooks`：

```bash
git -C ~/Projects/FatJohn/agents-guideline config core.hooksPath .githooks
git -C ~/Projects/FatJohn/agents-guideline config privateNames.file ~/Projects/FatJohn/agent-memory/claude/FatJohn__agents-guideline/private-names.txt
```

Windows（PowerShell；`<agent-memory>` 換成該機 `agent-memory` clone 的路徑）：

```powershell
git -C 'D:\Projects\FatJohn\agents-guideline' config core.hooksPath .githooks
git -C 'D:\Projects\FatJohn\agents-guideline' config privateNames.file '<agent-memory>\claude\FatJohn__agents-guideline\private-names.txt'
```

驗證：`git -C <REPO> config --get core.hooksPath` 應回 `.githooks`。行為測試在本 repo 跑 `python3 -m unittest tests.test_private_names_check`，它用假名夾具建暫存 repo、實跑 commit。

已知限制：

- `git commit --no-verify` 會略過；rebase、cherry-pick 重放的 commit 與沒有衝突的 `git merge` 都不經過這兩個 hook（實測放行）。只擋 commit 當下，不掃舊歷史、PR 內文與 issue；用 `gh` 送出的由下一節的 hook 擋。
- 用編輯器寫 commit message（不帶 `-m`）時，git 範本裡的註解行也會被掃，包括分支名、刪除或改名的路徑。刪除或改名含真名的路徑時改用 `-m`。
- 比對是子字串：條目越短越容易誤擋一般用字。
- hook 用 `python3`，找不到再用 `python`；兩者都不能跑，或檢查用的 git 指令失敗時，擋下 commit。
- Windows 未實跑：hook 由 Git for Windows 的 sh 執行，`.githooks/*` 由 `.gitattributes` 固定成 LF。

### 選配：用 `gh` 送出前擋專案真名

`hooks/block-gh-private-names.sh` 已由 Claude Code 的主安裝連好；要另外改 `~/.claude/settings.json` 才會生效。commit 閘門管不到 issue 與 PR 的內文，GitHub 又會保留編輯紀錄，所以在送出前擋。它是 `PreToolUse` hook，跟 commit 閘門用同一支 `scripts/private-names-check.py` 與同一份名單（`privateNames.file`）：

- 檢查對象：在任何目錄裡用 `gh issue` 或 `gh pr` 的 `create`、`edit`、`comment`、`close`、`reopen`，以及 `gh pr review`、`gh pr revert`，寫到本 repo 時的標題、內文與留言。目標可以是目前目錄的 origin，或用 `-R`、`GH_REPO`、issue 或 PR 的網址指定。「本 repo」與名單取自 hook 所在 checkout 的 origin 與 `privateNames.file`；指令裡任何地方出現本 repo 的 `owner/repo`（更長的 owner 或 repo 名，以及看得出是本機路徑的不算：前面是空白或 `=`、從 `/`、`~`、`.`、`$HOME`、`$PWD` 開始）也當成可能寫到本 repo，因為漏認目標會無聲放行。目前目錄的 clone 自己設了名單時，寫到它的 origin 也照它的名單檢查。
- 命中就擋下整條指令，訊息只寫是哪一段的第幾行、命中名單的第幾行。內文沒命中時再掃一次整條指令（路徑與 `--repo` 的值不算），所以同一條指令的其他部分提到真名也會擋。
- 內文可以直接寫在指令列、用 heredoc，或用 `--body-file <檔>`。
- 執行前讀不到內文也擋下，訊息要求改寫法：管線、`< 檔`、其他程式的輸出（`"$(程式)"`、沒有設過的變數）、用陣列或 `"$@"` 帶的參數、`--fill`，以及同一條指令裡前面有唯讀指令以外的程式提到的檔。先用另一次呼叫把檔寫好，再送 `gh`。
- 名單沒設定或檔案不存在、目標是別的 repo、唯讀的 `gh` 指令都放行。

**追加**到既有的 `hooks.PreToolUse` 陣列（不要取代其他元素；片段同樣收在 `<REPO>/global/claude/settings.snippets.json`）：

```json
{
  "matcher": "Bash",
  "hooks": [
    { "type": "command", "command": "bash \"$HOME/.claude/hooks/block-gh-private-names.sh\"" }
  ]
}
```

裝完驗證（離線、需要 `jq`）：`bash tests/test-block-gh-private-names.sh ~/.claude/hooks/block-gh-private-names.sh`。

已知限制：

- 看不到的寫法至少有：`gh api`、腳本裡面的 `gh`、`gh pr merge` 的標題與內文、`-R` 的值用大括號展開（`acme/{widgets,gadgets}`）、同一條指令裡由腳本改寫而指令沒寫出檔名的內文檔。它靠解析指令文字判斷，不是完整的 shell，刻意繞一定繞得過。
- 在別的 repo 的目錄裡，目標的 owner/repo 執行前讀不到時不檢查，因為分不出是不是寫到本 repo：`-R`、`GH_REPO` 或網址的這一段放在沒設過的變數、來自其他程式的輸出，或拆成幾段用陣列、`"$@"` 帶，而指令其他地方也沒完整寫出本 repo 的 `owner/repo`。
- 會多擋的寫法至少有：寫到別的 repo，但指令裡提到本 repo 的 `owner/repo`，而且內文含名單裡的名稱或執行前讀不到（把內文先寫成檔，用 `--body-file` 帶，指令裡就不會提到；相對路徑、含空格的路徑、反引號或全形標點後面的路徑、`"$HOME"/…` 這種引號只包變數的路徑也算提到）、`gh pr review --approve <別的 repo 的 URL>`（改用 `-R`）、`F=$(mktemp)` 之後先 `cd` 再用 `"$F"`（改用寫明的絕對路徑）。
- 只有 Claude Code 的 Bash 工具會經過它；Codex、網頁與使用者自己的終端機不會。
- 複本安裝的機器，hook 旁邊沒有檢查腳本，改用目前 clone 的那一份；只在該 clone 設了 `privateNames.file` 時才執行，所以在別的目錄裡寫到本 repo 時不檢查。
- `python3` 與 `python` 都不能跑，或檢查本身出錯時不擋（exit 1，transcript 看得到 `block-gh-private-names:`）。
- Windows 未實跑。
