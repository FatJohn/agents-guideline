---
name: handoff
description: 交接的四張固定卡，Claude 與 Codex 共用：派工 brief 卡、subagent 回報卡、verifier 判定卡、session 交接卡。寫派工 brief、收尾回報、寫驗收判定、使用者要收尾、離開、compact、交給另一個 agent、下次接續、要你開新 session 接手或另開 session 做別的事（「開新 session 繼續」「開新的 session 做 X」「開 orca session」）時使用。Use for wrap-up, handoff, resume later, open a new session, brief, report, verdict, save progress.
---

# handoff — 四張固定卡

交接格式固定，欄位不增不減，讓收的人不必重讀對話。誰在什麼時候用：§1 controller 派工、§2 subagent 回報、§3 verifier 回報、§4 session 收尾或交給另一個 agent；§5 寫給使用者的回報裡，待決選擇怎麼分「直接做」與「要問」、題目怎麼寫。為什麼要這些欄位、缺欄怎麼處理，見 `<REPO>/docs/dispatch.md` §3『派工合約與回報』、§2『修正與驗收輪次』（Codex 對應：`<REPO>/global/codex/rules/dispatch.md`）。issue session 的 brief 與 result 欄位另見 `~/.claude/skills/worktree-session/SKILL.md` §2（result 的格式跑 `python3 <REPO>/scripts/result-check.py --template` 看）。

## 1. brief 卡

controller → subagent。缺任一欄就是不合格的派工：

```text
你是被派來的執行者，親自完成本任務，不要再呼叫 Agent 工具轉包。（只有 general-purpose 要寫；Explore／Plan／verifier 可省）
目標與動機：<要達成什麼、為什麼；使用者原話、已知限制>
Scope（只能改）：<絕對路徑清單>   不得改：<絕對路徑清單>
single-writer：本 working tree 目前只有你在寫；落地位置 <絕對路徑>
已附素材：<附了哪些 diff、行號、關鍵段落、指令輸出>   不要重讀：<檔案>   請自讀：<檔案:行號範圍>
Invariants：<修完後必須成立的條件>
Phases：<逐 phase；每 phase 跑哪些驗證>
Validation commands：<逐條可執行>
驗收條件：<逐條、可機械判定>
回報格式：依回報卡（§2）；長產物落檔 <絕對路徑>，檔名不以 report／summary／findings／analysis 開頭
```

- 路徑一律絕對路徑；已讀過的素材直接附，不叫 subagent 重讀。
- 要求補齊某個格式欄位時加一句「查無來源就留空」。
- 除 brief 草稿外，subagent 不寫 repo（verifier 只寫 repo 外探針目錄；Claude 的 `brief-writer` 與 Codex 的 `brief_writer` 只寫 `.worktrees/briefs/` 的草稿，prompt 帶什麼見 worktree-session skill §2「brief 草稿」），所以派 verifier 與查詢型 subagent 時省 single-writer、Invariants、Phases 三欄，Validation 改填「驗收用的探針與 repo 外落檔路徑」，其餘欄不省；fresh `code-review` 從 diff 推 bug，驗收條件也可省。這三欄是給 controller 自做用的：同一張卡就是開工前的 plan，目標、Scope、Invariants、Phases、Validation、驗收條件寫在第一次改檔前，之後的 verifier brief 逐字沿用。
- **派 verifier 時**，上游（給本 session 的 brief 與它指向的票）裡講產出內容或實際執行結果的驗收條件，沒列進本 brief 驗收條件的，在「已附素材」逐條一句寫原因與去向：附了哪份輸出、由另一輪驗收、還沒做與做完由誰驗、不在本 session 範圍。流程步驟（開 PR、留言、merge）與等使用者確認的不必列；delta 輪只寫有變的。
- **派 fresh `code-review` 時**，「已附素材」列出 controller 已知、不必重報的項目，每項一句：待授權或等後續步驟的事（依賴還沒升版、tag 還沒發）、已決定不修的既有問題、已寫進 PR 內文或同時派出的驗收 brief 的風險；末尾加「認為理由不成立時才報」，沒有就寫「無」。「目標與動機」只寫 diff 做了什麼、新增或改動了哪些寫入入口與共享狀態，不列製作者自己擔心的「特別留意」檢查點：那份清單只涵蓋製作者想過的地方，reviewer 的篇幅會跟著收進去。
- **派 fresh 審查者套 `<REPO>/global/shared/rubrics/code-change.md` §7『失敗路徑與不可逆副作用』時**（diff 含外部呼叫、權限請求或不可逆副作用；誰來審見 Claude：`<REPO>/docs/dispatch.md` §1『驗證不自驗』；Codex：`<REPO>/global/codex/rules/dispatch.md` §6『驗證語意』）：驗收條件加一條「§7 每題逐一回答，查過沒問題的寫查了哪裡」，並在「已附素材」列出 diff 新增或改動的每個寫入入口與外部呼叫（函式名＋`檔案:行號`），以及會寫同一筆資料的既有入口。§7「重入」題要有這份清單才問得到「這兩個入口同時觸發會怎樣」。
- 新增或修改測試斷言與守門檢查者，在 Validation 列各自的突變指令、可暫時碰觸的路徑與還原指令。

