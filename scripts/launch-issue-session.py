#!/usr/bin/env python3
"""起一個 Claude issue session：Orca 登記檢查、建立與啟動、brief 送達確認、/rename，印一行結果。
判斷照 worktree-session references/cli.md「launch」「session 名稱」；不變量：一定帶 --model 與 --effort、
永不帶 --retry-launch、啟動提示與補送都只送 read_prompt() 那一句（不送 brief 內文）、
brief 只在連續兩次讀回都只見空提示時補送且最多一次。"""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = "medium"
ORCA = os.environ.get("LAUNCH_ISSUE_SESSION_ORCA", "orca")
SESSIONS_DIR = Path(os.environ.get("LAUNCH_ISSUE_SESSION_SESSIONS_DIR", str(Path.home() / ".claude" / "sessions")))
POLL_SECONDS = float(os.environ.get("LAUNCH_ISSUE_SESSION_POLL_SECONDS", "10"))
DELIVERY_READS = 6
RENAME_READS = 6

EXIT_OK, EXIT_USAGE, EXIT_NO_ORCA, EXIT_ORCA_FAILED, EXIT_BRIEF_UNKNOWN, EXIT_RENAME_UNCONFIRMED = 0, 2, 3, 4, 5, 6


class OrcaMissing(Exception):
    pass


def orca(args):
    try:
        p = subprocess.run([ORCA, *args], capture_output=True, text=True, timeout=180)
    except OSError:
        raise OrcaMissing()
    except subprocess.TimeoutExpired:
        return None, None
    try:
        data = json.loads(p.stdout)
    except ValueError:
        data = None
    return p.returncode, data


def ok(data):
    return isinstance(data, dict) and data.get("ok") is True


def err_code(data):
    if isinstance(data, dict) and isinstance(data.get("error"), dict):
        return data["error"].get("code") or "unknown"
    return "no-json"


def dig(d, *keys):
    for k in keys:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def norm(s):
    # 畫面上的 markdown 會被渲染（標題的 #、粗體的 * 不見）、長行會被折，比對前兩邊都去掉這些字元與空白
    return re.sub(r"[\s#*>`_~]", "", s)


def read_prompt(brief_path):
    return f"請讀 {brief_path} 並照做"


def tail_lines(data):
    tail = dig(data, "result", "terminal", "tail")
    if isinstance(tail, str):
        return tail.splitlines()
    return [str(x) for x in tail] if isinstance(tail, list) else []


def contains(lines, text):
    # 整段接起來再比：長路徑會被終端機折成兩行。只去空白、不用 norm()：使用者提示不會被渲染成 markdown，
    # 去掉 _ 等字元會讓 4_2.md 與 42.md 判成同一句
    ws = lambda s: re.sub(r"\s", "", s)
    return bool(ws(text)) and ws(text) in ws("".join(lines))


def is_empty_prompt(lines):
    """畫面只有空的 ❯ 提示：有提示列、提示列後面沒有字、也沒有任何 agent 輸出（⏺）。"""
    if any("⏺" in l for l in lines):
        return False
    prompts = [l.strip().replace(" ", "") for l in lines if l.strip().startswith("❯")]
    return bool(prompts) and all(p == "❯" for p in prompts)


def has_agent_output(lines):
    return any("⏺" in l for l in lines)


def read_all(handle):
    _, stream = orca(["terminal", "read", "--terminal", handle, "--limit", "2000", "--json"])
    lines = tail_lines(stream)
    oldest = dig(stream, "result", "terminal", "oldestCursor")
    if dig(stream, "result", "terminal", "limited") and oldest is not None:
        _, older = orca(["terminal", "read", "--terminal", handle, "--cursor", str(oldest), "--limit", "2000", "--json"])
        lines = tail_lines(older) + lines
    _, screen = orca(["terminal", "read", "--terminal", handle, "--screen", "--json"])
    return lines, tail_lines(screen)


def confirm_delivery(handle, prompt):
    """回傳 delivered／resent／unknown。照 cli.md：見到啟動提示那一句算送達；連續兩次只見空提示才補送一次；
    其餘不補送。還在啟動（沒有提示列也沒有 agent 輸出）時每 POLL_SECONDS 再讀，最多 DELIVERY_READS 次。"""
    empties = 0
    for i in range(DELIVERY_READS):
        if i:
            time.sleep(POLL_SECONDS)
        stream, screen = read_all(handle)
        if contains(stream, prompt) or contains(screen, prompt):
            return "delivered"
        if is_empty_prompt(screen):
            empties += 1
            if empties >= 2:
                return resend(handle, prompt)
            continue
        empties = 0
        if has_agent_output(screen) or has_agent_output(stream):
            return "unknown"
    return "unknown"


