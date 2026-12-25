# 量 jsonl 的已知陷阱

每條格式：**現象 → 影響 → 本工具怎麼處理**。標「人工」的表示工具不處理，解讀報表時要自己留意。Claude Code 的 jsonl 沒有官方穩定性承諾，下列觀察綁定寫這份文件時的版本；新版本改格式時，先對照 `schema.md` 與 `scripts/extract.py` 的 record 解析。

## A. 用量數字

1. **一個 request 會寫成多行、同 message id 可能對到多個 requestId**
   現象：一則 assistant message 的每個 content block（text、每個 tool_use）各寫一行，每行都重複同一份 `usage`；舊 session 還看過同一個 `message.id` 帶不同 `requestId`（重送）。在寫這份文件時的一週樣本裡，約 77% 的 request 有兩行以上，同 id 多 requestId 的為 0 筆。
   影響：直接加總 usage 會把用量重複計入約一倍。另外各行的 usage 不一定相同：實測抽到的差異都出在含 advisor 呼叫的 request（有多個 executor iteration），較早的行只帶前面的 iteration，最後一行（output 最大）才是合計；取第一行會低估這類 request。
   處理：去重鍵是 `(message.id, requestId)`，全域（跨檔）唯一。同鍵多筆時 `output_tokens` 取最大值，其餘 usage 欄位取 output 最大那筆。重送（同 id 不同 requestId）會被當成兩個 request，因為它們確實各自打過 API。

2. **`output_tokens` 只記到串流開頭**
   現象：jsonl 記的是串流開始時的 usage，部分模型的 output 遠低於實際（作者機器的校準：Opus 5.5 約少記三分之二，Sonnet 5.5 約少一個數量級；Sonnet 的可見文字字元中位數有時為 0，連用字元數反推都補不到）。這是本機觀察，不是官方數字。
   影響：只看 `out_raw` 會低估成本，output 單價高的 model 尤其明顯。
   處理：預設只報原始值（`cost_raw`）。`--output-correction` 依 `pricing.json` 的 `output_correction` 規則另算 `out_est`／`cost_est`，是**啟發式**，兩個數字永遠並列報告，不覆蓋原始值。規則要重新校準時改 pricing.json，不改程式。

3. **`cache_creation` 的 1h／5m 細分可能缺**
   現象：有的記錄只有 `cache_creation_input_tokens` 總額，沒有 `cache_creation` 子物件。
   影響：1h 與 5m 的寫入單價差（2× vs 1.25× input）會讓成本不確定。
   處理：缺細分時整筆當 1h（成本上界），該 req 標 `cw_ttl_known: false`，extract 摘要會印出這類 req 的數量。
   出處：這個 fallback 沿用本 skill 之前多輪手寫量測腳本的計價做法（cw1h 缺值時整筆 cw 當 1h，取上界）。
   現況：本機一份樣本中（2026-10-05 起的資料，47,239 筆 request），`cw_ttl_known=false` 為 0 筆，細分小於總額的有 137 筆（0.29%）；這是單一機器、單一期間的觀察，不是通則。

4. **細分合計可能小於總額**
   現象：有 `cache_creation` 細分，但 `ephemeral_1h + ephemeral_5m` 小於 `cache_creation_input_tokens`（在一週樣本裡約 0.3% 的 request，差額原因不明）。
   影響：照細分計價時，差額那部分沒有被計價，成本略低估。
   處理：照細分計價（`cw` 仍存 API 給的總額），extract 摘要印出這類 req 的數量。要保守估計時可自行把差額當 1h。

5. **`<synthetic>` 佔位記錄**
   現象：少數 assistant 記錄的 model 是 `<synthetic>`，usage 全 0、沒有 requestId（harness 產生的訊息，不是 API request）。
   影響：算進 req 會多出沒有價格的 model、拉高 `unpriced`。
   處理：model 以 `<` 開頭的記錄不算 request。

