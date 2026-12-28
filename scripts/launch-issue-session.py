#!/usr/bin/env python3
"""起一個或多個（`--next` 隔開，並行）Claude issue session：Orca 登記檢查、建 worktree、用 `claude -n` 啟動並命名、
brief 送達確認，每個 issue 印一行結果。
判斷照 worktree-session references/cli.md「launch」「session 名稱」；不變量：一定帶 --model 與 --effort、
啟動提示與補送都只送 read_prompt() 那一句（不送 brief 內文）、
brief 只在連續兩次讀回都只見空提示時補送且最多一次、不替使用者回答信任資料夾的對話框、
任一個 issue 的參數有誤就整批都不起。"""
import argparse
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

spec = importlib.util.spec_from_file_location("frontmatter", Path(__file__).resolve().parent / "frontmatter.py")
frontmatter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(frontmatter)

BRIEF_KEYS = ("issue", "base_ref", "report_to")
DEFAULT_MODEL = "opus"
DEFAULT_EFFORT = "medium"
ORCA = os.environ.get("LAUNCH_ISSUE_SESSION_ORCA", "orca")
SESSIONS_DIR = Path(os.environ.get("LAUNCH_ISSUE_SESSION_SESSIONS_DIR", str(Path.home() / ".claude" / "sessions")))
POLL_SECONDS = float(os.environ.get("LAUNCH_ISSUE_SESSION_POLL_SECONDS", "10"))
BOOT_POLL_SECONDS = POLL_SECONDS / 5
DELIVERY_READS = 30
DELIVERY_SECONDS = 90  # orca 卡住時單次讀取可以等滿 180 秒，只數次數會等上幾小時

FIND_TAB_SECONDS = 10  # 找空分頁排在起 claude 之前，orca 卡住時不能跟著等滿 180 秒

EXIT_OK, EXIT_USAGE, EXIT_NO_ORCA, EXIT_ORCA_FAILED, EXIT_BRIEF_UNKNOWN = 0, 2, 3, 4, 5

# 同一批裡兩個 issue 在同一個還沒登記的 repo 時，登記只做一次
REGISTER_LOCK = threading.Lock()


class OrcaMissing(Exception):
    pass


def orca(args, timeout=180):
    try:
        p = subprocess.run([ORCA, *args], capture_output=True, text=True, timeout=timeout)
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


def submitted(lines, text):
    # 整段接起來再比：長路徑會被終端機折成兩行。只去空白、不用 norm()：去掉 _ 等字元會讓
    # 4_2.md 與 42.md 判成同一句；text 不能含反引號這類會被畫面渲染掉的字元。前面要有 ❯：shell 回顯的啟動指令也含這一句，不算送達
    ws = lambda s: re.sub(r"\s", "", s)
    return "❯" + ws(text) in ws("".join(lines))


def is_trust_dialog(lines):
    return any("trust this folder" in l for l in lines)


def is_menu(lines):
    return any(re.match(r"\s*❯\s*\d+\.", l) or "Do you want to" in l for l in lines)


def is_empty_prompt(lines):
    """Claude 的輸入框是空的：框線下一行只有 ❯，沒有別的已送出提示、也沒有任何 agent 輸出（⏺）。
    shell 的提示字元也可能是 ❯，所以要有框線，shell 回顯的 `❯ claude …` 也不算已送出的提示。"""
    if has_agent_output(lines):
        return False
    rows = [re.sub(r"\s", "", l) for l in lines]
    boxed = any(b == "❯" and a.startswith("────") for a, b in zip(rows, rows[1:]))
    return boxed and all(r == "❯" or r.startswith("❯claude") for r in rows if r.startswith("❯"))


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


def confirm_delivery(handle, prompt, seen=None):
    """回傳 delivered／resent／trust-dialog／menu／unknown。照 cli.md：見到啟動提示那一句算送達；連續兩次（隔 POLL_SECONDS）
    只見空提示才補送一次；其餘不補送。還在啟動（沒有提示列也沒有 agent 輸出）時每 BOOT_POLL_SECONDS 再讀，
    最多 DELIVERY_READS 次、DELIVERY_SECONDS 秒。
    seen：畫面上要找的那一句，預設整段 prompt；prompt 含 markdown 字元時要給，畫面會把它們渲染掉。"""
    seen = seen or prompt
    empties = 0
    deadline = time.monotonic() + DELIVERY_SECONDS
    for i in range(DELIVERY_READS):
        if i:
            if time.monotonic() > deadline:
                break
            time.sleep(POLL_SECONDS if empties else BOOT_POLL_SECONDS)
        stream, screen = read_all(handle)
        if submitted(stream, seen) or submitted(screen, seen):
            return "menu" if is_menu(screen) else "delivered"
        if is_trust_dialog(screen):
            return "trust-dialog"
        if is_empty_prompt(screen):
            empties += 1
            if empties >= 2:
                return resend(handle, prompt, seen)
            continue
        empties = 0
        if has_agent_output(screen) or has_agent_output(stream):
            return "unknown"
    return "unknown"