def resend(handle, text):
    _, sent = orca(["terminal", "send", "--terminal", handle, "--text", text, "--enter", "--wait-submit", "10", "--json"])
    stages = dig(sent, "result", "send", "prompt", "stages") or dig(sent, "send", "prompt", "stages") or []
    stream, screen = read_all(handle)
    if "turn_started" in stages or contains(stream, text) or contains(screen, text):
        return "resent"
    return "unknown"


MENU_RE = re.compile(r"^\s*❯\s*\d+\.")


def renamed(lines, name, worktree):
    pat = re.compile(r"(Session renamed to:\s*|Session:\s*|─ )" + re.escape(name) + r"(\s|$)")
    if any(pat.search(l) for l in lines):
        return True
    for f in SESSIONS_DIR.glob("*.json"):
        try:
            s = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(s, dict) and s.get("cwd") == worktree and s.get("name") == name:
            return True
    return False


def rename(handle, name, worktree):
    _, screen = read_all(handle)
    if any(MENU_RE.match(l) for l in screen) or any("Do you want to" in l for l in screen):
        return "skipped-menu"
    orca(["terminal", "send", "--terminal", handle, "--text", f"/rename {name}", "--enter", "--json"])
    for _ in range(RENAME_READS):
        time.sleep(POLL_SECONDS)
        _, screen = read_all(handle)
        if renamed(screen, name, worktree):
            return "confirmed"
    return "unconfirmed"


def open_session_names():
    names = set()
    for f in SESSIONS_DIR.glob("*.json"):
        try:
            n = json.loads(f.read_text()).get("name")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(n, str):
            names.add(n)
    return names


def sub_name(abbr, code, existing):
    base = f"sub-{abbr}-{code.lower()}"
    if base not in existing:
        return base
    k = 2
    while f"{base}-{k}" in existing:
        k += 1
    return f"{base}-{k}"


def brief_field(text, label):
    for line in text.splitlines():
        m = re.match(rf"^\s*{label}\s*[:：]\s*(.+)$", line.replace("*", "").replace("`", ""))
        if m:
            return m.group(1).strip()
    return None


def fallback_cmd(repo, issue, name, model, effort, brief):
    return (f"cd {shlex.quote(repo)} && claude -w {shlex.quote(issue)} -n {shlex.quote(name)} --model {shlex.quote(model)} "
            f"--effort {shlex.quote(effort)} --permission-mode auto {shlex.quote(read_prompt(brief))}")