6. **advisor 用量不在 req 的 token 欄位裡，而且是下限**
   現象：`advisor_tool` attachment 與每筆 assistant 的 `advisorModel` 欄位都含模型字串，但它們不是 request；advisor（如 Fable）的用量只出現在 `usage.iterations[]` 裡 `type: "advisor_message"` 的項目，且 subagent 檔裡多數沒有記。
   影響：若把含模型字串的行當 request 數，會算出不存在的 request；advisor 的花費不會出現在 `reqs`，總額偏低（在一週樣本裡，有 `advisor_message` 的記錄其頂層 usage 逐筆等於 `type:"message"` 各 iteration 的加總，確認不含 advisor）。
   處理：model 只看 `type:"assistant"` 的 `message.model`。本工具**不展開** `iterations`，所以 `reqs` 的成本不含 advisor；需要時另外讀 `usage.iterations[]`（人工），並把結果視為下限。

7. **1M context 倍增**
   現象：同一個 session 內 context 突然翻倍（改用 1M context 視窗的情形）。這條來自先前的人工分析註記，本工具沒有獨立驗證。
   影響：`context` 類統計（分桶、中位數）會在轉換點出現階梯，成為雜訊來源。
   處理：人工；看到階梯時回頭檢查該 session 的 model 與 request 序列。

8. **字元換算 token 的係數是估的**
   現象：舊分析用過「字元 ÷ 3.5」或「0.9～1 token／字元」等係數，不同語言差很多。
   影響：任何由字元數反推 token 的數字（`tool_result_chars`、`final_chars`、`prompt_chars` 換算 context 負擔）只能當上界或量級。
   處理：本工具只存字元數，不內建換算；報告引用換算結果時要註明係數。

## B. 角色與事件歸屬

9. **subagent 的 tool_use 不在主 jsonl**
   現象：主對話檔裡的記錄 `isSidechain` 是 false（或沒有這個欄位）；subagent 的對話在 `<sid>/subagents/agent-*.jsonl`（記錄的 `isSidechain` 為 true）。
   影響：只掃主對話檔會漏掉 subagent 的 request 與工具呼叫。
   處理：同時掃兩種檔；req 的 `agent` 欄位指出歸屬，`role` 是主對話 `main` 或 `agents[agent].type`。

10. **`.meta.json` 的 `agentType` 會被改寫**
    現象：agent 定義被刪除之後，仍在跑或之後續用的 subagent，meta 會被記成 `general-purpose`。
    影響：用 meta 分角色會把已刪除角色的成本算進 `general-purpose`。
    處理：角色以主對話 `Agent` tool_use 的 `subagent_type` 覆寫（經 meta 的 `toolUseId` 或 `agent_id` 連結），保留 `meta_type`，不同時 `retyped: true`。

11. **不是人類輸入的 user 記錄**
    現象：`type:"user"` 的記錄裡，有 `<agent-message>`／「Another Claude session sent a message」（其他 session 的訊息，以及 harness 轉交的 `[Subagent hand-back]`）、`<command-*>`／`<local-command*>`、續接摘要（記錄帶 `isCompactSummary: true`，文字通常以 "This session is being continued…" 開頭，但前面可能先有 `<artifact-content-authored-by-others/>` 標籤）、`<task-notification>`、`isMeta` 記錄，另有只剩 `<system-reminder>` 的文字。
    影響：把它們算成人類輸入會高估人工介入次數。
    處理：`humans[].kind` 分類（續接摘要看 `isCompactSummary` 欄位，其餘以文字前綴判斷，屬啟發式），只有 `human` 與 `ask_answer` 是真人。剝除 `<system-reminder>` 後為空的記錄直接不輸出。

12. **`AskUserQuestion`／`ExitPlanMode` 的回答是真人回覆**
    現象：這兩個工具的 tool_result 其實是使用者的回答，不是工具輸出。另外，背景 Bash 執行期間使用者插話，會在時間軸上被看成「等待結果」。
    影響：漏算這類回覆會低估人工介入；做 lead time 類分析時，插話會被誤判成等待。
    處理：extract 把前者記為 `ask_answer`。後者本工具不處理（人工）。

13. **`task-notification` 的重複與數字**
    現象：同一則通知會同時出現在 `queue-operation`、`attachment`（`queued_command`）與 `user` 記錄；有些通知沒有 `<tool-use-id>`，只有 `<task-id>`（＝agent id）；被續用的 agent 會收到多筆通知，且 `<usage>` 的數字不一定是累計值（有些通知的 `tool_uses` 小於 agent 檔實際的工具數）；`killed` 之類的通知沒有 `<usage>`。
    影響：不去重會多算；用通知的數字當 agent 總用量可能偏低。
    處理：依內容去重、取最早時間；先用 tool-use-id、再用 task-id 對呼叫；`agent_call.notification` 取最後一筆（無 `<usage>` 時三個數字為 null），並附 `notification_count`。agent 的總用量以 `agents[].requests`、`tools` 與 req 的 token 為準，通知數字只當參考。

