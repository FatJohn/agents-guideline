#!/usr/bin/env python3
"""issue session 寫完交付檔就自己跑的格式檢查（worktree-session SKILL §2「issue session result」）：格式錯當場看到原因，
不必等盤點 session 跑清理檢查才發現。

讀 `<worktree>/.worktrees/` 底下的 result.json（或過渡期的 result.md），用 worktree-clean-check.py 同一套解析
（read_result）加上值的檢查（value_problems）：解析失敗、重複的 key、模板外的 key、缺必要欄位、值不是字串、
Pending authorization／Blocker 不是「無」或「有」、Status 不是模板的值、Worktree 不是這個 worktree、Issue 空的、
Open questions 有題但兩個旗標都是「無」、result.json 缺 Scratch copies 或它不是「無」也不是一行一個絕對路徑、兩份交付檔同時存在。不判做完沒（Status 是不是 done、PR、閒置、工作區）：
那些由盤點 session 的 worktree-clean-check.py 判。

唯讀。exit code：合格 0；有問題 1（逐條印出原因）；找不到 worktree 2。"""
import argparse
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("worktree_clean_check", Path(__file__).resolve().parent / "worktree-clean-check.py")
wcc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wcc)


def main():
    ap = argparse.ArgumentParser(description="檢查 issue session 交付檔（.worktrees/result.json）的格式。")
    ap.add_argument("--worktree", help="worktree 路徑；預設是目前目錄所在的 worktree")
    a = ap.parse_args()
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
