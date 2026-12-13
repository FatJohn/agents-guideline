"""Static checks for the Codex launch instructions, not a live Orca test."""

from pathlib import Path
import shlex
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
                "codex", "-C", "<目錄>", "-m", "gpt-5.6-luna",
                "-c", 'model_reasoning_effort="max"', "請讀 <絕對路徑> 並照做",
            ],
        )
        self.assertRegex(self.rules, r"獨立 issue 與旁支 session，以及接手這兩種 session 時.*model 與 effort 必帶")
        self.assertRegex(self.rules, r"接手主對話.*與新 main.*拿掉 `-m` 與 `-c`.*沿用 Codex 設定")

    def test_model_and_effort_are_read_back(self):
        self.assertRegex(self.rules, r"rollout.*`turn_context`.*`model`.*`effort`")
