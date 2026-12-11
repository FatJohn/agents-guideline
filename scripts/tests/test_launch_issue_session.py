"""scripts/launch-issue-session.py 的測試。執行：python3 -m unittest scripts/tests/test_launch_issue_session.py

orca 換成假的可執行檔（LAUNCH_ISSUE_SESSION_ORCA 指過去），依情境 JSON 回應並把每次呼叫記進 log；
不啟動真的 session。回應形狀照 docs/reviews/orca-cli-probes.md「launch」的實跑紀錄。"""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import textwrap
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
    st = json.load(open(state_p)) if os.path.exists(state_p) else {"i": 0, "renamed": False, "registered": sc.get("registered", True)}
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
    elif a[:2] == ["terminal", "read"]:
        reads = sc["reads"]
        r = reads[min(st["i"], len(reads) - 1)]
        if "--screen" in a:
            lines = list(r.get("screen", []))
            if st["renamed"]:
                lines += sc.get("after_rename", [])
            st["i"] += 1
            out = term(lines, source="screen")
        elif "--cursor" in a:
            out = term(r.get("older", []))
        else:
            extra = {"limited": True, "oldestCursor": 0} if r.get("older") else {}
            out = term(r.get("stream", []), **extra)
    elif a[:2] == ["terminal", "send"]:
        text = a[a.index("--text") + 1]
        if text.startswith("/rename"):
            st["renamed"] = True
        out = {"ok": True, "result": {"send": {"prompt": {"stages": sc.get("send_stages", ["input_accepted"])}}}}
    json.dump(st, open(state_p, "w"))
    print(json.dumps(out))
    sys.exit(0 if out.get("ok") else 1)
