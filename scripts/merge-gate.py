#!/usr/bin/env python3
"""條件式 merge 的機械判定（worktree-session SKILL §2「條件式 merge」）：issue session 想不等使用者逐次放行就 merge 時，
先跑這支，exit 0 才能 merge，merge 指令照它印的那行（帶 `-R` 與 `--match-head-commit <sha>`）。

逐條判：brief 唯一的「授權」段剛好有一行盤點 session 寫的標記「條件式 merge：#<交付檔 Issue 的編號>」，
另有提到條件式 merge 的「使用者原話：」引用，引用只提本 issue、沒有否定或問句字眼，段內沒有其他提到條件式 merge 的行；repo owner 是目前 gh 登入者本人（帳號與組織共用命名空間，組織 repo 不可能相同）；PR 開著、
不是 draft、head 等於 worktree 的 HEAD、沒有待回應的 review request；沒有任何人（含 PR 作者，個人 repo 的作者就是
使用者本人）或 bot 留過 review、inline 留言或一般留言；改動檔案不含 `.github/`；目前 head 的所有 check run 與
commit status 都跑完且通過，至少一項 success（全部 skipped／neutral 不算跑過），最後一項跑完已過靜置期；
session 宣告的風險是一般側；交付檔的 Verification 是 `CONVERGED` 或 `PROSE-ONLY`，受驗狀態是一個 sha 且等於 PR head
（帶未 commit 指紋的不算）。任何清單沒讀完都判 ASK。高風險側由 session 判，本腳本只讀 `--risk`。

唯讀，不 merge。exit code：全部成立 0；要問使用者 1；要等（CI 在跑、靜置期未滿、review request 未回）2；
參數錯、`--help`、環境或 gh 錯 3。"""
import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

QUIET_SECONDS = 300
PAGE = 100
OK_CONCLUSIONS = {"success", "skipped", "neutral"}
AUTH_PHRASE = "條件式 merge"
MARKER = r"條件式 merge：#\d+"
# 只是額外的保險：授權靠盤點 session 寫的標記行，這份清單只把原話裡看起來沒說死的引用交回使用者
NEGATIONS = ("不", "別", "勿", "未", "無", "沒", "暫緩", "停", "等", "再", "先", "?", "？", "嗎", "not", "don't", "wait")


def gh_json(args):
    p = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args)} 失敗：{p.stderr.strip()}")
    return json.loads(p.stdout)


def now():
    return time.time()


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def auth_sections(text):
    """brief 裡標題是「授權」開頭的段落（到下一個任何級的標題為止）；code fence 內的行不算。"""
    sections, cur, fenced = [], None, False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        if fenced:
            continue
        m = re.match(r"^#{1,6}\s+(.*)$", line)
        if m:
            cur = [] if m.group(1).strip().startswith("授權") else None
            if cur is not None:
                sections.append(cur)
        elif cur is not None:
            cur.append(line)
    return sections


def check_brief(path, issue_no):
    try:
        sections = auth_sections(Path(path).read_text(encoding="utf-8"))
    except OSError as e:
        return "ASK", f"讀不到 brief：{e}"
    if len(sections) != 1:
        return "ASK", f"brief 有 {len(sections)} 個「授權」標題的段落，要剛好一個"
    markers, quotes = [], []
    for line in (raw.strip() for raw in sections[0]):
        if AUTH_PHRASE not in line:
            continue
        if re.fullmatch(MARKER, line):
            markers.append(line)
        elif line.startswith("使用者原話："):
            quotes.append(line)
        else:
            return "ASK", f"授權段提到條件式 merge 的行既不是標記也不是原話引用：{line}"
    if markers != [f"{AUTH_PHRASE}：#{issue_no}"]:
        return "ASK", f"授權段要剛好一行「{AUTH_PHRASE}：#{issue_no}」，實際：{markers or '沒有'}"
    if not quotes:
        return "ASK", "有標記但沒有提到條件式 merge 的「使用者原話：」引用"
    for q in quotes:
        others = set(re.findall(r"#(\d+)", q)) - {issue_no}
        if others or issue_no not in re.findall(r"#(\d+)", q):
            return "ASK", f"引用沒有只針對本 issue #{issue_no}：{q}"
        if any(n in q.lower() for n in NEGATIONS):
            return "ASK", f"引用含否定、問句或條件字眼，交給使用者確認：{q}"
    return "PASS", f"brief 授權段有 #{issue_no} 的條件式 merge 標記與原話引用"


