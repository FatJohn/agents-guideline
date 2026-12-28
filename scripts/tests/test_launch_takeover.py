"""scripts/launch-takeover.py 的測試。執行：python3 -m unittest scripts/tests/test_launch_takeover.py

orca 用 test_launch_issue_session.py 的假執行檔，不啟動真的 session、不改真的分頁名稱。"""
import importlib.util
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "launch-takeover.py"
spec = importlib.util.spec_from_file_location("launch_issue_session_fixtures", HERE / "test_launch_issue_session.py")
fx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fx)

STEP = "跑 `flutter test`，看 $HOME 與 'x' 的輸出。"
# 畫面會折行，也會把提示裡的 markdown 渲染掉（反引號、粗體的 * 不見），2026-12-28 實跑的形狀
RENDERED = ["❯ 接手自 sub-ag-42，第一次回覆的第一行寫出這一", "  句。請先讀交接卡 /x/card.md。下一步：跑 flutter test，看 $HOME 與 'x' 的輸出。", "⏺ 好"]
OK = {"reads": [{"screen": ["❯ {prompt}", "", "⏺ 好"]}]}


class TakeoverTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.fake = self.tmp / "orca"
        self.fake.write_text(fx.FAKE_ORCA)
        self.fake.chmod(0o755)
        self.sessions = self.tmp / "sessions"
        self.sessions.mkdir()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.card = self.tmp / "card.md"
        self.card.write_text("# Handoff\n")

    def run_script(self, scenario=OK, *extra, name="sub-ag-42", others=(), handle="term_me", orca=None, step=STEP,
                   new="sub-ag-42(2)", cwd=None):
        for i, n in enumerate([name, *others]):
            (self.sessions / f"{i}.json").write_text(json.dumps({"name": n, "cwd": "/started/elsewhere"}))
        old = (name or "").removeprefix("【已交接】")
        self.prompt = (f"接手自 {old}，第一次回覆的第一行寫出這一句。請先讀交接卡 {self.card}。下一步：{step.rstrip('。')}。"
                       "授權不延續，需要時重新問使用者。")
        text = json.dumps(scenario).replace("{prompt}", json.dumps(self.prompt)[1:-1])
        (self.tmp / "sc.json").write_text(text)
        env = dict(os.environ, CLAUDE_PID="0", LAUNCH_ISSUE_SESSION_ORCA=str(orca or self.fake),
                   LAUNCH_ISSUE_SESSION_SESSIONS_DIR=str(self.sessions), LAUNCH_ISSUE_SESSION_POLL_SECONDS="0",
                   FAKE_ORCA_SCENARIO=str(self.tmp / "sc.json"), FAKE_ORCA_STATE=str(self.tmp / "state.json"),
                   FAKE_ORCA_LOG=str(self.tmp / "log"))
        env.pop("ORCA_TERMINAL_HANDLE", None)
        if handle:
            env["ORCA_TERMINAL_HANDLE"] = handle
        p = subprocess.run([sys.executable, str(SCRIPT), "--worktree", str(cwd or self.repo), "--card", str(self.card), "--step", step, *extra],
                           capture_output=True, text=True, env=env)
        self.assertEqual(p.stderr, "")
        log = self.tmp / "log"
        self.calls = [json.loads(l) for l in log.read_text().splitlines()] if log.exists() else []
        return p

    def renames(self):
        return [(c[c.index("--terminal") + 1], c[c.index("--text") + 1]) for c in self.calls
                if c[:2] == ["terminal", "send"] and "/rename" in c[c.index("--text") + 1]]

    def launched(self):
        return [shlex.split(c[c.index("--command") + 1]) for c in self.calls if c[:2] == ["terminal", "create"]]

    def test_opens_confirms_then_renames_itself(self):
        p = self.run_script()
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertEqual(self.launched(), [["claude", "-n", "sub-ag-42(2)", "--model", "opus", "--effort", "medium", "--", self.prompt]])
        create = next(c for c in self.calls if c[:2] == ["terminal", "create"])
        self.assertIn("--focus", create)
        self.assertEqual(create[create.index("--worktree") + 1], f"path:{self.repo}")
        self.assertEqual(self.renames(), [("term_me", "/rename 【已交接】sub-ag-42")])
        kinds = [c[1] for c in self.calls]
        self.assertGreater(kinds.index("send"), kinds.index("read"))
        self.assertIn("prompt=delivered rename=sent", p.stdout)
        self.assertIn("已交給 `sub-ag-42(2)`，本分頁（`sub-ag-42`）可關", p.stdout)

    def test_prompt_rendered_as_markdown_still_counts_as_delivered(self):
        p = self.run_script({"reads": [{"screen": RENDERED}]})
        self.assertEqual((p.returncode, self.renames()), (0, [("term_me", "/rename 【已交接】sub-ag-42")]), p.stdout)

    def test_shell_echo_of_the_command_is_not_delivery(self):
        p = self.run_script({"reads": [{"screen": ["~/r ❯ claude -n 'sub-ag-42(2)' --model opus --effort medium -- '{prompt}'"]}]})
        self.assertEqual((p.returncode, self.renames()), (5, []), p.stdout)

    def test_report_to_is_the_last_sentence(self):
        self.run_script(OK, "--report-to", "main-ag-1204-1（有 (2)、(3) 這種編號的就送號碼最大的）")
        self.assertTrue(self.launched()[0][-1].endswith("。Report to: main-ag-1204-1（有 (2)、(3) 這種編號的就送號碼最大的）"))

    def test_number_is_one_above_every_known_one(self):
        cards = self.repo / ".worktrees" / "handoff"
        cards.mkdir(parents=True)
        cases = [
            ("main-ag-1204-1", (), (), "main-ag-1204-1(2)"),
            ("main-ag-1204-1(4)", (), (), "main-ag-1204-1(5)"),
            ("main-ag-1204-1(2)", ("【已交接】main-ag-1204-1(6)", "main-ag-1204-12(9)"), (), "main-ag-1204-1(7)"),
            ("main-ag-1204-1", (), ("main-ag-1204-1(7)", "main-ag-1204-2(9)"), "main-ag-1204-1(8)"),
            ("【已交接】sub-fr-release-1.0.0(3)", (), (), "sub-fr-release-1.0.0(4)"),
        ]
        for name, others, files, want in cases:
            with self.subTest(name=name, others=others, files=files):
                for f in [*self.sessions.glob("*"), *cards.glob("*"), self.tmp / "log", self.tmp / "state.json"]:
                    f.unlink(missing_ok=True)
                for f in files:
                    (cards / f"{f}.md").write_text("x")
                self.run_script(name=name, others=others)
                self.assertEqual(self.launched()[0][2], want)

    def test_cards_are_read_from_the_main_checkout(self):
        git = ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        wt = self.tmp / "wt"
        subprocess.run([*git, "worktree", "add", "-q", str(wt)], check=True, capture_output=True)
        (self.repo / ".worktrees" / "handoff").mkdir(parents=True)
        (self.repo / ".worktrees" / "handoff" / "sub-ag-42(5).md").write_text("x")
        self.run_script(cwd=wt)
        self.assertEqual(self.launched()[0][2], "sub-ag-42(6)")

    def test_already_marked_is_not_marked_twice(self):
        p = self.run_script(name="【已交接】sub-ag-42")
        self.assertEqual((p.returncode, self.renames()), (0, []))
        self.assertIn("rename=already", p.stdout)

    def test_undelivered_prompt_never_renames(self):
        cases = {"trust-dialog": [{"screen": fx.TRUST}], "unknown": [{"screen": fx.BUSY_NO_BRIEF}]}
        for state, reads in cases.items():
            with self.subTest(state=state):
                (self.tmp / "state.json").unlink(missing_ok=True)
                p = self.run_script({"reads": reads})
                self.assertEqual(p.returncode, 5, p.stdout)
                self.assertIn(f"prompt={state} rename=not-sent", p.stdout)
                self.assertIn("--terminal term_x --session 'sub-ag-42(2)'", p.stdout)
                self.assertIn("/rename 【已交接】sub-ag-42", p.stdout)
                self.assertNotIn("fallback:", p.stdout)
                self.assertEqual(self.renames(), [])

    def test_permission_menu_after_the_prompt_still_renames(self):
        p = self.run_script({"reads": [{"screen": ["❯ {prompt}", "Do you want to proceed?", "❯ 1. Yes"]}]})
        self.assertEqual((p.returncode, len(self.renames())), (0, 1), p.stdout)
        self.assertIn("請使用者到那裡處理", p.stdout)

    def test_continuing_uses_the_open_tab(self):
        p = self.run_script(OK, "--terminal", "term_new", "--session", "sub-ag-42(2)", others=("sub-ag-42(2)",))
        self.assertEqual((p.returncode, self.launched()), (0, []), p.stdout)
        self.assertEqual(self.renames(), [("term_me", "/rename 【已交接】sub-ag-42")])
        self.assertIn("terminal=term_new session=sub-ag-42(2)", p.stdout)
        self.assertTrue(all(c[c.index("--terminal") + 1] == "term_new" for c in self.calls if c[1] == "read"))

    def orca_gone_after(self, verb):
        """第一次 `terminal <verb>` 做完就把自己刪掉，之後的呼叫都找不到執行檔。"""
        w = self.tmp / "orca-vanishes"
        w.write_text(f'#!/bin/sh\n"{self.fake}" "$@"; rc=$?\n[ "$2" = {verb} ] && [ "$3 $5" != "--terminal --limit" ] && rm -f "$0"\nexit $rc\n')
        w.chmod(0o755)
        return w

    def test_orca_gone_after_the_tab_opened_never_offers_a_second_session(self):
        for verb, code, state in (("create", 5, "rename=not-sent"), ("read", 6, "rename=failed")):
            with self.subTest(verb=verb):
                (self.tmp / "state.json").unlink(missing_ok=True)
                p = self.run_script(orca=self.orca_gone_after(verb))
                self.assertEqual(p.returncode, code, p.stdout)
                self.assertIn(state, p.stdout)
                self.assertNotIn("fallback:", p.stdout)

    def test_empty_prompt_twice_resends_once_then_renames(self):
        p = self.run_script({"reads": [{"screen": fx.EMPTY}, {"screen": fx.EMPTY}, {"screen": ["❯ {prompt}"]}]})
        self.assertEqual(p.returncode, 0, p.stdout)
        texts = [c[c.index("--text") + 1] for c in self.calls if c[:2] == ["terminal", "send"]]
        self.assertEqual(texts, [self.prompt, "/rename 【已交接】sub-ag-42"])

    def test_launch_failures_do_not_rename(self):
        cases = [({"ok": False, "error": {"code": "boom"}}, 4, "orca-failed", True),
                 ({"ok": False, "error": {"code": "runtime_timeout"}}, 5, "prompt-unknown", False),
                 ({"ok": True, "result": {}}, 5, "prompt-unknown", False)]
        for terminal, code, status, fallback in cases:
            with self.subTest(status=status, terminal=terminal):
                p = self.run_script(dict(OK, terminal=terminal))
                self.assertEqual(p.returncode, code, p.stdout)
                self.assertTrue(p.stdout.startswith(status), p.stdout)
                self.assertEqual("|| fallback: cd " in p.stdout, fallback)
                self.assertIn("--session 'sub-ag-42(2)'", p.stdout)
                self.assertEqual("/rename 【已交接】sub-ag-42" in p.stdout, fallback)
                self.assertEqual(self.renames(), [])

    def test_missing_orca_gives_a_pasteable_fallback(self):
        p = self.run_script(orca=self.tmp / "nope")
        self.assertEqual(p.returncode, 3, p.stdout)
        self.assertIn("新分頁起來後請使用者在本分頁打 /rename 【已交接】sub-ag-42", p.stdout)
        argv = shlex.split(p.stdout.split("|| fallback: ", 1)[1])
        self.assertEqual(argv, ["cd", str(self.repo), "&&", "claude", "-n", "sub-ag-42(2)", "--model", "opus", "--effort", "medium", "--", self.prompt])

    def test_no_orca_terminal_asks_the_user_to_rename(self):
        p = self.run_script(handle=None)
        self.assertEqual((p.returncode, self.renames()), (0, []))
        self.assertIn("rename=no-handle", p.stdout)
        self.assertIn("請使用者在本分頁打 /rename 【已交接】sub-ag-42", p.stdout)

    def test_failed_rename_is_reported(self):
        wrapper = self.tmp / "orca-send-fails"
        wrapper.write_text(f'#!/bin/sh\nif [ "$2" = send ]; then echo \'{{"ok": false}}\'; exit 1; fi\nexec "{self.fake}" "$@"\n')
        wrapper.chmod(0o755)
        p = self.run_script(orca=wrapper)
        self.assertEqual(p.returncode, 6, p.stdout)
        self.assertIn("rename=failed", p.stdout)
        self.assertIn("請使用者在本分頁打 /rename 【已交接】sub-ag-42", p.stdout)

    def test_unnamed_session_needs_a_base_name(self):
        p = self.run_script(name="模擬器啟動管理方案")
        self.assertEqual((p.returncode, self.calls), (2, []))
        self.assertIn("--base-name", p.stdout)
        p = self.run_script(OK, "--base-name", "sub-ag-sim", name="模擬器啟動管理方案")
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertEqual(self.launched()[0][2], "sub-ag-sim(2)")
        self.assertEqual(self.renames(), [("term_me", "/rename 【已交接】模擬器啟動管理方案")])

    def test_bad_arguments_launch_nothing(self):
        empty = self.tmp / "empty.md"
        empty.write_text("\n")
        for extra in (["--card", str(self.tmp / "none.md")], ["--card", str(empty)], ["--card", "card.md"],
                      ["--worktree", "relative"], ["--base-name", "sub-ag-42(2)"], ["--step", " "], ["--model", ""],
                      ["--terminal", "t"], ["--session", "sub-ag-42(2)"]):
            with self.subTest(extra=extra):
                p = self.run_script(OK, *extra)
                self.assertEqual((p.returncode, self.calls), (2, []), p.stdout)
        p = self.run_script(name=None)
        self.assertEqual((p.returncode, self.calls), (2, []), p.stdout)


if __name__ == "__main__":
    unittest.main()
