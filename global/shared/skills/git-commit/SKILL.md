---
name: git-commit
description: 寫 git commit message 或 squash merge 標題時使用：commit 全英文、Conventional Commits 格式。要 commit、amend、改 commit 訊息、squash merge 時觸發，中英措辭皆可（「提交」「commit」「squash」）。Use when writing a commit message or a squash-merge title.
---

# git-commit — commit message 的固定格式

專案 `CLAUDE.md`／`AGENTS.md`／`CONTRIBUTING.md` 有自己的 commit 慣例時以專案為準；沒有明文時看既有慣例（見下）；都沒有才用本格式。

commit message（subject 與 body）全英文，subject 符合 Conventional Commits：`type: 小寫祈使句`，scope 可省略（`type(scope):` 同樣合格），type 限 `build|chore|ci|docs|feat|fix|perf|refactor|revert|style|test`。對話與 issue 仍是繁體中文；PR title 與 body 依 `create-pr` skill 2.2「repo 規定與既有慣例」。本 skill 不管程式註解的語言。

例：`fix: reject empty token in refresh flow`、`feat(auth): add token rotation`。

排版照規格（[Conventional Commits v1.0.0](https://www.conventionalcommits.org/en/v1.0.0/) 第 6、8、9、11–13 條）：body 在 subject 後空一行；footer 在 body 後空一行，token 用 `-` 代替空白（`Co-Authored-By:`、`Refs:`）；破壞性變更必須標示——subject 在 `:` 前加 `!`（`feat(api)!: drop v1 endpoints`），或 footer 寫大寫 `BREAKING CHANGE: <說明>`，兩者擇一即可。

## 既有慣例怎麼判

專案沒有明文規定時，用指令看既有慣例：

```bash
# commit 標題慣例：最近 20 個非 merge commit 的標題
git log --no-merges -n 20 --format=%s
```

判準：過半是哪一種格式就跟隨哪一種；樣本不足（commit < 5）或看不出多數，視為無慣例，用本 skill 預設。

## squash merge

PR title 依 `create-pr` skill 預設用中文不加 prefix，而 `gh pr merge --squash` 預設拿 PR title 當 commit 標題，所以 squash merge 一律用 `-t` 覆寫成本 skill 的格式；指令與後果見 `~/.claude/skills/create-pr/SKILL.md` §2.8。

**不算違規**：PR title 本身已符合本 skill 的格式（例如 release-please 開的 Release PR `chore(main): release x.y.z`），且 repo 文件規定 merge 時不覆寫標題，照 repo 文件不加 `-t`。PR title 已照 repo 慣例是英文 Conventional Commits 時同屬此例外。

## 什麼情況要拆 commit

commit 前對整批改動逐條判，任一條成立就拆：

1. **不只一件事**：subject 一句話寫不完，要接 `and` 或第二件事才講得清楚；或這批改動同時符合兩個 type（Conventional Commits FAQ："Go back and make multiple commits whenever possible"）。拆成每個 subject 只講一件事。
2. **搬移、改名、格式化混著行為改動**：把行為改動拿掉後，剩下的 diff 只換了位置、名稱或空白，那一份拆成自己的 commit。
3. **單獨取出會壞**：拆好後任一個 commit checkout 出來，測試不過或指向不存在的檔，就重切或調順序。測試和它驗的程式碼放同一個 commit；被引用的檔、腳本、標題先 commit，引用它的後 commit。
4. **驗收後的修正**：fresh 驗收後的修正另開 commit，不 amend、不改寫已受驗的 commit。要 commit 時受驗內容還沒 commit 的，受驗內容先照 1–3 commit，修正排在後面另成 commit。

**不拆**：拆開後其中一份單獨存在會壞掉（測試不過、連結斷掉）或沒有意義（它的 subject 不提另一份就講不清楚，例如只新增一個還沒有任何地方呼叫的函式），放同一個 commit；與第 1、2 條衝突時以這條為準。反例：改 markdown 標題並同步改所有引用它的地方；分開的話，中間那個 commit 的引用全部斷掉。

**正例**：PR #156 的 `07a7cc2` 把票佇列檔整批放一個 commit，照上面切成兩個：
- `feat(worktree-session): add the ticket queue file spec with a format checker`：`references/queue.md`、`scripts/queue-diff.py` 與它的測試、`docs/repo-layout.md` 的腳本與測試清單兩列、`docs/rule-enforcement.md`。規格與腳本按第 1 條是兩件事，但 `queue.md` 叫人跑腳本、腳本註明格式以 `queue.md` 為準，先 commit 哪一個都會指向不存在的檔，照「不拆」放一起。
- `feat(worktree-session): have the inventory session read the ticket queue file`：worktree-session 與 handoff 的 SKILL、`hosts/macos.md`、`docs/repo-layout.md` 的 SKILL 列。引用 `queue.md`，排在後面（第 3 條）。

**不適用**：
- merge 時一律 squash 的 repo（`gh api repos/<owner>/<repo> --jq '{allow_squash_merge,allow_merge_commit,allow_rebase_merge}'` 只有 squash 是 `true`，或 repo 文件規定 squash）：PR 裡的 commit 不會留下來，本節不適用，只照上面「squash merge」管標題。
- 專案另有 commit 切法的規定（例如一個 PR 一個 commit）：照專案，同本檔開頭第一句。