## 2. 回報卡

subagent → controller。只寫 controller 下一步決策要用的：

```text
改動檔案：<絕對路徑；越出 scope 的另標>
完成狀態：<逐 phase 或逐條：完成｜部分｜未做＋一句原因>
驗證：<指令> → <關鍵輸出行>；突變：<斷言→突變→紅／綠，或 N/A＋原因>；現況宣稱對應的證據或缺口
未完成：<項目與原因；scope 外發現也列這裡；無則「無」>
分級：已驗證（附證據）｜待 CI｜未驗證（附原因）
長產物：<落檔絕對路徑>
```

缺欄＝未完成，controller 退回補齊。不貼完整指令輸出與全文 diff，落檔附路徑。不宣稱「已驗收」，驗收是 verifier 的事。controller 自做時不必填這張卡，但實作時跑 §1 brief 卡 Validation commands 的指令輸出與突變證據要留著給 verifier brief。

## 3. verifier 判定卡

verifier → controller。前兩行固定：

```text
<CONVERGED｜PROSE-ONLY｜OPEN｜INCONCLUSIVE>：<下一步>
狀態=<同第一行的狀態>; 受驗狀態=<HEAD 完整 SHA；tracked 檔有未提交改動時接 +<指紋 12 碼>；不在 git 工作區寫「非 git」>; 輪次=<同一產物第幾輪>
1. PASS
2. FAIL — <檔案:行號> — <一行理由>
3. UNSURE — <檔案:行號> — <缺什麼證據>
最大風險：<開放題「這份產出最大的風險是什麼？」的回答>
探針目錄：<repo 外絕對路徑>
```

