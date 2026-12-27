---
name: worktree-session
description: 管 worktree 與頂層 session：開工前建立 worktree 或準備工作環境、同時處理多個 issue、盤點接下來可以做哪些票、使用者要求開新 session（接手同一件工作，或另做旁支調查；含 orca session）、清 worktree 時使用，中英措辭皆可。Use when starting work in a worktree, fanning independent issues out to their own sessions, taking stock of which tickets are ready, opening a new session the user asked for (takeover or side task), or cleaning worktrees up.
allowed-tools: Bash(git:*), Bash(gh:*), Bash(orca:*), Read, Grep, Glob
---

# worktree-session — 一個 session 一個 worktree

平行開發的單位是**頂層 session**，不是 subagent：每個 session 在自己的 worktree 裡是完整的 controller（各自載入平台入口與專案規格，自己實作、自己派 verifier、自己交付）。本 skill 只管三件事：開工時怎麼進 worktree、多個 issue 怎麼分 session、worktree 怎麼清。`<REPO>` 依全域 `CLAUDE.md`／`AGENTS.md` 的 Bootstrap 解出。驗收分流見 Claude：`<REPO>/docs/dispatch.md` §1『驗證不自驗』、Codex：`<REPO>/global/codex/rules/dispatch.md` §6『驗證語意』。修正輪次共用 `<REPO>/docs/dispatch.md` §2『修正與驗收輪次』。

## 1. 開工預設在 worktree

會改檔的工作一律在自己的 worktree 做，main working tree 只留給盤點、讀碼與 merge；單一任務也一樣，不等到要平行才開。理由：同一 working tree 同一時間只能有一個寫入者（全域邊界 5），worktree 讓這條規則變成目錄邊界而不靠自律；verifier 跑測試時工作區不會被改動；開第二個 session 不必先問第一個做到哪。

- 建法與位置：`git -C <repo> worktree add <repo>/.worktrees/<名> -b <branch> <base-ref>`，或 Orca 的 `orca worktree create`（位置 `<repo>/.orca/workspaces/<repo-name>/<名>`）；Claude Code 內建 `isolation: worktree` 另放 `<repo>/.claude/worktrees/`。三個位置的忽略方式、搜尋副作用與 `check-ignore` 驗證見 `references/worktree.md`「所有權與路徑」。Orca、Herdr、tmux、分頁都只是容器，容器要提供的五個動作（launch／locate／overview／stop／rm）、什麼不隨容器變、換容器要動哪幾個檔見 `references/container.md`。
- 建立後 `git worktree list` read-back，記下絕對路徑、branch、base SHA；之後所有 git／gh 指令逐條綁定（`git -C <path>`、`gh pr view <n> -R <owner/repo>`），不靠 cwd（`<REPO>/global/shared/rules/judgment.md` 11）。
- 使用者已在某個 worktree 裡開 session（cwd 就是 worktree）時不再另開；`git -C . rev-parse --git-common-dir` 不等於 `.git` 就是在 worktree 裡。
- 同一個工作目錄換新 session 接手（使用者說「開新主 session 繼續」、context 到門檻還有未做的 phase；Claude 的盤點 session 到門檻不換，見 `<REPO>/docs/dispatch.md` §6「盤點 session 到 300K」），或使用者要另開 session 做旁支調查／別的事而那件事不是獨立 issue（「開新 session 幫我查 X」「開 orca session 做 Y」）：不建 worktree，由目前的 session 啟動一個使用者看得到的互動 session，不用 `claude -p`、`claude --bg` 或背景執行代替，指令見 `references/cli.md`「接手 session」。
- 已在 main working tree 做了未提交的改動才想起要開：先 `git stash` 或先 commit 到暫時 branch 再開，不把改動複製到 worktree（另一邊的 base 可能已前進，複製會覆蓋新 code）。
- 除 brief 草稿外，subagent 不寫 repo：verifier 只寫 repo 外探針目錄，查詢型角色唯讀，例外是 Claude 的 `brief-writer` 與 Codex 的 `brief_writer`，兩者只寫 `.worktrees/briefs/` 底下的 brief 草稿（§2「brief 草稿」）。要給 verifier 乾淨工作區時用 `isolation: worktree`，其餘情況不給 subagent 開 worktree。

## 2. 多個 issue：一 issue 一頂層 session

互相獨立的 issue（各自可單獨交付、不必一起整合）一個 issue 一個頂層 session，不由同一個 controller 平行扛、也不拆給 subagent。判不出是否獨立（共用 schema、lockfile、registry、CI 設定、migration 序號，或驗收要一起跑）就當成相依，序列做。理由與量測見 `<REPO>/docs/reviews/issue-session-trial-2026-10.md`。

**跨 repo 的票**：分 session 的單位是交付，不是票號。各 repo 的部分能各自開 PR、各自驗收時，一個 repo 一個 session，各起在該 repo 的 worktree，brief 的 `Issue` 相同、目標只寫該 repo 的部分；這樣分開的每個 repo 部分，在本 skill 與引用本節的「一 issue 一頂層 session」裡都算一個獨立的 issue，不算 §4 說的同一 issue 內切片。各 repo 的改動要一起整合驗收（契約同時變、端到端一起跑），或判不出能不能單獨交付時，才由一個 session 在各 repo 各開 worktree 序列做。每個 repo 都會用到的決定，盤點 session 在起 session 前先問完使用者、寫進每份 brief，不留給各 session 各問一次；還有這種決定沒定就不分開起。

