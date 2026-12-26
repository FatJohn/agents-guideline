"""scripts/launch-issue-session.py 的測試。執行：python3 -m unittest scripts/tests/test_launch_issue_session.py

orca 換成假的可執行檔（LAUNCH_ISSUE_SESSION_ORCA 指過去），依情境 JSON 回應並把每次呼叫記進 log；
不啟動真的 session。回應形狀照 docs/reviews/orca-cli-probes.md「launch」的實跑紀錄。"""
import contextlib
import importlib.util
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "launch-issue-session.py"
spec = importlib.util.spec_from_file_location("launch_issue_session", SCRIPT)
lis = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lis)

FAKE_ORCA = textwrap.dedent(r'''
    #!/usr/bin/env python3
    import json, os, sys
    sc = json.load(open(os.environ["FAKE_ORCA_SCENARIO"]))
    state_p = os.environ["FAKE_ORCA_STATE"]
    st = json.load(open(state_p)) if os.path.exists(state_p) else {"i": 0, "registered": sc.get("registered", True)}
    a = sys.argv[1:]
    with open(os.environ["FAKE_ORCA_LOG"], "a") as f:
        f.write(json.dumps(a) + "\n")
    out = {"ok": True, "result": {}}
    def term(lines, **extra):
        return {"ok": True, "result": {"terminal": dict({"handle": "h", "status": "running", "tail": lines, "truncated": False}, **extra)}}
    if a[:2] == ["repo", "show"]:
        out = {"ok": True, "result": {"repo": {"id": "r1"}}} if st["registered"] else {"ok": False, "error": {"code": "repo_not_found"}}
    elif a[:2] == ["repo", "add"]:
        if sc.get("add_ok", True):
            st["registered"] = True
        else:
            out = {"ok": False, "error": {"code": "add_failed"}}
    elif a[:2] == ["worktree", "create"]:
        out = sc["create"] if st["registered"] else {"ok": False, "error": {"code": "agent_session_operation_unknown"}}
    elif a[:2] == ["terminal", "create"]:
        out = sc.get("terminal", {"ok": True, "result": {"terminal": {"handle": "term_x"}}})
        if isinstance(out, str):
            print(out)
            sys.exit(1)
    elif a[:2] == ["terminal", "list"]:
        out = {"ok": True, "result": {"visualLayouts": [{"root": {"tabs": sc.get("tabs", [])}}]}}
    elif a[:2] == ["terminal", "read"]:
        reads = sc["reads"]
        r = reads[min(st["i"], len(reads) - 1)]
        if "--screen" in a:
            lines = list(r.get("screen", []))
            st["i"] += 1
            out = term(lines, source="screen")
        elif "--cursor" in a:
            out = term(r.get("older", []))
        else:
            extra = {"limited": True, "oldestCursor": 0} if r.get("older") else {}
            out = term(r.get("stream", []), **extra)
    elif a[:2] == ["terminal", "send"]:
        out = {"ok": True, "result": {"send": {"prompt": {"stages": sc.get("send_stages", ["input_accepted"])}}}}
    json.dump(st, open(state_p, "w"))
    print(json.dumps(out))
    sys.exit(0 if out.get("ok") else 1)
''').lstrip()

BRIEF = "# Brief：#42 做一件很長很長的事情好讓第一行夠長\n\nReport to: main-ag-1211-1\nBase ref：origin/main（abc1234）\n"
WT = "/r/.orca/workspaces/r/42"
EMPTY = ["╭─ Claude Code ─╮", "", "────────", "❯", "────────", "  ⏵⏵ auto mode on"]
BOOTING = ["Last login: today", "$ claude --model opus --effort medium"]
DELIVERED = ["❯ 請讀 {brief} 並照做", "", "⏺ Read(42.md)"]
BUSY_NO_BRIEF = ["⏺ Running tests…", "  ⎿  ok", "❯"]
RESENT = ["❯ 請讀 {brief} 並照做", "⏺ 好"]


# 信任對話框：畫面上方還留著 shell 回顯的啟動指令，裡面也有啟動提示那一句（2026-12-12 實跑的形狀）
TRUST = ["~/r JohnShu/42 claude -n sub-ag-42 --model opus --effort medium -- '請讀 {brief} 並照做'",
         " Accessing workspace:", " ❯ No, exit", "   Yes, I trust this folder and its repository"]