- 第二行是給量測腳本讀的欄位行，位置與寫法固定：卡片從回報的第一個字元開始、不包在 code fence 裡；第二行照上面的鍵名、順序與 `; ` 分隔，不加粗、不加別的字。取值：`狀態` 是四個狀態之一且與第一行開頭相同；`受驗狀態` 是小寫的完整 SHA（照 `git rev-parse HEAD` 的輸出，不縮寫），有改動時接 `+` 與 12 碼小寫指紋，或 `非 git`（開始前與判定前兩次不同時填判定前那次）；`輪次` 是正整數，照 brief 寫的輪次填，brief 沒寫時首輪 brief 填 `1`、delta brief 填 `?`（量測會把這張卡歸成欄位不合法，不猜）。第一行仍是給 controller 讀的，可以照常寫下一步與引述；兩行的狀態不一致時以第二行為準計數。
- 下一步怎麼寫（四個狀態各自的下一步、低風險與高風險兩側的判準、controller 不得自行降級）以 verifier 合約為準，本卡不另抄：Claude 見 `~/.claude/agents/verifier.md` 規則 6 的「第一行」；Codex 見 `<REPO>/global/codex/agents/verifier.toml` 規則 12 與 `<REPO>/global/codex/agents/sol_verifier.toml` 規則 9 的「第一行」。controller 收到後怎麼走見 `<REPO>/docs/dispatch.md` §2『修正與驗收輪次』（Codex：`<REPO>/global/codex/rules/dispatch.md` §6『驗證語意』）。狀態語意見 `<REPO>/global/shared/rules/judgment.md` 7『驗收的停止端』。
- PASS 每條一行（條號＋一句證據或指令關鍵行）；FAIL 與 UNSURE 才展開 `檔案:行號` 與一行理由。完整指令輸出寫進探針目錄，不貼全文。
- 受驗檔案本身是未追蹤檔時，卡片最後加一行 `受驗狀態註記：含未追蹤檔：<路徑>，不在指紋內`。
- 受驗狀態是 verifier 開始前與判定前各取一次、兩次相同的值，取法與兩次不同時判 `INCONCLUSIVE` 的規定在 verifier 合約（Claude 規則 8；Codex `verifier.toml` 規則 13、`sol_verifier.toml` 規則 10）。controller 把它照抄到 issue session result 的 `Verification` 欄（`<REPO>/global/shared/skills/worktree-session/SKILL.md` §2）與 PR 的驗收戳記（`<REPO>/global/shared/skills/create-pr/SKILL.md` 2.6）。

## 4. session 交接卡

session → 未來的 session 或另一個 agent，兩平台同一格式：

```markdown
# Handoff
更新：<時間與時區>   專案：<絕對路徑>

**所在位置**：<branch、HEAD、worktree 絕對路徑、dirty 狀態>
**已完成**：<耐久的完成項，附檔案路徑與驗證分級>
**待檢查**：<還沒驗的宣稱、待 read-back、待 CI>
**下一步**：<依序的下一步動作>
**風險／待確認**：<阻塞、不確定處、等使用者授權的動作>
**為什麼這樣做**：<關鍵決定、被排除的方案、接手者必須保留的限制>
```