**盤點 session**（通常是使用者正在用的那個）只做五件事：列出可做／blocked 項目、優先序與共用觸點（專案有票佇列檔時讀佇列檔、不重掃 tracker，見下面「票佇列檔」；沒有才現查 tracker；open PR 一律現查），有共用觸點的 issue 序列開、不同時開；每個 issue（跨 repo 分開做時是每個 repo 的部分）寫一份 brief 到 `<repo>/.worktrees/briefs/<issue>.md`；起 issue session（Claude 多個用同一條指令同時起，Codex 逐票綁定 worktree，指令與 fallback 見 `references/cli.md`「盤點 session 與 issue session」）；收結果時只讀各 worktree 的交付檔（`.worktrees/result.json`；過渡期是 `result.md`，見下面「issue session result」）與 `gh pr view`。Codex 在接手與查進度時跑單次查詢，見 `references/cli.md` 的 Codex 路由。Claude 起完 issue session 就掛監看，之後只要還有自己起、還沒清掉的 issue worktree，就一直有監看在跑：起 session 的是旁支 session、沒有交接卡就接下盤點的 session，或使用者說了「派出去就好、不用管」都一樣，監看只在交付時叫醒、為的是交付後的清理（接手盤點 session 時還有沒清掉的 issue worktree，讀完交接卡就先掛，見 `references/cli.md`「接手 session」的「盤點 session 換手時的監看」；收到事件後的重掛見 `references/cli.md`「盤點 session 只在交付時被叫醒」）、某個 worktree 交付（merge）了才被叫醒，不逐個分頁問進度（`references/cli.md`「query status／collect」）。兩平台交付後都依 §3 清 worktree。不逐票讀 source、不收完整回報、不追各 issue 的 CI；issue session 等使用者決定或授權的事留在它的分頁，盤點 session 不搬過來問再轉達，使用者主動在這裡說了才轉達一次；要據交付檔做決定或清 worktree 而欄位不足或 `unknown` 時才送回該 issue session 補，不自己重跑它的探索或驗收。交來的改檔工作照樣寫 brief 起 session，不因為它寫在交接卡的「下一步」、接手 prompt 點名了某個 skill，或它是同一張票 merge 之後的後續階段（發版、升依賴、同步副本）就自己做；要開幾個 session 照上面「跨 repo 的票」。使用者說「交給主 session」是交給盤點 session 安排，判不出是要它安排還是要它自己做就問一次。盤點 session 自己寫交接卡或接手 prompt 時，下一步的每一項寫明「起 session」或「本 session 做」，會改檔的一律寫前者。issue session 交付後要做別的主題，由盤點 session 另起新 session，不在那個 issue session 的大 context 上接；Claude 的盤點 session 自己不因換主題而換 session，Codex 的盤點 session 換主題時照舊開新 session。

**票佇列檔**（專案有才適用）：一個專案一個檔，每張票一行，寫 `ready`／`doing`／`blocked`／`waiting-me` 與擋在哪或等誰。位置、檔名、格式、各事件怎麼改、刪除規則與比對步驟只寫在 `references/queue.md`，要找檔、建檔、改檔或比對前讀它。

- **開場讀檔**：使用者問「接下來可以做什麼」或要盤點時，先找涵蓋目前工作目錄的佇列檔，有就只讀它回答，不呼叫 tracker 的列表或搜尋。只有三種情況碰 tracker：要為某一張票寫 brief 時讀那一張票（由草稿角色讀，未派時自己讀，見下面「brief 草稿」）、使用者要求比對、檔頭 `比對：` 的日期滿 7 天或是 `未比對`。沒有佇列檔的專案照舊現查 tracker，不自己建檔。
- **只有盤點 session 寫**：issue session、旁支 session 與 subagent 不寫也不改佇列檔，票的狀態變化寫在交付檔（`Status`、`Open questions`、`Notes`），盤點 session 收結果時更新。
- **這些事件發生時更新**：開票、起了 issue session、被擋、解擋、issue session 交付、做完。做完的票刪行，解掉的 blocker 刪掉，不留已完成區，歷史留在 tracker 與 PR。
- **比對**：把 tracker 上 assignee 是使用者、未關的票與佇列檔對一次，`python3 <REPO>/scripts/queue-diff.py` 印出「檔裡缺的票」與「檔裡多的票」；只在使用者要求或滿 7 天時跑，不是每次盤點都跑。

**brief 草稿**：盤點 session 不為了寫 brief 去讀票的全文或 source，交給草稿角色查並寫草稿（Claude 用 `brief-writer`，Agent 工具指定 `model: sonnet`，不帶 `effort`。Codex 用 `brief_writer`，依 `<REPO>/global/codex/rules/dispatch.md` §1「Issue brief 草稿」交接寫入權），查到的原文就不會留在盤點 session 的 context。不必先判斷票的大小；同一次交代的多張票派一個，不一票一個。
- prompt 帶：票號與連結、repo 絕對路徑、每份 brief 的輸出路徑、base ref、`Report to` 的值、`<REPO>` 的絕對路徑、使用者對這些票說過的決定與限制（逐字，沒有就寫「無」）、正在進行的其他 session 與它們碰的檔案。最後兩項只有盤點 session 知道，漏寫就會從 brief 消失。
- 收到回報後把草稿讀一遍，核對使用者的決定有沒有漏，並填授權段：草稿的授權段是佔位文字，由盤點 session 照下面「授權」的規則換掉，填完才起 session。回報列的待決事項先問完使用者，把答案寫進草稿的「使用者已決定」、從「待決」拿掉，再起。不重查草稿引用的 source。
- 不派、直接自己寫的只有兩種：寫這份 brief 要用的內容已經在 context 裡；使用者只給一句指令，brief 不需要查任何東西。環境沒有可用的對應角色時也自己寫。

**brief 開頭**（frontmatter，從第一行開始；欄位只有這三個，每行 `key: value`，不加引號、註解、空行，寫錯時啟動腳本在建 worktree 前擋下）：

```
---
issue: <代號，同 --issue 與 brief 檔名>
base_ref: <ref 本身，不加說明>
report_to: <main 原名>（有 (2)、(3) 這種編號的就送號碼最大的）
---
```

`<main 原名>` 是盤點 session 的名稱去掉接手編號，括號那句照抄；名稱 pattern 與用途見 `references/cli.md`「session 名稱」，各處寫的 `Report to` 在 brief 裡就是 `report_to`。沒有 frontmatter 的舊 brief 照舊讀內文的 `Base ref：`、`Report to：`。

**brief 內文**：目標與動機、tracker 連結、共用觸點與禁止碰的路徑、完成定義、授權、交付檔路徑（後面照抄一句「格式跑 `python3 <REPO>/scripts/result-check.py --template` 看，不必翻 skill」，`<REPO>` 換成絕對路徑），以及「待決選擇照 `<REPO>/global/shared/skills/handoff/SKILL.md` §5『決策題分流』：符合直接做的照建議做，列進回報的『已照建議做，可改』；要問的照該節格式編號、放在回報最後，每個待答題號都寫進 `result.json` 的 Open questions（有要授權的題時 Pending authorization 填「有」，有其餘待答題時 Blocker 填「有」，沒有就填「無」，這兩欄只收這兩個值；PR 的 merge 只寫在回覆，不列；答完的題從 Open questions 拿掉，已答的題、不在本票範圍的後續與補充說明寫在 Notes），繼續做不被該答案擋住的部分，不用等鍵盤回答的工具停住等」。**授權**以 session 為單位（全域邊界 3）：brief 只能逐字引用使用者在盤點 session 對**該 issue** 明說的動作與對象，以「使用者原話：」開頭並註明對象 issue，上限 push feature branch＋開 PR，另加下面「條件式 merge」。例外是**預設授權句**：每份 brief 的授權段固定寫一行 `預設授權：push feature branch、開 PR`，issue session 照這行做這兩項、不出授權題。這行的依據是使用者 2026-12-18 在盤點 session 對制度（之後每份 brief）的回答：問「brief 模板要不要加常設授權句？我會加『push 與開 PR 不用問』，merge 維持現狀」，答「1 好」（issue #196）；不是 agent 自己放寬，範圍只有這兩項，不延伸到別的動作。使用者對某個 issue 說不要 push 或不要開 PR 時，那份 brief 逐字引用他的話（格式同上），預設句只留他沒拿掉的那一項（`預設授權：push feature branch` 或 `預設授權：開 PR`），issue session 照留下的那項做；兩項都不要時不寫預設句，也沒有其他授權就寫「無」。預設句只能是這三種寫法，不加別的動作。issue session 只認這段，merge（「條件式 merge」成立的除外）、對外訊息與 brief 沒列的動作一律等使用者在該 issue 的分頁親口授權。