## C. 解析與覆蓋範圍

14. **不裸 grep**
    現象：規則全文會出現在每個 jsonl 的 `<system-reminder>` 裡（以及工具輸出裡）。
    影響：任何「某字串出現幾次」的 grep 都會被污染。
    處理：只認 JSON 結構；文字要比對時先剝除 `<system-reminder>…</system-reminder>`；角色與工具判定只用 `type:"assistant"` 的 `message.content[]` 中 `tool_use` 的 `name`／`input`。

15. **`tool-results/*.txt` 不是事件**
    現象：`<sid>/tool-results/` 放的是工具輸出快取。
    影響：把它當事件讀會混入不屬於任何 request 的內容。
    處理：不讀；掃描只匹配 `<slug>/*.jsonl` 與 `<slug>/*/subagents/agent-*.jsonl`。順帶：`subagents/` 底下更深的子目錄（例如 workflow 產生的）與其中的檔也不掃，那類 agent 的用量不在報表內（人工）。

16. **時間戳是 UTC，本地日曆日要轉時區**
    現象：jsonl 的 `timestamp` 是 UTC。
    影響：以 UTC 日期分「每日」會與你的本地日曆日錯位。
    處理：extract 存 UTC；`--since`／`--until` 不帶 offset 時依 `--tz`（預設系統本地時區）解讀；報表層轉顯示時區再分日。

17. **窗口邊界與在途 subagent**
    現象：事件依時間戳過濾，窗口終點附近還在跑的 subagent 只有一半落在窗口內；舊 session 也可能被續寫，所以檔案預篩只看 mtime 是否早於 `--since`。
    影響：切在 subagent 執行中間，會把它的成本拆成兩半或漏掉通知／結果。
    處理：窗口以事件時間為界；選窗口終點時避開在途 subagent，或接受邊界誤差並註明。

18. **本機資料不等於全部用量**
    現象：本機只保留設定的天數內的 jsonl（設定項 `cleanupPeriodDays`；實際保留期以自己機器為準，可用 `ls -t` 看最舊檔案的日期）。其他裝置、claude.ai 與手機上的 session 不在本機。
    影響：本機總額不是帳單，也換算不出訂閱額度的百分比；窗口早於保留期的部分根本沒有資料。
    處理：人工；報告開頭註明資料範圍。

## D. 量測解讀

19. **共用工作樹時牆鐘與 token 會互相污染**
    現象：唯讀 verifier／Explore 與寫入者共用同一個 working tree 時，工作區在量測期間被改動。
    影響：同時間跑測試或 build 取得的耗時與 token 數會被交錯污染，單看一個 agent 的牆鐘會失真。
    處理：人工；比較牆鐘（`agents` 的 `wall_min_*`）時，注意同時間有哪些 agent 在跑。
    出處：`<REPO>/docs/dispatch.md` §1『驗證不自驗』（唯讀角色也受影響）。

20. **啟發式分類要標示**
    現象：`bash_writes_heuristic`、`out_est`、`humans[].kind` 都是依文字樣式猜的。verifier 判定與首輪不在此列：改讀判定卡第二行的欄位行（`card_line`），欄位缺或不合法歸 `(invalid-fields)`，不從內文猜；代價是欄位行上線前的回報全歸這一類，跨上線日比較判定分布時只能看上線後的窗口。
    影響：會有誤判與漏判；regex 誤判在舊分析中常需要人工改判。
    處理：這類欄位名帶 `_heuristic` 或在 `schema.md` 標明啟發式；回報時要註明，重要結論回頭抽樣核對原文。