- **何時寫**：收尾、要離開、要 compact、要等人、交給另一個 agent、多階段長任務每個 phase 結束（全域邊界 6）。單輪可完成的小任務不必寫。
- **寫到哪**：使用者給路徑優先。Codex 盤點 session 依下方「Codex 盤點」分檔。Claude 的盤點 session 一律寫自己的檔（只有「收尾、沒有人接手」例外），見下面「盤點 session 的卡存哪」。其他情況下，平台裝有 remember plugin 時（Claude：`remember:remember` skill 存在）把寫好的卡交給該 skill 存檔——內容用本節格式取代它自己的三段格式，路徑由它的腳本決定、不要自己猜或解析，下個 session 開頭會自動注入，store 由 plugin 自己備份；SessionStart hook 印的「Write next handoff to: <路徑>」不要拿來直接 Write／Edit：那個檔這個 session 沒讀過，會被工具以 `File has not been read yet` 擋下；照該 skill 把卡用 quoted heredoc 餵給它的 `write-handoff.sh`，腳本自己定路徑、整份覆寫，不用先讀，成功時印 `Wrote handoff to: <路徑>`、exit 0。它回 `REFUSED` 就照下一句處理。沒有 plugin 或被拒時寫專案根 `.agents/HANDOFF.md`；不能寫就把卡回在對話並明說沒寫檔。更新 `.agents/HANDOFF.md` 時保留仍有效的內容，移除已過時的完成項；走 plugin 時是整份取代，上一份已在 session 開頭注入過，把其中仍有效的項目寫進新卡。
- **使用者要開新 session 接手**（「開新 session 繼續」「可以開新的主 session 繼續」「開新 main session 做」；「可以開…」這種句型也是要求，不是在告知可以收尾）：這是要你把新 session 啟動起來，不是要一段 prompt 或交接筆記。存好卡後照 `~/.claude/skills/worktree-session/references/cli.md`「接手 session」（Codex：`<REPO>/global/shared/skills/worktree-session/references/cli.md`）啟動並 read-back 提示已送達，再告訴使用者到哪個分頁繼續。主對話 context 到門檻、還有未做的 phase 時的交接同樣由你啟動，不等使用者開口（Claude 的盤點 session 例外，見下一條）。使用者明說「給我 prompt」，或該節的啟動方式在這台機器不可用時，才改給可直接貼的指令，並明說沒有啟動。使用者要另開 session 做旁支調查或別的事（「開新 session 幫我查 X」，不是接手同一件工作）時不寫交接卡，照同一節的「旁支 session」寫 brief 再啟動。兩種都要開成使用者看得到的互動 session，不用 `claude -p`、`claude --bg` 或背景執行代替，除非使用者明說要 headless 或背景執行。
- **盤點 session 到門檻**（Claude；理由見 `<REPO>/docs/dispatch.md` §6「盤點 session 到 300K」）：卡是寫給 compact 後的自己，不啟動新 session。先更新票佇列檔（專案有的話），再照本節寫卡，存到自己的檔（下一條），「風險／待確認」另把還有效的使用者授權逐字引用（「使用者原話：」開頭，註明對象），已執行或已撤回的不列。「更新」用 `date` 取、寫到分鐘（compact 後靠它認出舊卡）。寫完照常繼續，到 compact 前狀態或授權有變就更新卡。compact 後先重讀這張卡與佇列檔再做別的事；使用者的授權只認兩處的逐字原話與對象：這張卡，以及注入的那段列出的「寫卡之後使用者說的話」（hook 從紀錄檔抄的，後說的蓋過先說的，照那段寫的條件排除轉述與讀不全的），都沒有就重新問，動手前先查那個動作是不是已經做過；卡比這一輪的提醒還早、或這一輪沒到門檻就 compact（注入的那段會寫是哪一種），就是舊卡，只當線索、授權不算數；注入的那段說沒有卡時，看佇列檔與 compact 摘要，不拿別的 session 的卡代替。
- **Codex 盤點**：盤點 session 每次存卡都寫到 `<主 checkout 絕對路徑>/.worktrees/handoff/codex/<session_id>.md`，非 Git 專案用專案根。`<session_id>` 取當前 hook payload／`CODEX_THREAD_ID` 的完整值，不從對話標題猜；卡仍照本節固定欄位，`**所在位置**` 一行必須以 `**所在位置**：inventory session_id=<同一值>；` 開頭，只有盤點主對話可加 inventory 標記。先核對 `.worktrees/handoff/codex` 不是連結、檔案是自己的 regular file，不覆寫其他 session 的卡。換手提示帶原卡絕對路徑，接手者下次用自己的 `session_id` 存卡。compact hook 只認這個精確路徑與 marker；缺卡、錯卡、symlink 或權限異常就靜默 fallback。卡片只作線索，舊授權不延續；門檻與換手仍照 Codex dispatch.md，hook 是選配且不改門檻。
- **盤點 session 的卡存哪**（Claude；名稱是 `main-<縮寫>-<MMDD>-<n>`，尾端可帶接手編號）：不論為什麼寫（到門檻、換手、使用者要離開或要 compact、等人、phase 結束），卡都用 Write 存到 `<主 checkout 絕對路徑>/.worktrees/handoff/<本 session 名稱>.md`（專案不是 git repo 時用專案根），不交給 remember plugin，唯一的例外是下面的「收尾、沒有人接手」。compact 後的注入只看這個檔在不在，寫到別處會被當成沒有卡。同專案的 session 共用 plugin 的存檔位置，後寫的會蓋掉先寫的；這裡一個 session 一個檔，只寫自己名稱的那個。到門檻的提醒與 compact 後的注入都會寫出完整路徑。這個檔只在本機，不備份，也不會注入新 session，所以換手時接手提示一定要帶它的絕對路徑。
  - **收尾、沒有人接手**：照上面「寫到哪」存（下個 session 開場才會注入），存好後刪掉自己那個檔。
  - **其他留下的卡**（換手後的舊卡、沒收尾就關掉分頁的）：盤點 session 收尾時列出 `.worktrees/handoff/` 裡已確認屬於 Claude 且名稱已不在 `~/.claude/sessions/*.json` 的檔，問使用者一次，同意才刪；不是自己建立的檔，不自己刪（全域邊界 3）。
