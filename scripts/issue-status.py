#!/usr/bin/env python3
"""一次列出一個或多個 repo（`--repo` 可重複）每個 issue worktree 的狀態，給「盤點 session」取代反覆
`orca terminal read`。`--watch <秒>` 改成持續監看、只在某個 worktree 交付時印一行，給 Claude Code 的 Monitor 當事件來源；
再加 `--exit-on-event` 則印完那一輪就結束，給 Bash `run_in_background` 用（結束時才叫醒，沒有到期重掛）。

用途：issue session 把交付包寫在 `<worktree>/.worktrees/result.json`（過渡期的舊 session 寫 result.md；欄位見
`global/shared/skills/worktree-session/SKILL.md` §2「issue session result」）。這支腳本讀每個 worktree 的
交付檔（result.json 用 worktree-clean-check.py 的 parse_result_json，格式不對就 unknown；下面說的 result.md 也適用它），再拿 git／gh 的事實對照，每個 worktree 輸出一行。它只是彙整 result.md 與 git／gh 事實，不是
完成證據：要宣稱完成、要 merge，仍要看 PR、CI 與 verifier 的回報本身。

對 repo 完全唯讀（`--watch` 另在 `~/.cache/issue-status-watch/` 記已報過與等待閒置中的交付，不寫 repo）：只跑 `git -C <path>`（rev-parse、status、worktree list、remote get-url；status 加
--no-optional-locks 不更新 index）、`gh -R <owner/repo> pr list`、可選的 `orca worktree list --json`，
`--watch` 另經 worktree-clean-check.py 的 check_idle 跑 stall-check.py、lsof、ps；
不寫 repo 內的檔、不改 git 狀態、不碰 `orca terminal` 系列。狀態欄不讀 TUI 或 process 狀態（TUI idle、process 結束都不對應
任何狀態）；只有 `--watch` 在交付還沒報出去時，借 worktree-clean-check.py 的閒置判定決定什麼時候報（見 watch）。
orca 不在或失敗就略過，只少了 linkedIssue 欄。

worktree 列舉用 `git -C <repo> worktree list --porcelain`，涵蓋 Orca 建的 `<repo>/.orca/workspaces/...`
與 `claude -w` 建的，排除第一筆（main worktree）。預設也略過巢狀切片 worktree：路徑落在另一個 linked
worktree 的 `.worktrees/` 底下者（issue session 自己開給 worker 的切片，沒有 result.md）；main worktree
自己的 `<repo>/.worktrees/<x>` 不算巢狀，照列。--include-nested 恢復列出；文字輸出最後一行會寫略過幾個。

狀態規則：
  狀態只來自 result.md 的 Status 欄，合法值：working、blocked、awaiting verification、
  ready for authorization、done、unknown，以及 #104 之前的 merged（照認）。機械比對只能把它降成 unknown 並寫一句原因，不能推進成別的
  狀態（例：PR 已 merge 但 result.md 寫 working -> unknown「PR 已 merge，result.md 未更新」，不是 merged 或 done）。
  done 不要求有 PR、也不因 PR 狀態降級（merge 了沒由 worktree-clean-check.py 推導）。
  降成 unknown 的情形（每個都附原因與 result.md 的 mtime）：
    無交付檔，或 result.json 與 result.md 同時存在；result.json 格式不對；Status 缺或不是合法值；Status 自報 unknown；
    Candidate SHA 缺或不是 7-40 位或 64 位（SHA-256 repo）hex 也不是 uncommitted（無法比對），或與 HEAD 前綴不符
      （uncommitted 不比 SHA）；
    Dirty 缺或不是整數，或與 `git status --short` 行數不符；
    Status=merged 但 Merged 欄不是 7-40 位或 64 位（SHA-256 repo）hex；
      （Status=merged 且有 head 等於 HEAD 的 MERGED PR、沒有 OPEN 的 PR 時，上面三項不看：都能從 git 與 PR 算出，
      清理判定也不讀，見 worktree-clean-check.py 的 DERIVED）
    PR 查不到（gh 失敗、無 origin、detached HEAD）且 Status 是 ready for authorization 或 merged；
    Status=ready for authorization 但沒有 OPEN 的 PR；Status=merged 但沒有 MERGED 的 PR；
    PR 已 merge（且沒有 OPEN 的 PR）但 Status 不是 merged 或 done；
    --no-gh 且 Status 是 ready for authorization 或 merged（未查 PR）。
  git 讀不到（HEAD 或 status 失敗、目錄不存在）也是 unknown。

每行欄位：名稱（相對 repo 的路徑）、狀態、原因或 -、result 年齡（result.md 的 mtime 距今）、HEAD 短 SHA、
dirty 行數、PR 編號與狀態（gh error＝查詢失敗、not queried＝--no-gh）、Pending authorization、Blocker。
--json 輸出陣列，欄位更完整（含 result_mtime ISO 時間、reported_status＝result.md 原寫的狀態）。
exit code：成功 0；--repo 不是 git repo 時 2。
注意：Candidate SHA 要精確等於一個 hex SHA 才會被比對；寫成自由文字（例如「PR1 a2fddc0（已 merge）」）
會被判 unknown，請 issue session 依模板補成單一 SHA 或 uncommitted。
"""
import argparse
import functools
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