def emit(status, code, **fields):
    nxt = fields.pop("next", None)
    fb = fields.pop("fallback", None)
    line = f"{status}: " + " ".join(f"{k}={v}" for k, v in fields.items())
    if nxt:
        line += f" || next: {nxt}"
    if fb:
        line += f" || fallback: {fb}"
    print(line)
    return code


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="起一個 Claude issue session，印一行結果（輸出怎麼讀見 worktree-session references/cli.md「launch」）",
        epilog="結束碼：0 全部成功；2 參數或 brief 有誤；3 找不到 orca；4 Orca 登記或建立失敗；"
               "5 brief 送達判不出來；6 brief 已送達但改名未確認。3、4 在同一行附 fallback 指令。")
    ap.add_argument("--repo", required=True, help="repo 主 checkout 的絕對路徑")
    ap.add_argument("--brief", required=True, help="brief 檔路徑（通常 <repo>/.worktrees/briefs/<issue>.md）；啟動提示只送「請讀 <絕對路徑> 並照做」，session 自己讀檔")
    ap.add_argument("--issue", required=True, help="代號：worktree 名稱與 session 名稱用；全數字時當 GitHub issue 編號連結")
    ap.add_argument("--model", default=DEFAULT_MODEL, help=f"預設 {DEFAULT_MODEL}；使用者點名別的 model 時才換")
    ap.add_argument("--effort", default=DEFAULT_EFFORT, help=f"預設 {DEFAULT_EFFORT}")
    ap.add_argument("--base", help="base ref；預設取 brief 的「Base ref：」那一行")
    ap.add_argument("--abbr", help="session 名稱的縮寫；預設取 brief 的「Report to：」那一行")
    ap.add_argument("--comment", help="記在 Orca metadata 的註記（ClickUp 票號用）")
    ap.add_argument("--no-issue-link", action="store_true", help="代號是全數字但不是本 repo 的 GitHub issue 時用")
    a = ap.parse_args(argv)

    repo = os.path.abspath(a.repo)
    brief = os.path.abspath(a.brief)
    if not re.fullmatch(r"[A-Za-z0-9._-]+", a.issue):
        return emit("usage", EXIT_USAGE, error=f"代號只能有英數、點、底線、連字號：{a.issue!r}")
    if not a.model or not a.effort:
        return emit("usage", EXIT_USAGE, error="--model 與 --effort 不能是空值")
    try:
        brief_text = Path(brief).read_text()
    except OSError as e:
        return emit("usage", EXIT_USAGE, error=f"讀不到 brief：{e}")
    if not norm(brief_text):
        return emit("usage", EXIT_USAGE, error="brief 是空的")
    base = a.base
    if not base:
        m = re.match(r"[^\s（(]+", brief_field(brief_text, "Base ref") or "")
        base = m.group(0) if m else None
    if not base:
        return emit("usage", EXIT_USAGE, error="brief 沒有「Base ref：」那一行，請帶 --base")
    abbr = a.abbr
    if not abbr:
        m = re.match(r"(?:main|sub)-([a-z0-9]+)-", brief_field(brief_text, "Report to") or "")
        abbr = m.group(1) if m else None
    if not abbr or not re.fullmatch(r"[a-z0-9]+", abbr):
        return emit("usage", EXIT_USAGE, error="brief 的「Report to：」不是 main-<縮寫>-… 或 sub-<縮寫>-…，請帶 --abbr")

    name = sub_name(abbr, a.issue, open_session_names())
    fb = fallback_cmd(repo, a.issue, name, a.model, a.effort, brief)
    try:
        _, shown = orca(["repo", "show", "--repo", f"path:{repo}", "--json"])
        if not ok(shown):
            if err_code(shown) != "repo_not_found":
                return emit("orca-failed", EXIT_ORCA_FAILED, stage="repo-show", error=err_code(shown), session=name,
                            next="Orca 回報錯誤，請使用者貼 fallback 那行到自己的 terminal 分頁", fallback=fb)
            _, added = orca(["repo", "add", "--path", repo, "--json"])
            if not ok(added):
                return emit("orca-failed", EXIT_ORCA_FAILED, stage="repo-add", error=err_code(added), session=name,
                            next="登記失敗，請使用者貼 fallback 那行到自己的 terminal 分頁", fallback=fb)
        create = ["worktree", "create", "--repo", f"path:{repo}", "--name", a.issue, "--parent-worktree", f"path:{repo}",
                  "--base-branch", base, "--agent", "claude", "--model", a.model, "--effort", a.effort,
                  "--surface", "terminal"]
        if a.issue.isdigit() and not a.no_issue_link:
            create += ["--issue", a.issue]
        if a.comment:
            create += ["--comment", a.comment]
        prompt = read_prompt(brief)
        _, made = orca(create + ["--prompt", prompt, "--json"])
        if not ok(made):
            return emit("orca-failed", EXIT_ORCA_FAILED, stage="create", error=err_code(made), session=name,
                        next="建立失敗；先用 orca worktree list 確認沒有建出半個 worktree，再請使用者貼 fallback 那行", fallback=fb)
        wt = dig(made, "result", "worktree", "path") or "unknown"
        branch = (dig(made, "result", "worktree", "branch") or "unknown").removeprefix("refs/heads/")
        handle = dig(made, "result", "agentTerminalHandle") or dig(made, "result", "launch", "outcome", "handle")
        common = dict(worktree=wt, branch=branch, terminal=handle or "unknown", session=name)
        if not handle:
            return emit("brief-unknown", EXIT_BRIEF_UNKNOWN, **common, brief="unknown", rename="not-sent",
                        next="回傳沒有終端機代號，請使用者到該分頁確認 brief 有沒有收到並手動 /rename；不重跑本腳本")
        brief_state = confirm_delivery(handle, prompt)
        if brief_state == "unknown":
            return emit("brief-unknown", EXIT_BRIEF_UNKNOWN, **common, brief="unknown", rename="not-sent",
                        next="判不出 brief 有沒有送到，請使用者到該分頁看一眼；不補送、不重跑本腳本")
        rename_state = rename(handle, name, wt)
        if rename_state == "skipped-menu":
            return emit("rename-unconfirmed", EXIT_RENAME_UNCONFIRMED, **common, brief=brief_state, rename=rename_state,
                        next="畫面停在選單或權限確認，session 可能還沒讀到 brief；請使用者到該分頁處理，不重送 brief")
        if rename_state != "confirmed":
            return emit("rename-unconfirmed", EXIT_RENAME_UNCONFIRMED, **common, brief=brief_state, rename=rename_state,
                        next="session 已在跑；名稱只影響 resume 好不好找，不重送 brief，回報使用者一行即可")
        return emit("launched", EXIT_OK, **common, brief=brief_state, rename="confirmed")
    except OrcaMissing:
        return emit("orca-missing", EXIT_NO_ORCA, session=name,
                    next="找不到 orca 指令，請使用者貼 fallback 那行到自己的 terminal 分頁", fallback=fb)


if __name__ == "__main__":
    sys.exit(main())
