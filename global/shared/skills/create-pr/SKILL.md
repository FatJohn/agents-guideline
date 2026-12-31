---
name: create-pr
description: Use when the user wants to create a Pull Request from the current branch, in any wording or language that asks to open a PR or send the branch for review (e.g. 「開 PR」, "open a pull request"). Also trigger on implicit ship-it cues (e.g. 「可以開了」, "ship it") when the current branch is clearly diverged from its base branch.
allowed-tools: Bash(git:*), Bash(gh:*), Bash(find:*), Bash(ls:*), Bash(test:*), Bash(grep:*), Bash(sed:*), Bash(wc:*), Bash(cd:*), Bash(echo:*), Bash(mktemp:*), Bash(cat:*), Bash(rm:*), Read
---

# Create PR

先偵測 repo 的 base branch 與 PR template 再生成。**PR 標題與描述預設使用繁體中文台灣用語（技術名詞與程式碼識別字保留原文），標題採一句摘要主題、不用 Conventional Commits 或任何 prefix；repo 規定或既有慣例不同時以 repo 為準，判法見 2.2。**

## 1. 核心原則

**描述的粒度是「功能概念」而非「class/method」**——reviewer 需要理解的是設計意圖和實作方向，細節應該自己看 code。

**每個描述條目回答「做了什麼 + 為什麼」**：

```
Bad -- 只有 what：
- 新增 DailyAnimationPhase enum

Good -- what + why：
- 引入 DailyAnimationPhase enum 以狀態機模式管理動畫流程，
  將原本難以追蹤的多階段動畫拆分為明確的 challenge/reward 兩個階段

Bad -- 逐一列出每個 class：
- ImageUploadJob: 提取 _createDio() 私有方法
- ImageUploadJob: 提取 _performUpload() 私有方法

Good -- 同一概念的變更聚合描述：
- 重構 ImageUploadJob 上傳邏輯，提取私有方法並優化重試機制，
  解決原本過長的 execute() 方法難以閱讀和測試的問題
```

**有明確主軸時，融合敘述而非分區**：PR 圍繞單一主軸（實作某功能、修某 bug）時，順手做的重構、修補、附帶調整作為實作細節融入主敘述條目，**不要**獨立為 Refactoring／Bugfixes 區塊，否則 reviewer 會誤以為那些是與主題無關的副作用。

只有變更彼此並列、沒有共同主軸（例如雜項修補 PR）時，才在 `## 主要變更` 之下以 `###` 分區（Features／Bugfixes／Refactoring／Breaking Changes），分類以目的為準：新功能 → Features；修 bug → Bugfixes；行為不變的品質改善 → Refactoring；其他模組要改 code 才能運作 → Breaking Changes。只寫有內容的分區，不寫「無破壞性變更」這種佔位句。

**篇幅隨變更規模縮放**：小 PR 只需 Summary＋少數條目；大 PR 才展開完整段落。判準：拿掉某段不會讓 reviewer 變慢，就拿掉。

**明寫 trade-off 與刻意不做的事**：如果實作中做了取捨（「考慮過 X 但決定不做，因為 Y」）或刻意 deferred 某範圍，在 body 中明說，避免 reviewer 誤以為是遺漏。重要功能移除要在 Summary 說明。

**忽略不影響邏輯的變更**：生成檔案（lock files、`*.g.dart`／`*.freezed.dart` 等 codegen 產物、build 輸出）、純格式化、單純的 import 重排等，不寫進描述。條目不列檔案路徑；設定檔（`pubspec.yaml`／`package.json`）與整個模組的新增或移除例外。

## 2. 流程

### 2.1 確認 PR 目的

使用者有給 PR 目的就以它為主軸串連所有變更；沒有就從 diff 推斷。