STATUSES = (
    "working",
    "blocked",
    "awaiting verification",
    "ready for authorization",
    "done",
    "merged",
    "unknown",
)
FIELD_KEYS = (
    "Issue", "Status", "Worktree", "Branch", "Base SHA", "Candidate SHA", "Dirty",
    "Files changed", "Verification", "PR / CI", "Cross-issue risk",
    "Pending authorization", "Blocker", "Merged",
)
# key 出現在行首，或前面隔著兩個以上空白／tab（同一行多欄的分隔方式）
FIELD_RE = re.compile(
    r"(?:^|(?<=\s\s)|(?<=\t))(" + "|".join(re.escape(k) for k in FIELD_KEYS) + r"):[ \t]*",
    re.IGNORECASE,
)
CANON = {k.lower(): k for k in FIELD_KEYS}
FREE_RE = re.compile(r"(?:Open questions|Notes):")
# 交付檔：result.json 用 worktree-clean-check.py 的 parse_result_json 解析（issue #127），result.md 照舊用下面的 parse_result
RESULT_NAMES = ("result.json", "result.md")
HEX_RE = re.compile(r"[0-9a-fA-F]{7,40}|[0-9a-fA-F]{64}")
GIT_TIMEOUT = 30
GH_TIMEOUT = 60
PR_CACHE_TTL = 300
PR_CACHE_TTL_AWAITING_MERGE = 60


class GhError(Exception):
    pass


def run(cmd, timeout=GIT_TIMEOUT):
    """回 (returncode, stdout, stderr)；找不到指令回 127，逾時回 124。"""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        return 127, "", f"{cmd[0]}: command not found"
    except subprocess.TimeoutExpired:
        return 124, "", f"{cmd[0]}: timeout"
    return p.returncode, p.stdout, p.stderr


def git(path, *args):
    return run(["git", "--no-optional-locks", "-C", str(path), *args])


def parse_result(text):
    """result.md -> {欄位名: 值}。一行可有多欄；同名欄取第一次出現；缺的欄位不在 dict 裡。
    不在標題處停下：實際的 result.md 會在 `##` 備註段落之後才出現 Blocker／Merged 欄；
    key 只認行首或兩個以上空白之後，所以備註裡的 `- Blocker: ...` 條列不會被誤抓。
    第一個 `Blocker:` 行之後、行首是 `Open questions:`／`Notes:` 的那一行起是給人看的備註，不解析（與
    worktree-clean-check.py 的 free_region_start 相同）。"""
    fields = {}
    lines = re.sub("[\ufeff\u200b-\u200f\u2060]", "", text).splitlines()  # 與 worktree-clean-check.py 的 INVISIBLE_RE 相同
    blocker = next((i for i, ln in enumerate(lines) if ln.startswith("Blocker:")), None)
    if blocker is not None:
        lines = lines[:next((i for i in range(blocker + 1, len(lines)) if FREE_RE.match(lines[i])), len(lines))]
    for line in lines:
        ms = list(FIELD_RE.finditer(line))
        for i, m in enumerate(ms):
            end = ms[i + 1].start() if i + 1 < len(ms) else len(line)
            key = CANON[m.group(1).lower()]
            fields.setdefault(key, line[m.end():end].strip())
    return fields


