# 票佇列檔：每張票能不能做、擋在哪

配合 [../SKILL.md](../SKILL.md) §2「多個 issue：一 issue 一頂層 session」的盤點 session 使用。佇列檔是一個專案的票索引：每張票一行，寫現在能不能做、擋在哪或等誰，讓盤點 session 讀一個檔就能回答「接下來可以做什麼」，不必重掃 tracker。票的內容（描述、驗收條件、留言）以 tracker 為準，佇列檔不抄。`<REPO>` 依全域入口的 Bootstrap 解出。

專案有佇列檔才適用本檔；沒有的專案照 SKILL §2 現查 tracker。

## 位置與檔名

`<STORE>/queue/<專案>.md`，一個專案一個檔，專案可以跨多個 repo。

- `<STORE>` 是本機放 agent 記憶的私有 git repo 的 clone，路徑在本機事實（全域入口匯入的 host-facts）「記憶同步載體」那條。本機事實沒有這條的機器，問使用者一次要放哪個不進專案版控的目錄，把答案補進該機的 hosts 檔。
- `<專案>` 用小寫英數與連字號（`shop.md`）。
- 不放專案 repo 裡：一個專案可能跨好幾個 repo，票的狀態也不跟著程式碼的 branch 走。
- 找目前專案的檔：`rg -n '^涵蓋：' <STORE>/queue/`，目前工作目錄落在哪個檔的涵蓋路徑底下就是那個檔（在 worktree 裡也照所屬 repo 的路徑比）。沒有任何檔涵蓋，就是這個專案沒有佇列檔。
- 建新檔只在使用者要求時做，由盤點 session 建：照下面的格式寫檔頭與各線的標題，跑一次「與 tracker 比對」，把「檔裡缺的票」逐張歸線、判狀態後加進去。

## 格式

```markdown
# 票佇列：shop
涵蓋：~/Projects/acme/shop-workspace、~/Projects/acme/shop-sdk
Tracker：ClickUp，folder_ids 90120001，assignee 是我、未關、含子票
比對：2026-12-08

## web
- SHOP-812 | ready | 登入頁改版
- SHOP-820 | blocked | 會員等級 API 串接 | 等 SHOP-815 的 API 上 staging（後端 Lin）
- SHOP-833 | waiting-me | 退款流程文案 | 回 PM 的三個文案選項（票留言 12-09）

## sdk
- SHOP-790 | doing | iOS SDK 0.7.0 發版 | sub-shop-790
- 86abc1 | ready | 補 SDK 接入指南的錯誤碼表 | 先做，SHOP-812 要引用
```

- **第 1 行**：`# 票佇列：<專案>`。
- **檔頭**：第一個 `## ` 之前只有下面三行，鍵名與全形冒號照寫，三行都要有。
  - `涵蓋：`這個專案的 repo 或 workspace 目錄，絕對路徑或 `~` 開頭，多個用 `、` 分隔。
  - `Tracker：`比對時要用的查詢條件，寫到照抄就能查：哪個 tracker、哪個 space／folder／list 的 id 或哪個 repo、assignee 是使用者、未關、含不含子票。
  - `比對：`上次與 tracker 比對的日期 `YYYY-MM-DD`；沒比過寫 `未比對`。
- **線**：一條線一段 `## <線>`；沒有分線的專案只寫一段 `## 全部`。同一段內由上到下是建議的先後。沒有票的線留著標題。
- **票**：一張一行 `- <票號> | <狀態> | <標題>`，需要時加第四欄 ` | <擋在哪或等誰>`。分隔是前後各一個半形空白的 `|`；欄位內容裡的 ` | ` 改成 `／`。同一張票只出現一次。
  - 票號寫 tracker 上看得到的那個：ClickUp 有 custom id 用 custom id，沒有用 task id；GitHub 用 `#<n>`，同一個檔有不只一個 repo 時寫 `<owner>/<repo>#<n>`。
  - 標題照 tracker 的標題，可以截短。
- **狀態**只有四個：

| 狀態 | 意思 | 第四欄 |
|---|---|---|
| `ready` | 現在就能開工，沒有 session 或人在做 | 選填：先後的理由或下一步，一句 |
| `doing` | 已經有 session 或人在做 | 必填：session 名稱（`sub-shop-790`），或誰在做 |
| `blocked` | 等別人或別的票，使用者現在動手也推不動 | 必填：擋在哪（哪張票、哪個環境、哪個決定）與等誰 |
| `waiting-me` | 等使用者本人回答、決定、授權或手動操作 | 必填：等使用者做什麼。題目的細節已經在票的留言、PR 或還開著的 issue session 分頁時，寫一句並寫出在哪；細節只在盤點 session 自己的對話裡時，把要決定什麼、選項與建議在這一欄寫完，不指向盤點 session 的對話（它換手或 compact 後就找不到了） |

- **只寫現況**。不寫：做完的票、歷史、已解掉的 blocker、被推翻的決定、票的描述與驗收條件、進度紀錄。標題、檔頭三行、線的標題與票以外的行都算格式錯誤。
- 寫完或改完跑 `python3 <REPO>/scripts/queue-diff.py --queue <佇列檔>`，exit 0 才算寫好；exit 2 照它印的行號改。

## 誰能寫

