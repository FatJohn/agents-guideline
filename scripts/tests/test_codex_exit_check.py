"""scripts/codex-exit-check.py 的隔離 fixture 測試。"""

import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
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
            return 0, "Sat Dec 26 22:30:53 2026\n", ""
        if command[:2] == ["lsof", "-a"]:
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