def create_ok():
    return {"ok": True, "result": {"worktree": {"path": WT, "branch": "refs/heads/me/42", "createdWithAgent": None}}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.fake = self.tmp / "orca"
        self.fake.write_text(FAKE_ORCA)
        self.fake.chmod(0o755)
        self.sessions = self.tmp / "sessions"
        self.sessions.mkdir()
        self.brief = self.tmp / "42.md"
        self.brief.write_text(BRIEF)

    def run_launch(self, scenario, *extra, orca=None, sessions=()):
        for i, s in enumerate(sessions):
            (self.sessions / f"{i}.json").write_text(json.dumps(s))
        sc = self.tmp / "scenario.json"
        sc.write_text(json.dumps(scenario).replace("{brief}", str(self.brief)))
        env = dict(os.environ,
                   LAUNCH_ISSUE_SESSION_ORCA=str(orca or self.fake),
                   LAUNCH_ISSUE_SESSION_SESSIONS_DIR=str(self.sessions),
                   LAUNCH_ISSUE_SESSION_POLL_SECONDS="0",
                   FAKE_ORCA_SCENARIO=str(sc), FAKE_ORCA_STATE=str(self.tmp / "state.json"),
                   FAKE_ORCA_LOG=str(self.tmp / "log"))
        p = subprocess.run([sys.executable, str(SCRIPT), "--repo", "/r", "--brief", str(self.brief), "--issue", "42", *extra],
                           capture_output=True, text=True, env=env)
        log = self.tmp / "log"
        calls = [json.loads(l) for l in log.read_text().splitlines()] if log.exists() else []
        return p, calls

    @staticmethod
    def sends(calls):
        return [c[c.index("--text") + 1] for c in calls if c[:2] == ["terminal", "send"]]

    @staticmethod
    def creates(calls):
        return [c for c in calls if c[:2] == ["worktree", "create"]]

    @staticmethod
    def claude_argv(calls):
        """terminal create 的 --command 交給 shell 拆開後的 argv。"""
        return [shlex.split(c[c.index("--command") + 1]) for c in calls if c[:2] == ["terminal", "create"]]


class Delivery(Base):
    def test_delivered_on_first_read(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": DELIVERED}]})
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        line = p.stdout.strip()
        self.assertEqual(len(p.stdout.splitlines()), 1)
        for part in [f"worktree={WT}", "branch=me/42", "terminal=term_x", "session=sub-ag-42", "brief=delivered", "rename=at-launch"]:
            self.assertIn(part, line)
        self.assertTrue(line.startswith("launched: "))
        self.assertEqual(self.sends(calls), [])

    def test_long_brief_prompt_is_only_the_read_sentence(self):
        body = "\n".join(f"第 {i} 行：brief 內文" for i in range(60))
        self.brief.write_text(BRIEF + body + "\n")
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": BUSY_NO_BRIEF[:1] + DELIVERED}]})
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("brief=delivered", p.stdout)
        self.assertEqual(self.claude_argv(calls)[0][-1], f"請讀 {self.brief} 並照做")

    def test_wrapped_prompt_line_counts_as_delivered(self):
        sent = f"請讀 {self.brief} 並照做"
        cut = len(sent) // 2
        p, _ = self.run_launch({"create": create_ok(), "reads": [{"screen": ["❯ " + sent[:cut], "  " + sent[cut:], "⏺ Read(42.md)"]}]})
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("brief=delivered", p.stdout)

    def test_other_brief_path_does_not_count(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": [f"❯ 請讀 {self.tmp}/43.md 並照做", "⏺ Read(43.md)"]}]})
        self.assertEqual(p.returncode, lis.EXIT_BRIEF_UNKNOWN, p.stdout)
        self.assertEqual(self.sends(calls), [])

    def test_underscore_variant_path_does_not_count(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": [f"❯ 請讀 {self.tmp}/4_2.md 並照做", "⏺ Read(4_2.md)"]}]})
        self.assertEqual(p.returncode, lis.EXIT_BRIEF_UNKNOWN, p.stdout)
        self.assertEqual(self.sends(calls), [])

    def test_two_empty_prompts_resend_once(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": EMPTY}, {"screen": EMPTY}, {"screen": RESENT}]})
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("brief=resent", p.stdout)
        resends = [s for s in self.sends(calls) if s.startswith("請讀")]
        self.assertEqual(resends, [f"請讀 {self.brief} 並照做"])
        self.assertEqual(resends, [self.claude_argv(calls)[0][-1]])

    def test_one_empty_then_agent_output_does_not_resend(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": EMPTY}, {"screen": BUSY_NO_BRIEF}]})
        self.assertEqual(p.returncode, lis.EXIT_BRIEF_UNKNOWN, p.stdout)
        self.assertEqual(self.sends(calls), [])

    def test_non_consecutive_empty_prompts_do_not_resend(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": EMPTY}, {"screen": BOOTING}, {"screen": EMPTY}, {"screen": DELIVERED}]})
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("brief=delivered", p.stdout)
        self.assertFalse([s for s in self.sends(calls) if s.startswith("請讀")])

    def test_undeterminable_does_not_resend(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": BUSY_NO_BRIEF}]})
        self.assertEqual(p.returncode, lis.EXIT_BRIEF_UNKNOWN, p.stdout)
        self.assertTrue(p.stdout.startswith("brief-unknown: "))
        self.assertIn("brief=unknown rename=at-launch", p.stdout)
        self.assertEqual(self.sends(calls), [])

    def test_resend_not_confirmed_is_unknown_and_not_repeated(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": EMPTY}]})
        self.assertEqual(p.returncode, lis.EXIT_BRIEF_UNKNOWN, p.stdout)
        self.assertEqual(len([s for s in self.sends(calls) if s.startswith("請讀")]), 1)

    def test_booting_then_delivered(self):
        p, _ = self.run_launch({"create": create_ok(), "reads": [{"screen": BOOTING}, {"screen": DELIVERED}]})
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_first_line_only_in_older_output(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"older": DELIVERED[:1], "stream": ["⏺ 已在跑"], "screen": BUSY_NO_BRIEF}]})
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertTrue(any("--cursor" in c for c in calls))
        self.assertFalse([s for s in self.sends(calls) if s.startswith("請讀")])

    def test_echoed_launch_command_is_not_delivery(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"stream": TRUST[:1], "screen": TRUST[:1]}]})
        self.assertEqual(p.returncode, lis.EXIT_BRIEF_UNKNOWN, p.stdout)
        self.assertEqual(self.sends(calls), [])

    def test_trust_dialog_is_reported_at_once_and_not_answered(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"stream": TRUST, "screen": TRUST}]})
        self.assertEqual(p.returncode, lis.EXIT_BRIEF_UNKNOWN, p.stdout)
        self.assertIn("信任資料夾的對話框", p.stdout)
        self.assertEqual(self.sends(calls), [])
        self.assertEqual(len([c for c in calls if "--screen" in c]), 1)

    def test_menu_after_the_prompt_is_not_delivered(self):
        for menu in (["Do you want to proceed?"], ["❯ 1. Yes", "  2. No"]):
            with self.subTest(menu=menu):
                p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": DELIVERED + menu}]})
                self.assertEqual(p.returncode, lis.EXIT_BRIEF_UNKNOWN, p.stdout)
                self.assertIn("權限確認", p.stdout)
                self.assertEqual(self.sends(calls), [])

    def test_shell_prompt_glyph_is_not_an_empty_claude_prompt(self):
        shell = ["Last login: today", "❯"]
        _, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": shell}, {"screen": shell}, {"screen": DELIVERED}]})
        self.assertEqual(self.sends(calls), [])

    def test_echo_in_a_glyph_shell_does_not_hide_the_empty_claude_prompt(self):
        screen = ["❯ claude -n sub-ag-42 -- '請讀 {brief} 並照做'"] + EMPTY
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": screen}, {"screen": screen}, {"screen": RESENT}]})
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertEqual(self.sends(calls), [f"請讀 {self.brief} 並照做"])

    def test_no_handle_is_unknown(self):
        for term in ({"ok": True, "result": {}}, {"ok": False, "error": {"code": "runtime_timeout"}}):
            with self.subTest(term=term):
                p, _ = self.run_launch({"create": create_ok(), "terminal": term, "reads": [{}]})
                self.assertEqual(p.returncode, lis.EXIT_BRIEF_UNKNOWN, p.stdout)
                self.assertIn(f"worktree={WT}", p.stdout)
                self.assertNotIn("fallback", p.stdout)


