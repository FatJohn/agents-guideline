#!/usr/bin/env python3
"""唯讀判定一個 Codex issue session 是否可以送出 `/exit`。

這支檢查解開 worktree-clean-check.py 的循環：原本 checker 在 Codex
process 還活著時必定擋下，但關掉 Codex 之前又需要先知道 worktree 已經
完成。它只在完整證據都對上時，把「精確的 target PID」傳給既有 checker
作為內部例外；不送 `/exit`、不關 terminal、不刪 worktree，也不等同於
`--user-authorized`。

任何輸出讀不懂、關係不明、背景工作仍在跑或找不到 transcript 都 fail
closed，exit 1。只有 exit 0 才表示盤點者可以對指定 target handle 送出
`/exit`，送出後仍必須重新跑完整 worktree-clean-check.py。
"""

from __future__ import annotations

import argparse
from datetime import datetime
import importlib.util
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


TIMEOUT = 30
IDLE_STATES = {"done", "idle", "exited", "stopped"}
CODEX_NAMES = {"codex", "codex-cli"}
HANDLE_RE_TEMPLATE = r"(?:^|[ .])(?:ORCA_TERMINAL_HANDLE(?:\s*=\s*|['\"]\s*=\s*)['\"]?){handle}(?:['\"]|\s|$)"
TOOL_CALL_KINDS = {"custom_tool_call", "function_call"}
TOOL_OUTPUT_KINDS = {"custom_tool_call_output", "function_call_output"}
NON_TOOL_ITEM_KINDS = {
    "message", "reasoning", "additional_tools", "agent_message", "compaction", "configuration_update",
}
TOP_LEVEL_ITEM_KINDS = {
    "compacted", "event_msg", "inter_agent_communication_metadata", "response_item", "session_meta",
    "token_usage_record", "turn_context", "world_state",
}
OUTPUT_FOR_CALL = {
    "custom_tool_call": "custom_tool_call_output",
    "function_call": "function_call_output",
}
SESSION_START_SKEW_SECONDS = 10 * 60