**issue session result**（issue session → 盤點 session）：落地位置 `$(git rev-parse --show-toplevel)/.worktrees/result.json`（自己的 worktree 內）。每個被起、有自己 worktree 的 session 都寫這份檔，有沒有 PR 都一樣（驗證、評估、調查、只改 tracker 的工作也寫；使用者只給一句指令，例如一個 slash command，也照寫 brief、把那句指令寫進目標並列交付檔，不能只把那句指令當 prompt 送出：沒有交付檔的 worktree，監看永遠報不到它交付）；沒有自己 worktree 的旁支 session 寫 brief 指定的結果檔，見 `references/cli.md`「旁支 session」。**只要查格式就跑 `python3 <REPO>/scripts/result-check.py --template`**（印出模板與會被擋的寫法，哪裡都能跑），不必為此讀本節。填不出來的欄寫 `unknown`＋原因，不留空。多 repo issue 在每個子 repo 的 worktree 各寫一份（`Issue` 相同，其餘欄寫該 worktree 自己的事實，`Pending authorization` 與 `Blocker` 也寫該 worktree 自己的，不寫「見另一份 result.json」）；一個 repo 一個 session 時各 session 寫自己那份，一個 session 跨多個 repo 時由它逐份寫。**每次寫完或改完就跑 `python3 <REPO>/scripts/result-check.py`**（在 worktree 內跑；別處跑加 `--worktree <wt>`），exit 0 才算寫好，非 0 照它印的原因改到 exit 0；它只查格式與值，做完沒由盤點 session 的清理檢查判。Orca 的看板欄位由 hook 跟著 `Status` 自動設定，issue session 不自己同步（對照與登記見 `references/cli.md`「query status／collect」；看板只給人看，不進判定）：

```json
{
  "Issue": "<tracker 連結或編號>",
  "Status": "<working | blocked | awaiting verification | ready for authorization | done | unknown>",
  "Worktree": "<絕對路徑>",
  "Branch": "<branch>",
  "Base SHA": "<sha>",
  "Candidate SHA": "<HEAD；未 commit 寫 uncommitted>",
  "Dirty": "<git status --short 行數；0＝乾淨>",
  "Files changed": "<已 commit：git diff --name-only <base>...HEAD；uncommitted：git status --short＋git diff --name-only，不能拿 HEAD diff 判零；碰到 brief 列的共用觸點或禁止路徑的另標>",
  "Keep ignored": "<worktree 內被 gitignore、但清 worktree 時不能刪的檔：路徑＋理由（手寫筆記、本地設定、沒備份的資料）；沒有寫「無」>",
  "Verification": "<CONVERGED | PROSE-ONLY | OPEN | INCONCLUSIVE @<判定卡的受驗狀態：sha 或 sha+指紋>；修正輪數 <n>；探針目錄路徑；未派寫「未驗收」>",
  "PR / CI": "<PR 連結；寫交付檔當下 `gh pr checks` 一次讀到的 required CI 狀態與對應 SHA，不等它跑完；無 PR 寫「無」>",
  "Cross-issue risk": "<共用觸點、base 變動、與其他 issue 互踩；無則「無」>",
  "Pending authorization": "<無 | 有；有＝還有待使用者在本 issue session 親口授權的動作>",
  "Blocker": "<無 | 有；有＝還有其他等使用者回答的題>",
  "Open questions": "<還在等使用者的題，每題 handoff §5 的題號＋一句，要授權的題標「授權」；沒有寫「無」>",
  "Scratch copies": "<這個 session 在 repo 外用過的暫存副本與探針目錄，一行一個絕對路徑、行間用 \n；沒有寫「無」>",
  "Notes": "<已答的題與答案、不在本票範圍的後續、驗收細節與其他補充；多行用 \n>"
}
```

**`Scratch copies`**：清 worktree 時，盤點 session 會把這欄列的目錄刪掉（§3「暫存副本」），所以寫進來就等於說「這份可以丟」，裡面沒 commit 的改動與獨有的 commit 不會再被檢查。列自己建的暫存 clone、隔離建置與測試目錄，和每個 verifier 判定卡的 `探針目錄`；Claude 整個 scratchpad 都可以丟時，寫 system prompt 的 Scratchpad directory 那一行就涵蓋它底下全部。要留的東西先搬出去，不要列它或它的上層；外面有 checkout 靠它的 git 資料時（`git clone --separate-git-dir`、`--shared`、`--reference`）也不要列，腳本看不出來，刪了外面那份會壞。每行只寫路徑、不加註解：`/tmp/a（探針）` 會被當成另一個不存在的路徑，回報「已不存在」，真的那份留在磁碟上。登記時點與自己先清的規則見 `<REPO>/global/shared/skills/handoff/SKILL.md` §6『暫存驗證副本』；自己已經刪掉的列著也沒關係。多 repo issue 的每份交付檔都有這欄，同一個目錄寫在其中一份就好。

整份是一個 JSON 物件，key 照上面逐字寫，值一律是字串（`Dirty` 也寫成 `"0"`）。`Branch`、`Base SHA`、`Candidate SHA`、`Dirty`、`Notes` 與下面的 `Disposable secrets` 可以省略，其餘都要有。清理檢查用 Python 內建的 JSON 解析，下列寫法一律擋下並指出是哪一欄：不是合法的 JSON（含開頭的 BOM）、同一個 key 寫兩次、模板外的 key（大小寫不同也算）、缺必要欄位、值不是字串。值逐字比對、不去空白：`Status` 要剛好是 `done`，兩個旗標要剛好是 `無` 或 `有`，`Scratch copies` 要剛好是 `無` 或每行都是絕對路徑，前後多一個空白或不可見字元都算寫錯。

