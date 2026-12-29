"""Optional Codex PostToolUse reminder for the main thread."""
import json
import os
from pathlib import Path
import re
import sys


def latest_usage(stream):
    # Skip large tool results. Bound memory even if no usage was recorded.
    end = stream.seek(0, os.SEEK_END)
    start = max(0, end - 4 * 1024 * 1024)
    stream.seek(start)
    lines = stream.read(end - start).split(b"\n")
    if start:
        lines.pop(0)
    for line in reversed(lines):
        if b'"token_count"' not in line:
            continue
        record = json.loads(line)
        if record.get("type") != "event_msg":
            continue
        payload = record["payload"]
        if payload.get("type") != "token_count" or payload.get("info") is None:
            continue
        info = payload["info"]
        used = info["last_token_usage"]["total_tokens"]
        window = info["model_context_window"]
        if type(used) is int and type(window) is int and used >= 0 and window >= 2:
            return used, min(300000, window * 3 // 4)
        return None


def remind(event):
    if event.get("hook_event_name") != "PostToolUse" or any(
        event.get(key) for key in ("agent_id", "agent_type", "agent_transcript_path")
    ):
        return
    sid = event["session_id"]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", sid):
        return
    path = Path(event["transcript_path"])
    if not path.is_absolute() or path.is_symlink() or not path.is_file():
        return
    with path.open("rb") as stream:
        first = json.loads(stream.readline(1024 * 1024))
        meta = first["payload"]
        if (first["type"] != "session_meta" or meta["thread_source"] != "user"
                or meta["id"] != sid or meta["session_id"] != sid):
            return
        usage = latest_usage(stream)
    if not usage or usage[0] < usage[1]:
        return
    used, limit = usage
    state = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "context-nudge"
    state.mkdir(mode=0o700, exist_ok=True)
    # Concurrent calls can cross the same threshold. Only the creator emits.
    (state / f"{sid}-{limit}").touch(mode=0o600, exist_ok=False)
    message = (f"主對話 context 已用 {used} tokens，達到換手門檻 {limit}。"
               "若還有未做的階段，請收好目前步驟，寫交接卡並啟動接手 session。")
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PostToolUse", "additionalContext": message
    }}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        remind(json.load(sys.stdin))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        # Missing usage, an incomplete JSONL write or a duplicate marker is harmless.
        pass