21. **「機械結案後又派 delta」分不清同一產物與下一個改動**
    現象：verifier 說可機械結案之後，同 session 下一次 delta 可能是重驗同一批 finding，也可能是 session 接著做的下一個改動（新的使用者要求或決定）；description 太短，兩者常沒有共同字詞。verifier 也會寫「不是機械結案」或「如果只改 X，可以機械結案」。
    影響：只看「final_head 含機械結案」加「下一次 description 含 delta」會多算。2026-11-18～11-26 的窗口用這個舊判法算出 10 筆，逐筆讀過真正屬於重驗的約 4 筆。
    處理：`weekly` 的 `mech_close_then_delta` 只算下面兩件事都成立的：前一次 final_head 有一處直接說可機械結案，且下一次 delta 的 brief 回指上一輪的判定。「直接說」排除兩種：「機械結案」前 6 字內有「不／非／無法」，且中間沒有「，、（」（「不是機械結案」「不可以機械結案」）；所在句子（以。；;與換行切）含「如果／若／的話」（「若干」不算）。「回指」是 brief 前 600 字裡，「上一輪／上輪／上次／上一次／前一輪／前輪／前次／前一次／第 N 輪」（N 可以是阿拉伯或中文數字）之後、同一句 60 字內出現 OPEN／FAIL／INCONCLUSIVE／PROSE-ONLY（不分大小寫）。同一窗口用新判法算出 4 筆，其中仍有 1 筆誤判、1 筆漏判：brief 寫「上一輪 OPEN 已修正，本輪不重驗那些」卻驗新的使用者決定，會被算進去；brief 只寫「第 2 輪」、沒提上一輪判定的重驗，會漏掉。其他已知的限制：否定詞離「機械結案」超過 6 字或隔著逗號時看不到否定；前 6 字內的「不」不一定在否定機械結案（「不涉及權限可機械結案」會被當成否定）；「上一輪受驗 X。結論 OPEN」這種跨句寫法抓不到；`docs/dispatch.md` §2 允許修正落高風險側時再派 delta，這類也會算進來。這個數字完全依賴 controller 寫 brief 的習慣，數字有變化時要抽樣核對原文。

## E. 漏網指標（`escapes`）

22. **共用檔不等於修同一個缺陷**
    現象：後續 fix PR 改到原 PR 的檔，常常是在修同一批檔裡別的缺陷（較早的票、別的 PR 留下的問題）。一份本機樣本（2026-11-21，一個 11 天窗口、337 個原 PR）只用「14 天內、共用檔、fix／revert」三個條件時命中 193 個原 PR（57%）；再排除被同 repo ≥10% PR 碰過的熱門檔，仍命中 67 個，從中平均抽 10 筆讀後續 PR 描述，0 筆在修原 PR 的缺陷，描述都寫著修的是別的來源。
    影響：只靠共用檔量到的是那個 repo 的修改頻率，不是漏網率。
    處理：計入比率的配對另外要求後續 PR 的標題或描述引用原 PR（`#N`、`owner/repo#N`、PR 網址）。只共用檔、沒引用的配對只報筆數（`overlap_only_pairs`）。引用也可能只是順帶提到（「與 #69～#71 相同」）；同一份樣本加上引用後命中 7 筆，人工判 4 筆是、3 筆不是（2 筆順帶提到、1 筆是原 PR 之前就有的缺陷）。命中清單一律人工判。

23. **後續 PR 沒寫引用就漏算**
    現象：引用原 PR 是 PR 作者的寫作習慣，不是 GitHub 的資料結構；GitHub 的 Revert 按鈕會在描述寫 `Reverts owner/repo#N`，手寫的修正不一定會寫。
    影響：比率是下限；不寫引用的 repo 或作者看起來漏網少。
    處理：人工；跨 repo 或跨作者比較前，先看 `overlap_only_pairs` 的量級。

24. **右截斷：窗口尾端的原 PR 觀察期不滿**
    現象：merge 後還沒滿 N 天的原 PR，後續修正可能還沒發生。
    影響：把它們算進分母會讓比率偏低。
    處理：依 `--as-of`（PR 清單的抓取時間）把這類原 PR 標 `censored`；`mature_*` 欄只算已滿 N 天的原 PR。比較時用 `mature_with_fix_share`，或把窗口終點設在抓取時間的 N 天前。