只有盤點 session。issue session、旁支 session 與 subagent 不寫也不改佇列檔：它們知道的票狀態變化寫在自己的交付檔（`Status`、`Open questions`、`Notes`，見 SKILL §2「issue session result」），盤點 session 收結果時據此更新。同一個專案同時只有一個盤點 session 在寫；換手時由接手的那個寫。使用者自己手改不受限。

理由：兩個 session 各自覆寫同一個檔，後寫的會蓋掉先寫的；單一寫入者才能讓檔案內容就是現況。

## 什麼時候更新

| 事件 | 怎麼改 |
|---|---|
| 開票：盤點 session 開的、使用者說開了、交付檔 `Notes` 列出拆出來的後續票 | 在對應的線加一行，狀態照當下判 |
| 起了 issue session | 那張票改 `doing`，第四欄寫 session 名稱 |
| 被擋：使用者說的，或交付檔的 `Status` 是 `blocked`、`Open questions` 有題 | 等別人改 `blocked`，等使用者改 `waiting-me`；第四欄寫擋在哪或等什麼 |
| 解擋 | 改回 `ready`（還有 session 在做就 `doing`）；第四欄原本的擋因整個換掉 |
| issue session 交付：監看報 `delivered` | 讀交付檔。票在 tracker 關了就刪行；還開著、還在使用者名下（等 QA、等發版、還有下一階段）就留著這一行，照它現在等什麼改狀態；`Notes` 列的後續票照「開票」加行 |
| 做完：票在 tracker 關了、轉給別人，或使用者說不做了 | 刪行 |

改完的那一輪結束前跑格式檢查，並在 `<STORE>` commit 這一個檔：`git -C <STORE> add queue/<專案>.md`，再 `git -C <STORE> commit -q -m "queue: <專案>" -- queue/<專案>.md`。不 push（全域邊界 3）。commit 失敗不擋盤點，下次改檔時一起 commit。

## 刪除規則

- 做完的票整行刪掉：不搬到「已完成」區，不加刪除線，不留註記。
- 解掉的 blocker 從第四欄刪掉，換成現況或留空；不寫「原本擋在…，已解」。
- 歷史不在這個檔：票的經過看 tracker 的留言與 PR。

## 開場怎麼讀

使用者問「接下來可以做什麼」或要盤點時：

1. 照「位置與檔名」找佇列檔。沒有就照 SKILL §2 現查 tracker，不自己建檔。
2. 有檔就讀它回答，不呼叫 tracker 的列表或搜尋工具。回答先照線列 `ready` 的票（照檔內順序），再列 `waiting-me`（使用者動手就能解），`blocked` 與 `doing` 各報張數，使用者問才展開。
3. 只有三種情況碰 tracker：要為某一張票寫 brief 時讀那一張票（Claude 交給 `brief-writer` 讀，見 SKILL §2「brief 草稿」）；使用者要求比對；檔頭 `比對：` 的日期距今滿 7 天或是 `未比對`，這時先跑下面的比對再回答。
4. open PR 與 issue worktree 的狀態不在佇列檔裡，需要時照 SKILL §2 用 `gh` 與 `issue-status.py` 現查。

## 與 tracker 比對

把 tracker 上 assignee 是使用者、未關的票與佇列檔對一次，列出「檔裡缺的票」與「檔裡多的票」。只在使用者要求，或 `比對：` 滿 7 天時跑，不是每次盤點都跑：tracker 的回應會整包進 context。

1. **查 tracker**：照檔頭 `Tracker：` 的條件列出票，只要票號與標題。有 ClickUp MCP 時用 `clickup_filter_tasks`：`assignees: ["me"]`、`fields: ["custom_id"]`，`include_closed: false`，加檔頭寫的 space／folder／list id；檔頭寫不含子票時再帶 `subtasks: false`（預設含子票）。回應的 `has_more` 是 true 就帶 `page: <next_page>` 再查，直到 false。
2. **存檔**：每一頁的回應原樣存成一個 JSON 檔，放 session 的暫存目錄（`page-0.json`、`page-1.json`…），保留 `tasks`、`count`、`page`、`has_more`、`next_page`；每張票至少留 `id`、`custom_id`、`name`。其他 tracker 存成同樣欄位的陣列 `[{"id": "#12", "name": "…"}]`。票多到超過一頁時，可以把第 1、2 步交給能寫檔的旁支查詢 subagent，只收存檔路徑與每頁張數。
3. **比對**：`python3 <REPO>/scripts/queue-diff.py --queue <佇列檔> --tickets <page-0.json> [<page-1.json> …]`。exit 0 時印兩份清單；exit 2 是輸入不完整（佇列檔格式錯、某頁的張數與 `count` 不符、前面或後面的頁沒給），照訊息修正後重跑，這時沒有清單可用。佇列檔的票號等於 tracker 那張票的 `custom_id` 或 `id` 就算同一張。
4. **處理清單**：
   - 檔裡缺的票：逐張讀票，歸線、判狀態後加行；判不出的列給使用者決定。
   - 檔裡多的票：逐張看 tracker 上的狀態。關了或轉給別人就刪行；還開著、只是不在查詢條件內（使用者在追別人名下的票）就問使用者留不留。
5. 檔頭 `比對：` 改成今天，跑格式檢查，照「什麼時候更新」commit。

沒有能列票的 tracker 工具（例如該平台沒接 ClickUp MCP）時比對跑不了：回報這一點，不拿別的方式湊。
