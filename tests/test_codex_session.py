"""Checks for the Codex session rules; launch instructions are static, not a live Orca test."""

import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest


DISPATCH = Path(__file__).resolve().parents[1] / "global/codex/rules/dispatch.md"


class CodexSessionRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = DISPATCH.read_text(encoding="utf-8").split(
            "### Codex 頂層 session", 1
        )[1].split("\n## ", 1)[0]

    def test_orca_default_includes_same_directory(self):
        self.assertRegex(
            self.rules,
            r"明示容器.*優先.*ORCA_TERMINAL_HANDLE.*新 main、接手、旁支與 issue.*同 cwd.*Orca 開獨立互動分頁",
        )

    def test_thread_permission_is_scoped(self):
        permissions = [line for line in self.rules.splitlines() if "create_thread" in line]
        self.assertEqual(len(permissions), 1)
        self.assertRegex(permissions[0], r"明確要求另開任務.*繼承的 cwd.*create_thread")
        self.assertIn("非 Orca 環境且未指定容器", permissions[0])
        self.assertIn("不同目錄不可只靠 prompt", permissions[0])

    def test_tab_and_delivery_evidence(self):
        for pattern in (
            r'orca terminal show --terminal "\$ORCA_TERMINAL_HANDLE"',
            r"orca terminal create --worktree .*--focus --json",
            r"codex -C '<目錄>'",
            r"只要求改名.*不開新 session",
            r"handle.*tabId.*兩者都.*不同",
            r"worktreePath.*目標 checkout",
            r"orca terminal read --terminal .*--screen --json.*使用者提示",
            r"先查原分頁.*不重開.*不重送.*不改用",
        ):
            with self.subTest(pattern=pattern):
                self.assertRegex(self.rules, pattern)

    def test_issue_and_side_sessions_pin_model_and_effort(self):
        command = self.rules.split("```bash", 1)[1].split("```", 1)[0]
        outer = shlex.split(command.replace("\\\n", " "))
        inner = shlex.split(outer[outer.index("--command") + 1])
        self.assertEqual(
            inner,
            [
                "codex", "-C", "<目錄>", "-m", "<當前 issue-session model>",
                "-c", 'model_reasoning_effort="max"', "請讀 <絕對路徑> 並照做",
            ],
        )
        self.assertRegex(self.rules, r"獨立 issue 與旁支 session，以及接手這兩種 session 時.*model 與 effort 必帶")
        self.assertRegex(self.rules, r"接手主對話.*與新 main.*拿掉 `-m` 與 `-c`.*沿用 Codex 設定")

    def test_model_and_effort_are_read_back(self):
        self.assertRegex(self.rules, r"rollout.*`turn_context`.*`model`.*`effort`")


class CodexContextMeasurement(unittest.TestCase):
    """Run the documented command against synthetic rollouts."""

    THREAD = "01a26ef1-b588-77f0-98e5-000000000001"

    @classmethod
    def setUpClass(cls):
        section = DISPATCH.read_text(encoding="utf-8").split(
            "### 量主對話 context", 1
        )[1].split("\n### ", 1)[0]
        cls.command = section.split("```bash", 1)[1].split("```", 1)[0]

    def run_command(self, home, thread=THREAD):
        env = {k: v for k, v in os.environ.items() if k != "CODEX_THREAD_ID"}
        env["CODEX_HOME"] = str(home)
        if thread:
            env["CODEX_THREAD_ID"] = thread
        return subprocess.run(
            ["bash", "-c", self.command], env=env, capture_output=True, text=True
        )

    def measure(self, *usages, other=None):
        """Each usage is (total_tokens, model_context_window)."""
        with tempfile.TemporaryDirectory() as tmp:
            day = Path(tmp) / "sessions/2026/12/13"
            day.mkdir(parents=True)
            self.write(day, self.THREAD, usages)
            if other:
                self.write(day, "01a26ef1-b588-77f0-98e5-000000000002", other)
            result = self.run_command(tmp)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    @staticmethod
    def write(day, thread, usages):
        rows = [
            {"type": "session_meta", "payload": {"id": thread}},
            {"type": "event_msg", "payload": {"type": "token_count", "info": None}},
        ]
        rows += [
            {"type": "event_msg", "payload": {"type": "token_count", "info": {
                "total_token_usage": {"total_tokens": 9_999_999},
                "last_token_usage": {"total_tokens": used},
                "model_context_window": window,
            }}}
            for used, window in usages
        ]
        rows.append({"type": "response_item", "payload": {"type": "message"}})
        path = day / f"rollout-2026-12-13T18-27-44-{thread}.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    def test_small_window_hands_off_before_auto_compact(self):
        self.assertEqual(
            self.measure((193_800, 258_400)),
            {"used": 193_800, "window": 258_400, "limit": 193_800,
             "compact_at": 244_800, "handoff": True},
        )
        self.assertFalse(self.measure((193_799, 258_400))["handoff"])

    def test_large_window_is_capped_at_300k(self):
        result = self.measure((299_999, 475_000))
        self.assertEqual((result["limit"], result["compact_at"]), (300_000, 450_000))
        self.assertFalse(result["handoff"])

    def test_latest_usage_of_own_thread_wins(self):
        result = self.measure((241_601, 258_400), (27_470, 258_400), other=[(240_000, 258_400)])
        self.assertEqual((result["used"], result["handoff"]), (27_470, False))

    def test_missing_thread_id_fails_instead_of_reading_other_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self.run_command(tmp, thread=None)
        self.assertEqual(result.stdout, "")
        self.assertIn("CODEX_THREAD_ID", result.stderr)