建議使用者在開 PR 前先跑該 repo 的檢查慣例（lint / type-check / test，或專案自帶的 pre-commit skill）；本 skill 不主動代跑，避免重複工作。repo 文件把測試、lint 或 code review 通過列為開 PR 的前置條件時，這段「不代跑」不適用：開 PR 前先確認那些閘門已通過並附證據（測試與 lint 附實跑輸出，code review 附 review 紀錄或結果連結），未通過或拿不出證據就不開、回報缺哪一項。

### 2.2 偵測 repo 慣例

```bash
# (a) base branch：使用者指定則優先，否則取 origin 的 HEAD
BASE="$(git symbolic-ref --short refs/remotes/origin/HEAD 2>/dev/null | sed 's@^origin/@@')"
test -n "$BASE" || BASE="$(gh repo view --json defaultBranchRef -q .defaultBranchRef.name)"

# (b) PR template：GitHub 只認 repo 根、docs/、.github/，檔名大小寫不敏感。
# 必須先切到 repo 根，從子目錄跑會 0 筆命中；目錄不存在時 find 回非 0，以 stdout 有無輸出為準
cd "$(git rev-parse --show-toplevel)"
find .github docs . -maxdepth 1 -iname 'pull_request_template*' 2>/dev/null
```

使用者指定 base 時，先確認名稱只含 `[a-zA-Z0-9._/-]` 且 `git rev-parse --verify "origin/$BASE"` 成功，任一失敗就停手。

template 偵測結果：

- **命中一個檔案** → 以它為 body 骨架（見 2.6）。
- **命中目錄**（多 template 目錄名不帶副檔名，跟無副檔名的單一 template 檔長得一樣，用 `test -d` 分辨）→ `ls` 出裡面的檔案請使用者選一份。
- **命中多筆** → 列清單（目錄內的檔案一併展開）請使用者選，不要自己挑。
- **沒命中** → 用 2.6 的內建骨架，不必問使用者。

**repo 規定與既有慣例**：標題／描述的語言與格式、是否一律先開 draft、開 PR 前要過的檢查、merge 與 review 流程，repo 有規定時以 repo 為準。依序判斷：

1. repo 文件（`AGENTS.md`／`CLAUDE.md`／`CONTRIBUTING.md`／PR template）有明文就照明文。
2. 只有標題／描述的語言與格式在沒明文時看既有慣例（其餘三件文件沒寫就用預設）：

   ```bash
   gh pr list --state merged -L 10 --json title,author -q '.[] | select(.author.is_bot | not) | .title'
   ```

   排除 bot 後過半是英文就用英文，其中過半是 Conventional Commits 就跟隨該格式，否則照多數的寫法；過半是中文就用中文；不足 3 筆或看不出多數視為無慣例。描述語言跟標題同語言，repo 文件另有規定時照文件。
3. 都沒有 → 照開頭的預設。
4. 使用者當下明確要求的語言或格式永遠最優先。

### 2.3 取得 diff

`$BASE` 不會跨 Bash 呼叫保留：把 2.2 的偵測與後續用到 `$BASE` 的指令併進同一次呼叫，或每次重新取。以 remote 上的 base 比較（本地同名 branch 可能過時或不存在）：

```bash
git diff "origin/$BASE"...HEAD
git diff --name-only "origin/$BASE"...HEAD
```

### 2.4 分析與分類

從 diff 識別功能概念層級的變更，依 §1 判斷有無主軸。

### 2.5 生成 Summary 與 Title

Summary 幾句話讓 reviewer 知道做了什麼、為什麼；Title 照 2.2。

### 2.6 組裝 PR Body

