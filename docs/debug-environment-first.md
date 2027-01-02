> 何時讀：除錯或量測結果看起來不對時；報出任何量測數字或訂任何門檻之前；改完帶內嵌程式碼的設定檔之後（GitHub Actions 的 `run:`、Dockerfile、husky hook、YAML 裡的 jq）。

# 除錯前先驗證環境（訊號常在 shell，不在程式）

> `<REPO>/global/shared/rules/judgment.md` 第 13 條「除錯前先驗環境」只留判準與指向；細節在這裡，只在除錯時才需要讀。

**判準**：遇到 HTTP 錯誤、port 相關異常、或指令輸出與預期不符時，在提出任何「程式碼有 bug」的假設之前，先花 30 秒驗證環境事實並回報：

- `pwd` 與目標 repo 是否一致（多 clone／多 worktree 環境特別容易站錯目錄）。**但別靠 `cd` 修**
  ——見下方「指令自己綁定目標」，那是 `<REPO>/global/shared/rules/judgment.md` 第 11 條「指令自己綁定目標」的細節 canonical。
- 目標 port 被誰佔用（`lsof -i :<port>`）；跑著的 server 是不是本 repo、本分支起的（看啟動時間或 build 產物）。
- `git status --short && git log --oneline -3` 用新指令重新確認分支與 merge 狀態——不從舊的 scrollback 推斷。
- **per-file lint hook 會在多步編輯的中間態報假 error**：有 PostToolUse per-file lint hook 時，把「加 import」與「加使用處」拆成兩次 Edit，中間那次必被判 `unused-imports`。兩者併在同一次 Edit（或先改使用處再加 import）；真假存疑一律補跑一次完整 lint 確認，不要照著假 error 改程式。
- 輸出像亂碼或被截斷時，先懷疑 shell quoting（沒有下面那個 hook 的 zsh 會把 `===` 當成指令路徑展開而報錯；backtick 會被當成指令替換），多行或含特殊字元的內容改用 quoted heredoc（`<<'EOF'`）重跑一次，再解讀結果。
  - **Claude Code 的 Bash 工具用 zsh 時，使用者的 alias 已被拿掉，glob 比對不到就把樣式原樣傳給指令（同 bash）**：`controller-context.sh` 在 SessionStart 寫進環境檔，subagent 也適用；安裝、移除與生效時點見 `<REPO>/docs/install.md`「SessionStart hook：注入 controller 路由卡」。`g() { echo hi; }; g` 印 `hi`；`echo /tmp/no-such-*.zzz && echo done` 印出樣式本身再印 `done`。所以 `for f in *.md` 沒有檔時會跑一圈、`f` 是字面的 `*.md`，迴圈裡先 `[ -e "$f" ] || continue`。判斷有沒有生效：`alias | wc -l` 回 `0`、`setopt` 列出 `nonomatch`。（2026-12-25 zsh 5.9、Claude Code 2.1.358 實跑）
  - **沒有這個 hook 的環境（沒裝、hook 更新前就開著的 session、Codex）照舊踩得到**：沒加引號的 `*`、`?`、`[` 比對不到檔時 zsh 報 `no matches found`、exit 1，指令沒有執行，同一次呼叫後面的指令可能照跑也可能整串中止。給工具的樣式（`--include`、`find -name`、`--jq`）一律加單引號：`grep -r --include='*.tsx' foo .`；要讓 shell 展開但可能比對不到時，先 `setopt null_glob`（展開成空），`*.md(N)` 在 Claude Code 的 Bash 工具裡不能用（它設了 `nobareglobqual`）。Claude Code 還會撞 alias：函式名與 alias 同名時 `g(){ echo hi; }; g` 回 ``defining function based on alias `g'`` 與 parse error，整條沒跑；函式取描述性名字（`show_rev`），改寫成 `function g { … }` 不算修好（呼叫 `g` 時仍先展開成 alias）。Codex 的 shell（`zsh -lc`）不載入 `~/.zshrc`，同一個 `g` 函式照常印 `hi`，只剩 glob 這一種。（2026-12-18 與 12-25 實跑）
- **`rg` 沒有輸出也不結束時，先看有沒有寫搜尋路徑**，不要當成搜尋太慢：沒寫路徑時 `rg` 會看標準輸入，是 pipe 或 socket 就改搜它、等到它關閉為止；是 `/dev/null` 才搜目前目錄。避開的寫法：`rg` 一律寫路徑，搜整個目錄就寫 `.`（`rg --hidden -n 'foo' -g '!.git' .`）；已經卡住的停掉重跑。
  - **Claude Code 的 Bash 工具裡時好時壞，差在同一次呼叫的指令有沒有 heredoc 這類寫法**：平常它在整條指令後面補 `< /dev/null`，沒寫路徑也正常；指令任何一處有 heredoc、`<<<`，或前面有空白的 `<`（`cat < 檔案`，引號裡的 `'a < b'` 也算），它就不補，標準輸入變成一個不會關閉的 socket，同一次呼叫裡每個沒寫路徑的 `rg` 都可能卡住，包括 heredoc 之後另起一行的、`rg … | head` 的和 `$(rg …)` 裡的。`$((1 << 3))`、`<(…)`、`'a<b'`、`'<div>'`、`cat<檔案` 仍會補。這只用來解釋為什麼時好時壞，不要拿來判斷這次可以不寫路徑。前景與背景執行結果相同；前景到逾時後會被移到背景繼續卡。確認方式：在同一次呼叫加 `lsof -a -p $$ -d 0`，看到 `unix` 就是這個情況，`/dev/null` 就不是。
  - **放在 `… | while read` 迴圈裡不會卡，但結果是錯的**：沒寫路徑的 `rg` 把迴圈剩下的輸入讀走，迴圈只跑一圈，`rg` 回 exit 1，看起來像沒有命中。
  - 2027-01-02 ripgrep 16.0.0、Claude Code 2.1.358、macOS zsh 實跑。補不補的規則是從上面幾種寫法的結果歸納的，沒列到的寫法、其他版本、Windows 與 Codex 未確認。
- **量測方法要先自證，再拿它的結果下結論**——「壞了」與「我量錯了」長得一樣。
  這是 `<REPO>/global/shared/rules/judgment.md` 第 8 條「可證偽宣稱」的細節 canonical：
  常駐區只留判準，**新增的陷阱一律寫進這裡**，不要在兩邊各記一份。
  兩個場合都會踩，而**報數字時比除錯時貴**——除錯時錯的量測只是多繞一圈，報數字時錯的量測
  會被寫進 PR、判準與告警門檻，之後每個人都照著那個數字做決定。

  **除錯時：**
  - HTTP 檢查一律帶 `-L`，並看 `%{http_code}` ＋ `size_download`（不跟隨 302 會得到 `000`／0 bytes）。
  - 數 XML/JSON 元素用 `rg -o … | wc -l`，不要用 `rg -c`（它數的是**行**，單行文件恆為 1）。
  - **破壞性檢驗（竄改後確認測試會紅）必須先證明自己真的改到了東西**：`assert 搜尋字串 in 內容`，或改完 read-back diff。
    引號層一多，shell 與目標檔案對 backslash 的認知就會錯開，replace 靜默 no-op 時**輸出完全沒有異狀**，
    於是竄改沒發生、測試照樣綠，被讀成「守衛有效」——這是本節前一條的觸發條件（亂碼／截斷）涵蓋不到的失敗模式。
  - **突變與還原要繞過建置快取**：Python 的 `__pycache__` 以原始檔 mtime（秒）＋大小判斷是否重編，同一秒內改成同樣長度的內容會沿用舊 `.pyc`——突變後照樣綠、還原後照樣紅（2026-09-29 Python 3.14.6 實測：`return 1`→`return 2` 在已有 `.pyc` 時照樣綠，清掉 `__pycache__` 後才紅；「還原後仍紅」是同日 verifier 重現的反方向）。突變與還原前後的重跑一律先 `rm -rf __pycache__`（或對應的快取目錄）——`python3 -B`／`PYTHONDONTWRITEBYTECODE=1` 只擋寫入、不擋讀取既有 `.pyc`，已有舊快取時是假修法（verifier 5/5 重現仍綠）。其他有增量建置快取的工具鏈同理，先確認它真的重編了。
    2026-11-27 Python 3.15.1 再重現：`touch -t` 固定在同一秒、改成同長度內容後仍讀到舊值，改成不同長度或不同秒就讀到新值；不 touch、連續寫兩次同長度內容，20 次裡 19 次讀到舊值；已有舊 `.pyc` 時只設 `PYTHONDONTWRITEBYTECODE=1` 仍讀到舊值，先清 `__pycache__` 再跑才正確。同日一次突變驗收照樣踩到：還原後的版本跑出假紅，第 1 輪突變結果作廢；第 2 輪先清 `__pycache__` 並設 `PYTHONDONTWRITEBYTECODE=1`，14 種突變重跑都是突變紅、還原綠。

  - **`claude -p` 的 `--allowedTools`／`--disallowedTools` 是可變長參數，會把後面的位置參數 prompt 吃掉**（`claude --help` 寫 `<tools...>`）：`claude -p --allowedTools Read "<prompt>"` 報 `Error: Input must be provided either through stdin or as a prompt argument when using --print`；`--disallowedTools` 另外把 prompt 的每個字當成 deny 規則警告（`Permission deny rule "…" matches no known tool`）。失敗訊息沒有提到旗標，看起來像 prompt 沒傳到。prompt 放在這兩個旗標之前、走 stdin（`echo … | claude -p …`、`<<<`）、旗標寫成 `--disallowedTools=Bash` 的等號形式，或在 prompt 前加 `--`，四種都正常（2026-11-14 Claude Code 2.1.325 各實跑一次）。沒有要餵 stdin 時加 `< /dev/null`，放在 `while read` 迴圈裡的 `claude -p` 會把迴圈的 stdin 讀走。

  - **squash merge 之後不要用 commit 數判「內容已進 main」**：`git log main..<branch> | wc -l` 對 squash 永遠非 0（原始 commit 不在 main 歷史裡）。要量的是 PR 的 MERGED 狀態或 `git diff main..<branch> -- <檔>` 為空。附帶：印出「全為 0 才刪」而下一行無條件 `git branch -D`，那個檢查沒有擋住任何東西——gate 要寫成 `&&` 或 `assert`（2026-09-12 踩過）。
  - **改寫歷史的 commit 會掉簽章**（2026-09-23 踩過）：`filter-branch`／`commit-tree` 改寫的 commit 掉簽章，推上去變 unverified。改訊息用 `rebase`／`commit --amend`（會照 `commit.gpgsign` 重簽），`commit-tree` 加 `-S`，`filter-branch`／`filter-repo` 後跑 `git rebase --rebase-merges --exec 'git commit --amend --no-edit -S' <base>` 補簽（漏 `--rebase-merges` 會壓平 merge；整段歷史被改寫時 `<base>` 換 `--root`），推前 `git log --format='%h %G?'` 確認無 `N`。

  **報出任何數字或訂任何門檻之前**（下面這些都在 2026-08-23 踩過；後續踩到的直接加進來，
不要在這裡記條數——那個數字每次新增都會腐爛一次）：
  - **管線之後的 `$?` 是最後一個指令的離開碼**，不是你在意的那個：`cmd | head` 拿到的是 `head` 的（恆為 0）。
    要單獨跑那個指令，或用 `${PIPESTATUS[0]}`（bash）／`$pipestatus[1]`（zsh）。`set -e` 同樣不管 pipeline
    中段（`bash -c 'set -e; false | tail -n1; echo reached'` 會印出 reached），當閘門的指令不要接 `| tail`。
    另外 push 後立刻 `gh pr checks <n> --watch`，check 尚未註冊時回「no checks reported」且 exit 0，`&&` 接的
    merge 就在 CI 跑完前按下去了（project-c 2026-09-04 事故觀察值，未在乾淨環境重現；gh help 只記載
    pending 為 exit 8）——先確認 check 已註冊再 watch，或改用 `gh run watch <run-id> --exit-status`。
    `<REPO>/global/shared/skills/create-pr/SKILL.md` §2.9 只留一句指向這裡。
  - **拿歷史資料列去推「現行設定會怎麼跑」**：那批列反映的是**寫入當時**的設定。要先查現行設定，
    設定換過的來源必須實打一次現行的那條路徑才算數。
  - **沿用別處量出來的門檻而不重量**：窗、cap、firing rate 都與該 pipeline 的節奏綁死。
    抄一個數字過來等於抄了它背後那次量測的前提。
  - **報「N 處」時要寫出搜尋鍵，並用形狀不同的第二把鍵交叉驗證**：同一條不變式通常有多種
    寫法，拿其中一種當網子會漏掉其餘——用 `localStorage.clear()` 掃殘留漏掉 `removeItem` 那份、
    用 `new QueryClient` 掃 provider 疊法漏掉只有 `MemoryRouter` 的 10 個檔。**取樣鍵選錯會讓
    「我掃過了」變成假的全稱句**。它與本清單「工具預設跳過某些目標」那條的差別：那條是工具
    騙你，這條是你自己選錯了網子。
  - **宣稱「這條路不可行／成本太高」之前先跑一次**：可行性估計與數字一樣要自證，而它通常更便宜——
    看到某個 lint 開關報 36 項就下結論「打開要配 20 幾條 ignore」，實際再加一個選項只剩 9 項，
    整條路是通的。**沒跑過的估計不該用來關掉一個選項。**
  - **`rg <欄位名>` 命中的是賦值點，不是值的來源**：讀到 `foo: bar` 那一行不等於讀懂了 `bar`
    怎麼來——**決定 `bar` 的那一行通常不含你搜的欄位名，所以不會出現在命中裡**（實例：
    `hasOtherOption: otherOption !== undefined` 命中，而同一個函式裡把它閘掉的
    `const otherOption = liftsOther ? … : undefined` 沒有）。要宣稱「這條路徑會產生 X」，
    跑那條路徑比往上讀更快也更準。
  - **拿「預設會跳過某些目標」的工具當成「我搜過了」的證據**：`rg` 預設不掃隱藏目錄，
    `.github/` 要另外抓（`rg --hidden` 或直接指定路徑）。這與
    `<REPO>/global/shared/rules/judgment.md` 第 3 條「殘留掃描」
    是同一件事的兩半：那條說要搜，這條說你的搜可能是假陰性。
  - **殘留掃描的排除清單只能排內容型目標**（記憶快照之類的資料）；**設定型**檔案（會被執行或讀取的
    `launch.json`、hook、workflow）即使與快照同目錄也不可排除——整個 `.claude/` 排掉會連指向已刪
    workspace 的 `launch.json` 一起蓋住。設定型用 `git ls-files <dir> | grep -E '\.(json|sh|toml|ya?ml)$'` 列出。
  - **量系統工具的行為要用絕對路徑**（2026-09-24 踩過）：量 `find -mtime` 門檻時，Claude Code 的 `find` 是包 bfs 的 function，整點取樣把「>48h」量成「>49h」。量系統工具行為用絕對路徑（`/usr/bin/find`，先 `type <cmd>` 確認），時間門檻的樣本取到邊界兩側的分鐘級。

✅ **正例**：dev server 一直回 400/503 → 先 `lsof -i :8787`，發現是另一個 clone 殘留的 mock-server 佔著 port，殺掉即復原，程式碼一行不用改。
❌ **反例**：反覆修改 API 呼叫端程式碼想解 503，兩小時後才發現打到的根本不是自己起的 server。

## 指令自己綁定目標（cwd 會漂）

`<REPO>/global/shared/rules/judgment.md` 第 11 條「指令自己綁定目標」的細節；判準留
在常駐區，**新踩到的工具寫進這裡**。

| 工具 | 綁定方式 | read-back |
|---|---|---|
| git | `git -C <絕對路徑> …` | `git -C <path> rev-parse --show-toplevel` |
| gh | `gh pr view <n> -R <owner/repo>`（`pr`／`issue`／`run` 都吃；`-R` 放子命令之後，理由見下方「gh 指令的 permission 形狀」） | 回應裡的 repo 欄位，或 `gh repo view <owner/repo> --json nameWithOwner`（**`repo view` 不吃 `-R`**，倉庫名走位置引數） |
| pnpm | `pnpm -C <路徑> …`（workspace 內另可 `--filter <pkg>`） | `pnpm -C <path> exec pwd` |
| rg／find | 路徑當引數傳，不要靠 cwd | 命中路徑本身 |

- **`cd X && a && b` 只保護到這一串**：換一行、換一個 Bash 呼叫、丟背景執行，都回到漂移狀態。
- **背景指令與跨 turn 的呼叫最容易中**：它們不繼承你上一個呼叫的 `cd`。
- **失敗長得像別的東西**：`gh` 在錯的 repo 下回「找不到 PR」，`exit 1` 會被讀成 CI 紅；
  `git status` 在錯的 repo 下回乾淨，會被讀成「改動已推上去」。兩者都不會有任何錯誤訊息說
  「你站錯地方了」。
- 對外或破壞性指令（push／merge／commit --amend／reset）做完一律 read-back 上表右欄那條，
  確認打到的是預期的 repo 與 commit，再回報。

### gh 指令的 permission 形狀

Claude Code 的 `Bash(gh pr merge:*)` 這類 allow 規則是**前綴比對**，複合指令要**每一段**都命中 allow 規則才放行（`$()` 裡的指令也算一段，量到的含 `$()` 案例全被擋）；沒命中就整串交給 auto mode 分類器，分類器預設 soft_deny 含「Merge Without Review」，量到的案例裡整串只要有 `pr merge`，同串的 `pr view`／`pr ready` 也一起被擋。2026-10-13～10-23 量到 1,046 次 gh 呼叫被擋 20 次，16 次是 `gh -R <owner/repo> pr merge …` 這種 `-R` 在子命令前的寫法（對不上 `gh pr merge` 前綴），其餘是 `&& … | tail` 串接與 `$(gh api …)`。

- `-R <owner/repo>` 放在子命令之後：`gh pr merge <n> -R <owner/repo> --squash -t "…"`。
- 寫入類指令（merge／ready／comment／create／edit／review／workflow run）一條一個 Bash 呼叫；要看結果另開一次 `gh pr view … -R <owner/repo>`。
- 唯讀指令可以接 `| head`／`| tail`／`| jq`（主力 Mac 的 allow 清單有這三個；本 repo 不管理 `settings.json`，別台機器先看自己的清單），不要接 `$()`。
- 回覆 PR 留言用 `gh pr comment <n> -R <owner/repo> --body "…"`，不用 `gh api -X POST …/replies`（`gh api` 讀寫不分，不在 allow 清單，見 `<REPO>/docs/install.md`）。

## 內嵌程式碼要驗到被嵌的那一層

判準在 `<REPO>/global/shared/rules/judgment.md` 第 5 條「驗到被嵌的那一層」；這裡是
細節 canonical，**新增的語言與檢查方式一律寫進這裡**（2026-08-23 從常駐區搬入）。

設定檔內嵌別的語言時——GitHub Actions 的 `run:`、Dockerfile 的 `RUN`、husky hook、YAML 裡的
jq 或 SQL——上層格式 parse 通過**不算**驗過被嵌的那一層。

- **shell**（Actions `run:`、Dockerfile `RUN`、husky hook）：把每個區塊抽出來跑 `bash -n`。
  純語法檢查，不會執行任何指令，可以放心對正式檔案跑。
- **jq**：沒有純語法模式。`jq -n '<program>'` 會**執行**程式，而且缺 `--arg` 時以 exit 3 假紅——
  與真的語法錯同一個離開碼，分不出來。所以 jq 這層跑不了語法檢查，要明說未驗。
- 其他跑不了的：明說那一層未驗，不要用「上層 parse 過了」含混帶過。

失敗現場（2026-08-23）：YAML parse 過、測試全綠、CI 也綠，而那個 workflow 每天 cron 都是
bash syntax error，六條告警全滅。project-c 的 workflows bash 區塊已加常設守衛，
缺口剩 Dockerfile／husky／jq 與其他 repo。

## Bash 覆蓋沒有保護（Write 工具有）

`cat > file`、`>` 重導向與整檔重寫都是覆蓋。Write 工具會擋「沒讀過就覆蓋」；**Bash 不會，
目標存在與否不會有任何提示**，寫之前先 `test -e`／`ls` 確認目標不存在。事後靠 `git status`
顯示 `M` 才發現，代表已經賭過一次。（harness 已內建「覆蓋或刪除前先看目標」，
常駐區不再重複，只剩這個 Bash 專屬缺口值得記。）

失敗現場：`cat > x.test.ts` 蓋掉既有 9 條測試，總數從 131 變 133 讓它看起來像「多了兩條」。

## Windows 對照

`lsof` 在 Windows 沒有；改用 `Get-NetTCPConnection -LocalPort <port> | Select-Object OwningProcess` 再 `Get-Process -Id`。shell quoting 的坑同樣存在，只是主角換成 PowerShell 的 backtick 逸出與 `@'...'@` here-string。