def resend(handle, text, seen):
    _, sent = orca(["terminal", "send", "--terminal", handle, "--text", text, "--enter", "--wait-submit", "10", "--json"])
    stages = dig(sent, "result", "send", "prompt", "stages") or dig(sent, "send", "prompt", "stages") or []
    stream, screen = read_all(handle)
    if "turn_started" in stages or submitted(stream, seen) or submitted(screen, seen):
        return "resent"
    return "unknown"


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
    existing = {re.sub(r"\(\d+\)$", "", n) for n in existing}  # 接手 session 的編號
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


def claude_cmd(name, model, effort, prompt):
    return (f"claude -n {shlex.quote(name)} --model {shlex.quote(model)} --effort {shlex.quote(effort)} "
            f"-- {shlex.quote(prompt)}")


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
    sys.stdout.write(line + "\n")  # 一次寫完：並行時 print 的換行是另一次寫入，兩行會黏在一起
    sys.stdout.flush()
    return code


def build_parser():
    ap = argparse.ArgumentParser(
        description="起一個或多個 Claude issue session，每個 issue 印一行結果（輸出怎麼讀見 worktree-session references/cli.md「launch」）",
        epilog="一次起多個：每個 issue 各寫一組完整參數，中間用 --next 隔開，同時啟動；例："
               "--repo A --brief A/.worktrees/briefs/1.md --issue 1 --next --repo B --brief B/.worktrees/briefs/2.md --issue 2。"
               "結束碼：0 全部成功；2 參數或 brief 有誤，整批都沒起；3 找不到 orca；4 Orca 登記、建立或啟動失敗；"
               "5 brief 送達判不出來或停在信任對話框。3、4 在同一行附 fallback 指令。多個時取最大的一個，各 issue 看自己那一行。")
    ap.add_argument("--repo", required=True, help="repo 主 checkout 的絕對路徑")
    ap.add_argument("--brief", required=True, help="brief 檔路徑（通常 <repo>/.worktrees/briefs/<issue>.md）；啟動提示只送「請讀 <絕對路徑> 並照做」，session 自己讀檔")
    ap.add_argument("--issue", required=True, help="代號：worktree 名稱與 session 名稱用；全數字時當 GitHub issue 編號連結")
    ap.add_argument("--model", default=DEFAULT_MODEL, help=f"預設 {DEFAULT_MODEL}；使用者點名別的 model 時才換")
    ap.add_argument("--effort", default=DEFAULT_EFFORT, help=f"預設 {DEFAULT_EFFORT}")
    ap.add_argument("--base", help="base ref；預設取 brief frontmatter 的 base_ref（沒有 frontmatter 的舊 brief 取「Base ref：」那一行）")
    ap.add_argument("--abbr", help="session 名稱的縮寫；預設取 brief frontmatter 的 report_to（舊 brief 取「Report to：」那一行）")
    ap.add_argument("--comment", help="記在 Orca metadata 的註記（ClickUp 票號用）")
    ap.add_argument("--no-issue-link", action="store_true", help="代號是全數字但不是本 repo 的 GitHub issue 時用")
    return ap


def read_frontmatter(a, fields):
    """照 brief 的 frontmatter 補 a.base、a.abbr；有誤丟 FrontmatterError。"""
    def need(key, flag=None):
        if key not in fields:
            raise frontmatter.FrontmatterError(1, f"frontmatter 缺 {key}，補一行 `{key}: <值>`" + (f"或帶 {flag}" if flag else ""))
        return fields[key]

    issue, no = need("issue")
    if issue != a.issue:
        raise frontmatter.FrontmatterError(no, f"issue 是 {issue!r}，跟 --issue {a.issue!r} 不同；確認 --brief 沒指錯檔，再把兩邊改成一樣")
    if not a.base:
        base, no = need("base_ref", "--base")
        if re.search(r"[\s（(]", base):
            raise frontmatter.FrontmatterError(no, f"base_ref 只寫 ref 本身，說明移到內文：{base!r}")
        a.base = base
    if not a.abbr:
        report_to, no = need("report_to", "--abbr")
        m = re.match(r"(?:main|sub)-([a-z0-9]+)-", report_to)
        if not m:
            raise frontmatter.FrontmatterError(no, f"report_to 要以 main-<縮寫>-… 或 sub-<縮寫>-… 開頭，或帶 --abbr：{report_to!r}")
        a.abbr = m.group(1)