def list_worktrees(repo):
    """回 (main_path, [linked worktree dict])；repo 不是 git repo 回 None。"""
    rc, out, _ = git(repo, "worktree", "list", "--porcelain")
    if rc != 0:
        return None
    blocks, cur = [], {}
    for line in out.splitlines():
        if not line.strip():
            if cur:
                blocks.append(cur)
            cur = {}
            continue
        key, _, val = line.partition(" ")
        cur[key] = val
    if cur:
        blocks.append(cur)
    if not blocks:
        return None
    main = blocks[0]["worktree"]
    linked = []
    for b in blocks[1:]:
        ref = b.get("branch")
        linked.append({
            "path": b["worktree"],
            "head": b.get("HEAD"),
            "branch": ref[len("refs/heads/"):] if ref and ref.startswith("refs/heads/") else None,
        })
    return main, linked


def is_nested(path, others):
    """path 是否落在 others（其他 linked worktree 路徑）之中某一個的 `.worktrees/` 底下。"""
    return any(o != path and path.startswith(o.rstrip("/") + "/.worktrees/") for o in others)


def parse_slug(url):
    """git remote URL（ssh 或 https）-> `owner/repo`（非 github.com 則 `host/owner/repo`），解析不了回 None。"""
    m = re.match(r"^(?:[A-Za-z][A-Za-z0-9+.-]*://)?(?:[^@/]+@)?([^/:]+)[:/]+([^/]+)/([^/]+?)(?:\.git)?/?$", url.strip())
    if not m:
        return None
    host, owner, repo = m.groups()
    return f"{owner}/{repo}" if host == "github.com" else f"{host}/{owner}/{repo}"


def repo_slug(main_path):
    rc, out, _ = git(main_path, "remote", "get-url", "origin")
    return parse_slug(out) if rc == 0 else None


def query_prs(slug, branch):
    """查某個 head branch 的 PR（最多 5 筆，新的在前）。失敗丟 GhError。測試時 patch 這個函式。"""
    if not slug:
        raise GhError("無法解析 origin remote")
    rc, out, err = run(
        ["gh", "-R", slug, "pr", "list", "--head", branch, "--state", "all",
         "--json", "number,state,url,mergedAt,headRefOid", "--limit", "5"],
        timeout=GH_TIMEOUT,
    )
    if rc != 0:
        raise GhError((err or out).strip()[:200] or f"gh exit {rc}")
    try:
        data = json.loads(out)
    except ValueError:
        raise GhError("gh 輸出不是 JSON")
    if not isinstance(data, list):
        raise GhError("gh 輸出不是陣列")
    return data


def orca_info():
    """可選加值：{worktree 路徑: {displayName, linkedIssue}}。orca 不在或失敗回 {}，不影響結果。"""
    rc, out, _ = run(["orca", "worktree", "list", "--json", "--limit", "500"], timeout=20)
    if rc != 0:
        return {}
    try:
        items = json.loads(out)["result"]["worktrees"]
        return {w["path"]: {"displayName": w.get("displayName"), "linkedIssue": w.get("linkedIssue")}
                for w in items if isinstance(w, dict) and w.get("path")}
    except (ValueError, KeyError, TypeError):
        return {}


def fmt_age(seconds):
    s = max(0, int(seconds))
    if s < 3600:
        return f"{s // 60}m"
    if s < 86400:
        return f"{s // 3600}h"
    return f"{s // 86400}d"


def short(value, n=70):
    value = " ".join((value or "").split())  # result.json 的值可以多行：一個 worktree 仍只印一行
    if not value:
        return "-"
    return value if len(value) <= n else value[: n - 1] + "…"