''').lstrip()

BRIEF = "# Brief：#42 做一件很長很長的事情好讓第一行夠長\n\nReport to: main-ag-1211-1\nBase ref：origin/main（abc1234）\n"
WT = "/r/.orca/workspaces/r/42"
EMPTY = ["╭─ Claude Code ─╮", "", "────────", "❯", "────────", "  ⏵⏵ auto mode on"]
BOOTING = ["Last login: today", "$ claude --model claude-opus-5-5 --effort medium"]
DELIVERED = ["❯ 請讀 {brief} 並照做", "", "⏺ Read(42.md)"]
BUSY_NO_BRIEF = ["⏺ Running tests…", "  ⎿  ok", "❯"]
RESENT = ["❯ 請讀 {brief} 並照做", "⏺ 好"]


def create_ok(handle_top=None, handle_launch="term_x"):
    res = {"worktree": {"path": WT, "branch": "refs/heads/me/42", "createdWithAgent": "claude"},
           "launch": {"outcome": {"kind": "terminal", "handle": handle_launch}}}
    if handle_top is not None:
        res["agentTerminalHandle"] = handle_top
    return {"ok": True, "result": res}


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


class Delivery(Base):
    def test_delivered_on_first_read(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": DELIVERED}],
                                    "after_rename": ["Session renamed to: sub-ag-42"]})
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        line = p.stdout.strip()
        self.assertEqual(len(p.stdout.splitlines()), 1)
        for part in [f"worktree={WT}", "branch=me/42", "terminal=term_x", "session=sub-ag-42", "brief=delivered", "rename=confirmed"]:
            self.assertIn(part, line)
        self.assertTrue(line.startswith("launched: "))
        self.assertEqual(self.sends(calls), ["/rename sub-ag-42"])

    def test_long_brief_prompt_is_only_the_read_sentence(self):
        body = "\n".join(f"第 {i} 行：brief 內文" for i in range(60))
        self.brief.write_text(BRIEF + body + "\n")
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": BUSY_NO_BRIEF[:1] + DELIVERED}],
                                    "after_rename": ["Session renamed to: sub-ag-42"]})
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("brief=delivered", p.stdout)
        c = self.creates(calls)[0]
        self.assertEqual(c[c.index("--prompt") + 1], f"請讀 {self.brief} 並照做")

    def test_wrapped_prompt_line_counts_as_delivered(self):
        sent = f"請讀 {self.brief} 並照做"
        cut = len(sent) // 2
        p, _ = self.run_launch({"create": create_ok(), "reads": [{"screen": ["❯ " + sent[:cut], "  " + sent[cut:], "⏺ Read(42.md)"]}],
                                "after_rename": ["Session renamed to: sub-ag-42"]})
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
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": EMPTY}, {"screen": EMPTY}, {"screen": RESENT}],
                                    "after_rename": ["Session renamed to: sub-ag-42"]})
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("brief=resent", p.stdout)
        resends = [s for s in self.sends(calls) if s.startswith("請讀")]
        self.assertEqual(resends, [f"請讀 {self.brief} 並照做"])
        c = self.creates(calls)[0]
        self.assertEqual(resends, [c[c.index("--prompt") + 1]])

    def test_one_empty_then_agent_output_does_not_resend(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": EMPTY}, {"screen": BUSY_NO_BRIEF}]})
        self.assertEqual(p.returncode, lis.EXIT_BRIEF_UNKNOWN, p.stdout)
        self.assertEqual(self.sends(calls), [])

    def test_non_consecutive_empty_prompts_do_not_resend(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": EMPTY}, {"screen": BOOTING}, {"screen": EMPTY}, {"screen": DELIVERED}],
                                    "after_rename": ["Session renamed to: sub-ag-42"]})
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("brief=delivered", p.stdout)
        self.assertFalse([s for s in self.sends(calls) if s.startswith("請讀")])

    def test_undeterminable_does_not_resend_or_rename(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": BUSY_NO_BRIEF}]})
        self.assertEqual(p.returncode, lis.EXIT_BRIEF_UNKNOWN, p.stdout)
        self.assertTrue(p.stdout.startswith("brief-unknown: "))
        self.assertIn("brief=unknown rename=not-sent", p.stdout)
        self.assertEqual(self.sends(calls), [])

    def test_resend_not_confirmed_is_unknown_and_not_repeated(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": EMPTY}]})
        self.assertEqual(p.returncode, lis.EXIT_BRIEF_UNKNOWN, p.stdout)
        self.assertEqual(len([s for s in self.sends(calls) if s.startswith("請讀")]), 1)

    def test_booting_then_delivered(self):
        p, _ = self.run_launch({"create": create_ok(), "reads": [{"screen": BOOTING}, {"screen": DELIVERED}],
                                "after_rename": ["Session renamed to: sub-ag-42"]})
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_first_line_only_in_older_output(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"older": DELIVERED[:1], "stream": ["⏺ 已在跑"], "screen": BUSY_NO_BRIEF}],
                                    "after_rename": ["Session renamed to: sub-ag-42"]})
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertTrue(any("--cursor" in c for c in calls))
        self.assertFalse([s for s in self.sends(calls) if s.startswith("請讀")])

    def test_handle_prefers_agent_terminal_handle(self):
        p, _ = self.run_launch({"create": create_ok(handle_top="term_top"), "reads": [{"screen": DELIVERED}],
                                "after_rename": ["Session renamed to: sub-ag-42"]})
        self.assertIn("terminal=term_top", p.stdout)

    def test_null_agent_terminal_handle_falls_back_to_launch_outcome(self):
        p, _ = self.run_launch({"create": create_ok(handle_top=None, handle_launch="term_launch"), "reads": [{"screen": DELIVERED}],
                                "after_rename": ["Session renamed to: sub-ag-42"]})
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("terminal=term_launch", p.stdout)


class Rename(Base):
    def test_statusline_session_field_counts(self):
        p, _ = self.run_launch({"create": create_ok(), "reads": [{"screen": DELIVERED}],
                                "after_rename": ["   Session: sub-ag-42  Model: Opus 5.5"]})
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_prefix_of_other_name_does_not_count(self):
        p, _ = self.run_launch({"create": create_ok(), "reads": [{"screen": DELIVERED}],
                                "after_rename": ["   Session: sub-ag-420  Model: Opus 5.5"]})
        self.assertEqual(p.returncode, lis.EXIT_RENAME_UNCONFIRMED, p.stdout)

    def test_unconfirmed_rename(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": DELIVERED}]})
        self.assertEqual(p.returncode, lis.EXIT_RENAME_UNCONFIRMED, p.stdout)
        self.assertIn("rename=unconfirmed", p.stdout)
        self.assertEqual(self.sends(calls), ["/rename sub-ag-42"])

    def test_menu_on_screen_skips_rename(self):
        menu = DELIVERED + ["Do you want to proceed?", "❯ 1. Yes", "  2. No"]
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": menu}]})
        self.assertEqual(p.returncode, lis.EXIT_RENAME_UNCONFIRMED, p.stdout)
        self.assertIn("rename=skipped-menu", p.stdout)
        self.assertIn("權限確認", p.stdout)
        self.assertEqual(self.sends(calls), [])


class Names(Base):
    def test_suffix_when_taken(self):
        self.assertEqual(lis.sub_name("ag", "12", set()), "sub-ag-12")
        self.assertEqual(lis.sub_name("ag", "12", {"sub-ag-12"}), "sub-ag-12-2")
        self.assertEqual(lis.sub_name("ag", "12", {"sub-ag-12", "sub-ag-12-2"}), "sub-ag-12-3")
        self.assertEqual(lis.sub_name("wpp", "LAB-2464", set()), "sub-wpp-lab-2464")

    def test_name_from_open_sessions_and_report_to(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": DELIVERED}],
                                    "after_rename": ["Session renamed to: sub-ag-42-2"]},
                                   sessions=[{"name": "sub-ag-42"}, {"name": "main-ag-1211-1"}])
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("session=sub-ag-42-2", p.stdout)
        self.assertEqual(self.sends(calls), ["/rename sub-ag-42-2"])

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


class Launch(Base):
    def test_model_and_effort_always_passed(self):
        p, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": DELIVERED}],
                                    "after_rename": ["Session renamed to: sub-ag-42"]})
        c = self.creates(calls)[0]
        self.assertEqual(c[c.index("--model") + 1], "claude-opus-5-5")
        self.assertEqual(c[c.index("--effort") + 1], "medium")
        self.assertEqual(c[c.index("--base-branch") + 1], "origin/main")
        self.assertEqual(c[c.index("--issue") + 1], "42")
        for flag in ["--surface", "--parent-worktree", "--prompt", "--json"]:
            self.assertIn(flag, c)
        self.assertLess(c.index("--effort"), c.index("--prompt"))

    def test_model_override_keeps_effort(self):
        _, calls = self.run_launch({"create": create_ok(), "reads": [{"screen": DELIVERED}]}, "--model", "claude-fable-5-2")
        c = self.creates(calls)[0]
        self.assertEqual(c[c.index("--model") + 1], "claude-fable-5-2")
        self.assertEqual(c[c.index("--effort") + 1], "medium")

    def test_unregistered_repo_is_added_before_create_without_retry(self):
        p, calls = self.run_launch({"registered": False, "create": create_ok(), "reads": [{"screen": DELIVERED}],
                                    "after_rename": ["Session renamed to: sub-ag-42"]})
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
        self.assertIn("|| fallback: cd /r && claude -w 42 -n sub-ag-42 --model claude-opus-5-5 --effort medium", p.stdout)
        self.assertEqual(len(self.creates(calls)), 1)

    def test_orca_missing_prints_fallback(self):
        p, _ = self.run_launch({"create": create_ok(), "reads": [{}]}, orca=self.tmp / "no-such-orca")
        self.assertEqual(p.returncode, lis.EXIT_NO_ORCA, p.stdout)
        self.assertTrue(p.stdout.startswith("orca-missing: "))
        self.assertIn("--model claude-opus-5-5 --effort medium --permission-mode auto", p.stdout)
        self.assertIn(f"'請讀 {self.brief} 並照做'", p.stdout)
        self.assertNotIn("$(cat", p.stdout)

    def test_orca_not_executable_counts_as_missing(self):
        self.fake.chmod(0o644)
        p, _ = self.run_launch({"create": create_ok(), "reads": [{}]})
        self.assertEqual(p.returncode, lis.EXIT_NO_ORCA, p.stdout + p.stderr)
        self.assertIn("|| fallback: ", p.stdout)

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
                mock.patch.object(lis, "SESSIONS_DIR", self.sessions), mock.patch.object(lis, "POLL_SECONDS", 0), \
                mock.patch.object(lis.subprocess, "run", fake_run), contextlib.redirect_stdout(out):
            code = lis.main(["--repo", "/r", "--brief", str(self.brief), "--issue", "42"])
        self.assertEqual(code, lis.EXIT_BRIEF_UNKNOWN, out.getvalue())
        self.assertIn(f"worktree={WT}", out.getvalue())
        self.assertIn("terminal=term_x", out.getvalue())

    def test_exit_codes_distinct(self):
        codes = {lis.EXIT_OK, lis.EXIT_USAGE, lis.EXIT_NO_ORCA, lis.EXIT_ORCA_FAILED, lis.EXIT_BRIEF_UNKNOWN, lis.EXIT_RENAME_UNCONFIRMED}
        self.assertEqual(len(codes), 6)


if __name__ == "__main__":
    unittest.main()