- **repo 有 PR template**：以 template 為骨架填入；不適用的段落保留標題、填「N/A」或簡短說明，不要整段刪除。
- **無 template**：固定三段永遠寫：

  ```markdown
  ## Summary
  （幾句話：做了什麼、為什麼）

  ## 主要變更
  （條列，每條 what + why；並列無主軸時在此段下用 ### 分區，見 §1）

  ## Verification
  （只列「實際執行過」的指令與關鍵輸出，例如「flutter test: 21/21 passed」
   「tsc --noEmit: clean」。沒跑過任何驗證就誠實寫「未執行自動驗證」，
   不得寫「測試通過」之類無憑據的空話。
   最後一行固定是驗收戳記，見下方「驗收戳記」。）
  ```

  其餘段落**符合觸發條件才加**：

  | 選配段 | 觸發條件 | 內容 |
  |--------|----------|------|
  | `## 畫面` | 任何 UI 可見的變更 | 截圖或錄影，用 `gh` 的 `--attach` 上傳（見 2.7「附圖」）；前後對照用兩欄 table 並排 before／after |
  | `## 請重點看` | `git diff --name-only "origin/$BASE"...HEAD \| wc -l` 大於 10（未達時作者想指路也可加） | 希望 reviewer 花時間的地方，以及可略過的部分 |
  | `## 怎麼驗` | 需要 reviewer 手動確認的行為（UI 流程、跨系統整合） | reviewer 自己重現的操作路徑。與 `## Verification` 的分工：那段是「我跑了什麼」，這段是「你要怎麼確認」 |
  | `## 設計決策` | 有 trade-off 或刻意 deferred 的範圍 | 「考慮過 X 但選 Y，因為 Z」 |
  | `## 注意事項` | 有 migration、feature flag、新環境變數，或需手動執行的部署步驟 | 用 `> [!WARNING]` 等 alert 語法標示 |
  | `## Related` | 有關聯 issue、跨 repo 配套 PR，或 deploy preview | `Closes #123` 只在 base 是該 repo 預設分支時生效（其他 base 時 GitHub 忽略關鍵字，但 `#123` 仍渲染成連結，看起來像有效），那時改寫 `Ref #123`；跨 repo PR 附連結與建議合併順序 |

  沒觸發的選配段整段不出現，不留空標題或「N/A」。觸發很多時只保留 reviewer 必須單獨看到的段落（`## 注意事項` 一律保留），其餘併進 `## 主要變更`。

