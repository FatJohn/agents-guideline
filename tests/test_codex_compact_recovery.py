"""Isolated acceptance tests for the optional Codex compact hook."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = REPO_ROOT / "global" / "codex" / "hooks" / "inventory-session-start.py"
SPEC = importlib.util.spec_from_file_location("inventory_session_start", SCRIPT_PATH)
assert SPEC and SPEC.loader
inventory_session_start = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = inventory_session_start
SPEC.loader.exec_module(inventory_session_start)


class CodexCompactRecoveryTests(unittest.TestCase):
    session_id = "01a2b040-b590-7a71-a0b6-0330462be2cb"

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.card_dir = self.root / ".worktrees" / "handoff" / "codex"
        self.card_dir.mkdir(parents=True)
        self.card = self.card_dir / f"{self.session_id}.md"
        self.write_card(self.session_id)
        self.transcript = self.root / "rollout.jsonl"
        self.write_meta(self.session_id, "user")

    def write_meta(self, thread_id: str, source: str) -> None:
        self.transcript.write_text(json.dumps({
            "type": "session_meta",
            "payload": {"id": thread_id, "session_id": self.session_id, "thread_source": source},
        }) + "\n", encoding="utf-8")

    def write_card(self, marker: str) -> None:
        self.card.write_text(
            "# Handoff\n"
            "更新：2026-12-26 12:00 Asia/Taipei   專案：/tmp/project\n\n"
            f"**所在位置**：inventory session_id={marker}；branch codex/test；worktree {self.root}\n"
            "**已完成**：測試\n"
            "**待檢查**：無\n"
            "**下一步**：重讀票佇列檔\n"
            "**風險／待確認**：無\n"
            "**為什麼這樣做**：測試\n",
            encoding="utf-8",
        )

    def event(self, **updates: object) -> dict[str, object]:
        event: dict[str, object] = {
            "hook_event_name": "SessionStart",
            "source": "compact",
            "session_id": self.session_id,
            "cwd": str(self.root),
            "transcript_path": str(self.transcript),
        }
        event.update(updates)
        return event

    def invoke(self, event: object) -> str:
        stdin = io.StringIO(json.dumps(event, ensure_ascii=False))
        stdout = io.StringIO()
        with patch.object(inventory_session_start.sys, "stdin", stdin), patch.object(
            inventory_session_start.sys, "stdout", stdout
        ):
            self.assertEqual(inventory_session_start.main(), 0)
        return stdout.getvalue()

    def test_normal_compact_emits_only_the_session_specific_reminder(self) -> None:
        output = self.invoke(self.event())

        payload = json.loads(output)
        hook_output = payload["hookSpecificOutput"]
        self.assertEqual(hook_output["hookEventName"], "SessionStart")
        self.assertIn(str(self.card), hook_output["additionalContext"])
        self.assertIn("不延續舊授權", hook_output["additionalContext"])
        self.assertIn("票佇列檔", hook_output["additionalContext"])

    def test_wrong_card_marker_is_silent(self) -> None:
        self.write_card("different-session")

        self.assertEqual(self.invoke(self.event()), "")

    def test_missing_card_is_silent(self) -> None:
        self.card.unlink()

        self.assertEqual(self.invoke(self.event()), "")

    def test_subagent_event_is_silent(self) -> None:
        self.assertEqual(self.invoke(self.event(agent_type="explorer")), "")

    def test_parent_session_id_alone_is_not_enough(self) -> None:
        self.assertEqual(self.invoke(self.event(transcript_path=None)), "")
        for thread, source in [("child", "user"), (self.session_id, "subagent"),
                               ("child", "guardian_review")]:
            self.write_meta(thread, source)
            self.assertEqual(self.invoke(self.event()), "")

    @unittest.skipIf(os.name == "nt", "Windows disallows newlines in paths")
    def test_linked_worktree_uses_complete_main_path(self) -> None:
        main = self.root / "main\ncheckout"
        linked = self.root / "linked"
        main.mkdir()
        for args in (["init"], ["-c", "user.name=Test", "-c", "user.email=test@example.org",
                                "commit", "--allow-empty", "-m", "init"],
                     ["worktree", "add", "--detach", str(linked)]):
            subprocess.run(["git", "-C", str(main), *args], check=True, capture_output=True)
        (self.root / ".worktrees").rename(main / ".worktrees")
        out = json.loads(self.invoke(self.event(cwd=str(linked))))
        self.assertIn(str(main.resolve()), out["hookSpecificOutput"]["additionalContext"])

    def test_non_inventory_session_start_is_silent(self) -> None:
        self.assertEqual(self.invoke(self.event(source="startup")), "")

    def test_ordinary_card_and_ambiguous_identity_are_silent(self) -> None:
        original = self.card.read_text()
        for invalid in (original.replace("inventory ", ""),
                        original.replace("branch", "session_id=other；branch")):
            self.card.write_text(invalid)
            self.assertEqual(self.invoke(self.event()), "")

    def test_failed_worktree_query_does_not_use_local_card(self) -> None:
        with patch.object(inventory_session_start, "_run_git", side_effect=[str(self.root), None]):
            self.assertEqual(self.invoke(self.event()), "")

    def test_permission_error_is_fail_open(self) -> None:
        original = Path.open

        def deny_card(path, *args, **kwargs):
            if path == self.card:
                raise PermissionError("probe")
            return original(path, *args, **kwargs)

        with patch.object(Path, "open", deny_card):
            self.assertEqual(self.invoke(self.event()), "")

    def test_session_id_path_escape_is_silent(self) -> None:
        self.assertEqual(self.invoke(self.event(session_id="../other")), "")

    def test_symlink_card_is_silent(self) -> None:
        outside = self.root / "outside.md"
        outside.write_text("# Handoff\n", encoding="utf-8")
        try:
            self.card.unlink()
            self.card.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("this host cannot create symlinks")

        self.assertEqual(self.invoke(self.event()), "")

    def test_malformed_payload_is_silent(self) -> None:
        self.assertEqual(self.invoke({"source": "compact"}), "")


if __name__ == "__main__":
    unittest.main()