- **盤點 session 的卡與票佇列檔**（專案有佇列檔時；格式與位置見 `<REPO>/global/shared/skills/worktree-session/references/queue.md`）：票的狀態只寫在佇列檔，卡上不寫。哪些票可做、哪張被擋在哪、等誰、等使用者回什麼、接下來做哪張，都不進「下一步」與「風險／待確認」；寫卡前先把這些更新進佇列檔，「下一步」留一行佇列檔的絕對路徑。屬於某一張票的待答題寫成那張票的 `waiting-me`，不照 §5 的五行格式抄進卡：題目的細節已經在票的留言、PR 或還開著的 issue session 分頁時，第四欄寫一句並指過去；細節只在這個 session 的對話裡時（例如起 session 前先問使用者的決定），把要決定什麼、選項與建議在第四欄寫完，不指向這個 session，它交接後就不在了。卡上留這個 session 自己的事：所在位置、這個 session 的完成項與待檢查、監看指令與還沒清掉的 worktree、做到一半的動作、不屬於任何一張票的待答題與等授權的動作、「為什麼這樣做」。沒有佇列檔的專案，以及 issue session 的卡（它不寫佇列檔，自己那張票被擋在哪照舊寫在卡與交付檔），照原本的欄位寫。
- **卡上不寫的**：使用者的偏好與糾正、工作結束後還要用到的基線與複查日期、環境 gotcha、規則各有去處，見 `<REPO>/docs/design/memory-layers.md`「分工：什麼寫到哪」。
- **內容**：只寫耐久狀態，不重述對話；事實與猜測分開；完成項附驗證分級，沒驗就寫未驗證；不寫 secrets、token、憑證與原始 log，必要時只引關鍵一行；短到一分鐘內掃得完。
- **compact 保留指示**就是這張卡的精簡版：目標、授權、未完成項目、在途 subagent（名稱、任務、worktree／分支）、產物證據位置；規則見 `<REPO>/docs/dispatch.md` §6『主對話 context 管理』。

## 5. 決策題分流

寫給使用者看的回報（issue session、盤點 session 與主 session 回合結束的回覆、§4 交接卡的「風險／待確認」、issue session 交付檔 `result.json` 的 `Open questions`、`Pending authorization`／`Blocker`）裡，每個待決選擇先分成「直接做」或「要問」，再照下面的版面寫。§2 回報卡是給 controller 的，不適用本節。已在本 session 授權的動作照授權執行，不算待決選擇。符合 `<REPO>/global/shared/skills/worktree-session/SKILL.md` §3「直接清」的 worktree 與 branch 清理照該節清、不問，不符合的照下面分流。

建議的選項是維持現狀或不動作（不加、不改、不開），而且下列三點都成立的，不算待決：建議與「不回答時」相同；另一個選項是 brief 與驗收條件沒要求的新增或改動（`<REPO>/global/shared/rules/judgment.md` 15 本就不做）；不動作不落高風險側（下面第 5 條）。這類選擇列進「已照建議做，可改」，改回＝做那個動作。建議是去做某個動作的（push、開 PR、留言）、範圍外的既有問題（下面第 2 條），以及動到既有行為、契約或驗收條件的選擇（要不要相容舊設定 key、公開函式的回傳型別要不要改），不在此列，照下面分流。