- **驗收戳記**：每個 PR 都寫一行，不因沒做 fresh 驗收而省略。無 template 時放 `## Verification` 最後一行；有 template 時放 template 的驗證／測試段最後一行，沒有這類段就放 body 最後一行（repo 文件另有規定照 2.2 第 1 點）。格式固定，二選一：

  ```text
  Fresh-verification: <角色> <判定> @<受驗 SHA> +<n> <結案方式>; <下一筆>…
  Fresh-verification: 無 fresh 驗收 — <原因>
  ```

  - 不手算：在 PR branch 跑本 skill 的 `scripts/fresh_stamp.py`（安裝在 `~/.claude/skills/create-pr/` 或 `~/.agents/skills/create-pr/`）：`python3 <skill 目錄>/scripts/fresh_stamp.py [-C <repo>] --base "origin/$BASE" -e <角色> <判定> <受驗狀態> [<結案方式>] [-e …]`，印出的整行照貼；沒做 fresh 驗收改給 `--none '<原因>'`。
  - 一個 `-e`＝一次派出的 fresh-context 驗收，依派出順序給，delta 輪另給一個；主對話自己跑的檢查不算，寫在上面的指令列。`<角色>`：`verifier`、`code-review`（執行 code-review 的 fresh subagent）、Codex 的 `reviewer`／`sol_verifier`。
  - `<判定>`：verifier 類寫判定卡第一行的狀態；code-review 類寫 `findings=<件數>`。`<受驗狀態>`：verifier 類照抄判定卡的「受驗狀態」（帶 `+指紋` 時保留）；code-review 類寫派出當下的 `git rev-parse HEAD`。
  - `<結案方式>`：受驗後的 commit 照判定卡分流由 controller 修正、以確定性檢查結案的給 `機械結案`；其後又派了 delta 的給 `delta`；都不是就不給。腳本算受驗後、還不在 base 上的 commit 數 `+<n>`，rebase 到較新 base 帶進來的不算。起點是受驗 SHA 在 PR branch 上的對應位置：受驗 SHA 已在 base 上時是 PR branch 從 base 分出來的那一點（兩者沒有共同歷史就算對不到）；不在 base 上、還在 PR branch 的歷史裡就是它本身；被 rebase 改寫而不在時，把受驗 SHA 為止屬於 PR 的 commit 依序和 PR branch 開頭同樣個數的 commit 逐一配對，每一對都要 `git patch-id --verbatim` 相同（比改動行連同前後文與空白，不比行號），且新的 commit 等於把舊的 commit 無衝突套到新 parent 上的結果（`git merge-tree`），對到的最後一個底下也要正好是這些 commit，全部成立才取它；任一對不成立（例如 rebase 時解過衝突，即使不是受驗 SHA 那一個；空 commit 與 merge commit 沒有 patch-id，一律算不成立）就算對不到。帶指紋時再從對應位置之後找第一個與對應位置的 diff 等於指紋的 commit 當起點，diff 的旗標與 verifier 合約取受驗狀態的指令相同（`--binary --no-ext-diff --no-textconv --src-prefix=a/ --dst-prefix=b/`，路徑前綴固定，不隨使用者的 `diff.mnemonicPrefix` 等前綴設定改變）。對不到、或帶指紋卻找不到時，從 `+` 前的 SHA 算，rebase 之後就是 PR 的 commit 全部算進去。`+0` 一律印 `無後續`，有 commit 而沒給結案方式印 `未驗收`。
  - 整行自成一行、以 `Fresh-verification: ` 開頭，不加反引號、粗體或清單符號，下面的查詢才對得到行首。
  - 查詢：`gh pr list -R <owner/repo> --state all -L 200 --search '"Fresh-verification" in:body' --json number,body --jq '.[] | .number as $n | .body | split("\n")[] | "#\($n) \(.)"' | rg '^#\d+ Fresh-verification: '`；單一 PR 用 `gh pr view <n> -R <owner/repo> --json body -q .body | rg '^Fresh-verification: '`；只看沒驗或驗後有改動的，再接 `| rg '無 fresh 驗收|未驗收'`。
- alert 語法只用在 reviewer 絕不能錯過的事。
- 長輸出（完整 test log、大量檔案清單）用 `<details><summary>完整測試輸出</summary>` 摺疊：證據留著，但不佔版面。
- **不要自己加 checklist**（`- [ ] 已加測試`）：會被無腦全勾。repo template 自帶的 checklist 照填。

### 2.7 確認並建立 PR

1. 已授權開這個 PR 時（使用者在本 session 明說，或 brief 授權段列了開 PR，見 `<REPO>/global/shared/skills/worktree-session/SKILL.md` §2「授權」），不預覽、不再問，直接執行。例外：授權只列開 PR、沒列 push feature branch，而 branch 有還沒推上去的 commit 時，先照 `<REPO>/global/shared/skills/handoff/SKILL.md` §5「決策題分流」出 push 的授權題，同意前不跑下面的 `git push`。
2. 其餘情況展示 Title、Base Branch、PR Body 完整預覽，取得使用者明確同意後才執行。
3. repo 規定一律先開 draft 時加 `--draft`；沒規定時預設 ready。

```bash
git push -u origin HEAD

# body 走暫存檔，避免多行字串轉義問題
PR_BODY_FILE="$(mktemp)"
cat > "$PR_BODY_FILE" << 'PR_BODY_EOF'
（實際的 PR body 內容）
PR_BODY_EOF
gh pr create --title "（實際的 PR title）" --base "$BASE" --body-file "$PR_BODY_FILE"
rm -f "$PR_BODY_FILE"
```

