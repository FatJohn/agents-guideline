"""Tests for the `human` sub-command of the usage-review skill (extract.py --human-text -> report.py human).

The fixture is a set of invented session jsonl files (fictional slugs, ids, dates in 2031) whose message classes are
known by construction; the tests run the real extract and report on them.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("usage_review_extract_tests_h", REPO_ROOT / "tests" / "test_usage_review_extract.py")
assert _spec and _spec.loader
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)
report = H._load("usage_review_report_h", "report.py")

SLUG = "-home-user-proj-alpha"
BRIEF = "# Brief：做一件事\n" + "細節。" * 200          # first message, > 400 chars
LONG_NOT_GATE = "我看了一下這段 merge 的邏輯，" + "還有幾個地方想確認。" * 45  # > 400 chars, not the first message
CC = "python3 /repo/scripts/worktree-clean-check.py --repo /repo --worktree /repo/wt"


def asst(t, mid, body):
    return H.assistant(t, mid, f"r-{mid}", H.usage(inp=1, out=1), body, sid="sess-h1")


def u(t, content, sid="sess-h1", **kw):
    return H.user(t, content, sid=sid, entrypoint=kw.pop("entrypoint", "cli"), **kw)


def bash(t, mid, tid, cmd):
    return asst(t, mid, [H.tool_use(tid, "Bash", command=cmd)])


def result(t, tid, out):
    return u(t, [H.tool_result(tid, out)])


def main_session():
    T = H.ts
    return [
        u(T("01:00:00"), BRIEF),                                            # brief
        asst(T("01:05:00"), "m1", [H.text("PR 綠了，要 merge 嗎？")]),
        H.assistant(T("01:14:00"), "syn1", "r-syn1", H.usage(), [H.text("No response requested.")], model="<synthetic>", sid="sess-h1"),
        u(T("01:15:00"), "merge"),                                          # merge, waited 10 min
        asst(T("01:20:00"), "m2", [H.text("還有一個 PR")]),
        u(T("01:50:00"), "CI 綠就 merge"),                                  # merge_conditional, waited 30 min
        u(T("02:00:00"), "#12 做完"),                                        # done
        u(T("02:01:00"), "關"),                                             # cleanup
        u(T("02:02:00"), "清掉"),                                           # cleanup
        u(T("02:03:00"), "1 ok\n2 改成用 B 方案\n3 這個要等誰？"),          # other; decision items accept / modified / question
        u(T("02:04:00"), LONG_NOT_GATE),                                    # other (long, mentions merge)
        u(T("02:05:00"), "先不要 merge"),                                   # other (negated)
        u(T("02:06:00"), "<bash-input>ls</bash-input>"),                    # harness
        u(T("02:07:00"), "盤點 session：請把 result.md 的 Status 改成 merged"),  # relay, mentions result.md
        u(T("02:08:00"), "盤點 session：繼續"),                              # relay
        u(T("02:09:00"), "reply with ok 這句在中間，不是測試"),             # other (test phrases only count as the first message)
        bash(T("03:00:00"), "m3", "tc1", CC),
        result(T("03:00:05"), "tc1", "保留，不要直接清：\n- 工作區不乾淨：?? a.txt\n"
                                     "- worktree 內有還在跑的 process：11 node\n- worktree 內有還在跑的 process：12 node\nexit=1"),
        bash(T("03:01:00"), "m4", "tc2", CC + " --user-authorized --json"),
        result(T("03:01:05"), "tc2", '{"clean": true, "problems": [], "head": "abc"}'),
        bash(T("03:02:00"), "m5", "tc3", f"for w in a b; do {CC}; done"),
        result(T("03:02:05"), "tc3", "可以直接清：b@abc\n保留，不要直接清：\n- Pending authorization 不是「無」"),
        bash(T("03:03:00"), "m6", "tc4", "rg -n worktree-clean-check.py docs"),  # mentions the script, not a run
        result(T("03:03:05"), "tc4", "保留，不要直接清：\n- 不該被算進來"),
    ]


def build_root(tmp):
    root = Path(tmp) / "projects"
    H.write_jsonl(root / SLUG / "sess-h1.jsonl", main_session())
    H.write_jsonl(root / SLUG / "sess-h2.jsonl", [u(H.ts("04:00:00"), "merge", sid="sess-h2")])  # short first message: not a brief
    H.write_jsonl(root / SLUG / "sess-h3.jsonl", [u(H.ts("04:30:00"), "hello", sid="sess-h3", entrypoint="sdk-cli")])  # claude -p
    H.write_jsonl(root / SLUG / "sess-h4.jsonl", [u(H.ts("05:00:00"), "reply with the single word ok", sid="sess-h4")])  # test_prompt
    H.write_jsonl(root / SLUG / "sess-h5.jsonl", [u(H.ts("05:30:00"), "<bash-input>git status</bash-input>", sid="sess-h5"),
                                                  u(H.ts("05:31:00"), BRIEF, sid="sess-h5")])  # harness, then brief
    return str(root)


def tables(rep):
    return {t["id"]: t for t in json.loads(report.to_json(rep))["windows"][0]["tables"]}


class HumanTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            cls.data = H.run_extract(build_root(tmp), "--human-text")

    def rep(self, **kw):
        return report.make_report(self.data, "human", tz="UTC", **kw)

    def test_message_classes_match_the_fixture(self):
        total = next(r for r in tables(self.rep())["weekly"]["rows"] if r["week"] == "合計")
        self.assertEqual(
            {k: total[k] for k in ("human_msgs", "merge_approvals", "merge_conditional", "done", "cleanup", "gate_msgs",
                                   "briefs", "relays", "relays_result_md", "test_prompts", "harness_msgs")},
            {"human_msgs": 10, "merge_approvals": 3, "merge_conditional": 1, "done": 1, "cleanup": 2, "gate_msgs": 6,
             "briefs": 2, "relays": 2, "relays_result_md": 1, "test_prompts": 2, "harness_msgs": 2})
        self.assertAlmostEqual(total["human_per_merge"], 10 / 3, places=5)
        self.assertAlmostEqual(total["gate_share"], 6 / 10, places=5)

    def test_relays_mentioning_either_delivery_file_count_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "projects"
            H.write_jsonl(root / SLUG / "sess-r1.jsonl", [
                u(H.ts("06:00:00"), "盤點 session：請把 result.json 的 status 改成 done", sid="sess-r1"),
                u(H.ts("06:01:00"), "盤點 session：result.md 和 result.json 都在，刪掉 result.md", sid="sess-r1"),
                u(H.ts("06:02:00"), "盤點 session：繼續", sid="sess-r1")])
            data = H.run_extract(str(root), "--human-text")
        total = next(r for r in tables(report.make_report(data, "human", tz="UTC"))["weekly"]["rows"] if r["week"] == "合計")
        self.assertEqual((total["relays"], total["relays_result_md"]), (3, 2))

    def test_relays_mentioning_only_side_result_files_do_not_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "projects"
            H.write_jsonl(root / SLUG / "sess-r2.jsonl", [
                u(H.ts("06:00:00"), "盤點 session：旁支已寫好 research-result.md，請讀", sid="sess-r2"),
                u(H.ts("06:01:00"), "盤點 session：看 foo-result.md 和 research_result.json", sid="sess-r2"),
                u(H.ts("06:02:00"), "盤點 session：看 .worktrees/result.json", sid="sess-r2"),
                u(H.ts("06:03:00"), "盤點 session：把 `result.md` 改掉", sid="sess-r2")])
            data = H.run_extract(str(root), "--human-text")
        total = next(r for r in tables(report.make_report(data, "human", tz="UTC"))["weekly"]["rows"] if r["week"] == "合計")
        self.assertEqual((total["relays"], total["relays_result_md"]), (4, 2))

    def test_questions_negations_and_look_alikes_are_not_gates(self):
        s = {"slug": SLUG}
        cases = {"不錯，merge": "merge", "沒問題 merge": "merge", "不 merge": "other", "還沒 merge": "other",
                 "merge 了嗎？": "other", "有 merge conflict": "other", "做完了嗎": "done", "關於這個呢？": "other", "關於這段": "other",
                 "先不要清掉": "other", "不用關": "other", "關": "cleanup"}
        self.assertEqual({t: report.human_class({"text": t, "chars": len(t)}, s) for t in cases}, cases)

    def test_decision_item_boundaries(self):
        cases = {"改成 B 方案": "modified", "要改嗎？": "question", "?": "question", "好，開一下": "accept", "改": "accept",
                 "可以但改名": "accept"}
        self.assertEqual({i: report.decision_class(i) for i in cases}, cases)
        self.assertEqual(report.decision_items("10:30 跑了\n11:00 又跑", 20), [])
        self.assertEqual(report.decision_items("1. ok\n2.\n3. 改成 B", 16), ["ok", "改成 B"])

    def test_numbered_decision_items(self):
        row = tables(self.rep())["decisions"]["rows"][0]
        self.assertEqual({k: row[k] for k in ("replies", "all_accept_replies", "items", "accept", "modified", "question")},
                         {"replies": 1, "all_accept_replies": 0, "items": 3, "accept": 1, "modified": 1, "question": 1})

    def test_merge_wait_uses_the_previous_assistant_record(self):
        row = tables(self.rep())["merge_wait"]["rows"][0]
        self.assertEqual(row["approvals_with_prev"], 2)  # the first-message merge in sess-h2 has no reply before it
        self.assertAlmostEqual(row["median_min"], 20.0)
        self.assertAlmostEqual(row["p90_min"], 28.0)

    def test_clean_check_modes_and_block_reasons(self):
        t = tables(self.rep())
        modes = {r["mode"]: r for r in t["clean_check"]["rows"]}
        self.assertEqual({m: (r["calls"], r["verdicts"], r["pass"], r["block"], r["unparsed_calls"]) for m, r in modes.items()},
                         {"auto": (2, 3, 1, 2, 0), "user-authorized": (1, 1, 1, 0, 0)})
        self.assertEqual([(r["mode"], r["reason"], r["count"]) for r in t["clean_check_reasons"]["rows"]],
                         [("auto", "Pending authorization 不是「無」", 1), ("auto", "worktree 內有還在跑的 process", 1),
                          ("auto", "工作區不乾淨", 1)])

    def test_every_class_has_samples(self):
        rows = tables(self.rep(samples=1))["samples"]["rows"]
        got = {r["class"] for r in rows}
        want = set(report.HUMAN_CLASSES) | {f"decision:{c}" for c in report.DECISION_CLASSES}
        self.assertEqual(got, want)
        by = {r["class"]: r["text"] for r in rows}
        self.assertEqual(by["merge_conditional"], "CI 綠就 merge")
        self.assertEqual(by["decision:question"], "這個要等誰？")

    def test_same_data_gives_identical_output_and_says_heuristic(self):
        a, b = self.rep(samples=2), self.rep(samples=2)
        self.assertEqual(report.render_md(a), report.render_md(b))
        self.assertEqual(report.to_json(a), report.to_json(b))
        self.assertIn("啟發式", report.render_md(a))

    def test_without_human_text_the_report_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = H.run_extract(build_root(tmp))
        self.assertNotIn("text", data["sessions"]["sess-h1"]["humans"][0])
        rep = report.make_report(data, "human", tz="UTC")
        self.assertIn("--human-text", report.render_md(rep))

    def test_review_comments(self):
        api = "https://api.github.com/repos/acme/widgets/pulls/"
        prs = [{"url": "https://github.com/acme/widgets/pull/1"}, {"repository": {"nameWithOwner": "acme/widgets"}, "number": 2}]
        comments = [
            {"pull_request_url": api + "1", "user": {"login": "bot"}, "in_reply_to_id": None, "body": "nit"},
            {"pull_request_url": api + "1", "user": {"login": "dev"}, "in_reply_to_id": 1, "body": "已修，見 abc"},
            {"pull_request_url": api + "1", "user": {"login": "dev"}, "in_reply_to_id": 1, "body": "不改，刻意的"},
            {"pull_request_url": api + "2", "user": {"login": "dev"}, "in_reply_to_id": None, "body": "self note"},
            {"pull_request_url": api + "3", "user": {"login": "bot"}, "in_reply_to_id": None, "body": "not in list"},
        ]
        raw = json.dumps(comments[:2]) + "\n" + json.dumps(comments[2:])  # gh api --paginate prints one array per page
        row = tables(self.rep(prs=prs, review_comments=report.load_review_comments(raw), author=["dev"]))["review_comments"]["rows"][0]
        self.assertEqual(row, {"prs": 2, "prs_with_comments": 1, "prs_with_comments_share": 0.5, "external_comments": 1,
                               "author_replies": 2, "replies_fixed": 1, "replies_not_fixed": 1, "replies_other": 0})

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.json"
            path.write_text(json.dumps(self.data), encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(report.main(["human", "--data", str(path), "--tz", "UTC", "--samples", "1"]), 0)
            self.assertIn("### 抽樣原文", out.getvalue())
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                report.main(["human", "--data", str(path), "--review-comments", str(path)])  # no --author


if __name__ == "__main__":
    unittest.main()
