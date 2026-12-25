#!/usr/bin/env python3
"""issue session 寫完交付檔就自己跑的格式檢查（worktree-session SKILL §2「issue session result」）：格式錯當場看到原因，
不必等盤點 session 跑清理檢查才發現。

讀 `<worktree>/.worktrees/` 底下的 result.json（或過渡期的 result.md），用 worktree-clean-check.py 同一套解析
（read_result）加上值的檢查（value_problems）：解析失敗、重複的 key、模板外的 key、缺必要欄位、值不是字串、
Pending authorization／Blocker 不是「無」或「有」、Status 不是模板的值、Worktree 不是這個 worktree、Issue 空的、
Open questions 有題但兩個旗標都是「無」、result.json 缺 Scratch copies 或它不是「無」也不是一行一個絕對路徑、兩份交付檔同時存在。不判做完沒（Status 是不是 done、PR、閒置、工作區）：
那些由盤點 session 的 worktree-clean-check.py 判。

`--template` 只印可直接填的 JSON 模板與填法，不檢查、不讀 worktree，exit 0。

唯讀。exit code：合格 0；有問題 1（逐條印出原因）；找不到 worktree 2。"""
import argparse
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("worktree_clean_check", Path(__file__).resolve().parent / "worktree-clean-check.py")
wcc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wcc)

# 印哪些 key 由 wcc 的常數決定，這裡只放各欄的填法；Merged 是舊欄位，新寫不用，OPTIONAL 只在需要時加，寫在 RULES。
TEMPLATE_KEYS = tuple(k for k in wcc.KEYS if k != "Merged") + ("Open questions", wcc.SCRATCH_KEY, "Notes")
FLAG = " | ".join(wcc.FIXED_VALUES)
HINTS = {
    "Issue": "tracker 連結或編號",
    "Status": " | ".join(wcc.STATUSES),
    "Worktree": "絕對路徑，git rev-parse --show-toplevel 的輸出",
    "Branch": "branch",
    "Base SHA": "sha",
    "Candidate SHA": "HEAD；未 commit 寫 uncommitted",
    "Dirty": "git status --short 行數；0＝乾淨",
    "Files changed": "git diff --name-only <base>...HEAD；未 commit 用 git status --short＋git diff --name-only；碰到共用觸點或禁止路徑另標",
    "Keep ignored": "被 gitignore 但不能隨 worktree 刪的檔：路徑＋理由；沒有寫「無」",
    "Verification": "CONVERGED | PROSE-ONLY | OPEN | INCONCLUSIVE @受驗狀態；修正輪數；探針目錄；未派寫「未驗收」",
    "PR / CI": "PR 連結；gh pr checks 讀一次的狀態與 SHA；無 PR 寫「無」",
    "Cross-issue risk": "共用觸點、base 變動、與其他 issue 互踩；沒有寫「無」",
    "Pending authorization": f"{FLAG}；有＝還有要使用者親口授權的題",
    "Blocker": f"{FLAG}；有＝還有其他等使用者回答的題",
    "Open questions": "待答題：題號＋一句，要授權的標「授權」；沒有寫「無」",
    wcc.SCRATCH_KEY: "repo 外的暫存副本與探針目錄，一行一個絕對路徑；沒有寫「無」",
    "Notes": "已答的題與答案、範圍外的後續、其他補充",
}
RULES = f"""寫到 <worktree>/.worktrees/result.json，寫完在 worktree 內跑 result-check.py（不帶 --template）到 exit 0。

會被擋：
- 不是合法 JSON、開頭有 BOM、同一個 key 寫兩次、模板外的 key（分大小寫）、值不是字串（Dirty 也寫成 "0"）。多行的值在字串裡用 \\n 換行。
- 缺 key。可省略的只有：{"、".join(k for k in TEMPLATE_KEYS if k in wcc.JSON_OPTIONAL and k != wcc.SCRATCH_KEY)}。
- 下列值逐字比對，前後不能多空白：Status 只能是上列其中一個；Pending authorization、Blocker 只能是{"或".join(f"「{v}」" for v in wcc.FIXED_VALUES)}，不能加說明；{wcc.SCRATCH_KEY} 只能是「無」或每行一個絕對路徑；Worktree 要等於這個 worktree。
- Issue 空白或 unknown；Open questions 不是「無」而兩個旗標都是「無」；同時有 result.md。

容易填錯：
- done＝這個 session 沒有要做的事、也沒有等使用者的題。PR 還開著也寫 done，PR 的 merge 不列進 Open questions；走條件式 merge 的 PR 在 merge 前維持 working，判定交給使用者 merge 時照寫 done。之後又要動手就先改回 working。
- {wcc.SCRATCH_KEY} 每行只寫路徑：加註解或用逗號併列，檢查擋不到，但會被當成另一個路徑，真的那份留在磁碟上。列的目錄清 worktree 時會被刪；要留的先搬走，外面有 checkout 靠它的 git 資料時不要列。
- ignored 檔預設隨 worktree 刪，寫在 Notes 留不住。Keep ignored 只擋沒問過使用者的清理，使用者說做完或授權清時照刪：要長久留的先 commit 或搬出 worktree，位置寫在 Notes。沒有要留的只寫「無」，不加說明。
- 有確定可丟的憑證形狀 ignored 檔（.env*、*.pem、*.key 等）才加 "{wcc.OPTIONAL[0]}"：相對路徑、逐檔列、逗號分隔。
- 其他欄填不出來寫 unknown＋原因，不留空。"""


def template():
    return json.dumps({k: f"<{HINTS[k]}>" for k in TEMPLATE_KEYS}, ensure_ascii=False, indent=2) + "\n\n" + RULES


def main():
    ap = argparse.ArgumentParser(description="檢查 issue session 交付檔（.worktrees/result.json）的格式。")
    ap.add_argument("--worktree", help="worktree 路徑；預設是目前目錄所在的 worktree")
    ap.add_argument("--template", action="store_true", help="印出 result.json 的模板與填法就結束，不檢查、不必在 worktree 內")
    a = ap.parse_args()
    if a.template:
        print(template())
        return 0
    p = subprocess.run(["git", "-C", a.worktree or ".", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if p.returncode != 0:
        print("找不到 worktree（不在 git 工作目錄裡）", file=sys.stderr)
        return 2
    wt = os.path.realpath(p.stdout.strip())
    path, fields, problems = wcc.read_result(wt)
    if path is None and not problems:
        problems = [f"{wt}/.worktrees/ 底下沒有 result.json"]
    if fields is not None and not problems:  # 解析失敗時 fields 是空的，再查值只會多出假原因
        problems += wcc.value_problems(fields, wt) + wcc.scratch_problems(fields, path.name)
    if problems:
        print(f"{path or wt + '/.worktrees/'} 格式不對：")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print(f"{path} 格式合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