判定會讀的只有 `Issue`、`Status`、`Worktree`、`Keep ignored`（與 `Disposable secrets`）、`Pending authorization`、`Blocker`、`Scratch copies`，以及 `Open questions` 是不是「無」，這幾欄照實填。`Branch`、`Base SHA`、`Candidate SHA`、`Dirty` 能從 git 與 PR 算出來，給人看：清理判定由腳本自己取，不讀這幾欄；`issue-status.py` 的列表拿 `Candidate SHA`、`Dirty` 比對 HEAD，缺了或對不上就列 `unknown`（不影響清理判定與交付通知），所以照填。其餘欄是自由文字，多行、括號、全形標點、emoji、提到欄位名（`Notes` 裡寫「Blocker: 有」）都不影響判定，也不會被當成欄位：要保留的 ignored 檔只認 `Keep ignored` 欄，寫在 `Notes` 的照樣會在清 worktree 時刪掉。

`Pending authorization` 與 `Blocker` 只收「無」或「有」：還有要使用者在本 session 親口授權的題，`Pending authorization` 填「有」；還有其他等使用者回答的題，`Blocker` 填「有」；都沒有就填「無」。「有」會擋清理（還有題在等）；其他寫法，例如 `無（發版另需授權）`、`無（Q1 已決：…）`、題號＋一句，清理檢查一律當格式不對擋下，訊息寫明只能填這兩個值。待答題的題號與一句摘要寫在 `Open questions`，答完就從那裡拿掉，答案移到 `Notes`；已答的題、不在本票範圍的後續（另開的票、發版或部署、別人要做的事）、驗收細節這類補充說明都寫在 `Notes`。`Open questions` 不是「無」而兩個旗標都是「無」也擋：有待答題就把對應的欄填「有」。盤點 session 收結果時讀 `Open questions` 與 `Notes`，把後續事項帶進下一份 brief。

**過渡期的 result.md**：2026-12-08 以前起的 session 照它讀到的模板寫 `.worktrees/result.md`（一行一個「欄位: 值」），清理檢查、監看與看板照舊判讀，原本擋的照擋、原本過的照過，已開著的 session 不必改寫；寫法規則見 `scripts/worktree-clean-check.py` 的 `parse_result`（逐條的擋下寫法在 613dc1a 版的本節）。新寫一律用 `result.json`，`result-check.py` 也查得了 `result.md`。同一個 worktree 同時有 `result.json` 與 `result.md` 時判不出哪份是這一輪的自報，不挑一份用：清理檢查擋下（`--user-authorized` 也擋）、`issue-status.py` 列 `unknown`、看板當 `unknown`，刪掉不用的那份再判。寫的一方與讀的一方版本不同時：issue session 讀到的模板與盤點 session 跑的腳本都來自同一個主 checkout（symlink 安裝），通常同版；讀的一方比較舊（主 checkout 還沒 pull）時它不認得 `result.json`，清理檢查會報「沒有 result.md」或 `.worktrees/` 多了檔案而擋下、監看不報交付，主 checkout pull 之後再判；讀的一方比較新時，舊格式照上面照認。**停止支援 result.md 的條件**：2026-12-22 起，對每個在用的 repo 跑 `git -C <repo> worktree list --porcelain | sed -n 's/^worktree //p' | while read -r w; do [ -e "$w/.worktrees/result.md" ] && echo "$w"; done`，全部沒有輸出時開票移除 `result.md` 的讀取與本段。

**`Scratch copies` 的過渡**（issue #213）：這欄加入之前起的 session 寫的 `result.json` 沒有它，監看照樣報交付，清理檢查擋下並指出缺這一欄，送回該 session 補（值是它用過的路徑或「無」）；它已經結束、補不了時照 §3「要先問」，使用者授權清就帶 `--user-authorized`，worktree 照清、暫存副本不刪。`result.md` 沒有這一欄，不因此擋，也不刪任何暫存副本。

寫 `Keep ignored` 前先看一次 `git status --short --ignored`：清 worktree 時 ignored 檔預設跟著刪，這欄是唯一能留住它們的地方，但它只擋盤點 session 不問就清：使用者說做完或授權清時不看這欄（§3「使用者說『做完』或授權清」），列了的檔一樣會刪。要長久留著的東西 commit 進 PR 或搬出 worktree，並在 `Notes` 寫明放在哪。worktree 內有憑證形狀的 ignored 檔（`.env*`、`*.pem`、`*.key` 等，見 §3 第 5 條）且確定可丟時，加 `Disposable secrets` 欄，路徑相對 worktree 根目錄、逐條照 `worktree-clean-check.py` 擋下時列出的寫法（`git status --ignored` 只列到被忽略的目錄，看不到裡面的檔），不能只寫上層目錄；沒有這行就照擋。`Disposable secrets` 在 `result.json` 裡是一個字串、路徑以逗號分隔（`"Disposable secrets": "prod.env, build/certs/server.pem"`）。

`awaiting verification`＝已派 verifier 未回；`ready for authorization`＝驗收收斂且 PR 已開，只差 Open questions 裡要授權的動作（`Pending authorization: 有`；PR 的 merge 不算，見 `done`）；`done`＝這個 session 沒有要做的事，也沒有等使用者決定的題目，是 session 唯一的收尾訊號。PR 還開著也寫 `done`：merge 不算 session 待做的事、不列進 Open questions、`Pending authorization` 不因它填「有」，PR 有沒有 merge 由清理判定從 PR 與 git 推導，merge 之後不必回頭改交付檔（使用者在分頁授權 merge 時照做，`Status` 維持 `done`）。寫了 `done` 之後又要動手（使用者在分頁追加、要開下一個 PR），先把 `Status` 改回 `working`。2026-12-04 以前的寫法 `merged` 照認、判定與 `done` 相同，已開著的 session 不必改寫，新寫一律用 `done`。寫交付檔的同一輪，回報給使用者的第一行寫同一件事：「做完」，或「沒做完：差 <什麼>」。清理判定只採用晚於 worktree HEAD 最後一次移動（commit、切 branch、reset、pull 這類）的交付檔。TUI 閒置、process 結束、分頁無回應都不對應任何狀態，盤點 session 查到這些只代表該去讀交付檔或在那個分頁問，不得據此推進狀態。

**整合**：各 issue 各自走 PR 與 CI；merge 由使用者或盤點 session 依當次授權執行，或由 issue session 依下面「條件式 merge」執行。被判獨立卻在 merge 時才發現互踩的，後 merge 的 issue session 在當前 base 重跑完整檢查，並回報盤點 session 修正下次的共用觸點判斷。某個 issue merge 後才發現壞：revert **該 issue** 的 merge，其餘不動。