def inspect_worktree(wt, base, slug, use_gh, orca, pr_cache=None):
    """對單一 worktree 產出一列。status 只可能是 result.md 的 Status 或被降成 unknown。
    pr_cache（--watch 用）以 (slug, branch) 記住上一次成功的 gh 結果：HEAD、result.md mtime 都沒變且未滿
    PR_CACHE_TTL 秒就不重查（TTL 讓 GitHub 端的 merge／close／新開 PR 在本機沒變時也會被看到）；
    result.md 自報 done 且上次查到 OPEN PR 的只等使用者 merge，TTL 縮成 PR_CACHE_TTL_AWAITING_MERGE；
    gh 失敗時沿用上一次成功的結果，避免一次暫時失敗印出一對誤報。"""
    path = wt["path"]
    try:
        name = os.path.relpath(path, base)
        if name.startswith(".."):
            name = path
    except ValueError:
        name = path
    row = {
        "name": name, "path": path, "branch": wt["branch"], "status": "unknown", "reported_status": None,
        "reason": None, "result_mtime": None, "result_age": None, "head": None, "dirty": None,
        "pr": None, "pr_text": "-", "pr_error": None, "pending_authorization": None, "blocker": None,
        "issue": None, "orca_issue": (orca.get(path) or {}).get("linkedIssue"),
        "orca_display": (orca.get(path) or {}).get("displayName"),
    }
    found = [n for n in RESULT_NAMES if os.path.lexists(Path(path, ".worktrees", n))]
    result_path = Path(path, ".worktrees", found[0] if found else "result.md")
    fields = {}
    if len(found) > 1:  # 與 worktree-clean-check.py 的 read_result 相同：判不出哪份是這一輪的，不挑一份用
        row["reason"] = "result.json 與 result.md 同時存在"
    elif result_path.is_file():
        try:
            st = result_path.stat()
            row["result_mtime"] = datetime.fromtimestamp(st.st_mtime).astimezone().isoformat(timespec="seconds")
            row["result_age"] = fmt_age(time.time() - st.st_mtime)
            if result_path.name == "result.json":
                fields, problems = clean_check().parse_result_json(result_path.read_bytes())
                if problems:
                    row["reason"] = f"result.json 格式不對：{problems[0]}"
            else:
                fields = parse_result(result_path.read_text(encoding="utf-8", errors="replace"))
        except OSError as e:
            row["reason"] = f"{result_path.name} 讀取失敗：{e.strerror or e}"
    else:
        row["reason"] = "無 result.json 或 result.md"
    row["pending_authorization"] = fields.get("Pending authorization")
    row["blocker"] = fields.get("Blocker")
    row["issue"] = fields.get("Issue")

    # git 事實（即使 result.md 有問題也列出 HEAD／dirty，供人對照）
    if not os.path.isdir(path):
        git_ok = False
        git_err = "worktree 目錄不存在"
    else:
        rc_h, out_h, err_h = git(path, "rev-parse", "HEAD")
        rc_s, out_s, err_s = git(path, "status", "--short")
        git_ok = rc_h == 0 and rc_s == 0
        git_err = None if git_ok else f"git 讀取失敗：{(err_h or err_s).strip()[:80]}"
        if rc_h == 0:
            row["head"] = out_h.strip()
        if rc_s == 0:
            row["dirty"] = len([ln for ln in out_s.splitlines() if ln.strip()])

    # PR 事實（有 branch 才查；每個 worktree 都查，PR 欄對人有用）
    if not use_gh:
        row["pr_text"] = "not queried"
    elif not wt["branch"]:
        row["pr_error"] = "detached HEAD，無 branch 可查"
    else:
        try:
            key, cached = (slug, wt["branch"]), None
            if pr_cache is not None:
                cached = pr_cache.get(key)
            ttl = PR_CACHE_TTL
            if cached and (fields.get("Status") or "").strip().lower() == "done" \
                    and any(p.get("state") == "OPEN" for p in cached["prs"]):
                ttl = PR_CACHE_TTL_AWAITING_MERGE
            if cached and cached["sig"] == (row["head"], row["result_mtime"]) \
                    and time.time() - cached["at"] < ttl:
                prs = cached["prs"]
            else:
                prs = query_prs(slug, wt["branch"])
                if pr_cache is not None:
                    pr_cache[key] = {"sig": (row["head"], row["result_mtime"]), "at": time.time(), "prs": prs}
        except GhError as e:
            if cached:
                prs = cached["prs"]
            else:
                row["pr_text"] = "gh error"
                row["pr_error"] = str(e)
                prs = None
        if prs is not None:
            open_pr = next((p for p in prs if p.get("state") == "OPEN"), None)
            merged_pr = next((p for p in prs if p.get("state") == "MERGED"), None)
            shown = open_pr or merged_pr or (prs[0] if prs else None)
            if shown:
                row["pr"] = {k: shown.get(k) for k in ("number", "state", "url", "mergedAt", "headRefOid")}
                row["pr_text"] = f"#{shown.get('number')} {shown.get('state')}"
            row["_open_pr"] = open_pr is not None
            row["_merged_pr"] = merged_pr is not None
            row["_merged_head"] = open_pr is None and bool(row["head"]) and any(
                p.get("state") == "MERGED" and p.get("headRefOid") == row["head"] for p in prs)
    pr_known = "_open_pr" in row
    row["pr_known"] = pr_known

    reason = row["reason"]
    status = None
    if reason is None:
        raw = fields.get("Status") or ""
        if result_path.name == "result.md":  # result.json 逐字比對，與清理檢查相同；result.md 照舊去空白、不分大小寫
            raw = raw.strip()
        row["reported_status"] = raw or None
        if not raw:
            reason = f"{result_path.name} 缺 Status 欄"
        elif (raw if result_path.name == "result.json" else raw.lower()) not in STATUSES:
            reason = f"Status 值不合法：{short(raw, 40)}"
        else:
            status = raw.lower()
            row["reported_status"] = status
    if reason is None and status == "unknown":
        reason = f"{result_path.name} 自報 unknown"
    if reason is None and not git_ok:
        reason = git_err
    derived_ok = status == "merged" and row.get("_merged_head", False)
    if reason is None and not derived_ok:
        cand = (fields.get("Candidate SHA") or "").strip()
        if cand.lower() == "uncommitted":
            pass
        elif HEX_RE.fullmatch(cand):
            if not row["head"].lower().startswith(cand.lower()):
                reason = f"{result_path.name} 過時：Candidate SHA ≠ HEAD"
        else:
            reason = "Candidate SHA 缺或格式不明（需單一 SHA 或 uncommitted），無法比對 HEAD"
    if reason is None and not derived_ok:
        dirty = (fields.get("Dirty") or "").strip()
        if not re.fullmatch(r"\d+", dirty):
            reason = "Dirty 缺或不是整數，無法比對"
        elif int(dirty) != row["dirty"]:
            reason = f"{result_path.name} 過時：Dirty 不符"
    if reason is None and status == "merged" and not derived_ok and not HEX_RE.fullmatch((fields.get("Merged") or "").strip()):
        reason = "Status=merged 但 Merged 欄不是 SHA"
    if reason is None and status in ("ready for authorization", "merged"):
        if not use_gh:
            reason = "未查 PR"
        elif not pr_known:
            reason = "PR 狀態查不到" + ("（detached HEAD）" if not wt["branch"] else "")
        elif status == "ready for authorization" and not row["_open_pr"]:
            reason = "Status=ready for authorization 但無 OPEN 的 PR"
        elif status == "merged" and not row["_merged_pr"]:
            reason = "Status=merged 但 PR 不是 MERGED"
    if reason is None and pr_known and status not in ("merged", "done") and row["_merged_pr"] and not row["_open_pr"]:
        reason = f"PR 已 merge，{result_path.name} 未更新"

    row.pop("_open_pr", None)
    row.pop("_merged_pr", None)
    row.pop("_merged_head", None)
    row["status"] = "unknown" if reason else status
    row["reason"] = reason
    return row