def prepare(a):
    """補齊 a 的 repo、brief、base、abbr；有誤回錯誤訊息，沒有回 None。"""
    a.repo = os.path.abspath(a.repo)
    a.brief = os.path.abspath(a.brief)
    if not re.fullmatch(r"[A-Za-z0-9._-]+", a.issue):
        return f"代號只能有英數、點、底線、連字號：{a.issue!r}"
    if not a.model or not a.effort:
        return "--model 與 --effort 不能是空值"
    try:
        brief_text = Path(a.brief).read_text()
    except OSError as e:
        return f"讀不到 brief：{e}"
    if not norm(brief_text):
        return "brief 是空的"
    try:
        fields = frontmatter.parse(brief_text, BRIEF_KEYS)
        if fields is not None:
            read_frontmatter(a, fields)
    except frontmatter.FrontmatterError as e:
        return f"brief {e}"
    if not a.base:
        m = re.match(r"[^\s（(]+", brief_field(brief_text, "Base ref") or "")
        a.base = m.group(0) if m else None
    if not a.base:
        return "brief 第一行不是 frontmatter 的 ---，也沒有「Base ref：」那一行，請補 frontmatter 或帶 --base"
    if not a.abbr:
        m = re.match(r"(?:main|sub)-([a-z0-9]+)-", brief_field(brief_text, "Report to") or "")
        a.abbr = m.group(1) if m else None
    if not a.abbr or not re.fullmatch(r"[a-z0-9]+", a.abbr):
        return "縮寫只能是小寫英數；沒帶 --abbr 時，沒有 frontmatter 的 brief 要有「Report to：main-<縮寫>-…」或「sub-<縮寫>-…」那一行"
    return None


def is_worktree_title(title, wt):
    """空 shell 分頁的標題：剛開時是 worktree 名稱，shell 起來後可能被改成路徑，有的截短（`../42`、`..kspaces/r/42`、`~/r/42`）。"""
    if not isinstance(title, str):
        return False
    name = os.path.basename(wt)
    return title == name or title.endswith("/" + name) or (len(title) > 2 and title.startswith("..") and wt.endswith(title[2:]))


def find_blank_tab(wt):
    """Orca 替新 worktree 開的空 shell 分頁的 handle；要在起 claude 之前呼叫，那時只有它和 setup 分頁。
    認不出唯一一個就回 None（留著不關）：setup 分頁有自己的標題，關錯會把還在跑的 setup 停掉。"""
    for i in range(5):
        if i:
            time.sleep(BOOT_POLL_SECONDS / 4)
        rc, listed = orca(["terminal", "list", "--worktree", f"path:{wt}", "--include-visual-layouts", "--json"],
                          timeout=FIND_TAB_SECONDS)
        if rc is None:
            return None
        tabs = [t for l in dig(listed, "result", "visualLayouts") or [] for t in dig(l, "root", "tabs") or []]
        blank = [dig(t, "panes", "handle") for t in tabs
                 if is_worktree_title(t.get("title"), wt) and dig(t, "panes", "type") == "terminal"
                 and not dig(t, "panes", "paneTitle")]
        if blank:
            return blank[0] if len(blank) == 1 else None
    return None