class Names(Base):
    def test_suffix_when_taken(self):
        self.assertEqual(lis.sub_name("ag", "12", set()), "sub-ag-12")
        self.assertEqual(lis.sub_name("ag", "12", {"sub-ag-12"}), "sub-ag-12-2")
        self.assertEqual(lis.sub_name("ag", "12", {"sub-ag-12", "sub-ag-12-2"}), "sub-ag-12-3")
        self.assertEqual(lis.sub_name("ag", "12", {"sub-ag-12(2)"}), "sub-ag-12-2")
        self.assertEqual(lis.sub_name("wpp", "LAB-2464", set()), "sub-wpp-lab-2464")

    def test_name_from_open_sessions_and_report_to(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": DELIVERED}]},
                                   sessions=[{"name": "sub-ag-42"}, {"name": "main-ag-1211-1"}])
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("session=sub-ag-42-2", p.stdout)
        self.assertEqual(self.claude_argv(calls)[0][1:3], ["-n", "sub-ag-42-2"])

    def test_missing_brief_fails_before_any_orca_call(self):
        self.brief.unlink()
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": DELIVERED}]})
        self.assertEqual(p.returncode, lis.EXIT_USAGE, p.stdout)
        self.assertIn("讀不到 brief", p.stdout)
        self.assertEqual(calls, [])

    @unittest.skipIf(not hasattr(os, "geteuid") or os.geteuid() == 0, "root 或 Windows 讀得到 0o000 的檔")
    def test_unreadable_brief_fails_before_any_orca_call(self):
        self.brief.chmod(0)
        try:
            p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": DELIVERED}]})
        finally:
            self.brief.chmod(0o644)
        self.assertEqual(p.returncode, lis.EXIT_USAGE, p.stdout)
        self.assertIn("讀不到 brief", p.stdout)
        self.assertEqual(calls, [])

    def test_missing_report_to_needs_abbr(self):
        self.brief.write_text("# Brief\nBase ref：origin/main\n")
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": DELIVERED}]})
        self.assertEqual(p.returncode, lis.EXIT_USAGE, p.stdout)
        self.assertEqual(calls, [])