def render_text(rows):
    if not rows:
        return ""
    names = [r["name"] + (f" (#{r['orca_issue']})" if r["orca_issue"] else "") for r in rows]
    nw = max(len(n) for n in names)
    sw = max(len(r["status"]) for r in rows)
    lines = []
    for r, name in zip(rows, names):
        reason = "-"
        if r["reason"]:
            reason = r["reason"]
            extra = []
            if r["reported_status"] and r["reported_status"] != "unknown":
                extra.append(f"result 自報 {r['reported_status']}")
            if r["result_mtime"]:
                extra.append(f"result mtime {r['result_mtime']}")
            if extra:
                reason += f"（{'；'.join(extra)}）"
        head = r["head"][:7] if r["head"] else "-"
        dirty = "-" if r["dirty"] is None else str(r["dirty"])
        lines.append(" | ".join([
            name.ljust(nw), r["status"].ljust(sw), reason, f"age={r['result_age'] or '-'}",
            f"head={head}", f"dirty={dirty}", f"pr={r['pr_text']}",
            f"pending={short(r['pending_authorization'])}", f"blocker={short(r['blocker'])}",
        ]))
    return "\n".join(lines)


def repo_labels(mains):
    """每個 main path 取最短而互不相同的路徑尾段（`repo` → `team/repo` → …）當前綴。"""
    labels = {}
    for m in mains:
        parts = [x for x in Path(m).parts if x != Path(m).anchor]
        for n in range(1, len(parts) + 1):
            cand = "/".join(parts[-n:])
            if all(o == m or "/".join([x for x in Path(o).parts if x != Path(o).anchor][-n:]) != cand for o in mains):
                labels[m] = cand
                break
        else:
            labels[m] = m
    return labels