def launch(a, name):
    repo, prompt = a.repo, read_prompt(a.brief)
    fb = fallback_cmd(repo, a.issue, name, a.model, a.effort, a.brief)
    try:
        with REGISTER_LOCK:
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
                  "--base-branch", a.base]
        if a.issue.isdigit() and not a.no_issue_link:
            create += ["--issue", a.issue]
        if a.comment:
            create += ["--comment", a.comment]
        _, made = orca(create + ["--json"])
        wt = dig(made, "result", "worktree", "path")
        if not ok(made) or not wt:
            return emit("orca-failed", EXIT_ORCA_FAILED, stage="create", error=err_code(made), session=name,
                        next="建立失敗；先用 orca worktree list 確認沒有建出半個 worktree，再請使用者貼 fallback 那行", fallback=fb)
        branch = (dig(made, "result", "worktree", "branch") or "unknown").removeprefix("refs/heads/")
        blank = find_blank_tab(wt)
        # 不用 worktree create --agent claude：它不能把 -n 傳給 claude，名稱就得事後送 /rename 補
        # 也不把指令送進空分頁：那樣起的 claude 少了 Orca 補的 --plugin-dir，側邊欄點不開 subagent
        cmd = claude_cmd(name, a.model, a.effort, prompt)
        rc, term = orca(["terminal", "create", "--worktree", f"path:{wt}", "--command", cmd, "--json"])
        handle = dig(term, "result", "terminal", "handle")
        common = dict(worktree=wt, branch=branch, terminal=handle or "unknown", session=name)
        # rc 是 None＝等 orca 逾時：claude 可能已經起來，不算沒起成
        if rc is not None and not ok(term) and err_code(term) != "runtime_timeout":
            return emit("orca-failed", EXIT_ORCA_FAILED, stage="terminal", error=err_code(term), **common,
                        next="worktree 已建好但 claude 沒起成；先到該 worktree 確認沒有在跑的 claude 分頁，再請使用者貼 fallback 那行",
                        fallback=f"cd {shlex.quote(wt)} && {cmd}")
        if not handle:
            return emit("brief-unknown", EXIT_BRIEF_UNKNOWN, **common, brief="unknown", rename="at-launch",
                        next="回傳沒有終端機代號，請使用者到該分頁確認 session 有沒有起來、brief 有沒有收到；不重跑本腳本")
        if blank and blank != handle:
            orca(["terminal", "close", "--terminal", blank, "--tab", "--json"])
        brief_state = confirm_delivery(handle, prompt)
        if brief_state == "trust-dialog":
            return emit("brief-unknown", EXIT_BRIEF_UNKNOWN, **common, brief="unknown", rename="at-launch",
                        next="停在信任資料夾的對話框，請使用者到該分頁回答，並看 session 有沒有開始讀 brief；不代答、不補送、不重跑本腳本")
        if brief_state == "menu":
            return emit("brief-unknown", EXIT_BRIEF_UNKNOWN, **common, brief="unknown", rename="at-launch",
                        next="畫面停在選單或權限確認，session 可能還沒讀到 brief，請使用者到該分頁處理；不代答、不補送、不重跑本腳本")
        if brief_state == "unknown":
            return emit("brief-unknown", EXIT_BRIEF_UNKNOWN, **common, brief="unknown", rename="at-launch",
                        next="判不出 brief 有沒有送到，請使用者到該分頁看一眼；不補送、不重跑本腳本")
        return emit("launched", EXIT_OK, **common, brief=brief_state, rename="at-launch")
    except OrcaMissing:
        return emit("orca-missing", EXIT_NO_ORCA, session=name,
                    next="找不到 orca 指令，請使用者貼 fallback 那行到自己的 terminal 分頁", fallback=fb)


def launch_or_trace(a, name):
    try:
        return launch(a, name)
    except Exception:
        print(f"{a.issue}: 腳本出錯\n{traceback.format_exc()}", file=sys.stderr)
        return 1


def split_groups(argv):
    groups = [[]]
    for x in argv:
        if x == "--next":
            groups.append([])
        else:
            groups[-1].append(x)
    return groups


def main(argv=None):
    ap = build_parser()
    jobs = [ap.parse_args(g) for g in split_groups(sys.argv[1:] if argv is None else argv)]
    errors = [prepare(a) for a in jobs]
    seen = set()
    for i, a in enumerate(jobs):
        key = (a.repo, a.issue.lower())
        if not errors[i] and key in seen:
            errors[i] = "同一批裡同一個 repo 的代號重複"
        seen.add(key)
    if any(errors):
        for a, e in zip(jobs, errors):
            which = {"issue": a.issue} if len(jobs) > 1 else {}
            emit("usage", EXIT_USAGE, **which, error=e or "同一批有別的 issue 參數有誤，這個沒問題但也沒起")
        return EXIT_USAGE

    taken = open_session_names()
    names = []
    for a in jobs:
        names.append(sub_name(a.abbr, a.issue, taken))
        taken.add(names[-1])
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        return max(pool.map(launch_or_trace, jobs, names))


if __name__ == "__main__":
    sys.exit(main())
