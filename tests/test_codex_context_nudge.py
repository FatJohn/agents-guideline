import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HOOK = Path(__file__).resolve().parents[1] / "global/codex/hooks/context-nudge.py"


class ContextNudge(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.path = self.home / "rollout.jsonl"
        self.meta = dict(thread_source="user", id="abc", session_id="abc")
        self.event = dict(hook_event_name="PostToolUse", transcript_path=str(self.path), session_id="abc")

    def record(self, used, window=258400):
        info = dict(last_token_usage=dict(total_tokens=used), model_context_window=window)
        with self.path.open("w") as f:
            for kind, payload in [("session_meta", self.meta),
                                  ("event_msg", dict(type="token_count", info=info))]:
                print(json.dumps(dict(type=kind, payload=payload)), file=f)

    def invoke(self, **updates):
        return subprocess.run([sys.executable, str(HOOK)], text=True, capture_output=True,
                              env=dict(os.environ, CODEX_HOME=str(self.home)),
                              input=json.dumps({**self.event, **updates}), check=True).stdout

    def test_cross_once(self):
        self.record(193799)
        self.assertFalse(self.invoke())
        self.record(193801)
        output = json.loads(self.invoke())["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "PostToolUse")
        for word in ("193801", "193800", "若還有未做的階段", "交接卡", "接手 session"):
            self.assertIn(word, output["additionalContext"])
        self.assertFalse(self.invoke())
        self.record(300000, 1000000)
        self.assertIn("300000", self.invoke())
        self.assertFalse(self.invoke())

    def test_subagent_or_other_session(self):
        self.record(250000)
        for extra in (dict(agent_id="sub"), dict(agent_type="reviewer"),
                      dict(agent_transcript_path="child"), dict(session_id="../abc"),
                      dict(hook_event_name="PreToolUse")):
            self.assertFalse(self.invoke(**extra))
        for change in (dict(id="child"), dict(thread_source="subagent"), dict(session_id="other")):
            self.meta = dict(thread_source="user", id="abc", session_id="abc")
            self.meta.update(change)
            self.record(250000)
            self.assertFalse(self.invoke())

    def test_fail_open(self):
        self.assertFalse(self.invoke())
        self.path.write_text("invalid")
        self.assertFalse(self.invoke())
        for used, window in [(None, 100), (10, 0), ("10", 10), (100, True)]:
            self.record(used, window)
            self.assertFalse(self.invoke())
        self.record(200000)
        with self.path.open("a") as f:
            f.write("x" * 100000 + "\n")
        self.assertIn("193800", self.invoke())