def collect(repos, args, pr_cache=None):
    """回 (rows, skipped, bad_repos, repo_count)。去重後超過一個 repo 時 name 前綴 repo 標籤（目錄名，
    撞名時往上多取一層）；同一 repo 給兩次只算一次。"""
    orca = orca_info()
    rows, skipped, bad, seen = [], 0, [], set()
    for repo_arg in repos:
        repo = os.path.abspath(repo_arg)
        listing = list_worktrees(repo) if os.path.isdir(repo) else None
        if listing is None:
            bad.append(repo_arg)
            continue
        main_path, linked = listing
        if main_path in seen:
            continue
        seen.add(main_path)
        slug = None if args.no_gh else repo_slug(main_path)
        paths = [wt["path"] for wt in linked]
        shown = linked if args.include_nested else [wt for wt in linked if not is_nested(wt["path"], paths)]
        skipped += len(linked) - len(shown)
        for wt in shown:
            row = inspect_worktree(wt, main_path, slug, not args.no_gh, orca, pr_cache)
            row["repo"] = main_path
            row["repo_arg"] = repo_arg
            rows.append(row)
    if len(seen) > 1:
        labels = repo_labels(sorted(seen))
        for row in rows:
            row["name"] = f"{labels[row['repo']]}/{row['name']}"
    return rows, skipped, bad, len(seen)


STATE_FILE = Path.home() / ".cache" / "issue-status-watch" / "announced.json"


def delivered(row):
    """盤點 session 該接手收尾的列：沒有 OPEN 的 PR，且 result.md 自報 done（或舊寫法 merged），或 PR 已 MERGED。
    自報 done 時 PR 還開著不報，PR merge 後下一輪就報（issue #104）：沒人需要改 result.md。PR 清單沒查到時 done 不報
    （舊寫法 merged 照舊報）。
    PR 那一支要求有 result.md 且 PR head 等於 HEAD：`gh pr list --head` 會撈到同名 branch 以前
    merge 過的 PR，重用 branch 名的新 worktree 不能一開工就被報。"""
    pr = row["pr"] or {}
    if pr.get("state") == "OPEN":
        return False
    if row["reported_status"] == "merged":
        return True
    if row["reported_status"] == "done":  # PR 沒查到（gh 失敗、--no-gh、detached）不報：報過就記成已報，之後真的 merge 不會再報
        return row["pr_known"]
    return pr.get("state") == "MERGED" and bool(row["result_mtime"]) and pr.get("headRefOid") == row["head"]


CLEAN_CHECK = Path(__file__).resolve().parent / "worktree-clean-check.py"


def next_step(row):
    """接在 delivered 同一行的下一步：接手的盤點 session 可能沒讀過 worktree-session skill 的清理規則，
    指令與分流跟著事件送到。刻意不帶 --user-authorized：那個旗標只在使用者當次說做完或授權清時才帶。"""
    cmd = " ".join(shlex.quote(str(x)) for x in (
        "python3", CLEAN_CHECK, "--repo", row["repo"], "--worktree", row["path"]))
    return (f"next: {cmd} ；exit 0 就照 worktree-session skill §3「直接清」收尾（步驟見 references/cli.md「清理」），"
            "不必再問使用者，事後回報一行；exit 1 才把腳本列的原因回報給使用者")


HOLD_MAX = 15 * 60  # 交付等 worktree 閒置最多等這麼久，逾時照報一次；2026-12 量到被閒置擋下的 10 筆裡 6 筆在 15 分內轉閒置，其餘是常駐 process