**附圖**：圖片與影片一律用 `gh` 上傳，不開瀏覽器。body 檔改寫在圖片所在的目錄，內文要放圖的位置寫 `![替代文字](./before.png)`，`gh pr create` 對每個檔加一個 `--attach`；`gh` 會把內文的路徑換成上傳後的網址，內文沒引用的檔附在最後：

```bash
gh pr create --title "（實際的 PR title）" --base "$BASE" --body-file "<圖片目錄>/body.md" \
  --attach "<圖片目錄>/before.png" --attach "<圖片目錄>/after.png"
```

PR 已經開了用 `gh pr edit <n> -R <owner/repo>`，留言用 `gh pr comment <n> -R <owner/repo>`，`--body-file` 與 `--attach` 的用法相同。部分檔案上傳失敗時 PR 照樣建立、指令回非 0：不重跑 create，用 `gh pr edit` 帶同一份 body 檔並重新 `--attach` 全部檔案（只帶失敗的那張，其他圖的網址會被本機路徑蓋掉）。上傳的圖沒有刪除的指令，公開 repo 的圖任何人都看得到，上傳前先看過圖裡有沒有不能公開的內容。`gh pr create --help` 沒列 `--attach` 時，請使用者升級 `gh`。

4. 輸出 PR URL 後停下回報，**預設不等 CI、不等 bot review、不問「CI 全綠後是否直接 merge」**。使用者說「merge」就照 2.8、2.9 merge（還在跑的 check 會等完再送）；明說「等 review 處理完」才等 review。repo 規定 review 流程（例如 draft → bot review → ready）時照規定開，回報指出下一步，但不自動掛著等。merge 指令只限這個 PR（全域邊界 3）。

### 2.8 merge 時的標題覆寫

`gh pr merge --squash` 預設拿 PR title 當 commit 標題，與 `~/.claude/skills/git-commit/SKILL.md` 的英文 Conventional Commits 衝突，所以 squash merge 一律用 `-t` 覆寫：

```bash
gh pr merge <n> -R <owner/repo> --squash -t "type(scope): 英文描述 (#<n>)"
```

漏掉的後果：合併後的歷史第一行從此是中文、無 type prefix，事後只能重寫共享歷史。

不加 `-t` 的例外（PR title 已合格且 repo 文件規定不覆寫，如 release-please 的 Release PR；或 PR title 已照 2.2 跟隨英文 Conventional Commits 慣例）見 git-commit「squash merge」段的「不算違規」。

不加 `--delete-branch`：stacked 在其上的 PR 會被自動關閉且無法 reopen（`<REPO>/docs/lessons-archive.md` 2026-07-08）；遠端分支留給 repo 的自動清理或使用者自己刪。merge 指令單獨一個 Bash 呼叫、`-R` 放子命令之後（`<REPO>/docs/debug-environment-first.md`「gh 指令的 permission 形狀」）。

送 merge 前照 2.9 確認 PR 當下可以 merge，不先送一次讓 branch policy 拒絕。merge 後 `gh pr view <n> -R <owner/repo> --json state,mergeCommit` read-back 一次即結束，不等 main 上的 run。

### 2.9 送 merge 前先確認可以 merge

使用者放行 merge 後（或 worktree-session「條件式 merge」的 `merge-gate.py` exit 0 後），先單獨跑一次：

```bash
gh pr view <n> -R <owner/repo> --json mergeStateStatus,isDraft,headRefOid
```

依 `mergeStateStatus` 決定，merge 指令一律帶 `--match-head-commit <headRefOid>`，head 在這之後變了 GitHub 會拒絕：

