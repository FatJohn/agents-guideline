"""scripts/codex-exit-check.py 的隔離 fixture 測試。"""

import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / "codex-exit-check.py"
spec = importlib.util.spec_from_file_location("codex_exit_check", SCRIPT)
cx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cx)
REAL_RUN_COMMAND = cx.run_command


GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.com",
}


def git(path, *args):
    return subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True, text=True).stdout.strip()


class CodexExitFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        with mock.patch.dict(os.environ, GIT_ENV):
            self.repo = self.root / "repo"
            self.repo.mkdir()
            git(self.repo, "init", "-q", "-b", "main")
            (self.repo / "README.md").write_text("fixture\n")
            git(self.repo, "add", ".")
            git(self.repo, "commit", "-qm", "fixture")
            self.base = git(self.repo, "rev-parse", "HEAD")
            self.worktree = self.root / "worktree"
            git(self.repo, "worktree", "add", "-q", "-b", "codex/fixture", str(self.worktree), self.base)
        self.brief = self.repo / ".worktrees" / "briefs" / "fixture.md"
        self.brief.parent.mkdir(parents=True)
        self.brief.write_text("---\nissue: fixture\nbase_ref: origin/main\nreport_to: main-ag-1226-1（接手時送最新）\n---\n# fixture\n")
        self.target = "term-target"
        self.inventory = "term-inventory"
        self.tab = "tab-target"
        self.target_terminal = {
            "handle": self.target,
            "tabId": self.tab,
            "connected": True,
            "writable": True,
            "orphaned": False,
            "worktreePath": str(self.worktree),
            "agentIdentity": "codex",
        }
        self.inventory_terminal = {
            "handle": self.inventory,
            "tabId": "tab-inventory",
            "connected": True,
            "writable": True,
            "orphaned": False,
            "worktreePath": str(self.repo),
            "agentIdentity": "codex",
        }
        self.target_agent = {
            "address": self.target,
            "agentType": "codex",
            "state": "done",
            "programStatus": {"state": "done"},
            "agentWait": None,
            "prompt": f"請讀 {self.brief} 並照做",
        }
        self.inventory_agent = {
            "address": self.inventory,
            "agentType": "codex",
            "conversationName": "main-ag-1226-1",
            "state": "done",
            "programStatus": {"state": "done"},
            "agentWait": None,
        }
        self.codex_home = self.root / "codex-home"
        self.thread_locks = self.codex_home / "thread-writer-locks"
        self.thread_locks.mkdir(parents=True)
        self.process_lock_id = "session-fixture"
        (self.thread_locks / f"{self.process_lock_id}.lock").touch()
        session_dir = self.codex_home / "sessions" / "2026" / "12" / "26"
        session_dir.mkdir(parents=True)
        self.transcript = session_dir / "rollout-2026-12-26T22-30-53-session-fixture.jsonl"
        self.write_transcript()

    def write_transcript(self, *, pending=False, final_role="assistant", tool_kind="custom_tool_call", with_output=False):
        items = [
            {"type": "session_meta", "payload": {
                "session_id": "session-fixture", "timestamp": "2026-12-26T22:30:53+08:00",
                "cwd": str(self.worktree)}},
            {"type": "response_item", "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": str(self.brief)}]}},
        ]
        if pending:
            call = {"type": tool_kind, "call_id": "call-pending", "status": "completed", "name": "fixture_tool"}
            call["input" if tool_kind == "custom_tool_call" else "arguments"] = "{}"
            items.append({"type": "response_item", "payload": call})
            if with_output:
                output_kind = "function_call_output" if tool_kind == "function_call" else "custom_tool_call_output"
                output = "fixture output" if tool_kind == "function_call" else [{"type": "input_text", "text": "fixture output"}]
                items.append({"type": "response_item", "payload": {"type": output_kind, "call_id": "call-pending", "output": output}})
        items.append({"type": "response_item", "payload": {"type": "message", "role": "assistant", "status": "completed"}})
        if final_role == "user":
            items.append({"type": "response_item", "payload": {"type": "message", "role": "user", "status": "completed"}})
        self.transcript.write_text("\n".join(json.dumps(item) for item in items) + "\n")

    def append_event_user_message(self, text):
        event = {"type": "event_msg", "payload": {
            "type": "item_completed",
            "item": {"type": "UserMessage", "content": [{"type": "text", "text": text}]},
        }}
        self.transcript.write_text(self.transcript.read_text() + json.dumps(event) + "\n")

    def fake_json(self, _orca, args):
        if args[:2] == ["terminal", "show"]:
            handle = args[-1]
            if handle == self.target:
                return {"terminal": self.target_terminal}, None
            if handle == self.inventory:
                return {"terminal": self.inventory_terminal}, None
        if args[:2] == ["terminal", "list"]:
            return {"terminals": [self.target_terminal]}, None
        if args[:2] == ["worktree", "ps"]:
            return {"worktrees": [
                {"path": str(self.repo), "agents": [self.inventory_agent]},
                {"path": str(self.worktree), "agents": [self.target_agent]},
            ]}, None
        self.fail(f"unexpected Orca args: {args}")

    def fake_command(self, command):
        if command[:2] == ["ps", "-axo"]:
            return 0, f"123 codex codex -C {self.worktree} -c shell_environment_policy.set.ORCA_TERMINAL_HANDLE='{self.target}'\n", ""
        if command[:2] == ["ps", "-p"]:
            # ps 印的是本地時間；寫死字串只在 +08:00 的機器上對得上 transcript 的 timestamp。
            started = datetime.fromisoformat("2026-12-26T22:30:53+08:00").astimezone()
            return 0, started.strftime("%a %b %d %H:%M:%S %Y\n"), ""
        if command[:2] == ["lsof", "-a"]:
            if "-d" not in command:
                lock = self.thread_locks / f"{self.process_lock_id}.lock"
                return 0, f"p123\nn{lock}\n", ""
            return 0, f"p123\nfcwd\nn{self.worktree}\n", ""
        return REAL_RUN_COMMAND(command)

    def execute(self, json_func=None, env_overrides=None, evaluate_result=None, **overrides):
        environment = {**GIT_ENV, "CODEX_HOME": str(self.codex_home), "ORCA_TERMINAL_HANDLE": self.inventory}
        environment.update(env_overrides or {})
        if evaluate_result is None:
            evaluate_result = ([], {"head": "head", "branch": "codex/fixture"})
        with mock.patch.dict(os.environ, environment, clear=True), \
                mock.patch.object(cx, "run_json", side_effect=json_func or self.fake_json), \
                mock.patch.object(cx, "run_command", side_effect=self.fake_command), \
                mock.patch.object(cx.wcc, "evaluate", return_value=evaluate_result) as evaluate:
            values = {
                "repo": self.repo,
                "worktree": self.worktree,
                "inventory_handle": self.inventory,
                "target_handle": self.target,
                "target_session_id": "session-fixture",
                "orca": "fake-orca",
            }
            values.update(overrides)
            safe, info = cx.run_check(**values)
            return safe, info, evaluate

    def test_completed_target_passes_and_only_allows_exact_pid(self):
        safe, info, evaluate = self.execute()
        self.assertTrue(safe, info)
        self.assertEqual(info["session_id"], "session-fixture")
        self.assertEqual(info["target_pid"], 123)
        self.assertEqual(evaluate.call_args.kwargs, {"authorized": False, "allowed_pids": {123}})

    def test_combined_harness_context_requires_provenance_and_same_checkout(self):
        lines = self.transcript.read_text().splitlines()
        instructions = f"# AGENTS.md instructions for {self.worktree}\n\n<INSTRUCTIONS>\nx\n</INSTRUCTIONS>"
        for source, cwd, suffix, expected in [
            ("harness", self.worktree, "", True),
            ("user", self.worktree, "", False),
            ("harness", self.repo, "", False),
            ("harness", self.worktree, "more work", False),
        ]:
            with self.subTest(source=source, cwd=cwd, suffix=suffix):
                env = f"<environment_context>\n  <cwd>{cwd}</cwd>\n</environment_context>{suffix}"
                context = {"type": "response_item", "payload": {
                    "type": "message", "role": "user",
                    "content": [{"type": "input_text", "text": t} for t in (instructions, env)],
                    "internal_chat_message_metadata_passthrough": {
                        "content_item_kinds": ["agents_md.instructions", "environments.environment_context"],
                        "content_item_metadata": [{"provenance": {"type": "agents_md"}},
                                                  {"provenance": {"type": source, "hook": False}}],
                    },
                }}
                self.transcript.write_text("\n".join([lines[0], json.dumps(context), *lines[1:]]) + "\n")
                safe, info, _ = self.execute()
                self.assertEqual(safe, expected, info)

    def test_program_status_retry_requires_same_agent_and_explicit_idle(self):
        for change, expected in [
            ({"programStatus": {"state": "done"}}, True),
            ({"programStatus": {"state": "working"}}, False),
            ({"programStatus": {"state": "done"}, "orcaSessionId": "new"}, False),
            ({"programStatus": {"state": "done"}, "agentWait": True}, False),
            ({}, False),
        ]:
            with self.subTest(change=change):
                seen = []
                def query(orca, args):
                    result, error = self.fake_json(orca, args)
                    if args[:2] == ["worktree", "ps"]:
                        seen.append(args)
                        row = dict(self.target_agent, orcaSessionId="original")
                        row.pop("programStatus")
                        if len(seen) > 1:
                            row.update(change)
                        result["worktrees"][1]["agents"] = [row]
                    return result, error

                safe, info, _ = self.execute(json_func=query)
                self.assertEqual(safe, expected, info)
                self.assertEqual(len(seen), 2)
                self.assertTrue(all("--agent-wait" in args for args in seen))

    def test_retry_rejects_replaced_tab(self):
        self.target_agent["orcaSessionId"] = "original"
        self.target_agent.pop("programStatus")
        def replaced(orca, args):
            if args[:2] == ["terminal", "show"] and args[-1] == self.target:
                if self.target_terminal.get("ptyId"):
                    self.target_terminal["tabId"] = "replacement"
                    self.target_agent["programStatus"] = {"state": "done"}
                self.target_terminal["ptyId"] = "pty"
            return self.fake_json(orca, args)

        safe, info, evaluate = self.execute(json_func=replaced)
        self.assertFalse(safe)
        self.assertIn("重查 programStatus", str(info["problems"]))
        evaluate.assert_not_called()

    def test_numeric_wait_is_not_boolean_false(self):
        self.target_agent["agentWait"] = 0
        safe, info, evaluate = self.execute()
        self.assertFalse(safe, info)
        evaluate.assert_not_called()

    def test_terminal_list_requires_exact_types_and_matching_runtime_if_present(self):
        self.target_terminal["paneRuntimeId"] = 1
        for delta, expected in [({}, True), ({"paneRuntimeId": 1}, True),
                                ({"paneRuntimeId": 2}, False), ({"paneRuntimeId": True}, False),
                                ({"connected": 1}, False), ({"writable": 1}, False),
                                ({"orphaned": 0}, False)]:
            with self.subTest(delta=delta):
                def query(orca, args):
                    result, error = self.fake_json(orca, args)
                    if args[:2] == ["terminal", "list"]:
                        row = dict(self.target_terminal)
                        row.pop("paneRuntimeId")
                        result["terminals"] = [{**row, **delta}]
                    return result, error

                safe, info, _ = self.execute(json_func=query)
                self.assertEqual(safe, expected, info)

    def test_retry_rejects_replaced_process_or_inconsistent_list(self):
        for change in ("pid", "tabId", "ptyId", "inventory"):
            with self.subTest(change=change):
                self.target_agent.pop("programStatus", None)
                self.target_agent["orcaSessionId"] = "original"
                self.inventory_agent["orcaSessionId"] = "inventory"
                self.target_terminal["ptyId"] = "original"
                queries = []
                command = self.fake_command

                def swapped_pid(argv):
                    rc, out, err = command(argv)
                    if change == "pid" and len(queries) == 2 and argv[0] in ("ps", "lsof"):
                        out = out.replace("123 codex", "456 codex").replace("p123\n", "p456\n")
                    return rc, out, err

                def query(orca, args):
                    result, error = self.fake_json(orca, args)
                    if args[:2] == ["terminal", "list"] and queries and change in ("tabId", "ptyId"):
                        result["terminals"] = [{**self.target_terminal, change: "different"}]
                    if args[:2] == ["worktree", "ps"]:
                        queries.append(args)
                        if len(queries) == 2:
                            self.target_agent["programStatus"] = {"state": "done"}
                            if change == "inventory":
                                self.inventory_agent["orcaSessionId"] = "new"
                    return result, error

                with mock.patch.object(self, "fake_command", side_effect=swapped_pid):
                    safe, info, evaluate = self.execute(json_func=query)
                self.assertFalse(safe, info)
                evaluate.assert_not_called()

    def test_later_instruction_shaped_message_is_still_a_followup(self):
        self.append_event_user_message(
            f"# AGENTS.md instructions for {self.worktree}\n\n<INSTRUCTIONS>\nx\n</INSTRUCTIONS>")
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertIn("有新的 user prompt", str(info["problems"]))
        evaluate.assert_not_called()

    def test_agents_envelope_is_not_original_user_message(self):
        lines = self.transcript.read_text().splitlines()
        envelope = {"type": "response_item", "payload": {
            "type": "message", "role": "user",
            "content": [{"type": "input_text", "text": (
                f"# AGENTS.md instructions for {self.worktree}\n\n<INSTRUCTIONS>\n"
                "injected instructions\n</INSTRUCTIONS>\n") }],
        }}
        self.transcript.write_text("\n".join([lines[0], json.dumps(envelope), *lines[1:]]) + "\n")

        safe, info, evaluate = self.execute()
        self.assertTrue(safe, info)
        evaluate.assert_called_once()

    def test_user_authored_agents_heading_is_not_skipped(self):
        original_brief = self.brief.with_name("original-prefix-collision.md")
        original_brief.write_text(
            "---\nissue: original\nbase_ref: origin/main\n"
            "report_to: main-ag-1226-1\n---\n# original\n"
        )
        items = self.transcript.read_text().splitlines()
        assistant = items.pop()
        original = json.loads(items[1])
        original["payload"]["content"][0]["text"] = (
            "# AGENTS.md instructions for a normal user-authored example\n\n"
            f"請讀 {original_brief} 並照做"
        )
        items[1] = json.dumps(original)
        items.append(json.dumps({"type": "response_item", "payload": {
            "type": "message", "role": "user",
            "content": [{"type": "input_text", "text": str(self.brief)}],
        }}))
        items.append(assistant)
        self.transcript.write_text("\n".join(items) + "\n")

        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("沒有唯一且位於 repo .worktrees/briefs/" in problem
                            for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_user_authored_envelope_with_trailing_prompt_is_not_skipped(self):
        original_brief = self.brief.with_name("original-exact-envelope-collision.md")
        original_brief.write_text(
            "---\nissue: original\nbase_ref: origin/main\n"
            "report_to: main-ag-1226-1\n---\n# original\n"
        )
        items = self.transcript.read_text().splitlines()
        assistant = items.pop()
        original = json.loads(items[1])
        original["payload"]["content"][0]["text"] = (
            f"# AGENTS.md instructions for {self.worktree}\n\n<INSTRUCTIONS>\n"
            "user-authored content\n</INSTRUCTIONS>\n"
            f"請讀 {original_brief} 並照做"
        )
        items[1] = json.dumps(original)
        items.append(json.dumps({"type": "response_item", "payload": {
            "type": "message", "role": "user",
            "content": [{"type": "input_text", "text": str(self.brief)}],
        }}))
        items.append(assistant)
        self.transcript.write_text("\n".join(items) + "\n")

        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("沒有唯一且位於 repo .worktrees/briefs/" in problem
                            for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_explicit_agent_wait_and_original_transcript_brief_allow_exit(self):
        self.target_agent["prompt"] = "後續記憶整理任務"
        items = self.transcript.read_text().splitlines()
        event = {"type": "event_msg", "payload": {
            "type": "item_completed",
            "item": {"type": "UserMessage", "content": [{"type": "text", "text": str(self.brief)}]},
        }}
        items.insert(2, json.dumps(event))
        self.transcript.write_text("\n".join(items) + "\n")
        ps_calls = []

        def explicit_wait(_orca, args):
            if args[:2] == ["worktree", "ps"]:
                ps_calls.append(args)
                agent = dict(self.target_agent)
                if "--agent-wait" not in args:
                    agent.pop("agentWait", None)
                return {"worktrees": [
                    {"path": str(self.repo), "agents": [self.inventory_agent]},
                    {"path": str(self.worktree), "agents": [agent]},
                ]}, None
            return self.fake_json(_orca, args)

        safe, info, evaluate = self.execute(json_func=explicit_wait)
        self.assertTrue(safe, info)
        self.assertEqual(len(ps_calls), 1)
        self.assertIn("--agent-wait", ps_calls[0])
        evaluate.assert_called_once()

    def test_missing_agent_wait_from_explicit_query_blocks(self):
        ps_calls = []

        def missing_wait(_orca, args):
            if args[:2] == ["worktree", "ps"]:
                ps_calls.append(args)
                agent = dict(self.target_agent)
                agent.pop("agentWait", None)
                return {"worktrees": [
                    {"path": str(self.repo), "agents": [self.inventory_agent]},
                    {"path": str(self.worktree), "agents": [agent]},
                ]}, None
            return self.fake_json(_orca, args)

        safe, info, evaluate = self.execute(json_func=missing_wait)
        self.assertFalse(safe)
        self.assertIn("--agent-wait", ps_calls[0])
        self.assertTrue(any("缺少 agentWait" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_nonempty_agent_wait_from_explicit_query_blocks_even_with_old_brief(self):
        def pending_wait(_orca, args):
            if args[:2] == ["worktree", "ps"]:
                agent = dict(self.target_agent)
                agent["agentWait"] = {"state": "waiting"}
                return {"worktrees": [
                    {"path": str(self.repo), "agents": [self.inventory_agent]},
                    {"path": str(self.worktree), "agents": [agent]},
                ]}, None
            return self.fake_json(_orca, args)

        safe, info, evaluate = self.execute(json_func=pending_wait)
        self.assertFalse(safe)
        self.assertTrue(any("有待答或等待中的 agentWait" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_reused_session_with_brief_only_in_followup_blocks(self):
        items = self.transcript.read_text().splitlines()
        assistant = items.pop()
        initial = json.loads(items[1])
        initial["payload"]["content"][0]["text"] = "新工作沒有原始 brief"
        items[1] = json.dumps(initial)
        items.append(json.dumps({"type": "response_item", "payload": {
            "type": "message", "role": "user",
            "content": [{"type": "input_text", "text": str(self.brief)}],
        }}))
        items.append(assistant)
        self.transcript.write_text("\n".join(items) + "\n")

        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("原始派工 prompt" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_reused_session_with_unbound_followup_blocks(self):
        items = self.transcript.read_text().splitlines()
        assistant = items.pop()
        followup = {"type": "response_item", "payload": {
            "type": "message", "role": "user", "status": "completed",
            "content": [{"type": "input_text", "text": "請處理另一個沒有 brief 的新任務"}],
        }}
        self.target_agent["prompt"] = "請處理另一個沒有 brief 的新任務"
        items.extend([json.dumps(followup), assistant])
        self.transcript.write_text("\n".join(items) + "\n")

        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("有新的 user prompt" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_identical_followup_after_assistant_is_not_schema_duplicate(self):
        items = self.transcript.read_text().splitlines()
        assistant = json.loads(items.pop())
        dispatch = str(self.brief)
        followup = {"type": "response_item", "payload": {
            "type": "message", "role": "user", "content": [{"type": "input_text", "text": dispatch}],
        }}
        items.extend([json.dumps(assistant), json.dumps(followup), json.dumps(assistant)])
        self.transcript.write_text("\n".join(items) + "\n")

        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("有新的 user prompt" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_current_prompt_brief_must_match_original_dispatch_brief(self):
        wrong_brief = self.brief.with_name("wrong.md")
        wrong_brief.write_text("---\nissue: wrong\nbase_ref: origin/main\nreport_to: main-ag-1226-1\n---\n# wrong\n")
        items = self.transcript.read_text().splitlines()
        assistant = items.pop()
        initial = json.loads(items[1])
        initial["payload"]["content"][0]["text"] = str(wrong_brief)
        items[1] = json.dumps(initial)
        items.append(json.dumps({"type": "response_item", "payload": {
            "type": "message", "role": "user",
            "content": [{"type": "input_text", "text": str(self.brief)}],
        }}))
        items.append(assistant)
        self.transcript.write_text("\n".join(items) + "\n")

        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("與原始派工 brief 不一致" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_mixed_schema_uses_earliest_user_message(self):
        original_brief = self.brief.with_name("original.md")
        original_brief.write_text(
            "---\nissue: original\nbase_ref: origin/main\n"
            "report_to: main-ag-1226-1\n---\n# original\n"
        )
        lines = self.transcript.read_text().splitlines()
        initial_user = json.loads(lines[1])
        initial_user["payload"]["content"][0]["text"] = str(original_brief)
        followup_user = {
            "type": "response_item",
            "payload": {"type": "message", "role": "user",
                        "content": [{"type": "input_text", "text": str(self.brief)}]},
        }
        followup_event = {"type": "event_msg", "payload": {
            "type": "item_completed",
            "item": {"type": "UserMessage", "content": [{"type": "text", "text": str(self.brief)}]},
        }}
        assistant = json.loads(lines[-1])
        self.transcript.write_text("\n".join([
            lines[0], json.dumps(initial_user), lines[-1],
            json.dumps(followup_user), json.dumps(followup_event), json.dumps(assistant),
        ]) + "\n")

        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("與原始派工 brief 不一致" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_prompt_with_noncanonical_brief_path_blocks(self):
        for prompt in (str(self.root / "new-dispatch.md"), "new-dispatch.md",
                       str(self.root / "new-dispatch.MD"), "new-dispatch.MD"):
            with self.subTest(prompt=prompt):
                self.target_agent["prompt"] = prompt
                safe, info, evaluate = self.execute()
                self.assertFalse(safe)
                self.assertTrue(any("唯一且位於 repo .worktrees/briefs/" in problem
                                    for problem in info["problems"]), info)
                evaluate.assert_not_called()

    def test_uppercase_canonical_brief_leaf_blocks(self):
        uppercase_brief = self.brief.with_suffix(".MD")
        uppercase_brief.write_text(self.brief.read_text())
        self.target_agent["prompt"] = str(uppercase_brief)

        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("必須使用小寫 .md" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_nonleaf_markdown_suffix_blocks(self):
        for suffix in (".bak", "/child"):
            with self.subTest(suffix=suffix):
                fake_reference = f"{self.brief}{suffix}"
                self.target_agent["prompt"] = f"請讀 {fake_reference} 並照做"
                lines = self.transcript.read_text().splitlines()
                original = json.loads(lines[1])
                original["payload"]["content"][0]["text"] = f"請讀 {fake_reference} 並照做"
                lines[1] = json.dumps(original)
                self.transcript.write_text("\n".join(lines) + "\n")

                safe, info, evaluate = self.execute()
                self.assertFalse(safe)
                self.assertTrue(any("唯一且位於 repo .worktrees/briefs/" in problem
                                    for problem in info["problems"]), info)
                evaluate.assert_not_called()

    def test_replaced_process_session_lock_blocks(self):
        self.process_lock_id = "replacement-session"
        (self.thread_locks / f"{self.process_lock_id}.lock").touch()
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("target session lock" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_symlinked_brief_directory_blocks(self):
        outside = self.root / "outside-briefs"
        outside.mkdir()
        (outside / self.brief.name).write_text(self.brief.read_text())
        self.brief.unlink()
        self.brief.parent.rmdir()
        self.brief.parent.symlink_to(outside, target_is_directory=True)

        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any(".worktrees/briefs 是 symlink" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_other_live_terminal_blocks_before_clean_checker(self):
        extra = {"handle": "term-other", "connected": True, "writable": True, "ptyId": "pty-other"}

        def listed(_orca, args):
            if args[:2] == ["terminal", "list"]:
                return {"terminals": [self.target_terminal, extra]}, None
            return self.fake_json(_orca, args)

        safe, info, evaluate = self.execute(json_func=listed)
        self.assertFalse(safe)
        self.assertTrue(any("其他 live terminal" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_working_agent_and_pending_tool_are_fail_closed(self):
        self.target_agent["state"] = "working"
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("仍在工作" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

        self.target_agent["state"] = "done"
        self.write_transcript(pending=True)
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("未完成 tool call" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_report_relation_and_physical_checkout_are_required(self):
        self.inventory_agent["conversationName"] = "main-other-1226-1"
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("report_to" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

        self.inventory_agent["conversationName"] = "main-ag-1226-1"
        self.target_terminal["worktreePath"] = str(self.repo)
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("physical worktree" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_inventory_terminal_and_agent_must_belong_to_repo(self):
        self.inventory_terminal["worktreePath"] = str(self.root / "unrelated-inventory")
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("inventory worktreePath" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

        self.inventory_terminal["worktreePath"] = str(self.repo)

        def unrelated_agent(_orca, args):
            if args[:2] == ["worktree", "ps"]:
                return {"worktrees": [
                    {"path": str(self.root / "unrelated-inventory"), "agents": [self.inventory_agent]},
                    {"path": str(self.worktree), "agents": [self.target_agent]},
                ]}, None
            return self.fake_json(_orca, args)

        safe, info, evaluate = self.execute(json_func=unrelated_agent)
        self.assertFalse(safe)
        self.assertTrue(any("inventory repo worktree" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_session_id_must_match_canonical_rollout_filename(self):
        safe, info, evaluate = self.execute(target_session_id="session-decoy")
        self.assertFalse(safe)
        self.assertTrue(any("找不到匹配" in problem or "canonical" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_target_handle_must_have_unique_global_agent_owner(self):
        duplicate = dict(self.target_agent)

        def duplicated_agent(_orca, args):
            if args[:2] == ["worktree", "ps"]:
                return {"worktrees": [
                    {"path": str(self.repo), "agents": [self.inventory_agent]},
                    {"path": str(self.worktree), "agents": [self.target_agent]},
                    {"path": str(self.root / "unrelated"), "agents": [duplicate]},
                ]}, None
            return self.fake_json(_orca, args)

        safe, info, evaluate = self.execute(json_func=duplicated_agent)
        self.assertFalse(safe)
        self.assertTrue(any("target handle 不唯一" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_report_to_must_have_unique_global_inventory_owner(self):
        duplicate = {
            "address": "term-other-inventory",
            "agentType": "codex",
            "conversationName": "main-ag-1226-1",
            "state": "done",
            "programStatus": {"state": "done"},
            "agentWait": None,
        }

        def duplicated_report_to(_orca, args):
            if args[:2] == ["worktree", "ps"]:
                return {"worktrees": [
                    {"path": str(self.repo), "agents": [self.inventory_agent, duplicate]},
                    {"path": str(self.worktree), "agents": [self.target_agent]},
                ]}, None
            return self.fake_json(_orca, args)

        safe, info, evaluate = self.execute(json_func=duplicated_report_to)
        self.assertFalse(safe)
        self.assertTrue(any("report_to" in problem and "不唯一" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_current_target_cannot_authorize_itself(self):
        safe, info, evaluate = self.execute(env_overrides={"ORCA_TERMINAL_HANDLE": self.target})
        self.assertFalse(safe)
        self.assertTrue(any("就是 target terminal" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_current_session_must_match_inventory(self):
        safe, info, evaluate = self.execute(env_overrides={"ORCA_TERMINAL_HANDLE": "term-unrelated"})
        self.assertFalse(safe)
        self.assertTrue(any("inventory terminal 不一致" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_function_call_shapes_are_fail_closed_until_output(self):
        self.write_transcript(pending=True, tool_kind="function_call")
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("未完成 tool call" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

        self.write_transcript(pending=True, tool_kind="function_call", with_output=True)
        safe, info, evaluate = self.execute()
        self.assertTrue(safe, info)
        evaluate.assert_called_once()

    def test_target_session_id_binds_transcript_instead_of_latest_mtime(self):
        self.write_transcript(pending=True)
        decoy = self.transcript.with_name("rollout-decoy.jsonl")
        decoy.write_text("\n".join([
            json.dumps({"type": "session_meta", "payload": {
                "session_id": "decoy-session", "id": "decoy-session",
                "timestamp": "2026-12-26T14:30:53.310Z", "cwd": str(self.worktree)}}),
            json.dumps({"type": "response_item", "payload": {
                "type": "message", "role": "user", "content": [{"type": "input_text", "text": str(self.brief)}]}}),
            json.dumps({"type": "response_item", "payload": {
                "type": "message", "role": "assistant", "status": "completed"}}),
        ]) + "\n")
        os.utime(self.transcript, (100, 100))
        os.utime(decoy, (200, 200))
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("未完成 tool call" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_same_target_session_id_with_different_cwd_blocks(self):
        decoy = self.transcript.with_name("rollout-different-cwd.jsonl")
        decoy.write_text("\n".join([
            json.dumps({"type": "session_meta", "payload": {
                "session_id": "session-fixture", "timestamp": "2026-12-26T22:30:53+08:00",
                "cwd": str(self.root / "other-cwd")}}),
            json.dumps({"type": "response_item", "payload": {
                "type": "message", "role": "assistant", "status": "completed"}}),
        ]) + "\n")
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("different" in problem or "不同" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_duplicate_session_meta_for_target_blocks(self):
        items = self.transcript.read_text().splitlines()
        duplicate = json.loads(items[0])
        duplicate["payload"]["timestamp"] = "2026-12-26T22:31:10+08:00"
        self.transcript.write_text("\n".join([items[0], json.dumps(duplicate), *items[1:]]) + "\n")
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("唯一 session_meta" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_empty_custom_input_blocks(self):
        self.write_transcript(pending=True, with_output=True)
        items = self.transcript.read_text().splitlines()
        call = json.loads(items[2])
        call["payload"]["input"] = "  "
        self.transcript.write_text("\n".join([items[0], items[1], json.dumps(call), items[3], items[4]]) + "\n")
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("非空字串 input" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_orca_session_id_cannot_be_target_session_id(self):
        self.target_agent["orcaSessionId"] = "session-fixture"
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("orcaSessionId" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_missing_target_session_id_fails_closed(self):
        safe, info, evaluate = self.execute(target_session_id=None)
        self.assertFalse(safe)
        self.assertTrue(any("session_id" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_malformed_tool_payloads_fail_closed(self):
        self.write_transcript(pending=True)
        items = self.transcript.read_text().splitlines()
        call = json.loads(items[2])
        call["payload"].pop("name")
        self.transcript.write_text("\n".join([items[0], items[1], json.dumps(call), items[3]]) + "\n")
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("name" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

        self.write_transcript(pending=True, tool_kind="function_call")
        items = self.transcript.read_text().splitlines()
        call = json.loads(items[2])
        call["payload"]["arguments"] = "not-json"
        self.transcript.write_text("\n".join([items[0], items[1], json.dumps(call), items[3]]) + "\n")
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("不是 JSON" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

        self.write_transcript(pending=True, tool_kind="function_call", with_output=True)
        items = self.transcript.read_text().splitlines()
        output = json.loads(items[3])
        output["payload"].pop("output")
        self.transcript.write_text("\n".join([items[0], items[1], items[2], json.dumps(output), items[4]]) + "\n")
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("output" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_unreadable_orca_data_fails_closed(self):
        safe, info, evaluate = self.execute(json_func=lambda _orca, _args: (None, None))
        self.assertFalse(safe)
        self.assertTrue(any("沒有 terminal object" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_malformed_transcript_fails_closed(self):
        self.transcript.write_text(self.transcript.read_text() + "not-json\n")
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("無法解析的 JSONL" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_non_object_transcript_item_fails_closed(self):
        self.transcript.write_text(self.transcript.read_text() + "[]\n")
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("非 object" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_unknown_top_level_transcript_item_fails_closed(self):
        items = self.transcript.read_text().splitlines()
        assistant = items.pop()
        items.append(json.dumps({"type": "future_runtime_item", "payload": {"status": "in_progress"}}))
        items.append(assistant)
        self.transcript.write_text("\n".join(items) + "\n")
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("未知的頂層 item type" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_unknown_response_item_kind_fails_closed(self):
        items = self.transcript.read_text().splitlines()
        assistant = items.pop()
        items.append(json.dumps({
            "type": "response_item",
            "payload": {"type": "future_tool_call", "call_id": "future", "status": "in_progress"},
        }))
        items.append(assistant)
        self.transcript.write_text("\n".join(items) + "\n")
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("未知的 response_item payload type" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_inventory_terminal_identity_is_required(self):
        self.inventory_terminal["connected"] = False
        safe, info, evaluate = self.execute()
        self.assertFalse(safe)
        self.assertTrue(any("inventory" in problem and "connected" in problem for problem in info["problems"]), info)
        evaluate.assert_not_called()

    def test_existing_clean_checker_blocks_detached_app_server(self):
        safe, info, evaluate = self.execute(
            evaluate_result=(["Codex app-server managed-daemon 仍在 target worktree"], {})
        )
        self.assertFalse(safe)
        self.assertTrue(any("app-server" in problem for problem in info["problems"]), info)
        evaluate.assert_called_once()


if __name__ == "__main__":
    unittest.main()