**條件式 merge**（全域邊界 3 的例外）：使用者在盤點 session 對某個 issue 說可以條件式 merge，盤點 session 在 brief 唯一的「授權」段寫兩樣：使用者那句話的逐字引用（以「使用者原話：」開頭、提到條件式 merge、只提這個 issue）與一行標記 `條件式 merge：#<issue 編號>`，標記只在使用者說的是「可以」時寫，有條件或問句就不寫、照現行上限；授權只看標記行，使用者事後撤回（「取消」「先不要」「算了」等，用什麼字都算）時盤點 session 刪掉標記行，不是在旁邊補一句改口，並在 issue session 的分頁轉達一次。例：

```text
使用者原話：「#94 條件式 merge」（對象 #94）
條件式 merge：#94
```

段內其他行不提條件式 merge；引用含否定、問句或條件字眼（腳本的 `NEGATIONS`）或提到別的 issue 時腳本交回使用者。合格時 issue session 就可以在下列條件全部成立時自己 merge，不等使用者在分頁放行。brief 沒有標記就照上面的上限，PR 的 merge 等使用者親口說。

1. **只限個人 repo**：repo 的 owner 是目前 `gh` 登入者本人。組織 repo（含公司 repo）、別人的 repo 一律不適用，維持親口放行。
2. **驗收已結案且驗的就是 PR head**：交付檔 `Verification` 寫成 `CONVERGED @<sha>` 或 `PROSE-ONLY @<sha>`，sha 等於 PR head，PR head 也等於 worktree 的 HEAD。驗收時還沒 commit（受驗狀態帶指紋）、或驗收後又 commit（含開 PR 後補的 CHANGELOG），就照 `<REPO>/docs/dispatch.md` §2「修正與驗收輪次」重驗到 head 再判；只派 code-review、`Verification` 是「未驗收」的 PR 不適用。
3. **不落高風險側**：沿用 `<REPO>/global/shared/rules/judgment.md` 第 2 條的高風險側；發版、tag、權限變更、改本系統邊界與授權的 PR 也算高風險，改到 `.github/` 一律不適用，改到其他 CI 平台的設定檔也填高風險。
4. **CI 全綠且對應目前 head**：head commit 的所有 check run 與 commit status 都跑完且通過，至少一項是 success（全部 skipped 或 neutral 等於沒跑）；沒有任何 CI 的 repo 判不出「CI 綠」，不適用。
5. **沒有 review 留言**：沒有任何人或 bot 留過 review、inline 留言或一般留言，PR 作者也算（個人 repo 的作者帳號就是使用者本人），也沒有待回應的 review request。有任何一則就交給使用者；成立與否的分類不在這個授權內。

判定一律跑 `python3 <REPO>/scripts/merge-gate.py --repo <owner/name> --pr <n> --brief <brief 路徑> --risk <general|high> --worktree <wt>`：第 3 條由 session 判、以 `--risk` 宣告，其餘由腳本讀 GitHub、交付檔與 worktree；任何清單沒讀完都判交給使用者。exit 0 才 merge，照腳本印的指令（帶 `-R` 與 `--match-head-commit <sha>`）加上該 repo 規定的 merge 方式旗標、不帶 `--auto`，GitHub 會拒絕 head 已變的 merge；送出前再照 `<REPO>/global/shared/skills/create-pr/SKILL.md` §2.9「送 merge 前先確認可以 merge」讀 `mergeStateStatus`，不是 `CLEAN`／`HAS_HOOKS` 就不送、照該節處理；照該節等過任何東西之後，不論 head 變了沒，都重跑腳本、exit 0 才送（head 變了先照第 2 條重驗），不拿等完重讀的結果直接送，因為等待期間靜置期與第 5 條要重判；剛 push 完還沒有 check run 時腳本判「沒有 CI」，等一分鐘重跑一次；exit 2（CI 在跑、靜置期未滿、review request 未回）稍後重跑，等滿 60 分仍是 2 就當成 1；exit 1 或 3 照現行流程交給使用者，原因寫在回報。

腳本讀的 brief 在盤點 session 的 `.worktrees/briefs/`，issue session 也寫得到：issue session 不改自己的 brief，授權段只由盤點 session 寫。

**自動 reviewer 留完言的判定**：等 head 的所有 check run 跑完、最後一項跑完再過 5 分鐘（腳本的靜置期）。依據是 2026-12-10 對一個 12-02 PR 的實測：GitHub code scanning 以 check run `github-advanced-security` 跑完後 28 秒才留 review，而且這個 check run 不在 `gh pr checks` 的列表裡，只看 `gh pr checks` 會漏，所以腳本讀 commit 的 check-runs API。沒裝自動 reviewer 的 repo 套同一條，只多等 5 分鐘。不以 check run 形式跑的 reviewer 判不到：有裝這種 reviewer 的 repo 不給條件式 merge 授權。

**merge 之後**：merge 前交付檔 `Status` 維持 `working`；merge 後 `gh pr view <n> -R <owner/name> --json state,mergeCommit` read-back，`Status` 改 `done`、`Notes` 寫「條件式 merge：<merge commit>」，跑 `result-check.py` 到 exit 0。之後照 §3：監看報交付，盤點 session 判定直接清。判定交給使用者時也照常寫 `done`，PR 的 merge 不列進 Open questions。

| 例子 | 判定 | 為什麼 |
|---|---|---|
| brief 有原話引用與標記行；個人 repo；`CONVERGED @<PR head>`；一般側；CI 全過且已過靜置期；沒有留言 | merge，帶 `--match-head-commit` | 條件全部成立 |
| 同上但 CI 還在跑，或最後一項跑完不到 5 分鐘 | 等，稍後重跑 | 第 4 條與靜置期未成立 |
| 改到權限模型、發版或 `.github/workflows/` | 交給使用者 | 第 3 條 |
| 自動 reviewer 留了留言，agent 判定不成立 | 交給使用者 | 第 5 條；分類留言不在授權內 |
| 人類 reviewer 留言 | 交給使用者 | 第 5 條 |
| brief 的授權段是「無」、沒有標記行、標記是別的 issue，或只在別段提到條件式 merge | 不 merge，等親口放行 | 沒有合格的標記 |
| 有標記，但同段提到條件式 merge 的原話引用含 `NEGATIONS` 的字眼（「先不要條件式 merge」）、或一句講了多個 issue | 交給使用者 | 腳本的保險；不涵蓋所有改口用字 |
| 使用者撤回授權 | 盤點 session 刪掉標記行；之後判定同「沒有標記」 | 授權只看標記行，補改口引用擋不住「取消」「算了」這類用字 |
| CI 通過後又 push，head 變了 | 新 head 先照第 2 條重驗、寫回 `Verification`，再重新等 CI 與靜置期 | 第 2、4 條只認目前 head；舊 head 的 sha 交給 `--match-head-commit` 會被拒 |
| 使用者自己在 PR 上留「先別 merge」 | 交給使用者 | 第 5 條；作者留言也算 |
| 公司組織底下的 repo，其餘條件都成立 | 交給使用者 | 第 1 條 |
| repo 沒有任何 CI | 交給使用者 | 判不出 CI 綠 |