def fm_brief(*lines, end="---\n"):
    return "---\n" + "".join(l + "\n" for l in lines) + end + "# Brief：內文\n"


FM_OK = ("issue: 42", "base_ref: origin/release-1", "report_to: main-wpp-1226-2（有 (2)、(3) 這種編號的就送號碼最大的）")


class BriefFrontmatter(Base):
    def launch_with(self, text, *extra):
        self.brief.write_text(text)
        return self.run_launch({"create": create_ok(), "reads": [{"screen": DELIVERED}]}, *extra)

    def refused(self, text, line, part, *extra):
        p, calls = self.launch_with(text, *extra)
        self.assertEqual(p.returncode, lis.EXIT_USAGE, p.stdout + p.stderr)
        self.assertIn(f"第 {line} 行", p.stdout)
        self.assertIn(part, p.stdout)
        self.assertEqual(len(p.stdout.splitlines()), 1)
        self.assertEqual(calls, [])

    def launched(self, text, base, name, *extra):
        p, calls = self.launch_with(text, *extra)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        c = self.creates(calls)[0]
        self.assertEqual(c[c.index("--base-branch") + 1], base)
        self.assertEqual(self.claude_argv(calls)[0][1:3], ["-n", name])
        self.assertIn(f"session={name}", p.stdout)

    def test_valid(self):
        self.launched(fm_brief(*FM_OK), "origin/release-1", "sub-wpp-42")

    def test_body_fields_are_ignored(self):
        self.launched(fm_brief(*FM_OK) + BRIEF, "origin/release-1", "sub-wpp-42")

    def test_flags_win(self):
        self.launched(fm_brief(*FM_OK), "origin/x", "sub-zz-42", "--base", "origin/x", "--abbr", "zz")

    def test_flags_fill_missing_fields(self):
        self.launched(fm_brief("issue: 42"), "origin/x", "sub-zz-42", "--base", "origin/x", "--abbr", "zz")

    def test_missing_field_is_not_taken_from_the_body(self):
        for i, key in enumerate(lis.BRIEF_KEYS):
            with self.subTest(key=key):
                self.refused(fm_brief(*FM_OK[:i], *FM_OK[i + 1:]) + BRIEF, 1, f"缺 {key}")

    def test_unknown_key(self):
        self.refused(fm_brief(*FM_OK, "model: opus"), 5, "'model'")

    def test_duplicate_key(self):
        self.refused(fm_brief(*FM_OK, "base_ref: origin/main"), 5, "base_ref 重複")

    def test_unclosed(self):
        self.refused(fm_brief(*FM_OK, end=""), 5, "結尾")
        self.refused("---\n" + "\n".join(FM_OK) + "\n", 1, "沒有結尾")

    def test_empty_value(self):
        self.refused(fm_brief(FM_OK[0], "base_ref:", FM_OK[2]), 3, "base_ref 是空的")

    def test_unsupported_syntax(self):
        self.refused(fm_brief(FM_OK[0], "base_ref: [origin/main]", FM_OK[2]), 3, "不支援的寫法")
        self.refused(fm_brief(FM_OK[0], "  base_ref: origin/main", FM_OK[2]), 3, "key: value")

    def test_syntax_error_is_refused_even_with_flags(self):
        self.refused(fm_brief(*FM_OK, "model: opus"), 5, "'model'", "--base", "origin/x", "--abbr", "zz")

    def test_blank_line_before_it_does_not_skip_the_issue_check(self):
        self.refused("\n" + fm_brief("issue: 99", *FM_OK[1:]), 2, "檔案第一行", "--base", "origin/x", "--abbr", "zz")

    def test_values_the_script_cannot_use(self):
        self.refused(fm_brief("issue: 43", *FM_OK[1:]), 2, "--issue '42'")
        self.refused(fm_brief(FM_OK[0], "base_ref: origin/main（abc1234）", FM_OK[2]), 3, "只寫 ref 本身")
        self.refused(fm_brief(*FM_OK[:2], "report_to: someone"), 4, "main-<縮寫>")


