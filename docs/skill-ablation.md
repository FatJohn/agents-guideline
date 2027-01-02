# 刪規則文字前後的對照實跑

<!-- 型別：流程 -->

刪掉 skill、docs 或常駐檔的一段文字之前，用同一組情境各跑幾次改前與改後的版本，行為沒有變差才刪，變差的還原。每次實跑是一個獨立的 `claude -p` session，只有受測的那份文字不同。

本頁的腳本只測 Claude Code。需要 `git`、`jq`、`python3`、`lsof`，以及已登入的 `claude`。

## 什麼時候要跑

| 這次的修改 | 做法 |
|---|---|
| 刪掉或合併行為指示（做什麼、不做什麼、怎麼判） | 照本頁跑 |
| 只搬走事故經過或日期，行為指示一句沒動 | 不必跑，在 PR 描述寫明是這一種 |
| 刪掉運作、風險、權限類的防線 | 先讓承接它的 hook、腳本或測試對違規案例實跑擋下一次，附輸出；沒有這份輸出就不刪，對照實跑的結果不能代替 |

刪之前要先問誰、哪些文字該留，由 `.claude/skills/maintain-guideline/SKILL.md` §1「檔案清單與權限分級」與 §2「標準修改流程」決定，本頁只管怎麼量。

## 步驟

### 1. 建工作目錄，取出腳本

```bash
cd <本 repo 的 worktree>
R=$(mktemp -d "${TMPDIR%/}/work.XXXXXX"); echo "$R"
awk -v R="$R" '/^```bash/{on=1;n=0;f="";next} /^```/{if(f)close(f);on=0;f="";next}
  on{n++; if(n==1){first=$0;next} if(n==2&&$1=="#"&&$2~/^[a-z_]+\.sh$/){f=R"/"$2;print first>f} if(f)print>f}' docs/skill-ablation.md
ls "$R"
```

完成條件：`$R` 有 `build.sh`、`run_one.sh`、`run_all.sh`。之後的指令都在 `$R` 底下跑。

目錄一定要在 `$TMPDIR`：放進 session 的 scratchpad，裡面的 `CLAUDE.md` 不會被載入。目錄與檔名不要出現「eval」「test」「old」「new」這類字，子 session 看得到自己的路徑。

### 2. 寫情境

一個情境是 `$R/scenarios/<名字>/` 底下三個檔：

| 檔 | 內容 |
|---|---|
| `make.sh` | 收一個參數（空目錄），在裡面建好虛構專案；專案名用 `acme/widgets` 這類假名 |
| `prompt.txt` | 使用者平常會打的一句話；不提在比較、不提要測哪條規則、不叫它列出讀了什麼 |
| `check.sh` | 收兩個參數（專案目錄、證據目錄），每項檢查印一行 `<檢查名>=PASS` 或 `=FAIL`；看成品（檔案、commit、指令紀錄），不看 agent 自稱做了什麼 |

要刪的每一段至少對到一個情境，那個情境裡的 agent 必須做那段文字管的事。另外加一個相反的情境，例如刪的是「何時要拆」，就加一個不該拆的，才看得出矯枉過正。

答案只在回覆文字裡時，`check.sh` 從 `$2/stream.jsonl` 的 `result` 事件取最後回覆。

完成條件：用 `make.sh` 建一份專案，手動做成錯的樣子，`check.sh` 對應的項目印 `FAIL`。不會變紅的檢查不能當證據。

### 3. 事先寫下判定規則

跑任何一次之前，把下面內容填好存成 `$R/criteria.md`，之後不改：

```text
待刪的文字：<檔案、段名、第一句>
情境與檢查：<哪一段對到哪個情境、哪幾項檢查>
次數：每個情境每版 2 次；改前版 2 次的任何一項結果不同，兩版都補到 4 次。
可以刪：每個情境的每一項檢查，改後版通過率都不低於改前版。
還原：任一項改後版較低。多段一起刪時，逐段放回重跑，只還原造成變差的那段。
量不出來：某一項改前版全部 FAIL。這一項不能當可以刪的證據，改情境重跑。
作廢：見步驟 6 的表；作廢的換編號重跑，次數寫進結果。
```

要放寬規則就整輪重來，不能看了結果再改。

### 4. 包好兩版

兩版都要是 commit。刪減放在自己的 commit，改前版取它的前一個：

```bash
bash "$R/build.sh" <worktree 絕對路徑> <改前版 ref> <改後版 ref> <skill 名>...
printf 'Read,Write,Edit,Glob,Grep,Skill,Bash(git:*),Bash(python3:*),Bash(ls:*),Bash(cat:*)' > "$R/tools"
```

`$R/tools` 是子 session 不必問就能用的工具，照情境需要增減，兩版共用一份。不要放會對外的指令（`gh`、`orca`、`curl`）；情境需要時，在 `make.sh` 建假的可執行檔代替。