| 值 | GitHub 的定義 | 怎麼做 |
|---|---|---|
| `CLEAN`、`HAS_HOOKS` | 可 merge，commit status 通過 | 送 merge |
| `BLOCKED`、`UNSTABLE` | 被擋；可 merge 但 commit status 沒通過 | `gh pr checks <n> -R <owner/repo> --json name,bucket` 看：有 `pending` 就在背景跑 `gh pr checks <n> -R <owner/repo> --watch`（剛 push 完先確認 check 已註冊；不接 `\| tail`，見 `<REPO>/docs/debug-environment-first.md`「管線之後的 `$?`」），跑完回到本節開頭重讀，從第一次讀到 pending 起等滿 60 分還沒跑完就回報；印 `no checks reported` 時隔一分鐘再查一次，仍沒有就當作沒有 check、照「沒有 `pending` 也沒有失敗」那句處理；有 `fail` 或 `cancel` 不送，回報失敗的 check 名稱；沒有 `pending` 也沒有失敗卻還是這兩個值（例如還缺核准的 review），不送，回報 `mergeStateStatus` 原值 |
| `BEHIND` | head 落後 base | 照 2.10 把 base merge 進來、push，回到本節開頭（新 head 會重跑 CI） |
| `DIRTY` | 有衝突，產生不了 merge commit | 照 2.10 merge base 並解衝突、跑 repo 的檢查、push；解衝突的內容使用者還沒看過，回報後等使用者再放行，這輪不送 |
| `UNKNOWN` | GitHub 還在算 | 隔 10 秒重讀，3 次仍是 `UNKNOWN` 就回報 |
| `DRAFT` 或 `isDraft` 是 `true` | draft | 不送；轉 ready 是另一個動作，回報 |

用 `--rebase` merge 時，讀到 `CLEAN`／`HAS_HOOKS` 之後再查一次能不能 rebase（2.10 解過衝突的 branch 常常不行；`UNKNOWN` 時讀到的值不可靠）：`gh api graphql -f query='query{repository(owner:"<owner>",name:"<repo>"){pullRequest(number:<n>){canBeRebased}}}' --jq .data.repository.pullRequest.canBeRebased`；`false` 時 repo 允許 merge commit 就改用 `--merge`，不允許就照 2.10 最後一段問使用者。

等待只等 check 跑完；check 失敗、缺 review、要改寫歷史都不在使用者放行的 merge 裡，回報交還，不自己修完再送。使用者明說「綠了再 merge」時照本節做就是。條件式 merge 等過任何東西之後要先重跑 `merge-gate.py`，見 worktree-session「條件式 merge」。

### 2.10 已 push 的 branch 跟上 base

branch 已經 push 過（不論 PR 開了沒）要跟上 base 時，把 base merge 進 branch，不 rebase、不 force push；branch 上留下 merge commit 可以接受：

```bash
git fetch origin
git merge origin/<base>      # 有衝突就解（resolving-merge-conflicts），git add 後 git commit --no-edit
# 跑 repo 規定的檢查
git push                     # 新 tip 的祖先含舊 tip，一般 push 就收得下，不用 --force
```

還沒 push 的 branch 照舊可以 rebase。merge 進來的 commit 算受驗後的改動：解過衝突或 base 的改動碰到本 PR 的檔時，照 `<REPO>/docs/dispatch.md` §2「修正與驗收輪次」處理。

只有下列情況才需要改寫已 push 的歷史：repo 只允許 rebase merge（或 branch 規則要求 linear history）而 `canBeRebased` 是 `false`；已 push 的 commit 含祕密或不能公開的內容、必須從歷史拿掉。這時不自己 force push：停下，在回報最後出授權題，寫明哪條 branch、為什麼非改寫不可、要跑的整行指令（`git push --force-with-lease=<branch>:<目前遠端 sha> origin <branch>`）；使用者的權限設定通常擋 force push，同意後請使用者自己執行。

## 3. 完整輸出範例

> 下面為了排版，段落名用粗體、分區名用斜體。實際 PR body 裡**段落**寫成 `## 標題`，`## 主要變更` 底下的**分區**寫成 `### 標題`——低一階才會落在該段之下，寫成 `##` 會變成與 `## 主要變更` 平行。兩個範例都遵守 2.6 的固定三段。