def _load_worktree_checker():
    path = Path(__file__).resolve().with_name("worktree-clean-check.py")
    spec = importlib.util.spec_from_file_location("worktree_clean_check_for_codex_exit", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"無法載入 {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


wcc = _load_worktree_checker()


def run_command(command):
    """執行唯讀命令；回傳 `(returncode, stdout, stderr)`，不拋出外部錯誤。"""
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, "", str(exc)
    return result.returncode, result.stdout, result.stderr


def run_json(orca, args):
    rc, out, err = run_command([orca, *args, "--json"])
    if rc != 0:
        return None, f"`{' '.join([orca, *args])}` 失敗：{(err or out).strip() or f'exit {rc}'}"
    try:
        value = json.loads(out)
    except (TypeError, ValueError) as exc:
        return None, f"`{' '.join([orca, *args])}` JSON 讀不懂：{exc}"
    if not isinstance(value, dict):
        return None, f"`{' '.join([orca, *args])}` JSON 不是 object"
    result = value.get("result", value)
    if not isinstance(result, dict):
        return None, f"`{' '.join([orca, *args])}` result 不是 object"
    return result, None


def terminal_show(orca, handle):
    return run_json(orca, ["terminal", "show", "--terminal", handle])


def terminal_list(orca, worktree):
    return run_json(orca, ["terminal", "list", "--worktree", f"path:{worktree}"])


def worktree_ps(orca):
    return run_json(orca, ["worktree", "ps", "--agent-wait"])


def _terminal_from_result(result):
    terminal = result.get("terminal")
    return terminal if isinstance(terminal, dict) else None


def _terminals_from_result(result):
    terminals = result.get("terminals")
    return terminals if isinstance(terminals, list) and all(isinstance(t, dict) for t in terminals) else None


def _worktrees_from_result(result):
    worktrees = result.get("worktrees")
    return worktrees if isinstance(worktrees, list) and all(isinstance(w, dict) for w in worktrees) else None


def _realpath(value):
    try:
        return os.path.realpath(os.fspath(value))
    except TypeError:
        return ""


def codex_home_path():
    return Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex"))


def normalize_name(value):
    """把接手標記與 brief 的說明尾巴移除，只留 session 名稱。"""
    value = str(value).strip()
    value = re.split(r"[（(]", value, maxsplit=1)[0].strip()
    value = re.sub(r"^【已交接】", "", value).strip()
    return re.sub(r"\(\d+\)$", "", value).strip()


def brief_report_to(brief):
    try:
        lines = brief.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        return None, f"brief 讀取失敗：{exc}"
    if not lines or lines[0].strip() != "---":
        return None, "brief 沒有可辨識的 frontmatter"
    for line in lines[1:]:
        if line.strip() == "---":
            break
        match = re.match(r"^report_to:\s*(.*?)\s*$", line)
        if match:
            value = match.group(1).strip().strip("'\"")
            value = normalize_name(value)
            if value:
                return value, None
            return None, "brief 的 report_to 是空值"
    return None, "brief frontmatter 缺少 report_to"


def markdown_references(text):
    references = []
    for raw in re.findall(r"[^\s'\"`]+", text):
        candidate = Path(raw.rstrip(".,);]"))
        if candidate.suffix.lower() == ".md":
            references.append(candidate)
    return list(dict.fromkeys(references))


def brief_root_error(repo):
    worktrees = Path(repo, ".worktrees")
    brief_root = worktrees / "briefs"
    if worktrees.is_symlink():
        return "repo .worktrees 是 symlink，無法信任 brief 根目錄"
    if not worktrees.is_dir():
        return "找不到 repo .worktrees 目錄，無法信任 brief 根目錄"
    if brief_root.is_symlink():
        return "repo .worktrees/briefs 是 symlink，無法信任 brief 根目錄"
    if not brief_root.is_dir():
        return "找不到 repo .worktrees/briefs 目錄，無法信任 brief 根目錄"
    return None


def brief_candidates(text, repo):
    brief_root = Path(repo, ".worktrees", "briefs")
    return [candidate for candidate in markdown_references(text)
            if candidate.is_absolute() and candidate.parent == brief_root]


def validate_brief(candidates, source):
    if len(candidates) != 1:
        return None, f"{source} 沒有唯一且位於 repo .worktrees/briefs/ 的 brief"
    brief = candidates[0]
    if brief.suffix != ".md":
        return None, f"{source} brief 必須使用小寫 .md：{brief}"
    if any(parent.is_symlink() for parent in (brief.parent.parent, brief.parent, brief)) or not brief.is_file():
        return None, f"brief 不是 regular file：{brief}"
    return brief, None


def validate_brief_references(text, repo, source, *, required):
    root_error = brief_root_error(repo)
    if root_error:
        return None, root_error
    references = markdown_references(text)
    if not references:
        if required:
            return None, f"{source} 沒有唯一且位於 repo .worktrees/briefs/ 的 brief"
        return None, None
    candidates = brief_candidates(text, repo)
    if len(references) != 1 or len(candidates) != 1:
        return None, f"{source} 沒有唯一且位於 repo .worktrees/briefs/ 的 brief"
    return validate_brief(candidates, source)


def brief_from_prompt(prompt, repo):
    if not isinstance(prompt, str) or not prompt.strip():
        return None, "Codex agent 缺少 prompt，無法驗證目前 prompt 狀態"
    return validate_brief_references(prompt, repo, "Codex agent prompt", required=False)


def transcript_user_prompts(content, worktree):
    """按 rollout 順序收集實際 user，跳過注入 envelope 並去掉雙 schema mirror。"""
    parsed = []
    for line in content.splitlines():
        try:
            item = json.loads(line)
        except (TypeError, ValueError):
            continue
        if isinstance(item, dict):
            parsed.append(item)
    user_prompts = []
    previous_user = None
    previous_user_was_mirror = False
    for item in parsed:
        texts = None
        schema = None
        if item.get("type") == "event_msg":
            payload = item.get("payload")
            user_item = payload.get("item") if isinstance(payload, dict) and payload.get("type") == "item_completed" else None
            if isinstance(user_item, dict) and user_item.get("type") == "UserMessage":
                schema = "event_msg"
                parts = user_item.get("content")
                texts = [part.get("text") for part in parts
                         if isinstance(part, dict) and isinstance(part.get("text"), str)] \
                        if isinstance(parts, list) else []
        elif item.get("type") == "response_item":
            payload = item.get("payload")
            if isinstance(payload, dict) and payload.get("type") == "message" and payload.get("role") == "user":
                schema = "response_item"
                parts = payload.get("content")
                texts = [part.get("text") for part in parts
                         if isinstance(part, dict) and isinstance(part.get("text"), str)] \
                        if isinstance(parts, list) else []
        if texts is None or schema is None:
            previous_user = None
            previous_user_was_mirror = False
            continue
        if not user_prompts and is_initial_context(payload, schema, texts, worktree):
            previous_user = None
            previous_user_was_mirror = False
            continue
        current = (schema, "\n".join(texts))
        is_mirror = (
            previous_user is not None
            and not previous_user_was_mirror
            and previous_user[0] != current[0]
            and previous_user[1] == current[1]
        )
        if not is_mirror:
            user_prompts.append(texts)
        previous_user = current
        previous_user_was_mirror = is_mirror
    return user_prompts


def brief_from_transcript(content, repo, worktree):
    """按 rollout 順序取第一個實際 user，跳過 Codex 注入的 AGENTS envelope。"""
    user_prompts = transcript_user_prompts(content, worktree)
    if user_prompts:
        return validate_brief_references("\n".join(user_prompts[0]), repo,
                                         "Codex transcript 原始派工 prompt", required=True)
    return None, "Codex transcript 沒有原始 user prompt，無法綁定 brief"


def transcript_followup_error(content, worktree):
    if len(transcript_user_prompts(content, worktree)) > 1:
        return "Codex transcript 原始派工 prompt 後有新的 user prompt，無法確認仍是同一項工作"
    return None


def is_initial_context(payload, schema, texts, worktree):
    """Only skip the initial Codex instructions, never a user-authored lookalike."""
    metadata = payload.get("internal_chat_message_metadata_passthrough")
    if "internal_chat_message_metadata_passthrough" not in payload:
        return len(texts) == 1 and is_agents_envelope(texts, worktree)
    if schema != "response_item" or not isinstance(metadata, dict):
        return False
    parts = payload.get("content")
    if (not isinstance(parts, list) or len(parts) != len(texts) or not texts
            or any(part.get("type") != "input_text" for part in parts)
            or not is_agents_envelope(texts[:1], worktree)):
        return False
    kinds = metadata.get("content_item_kinds")
    sources = metadata.get("content_item_metadata")
    instructions = {"provenance": {"type": "agents_md"}}
    if len(texts) == 1:
        return kinds == ["agents_md.instructions"] and sources == [instructions]
    if (len(texts) != 2 or kinds != ["agents_md.instructions", "environments.environment_context"]
            or sources != [instructions, {"provenance": {"type": "harness", "hook": False}}]):
        return False
    if not texts[1].strip().startswith("<environment_context>"):
        return False
    try:
        env = ET.fromstring(texts[1])
    except ET.ParseError:
        return False
    directories = env.findall("cwd")
    return (env.tag == "environment_context" and len(directories) == 1
            and directories[0].text == str(worktree))


def is_agents_envelope(texts, worktree):
    lines = "\n".join(texts).splitlines()
    if len(lines) < 4 or lines[1] != "" or lines[2] != "<INSTRUCTIONS>":
        return False
    prefix = "# AGENTS.md instructions for "
    if not lines[0].startswith(prefix):
        return False
    injected_worktree = Path(lines[0][len(prefix):].strip())
    if not injected_worktree.is_absolute() or _realpath(injected_worktree) != _realpath(worktree):
        return False
    return lines[-1] == "</INSTRUCTIONS>"


def agent_values(agent):
    values = []
    for key in ("address", "terminalHandle", "handle", "terminal"):
        value = agent.get(key)
        if isinstance(value, str) and value:
            values.append(value)
    pane_key = agent.get("paneKey")
    if isinstance(pane_key, str) and pane_key:
        values.append(pane_key)
    return values


def agent_matches(agent, handle, tab_id=None):
    values = agent_values(agent)
    if handle in values:
        return True
    return bool(tab_id and any(value.startswith(f"{tab_id}:") for value in values))


def all_agents(worktrees):
    agents = []
    for worktree in worktrees:
        listed = worktree.get("agents")
        if not isinstance(listed, list) or not all(isinstance(agent, dict) for agent in listed):
            continue
        agents.extend(listed)
    return agents


def terminal_identity(terminal, *, include_runtime=True):
    if terminal is None:
        return None
    fields = (
        "handle", "tabId", "worktreePath", "ptyId", "incarnationId", "executionHostId",
        "worktreeId", "leafId", "connected", "writable", "orphaned", "agentIdentity",
    )
    if include_runtime:
        fields += ("paneRuntimeId",)
    # Preserve JSON types: in Python 1 == True and 0 == False.
    return json.dumps({key: terminal[key] for key in fields if key in terminal}, sort_keys=True)


def terminal_list_matches(listed, target):
    # Orca list can omit paneRuntimeId even when show reports it.
    include_runtime = "paneRuntimeId" in listed
    return terminal_identity(listed, include_runtime=include_runtime) == terminal_identity(
        target, include_runtime=include_runtime
    )


def terminal_is_live(terminal):
    connected = terminal.get("connected")
    writable = terminal.get("writable")
    pty_id = terminal.get("ptyId")
    if connected is True or writable is True or pty_id not in (None, ""):
        return True
    if connected is False and writable is False and pty_id in (None, ""):
        return False
    return None


def validate_terminals(target, inventory, listed, repo, worktree):
    problems = []
    if target is None:
        problems.append("Orca target terminal show 沒有 terminal object")
    else:
        if target.get("handle") != target.get("_expected_handle"):
            problems.append("Orca target handle 與指定值不一致")
        if not target.get("tabId"):
            problems.append("Orca target 缺少 tabId")
        if target.get("connected") is not True or target.get("writable") is not True:
            problems.append("Orca target 沒有 connected=true 且 writable=true")
        if target.get("orphaned") is not False:
            problems.append("Orca target orphaned 不是明確的 false")
        if _realpath(target.get("worktreePath")) != _realpath(worktree):
            problems.append("Orca target worktreePath 與指定 physical worktree 不一致")
        if target.get("agentIdentity") != "codex":
            problems.append("Orca target 不是明確的 Codex terminal")

    if inventory is None:
        problems.append("Orca inventory terminal show 沒有 terminal object")
    else:
        if inventory.get("handle") != inventory.get("_expected_handle"):
            problems.append("Orca inventory handle 與指定值不一致")
        if not inventory.get("tabId"):
            problems.append("Orca inventory 缺少 tabId")
        if inventory.get("connected") is not True or inventory.get("writable") is not True:
            problems.append("Orca inventory 沒有 connected=true 且 writable=true")
        if inventory.get("orphaned") is not False:
            problems.append("Orca inventory orphaned 不是明確的 false")
        if inventory.get("agentIdentity") != "codex":
            problems.append("Orca inventory 不是明確的 Codex terminal")
        if _realpath(inventory.get("worktreePath")) != _realpath(repo):
            problems.append("Orca inventory worktreePath 與指定 repo 不一致")
        if target is not None and inventory.get("handle") == target.get("handle"):
            problems.append("inventory terminal 與 target terminal 相同")

    if listed is None:
        problems.append("Orca terminal list 輸出不是可信的 terminals 清單")
    else:
        target_handle = target.get("_expected_handle") if target else None
        matches = [t for t in listed if t.get("handle") == target_handle]
        if len(matches) != 1:
            problems.append("Orca terminal list 沒有唯一的 target terminal")
        elif not terminal_list_matches(matches[0], target):
            problems.append("Orca terminal list 與 show 的 target terminal 身分或狀態不一致")
        for terminal in listed:
            handle = terminal.get("handle", "<unknown>")
            if handle == target_handle:
                continue
            live = terminal_is_live(terminal)
            if live is True:
                problems.append(f"target worktree 還有其他 live terminal：{handle}")
            elif live is None:
                problems.append(f"無法判定 target worktree 的其他 terminal 是否 live：{handle}")
    return problems


def parse_ps(output):
    processes = []
    for line in output.splitlines():
        match = re.match(r"^\s*(\d+)\s+(\S+)\s+(.*)$", line)
        if match:
            processes.append((int(match.group(1)), match.group(2), match.group(3)))
    return processes


def exact_handle_in_args(args, handle):
    pattern = HANDLE_RE_TEMPLATE.format(handle=re.escape(handle))
    return re.search(pattern, args) is not None


def process_cwd(pid):
    rc, out, err = run_command(["lsof", "-a", "-d", "cwd", "-p", str(pid), "-Fn"])
    if rc != 0:
        return None, f"lsof 無法讀取 Codex PID {pid} 的 cwd：{(err or out).strip() or f'exit {rc}'}"
    paths = [line[1:] for line in out.splitlines() if line.startswith("n")]
    if len(paths) != 1:
        return None, f"lsof 沒有唯一列出 Codex PID {pid} 的 cwd"
    return _realpath(paths[0]), None


def process_session_ids(pid):
    rc, out, err = run_command(["lsof", "-a", "-p", str(pid), "-Fn"])
    if rc != 0:
        return None, f"lsof 無法讀取 Codex PID {pid} 的 open files：{(err or out).strip() or f'exit {rc}'}"
    lock_root = codex_home_path() / "thread-writer-locks"
    if lock_root.is_symlink() or not lock_root.is_dir():
        return None, "找不到可信的 Codex thread-writer-locks 目錄，無法把 process 綁定到 session"
    session_ids = []
    for line in out.splitlines():
        if not line.startswith("n"):
            continue
        path = Path(line[1:])
        if path.parent != lock_root or path.is_symlink() or path.suffix != ".lock":
            continue
        session_id = path.stem
        if session_id:
            session_ids.append(session_id)
    return set(session_ids), None


def find_target_process(handle, worktree, target_session_id):
    rc, out, err = run_command(["ps", "-axo", "pid=,comm=,args="])
    if rc != 0:
        return None, [f"ps 無法讀取 Codex process：{(err or out).strip() or f'exit {rc}'}"]
    matches = []
    for pid, comm, args in parse_ps(out):
        if Path(comm).name not in CODEX_NAMES or "app-server" in args:
            continue
        if exact_handle_in_args(args, handle):
            matches.append((pid, comm, args))
    if len(matches) != 1:
        return None, [f"找不到唯一綁定 target handle 的 Codex process（找到 {len(matches)} 個）"]
    pid, _, _ = matches[0]
    cwd, problem = process_cwd(pid)
    if problem:
        return None, [problem]
    if cwd != _realpath(worktree):
        return None, [f"Codex PID {pid} 的 physical cwd 不等於 target worktree"]
    session_ids, problem = process_session_ids(pid)
    if problem:
        return None, [problem]
    # A Codex process can keep more than one writer lock while nested turns
    # are alive.  The safety property we need is that the process selected by
    # the target handle is definitely the process holding this target session's
    # lock; a replacement process has only its new session lock.
    if target_session_id not in session_ids:
        return None, [f"Codex PID {pid} 沒有持有指定 target session lock：{sorted(session_ids)}"]
    rc, started, err = run_command(["ps", "-p", str(pid), "-o", "lstart="])
    if rc != 0 or not started.strip():
        return None, [f"ps 無法讀取 Codex PID {pid} 的啟動時間：{(err or started).strip() or f'exit {rc}'}"]
    try:
        started_at = datetime.strptime(started.strip(), "%a %b %d %H:%M:%S %Y").timestamp()
    except ValueError as exc:
        return None, [f"Codex PID {pid} 的啟動時間格式不明：{exc}"]
    return (pid, started_at), []


def session_metas(content):
    metas = []
    for line in content.splitlines():
        try:
            item = json.loads(line)
        except (TypeError, ValueError):
            continue
        if not isinstance(item, dict):
            continue
        if item.get("type") != "session_meta":
            continue
        payload = item.get("payload")
        if not isinstance(payload, dict):
            return None
        metas.append(payload)
    return metas


def session_meta(content):
    metas = session_metas(content)
    if metas is None or len(metas) != 1:
        return None
    return metas[0]


def session_identifier(meta):
    if not isinstance(meta, dict):
        return None
    session_id = meta.get("session_id")
    legacy_id = meta.get("id")
    if not isinstance(session_id, str) or not session_id.strip():
        return None
    if legacy_id is not None and legacy_id != session_id:
        return None
    return session_id


def session_timestamp(meta):
    value = meta.get("timestamp") if isinstance(meta, dict) else None
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def find_transcript(worktree, target_session_id, process_started_at=None):
    if not isinstance(target_session_id, str) or not target_session_id.strip():
        return None, "沒有指定 target Codex session_id，無法把 transcript 綁定到 target process"
    codex_home = codex_home_path()
    sessions = codex_home / "sessions"
    if not sessions.is_dir() or sessions.is_symlink():
        return None, "找不到可信的 Codex sessions 目錄"
    matches = []
    try:
        paths = list(sessions.rglob("rollout-*.jsonl"))
    except OSError as exc:
        return None, f"Codex sessions 目錄讀取失敗：{exc}"
    for path in paths:
        if path.is_symlink() or not path.is_file():
            continue
        try:
            content = path.read_text(encoding="utf-8")
            meta = session_meta(content)
        except (OSError, UnicodeError) as exc:
            return None, f"Codex transcript {path} 讀取失敗：{exc}"
        if not isinstance(meta, dict):
            # A duplicate session_meta is only relevant if one of its entries
            # claims the target ID; unrelated malformed transcripts do not
            # block an otherwise uniquely bound target.
            candidates = session_metas(content)
            if candidates is not None and any(session_identifier(candidate) == target_session_id
                                              for candidate in candidates):
                return None, f"Codex transcript {path} 的 target session_id 沒有唯一 session_meta"
            continue
        if session_identifier(meta) != target_session_id:
            continue
        if _realpath(meta.get("cwd")) != _realpath(worktree):
            return None, f"Codex transcript {path} 的 target session_id 綁到不同的 physical cwd"
        # Codex's first rollout for a session is the only independent binding
        # between the read-back session_id and the transcript path.  Do not let
        # a caller select a copied/continuation transcript whose metadata was
        # rewritten to a different ID; the session ID must also be the UUID
        # suffix produced by the runtime.
        if not path.name.endswith(f"-{target_session_id}.jsonl"):
            continue
        if process_started_at is not None:
            session_started_at = session_timestamp(meta)
            if session_started_at is None:
                return None, f"Codex transcript {path} 缺少可信的 session timestamp"
            if abs(session_started_at - process_started_at) > SESSION_START_SKEW_SECONDS:
                return None, f"Codex transcript {path} 的 session timestamp 與 target process 啟動時間不一致"
        try:
            mtime = path.stat().st_mtime
        except OSError as exc:
            return None, f"Codex transcript {path} metadata 讀取失敗：{exc}"
        matches.append((mtime, path, content, meta))
    if not matches:
        return None, "找不到匹配 target worktree 的 Codex transcript"
    if len(matches) != 1:
        return None, f"target session_id 對應到 {len(matches)} 份 Codex transcript，無法唯一綁定"
    return matches[0], None


def inspect_transcript(match):
    _, path, content, meta = match
    calls = {}
    outputs = set()
    seen_assistant = False
    last = None
    for line in content.splitlines():
        try:
            item = json.loads(line)
        except (TypeError, ValueError):
            return None, f"Codex transcript {path} 有無法解析的 JSONL"
        if not isinstance(item, dict):
            return None, f"Codex transcript {path} 有非 object 的 JSONL item"
        item_type = item.get("type")
        if item_type not in TOP_LEVEL_ITEM_KINDS:
            return None, f"Codex transcript {path} 有未知的頂層 item type：{item_type!r}"
        if item_type != "response_item":
            continue
        if not isinstance(item.get("payload"), dict):
            return None, f"Codex transcript {path} 的 response_item payload 不是 object"
        payload = item["payload"]
        kind = payload.get("type")
        if kind in TOOL_CALL_KINDS:
            call_id = payload.get("call_id")
            name = payload.get("name")
            if not isinstance(call_id, str) or not call_id.strip():
                return None, f"Codex transcript {path} 有沒有 call_id 的 tool call"
            if not isinstance(name, str) or not name.strip():
                return None, f"Codex transcript {path} 有沒有 name 的 tool call：{call_id}"
            if call_id in calls or call_id in outputs:
                return None, f"Codex transcript {path} 有重複的 tool call：{call_id}"
            if payload.get("status") != "completed":
                return None, f"Codex transcript 有尚未完成的 tool call：{call_id}"
            if kind == "custom_tool_call":
                input_value = payload.get("input")
                if not isinstance(input_value, str) or not input_value.strip():
                    return None, f"Codex transcript {path} 的 custom tool call 缺少非空字串 input：{call_id}"
            else:
                arguments = payload.get("arguments")
                if not isinstance(arguments, str):
                    return None, f"Codex transcript {path} 的 function call 缺少字串 arguments：{call_id}"
                try:
                    parsed_arguments = json.loads(arguments)
                except (TypeError, ValueError) as exc:
                    return None, f"Codex transcript {path} 的 function arguments 不是 JSON：{call_id}：{exc}"
                if not isinstance(parsed_arguments, dict):
                    return None, f"Codex transcript {path} 的 function arguments 不是 JSON object：{call_id}"
            calls[call_id] = kind
            last = "tool"
        elif kind in TOOL_OUTPUT_KINDS:
            call_id = payload.get("call_id")
            if not isinstance(call_id, str) or not call_id.strip():
                return None, f"Codex transcript {path} 有沒有 call_id 的 tool output"
            expected_call_kind = calls.get(call_id)
            if expected_call_kind is None:
                return None, f"Codex transcript {path} 的 tool output 沒有對應 call：{call_id}"
            if OUTPUT_FOR_CALL[expected_call_kind] != kind:
                return None, f"Codex transcript {path} 的 tool call/output 類型不相容：{call_id}"
            if call_id in outputs:
                return None, f"Codex transcript {path} 有重複的 tool output：{call_id}"
            output = payload.get("output")
            if kind == "function_call_output" and not isinstance(output, str):
                return None, f"Codex transcript {path} 的 function tool output 缺少字串 output：{call_id}"
            if kind == "custom_tool_call_output":
                if not isinstance(output, list) or not all(isinstance(item, dict) for item in output):
                    return None, f"Codex transcript {path} 的 custom tool output 不是 object list：{call_id}"
            outputs.add(call_id)
            last = "tool_output"
        elif kind == "message":
            role = payload.get("role")
            if role == "assistant":
                seen_assistant = True
                if payload.get("status") not in (None, "completed"):
                    return None, f"Codex transcript 最後 assistant message 狀態不是 completed：{payload.get('status')}"
                last = "assistant"
            elif role == "user" and seen_assistant:
                last = "user"
        elif kind in NON_TOOL_ITEM_KINDS:
            if kind != "reasoning":
                continue
            if payload.get("status") not in (None, "completed"):
                return None, f"Codex transcript {path} 的 reasoning item 狀態不是 completed：{payload.get('status')}"
        else:
            return None, f"Codex transcript {path} 有未知的 response_item payload type：{kind!r}"
    outstanding = set(calls) - outputs
    if outstanding:
        return None, f"Codex transcript 還有未完成 tool call：{', '.join(sorted(outstanding))}"
    if not seen_assistant or last != "assistant":
        return None, "Codex transcript 最後不是已完成的 assistant 回覆"
    session_id = session_identifier(meta)
    if not session_id:
        return None, "Codex transcript 缺少 session_id"
    return session_id, None


def physical_worktree_problems(repo, worktree):
    problems = []
    if not Path(repo).is_dir() or not Path(worktree).is_dir():
        return ["repo 或 target worktree 不是 directory"]
    rc, top, err = run_command(["git", "-C", worktree, "rev-parse", "--show-toplevel"])
    if rc != 0 or _realpath(top.strip()) != _realpath(worktree):
        problems.append("git physical checkout 與 target worktree 不一致")
    entries = wcc.worktree_entries(repo)
    if entries is None:
        problems.append("repo 不是可信的 Git repo，或讀不到 worktree list")
    else:
        paths = {path for path, _ in entries}
        if _realpath(worktree) not in paths:
            problems.append("target physical checkout 不在該 repo 的 worktree inventory")
        if entries and entries[0][0] == _realpath(worktree):
            problems.append("target 是 main worktree，不是 issue worktree")
    return problems


def run_check(repo, worktree, inventory_handle, target_handle, target_session_id=None, orca="orca", *, _retry_binding=None):
    repo = _realpath(repo)
    worktree = _realpath(worktree)
    problems = []
    info = {"repo": repo, "worktree": worktree, "inventory_terminal": inventory_handle,
            "target_terminal": target_handle, "target_session_id": target_session_id}
    if not isinstance(target_session_id, str) or not target_session_id.strip():
        problems.append("沒有指定 target Codex session_id，不能進入退出前例外")
    if not inventory_handle or not target_handle or inventory_handle == target_handle:
        problems.append("inventory 與 target handle 必須存在且不同")
    current_handle = os.environ.get("ORCA_TERMINAL_HANDLE")
    if current_handle != inventory_handle:
        problems.append("目前 session handle 與指定 inventory terminal 不一致")
    if current_handle == target_handle:
        problems.append("目前 session 就是 target terminal，不能自動允許自己退出")
    problems += physical_worktree_problems(repo, worktree)

    target_result, target_error = terminal_show(orca, target_handle)
    inventory_result, inventory_error = terminal_show(orca, inventory_handle)
    if target_error:
        problems.append(target_error)
    if inventory_error:
        problems.append(inventory_error)
    target = _terminal_from_result(target_result) if target_result else None
    inventory = _terminal_from_result(inventory_result) if inventory_result else None
    if inventory is not None:
        inventory = dict(inventory)
        inventory["_expected_handle"] = inventory_handle
    if target is not None:
        target = dict(target)
        target["_expected_handle"] = target_handle
    listed_result, listed_error = terminal_list(orca, worktree)
    if listed_error:
        problems.append(listed_error)
    listed = _terminals_from_result(listed_result) if listed_result else None
    problems += validate_terminals(target, inventory, listed, repo, worktree)

    ps_result, ps_error = worktree_ps(orca)
    if ps_error:
        problems.append(ps_error)
    worktrees = _worktrees_from_result(ps_result) if ps_result else None
    target_agents = []
    inventory_agents = []
    all_listed_agents = []
    if worktrees is None:
        problems.append("Orca worktree ps 輸出不是可信的 worktrees 清單")
    else:
        target_records = [w for w in worktrees if _realpath(w.get("path")) == worktree]
        if len(target_records) != 1:
            problems.append("Orca worktree ps 沒有唯一的 target worktree")
        else:
            target_agents = [a for a in target_records[0].get("agents", []) if isinstance(a, dict)
                             and agent_matches(a, target_handle, target.get("tabId") if target else None)]
            if len(target_agents) != 1:
                problems.append("Orca worktree ps 沒有唯一綁定 target handle 的 agent")
        inventory_records = [w for w in worktrees if _realpath(w.get("path")) == repo]
        if len(inventory_records) != 1:
            problems.append("Orca worktree ps 沒有唯一的 inventory repo worktree")
            inventory_agents = []
        else:
            inventory_agents = [a for a in inventory_records[0].get("agents", [])
                                if isinstance(a, dict) and agent_matches(a, inventory_handle)]
            if len(inventory_agents) != 1:
                problems.append("Orca worktree ps 沒有唯一綁定 inventory handle 的 repo agent")
        all_listed_agents = all_agents(worktrees)
        target_owner_agents = [a for a in all_listed_agents
                               if agent_matches(a, target_handle, target.get("tabId") if target else None)]
        if len(target_owner_agents) != 1:
            problems.append("Orca worktree ps 的 target handle 不唯一")
        if len([a for a in all_listed_agents if agent_matches(a, inventory_handle)]) != 1:
            problems.append("Orca worktree ps 的 inventory handle 不唯一")

    brief = None
    prompt_brief = None
    report_to = None
    retry_missing = False
    if target_agents:
        agent = target_agents[0]
        if agent.get("agentType") != "codex":
            problems.append("target agentType 不是 codex")
        orca_session_id = agent.get("orcaSessionId")
        if isinstance(orca_session_id, str) and orca_session_id.strip() and target_session_id == orca_session_id:
            problems.append("target-session-id 不能使用 target agent 的 Orca orcaSessionId")
        program = agent.get("programStatus")
        states = {str(agent.get("state", "")).lower()}
        # Orca may omit programStatus transiently. Recheck the whole binding
        # once, without combining partial evidence from different snapshots.
        if isinstance(program, dict):
            states.add(str(program.get("state", "")).lower())
        elif (_retry_binding is None and program is None and states <= IDLE_STATES
              and isinstance(orca_session_id, str) and orca_session_id.strip()
              and "agentWait" in agent and agent["agentWait"] is None):
            retry_missing = True
        else:
            problems.append("target agent 缺少 programStatus")
        if not states or "" in states or not states.issubset(IDLE_STATES):
            problems.append(f"target agent 仍在工作或狀態不明：{sorted(states)}")
        if "agentWait" not in agent:
            problems.append("target agent 缺少 agentWait，無法排除待答狀態")
        elif agent["agentWait"] is not None and agent["agentWait"] is not False and agent["agentWait"] != "":
            problems.append("target agent 有待答或等待中的 agentWait")
        prompt_brief, prompt_error = brief_from_prompt(agent.get("prompt"), repo)
        if prompt_error:
            problems.append(prompt_error)

    if inventory_agents:
        inventory_agent = inventory_agents[0]
        if inventory_agent.get("agentType") != "codex":
            problems.append("inventory agentType 不是 codex")
        inventory_name = inventory_agent.get("conversationName")
        if not isinstance(inventory_name, str) or not inventory_name.strip():
            problems.append("inventory agent 缺少 conversationName")

    pid = None
    transcript_match = None
    if not problems:
        process_result, process_problems = find_target_process(target_handle, worktree, target_session_id)
        problems += process_problems
        if process_result is not None:
            pid, process_started_at = process_result
            info["target_pid"] = pid
        else:
            pid = None
            process_started_at = None
        if retry_missing or _retry_binding is not None:
            if problems or process_result is None:
                problems.append("重查 programStatus 前後無法綁定 target 程序")
            else:
                snapshot = dict(agent)
                snapshot.pop("programStatus", None)
                binding = (terminal_identity(target), terminal_identity(inventory),
                           inventory_agent.get("orcaSessionId"), inventory_name,
                           json.dumps(snapshot, sort_keys=True), process_result)
                if retry_missing:
                    return run_check(repo, worktree, inventory_handle, target_handle,
                                     target_session_id, orca, _retry_binding=binding)
                if binding != _retry_binding:
                    problems.append("重查 programStatus 時 terminal、agent 或程序已變更")
        transcript_match, transcript_error = find_transcript(worktree, target_session_id, process_started_at)
        if transcript_error:
            problems.append(transcript_error)
        else:
            brief, brief_error = brief_from_transcript(transcript_match[2], repo, worktree)
            if brief_error:
                problems.append(brief_error)
            else:
                followup_error = transcript_followup_error(transcript_match[2], worktree)
                if followup_error:
                    problems.append(followup_error)
                if prompt_brief is not None and _realpath(prompt_brief) != _realpath(brief):
                    problems.append("Codex agent prompt 的 brief 與原始派工 brief 不一致")
                report_to, report_error = brief_report_to(brief)
                if report_error:
                    problems.append(report_error)
                if inventory_agents and report_to is not None:
                    inventory_name = inventory_agents[0].get("conversationName")
                    if isinstance(inventory_name, str) and inventory_name.strip():
                        if normalize_name(inventory_name) != report_to:
                            problems.append(f"brief report_to={report_to} 與 inventory={normalize_name(inventory_name)} 不一致")
                        report_owners = [a for a in all_listed_agents
                                         if isinstance(a.get("conversationName"), str)
                                         and normalize_name(a["conversationName"]) == report_to]
                        if len(report_owners) != 1:
                            problems.append("brief report_to 的 inventory owner 不唯一")
                session_id, session_error = inspect_transcript(transcript_match)
                if session_error:
                    problems.append(session_error)
                else:
                    info["session_id"] = session_id

    if not problems:
        try:
            clean_problems, clean_info = wcc.evaluate(repo, worktree, authorized=False, allowed_pids={pid})
        except (OSError, ValueError, TypeError, KeyError) as exc:
            clean_problems, clean_info = [f"worktree-clean-check.py 讀取失敗：{exc}"], {}
        problems += clean_problems
        info.update({key: clean_info[key] for key in ("head", "branch") if key in clean_info})

    info["safe_to_exit"] = not problems
    info["problems"] = problems
    return not problems, info


def main(argv=None):
    parser = argparse.ArgumentParser(description="唯讀判定 Codex issue session 能否送出 /exit（fail-closed）。")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--worktree", required=True)
    parser.add_argument("--inventory-terminal", required=True)
    parser.add_argument("--target-terminal", required=True)
    parser.add_argument("--target-session-id", required=True,
                        help="target Codex transcript 的 session_meta.session_id")
    parser.add_argument("--orca", default="orca", help=argparse.SUPPRESS)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    safe, info = run_check(args.repo, args.worktree, args.inventory_terminal, args.target_terminal,
                           args.target_session_id, args.orca)
    if args.json:
        print(json.dumps(info, ensure_ascii=False))
    elif safe:
        print(f"可以送出 /exit：{args.target_terminal}（退出後必須重跑完整 worktree-clean-check.py）")
    else:
        print("先不要送出 /exit：")
        for problem in info["problems"]:
            print(f"- {problem}")
    return 0 if safe else 1


if __name__ == "__main__":
    sys.exit(main())
