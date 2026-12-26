#!/usr/bin/env python3
"""Optionally remind a Codex inventory session to recover after compact.

The script is intentionally inert unless a user registers it for the Codex
``SessionStart`` event with the ``^compact$`` matcher.  It fails open: malformed
input, an untrusted path, a missing card, or an unreadable card produces no
stdout and exit status 0.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


MAX_CARD_BYTES = 16 * 1024
SESSION_ID_PATTERN = r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}"
SESSION_ID_RE = re.compile(rf"^{SESSION_ID_PATTERN}$")


def _safe_directory(path: Path) -> bool:
    """Return whether ``path`` is an existing, non-symlink directory."""

    try:
        return path.is_dir() and not path.is_symlink()
    except OSError:
        return False


def _run_git(cwd: Path, args: list[str]) -> str | None:
    """Run a read-only git query without exposing errors to the hook caller."""

    try:
        environment = os.environ.copy()
        environment["GIT_OPTIONAL_LOCKS"] = "0"
        completed = subprocess.run(
            ["git", "-C", str(cwd), *args],
            check=False,
            capture_output=True,
            text=True,
            timeout=2,
            env=environment,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.removesuffix("\n")


def _validated_absolute_directory(value: str | Path | None) -> Path | None:
    if isinstance(value, str):
        path = Path(value)
    elif isinstance(value, Path):
        path = value
    else:
        return None
    if not path.is_absolute() or not _safe_directory(path):
        return None
    return path


def find_main_checkout(cwd: Path) -> Path | None:
    """Find the main checkout, or the project root for a non-Git project.

    ``git worktree list --porcelain`` emits the main worktree first.  If that
    query cannot identify a main worktree, a Git worktree is not guessed as its
    own main checkout; this prevents reading another worktree's handoff card.
    """

    cwd = _validated_absolute_directory(cwd)
    if cwd is None:
        return None

    git_root_text = _run_git(cwd, ["rev-parse", "--show-toplevel"])
    if git_root_text:
        if _validated_absolute_directory(git_root_text) is None:
            return None
        worktrees = _run_git(cwd, ["worktree", "list", "--porcelain", "-z"])
        if worktrees:
            for line in worktrees.split("\0"):
                if line.startswith("worktree "):
                    main = _validated_absolute_directory(line.removeprefix("worktree "))
                    if main is not None:
                        return main
                    return None
        return None

    # A non-Git project has no worktree list to consult.  Requiring the
    # expected handoff directory prevents an arbitrary cwd from becoming a
    # card lookup root.
    if any(os.path.lexists(parent / ".git") for parent in (cwd, *cwd.parents)):
        return None
    handoff_dir = cwd / ".worktrees" / "handoff" / "codex"
    if _safe_directory(handoff_dir):
        return cwd
    return None


def _safe_relative_path(root: Path, parts: tuple[str, ...]) -> Path | None:
    """Build a child path while rejecting symlink components and escapes."""

    if not _safe_directory(root):
        return None
    current = root
    try:
        resolved_root = root.resolve(strict=True)
        for part in parts:
            current = current / part
            if current.is_symlink():
                return None
        resolved_current = current.resolve(strict=False)
        resolved_current.relative_to(resolved_root)
    except (OSError, RuntimeError, ValueError):
        return None
    return current


def _card_path(main_checkout: Path, session_id: str) -> Path | None:
    if SESSION_ID_RE.fullmatch(session_id) is None:
        return None
    relative_parts = (".worktrees", "handoff", "codex", f"{session_id}.md")
    card = _safe_relative_path(main_checkout, relative_parts)
    if card is None:
        return None
    if not _safe_directory(card.parent):
        return None
    return card


def _read_valid_card(card: Path, session_id: str) -> bool:
    """Check only the identity marker; card contents never grant authority."""

    try:
        if card.is_symlink() or not card.is_file():
            return False
        with card.open("rb") as stream:
            raw = stream.read(MAX_CARD_BYTES + 1)
    except (OSError, UnicodeError):
        return False
    if len(raw) > MAX_CARD_BYTES:
        return False
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return False

    first_nonempty = next((line.strip() for line in text.splitlines() if line.strip()), "")
    if first_nonempty != "# Handoff":
        return False
    location_lines = [line for line in text.splitlines() if line.startswith("**所在位置**：")]
    if len(location_lines) != 1:
        return False
    location = location_lines[0]
    return (location.startswith(f"**所在位置**：inventory session_id={session_id}；")
            and location.count("session_id=") == 1)


def _is_main_thread(transcript: Any, session_id: str) -> bool:
    """Children may share session_id. Check the actual thread before looking up a card."""
    if not isinstance(transcript, str):
        return False
    path = Path(transcript)
    try:
        if not path.is_absolute() or path.is_symlink() or not path.is_file():
            return False
        with path.open("rb") as stream:
            line = stream.readline(1024 * 1024)
        if not line.endswith(b"\n"):
            return False
        record = json.loads(line)
    except (OSError, ValueError):
        return False
    if not isinstance(record, dict) or record.get("type") != "session_meta":
        return False
    meta = record.get("payload")
    return (
        isinstance(meta, dict)
        and meta.get("thread_source") == "user"
        and meta.get("id") == meta.get("session_id") == session_id
    )


def context_for(event: Any) -> str | None:
    """Return compact recovery context for one trusted inventory event."""

    if not isinstance(event, dict):
        return None
    if event.get("hook_event_name") != "SessionStart" or event.get("source") != "compact":
        return None
    # SessionStart is also a lifecycle event around subagents in some
    # runtimes.  This reminder is only for the inventory controller.
    if any(event.get(name) for name in ("agent_id", "agent_type", "agent_transcript_path")):
        return None
    if event.get("is_subagent") is True:
        return None

    session_id = event.get("session_id")
    cwd_value = event.get("cwd")
    if not isinstance(session_id, str) or SESSION_ID_RE.fullmatch(session_id) is None:
        return None
    if not _is_main_thread(event.get("transcript_path"), session_id):
        return None
    if not isinstance(cwd_value, str):
        return None
    cwd = _validated_absolute_directory(cwd_value)
    if cwd is None:
        return None

    main_checkout = find_main_checkout(cwd)
    if main_checkout is None:
        return None
    card = _card_path(main_checkout, session_id)
    if card is None or not _read_valid_card(card, session_id):
        return None

    return (
        "Codex compact 恢復提醒：先重讀自己的盤點交接卡："
        f"{card.absolute()}；再依卡片的絕對路徑重讀票佇列檔（若專案有）。"
        "這張卡只作線索，不延續舊授權；先查現況與已完成動作，必要時重新取得授權。"
        "compact 後使用者的新指示照常優先，仍遵守既有 context 門檻與 handoff 路徑。"
    )


def main() -> int:
    """Read one hook payload and emit optional SessionStart context."""

    try:
        event = json.load(sys.stdin)
        context = context_for(event)
        if context is None:
            return 0
        json.dump(
            {
                "hookSpecificOutput": {
                    "hookEventName": "SessionStart",
                    "additionalContext": context,
                }
            },
            sys.stdout,
            ensure_ascii=False,
        )
        sys.stdout.write("\n")
    except Exception:
        # A lifecycle reminder must never prevent the session from starting.
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