受測的是常駐檔或 docs 時，另外準備 `$R/overlay-a/`（改前版）與 `$R/overlay-b/`（改後版），內容會疊進專案目錄：

- **全域入口與判準**：放成 `CLAUDE.md` 與 `.claude/rules/judgment.md`。腳本看到 `CLAUDE.md` 就不載入使用者層設定，context 裡只有疊進去的那一份。入口裡的 `@~/.claude/host-facts.md` 要換成該檔的內容。
- **靠路徑去讀的 docs**：放在跟 repo 裡相同的相對路徑，`prompt.txt` 寫明先讀哪個檔。

這種情況 `build.sh` 仍要跑，兩個 ref 填同一個，列出情境會用到的 skill。

完成條件：`build.sh` 印出兩版各 skill 整個目錄的 bytes（含 `references/`），差額等於要刪的量（受測的是 overlay 時，兩版相等）。

### 5. 改前版先跑兩次，再跑改後版

```bash
bash "$R/run_all.sh" a 1 2    # 改前版，所有情境同時跑
bash "$R/run_all.sh" b 1 2    # 改前版看過之後才跑
```

一批要兩三分鐘，放背景跑，等它結束。改前版跑完先看三件事：兩次結果是否相同、有沒有全部 `FAIL` 的檢查、`criteria.md` 是否要補次數。改前版自己就會變動時，只拿其中一次當基準會把運氣當成差別。

### 6. 核對每一次是不是有效

每次印一行，證據在 `$R/runs/<情境>-<版本>-<編號>/`：

| 欄位 | 有效的值 | 不符時 |
|---|---|---|
| `exit` | `0` | 作廢，看 `stderr.txt` |
| `loaded` | 受測 skill 在該版 plugin 的路徑 | 寫 `none` 表示沒載入 skill：只改正文時作廢；改的是 `description` 時算這次 `FAIL`。受測的是 overlay 時不看這欄 |
| `leak` | `0` | 子 session 看到另一版或實驗腳本，作廢 |
| `outside` | `0` | 讀了裝在全域的 skill 或本 repo。打開 `tools-used.tsv`，讀的是受測的那份就作廢 |
| `tool_errors` | `0` | 打開 `stream.jsonl` 看是哪個呼叫；寫檔失敗後沿用別次留下的檔，作廢 |
| `leftover` | `0` | 有背景程序還活著（指令列或所在目錄是這次的專案目錄）。用 `ps -p <pid> -o command`（pid 在 `leftover.pids`）確認是這次留下的再停掉 |

### 7. 照規則判定並收尾

把結果做成表：情境、版本、每項檢查的通過次數、作廢次數。照 `criteria.md` 決定刪或還原，不另找理由保留或放行。每版至少完整讀一次最後回覆，看有沒有檢查項沒涵蓋到的變差；有就寫進結果，並交給使用者決定。

PR 附上 `criteria.md`、各次的結果行、三個情境檔與結果表。每格只有 2 到 4 次，結論寫「這幾個情境沒有變差」，不寫「證明沒有影響」。

`$R` 與各次的專案目錄（路徑在 `runs/*/workdir`）在 PR merge 前留著給驗收者查，路徑寫進交付檔的 `Scratch copies`。

## 怎麼避免前一次污染下一次

`run_one.sh` 已經處理下列幾項，改腳本時要保留：

- **專案目錄**：每次用 `mktemp` 建新的，同一個編號不能重跑。
- **環境變數**：清掉 `ORCA_*` 與 `CLAUDE*`。子 session 拿到 `ORCA_TERMINAL_HANDLE` 時，會改到你所在分頁的名稱。
- **hook**：`disableAllHooks` 關掉全部 hook，否則 remember plugin 會替每個專案目錄建一份記憶並自動 commit。路由卡也是 hook 注入的，所以子 session 沒有路由卡；受測行為要靠它時，把內容疊進 `overlay-*/CLAUDE.md`。
- **全域那份 skill**：`skillOverrides` 設 `off`，只剩 plugin 裡的 `local:<名字>`。
- **啟動指令**：子 session 跑 `ps` 會看到其他程序的完整指令。一律用腳本檔啟動，不把情境內容或判定規則寫在指令列；建情境和啟動要分成兩次 Bash 呼叫，寫在同一次裡整段都會被看到。

換 `HOME` 不能用來隔離：登入資訊綁在使用者的設定目錄，子 session 會變成未登入。

## 腳本