def read_result(worktree):
    doc = json.loads((Path(worktree) / ".worktrees" / "result.json").read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise ValueError("result.json 不是 JSON 物件")
    return doc


def check_verification(doc, head):
    v = doc.get("Verification", "")
    m = re.match(r"^(CONVERGED|PROSE-ONLY) @([0-9a-f]{7,40}|[0-9a-f]{64})(?=$|[；;\s])", v) if isinstance(v, str) else None
    if not m:
        return "ASK", f"Verification 不是「CONVERGED|PROSE-ONLY @<sha>」（未 commit 指紋不算）：{v!r}"
    if not head.startswith(m.group(2)):
        return "ASK", f"受驗 {m.group(2)} 不是 PR head {head}，驗收後的改動要重驗"
    return "PASS", f"{m.group(1)} @{m.group(2)}，等於 PR head"


def listed(path):
    return gh_json(["api", path, "-X", "GET", "-f", f"per_page={PAGE}"])


def judge(repo, pr, brief, risk, worktree):
    results = []
    doc = read_result(worktree)
    m = re.search(r"(\d+)\s*$", str(doc.get("Issue", "")))
    if not m:
        return None, [("授權", "ASK", f"交付檔 Issue 讀不出編號：{doc.get('Issue')!r}")]
    results.append(("授權", *check_brief(brief, m.group(1))))

    me = gh_json(["api", "user"])["login"]
    owner = gh_json(["api", f"repos/{repo}"])["owner"]
    if owner.get("login") == me:
        results.append(("個人 repo", "PASS", f"owner {owner['login']} 是登入者本人"))
    else:
        results.append(("個人 repo", "ASK", f"owner {owner.get('login')}（{owner.get('type')}）不是登入者 {me} 本人"))

    results.append(("風險", "PASS" if risk == "general" else "ASK", f"session 宣告 {risk}"))

    v = gh_json(["api", f"repos/{repo}/pulls/{pr}"])
    head = v["head"]["sha"]
    wt_head = subprocess.run(["git", "-C", worktree, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if v["state"] != "open" or v["draft"]:
        results.append(("PR 狀態", "ASK", f"state {v['state']}、merged {v.get('merged')}、draft {v['draft']}"))
    elif head != wt_head:
        results.append(("PR 狀態", "ASK", f"PR head {head} 不是 worktree HEAD {wt_head or '（讀不到）'}"))
    else:
        results.append(("PR 狀態", "PASS", f"open，head {head} 等於 worktree HEAD"))
    results.append(("驗收", *check_verification(doc, head)))

    files = listed(f"repos/{repo}/pulls/{pr}/files")
    paths = [p for f in files for p in (f["filename"], f.get("previous_filename") or "")]
    ci_files = sorted({p for p in paths if p.startswith(".github/")})
    if len(files) >= PAGE:
        results.append(("CI 設定", "ASK", f"改動檔案 {PAGE} 個以上，沒讀完"))
    elif ci_files:
        results.append(("CI 設定", "ASK", f"改到 {', '.join(ci_files)}"))
    else:
        results.append(("CI 設定", "PASS", "沒改 .github/"))

    pending = len(v.get("requested_reviewers") or []) + len(v.get("requested_teams") or [])
    if pending:
        results.append(("review request", "WAIT", f"還有 {pending} 個待回應"))
    found, truncated = [], False
    for kind, path in (("review", f"repos/{repo}/pulls/{pr}/reviews"),
                       ("inline", f"repos/{repo}/pulls/{pr}/comments"),
                       ("留言", f"repos/{repo}/issues/{pr}/comments")):
        items = listed(path)
        truncated |= len(items) >= PAGE
        found += [f"{kind} by {(i.get('user') or {}).get('login', '?')}" for i in items]
    if truncated:
        results.append(("review 留言", "ASK", f"有一類 {PAGE} 則以上，沒讀完"))
    elif found:
        results.append(("review 留言", "ASK", "；".join(found)))
    else:
        results.append(("review 留言", "PASS", "沒有任何 review 或留言"))

    runs = listed(f"repos/{repo}/commits/{head}/check-runs")
    status = listed(f"repos/{repo}/commits/{head}/status")
    items = [(r["name"], r["status"], r["conclusion"], r.get("completed_at")) for r in runs["check_runs"]]
    items += [(s["context"], "completed" if s["state"] != "pending" else "pending",
               "success" if s["state"] == "success" else s["state"], s.get("updated_at")) for s in status["statuses"]]
    if runs["total_count"] > len(runs["check_runs"]) or status.get("total_count", 0) > len(status["statuses"]):
        results.append(("CI", "ASK", "check run 或 commit status 沒讀完"))
    elif not items:
        results.append(("CI", "ASK", f"head {head} 沒有任何 check run 或 commit status，判不出 CI 綠"))
    else:
        running = [n for n, st, _, _ in items if st != "completed"]
        failed = [f"{n}={c}" for n, st, c, _ in items if st == "completed" and c not in OK_CONCLUSIONS]
        if failed:
            results.append(("CI", "ASK", f"未通過：{', '.join(failed)}"))
        elif running:
            results.append(("CI", "WAIT", f"還在跑：{', '.join(running)}"))
        elif not any(c == "success" for _, _, c, _ in items):
            results.append(("CI", "ASK", "全部是 skipped／neutral，沒有一項真的跑過"))
        else:
            idle = now() - max(ts(t) for *_, t in items if t)
            if idle < QUIET_SECONDS:
                results.append(("CI", "WAIT", f"{len(items)} 項全過，最後一項跑完 {int(idle)} 秒，靜置期 {QUIET_SECONDS} 秒未滿"))
            else:
                results.append(("CI", "PASS", f"{len(items)} 項全過，最後一項跑完 {int(idle)} 秒"))
    return head, results


def main():
    ap = argparse.ArgumentParser(description="條件式 merge 的機械判定；唯讀，不 merge。")
    ap.add_argument("--repo", required=True, help="owner/name")
    ap.add_argument("--pr", required=True, type=int)
    ap.add_argument("--brief", required=True, help="這個 issue 的 brief 檔路徑")
    ap.add_argument("--risk", required=True, choices=["general", "high"],
                    help="session 依 judgment 第 2 條判定的風險側；發版、tag、權限變更都填 high")
    ap.add_argument("--worktree", default=".", help="交付檔所在的 worktree；預設目前目錄")
    try:
        a = ap.parse_args()
    except SystemExit:  # 參數錯（argparse 的 2 會和 WAIT 撞號）與 --help（0 會和 MERGE 撞號）一律 3
        return 3
    try:
        head, results = judge(a.repo, a.pr, a.brief, a.risk, a.worktree)
    except Exception as e:  # fail-closed：任何沒預期到的回應形狀都不能落到 0 或 2
        print(f"判不出來：{type(e).__name__}: {e}", file=sys.stderr)
        return 3
    for name, verdict, why in results:
        print(f"{verdict:4} {name}：{why}")
    verdicts = {v for _, v, _ in results}
    if "ASK" in verdicts:
        print("結論：ASK，交給使用者")
        return 1
    if "WAIT" in verdicts:
        print("結論：WAIT，稍後重跑")
        return 2
    print(f"結論：MERGE，執行 gh pr merge {a.pr} -R {a.repo} --match-head-commit {head} 再加該 repo 的 merge 方式旗標")
    return 0


if __name__ == "__main__":
    sys.exit(main())