## 3. 清理

清 worktree 與 branch 只在 `references/worktree.md`「清理的證據條件」全部成立後進行，且以 `&&`／`test` 串起來強制，不靠人眼看結果。先驗證、再關 session、最後清 worktree：先關再驗，驗不過時 session 已經沒了；先清再關，清理時可能仍有 process 在寫。Orca 建的 worktree 的關法與 read-back 見 `references/cli.md`「清理」。

**直接清**：盤點 session 判定下列全部成立，就關 session、清 worktree 與 branch，不再問使用者，事後回報一行。判定用 `python3 <REPO>/scripts/worktree-clean-check.py --repo <repo> --worktree <wt>`：它會檢查下列全部條件，任何一項失敗或判不出來就回 exit 1，exit 0 才能往下，步驟見 `references/cli.md`「清理」。issue session 不清自己的 worktree：它的 `lsof` 看得到自己，閒置判定會擋下。

1. **來源明確**：worktree 內的交付檔（`.worktrees/result.json`，過渡期 `result.md`；兩份都在就擋）存在，`Worktree` 欄等於該 worktree 絕對路徑。依 §2，issue session 在該 issue 的每個 worktree 都會寫這份檔（含多 repo issue 在子 repo 開的）。這是交付檔的自報，手寫也會過；不要為了清 worktree 自己補寫。來源證明只用這一欄、`Issue` 有值，以及交付檔的修改時間晚於 worktree HEAD 最後一次移動（reflog；寫完之後又 commit、切過 branch 的交付檔不算這一輪的自報），`Branch` 等可推導欄位不算。
2. **已交付**：`Issue` 有值，`Status` 是 `done`（舊寫法 `merged` 照認），`Pending authorization` 與 `Blocker` 都是「無」。merge 了沒由 PR 與 git 推導、不讀交付檔，也不以「恰好一個 PR」為前提：該 worktree 現在的 branch，加上它的 HEAD reflog 切換過、本機還在的其他 branch（別的 worktree 正 checkout 的除外），每一條都沒有 OPEN 的 PR，而且有 head 等於該 branch tip 的 `MERGED` PR（merge commit 取 PR read-back，要在 base 上；內容照第 4 條比對），或沒有這種 PR（沒開過 PR、PR 關掉沒 merge、merge 後 reset 到 base）而 tip 是 origin 預設 branch 的祖先、這條 branch 以前 merge 的 PR 的檔案也還和預設 branch 相同。同 branch 先後 merge 的 PR 都算進交付清單；還開著的 PR 由擋下原因點名，merge 之後監看會再報一次，沒人需要改交付檔。多 repo issue 逐個 worktree 判定，不以其中一個 PR 代表全部。
3. **閒置**：該 worktree 內的 claude session 全部是 `idle`，且 cwd 在 worktree 內的 process 只剩這些 session、互動 shell（shell 的子程序只能是這些 session）、idle session 自己起的 `caffeinate`（沒帶要執行的指令、沒有子程序），以及 idle session 的 helper：往上找得到該 session、沿途每個 process 都和它同一個 process group、執行檔名（ps 的 `comm`）都是腳本 `HELPER_NAMES`／`HELPER_NAME_RE` 認得的（`node`、`python`、`dart`、`*-lsp`，以及 `npx` 起、不帶參數的 MCP 顯示的 `npm exec <套件>` 這類，帶參數的（`npm exec <套件> /path --flag`）照擋；認不得的名稱，包括各種 shell、`sudo`、`caffeinate`，一律不算）、沒有經過別的 claude session，且這個 group 是 terminal 的前景 group（language server、MCP server 與它們的子程序；關 terminal 時整組收到 SIGHUP）。另外放行開發工具的常駐 daemon：往上找到的根已轉給 launchd（ppid 1）、執行檔名在腳本 `DAEMON_ROOTS`（`adb`、`DTServiceHub`、`limactl`、`qemu-system-aarch64`；`adb` 只認 `fork-server server`、`limactl` 只認 `hostagent`／`usernet` 的呼叫法，nohup 的 `adb shell …` 照擋），它的子孫在 `DAEMON_ROOTS` 或 `DAEMON_CHILDREN`（`ssh`、`crashpad_handler`、`netsimd`），而且整條鏈除了 cwd 沒有開著 worktree 內的檔（含執行檔本身與相對路徑的 unix socket；只有 lsof 名稱整個是 `->0x<hex>` 的未綁定 socket 不算）；它們只是從 worktree 啟動時繼承了 cwd，刪掉 worktree 照常運作。Bash 工具起的指令（含背景執行的 build、dev server、`sleep`）跑在 shell 底下、自成 process group，照擋；shell 結束後轉給 launchd 的（nohup）名稱不在 daemon 名單就照擋，擋下訊息標 `ppid 1`，要停先問使用者。
4. **內容已在 base**：`references/worktree.md`「清理的證據條件」成立；工作區連隱藏狀態（skip-worktree、被設定隱藏的 untracked）都是乾淨的，完整交付清單（起點是 HEAD 與該 branch 每個已 merge、head 在 HEAD 歷史上的 PR 在 merge 前的 base 共同的 merge-base，含刪除與更名前的舊路徑；head 不在 HEAD 歷史上的已 merge PR，例如 squash merge 後重設 branch 再做一輪，把它的檔案也併進來比對）與 PR 的 base 內容相同；不同的檔，若是這個 branch 改過它、PR 的 merge commit 裡它的版本（git 物件）就是 HEAD 的版本，只是 base 在 merge 之後又改過（兩個 PR 先後改同一個檔，先 merge 的那個），就算已在 base 的歷史上照放行。merge 前 base 已改過同一個檔（squash 或沒先 rebase 就 merge），merge commit 裡的版本不是 HEAD 的，照擋：只比 git 物件，不模擬 merge，因為 merge 與 diff 的結果會被 repo 的設定改寫。這個放寬只走「有 head 等於 HEAD 的 MERGED PR」那條路徑：沒有這種 PR、靠 tip 是預設 branch 祖先判定的，以及 head 不在 HEAD 歷史上的同 branch 舊 PR 的檔，照舊要求內容相同。base 把它改回這個 branch 之前的內容或把它刪掉（像是 revert）照擋。工具寫進 worktree 的 untracked 檔（例如專案層 skill 的安裝器）也算不乾淨：在該 repo 的 `.gitignore` 忽略它，已經開著的 worktree 另寫進共用 git dir 的 `info/exclude`（`git -C <repo> rev-parse --path-format=absolute --git-common-dir`），不放寬這條。
5. **沒有清掉就回不來的檔**：ignored 檔預設可清（`build/`、`.tools/`、`test-results/` 這類產物不必列白名單），下列任一成立就擋：交付檔的 `Keep ignored` 不是「無」，或缺這欄（舊格式判不出有沒有要留的檔）；有憑證形狀的 ignored 檔而沒有逐條列在 `Disposable secrets`（比對路徑每一段，不分大小寫，ignored 目錄會往下逐檔找；形狀清單以腳本的 `CREDENTIAL_PATTERNS` 為準，本條不另抄；檔名本身是編譯產物形狀的——由英數、`_`、`$` 組成的 `*.class`、`*.dex`（副檔名小寫），或 Xcode 索引的 `records/<ID 末兩碼>/<原始檔>-<ID>`——不比對 `*credential*`，因為 SDK 型別名常含 Credential，其他形狀與目錄名照比，所以放在 build 目錄裡的 `credentials.json`、`.env`、`*.pem` 照擋）；ignored 項目裡有巢狀 git repo（`.git` 目錄或 gitfile，不分大小寫；或沒有 `.git` 的 bare repo）。工具專屬產物目錄（腳本的 `REBUILDABLE`、`REBUILDABLE_NAMES`、`SELF_IGNORING`、`HUSKY_GENERATED`）照舊整包放行、不往下找；`NESTED_REBUILDABLE` 列的兩種（SwiftPM 的 `SourcePackages/`、Flutter 的 `Flutter/ephemeral/`）巢狀在別的 ignored 目錄底下也放行，但底下有 tracked 檔、或本身是 git repo 的不算。另外 `.worktrees/` 內只有交付檔（`result.json` 或 `result.md`），底下沒有巢狀 worktree。ignored 檔不算 dirty，會隨 worktree 一起消失。