25. **判不出性質的 PR**
    現象：性質依序看 GitHub 的 `Revert "` 標題、標題的 conventional type（先去掉開頭的 `[票號]`；只認 feat、fix、chore 這類已知 type，`iOS: 修正閃退` 這種領域前綴不算）、分支名的類型前綴（`fix/`、`revert/` 前面可多一段使用者名；GitHub Revert 按鈕建的 `revert-N-` 不帶前綴）、標題的修正／撤回字眼（修正、修復、更正、撤回、退回、還原、fix、revert 等）；`Merge`、`Release` 開頭的標題判 other。都沒有的是 unknown，例如分支只有使用者名、標題沒有字眼的中文 PR。
    影響：unknown 不算 fix，真正的修正會漏算；字眼也可能誤判：「修補 vite 安全漏洞」的依賴升級若分支沒有類型前綴會判成 fix；「新增還原購買按鈕」的「還原」是恢復不是撤回，也會判成 revert。
    處理：共用檔又引用原 PR 的 unknown 配對另列 `unknown_nature` 表、筆數在 `unknown_nature_pairs`，不計入比率，要算進來就人工改判。字眼清單在 `report.py` 的 `FIX_WORD_RE`／`REVERT_WORD_RE`，加語言時改那裡。

26. **驗收涵蓋只從 `pr-link` 推**
    現象：`sessions[].prs` 記的是 session 裡出現過的 PR 連結；盤點 session 常一次連到多個 PR，驗收也可能派在沒有 `pr-link` 的 session。
    影響：多 PR 的 session 裡的 verifier／review 呼叫分不出是驗哪一個 PR；沒連到的 session 的驗收看不到。
    處理：只有「只連這一個 PR」的 session 在 merge 前的呼叫才算涵蓋；只有多 PR session 有呼叫時寫 `unknown`；沒有 session 連到也是 `unknown`；所有連到它的 session 在 merge 前都沒有 verifier／review 呼叫才寫 `none`（所以 `none` 仍可能漏看別的 session 派的驗收）。review 用 `weekly` 同一個 regex（啟發式）；內建 `code-review` 的 fork 子 agent 一律算 code-review，不管它被併進哪個父呼叫，主對話直接打 `/code-review` 的也算。extract 的 `--since` 晚於 PR 開工時，merge 前的派工不在資料裡，會被看成 `none`，所以 extract 的起點要比窗口早。

## F. 監看叫醒（`weekly` 的 `wakes` 表）

27. **叫醒判定靠通知文字與指令字串**
    現象：Monitor 的事件與到期只能從通知的 `<summary>`／`<event>` 文字（`Monitor event`、`Monitor expired`）認；背景監看結束的通知只帶 task id，要回頭找啟動它的 `Bash`／`Monitor` 呼叫（input 含 `issue-status.py` 與 `--watch`）與那次 tool_result 裡的 `ID: xxx`。
    影響：Claude Code 改通知措辭或背景工作的回覆格式時，叫醒數會突然掉到 0，報表看起來跟「這期真的沒有叫醒」一樣；監看腳本改名、或用別的指令監看時認不出來；啟動呼叫在另一個 session 檔（fork／resume 前的舊檔）裡的背景監看，結束時認不出。成本算到下一筆不含 tool_result 的 user 記錄為止，叫醒回合裡使用者沒插話、模型接著做別的事時，那些 request 也算進叫醒。同一則通知在 fork 出的兩個 session 檔裡會各算一次叫醒（request 本身仍全域去重）。
    處理：`--exclude-project scratchpad` 排除測試夾具的 session（2026-12-04～12-10 的窗口裡有 4 個 `#121` 夾具 session 各叫醒 1 次）。叫醒數掉到 0、或跟上次差很多時，先抽一個叫醒回合讀原文確認格式沒變。2026-12-10 用一次性腳本量到的 D／E1／E2 三個窗口（1,092／137／130 輪、134.0／74.5／57.7 美元），本工具在同一份 jsonl 上重算一致；`--since` 設在窗口中間（2026-12-05 12:00）時也與該腳本一致（109 輪）。

## G. 人工訊息（`human`）