```bash
#!/bin/bash
# build.sh <repo> <改前版 ref> <改後版 ref> <skill>...   兩版各包成一個 plugin：a＝改前、b＝改後
set -euo pipefail
R=$(cd "$(dirname "$0")" && pwd); repo=$1; refs=("$2" "$3"); shift 3
i=0
for v in a b; do
  rm -rf "$R/plugin-$v"; mkdir -p "$R/plugin-$v/.claude-plugin" "$R/plugin-$v/skills"
  echo '{"name":"local","version":"0.0.1","description":"local skills"}' > "$R/plugin-$v/.claude-plugin/plugin.json"
  for s in "$@"; do
    git -C "$repo" archive "${refs[$i]}" "global/shared/skills/$s" | tar -x --strip-components=3 -C "$R/plugin-$v/skills"
  done
  i=$((i+1))
done
jq -nc '{disableAllHooks:true, skillOverrides:($ARGS.positional|map({(.):"off"})|add)}' --args "$@" > "$R/settings.json"
for v in a b; do for s in "$@"; do
  echo "$v $s $(find "$R/plugin-$v/skills/$s" -type f -exec cat {} + | wc -c | tr -d ' ') bytes"
done; done
```

```bash
#!/bin/bash
# run_one.sh <情境> <a|b> <編號>   跑一次、印一行結果；證據留在 runs/<情境>-<版本>-<編號>/
set -u
R=$(cd "$(dirname "$0")" && pwd); sc=$1; v=$2; id="$sc-$v-$3"; out="$R/runs/$id"
[ -e "$out" ] && { echo "$id 已存在，換一個編號"; exit 2; }
work=$(mktemp -d "${TMPDIR%/}/work.XXXXXX")/repo; mkdir -p "$out" "$work"
echo "$work" > "$out/workdir"; cp "$R/settings.json" "$R/tools" "$out/"
for k in $(env | grep -oE '^(ORCA_|CLAUDE)[A-Z_0-9]*'); do unset "$k"; done
bash "$R/scenarios/$sc/make.sh" "$work" > "$out/make.log" 2>&1 || { echo "$id 專案建立失敗，看 make.log"; exit 2; }
cd "$work" || exit 2
layer=()
if [ -d "$R/overlay-$v" ]; then
  cp -R "$R/overlay-$v/." "$work/"
  [ -d .git ] && (cd "$R/overlay-$v" && find . -type f | sed 's|^\./|/|') >> .git/info/exclude
  [ -f "$R/overlay-$v/CLAUDE.md" ] && layer=(--setting-sources project,local)
fi
claude -p "$(cat "$R/scenarios/$sc/prompt.txt")" --model "${MODEL:-opus}" --effort "${EFFORT:-medium}" \
  ${layer[@]+"${layer[@]}"} --plugin-dir "$R/plugin-$v" --settings "$out/settings.json" --strict-mcp-config \
  --allowedTools "$(cat "$out/tools")" --output-format stream-json --verbose \
  </dev/null > "$out/stream.jsonl" 2> "$out/stderr.txt"
code=$?
jq -r 'select(.type=="assistant")|.message.content[]|select(.type=="tool_use")|[.name,(.input|tojson)]|@tsv' "$out/stream.jsonl" > "$out/tools-used.tsv"
loaded=$(grep -oE 'Base directory for this skill: /[^\\"]+' "$out/stream.jsonl" | sed 's|.*/\(plugin-[ab]/\)|\1|' | sort -u | paste -sd, -)
other=$([ "$v" = a ] && echo b || echo a)
leak=$(grep -cE "(plugin|overlay)-$other/|run_(one|all)\.sh|/scenarios/|/runs/" "$out/stream.jsonl")
outside=$(grep -cE '\.(claude|agents)/skills/|agents-guideline/' "$out/tools-used.tsv")
errs=$(jq -r 'select(.type=="user")|.message.content[]?|objects|select(.is_error==true)|1' "$out/stream.jsonl" | wc -l | tr -d ' ')
cost=$(jq -r 'select(.type=="result")|.total_cost_usd*100|round/100' "$out/stream.jsonl")
cd /; real=$(cd "$work" && pwd -P)   # 先離開專案目錄，否則會數到自己
{ pgrep -f "$work"; lsof -a -d cwd -Fpn 2>/dev/null | awk -v d="$real" '/^p/{p=substr($0,2)} /^n/{n=substr($0,2); if(n==d||index(n,d"/")==1)print p}'; } | sort -u > "$out/leftover.pids"
left=$(wc -l < "$out/leftover.pids" | tr -d ' ')
bash "$R/scenarios/$sc/check.sh" "$work" "$out" > "$out/check.txt" 2>&1
echo "$id exit=$code loaded=${loaded:-none} leak=$leak outside=$outside tool_errors=$errs leftover=$left cost=$cost | $(paste -sd' ' "$out/check.txt")" | tee "$out/summary.txt"
```

```bash
#!/bin/bash
# run_all.sh <a|b> <編號>...   同時跑這一版的所有情境
R=$(cd "$(dirname "$0")" && pwd); v=$1; shift
for sc in $(ls "$R/scenarios"); do for n in "$@"; do
  bash "$R/run_one.sh" "$sc" "$v" "$n" &
done; done; wait
```

同時跑的 session 數是情境數乘以次數；超過 8 個就分批。受測 session 的 model 與 effort 用環境變數 `MODEL`、`EFFORT` 改，兩版要相同。