**直接做**：下列五條同時成立。任一條不成立，或判不出某條成不成立，就是「要問」：

1. **可逆**：改回只動 agent 自己這次產出的檔或 commit（改名、搬檔、換實作、revert），不碰別人建立的檔、遠端、使用者資料或已發佈的東西。
2. **在 brief 範圍內**：落在 brief 的目標與 Scope，不改變票的行為、契約或驗收條件，也不是範圍外的既有問題。
3. **有明確建議**：能指出一個選項，並寫出可查的依據（repo 慣例、brief 或驗收條件、實跑得出的差異）；依據只剩偏好（文案語氣、提案方向）不算。
4. **不屬於需要當次授權的動作**：全域入口邊界 3 列的動作，以及 Claude：`<REPO>/docs/dispatch.md` §5「何時問使用者」第一條、Codex：`<REPO>/global/codex/rules/dispatch.md` §1「派工判斷」的「CI／release 設定」段列的改 CI／release 設定。清單以那兩處為準，本節不另抄；brief 的授權段也不因本節變寬。
5. **不落高風險側**：`<REPO>/global/shared/rules/judgment.md` 2「不可逆副作用的定義」的高風險側。

直接做的選擇照建議做完，列進回報的「已照建議做，可改」，每項一行：`- <做了什麼>；改回：<怎麼改回>`。

**要問**的選擇不動手，繼續做不被它擋住的部分。每題固定五行：

```text
Q<n>. <要決定什麼，一句>
背景：<一行；不假設讀者記得前文，用到的檔名、題號、名詞在這行講清楚>
選項：A <…>｜B <…>
建議：<選項＋一句理由>
不回答時：<agent 會怎麼做：繼續哪些、哪部分停著、哪個動作不做>
```

題號在同一個 session 內固定：發過的號碼不重用、不重排；答完或作廢的題標「已決」或「作廢」，新題接下一號。需要授權的動作（merge、留言、刪除、push 共享分支，以及 brief 授權段沒列的 push feature branch、開 PR）也是一題，建議與不回答時照寫；授權段有預設授權句或原話列了的 push feature branch、開 PR 照做，不出題（`<REPO>/global/shared/skills/worktree-session/SKILL.md` §2 的 brief「授權」）；例外：PR 的 merge 題目照寫在回覆，`result.json` 不列（`<REPO>/global/shared/skills/worktree-session/SKILL.md` §2 的 `done`）。

**版面**：回合結束的回覆依序是其餘內容（完成狀態、證據、分級）、「已照建議做，可改」（沒有寫「無」）、「等你決定」（所有待答題；沒有寫「無」），待答題放在回覆最後。§4 交接卡的「風險／待確認」寫待答題、照同一格式與題號。`result.json` 裡每個待答題都要出現（PR 的 merge 除外，見上）：題號＋一句摘要寫進 `Open questions`（例：`"Open questions": "Q1 在 issue 留言回報結果（授權）；Q3 是否順手修 parse_date 的時區問題"`），完整題目留在回覆裡；有要授權的題時 `Pending authorization` 填「有」，有其餘待答題時 `Blocker` 填「有」（不擋後續也填，這兩欄是自動清 worktree 的守門），沒有就填「無」。這兩欄只收「無」「有」，題號與說明寫進去會被 `<REPO>/scripts/worktree-clean-check.py` 當成格式不對擋下（寫完跑 `<REPO>/scripts/result-check.py` 當場看得到，整份格式加 `--template` 看）；已答的題與答案寫進 `Notes`。

**正反例**：