### 範例 A：有單一主軸（融合敘述）

**Title**: `實作 Wishlist 投票功能`

**Summary**: 實作 Wishlist 投票功能：使用者可在 Settings 頁面看到正在進行的投票 banner 並開啟投票 dialog；同時在 AI Chat 完成食物分析後主動詢問使用者參與投票（每個 voteId 只通知一次）。

**主要變更**（不分區，以條列敘述涵蓋所有實作細節）：
- 新增 `ApiWishlist` 與 `VoteDetail` model，提供取得投票、送出投票、送出文字 feedback 三個 endpoint；同時統一強化 API 層初始化的錯誤邊界，避免 API client 建立失敗時整個 caller 流程崩潰
- Settings 頁面新增 wishlist banner，由 settings 專用的 `WishlistBannerNotifier` 持有 banner detail（page-scoped autoDispose），點擊 banner 直接以快取 detail 開啟 `WishlistDialog`
- AI Chat 完成食物分析後自動詢問使用者投票，並用 prefs 記錄已通知的 voteId 確保只通知一次。此處改用 `wishlistProvider` 上不寫 state 的 `fetchWishlist` 進行一次性查詢，避免「banner state」與「一次性查詢」這兩種無關職責共用同一個 autoDispose Notifier 而引發 `UnmountedRefException`

**畫面**（選配段，觸發條件：UI 可見變更；前後對照用兩欄 table 並排）：

| Before | After |
|--------|-------|
| Settings 頁面頂部無 banner | 頂部出現 wishlist banner，點擊開啟投票 dialog |

**怎麼驗**（選配段，觸發條件：需要 reviewer 手動確認 UI 流程）：
1. Settings 頁面應出現 wishlist banner，點擊開啟投票 dialog、送出後 banner 消失
2. 在 AI Chat 完成一次食物分析，應跳出投票詢問；重跑第二次分析不應再跳（同一個 voteId 只通知一次）

**Verification**: `flutter test`: 34/34 passed；`flutter analyze`: no issues。上述兩條路徑已在 iOS simulator 實際點過。

Fresh-verification: verifier OPEN @3f9c2a7b1d04 +1 delta; verifier CONVERGED @8e41d0c95a12 +0 無後續

### 範例 B：多項並列（分類區段）

**Title**: `修正 email 驗證與補上 API 逾時重試`

**Summary**: 三件互不相關的後端修補，沒有共同主軸：API client 補上逾時重試、修正 email 格式驗證的誤判、把散在三處的日期格式化收斂成單一 util。

**主要變更**（多項並列，在此段之下分區；沒有 breaking change 就不放那個分區，也不寫「無破壞性變更」）：

*Features*
- API client 補上逾時重試（指數退避、上限 3 次），讓後端偶發的 504 不再直接冒到呼叫端；重試行為以 fake timer 單元測試覆蓋

*Bugfixes*
- 修正後端 email 格式驗證過於嚴格的問題，原本正規表達式會誤判含加號的有效 email，改用 RFC 5322 相容的驗證方式

*Refactoring*
- 三個模組各自實作的日期格式化收斂成單一 `formatDate` util，行為不變

**Verification**: `npm test`: 88/88 passed；`tsc --noEmit`: clean。

Fresh-verification: 無 fresh 驗收 — 三項都是一般程式修改，repo 不要求 fresh review，作者未派

（本例逐條比對 2.6 的觸發條件後**一段選配段都沒觸發**：純後端邏輯、無 UI 可見變更；diff 5 個檔未達 10；三項都有單元測試覆蓋，reviewer 不需手動重現；沒有 migration、feature flag 或新環境變數；也沒有關聯 issue。所以就只有固定三段。選配段不是「有主軸的 PR 才用」，而是每次都照表逐條比對——範例 A 那種 UI 功能就會觸發到兩段。）