28. **決策項目的題目類別靠前文與關鍵字猜**
    現象：使用者的回覆只寫「1 好」「q2 ok」，看不出那一題是授權、範圍外還是一般決策；題目在 agent 前面的文字裡，格式從 handoff §5 的五行題到自由格式的編號清單都有，背景說明也常順帶提到 merge、release、授權。
    影響：題號對錯、關鍵字誤中或漏中，`auth`／`out_of_scope`／`rest` 的分界就會偏，`rest_per_merge` 跟著偏。
    處理：只用題目第一句比對授權字眼，整題只認「（授權）」標籤、`!` 指令行、美元金額三種強訊號；範圍外字眼看整題。上線時抽兩批樣本人工逐項分類核對（2026-12-11）。第一批重建 #93 抽樣留言的那 20 則回覆：窗口 2026-11-30 23:09～12-10 22:50（+08:00），總項數 756、接受 468 與留言相同；照 `--samples 20` 的取法從 468 項按時間平均取 20 項、回到它們所屬的 20 則回覆，共 49 個被接受的項目（留言寫 48，差 1 項的原因沒查）。留言只有各類總數、沒有逐項標記，所以逐項重新人工分類再比。規則是對著這批調的，人工與工具一致 45/49。不一致的 4 項：1 項範圍外被判成授權（題目第一句寫「先後 merge」），2 項是清單最後才問「要起哪幾個 session」、前面各項本身沒有範圍外字眼，1 項題目是「要不要留言並關閉 PR」但建議是不動。只看「扣掉／不扣掉」這個二分則是 46/49。第二批是規則調完後才抽、沒參與調整的樣本：2026-11-10 08:00～11-30 23:09（+08:00）被接受的項目平均取 15 項、回到 15 則回覆，共 40 項，其中 3 項的題目在更早的回合、無從判定，其餘 31/37 一致，二分也是 31/37。工具把 2 項不該扣的扣掉（題目第一句是「授權清 worktree」、第一句順帶寫到「merge 後」），漏扣 4 項（「開在 ClickUp…一張母票加四張子票」這種開與票隔太遠的開票、「發 0.5.0」這類發版、「回覆某人」這類留言、範圍外的後續清單）。漏扣多於誤扣，所以 `rest` 偏高、`rest_per_merge` 偏保守。兩批都抽自 2026-12-11 上午的 extract 輸出；舊 session 檔之後還會被刪（第 29 條），日後重抽同一窗口會抽到別的回覆。數字有明顯變化時，照 `SKILL.md`「人工訊息」的抽樣核對做法讀 `topic:*` 樣本。

29. **舊期間的 jsonl 會被刪掉**
    現象：`cleanupPeriodDays`（預設 30 天）會刪掉舊 session 檔。2026-12-10 量的 P0（11-10～11-30 23:09，+08:00）是 989 項／349 個 merge 放行（2.83）；12-11 上午重跑只剩 934 項／324 個（2.88），舊版 `report.py` 在同一份資料上也算出 934／324；同日稍晚再跑剩 918 項／322 個。P0 起點附近開的 session 陸續過了保留期。
    影響：隔幾天重算同一個舊窗口，分子分母都會變小，前後期比較的基線跟著變。
    處理：人工；比較新口徑時，基線與本期用同一份資料重算，報告寫出重算日與跟原報告的差異。

30. **啟動提示、續接摘要與每個 merge 的分母**
    現象：2026-12-15 起 issue session 的啟動提示從整份 brief 改成一行「請讀 <brief 絕對路徑> 並照做」，接手 session 的提示也只有交接卡路徑加下一步，都不到 400 字，舊判法把它們算成人工訊息。前面帶 `<artifact-content-authored-by-others/>` 的續接摘要沒被前綴認出，連同摘要裡的編號清單被當成人工訊息與決策回覆。條件式 merge 上線後一則放行可涵蓋多個 PR。
    影響：2026-12-18 週量測時，12-10～12-18 的人工訊息與「每個 merge 放行的人工訊息數」偏高；以放行則數當分母的三個口徑在放行變少時會自己變大，跟人工負擔無關。
    處理：session 第一則符合啟動提示形狀時歸 `brief`（判法見 `SKILL.md`「人工訊息」）；續接摘要改看 `isCompactSummary`；給 `--prs` 時並列以 merge 的 PR 數為分母的欄。改版前後各用自己版本的 extract 與 report、同樣參數（2026-12-18 下午、`--since 2026-12-04T00:00 --until 2026-12-18T17:05`）比對：窗口 E2（2026-12-04T00:00～12-10T22:50，+08:00）人工訊息 1,132→1,070，差的 62 則全是第一則改歸 `brief`，其中 14 則是 brief 啟動提示、48 則是接手提示；窗口 F（12-10T22:50～12-18T17:05）1,500→1,193，259 則 brief 啟動提示、41 則接手提示、2 則指向 `briefs/` 以外 brief 檔的啟動提示改歸 `brief`，5 則續接摘要改歸 `compact`，F 的決策回覆因此少 4 則、17 項。當期報告手算的 1,120／1,241 只扣 brief 啟動提示（判法是「第一則、不超過 400 字、符合 `請讀(交接卡)? /…briefs/`」），沒扣接手提示與摘要；F 的 259 則兩邊一致，E2 手算扣 12 則、這裡 14 則，差 2 則的原因沒查。舊版 extract 的輸出沒有 `isCompactSummary` 的分類，要重跑 extract 才會套用。