| 選擇 | 分流 | 依據 |
|---|---|---|
| 新 helper 的檔名與擺放，照 repo 既有的 `utils/` 慣例 | 直接做 | 五條都成立；改回＝`git mv` |
| 兩個外部行為相同、測試都過的實作擇一（`functools.lru_cache` 或手寫 dict 快取） | 直接做 | 改回＝換實作、重跑同一組測試 |
| Scope 內補必要的實作檔、測試檔或 dependency | 直接做 | 不擴大功能、契約、權限或外部影響 |
| 刪掉自己這次建立、還沒 commit 的暫存檔 | 直接做 | 自己建立的；邊界 3 管的是非自己建立的檔 |
| 建議不加 brief 沒要求的 `--verbose` 選項，不回答時也不加 | 不算待決，列進「已照建議做」 | 改回＝加上；建議與不回答時相同、另一選項是 brief 沒要求的新增、不動到既有行為 |
| 順手修範圍外的既有 bug（相鄰函式的 off-by-one） | 要問 | 第 2 條；`judgment.md` 15 不順手改 |
| 會改變票的行為或驗收條件（要不要相容舊設定 key、公開函式的回傳型別要不要改） | 要問 | 第 2 條 |
| 刪除非自己建立的檔、在 issue／PR 留言、push 共享分支、merge | 要問 | 第 4 條；brief 授權段列了的照授權做 |
| brief 授權段的預設授權句（或原話）列了的 push feature branch、開 PR | 照授權做，不出題 | 已授權的動作不算待決選擇；使用者對該票拿掉、預設句沒列的那項照上一列問 |
| 改 CI／release 設定 | 要問 | 第 4 條 |
| migration 刪除既有使用者資料欄位 | 要問 | 第 1、5 條 |
| 文案語氣、提案方向，說不出可查的依據 | 要問 | 第 3 條 |

## 6. 暫存驗證副本

- **建立前**先分清用途。跨 session 的實作依 `worktree-session` §1「開工預設在 worktree」放在專案內的 worktree。一次性建置、測試或反向驗證可用獨立的暫存 clone。每份副本用新的專用目錄，建立時記下絕對路徑、來源 repo、基準版本與用途，衍生副本也逐筆記錄。
- **登記位置**：有自己 worktree 的 session 登記在交付檔 `.worktrees/result.json` 的 `Scratch copies` 欄（`<REPO>/global/shared/skills/worktree-session/SKILL.md` §2「issue session result」；整份格式跑 `python3 <REPO>/scripts/result-check.py --template` 看），一行一個絕對路徑，沒有寫「無」；自己派的 verifier 判定卡寫的 `探針目錄` 也列進去。交付檔不必一開始就寫，但寫的時候要列齊，缺這欄格式檢查與清理檢查都會擋。寫進去等於說「這份可以丟」，要留的東西先搬出去。沒有自己 worktree 的 session（盤點、主 session、旁支）沒有交付檔，把路徑寫在回報或交接卡。
- **驗證結束時**先把需要交付或重跑的 log、diff、測試結果與其他指定產物存到清理範圍外，確認能讀取。測試失敗或取消也要盤點。需要接續的工作先在獲准的專案 worktree 確認可接手；若任務禁止寫入專案，保留必要資料並交接。
- **只清自己這次建立且用完的副本**。逐筆核對原路徑與來源，確認沒有路徑替換、symlink、掛載點、關聯 worktree、其他使用者或執行中的工作，且沒有未交付的修改、獨有提交或仍被引用的證據。符合才連同副本內的建置產物清除，並回查路徑已消失。不得整批清除暫存根目錄、共用快取或其他 session 的資料。專案 worktree 另依 `worktree-session` §3 處理。
- **自己沒清到的**：宣告在交付檔的，由盤點 session 清 worktree 時用 `<REPO>/scripts/scratch-clean.py` 檢查路徑後刪除（`<REPO>/global/shared/skills/worktree-session/SKILL.md` §3「暫存副本」），這是「只清自己建立的」唯一的例外；它保留的不另外刪。
- **收尾或交接前**再核對清單。歸屬不明、需保留、無權清理或清除失敗時，保留該項，在既有回報或交接欄位寫明路徑、原因與後續處理。接手者沿用原授權邊界，不把前一個 session 的副本當成自己建立的檔案；接手同一個 worktree 時，交付檔裡前一個 session 登記的路徑照留。