@functools.lru_cache(maxsize=None)
def clean_check():
    spec = importlib.util.spec_from_file_location("worktree_clean_check", CLEAN_CHECK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def busy_reasons(path):
    """worktree-clean-check.py 第 3 條（閒置）擋下的原因；空清單＝閒置。判定本身不在這裡改，只借用。"""
    return clean_check().check_idle(os.path.realpath(path))


def announce_key(row):
    """帶 HEAD：同一路徑重建成別的 issue、或同一 worktree 的後續 PR 交付時要能再報一次。
    不用 PR 編號，gh 一次查不到會讓同一個交付換 key 而重報。"""
    return f"{row['path']}\t{row['head']}"


def load_announced():
    """已報過交付的 worktree。監看會重掛（Monitor 每 30 分鐘到期、--exit-on-event 每次報完），沒有這份
    紀錄的話，merge 了還沒清的 worktree 每次重掛都會再叫醒盤點 session 一次。讀不到就當沒報過（寧可重報）。"""
    try:
        keys = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return {k for k in keys if isinstance(k, str) and os.path.isdir(k.split("\t")[0])}
    except (OSError, ValueError, TypeError):
        return set()


def save_announced(announced):
    """先重讀再合併：同一台機器上可能有另一個監看（別的 repo、換手中的舊 session）在寫同一份檔。
    寫不進回 False：--exit-on-event 每個行程只活到一次事件，記不住就會每次重掛都重報。"""
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=STATE_FILE.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(sorted(announced | load_announced()), f)
        os.replace(tmp, STATE_FILE)
    except OSError:
        return False
    return True


HELD_FILE = STATE_FILE.with_name("held.json")


def load_held():
    """{announce_key: 開始等閒置的 epoch 秒}。要跨重掛保存：--exit-on-event 每次事件都重掛，計時從頭算的話上限會一直延後。"""
    try:
        data = json.loads(HELD_FILE.read_text(encoding="utf-8"))
        return {k: float(v) for k, v in data.items()
                if isinstance(k, str) and isinstance(v, (int, float)) and os.path.isdir(k.split("\t")[0])}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def save_held(held, announced, dropped=frozenset()):
    """和 save_announced 一樣先重讀再合併（同機的別的監看也在寫），已報過的與 dropped 拿掉。寫不進只會讓計時在重掛時重來，不會重報。"""
    done = announced | load_announced() | dropped
    try:
        HELD_FILE.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=HELD_FILE.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({k: v for k, v in {**load_held(), **held}.items() if k not in done}, f)
        os.replace(tmp, HELD_FILE)
    except OSError:
        pass


def watch(repos, args):
    """每 args.watch 秒重跑一次，只在某個 worktree 交付（見 delivered）時印一行，每個 worktree 只報一次。
    給 Claude Code 的 Monitor 或背景 Bash 用：每行 stdout（背景 Bash 是每次結束）都會叫醒盤點 session 一輪，所以它不必處理的變化
    （等使用者、unknown、新增、移除、基線）都不印。
    交付了但 worktree 還不閒置（busy_reasons 非空：issue session 還在收尾、背景 gh watch 還在跑）時先不報，每輪重看，閒置了才報；
    等滿 HOLD_MAX 仍不閒置（dev server 這類不會自己結束的 process）就照報並附原因。所以每筆交付最多叫醒盤點 session 一次。
    args.exit_on_event 時印過任何一行的那一輪結束後就 return
    （只有 delivered 回 0，有 error 行回 1，讓完成通知的 exit code 就分得出監看失敗），否則不會自己結束。"""
    emitted = []

    def emit(line):
        emitted.append(line)
        print(f"[{datetime.now().strftime('%H:%M')}] {line}", flush=True)

    pr_cache, announced, bad_prev, last_err = {}, load_announced(), set(), None
    held = {}  # 只放這個監看自己在等的；整份檔讀進來的話，存檔時會把別的監看已丟掉的舊起點寫回去
    while True:
        try:
            rows, _, bad, _ = collect(repos, args, pr_cache)
            for b in sorted(set(bad) - bad_prev):
                emit(f"error: {b} 不是 git repo 或讀不到 worktree 清單；它的 worktree 暫停追蹤")
            bad_prev = set(bad)
            fresh, held_before, waiting = [], dict(held), set()
            for r in rows:
                key = announce_key(r)
                if not delivered(r) or key in announced:
                    continue
                waiting.add(key)
                try:  # 丟出去的話，這輪前面已印出的交付還沒記成報過，重掛會重報
                    busy = busy_reasons(r["path"])
                except Exception as e:
                    busy = [f"閒置判定失敗：{type(e).__name__}: {e}"]
                if busy and key not in held:
                    held[key] = load_held().get(key, time.time())  # 重掛時接著計時
                if busy and time.time() - held[key] < HOLD_MAX:
                    continue
                held.pop(key, None)
                note = f" || 等閒置逾時（{HOLD_MAX // 60} 分）：{'；'.join(busy[:3])}" if busy else ""
                fresh.append(r)
                emit("delivered: " + render_text([r]) + note + " || " + next_step(r))
            if fresh:
                announced |= {announce_key(r) for r in fresh}
                if not save_announced(announced):
                    emit(f"error: 已報過的交付寫不進 {STATE_FILE}，重掛會再報一次同一筆")
            # 這輪看得到的 worktree 上不再等待的條目要拿掉（交付後又開了 PR、HEAD 換了），否則下次交付會從舊的起點算、一來就逾時；
            # 別的監看、這輪讀不到的 repo 的條目不動
            mine = {r["path"] for r in rows}
            dropped = {k for k in {**load_held(), **held} if k.split("\t")[0] in mine and k not in waiting}
            for k in dropped:
                held.pop(k, None)
            if held != held_before or dropped:
                save_held(held, announced, dropped)
            last_err = None
        except Exception as e:  # 單輪失敗不結束監看；同一個錯誤連續發生只印一次
            msg = f"error: 本輪讀取失敗：{type(e).__name__}: {e}"
            if msg != last_err:
                emit(msg)
            last_err = msg
        if args.exit_on_event and emitted:
            return 1 if any(ln.startswith("error:") for ln in emitted) else 0
        time.sleep(args.watch)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", required=True, action="append",
                    help="repo 路徑（main worktree 或任一 linked worktree 皆可）；可重複，一次看多個 repo")
    ap.add_argument("--json", action="store_true", help="輸出 JSON 陣列而非每個 worktree 一行")
    ap.add_argument("--include-nested", action="store_true",
                    help="也列出巢狀切片 worktree（路徑在另一個 linked worktree 的 .worktrees/ 底下者，預設略過）")
    ap.add_argument("--no-gh", action="store_true",
                    help="跳過 PR 查詢；此時 ready for authorization／merged 一律 unknown「未查 PR」")
    ap.add_argument("--watch", type=int, metavar="SECONDS",
                    help="持續監看：只在某個 worktree 交付時印一行 delivered（沒有 OPEN 的 PR，且 result.md 自報 done 或 merged，或 PR 已 MERGED 且 head 等於 HEAD），"
                         "worktree 還不閒置（worktree-clean-check.py 的閒置判定）時等它閒置才印，等滿 15 分照印並附原因，每筆交付最多印一次；"
                         "行尾帶該 worktree 的 worktree-clean-check.py 指令與 exit 0／1 各做什麼；"
                         "每個 worktree 只報一次，重掛也不重報（紀錄在 ~/.cache/issue-status-watch/announced.json）；等使用者、unknown、"
                         "新增、移除都不印；不帶 --exit-on-event 時不會自己結束（給 Claude Code 的 Monitor 當事件來源）。"
                         "gh 在該 worktree 的 HEAD 或 result.md mtime 變了、或距上次查詢滿 5 分鐘（result.md 自報 done 且 PR 還開著的滿 1 分鐘）才重查，失敗時沿用上次結果。最小 10 秒")
    ap.add_argument("--exit-on-event", action="store_true",
                    help="搭配 --watch：某一輪印出 delivered 或 error 行後就結束（只有 delivered 時 exit 0，有 error 行時 exit 1），不再持續監看。"
                         "給 Claude Code 的 Bash run_in_background 用：沒有事件時不結束、不叫醒，也沒有 Monitor 的到期重掛")
    args = ap.parse_args(argv)
    if args.watch is not None:
        if args.watch < 10:
            ap.error("--watch 最小 10 秒")
        if args.json:
            ap.error("--watch 不能與 --json 一起用")
    elif args.exit_on_event:
        ap.error("--exit-on-event 要搭配 --watch")

    for r in args.repo:
        if not os.path.isdir(r) or list_worktrees(os.path.abspath(r)) is None:
            print(f"issue-status: {r} 不是 git repo", file=sys.stderr)
            return 2
    if args.watch is not None:
        return watch(args.repo, args) or 0
    rows, skipped, _, _ = collect(args.repo, args)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        text = render_text(rows)
        if text:
            print(text)
        elif not skipped:
            print("issue-status: 沒有 linked worktree", file=sys.stderr)
        if skipped:
            print(f"略過 {skipped} 個巢狀切片 worktree（--include-nested 顯示）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
