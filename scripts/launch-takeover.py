#!/usr/bin/env python3
"""目前的 Claude session 換手：在同一個 checkout 開接手 session、確認接手提示送達，再把自己改名為【已交接】，印一行結果。
規則見 worktree-session references/cli.md「接手 session」；不變量：確認提示送達之後才改名（沒起來就標成已交接，
使用者會兩邊都找不到人）、開過分頁之後不再印會多開一個 session 的 fallback、不替使用者回答信任資料夾的對話框。"""
import argparse
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("launch_issue_session", Path(__file__).resolve().parent / "launch-issue-session.py")
lis = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lis)

MARK = "【已交接】"
NAME = r"(?:main-[a-z0-9]+-\d{4}-\d+|sub-[a-z0-9]+-[a-z0-9._-]+)"
EXIT_RENAME_FAILED = 6


def split_name(name):
    """(原名, 編號)；沒有編號算 1。"""
    m = re.fullmatch(r"(.*?)(?:\((\d+)\))?", name.removeprefix(MARK), re.S)
    return m.group(1), int(m.group(2) or 1)


def own_session():
    pid = os.environ.get("CLAUDE_PID", "")
    try:
        data = json.loads((lis.SESSIONS_DIR / f"{pid}.json").read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def current_model(me):
    """(目前的 model, 確不確定)；讀不到回 (None, False)。啟動參數不會跟著 /model 變，所以從 session 紀錄讀。
    以主對話最後一次送出的請求為準：回應的記錄可能在工具開跑後兩秒多還沒寫進去（2027-01-02 實測），
    剛換 model 就換手會讀到換之前的；紀錄裡沒有請求時才退回用它，算不確定。"""
    try:
        logs = sorted((lis.SESSIONS_DIR.parent / "projects").glob(f"*/{me['sessionId']}.jsonl"), key=lambda p: p.stat().st_mtime)
        lines = logs[-1].read_bytes().split(b"\n")
    except (KeyError, IndexError, OSError):
        return None, False
    replied = None
    for line in reversed(lines):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        kind = lis.dig(d, "type")
        if kind == "api-request" and str(d.get("querySource")).startswith("repl_main_thread"):
            model = lis.dig(d, "params", "model")
            if isinstance(model, str) and model:
                return model, True
        elif kind == "assistant" and not replied and not d.get("isSidechain"):
            model = lis.dig(d, "message", "model")
            # API 錯誤之類由 Claude Code 自己補的回應，model 是 <synthetic>
            if isinstance(model, str) and not model.startswith("<"):
                replied = model
    return replied, False


def fill_settings(a, me):
    """沒帶的 --model／--effort 各自沿用目前 session 的值；回傳 (讀不到、改用預設值的那幾項, model 是不是沒確認到)。"""
    if a.terminal:  # 分頁早就開好，目前 session 的值說明不了它用什麼
        a.model, a.effort = a.model or "unknown", a.effort or "unknown"
        return [], False
    missing, stale = [], False
    if a.model is None:
        a.model, sure = current_model(me)
        stale = bool(a.model) and not sure
        if not a.model:
            a.model = lis.DEFAULT_MODEL
            missing.append("model")
    if a.effort is None:
        a.effort = os.environ.get("CLAUDE_EFFORT", "").strip()  # Claude Code 每次跑 Bash 都放當下的 effort
        if not a.effort:
            a.effort = lis.DEFAULT_EFFORT
            missing.append("effort")
    return missing, stale


def main_checkout(checkout):
    p = subprocess.run(["git", "-C", checkout, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                       capture_output=True, text=True)
    common = Path(p.stdout.strip())
    return common.parent if p.returncode == 0 and common.name == ".git" else Path(checkout)


def next_name(base, checkout):
    """編號取還開著的同名 session（含自己）與主 checkout 交接卡檔名裡最大的再加 1。"""
    cards = [p.stem for p in (main_checkout(checkout) / ".worktrees" / "handoff").glob("*.md")]
    used = [k for b, k in map(split_name, [*lis.open_session_names(), *cards]) if b == base]
    return f"{base}({max([1, *used]) + 1})"


def first_sentence(old):
    return f"接手自 {old}，第一次回覆的第一行寫出這一句。"


def takeover_prompt(a, old):
    text = (f"{first_sentence(old)}請先讀交接卡 {a.card}。"
            f"下一步：{a.step.rstrip('。')}。授權不延續，需要時重新問使用者。")
    return text + (f"Report to: {a.report_to}" if a.report_to else "")


def build_parser():
    ap = argparse.ArgumentParser(
        description="換手：開接手 session、確認提示送達、把目前的 session 改名為【已交接】，印一行結果（怎麼讀見 worktree-session references/cli.md「接手 session」）",
        epilog="結束碼：0 完成；2 參數有誤，沒有開；3 找不到 orca；4 Orca 啟動失敗；5 提示送達判不出來，沒有改名，照 next 帶 --terminal 重跑；"
               "6 新 session 已接手但改名指令沒送出去。")
    # 不從 session 檔的 cwd 或 shell 的 cwd 猜：中途換到 worktree 的 session，前者仍是啟動時的目錄（2026-12-28 實測）
    ap.add_argument("--worktree", required=True, help="目前 checkout 的絕對路徑（在 issue worktree 就給那個 worktree）")
    ap.add_argument("--card", required=True, help="已寫好的 session 交接卡絕對路徑")
    ap.add_argument("--step", required=True, help="下一步，一句話；要新 session 另外讀的檔（例如 brief）也寫在這裡")
    ap.add_argument("--report-to", help="接手 sub session 時照抄原 brief 的 report_to；接手盤點 session 時不帶")
    ap.add_argument("--base-name", help="目前 session 的名稱不是 main-<縮寫>-<MMDD>-<n> 或 sub-<縮寫>-<代號> 時，照 cli.md「session 名稱」取一個原名")
    ap.add_argument("--terminal", help="接續用：上一次已開好的分頁的 handle，只確認送達與改名、不再開分頁；跟 --session 一起帶")
    ap.add_argument("--session", help="接續用：那個分頁的 session 名稱（上一次輸出的 session=）")
    ap.add_argument("--model", help=f"預設沿用目前 session 正在用的；讀不到才用 {lis.DEFAULT_MODEL}，輸出會寫 not-inherited=")
    ap.add_argument("--effort", help=f"預設沿用目前 session 正在用的；讀不到才用 {lis.DEFAULT_EFFORT}，輸出會寫 not-inherited=")
    return ap


def prepare(a, me):
    """補齊 a；有誤回錯誤訊息，沒有回 None。"""
    if not isinstance(me.get("name"), str):
        return "讀不到目前 session 的名稱（~/.claude/sessions/$CLAUDE_PID.json）；要在接手前的那個 Claude session 裡用 Bash 跑"
    a.base_name = a.base_name or split_name(me["name"])[0]
    if not re.fullmatch(NAME, a.base_name):
        return f"原名 {a.base_name!r} 不是 main-<縮寫>-<MMDD>-<n> 或 sub-<縮寫>-<代號>，帶 --base-name 指定（不含編號）"
    if not os.path.isabs(a.worktree) or not os.path.isdir(a.worktree):
        return f"--worktree 要是存在的絕對路徑：{a.worktree!r}"
    if not os.path.isabs(a.card):
        return f"--card 要是絕對路徑：{a.card!r}"
    try:
        if not Path(a.card).read_text().strip():
            return "交接卡是空的"
    except (OSError, ValueError) as e:
        return f"讀不到交接卡：{e}"
    if bool(a.terminal) != bool(a.session):
        return "--terminal 與 --session 要一起帶"
    a.step = " ".join(a.step.split())
    a.report_to = " ".join((a.report_to or "").split())
    if not a.step or a.model == "" or a.effort == "":
        return "--step、--model、--effort 不能是空值"
    return None


def rename_self(current):
    """回傳 sent／already／no-handle／failed。改名可能等這一輪結束才生效，所以只確認送出、不讀回。"""
    if current.startswith(MARK):
        return "already"
    handle = os.environ.get("ORCA_TERMINAL_HANDLE")
    if not handle:
        return "no-handle"
    try:
        _, sent = lis.orca(["terminal", "send", "--terminal", handle, "--text", f"/rename {MARK}{current}", "--enter", "--json"])
    except lis.OrcaMissing:
        return "failed"
    return "sent" if lis.ok(sent) else "failed"


def launch(a, current, missing, stale):
    old = current.removeprefix(MARK)
    name = a.session or next_name(a.base_name, a.worktree)
    prompt = takeover_prompt(a, old)
    cmd = lis.claude_cmd(name, a.model, a.effort, prompt)
    fallback = f"cd {shlex.quote(a.worktree)} && {cmd}"
    manual = f"請使用者在本分頁打 /rename {MARK}{old}"
    settings = dict(model=a.model, effort=a.effort)
    note = ""
    if missing:
        settings["not-inherited"] = ",".join(missing)
        note = "告訴使用者：讀不到目前 session 的 " + "、".join(f"{k}，新 session 用預設的 {getattr(a, k)}" for k in missing) + "；"
    if stale:
        settings["unconfirmed"] = "model"
        note += f"告訴使用者：model 取自紀錄裡最後一則回應（{a.model}），不是這次請求，剛換過 model 的話新 session 可能還是舊的；"
    handle = a.terminal
    if not handle:
        try:
            rc, term = lis.orca(["terminal", "create", "--worktree", f"path:{a.worktree}", "--focus", "--command", cmd, "--json"])
        except lis.OrcaMissing:
            return lis.emit("orca-missing", lis.EXIT_NO_ORCA, session=name, **settings, rename="not-sent",
                            next=f"{note}找不到 orca 指令，新 session 沒有啟動，請使用者貼 fallback 那行到自己的 terminal 分頁；新分頁起來後{manual}",
                            fallback=fallback)
        handle = lis.dig(term, "result", "terminal", "handle")
    flags = "".join(f" --{k} {shlex.quote(v)}" for k, v in (("model", a.model), ("effort", a.effort)) if v != "unknown")
    again = (f"重跑同一條指令並加 --terminal {handle or '<那個分頁的 handle>'} --session {shlex.quote(name)}"
             f"{flags}（只確認送達與改名，不再開分頁）")
    common = dict(terminal=handle or "unknown", session=name, **settings)
    if not handle:
        find = f"先用 orca terminal list 找名稱是 {name} 的分頁，有就{again}"
        # rc 是 None＝等 orca 逾時：claude 可能已經起來，不算沒起成
        if rc is not None and not lis.ok(term) and lis.err_code(term) != "runtime_timeout":
            return lis.emit("orca-failed", lis.EXIT_ORCA_FAILED, error=lis.err_code(term), **common, rename="not-sent",
                            next=f"{note}{find}；沒有才原樣重跑一次，再失敗就請使用者貼 fallback 那行，新分頁起來後{manual}", fallback=fallback)
        return lis.emit("prompt-unknown", lis.EXIT_BRIEF_UNKNOWN, **common, prompt="unknown", rename="not-sent",
                        next=f"{note}{find}；沒有就請使用者看一眼有沒有新分頁，不原樣重跑")
    try:
        state = lis.confirm_delivery(handle, prompt, first_sentence(old))
    except lis.OrcaMissing:
        state = "unknown"
    # menu 是已見到提示、之後停在權限確認，算送達
    if state not in ("delivered", "resent", "menu"):
        why = ("停在信任資料夾的對話框，請使用者到新分頁回答，不代答；回答後" if state == "trust-dialog"
               else "判不出提示有沒有送到，用 orca terminal read --screen 看新分頁；還在啟動或停在空提示時")
        return lis.emit("prompt-unknown", lis.EXIT_BRIEF_UNKNOWN, **common, prompt=state, rename="not-sent",
                        next=f"{note}{why}{again}；兩次都判不出來就請使用者確認新分頁已接手，再{manual}")
    renamed = rename_self(current)
    todo = [f"回覆最後一行寫「已交給 `{name}`，本分頁（`{old}`）可關」，不再寫這個 working tree"]
    if renamed in ("failed", "no-handle"):
        todo.insert(0, manual)
    if state == "menu":
        todo.insert(0, "新分頁停在選單或權限確認，請使用者到那裡處理，不代答")
    return lis.emit("handed-off", EXIT_RENAME_FAILED if renamed == "failed" else lis.EXIT_OK,
                    **common, prompt=state, rename=renamed, next=note + "；".join(todo))


def main(argv=None):
    a = build_parser().parse_args(argv)
    me = own_session()
    error = prepare(a, me)
    if error:
        return lis.emit("usage", lis.EXIT_USAGE, error=error)
    return launch(a, me["name"], *fill_settings(a, me))


if __name__ == "__main__":
    sys.exit(main())