class Launch(Base):
    def test_model_and_effort_always_passed(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": DELIVERED}]})
        self.assertEqual(self.claude_argv(calls), [["claude", "-n", "sub-ag-42", "--model", "opus", "--effort", "medium",
                                                    "--", f"請讀 {self.brief} 並照做"]])
        t = next(c for c in calls if c[:2] == ["terminal", "create"])
        self.assertEqual(t[t.index("--worktree") + 1], f"path:{WT}")
        c = self.creates(calls)[0]
        self.assertEqual(c[c.index("--base-branch") + 1], "origin/main")
        self.assertEqual(c[c.index("--parent-worktree") + 1], "path:/r")
        self.assertEqual(c[c.index("--issue") + 1], "42")
        self.assertNotIn("--agent", c)

    def test_model_override_keeps_effort(self):
        _, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": DELIVERED}]}, "--model", "claude-fable-5-2")
        self.assertEqual(self.claude_argv(calls)[0][3:7], ["--model", "claude-fable-5-2", "--effort", "medium"])

    def test_brief_path_with_quote_and_space_survives_the_shell(self):
        self.brief = self.tmp / "it's 42.md"
        self.brief.write_text(BRIEF)
        _, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": DELIVERED}]})
        self.assertEqual(self.claude_argv(calls)[0][-1], f"請讀 {self.brief} 並照做")

    def test_terminal_failure_prints_fallback_in_that_worktree(self):
        p, _ = self.run_launch({"create": create_ok(), "terminal": {"ok": False, "error": {"code": "boom"}}, "reads": [{}]})
        self.assertEqual(p.returncode, lis.EXIT_ORCA_FAILED, p.stdout)
        self.assertIn("stage=terminal error=boom", p.stdout)
        plain, _ = self.run_launch({"create": create_ok(), "terminal": "error: unknown option --command", "reads": [{}]})
        self.assertEqual(plain.returncode, lis.EXIT_ORCA_FAILED, plain.stdout)
        self.assertIn("stage=terminal error=no-json", plain.stdout)
        self.assertIn(f"|| fallback: cd {WT} && claude -n sub-ag-42 --model opus --effort medium -- ", p.stdout)

    def test_unregistered_repo_is_added_before_create_without_retry(self):
        p, calls = self.run_launch({"registered": False, "create": create_ok(), "reads": [{"screen": DELIVERED}]})
        self.assertEqual(p.returncode, 0, p.stdout)
        kinds = [c[:2] for c in calls[:3]]
        self.assertEqual(kinds, [["repo", "show"], ["repo", "add"], ["worktree", "create"]])
        self.assertEqual(len(self.creates(calls)), 1)
        self.assertFalse(any("--retry-launch" in c for c in calls))

    def test_registration_failure(self):
        p, calls = self.run_launch({"registered": False, "add_ok": False, "create": create_ok(), "reads": [{}]})
        self.assertEqual(p.returncode, lis.EXIT_ORCA_FAILED, p.stdout)
        self.assertEqual(self.creates(calls), [])
        self.assertIn("stage=repo-add", p.stdout)

    def test_create_failure_prints_fallback(self):
        p, calls = self.run_launch({"create": {"ok": False, "error": {"code": "boom"}}, "reads": [{}]})
        self.assertEqual(p.returncode, lis.EXIT_ORCA_FAILED, p.stdout)
        self.assertIn("stage=create error=boom", p.stdout)
        self.assertIn("|| fallback: cd /r && claude -w 42 -n sub-ag-42 --model opus --effort medium", p.stdout)
        self.assertEqual(len(self.creates(calls)), 1)

    def test_orca_missing_prints_fallback(self):
        p, _ = self.run_launch({"create": create_ok(), "reads": [{}]}, orca=self.tmp / "no-such-orca")
        self.assertEqual(p.returncode, lis.EXIT_NO_ORCA, p.stdout)
        self.assertTrue(p.stdout.startswith("orca-missing: "))
        self.assertIn("--model opus --effort medium --permission-mode auto", p.stdout)
        self.assertIn(f"'請讀 {self.brief} 並照做'", p.stdout)
        self.assertNotIn("$(cat", p.stdout)

    def test_orca_not_executable_counts_as_missing(self):
        self.fake.chmod(0o644)
        p, _ = self.run_launch({"create": create_ok(), "reads": [{}]})
        self.assertEqual(p.returncode, lis.EXIT_NO_ORCA, p.stdout + p.stderr)
        self.assertIn("|| fallback: ", p.stdout)

    def test_terminal_create_timeout_is_unknown_not_failed(self):
        def fake(args, timeout=180):
            if args[:2] == ["terminal", "create"]:
                return None, None
            return 0, {"ok": True, "result": {"worktree": {"path": WT, "branch": "b"}}}

        out = io.StringIO()
        with mock.patch.object(lis, "orca", fake), mock.patch.object(lis, "SESSIONS_DIR", self.sessions), contextlib.redirect_stdout(out):
            code = lis.main(["--repo", "/r", "--brief", str(self.brief), "--issue", "42"])
        self.assertEqual(code, lis.EXIT_BRIEF_UNKNOWN, out.getvalue())
        self.assertNotIn("fallback", out.getvalue())

    def test_read_timeout_after_create_reports_worktree(self):
        real = subprocess.run

        def fake_run(cmd, **kw):
            if cmd[1:3] == ["terminal", "read"]:
                raise subprocess.TimeoutExpired(cmd, 180)
            return real(cmd, **kw)

        sc = self.tmp / "scenario.json"
        sc.write_text(json.dumps({"create": create_ok(), "reads": [{}]}))
        env = {"FAKE_ORCA_SCENARIO": str(sc), "FAKE_ORCA_STATE": str(self.tmp / "state.json"), "FAKE_ORCA_LOG": str(self.tmp / "log")}
        out = io.StringIO()
        with mock.patch.dict(os.environ, env), mock.patch.object(lis, "ORCA", str(self.fake)), \
                mock.patch.object(lis, "SESSIONS_DIR", self.sessions), mock.patch.object(lis, "BOOT_POLL_SECONDS", 0), \
                mock.patch.object(lis.subprocess, "run", fake_run), contextlib.redirect_stdout(out):
            code = lis.main(["--repo", "/r", "--brief", str(self.brief), "--issue", "42"])
        self.assertEqual(code, lis.EXIT_BRIEF_UNKNOWN, out.getvalue())
        self.assertIn(f"worktree={WT}", out.getvalue())
        self.assertIn("terminal=term_x", out.getvalue())

    def test_exit_codes_distinct(self):
        codes = {lis.EXIT_OK, lis.EXIT_USAGE, lis.EXIT_NO_ORCA, lis.EXIT_ORCA_FAILED, lis.EXIT_BRIEF_UNKNOWN}
        self.assertEqual(len(codes), 5)


class BlankTab(Base):
    @staticmethod
    def tab(handle, title="42", **panes):
        return {"title": title, "panes": dict({"type": "terminal", "handle": handle}, **panes)}

    def closed(self, *tabs, **scenario):
        self.calls = self.run_launch({"create": create_ok(), "tabs": list(tabs), "reads": [{"screen": DELIVERED}], **scenario})[1]
        (self.tmp / "log").unlink()
        return [c[c.index("--terminal") + 1] for c in self.calls if c[:2] == ["terminal", "close"]]

    def test_closes_only_the_blank_tab(self):
        for setup in (self.tab("setup", title="初始設定"), self.tab("setup", title="42", paneTitle="初始設定")):
            with self.subTest(setup=setup):
                self.assertEqual(self.closed(self.tab("blank"), setup), ["blank"])

    def test_title_rewritten_by_the_shell_is_still_the_blank_tab(self):
        for title in ("../42", "..kspaces/r/42", "~/r/42", "me@host: ~/r/42"):
            with self.subTest(title=title):
                self.assertEqual(self.closed(self.tab("blank", title=title), self.tab("setup", title="初始設定")), ["blank"])

    def test_found_before_claude_starts_and_closed_after(self):
        self.closed(self.tab("blank"))
        kinds = [c[:2] for c in self.calls]
        order = [kinds.index(["terminal", k]) for k in ("list", "create", "close")]
        self.assertEqual(order, sorted(order))

    def test_kept_when_claude_did_not_start(self):
        self.assertEqual(self.closed(self.tab("blank"), terminal={"ok": False, "error": {"code": "boom"}}), [])

    def test_unrecognised_tabs_are_left_alone(self):
        for tabs in ([self.tab("a"), self.tab("b")], [self.tab("a", title="dev")], [self.tab("a", title="..")],
                     [self.tab("a", title="../43")], [{"title": "42", "panes": {"type": "split", "handle": "a"}}], []):
            with self.subTest(tabs=tabs):
                self.assertEqual(self.closed(*tabs), [])


    def test_claude_tab_itself_is_never_closed(self):
        self.assertEqual(self.closed(self.tab("term_x")), [])

    def find(self, *replies):
        """replies：每次 terminal list 依序回的分頁；None＝等 orca 逾時。回傳 (結果, 呼叫次數, 用過的 timeout)。"""
        seen = []

        def fake(args, timeout=180):
            seen.append(timeout)
            tabs = replies[min(len(seen), len(replies)) - 1]
            return (None, None) if tabs is None else (0, {"ok": True, "result": {"visualLayouts": [{"root": {"tabs": tabs}}]}})

        with mock.patch.object(lis, "orca", fake), mock.patch.object(lis, "BOOT_POLL_SECONDS", 0):
            return lis.find_blank_tab(WT), len(seen), set(seen)

    def test_blank_tab_listed_later_is_found(self):
        setup = self.tab("setup", title="初始設定")
        for first in ([], [setup]):
            with self.subTest(first=first):
                self.assertEqual(self.find(first, [setup, self.tab("blank")])[:2], ("blank", 2))

    def test_hung_list_gives_up_at_once(self):
        self.assertEqual(self.find(None), (None, 1, {lis.FIND_TAB_SECONDS}))


class Deadline(unittest.TestCase):
    def test_hung_reads_stop_at_the_deadline(self):
        clock, reads = [0], []

        def hung_read(handle):
            reads.append(handle)
            clock[0] += 60
            return [], []

        with mock.patch.object(lis, "read_all", hung_read), mock.patch.object(lis.time, "sleep", lambda s: None), \
                mock.patch.object(lis.time, "monotonic", lambda: clock[0]):
            self.assertEqual(lis.confirm_delivery("h", "p"), "unknown")
        self.assertEqual(len(reads), 2)


class Batch(Base):
    def group(self, issue, brief=None, repo="/r"):
        if brief is None:
            brief = self.tmp / f"{issue}.md"
            brief.write_text(BRIEF)
        return ["--next", "--repo", repo, "--brief", str(brief), "--issue", issue]

    def run_main(self, orca_fn, *issues):
        argv = ["--repo", "/r", "--brief", str(self.brief), "--issue", "42"]
        for i in issues:
            argv += self.group(i)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(lis, "orca", orca_fn), mock.patch.object(lis, "SESSIONS_DIR", self.sessions), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = lis.main(argv)
        return code, out.getvalue(), err.getvalue()

    def fake_screen_42(self, args, timeout=180):
        """兩個 issue 都起成，畫面上都只有 42 的啟動提示：42 送達、43 判不出來。"""
        if args[:2] == ["terminal", "read"]:
            return 0, {"ok": True, "result": {"terminal": {"tail": [f"❯ 請讀 {self.brief} 並照做", "⏺ 好"]}}}
        return 0, {"ok": True, "result": {"worktree": {"path": WT, "branch": "b"}, "terminal": {"handle": "t"}}}

    def test_each_issue_prints_one_line(self):
        code, out, err = self.run_main(self.fake_screen_42, "43")
        self.assertEqual(code, lis.EXIT_BRIEF_UNKNOWN, out + err)
        lines = sorted(out.splitlines())
        self.assertEqual(len(lines), 2, out)
        self.assertTrue(lines[0].startswith("brief-unknown: ") and "session=sub-ag-43 " in lines[0], out)
        self.assertTrue(lines[1].startswith("launched: ") and "session=sub-ag-42 " in lines[1], out)

    def test_one_bad_issue_stops_the_whole_batch_before_orca(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": DELIVERED}]}, *self.group("43", brief=self.tmp / "none.md"))
        self.assertEqual(p.returncode, lis.EXIT_USAGE, p.stdout)
        lines = p.stdout.splitlines()
        self.assertEqual([l.split(" error=")[0] for l in lines], ["usage: issue=42", "usage: issue=43"])
        self.assertIn("讀不到 brief", lines[1])
        self.assertEqual(calls, [])

    def test_duplicate_issue_in_same_repo_is_rejected(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{}]}, *self.group("42"))
        self.assertEqual(p.returncode, lis.EXIT_USAGE, p.stdout)
        self.assertIn("代號重複", p.stdout)
        self.assertEqual(calls, [])

    def test_same_code_in_two_repos_gets_distinct_names(self):
        names = []

        def fake(args, timeout=180):
            if args[:2] == ["terminal", "create"]:
                names.append(shlex.split(args[args.index("--command") + 1])[2])
            return self.fake_screen_42(args)

        argv = ["--repo", "/r", "--brief", str(self.brief), "--issue", "42", *self.group("42", brief=self.brief, repo="/r2")]
        with mock.patch.object(lis, "orca", fake), mock.patch.object(lis, "SESSIONS_DIR", self.sessions), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(lis.main(argv), lis.EXIT_OK)
        self.assertEqual(sorted(names), ["sub-ag-42", "sub-ag-42-2"])

    def test_worktrees_are_created_at_the_same_time(self):
        # 兩個 create 都到了才放行：依序跑的話第一個會等到逾時，barrier 丟例外
        barrier = threading.Barrier(2, timeout=5)

        def fake(args, timeout=180):
            if args[:2] == ["worktree", "create"]:
                barrier.wait()
                return 1, {"ok": False, "error": {"code": "reached"}}
            return 0, {"ok": True, "result": {}}

        code, out, err = self.run_main(fake, "43")
        self.assertEqual(code, lis.EXIT_ORCA_FAILED, err)
        self.assertEqual(out.count("error=reached"), 2, out + err)

    def test_unregistered_repo_is_added_once(self):
        added = []

        def fake(args, timeout=180):
            if args[:2] == ["repo", "show"]:
                if added:
                    return 0, {"ok": True}
                time.sleep(0.05)
                return 1, {"ok": False, "error": {"code": "repo_not_found"}}
            if args[:2] == ["repo", "add"]:
                added.append(args)
                return 0, {"ok": True}
            return 1, {"ok": False, "error": {"code": "stop"}}

        self.run_main(fake, "43")
        self.assertEqual(len(added), 1)

    def test_crash_in_one_issue_keeps_the_others_line(self):
        def fake(args, timeout=180):
            if args[:2] == ["worktree", "create"] and "43" in args:
                raise RuntimeError("boom")
            return self.fake_screen_42(args)

        code, out, err = self.run_main(fake, "43")
        self.assertEqual(code, 1)
        self.assertIn("launched: ", out)
        self.assertEqual(len(out.splitlines()), 1)
        self.assertIn("43: 腳本出錯", err)


if __name__ == "__main__":
    unittest.main()