**暫存副本**：清理檢查通過、session 關掉之後，刪 worktree 之前，盤點 session 跑 `python3 <REPO>/scripts/scratch-clean.py --repo <repo> --worktree <wt>`，刪掉交付檔 `Scratch copies` 宣告的目錄。這些目錄不是盤點 session 建的，能刪只憑這份宣告加上腳本的路徑檢查，所以不自己下 `rm`、不刪沒宣告的。腳本先重跑一次清理檢查，沒過就一份都不刪；每條路徑要在暫存根目錄（`/tmp`、macOS 的 `$TMPDIR`）底下、沒有經過 symlink 或掛載點、不屬於還開著的 session、沒有 process 在用，而且不是、不包含、也不在下列目錄裡面：這個 repo 與開著的 session 所在 repo 的主 checkout 和登記中的 worktree、主 repo 在這個目錄外面的 worktree、在這個目錄外面還有 worktree 的 repo。獨立的暫存 clone 不在此列，照刪。有開著的 session 查不到暫存目錄時，Claude Code 暫存根目錄底下的一律保留；Claude Code 背景服務自己的 process，以及證據足夠的、移到背景還沒跑過任何一輪的 session 不算查不到。逐條條件以腳本開頭的說明為準。不成立或判不出來就印 `保留：<路徑>：<原因>`，照抄進事後回報；它不影響 worktree 的清理，保留的那份也不另外找方法刪。`已不存在` 不算失敗。

腳本判不到的形狀列在它的開頭說明。其中要注意一項：session 在等使用者回答時狀態也是 `idle`，所以 `Status` 與 `Pending authorization` 要由 issue session 誠實填，還在對話的 session 不要先寫 `done`。

**使用者說「做完」或授權清**：使用者在盤點 session 說某個 issue session 做完，或點名某個 worktree 說可以清，判定改跑 `worktree-clean-check.py --user-authorized`。這個模式不看交付檔的自報欄位（`Status`、`Pending authorization`、`Blocker` 等；可推導欄位兩種模式都不讀；沒有交付檔也可以）：第 1 條由使用者點名取代，第 2 條只看由 PR 與 git 推導的交付，第 3、4 條照擋，第 5 條只看憑證形狀、巢狀 repo 與 `.worktrees/` 內容。`Keep ignored` 與 `result.md` 的字元白名單、HTML entity 不看，issue session 宣告要保留的 ignored 檔會跟著刪（2026-11-23 使用者決定：交付已合併就夠）；兩份交付檔同時存在照擋；交付檔只剩 `Disposable secrets` 會被採用，條件是整份寫法合格（`result.md` 含字元白名單、HTML entity）、且 `Worktree` 欄就是這個 worktree。旗標只在使用者當次對該 worktree 這樣說時帶，不因為看起來做完了自己帶。暫存副本照上面「暫存副本」刪（`scratch-clean.py` 也帶這個旗標）：路徑檢查一條都不少，交付檔寫法不合格或 `Worktree` 欄不是這個 worktree 時一份都不刪。exit 0 時這句話就是下列動作的當次授權（全域邊界 3），盤點 session 直接收尾，不再逐項問：關該 worktree 內 idle 的 session 和 terminal、刪宣告的暫存副本、清 worktree 與 branch；使用者說的是「做完」時，再加關 issue（多 repo issue 等每個 worktree 都判定過才關）與刪該 session 留下的匿名 docker volume。步驟見 `references/cli.md`「清理」。merge、改 CI、不屬於該 session 的刪除、花錢或對外的新決定照舊要問。使用者沒說做完時只做上面的直接清，不關 issue、不刪 volume。

授權清一個 worktree 就包含關掉它裡面 idle 的 session 和 terminal，不另外問，也不請使用者自己去關；腳本擋下、使用者看過原因仍說清的時候也一樣。session 不是 idle、或 terminal 有前景指令在跑時，先回報它在做什麼再問（`orca terminal close --all` 會連前景指令一起停）。

**要先問**：任一條判不出來或不成立就保留 worktree，回報原因；來源不明的 worktree／branch 要使用者明確授權才能刪（全域邊界 3）。