## H. Skill 載入成本（`skills`）

31. **skill 的 token 數與成本是估算**
    現象：jsonl 只記整個 request 的 token，沒有單一 skill 占多少。
    影響：金額是估計值，不能跟 `cost` 的金額當成同一種精度；`Bash` 一次印多個檔時各檔的份量會偏；先 `cd` 進 skill 目錄再用相對路徑讀、或路徑放在變數裡的讀取抓不到，用 `rg`／`grep` 印段落的也不算，所以常被分節讀的 skill 會偏低。指令只寫出部分路徑（沒帶 `plugins/cache/…`）時，plugin 的 skill 沒有前綴，會跟有前綴的分成兩列。`--since` 之前載入、窗口內還在 context 裡的 skill 沒有成本；subagent 自己的 compact 不分段；resume 複製過去的載入只歸先讀到的那個 session。在本 repo 改 skill 時讀 `global/shared/skills/` 底下的檔也會算進去。
    處理：token＝中日文字元×1.31＋其他字元×0.46。係數是 2026-12-23 用這台機器近 10 天的 jsonl 擬合的：取相鄰兩個 request 之間新增文字 6,000～60,000 字元的 6,725 個樣本，以 context 增量扣掉前一次 output 當實際值，去掉 29 個離群樣本後，相對誤差中位約 4%。換 tokenizer 不同的 model 時要重擬合。成本假設載入後的第一個 request 寫入 cache，之後每個 request 讀 cache，讀不到時（過期）再寫一次，到 compact 為止。

## I. subagent 的開始時間

32. **subagent 紀錄檔第一筆記錄的時間戳不可當起點**
    現象：subagent 檔開頭可能有從主對話複製來的 `queued_command` attachment，帶的是原本的時間戳，早於派工。2026-12-18 17:05～12-25 10:20（+08:00）派出的 266 個 verifier 裡，235 個的第一筆記錄比 Agent 呼叫早 60 秒以上。
    影響：拿 `agents[].first` 當起點，牆鐘會算進派工前的時間（同一批 verifier 中位約 11.6 分，從派工算是 3.7 分，完成通知的 `duration_ms` 中位 4.2 分），靠近窗口邊界的 subagent 會歸到前一個窗口。
    處理：`report.py` 的開始時間用 Agent 呼叫的時間（`Ctx.agent_start`），`agents`、`reports`、`verifier` 與 `weekly` 的 verifier 輪次都用它歸窗口。找不到 Agent 呼叫的 subagent（主要是 `code-review` 的 fork）仍用第一筆記錄，筆數列在 `agents` 的 `no_call_agents`；有這種 subagent 的角色（目前是 `general-purpose`，約占一半）牆鐘仍偏大。用 `extract.py --until` 截過的資料，截止點之後才派工的 subagent 也會因為第一筆記錄較早而留在資料裡，而且找不到呼叫、request 是 0，在 `verifier` 會落進 `(invalid-fields)`；要切上界時改用 `report.py --window`，不要用 `--until`。把 fork 併回父呼叫（`weekly` 的 `reviews` 表）與判斷 fork 是否早於 merge（`escapes`）改用 fork 的第一個 request 時間：同一份資料（2026-12-04 起）的 464 個 fork，用第一筆記錄只併到 259 個，用第一個 request 併到 463 個。這項修正之前產生的 `reviews` 表，每次 review 的成本偏低。