| 例子 | 判定 | 為什麼 |
|---|---|---|
| Orca 起的 issue session 閒置；交付檔 寫 `done`、Pending「無」；PR `MERGED` 且 head 等於 HEAD；工作區乾淨 | 直接清 | 五條全部成立 |
| 交付檔 在 PR merge 前就寫 `done`，之後使用者在 GitHub merge，沒人改交付檔；其餘條件成立 | 直接清 | merge 由 PR read-back 推導 |
| 交付檔 寫 `done`；沒開過 PR、branch 上沒有 commit（驗證、評估、只改 tracker 的工作）；工作區乾淨、session 閒置 | 直接清 | HEAD 已在預設 branch 上，沒有東西會丟 |
| 交付檔 寫 `done`，同 branch 第一個 PR 已 merge、第二個還開著 | 保留，回報點名那個 PR | 第 2 條不成立；merge 後監看再報一次 |
| 同一個 worktree 先在 branch A 開 PR、再切到 branch B；B 已 merge，A 的 PR 還開著或 commit 沒進 base | 保留 | 用過的其他 branch 逐條推導 |
| worktree 沒有交付檔（例如使用者手動開的），它的 branch 的 PR 已 `MERGED` | 要先問 | 來源不明，PR 狀態證明不了這個 worktree 是為該 issue 建的 |
| 使用者說「#12 做完了」；交付檔 還寫 `ready for authorization`、Pending 列著 merge；PR `MERGED` 且 head 等於 HEAD；session 閒置；工作區乾淨 | 帶 `--user-authorized` 判定，過了就收尾 | 自報欄位由使用者的話取代，其餘證據照看 |
| PR 已 `MERGED`，交付檔 還寫 `ready for authorization` | 先送回 issue session 補；補不了才問 | 狀態不推進，`issue-status.py` 會判 `unknown` |
| 交付檔 寫 `done`，但 session 在跑工具或背景 subagent，或 terminal 有前景指令 | 保留，等它停下再判 | 第 3 條不成立 |
| issue session 閒置，它的 language server 或 MCP server 還在跑（執行檔名是腳本 `HELPER_NAMES`／`HELPER_NAME_RE` 認得的，或是不帶參數的 `npm exec <套件>`）；其餘條件成立 | 直接清 | idle session 自己的 helper 不算還在跑的 process |
| issue session 閒置，但它用 Bash 背景跑的 dev server 或 `sleep` 還在 | 保留 | 背景工作自成 process group，第 3 條不成立 |
| worktree 內有 cwd 留在這裡的 `adb` server、Android 模擬器、`DTServiceHub` 或 colima 的 `limactl`，已轉給 launchd；其餘條件成立 | 直接清 | 開發工具 daemon 只繼承了 cwd，刪掉 worktree 照常運作 |
| 交付檔的 `Branch` 缺、`Candidate SHA` 寫成自由文字；PR `MERGED` 且 head 等於 HEAD；其餘條件成立 | 直接清 | 可推導欄位由腳本取，不讀 |
| 已交付的 worktree 只剩外掛安裝器寫的 untracked 檔 | 先在 repo 忽略那些路徑（見第 4 條）再判 | 不乾淨不放寬 |
| 交付檔 與 PR 都對，base 在 PR merge 之後又改了同一批檔（例如後一個 PR 也改 `CHANGELOG.md`） | 直接清 | 交付已在 base 的歷史上（merge commit 裡這些檔就是 HEAD 的版本） |
| 交付檔 與 PR 都對，但 merge 前 base 已改過同一批檔（squash 或沒先 rebase 就 merge），之後又改 | 要先問 | merge commit 裡的版本不是 HEAD 的，只比 git 物件證明不了 HEAD 的改動都在裡面 |
| 交付檔 與 PR 都對，但 base 之後把交付的檔改回 branch 之前的內容或刪掉 | 要先問 | 像是被 revert，問使用者是不是刻意撤回 |
| Codex issue session 還開著 | 先跑 `python3 <REPO>/scripts/codex-exit-check.py`；exit 0 才能對該次檢查綁定的自家 target handle 送 `/exit` | Codex 不使用 `stall-check.py` 判定；檢查會核對 inventory／target 關聯、Orca handle／tab、physical checkout、brief 的 `report_to`、完整 Codex transcript、其他 terminal 與 process，任何不明或 fail 都保留並精確詢問；`/exit` 前檢查不是 `--user-authorized` 或刪除許可，退出後仍要重跑完整 `worktree-clean-check.py` |
| worktree 內有 ignored 的 `build/`、`.tools/`、`test-results/`，`Keep ignored` 是「無」，其餘條件成立 | 直接清 | ignored 檔預設可清 |
| worktree 內有 ignored 的 `.env` 或 `build/certs/server.pem`，`Disposable secrets` 沒列 | 要先問 | 憑證形狀照擋 |
| 交付檔沒有 `Keep ignored` 欄（舊格式的 result.md），或欄裡列了路徑 | 先送回 issue session 補；列了路徑就保留 | 判不出或已宣告要保留 |
| `result.json` 沒有 `Scratch copies` 欄 | 先送回 issue session 補 | 判不出有沒有留在 repo 外的副本 |
| `Scratch copies` 列的目錄裡還有 process，或指到暫存根目錄以外；其餘條件成立 | 直接清 worktree，那個目錄保留並回報原因 | 暫存副本能不能刪與 worktree 能不能清分開判 |
| worktree 裡同時有 `result.json` 與 `result.md`，其餘條件成立 | 先送回 issue session 刪掉不用的那份 | 判不出哪份是這一輪的自報 |

**事後回報一行**：`已清 <issue>：<worktree 路徑>，<branch>@<完整 HEAD SHA>，PR <連結；多個逐一列；沒有寫「無」>，Merged <SHA；沒有 PR 寫「—」>，issue <已關｜未動（原因）>，docker <已 `rm -v` 的 container id｜無>，暫存副本 <已刪的路徑；保留的路徑與原因；已不存在的路徑｜無>`。交付檔隨 worktree 一起刪：盤點 session 收結果時讀完，把後續事項帶進下一個相關 brief 或 handoff。要救回 branch：`git -C <repo> branch <branch> <SHA>`。

## 4. 邊界

不做：把 issue 拆給 subagent 當實作者；在 worktree 之間用複製檔案代替 git 合併；為了用某個 workspace 工具（Orca、Herdr、tmux、VS Code 分頁）而改變上述任何一步，它們只是 session 的容器，只提供 `references/container.md` 列的五個動作；讓 issue session 取得 brief 沒逐字引用、也不是預設授權句的授權；把 git 無 conflict 當語意安全。同一 issue 內不切片給多個 agent 平行做（divide-and-conquer、agent race），理由見 `<REPO>/docs/reviews/parallel-dispatch-design-2026-09.md`。
