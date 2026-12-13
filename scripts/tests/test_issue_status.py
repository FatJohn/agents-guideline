"""scripts/issue-status.py 的測試。執行：python3 -m unittest scripts/tests/test_issue_status.py

用 tempfile 建真的 git repo＋`git worktree add`；gh 以 patch `query_prs` 取代，orca 以 patch `orca_info` 取代。"""
import importlib.util
import io
import json
import os
import shlex
import shutil
import subprocess
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "issue-status.py"
spec = importlib.util.spec_from_file_location("issue_status", SCRIPT)
iss = importlib.util.module_from_spec(spec)
spec.loader.exec_module(iss)
REAL_ORCA_INFO = iss.orca_info
REAL_BUSY_REASONS = iss.busy_reasons
REAL_SLEEP = time.sleep


def watch_sleep(on_round):
    """patch iss.time.sleep 用：只把監看迴圈那一下（--watch 10）交給 on_round，其他秒數照真的睡。
    iss.time 就是全域 time module，subprocess 等 git 子行程結束時會走 time.sleep(≤0.05) 的輪詢（issue #151），
    整個換掉的話那一下會在一輪中途跑掉 steps 或丟出 Stop。"""
    def fake(seconds):
        if seconds != 10:
            return REAL_SLEEP(seconds)
        return on_round(seconds)
    return fake

GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
}


def git(path, *args):
    return subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True, text=True).stdout.strip()


def write_result(wt, status="working", cand=None, dirty="0", merged="—", pending="無", blocker="無", extra=""):
    """寫成與模板相同的版面：Worktree／Branch、Base／Candidate／Dirty 各自同一行。"""
    if cand is None:
        cand = git(wt, "rev-parse", "--short", "HEAD")
    d = Path(wt) / ".worktrees"
    d.mkdir(exist_ok=True)
    (d / "result.md").write_text(
        "Issue: https://github.com/acme/widgets/issues/1\n"
        f"Status: {status}\n"
        f"Worktree: {wt}    Branch: x\n"
        f"Base SHA: abc1234    Candidate SHA: {cand}    Dirty: {dirty}\n"
        "Files changed: a.txt\n"
        "Verification: 未驗收\n"
        "PR / CI: 無\n"
        "Cross-issue risk: 無\n"
        f"Pending authorization: {pending}\n"
        f"Blocker: {blocker}\n"
        f"Merged: {merged}\n" + extra,
        encoding="utf-8",
    )


def write_result_json(wt, status="working", cand=None, dirty="0", merged="—", pending="無", blocker="無", **more):
    """與 write_result 同一組事實寫成 result.json（issue #127）。"""
    if cand is None:
        cand = git(wt, "rev-parse", "--short", "HEAD")
    d = Path(wt) / ".worktrees"
    d.mkdir(exist_ok=True)
    doc = {"Issue": "https://github.com/acme/widgets/issues/1", "Status": status, "Worktree": str(wt), "Branch": "x",
           "Base SHA": "abc1234", "Candidate SHA": cand, "Dirty": dirty, "Files changed": "a.txt", "Keep ignored": "無",
           "Verification": "未驗收", "PR / CI": "無", "Cross-issue risk": "無", "Pending authorization": pending,
           "Blocker": blocker, "Merged": merged, "Open questions": "無", **more}
    (d / "result.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


def pr(number, state, head="f" * 40):
    return {"number": number, "state": state, "url": f"https://github.com/acme/widgets/pull/{number}",
            "mergedAt": "2026-10-17T00:00:00Z" if state == "MERGED" else None, "headRefOid": head}


class IssueStatusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(os.path.realpath(self.tmp.name))
        env = mock.patch.dict(os.environ, GIT_ENV)
        env.start()
        self.addCleanup(env.stop)
        orca = mock.patch.object(iss, "orca_info", return_value={})
        orca.start()
        self.addCleanup(orca.stop)
        state = mock.patch.object(iss, "STATE_FILE", self.root / "watch-state" / "announced.json")
        state.start()
        self.addCleanup(state.stop)
        held = mock.patch.object(iss, "HELD_FILE", self.root / "watch-state" / "held.json")
        held.start()
        self.addCleanup(held.stop)
        idle = mock.patch.object(iss, "busy_reasons", return_value=[])  # 預設閒置；閒置判定本身另有測試
        idle.start()
        self.addCleanup(idle.stop)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "remote", "add", "origin", "git@github.com:acme/widgets.git")
        (self.repo / "a.txt").write_text("a\n")
        git(self.repo, "add", "a.txt")
        git(self.repo, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "init")
        (self.repo / ".git" / "info" / "exclude").write_text(".worktrees/\n.orca/\n")

    def tearDown(self):
        self.tmp.cleanup()

    def add_wt(self, name, branch=None, outside=False):
        """預設建在 <repo>/.orca/workspaces/<name>（Orca 的位置）；outside=True 建在 repo 外。"""
        path = (self.root / "outside" / name) if outside else (self.repo / ".orca" / "workspaces" / name)
        git(self.repo, "worktree", "add", "-q", "-b", branch or f"feat/{name}", str(path))
        return path

    def commit(self, wt, fname="b.txt"):
        (Path(wt) / fname).write_text("b\n")
        git(wt, "add", fname)
        git(wt, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "more")

    def run_main(self, *args, gh=None):
        """跑 main；gh 是 query_prs 的替身（None＝不該被呼叫）。回 (rc, stdout, stderr)。"""
        out, err = io.StringIO(), io.StringIO()
        if gh is None:
            gh = mock.Mock(side_effect=AssertionError("query_prs 不該被呼叫"))
        elif not callable(gh):
            gh = mock.Mock(return_value=gh)
        with mock.patch.object(iss, "query_prs", gh), redirect_stdout(out), redirect_stderr(err):
            rc = iss.main(["--repo", str(self.repo), *args])
        return rc, out.getvalue(), err.getvalue()

    def rows(self, *args, gh=None):
        rc, out, _ = self.run_main("--json", *args, gh=gh)
        self.assertEqual(rc, 0)
        return {r["name"]: r for r in json.loads(out)}

    def _rel(self, name):
        return os.path.join(".orca", "workspaces", name)

    # --- 解析 ---
    def test_parse_result_tolerates_multi_field_lines_and_missing_fields(self):
        text = ("Issue: #7\nStatus: working\nWorktree: /w/x    Branch: feat/x\n"
                "Base SHA: abc1234    Candidate SHA: PR1 abc1234（已 merge）；PR2 進行中    Dirty: 2\n"
                "Blocker: 等 CI\n")
        f = iss.parse_result(text)
        self.assertEqual((f["Worktree"], f["Branch"]), ("/w/x", "feat/x"))
        self.assertEqual((f["Base SHA"], f["Candidate SHA"], f["Dirty"]),
                         ("abc1234", "PR1 abc1234（已 merge）；PR2 進行中", "2"))
        self.assertEqual(f["Blocker"], "等 CI")
        self.assertNotIn("Merged", f)
        self.assertNotIn("Pending authorization", f)

    def test_parse_result_baseline_and_free_region(self):
        """issue #124：凍結基線的兩欄讀值不變；Blocker 之後的 Open questions／Notes 起不解析。"""
        base = json.loads((Path(__file__).resolve().parent / "fixtures" / "result_fields_baseline.json").read_text(encoding="utf-8"))
        for fx in base["fixtures"]:
            with self.subTest(fx["name"]):
                f = iss.parse_result(fx["text"])
                self.assertEqual({"pending_authorization": f.get("Pending authorization"), "blocker": f.get("Blocker")},
                                 fx["issue_status"])
        text = ("Issue: 1\nStatus: done\nPending authorization: 無\nBlocker: 有\n"
                "Open questions: Q1 要不要改\nNotes: x\n  Merged: abc1234\nStatus: working\nPR / CI: y\n")
        f = iss.parse_result(text)
        self.assertEqual((f["Status"], f["Blocker"], f.get("Merged"), f.get("PR / CI")), ("done", "有", None, None))
        self.assertEqual(iss.parse_result("Notes: a\nIssue: 1\nBlocker: 無\n")["Issue"], "1")
        f = iss.parse_result("Blocker: 無\n\u200bNotes: x\nStatus: working\n")
        self.assertNotIn("Status", f)

    def test_parse_result_reads_fields_after_headings_but_first_occurrence_wins(self):
        # 實際的 result.md 會把 Blocker／Merged 寫在 `##` 備註段落之後；備註內的條列不蓋掉header 欄位
        text = ("Status: working\nPending authorization: 無\n\n## 備註\n- Status: merged（備註內的條列）\n"
                "- 另一行 Merged: 這不是欄位\nBlocker: 等答覆\nMerged: —\nStatus: merged\n")
        f = iss.parse_result(text)
        self.assertEqual(f["Status"], "working")
        self.assertEqual((f["Blocker"], f["Merged"]), ("等答覆", "—"))


    # --- result.json（issue #127）---
    def test_json_and_md_with_same_facts_give_same_row(self):
        """同一組事實寫成 result.md 與 result.json：狀態、原因、兩個旗標、是否報交付都相同。"""
        wt = self.add_wt("a")
        head = git(wt, "rev-parse", "HEAD")
        cases = [
            ({"status": "working"}, []),
            ({"status": "working", "cand": "1234567"}, []),
            ({"status": "working", "dirty": "3"}, []),
            ({"status": "working", "cand": "PR1 abc1234（已 merge）"}, []),
            ({"status": "blocked", "blocker": "有"}, []),
            ({"status": "ready for authorization", "pending": "有"}, [pr(8, "OPEN", head)]),
            ({"status": "ready for authorization"}, []),
            ({"status": "done"}, [pr(8, "OPEN", head)]),
            ({"status": "done"}, [pr(7, "MERGED", head)]),
            ({"status": "done"}, []),
            ({"status": "merged", "merged": "5f69d0a"}, [pr(7, "MERGED", head)]),
            ({"status": "working"}, [pr(7, "MERGED", head)]),
            ({"status": "unknown"}, []),
            ({"status": "finished"}, []),
        ]
        keys = ("status", "reason", "reported_status", "pending_authorization", "blocker", "issue", "pr_text")
        for kw, prs in cases:
            with self.subTest(kw=kw, prs=prs):
                d = Path(wt) / ".worktrees"
                shutil.rmtree(d, ignore_errors=True)
                write_result(wt, **kw)
                md = self.rows(gh=prs)[self._rel("a")]
                (d / "result.md").unlink()
                write_result_json(wt, **kw)
                js = self.rows(gh=prs)[self._rel("a")]
                self.assertEqual({k: md[k] for k in keys},
                                 {k: (js[k] or "").replace("result.json", "result.md") or None if k == "reason" else js[k] for k in keys})
                self.assertEqual(iss.delivered(md), iss.delivered(js))

    def test_json_status_exact_md_status_case_insensitive(self):
        """result.json 的 Status 逐字比對（與清理檢查相同）；result.md 照舊不分大小寫。"""
        wt = self.add_wt("a")
        write_result_json(wt, status="Done")
        r = self.rows(gh=[])[self._rel("a")]
        self.assertEqual(r["status"], "unknown")
        self.assertIn("Status 值不合法", r["reason"])
        self.assertFalse(iss.delivered(r))
        (Path(wt) / ".worktrees" / "result.json").unlink()
        write_result(wt, status="Done")
        self.assertEqual(self.rows(gh=[])[self._rel("a")]["status"], "done")

    def test_json_multiline_and_surrogate_values_keep_one_line(self):
        wt = self.add_wt("a")
        write_result_json(wt, blocker="有\nline2\nline3", Notes="a\nb")
        rc, out, _ = self.run_main(gh=[])
        self.assertEqual(rc, 0)
        self.assertEqual(len([ln for ln in out.splitlines() if self._rel("a") in ln]), 1, out)
        self.assertNotIn("line2\n", out)
        (Path(wt) / ".worktrees" / "result.json").write_text('{"Issue": "1", "Blocker": "\\ud800"}', encoding="utf-8")
        for args in ((), ("--json",)):
            with self.subTest(args):
                rc, out, _ = self.run_main(*args, gh=[])
                self.assertEqual(rc, 0)
                self.assertIn("無效的 Unicode", out)

    def test_json_both_files_or_bad_json_is_unknown(self):
        wt = self.add_wt("a")
        write_result(wt, status="done")
        write_result_json(wt, status="done")
        r = self.rows(gh=[])[self._rel("a")]
        self.assertEqual((r["status"], r["reason"]), ("unknown", "result.json 與 result.md 同時存在"))
        self.assertFalse(iss.delivered(r))
        (Path(wt) / ".worktrees" / "result.md").unlink()
        for bad, want in (('{"Status": "done", "Status": "done"}', "出現不只一次"), ('{"Status": "done"', "不是合法的 JSON"),
                          ('["done"]', "最外層要是一個物件")):
            with self.subTest(bad):
                (Path(wt) / ".worktrees" / "result.json").write_text(bad, encoding="utf-8")
                r = self.rows(gh=[])[self._rel("a")]
                self.assertEqual(r["status"], "unknown")
                self.assertIn("result.json 格式不對", r["reason"])
                self.assertIn(want, r["reason"])
                self.assertFalse(iss.delivered(r))

    def test_parse_slug_ssh_and_https(self):
        for url in ("git@github.com:acme/widgets.git", "https://github.com/acme/widgets",
                    "https://github.com/acme/widgets.git", "ssh://git@github.com/acme/widgets.git",
                    "https://tok@github.com/acme/widgets.git"):
            self.assertEqual(iss.parse_slug(url), "acme/widgets", url)
        self.assertIsNone(iss.parse_slug("not a url"))

    # --- 機械比對 ---
    def test_no_result_md_is_unknown(self):
        self.add_wt("a")
        r = self.rows(gh=[])[self._rel("a")]
        self.assertEqual(r["status"], "unknown")
        self.assertIn("無 result.json 或 result.md", r["reason"])
        self.assertIsNone(r["result_mtime"])

    def test_working_with_matching_sha_and_dirty_stays_working(self):
        wt = self.add_wt("a")
        write_result(wt)
        r = self.rows(gh=[])[self._rel("a")]
        self.assertEqual((r["status"], r["reason"]), ("working", None))
        self.assertEqual(r["dirty"], 0)
        self.assertEqual(r["head"], git(wt, "rev-parse", "HEAD"))
        self.assertIsNotNone(r["result_mtime"])

    def test_stale_candidate_sha_is_unknown(self):
        wt = self.add_wt("a")
        write_result(wt)
        self.commit(wt)
        r = self.rows(gh=[])[self._rel("a")]
        self.assertEqual(r["status"], "unknown")
        self.assertIn("Candidate SHA ≠ HEAD", r["reason"])
        self.assertEqual(r["reported_status"], "working")
        self.assertRegex(r["result_mtime"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d$")

    def test_uncommitted_candidate_skips_sha_comparison(self):
        wt = self.add_wt("a")
        self.commit(wt)
        (wt / "scratch.txt").write_text("x\n")
        write_result(wt, cand="uncommitted", dirty="1")
        r = self.rows(gh=[])[self._rel("a")]
        self.assertEqual((r["status"], r["reason"]), ("working", None))

    def test_candidate_sha_free_text_is_unknown(self):
        wt = self.add_wt("a")
        write_result(wt, cand="PR1 abc1234（已 merge）")
        r = self.rows(gh=[])[self._rel("a")]
        self.assertEqual(r["status"], "unknown")
        self.assertIn("Candidate SHA", r["reason"])

    def test_full_sha256_candidate_is_compared(self):
        """SHA-256 repo 的 HEAD 是 64 碼（issue #184）：完整與縮寫都比對；其他長度、非 hex 照舊判格式不明。"""
        self.repo = self.root / "repo256"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main", "--object-format=sha256")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "init")
        (self.repo / ".git" / "info" / "exclude").write_text(".worktrees/\n.orca/\n")
        wt = self.add_wt("a")
        head = git(wt, "rev-parse", "HEAD")
        self.assertEqual(len(head), 64)
        for cand, reason in ((head, None), (head.upper(), None), (head[:40], None), (head[:7], None),
                             ("0" * 64, "Candidate SHA ≠ HEAD"), (head[:41], "格式不明"), (head[:63], "格式不明"),
                             (head + "0", "格式不明"), (head * 2, "格式不明"), ("g" + head[1:], "格式不明")):
            with self.subTest(cand):
                write_result(wt, cand=cand)
                r = self.rows(gh=[])[self._rel("a")]
                self.assertEqual(r["status"], "working" if reason is None else "unknown", r["reason"])
                if reason:
                    self.assertIn(reason, r["reason"])

    def test_merged_field_accepts_full_sha256(self):
        wt = self.add_wt("a")
        for merged, ok in (("a" * 64, True), ("a" * 41, False), ("a" * 63, False), ("a" * 65, False), ("g" * 64, False)):
            with self.subTest(merged):
                write_result(wt, status="merged", merged=merged)
                r = self.rows(gh=[pr(5, "MERGED")])[self._rel("a")]
                self.assertEqual("Merged 欄不是 SHA" in (r["reason"] or ""), not ok, r["reason"])

    def test_dirty_mismatch_is_unknown(self):
        wt = self.add_wt("a")
        write_result(wt, dirty="0")
        (wt / "scratch.txt").write_text("x\n")
        r = self.rows(gh=[])[self._rel("a")]
        self.assertEqual(r["status"], "unknown")
        self.assertIn("Dirty 不符", r["reason"])
        self.assertEqual(r["dirty"], 1)

    def test_merged_without_merge_sha_is_unknown(self):
        wt = self.add_wt("a")
        write_result(wt, status="merged", merged="—")
        r = self.rows(gh=[pr(5, "MERGED")])[self._rel("a")]
        self.assertEqual(r["status"], "unknown")
        self.assertIn("Merged", r["reason"])

    def test_merged_with_pr_head_at_head_ignores_derived_fields(self):
        """Status=merged 且 MERGED PR 的 head 等於 HEAD：Merged、Candidate SHA、Dirty 寫錯或缺都不判 unknown。"""
        wt = self.add_wt("a")
        head = git(wt, "rev-parse", "HEAD")
        write_result(wt, status="merged", merged="—", cand="PR1（已 merge）", dirty="3")
        r = self.rows(gh=[pr(5, "MERGED", head=head)])[self._rel("a")]
        self.assertEqual((r["status"], r["reason"]), ("merged", None))

    def test_merged_with_pr_head_elsewhere_still_checks_derived_fields(self):
        wt = self.add_wt("a")
        head = git(wt, "rev-parse", "HEAD")
        write_result(wt, status="merged", merged="—")
        for prs in ([pr(5, "MERGED")], [pr(5, "MERGED", head=head), pr(6, "OPEN", head=head)]):
            with self.subTest(prs=[p["state"] for p in prs]):
                r = self.rows(gh=prs)[self._rel("a")]
                self.assertEqual(r["status"], "unknown")

    def test_merged_with_sha_and_merged_pr_is_merged(self):
        wt = self.add_wt("a")
        write_result(wt, status="merged", merged="5f69d0a")
        r = self.rows(gh=[pr(5, "MERGED")])[self._rel("a")]
        self.assertEqual((r["status"], r["reason"]), ("merged", None))
        self.assertEqual(r["pr_text"], "#5 MERGED")

    def test_merged_but_pr_open_is_unknown(self):
        wt = self.add_wt("a")
        write_result(wt, status="merged", merged="5f69d0a")
        r = self.rows(gh=[pr(5, "OPEN")])[self._rel("a")]
        self.assertEqual(r["status"], "unknown")
        self.assertIn("PR 不是 MERGED", r["reason"])

    def test_ready_for_authorization_without_open_pr_is_unknown(self):
        wt = self.add_wt("a")
        write_result(wt, status="ready for authorization")
        for prs in ([], [pr(3, "CLOSED")]):
            r = self.rows(gh=prs)[self._rel("a")]
            self.assertEqual(r["status"], "unknown")
            self.assertIn("無 OPEN 的 PR", r["reason"])

    def test_ready_for_authorization_with_open_pr_passes(self):
        wt = self.add_wt("a")
        write_result(wt, status="ready for authorization", pending="merge PR #9")
        r = self.rows(gh=[pr(9, "OPEN")])[self._rel("a")]
        self.assertEqual((r["status"], r["reason"]), ("ready for authorization", None))
        self.assertEqual(r["pr_text"], "#9 OPEN")
        self.assertEqual(r["pending_authorization"], "merge PR #9")

    def test_pr_merged_but_result_says_working_is_unknown_not_merged(self):
        wt = self.add_wt("a")
        write_result(wt, status="working")
        r = self.rows(gh=[pr(7, "MERGED")])[self._rel("a")]
        self.assertEqual(r["status"], "unknown")
        self.assertNotEqual(r["status"], "merged")
        self.assertIn("PR 已 merge，result.md 未更新", r["reason"])
        self.assertEqual(r["reported_status"], "working")

    def test_done_is_a_valid_status_with_or_without_merged_pr(self):
        wt = self.add_wt("a")
        write_result(wt, status="done")
        for prs in ([], [pr(7, "MERGED")], [pr(8, "OPEN")]):
            with self.subTest(prs):
                r = self.rows(gh=prs)[self._rel("a")]
                self.assertEqual((r["status"], r["reason"]), ("done", None))

    def test_watch_done_with_open_pr_is_delivered_once_after_merge(self):
        a = self.add_wt("a")
        write_result(a, status="done")
        head = git(a, "rev-parse", "HEAD")
        gh = mock.Mock(side_effect=[[pr(1, "OPEN", head)], [pr(1, "OPEN", head)], [pr(1, "MERGED", head)],
                                    [pr(1, "MERGED", head)]])
        with mock.patch.object(iss, "PR_CACHE_TTL", 0), mock.patch.object(iss, "PR_CACHE_TTL_AWAITING_MERGE", 0):
            lines = self.run_watch([lambda: None, lambda: None, lambda: None], gh=gh)
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith(f"delivered: {self._rel('a')} | done"), lines[0])
        self.assertIn("pr=#1 MERGED", lines[0])

    def _pr_requeries(self, status, prs, ages, name="a"):
        """同一個 pr_cache 先在 t=1000 查一次，再依序在 1000+age 各跑一次 inspect_worktree；回每次是否重查 gh。"""
        wt = self.add_wt(name)
        write_result(wt, status=status)
        cache, gh, out = {}, mock.Mock(return_value=prs), []
        info = {"path": str(wt), "branch": f"feat/{name}"}
        with mock.patch.object(iss, "query_prs", gh):
            for t in [1000, *(1000 + a for a in ages)]:
                n = gh.call_count
                with mock.patch.object(iss.time, "time", return_value=t):
                    iss.inspect_worktree(info, str(self.repo), "acme/widgets", True, {}, cache)
                out.append(gh.call_count > n)
        self.assertTrue(out[0])
        return out[1:]

    def test_pr_cache_done_with_open_pr_requeries_after_60s(self):
        self.assertEqual(self._pr_requeries("done", [pr(1, "OPEN")], [59, 60]), [False, True])

    def test_pr_cache_other_states_requery_after_300s(self):
        cases = (("working", [pr(1, "OPEN")]), ("ready for authorization", [pr(1, "OPEN")]),
                 ("blocked", [pr(1, "OPEN")]), ("done", [pr(1, "CLOSED")]))
        for i, (status, prs) in enumerate(cases):
            with self.subTest(status=status, prs=prs):
                self.assertEqual(self._pr_requeries(status, prs, [60, 299, 300], name=f"s{i}"),
                                 [False, False, True])

    def test_pr_cache_done_with_open_pr_keeps_last_result_when_gh_fails(self):
        wt = self.add_wt("a")
        write_result(wt, status="done")
        cache, info = {}, {"path": str(wt), "branch": "feat/a"}
        gh = mock.Mock(side_effect=[[pr(1, "OPEN")], iss.GhError("boom")])
        with mock.patch.object(iss, "query_prs", gh):
            for t in (1000, 1060):
                with mock.patch.object(iss.time, "time", return_value=t):
                    r = iss.inspect_worktree(info, str(self.repo), "acme/widgets", True, {}, cache)
        self.assertEqual(gh.call_count, 2)
        self.assertEqual((r["pr_text"], r["pr_error"], r["status"]), ("#1 OPEN", None, "done"))

    def test_watch_done_is_not_delivered_while_pr_list_is_unknown(self):
        a = self.add_wt("a")
        write_result(a, status="done")
        lines = self.run_watch([lambda: None], gh=mock.Mock(side_effect=iss.GhError("boom")))
        self.assertEqual(lines, [])

    def test_watch_done_without_pr_is_delivered(self):
        a = self.add_wt("a")
        write_result(a, status="done")
        lines = self.run_watch([], gh=mock.Mock(return_value=[]))
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith(f"delivered: {self._rel('a')} | done"), lines[0])

    def test_gh_failure_with_ready_for_authorization_is_unknown(self):
        wt = self.add_wt("a")
        write_result(wt, status="ready for authorization")
        r = self.rows(gh=mock.Mock(side_effect=iss.GhError("boom")))[self._rel("a")]
        self.assertEqual(r["status"], "unknown")
        self.assertIn("PR 狀態查不到", r["reason"])
        self.assertEqual(r["pr_text"], "gh error")

    def test_gh_failure_with_working_keeps_working_but_shows_gh_error(self):
        wt = self.add_wt("a")
        write_result(wt, status="working")
        rc, out, _ = self.run_main(gh=mock.Mock(side_effect=iss.GhError("boom")))
        self.assertEqual(rc, 0)
        self.assertIn("working", out)
        self.assertIn("pr=gh error", out)

    def test_invalid_status_value_is_unknown(self):
        wt = self.add_wt("a")
        write_result(wt, status="finished")
        r = self.rows(gh=[])[self._rel("a")]
        self.assertEqual(r["status"], "unknown")
        self.assertIn("Status 值不合法", r["reason"])

    def test_self_reported_unknown_stays_unknown(self):
        wt = self.add_wt("a")
        write_result(wt, status="unknown")
        r = self.rows(gh=[])[self._rel("a")]
        self.assertEqual(r["status"], "unknown")

    def test_no_gh_flag_never_queries_and_blocks_ready_and_merged(self):
        a, b, c = self.add_wt("a"), self.add_wt("b"), self.add_wt("c")
        write_result(a, status="ready for authorization")
        write_result(b, status="merged", merged="5f69d0a")
        write_result(c, status="blocked", blocker="等答覆")
        rows = self.rows("--no-gh")  # gh=None：query_prs 被呼叫會 AssertionError
        for n in ("a", "b"):
            self.assertEqual(rows[self._rel(n)]["status"], "unknown")
            self.assertIn("未查 PR", rows[self._rel(n)]["reason"])
        self.assertEqual(rows[self._rel("c")]["status"], "blocked")
        self.assertEqual(rows[self._rel("c")]["pr_text"], "not queried")

    # --- 列舉與輸出 ---
    def test_main_worktree_excluded_and_linked_all_listed(self):
        self.add_wt("a")
        self.add_wt("b")
        rows = self.rows(gh=[])
        self.assertEqual(sorted(rows), sorted([self._rel("a"), self._rel("b")]))
        self.assertNotIn(".", rows)
        self.assertNotIn("", rows)

    def add_wt_at(self, path, branch):
        git(self.repo, "worktree", "add", "-q", "-b", branch, str(path))
        return path

    def test_nested_slice_worktrees_are_skipped_by_default_with_a_count_line(self):
        a = self.add_wt("a")
        s1 = self.add_wt_at(a / ".worktrees" / "slice1", "feat/a-s1")
        self.add_wt_at(s1 / ".worktrees" / "slice2", "feat/a-s2")  # 巢狀再巢狀也算
        write_result(a)
        self.assertEqual(list(self.rows(gh=[])), [self._rel("a")])
        rc, out, _ = self.run_main(gh=[])
        lines = out.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith(self._rel("a")))
        self.assertEqual(lines[-1], "略過 2 個巢狀切片 worktree（--include-nested 顯示）")
        # --json 不加這行，仍是可 parse 的純 JSON
        rc, out, _ = self.run_main("--json", gh=[])
        self.assertEqual(len(json.loads(out)), 1)
        self.assertNotIn("略過", out)

    def test_include_nested_lists_slices_and_prints_no_skip_line(self):
        a = self.add_wt("a")
        self.add_wt_at(a / ".worktrees" / "slice1", "feat/a-s1")
        names = list(self.rows("--include-nested", gh=[]))
        self.assertEqual(sorted(names), sorted([self._rel("a"), os.path.join(self._rel("a"), ".worktrees", "slice1")]))
        rc, out, _ = self.run_main("--include-nested", gh=[])
        self.assertNotIn("略過", out)
        self.assertEqual(len(out.splitlines()), 2)

    def test_dot_worktrees_child_of_main_worktree_is_not_nested(self):
        x = self.add_wt_at(self.repo / ".worktrees" / "x", "feat/x")
        write_result(x)
        rows = self.rows(gh=[])
        self.assertEqual(list(rows), [os.path.join(".worktrees", "x")])
        rc, out, _ = self.run_main(gh=[])
        self.assertNotIn("略過", out)

    def test_worktree_outside_repo_is_named_by_absolute_path(self):
        wt = self.add_wt("a", outside=True)
        rows = self.rows(gh=[])
        self.assertEqual(list(rows), [str(wt)])

    def test_repo_can_be_a_linked_worktree_and_main_is_still_excluded(self):
        wt = self.add_wt("a")
        out = io.StringIO()
        with mock.patch.object(iss, "query_prs", return_value=[]), redirect_stdout(out):
            rc = iss.main(["--repo", str(wt), "--json"])
        self.assertEqual(rc, 0)
        paths = [r["path"] for r in json.loads(out.getvalue())]
        self.assertEqual(paths, [str(wt)])

    def test_gh_is_bound_to_owner_repo_and_branch(self):
        self.add_wt("a", branch="JohnShu/1")
        gh = mock.Mock(return_value=[])
        self.rows(gh=gh)
        gh.assert_called_once_with("acme/widgets", "JohnShu/1")

    def test_query_prs_command_uses_dash_R_and_head(self):
        with mock.patch.object(iss, "run", return_value=(0, "[]", "")) as run:
            iss.query_prs("acme/widgets", "feat/x")
        cmd = run.call_args[0][0]
        self.assertEqual(cmd[:4], ["gh", "-R", "acme/widgets", "pr"])
        self.assertIn("--head", cmd)
        self.assertEqual(cmd[cmd.index("--head") + 1], "feat/x")
        self.assertEqual(cmd[cmd.index("--state") + 1], "all")
        with mock.patch.object(iss, "run", return_value=(1, "", "no auth")):
            with self.assertRaises(iss.GhError):
                iss.query_prs("acme/widgets", "feat/x")
        with self.assertRaises(iss.GhError):
            iss.query_prs(None, "feat/x")

    def test_json_output_parses_and_text_is_one_line_per_worktree(self):
        a, b = self.add_wt("a"), self.add_wt("b")
        write_result(a, blocker="等使用者決定")
        rc, out, _ = self.run_main("--json", gh=[])
        data = json.loads(out)
        self.assertIsInstance(data, list)
        self.assertEqual(len(data), 2)
        for key in ("name", "path", "branch", "status", "reason", "result_mtime", "head", "dirty", "pr_text",
                    "pending_authorization", "blocker"):
            self.assertIn(key, data[0])
        rc, out, _ = self.run_main(gh=[])
        lines = out.splitlines()
        self.assertEqual(len(lines), 2)
        line_a = next(ln for ln in lines if ln.startswith(self._rel("a")))
        self.assertIn("working", line_a)
        self.assertIn("blocker=等使用者決定", line_a)
        line_b = next(ln for ln in lines if ln.startswith(self._rel("b")))
        self.assertIn("unknown", line_b)
        self.assertIn("無 result.json 或 result.md", line_b)

    def test_unknown_line_carries_reason_and_result_mtime(self):
        wt = self.add_wt("a")
        write_result(wt)
        self.commit(wt)
        rc, out, _ = self.run_main(gh=[])
        self.assertIn("Candidate SHA ≠ HEAD", out)
        self.assertRegex(out, r"result mtime \d{4}-\d\d-\d\dT")

    def test_not_a_git_repo_exits_nonzero(self):
        plain = self.root / "plain"
        plain.mkdir()
        err = io.StringIO()
        with redirect_stderr(err):
            rc = iss.main(["--repo", str(plain)])
        self.assertEqual(rc, 2)
        self.assertIn("不是 git repo", err.getvalue())

    def test_read_only_nothing_changes_on_disk(self):
        wt = self.add_wt("a")
        write_result(wt)

        def snapshot():
            return {str(p): p.stat().st_mtime_ns for p in sorted(self.root.rglob("*")) if p.is_file()}

        before = snapshot()
        self.run_main(gh=[pr(1, "OPEN")])
        self.run_main("--json", gh=[])
        self.assertEqual(snapshot(), before)

    def test_orca_info_parses_and_failure_is_empty(self):
        payload = json.dumps({"ok": True, "result": {"worktrees": [
            {"path": "/p/1", "displayName": "392", "linkedIssue": 392, "isMainWorktree": False}]}})
        with mock.patch.object(iss, "run", return_value=(0, payload, "")):
            self.assertEqual(REAL_ORCA_INFO(), {"/p/1": {"displayName": "392", "linkedIssue": 392}})
        for bad in ((127, "", "nf"), (0, "not json", ""), (0, "{}", "")):
            with mock.patch.object(iss, "run", return_value=bad):
                self.assertEqual(REAL_ORCA_INFO(), {})

    # --- 多個 repo ---
    def make_repo(self, name):
        r = self.root / name
        r.mkdir()
        git(r, "init", "-q", "-b", "main")
        (r / "a.txt").write_text("a\n")
        git(r, "add", "a.txt")
        git(r, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "init")
        (r / ".git" / "info" / "exclude").write_text(".worktrees/\n.orca/\n")
        return r

    def test_multiple_repos_are_listed_with_repo_prefix_and_dedup(self):
        other = self.make_repo("other")
        a = self.add_wt("a")
        write_result(a)
        git(other, "worktree", "add", "-q", "-b", "feat/b", str(other / ".orca" / "workspaces" / "b"))
        rows = self.rows("--repo", str(other), "--repo", str(a), "--no-gh")  # a 是同一個 repo 的 linked worktree
        self.assertEqual(sorted(rows), sorted([f"repo/{self._rel('a')}", f"other/{self._rel('b')}"]))
        self.assertEqual(rows[f"repo/{self._rel('a')}"]["status"], "working")

    def test_same_named_repo_dirs_get_distinct_prefixes(self):
        (self.root / "a").mkdir()
        (self.root / "b").mkdir()
        r1, r2 = self.make_repo("a/svc"), self.make_repo("b/svc")
        for r in (r1, r2):
            git(r, "worktree", "add", "-q", "-b", "feat/x", str(r / ".orca" / "workspaces" / "x"))
        out = io.StringIO()
        with mock.patch.object(iss, "query_prs", return_value=[]), redirect_stdout(out):
            self.assertEqual(iss.main(["--repo", str(r1), "--repo", str(r2), "--json", "--no-gh"]), 0)
        names = sorted(r["name"] for r in json.loads(out.getvalue()))
        self.assertEqual(names, [f"a/svc/{self._rel('x')}", f"b/svc/{self._rel('x')}"])

    def test_repo_labels_root_level_repo_is_not_double_slashed(self):
        self.assertEqual(iss.repo_labels(["/repo", "/x/repo"]), {"/repo": "/repo", "/x/repo": "x/repo"})

    def test_same_repo_given_twice_has_no_prefix(self):
        a = self.add_wt("a")
        rows = self.rows("--repo", str(a), "--no-gh")
        self.assertEqual(list(rows), [self._rel("a")])

    def test_any_bad_repo_fails_fast(self):
        rc, _, err = self.run_main("--repo", str(self.root / "nope"))
        self.assertEqual(rc, 2)
        self.assertIn("不是 git repo", err)

    # --- --watch ---
    def run_watch(self, steps, gh=None, extra=()):
        """steps：每輪之間依序執行的動作；做完最後一個就停。回 stdout 的事件行。"""
        class Stop(Exception):
            pass

        actions = list(steps)

        def fake_sleep(_):
            if not actions:
                raise Stop
            actions.pop(0)()

        out = io.StringIO()
        gh = gh if gh is not None else mock.Mock(return_value=[])
        with mock.patch.object(iss, "query_prs", gh), mock.patch.object(iss.time, "sleep", watch_sleep(fake_sleep)), \
                redirect_stdout(out):
            with self.assertRaises(Stop):
                iss.main(["--repo", str(self.repo), "--watch", "10", *extra])
        return [ln.split("] ", 1)[1] for ln in out.getvalue().splitlines()]

    def merged_result(self, wt):
        write_result(wt, status="merged", merged="a" * 40)

    def test_watch_is_silent_until_a_worktree_is_delivered(self):
        a = self.add_wt("a")
        write_result(a)
        lines = self.run_watch([
            lambda: write_result(a, status="blocked", blocker="等 API key"),
            lambda: write_result(a, pending="merge PR"),
            lambda: write_result(a, dirty="?"),  # unknown
            lambda: self.add_wt("b"),
            lambda: git(self.repo, "worktree", "remove", "--force", str(a)),
        ])
        self.assertEqual(lines, [])

    def test_watch_reports_self_reported_merge_once(self):
        a = self.add_wt("a")
        write_result(a, status="ready for authorization")
        gh = mock.Mock(side_effect=lambda *_: [pr(1, "MERGED")] if "Status: merged" in (a / ".worktrees/result.md").read_text()
                       else [pr(1, "OPEN")])
        with mock.patch.object(iss, "PR_CACHE_TTL", 0):
            lines = self.run_watch([lambda: self.merged_result(a), lambda: None, lambda: write_result(
                a, status="merged", merged="a" * 40, extra="note\n")], gh=gh)
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith(f"delivered: {self._rel('a')} | merged"), lines[0])
        self.assertIn("pr=#1 MERGED", lines[0])

    def assert_clean_check_hint(self, line, repo, wt):
        """delivered 行帶可直接執行的 worktree-clean-check.py 指令（絕對路徑、指向該 worktree），寫明 exit 0／1 各做什麼。"""
        self.assertIn(" || next: ", line)
        hint = line.split(" || next: ", 1)[1]
        cmd, _, guide = hint.partition(" ；")
        argv = shlex.split(cmd)
        self.assertEqual(argv, ["python3", str(iss.CLEAN_CHECK), "--repo", str(repo), "--worktree", str(wt)])
        self.assertTrue(Path(argv[1]).is_absolute() and Path(argv[1]).is_file(), argv[1])
        self.assertTrue(Path(argv[3]).is_absolute() and Path(argv[5]).is_absolute(), argv)
        self.assertNotIn("--user-authorized", line)
        self.assertIn("exit 0 就照 worktree-session skill §3「直接清」收尾", guide)
        self.assertIn("不必再問使用者，事後回報一行", guide)
        self.assertIn("exit 1 才把腳本列的原因回報給使用者", guide)

    def test_watch_delivered_line_carries_clean_check_command_for_that_worktree(self):
        a = self.add_wt("a")
        b = self.add_wt("b")
        self.merged_result(a)
        self.merged_result(b)
        lines = self.run_watch([], gh=mock.Mock(return_value=[pr(1, "MERGED")]))
        self.assertEqual(len(lines), 2, lines)
        for ln in lines:
            wt = a if ln.startswith(f"delivered: {self._rel('a')} ") else b
            self.assert_clean_check_hint(ln, self.repo, wt)

    def test_watch_clean_check_command_points_at_each_repo_with_nested_worktrees(self):
        other = self.root / "other"
        other.mkdir()
        git(other, "init", "-q", "-b", "main")
        (other / "a.txt").write_text("a\n")
        git(other, "add", "a.txt")
        git(other, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "init")
        o = other / ".orca" / "workspaces" / "o"
        git(other, "worktree", "add", "-q", "-b", "feat/o", str(o))
        a = self.add_wt("a")
        nested = a / ".worktrees" / "slice"
        git(self.repo, "worktree", "add", "-q", "-b", "feat/slice", str(nested))
        for wt in (o, nested):
            self.merged_result(wt)
        lines = self.run_watch([], gh=mock.Mock(return_value=[pr(1, "MERGED")]),
                               extra=("--repo", str(other), "--include-nested"))
        self.assertEqual(len(lines), 2, lines)
        got = {ln.split(" || next: ", 1)[1].split(" --worktree ", 1)[1].split(" ", 1)[0]: ln for ln in lines}
        self.assertEqual(set(got), {str(o), str(nested)})
        self.assert_clean_check_hint(got[str(o)], other, o)
        self.assert_clean_check_hint(got[str(nested)], self.repo, nested)

    def test_watch_clean_check_command_is_absolute_and_quoted_for_relative_linked_repo_arg(self):
        spaced = self.root / "主 repo"
        self.repo.rename(spaced)
        self.repo = spaced
        wt = self.repo / "wt 一"
        git(self.repo, "worktree", "add", "-q", "-b", "feat/spaced", str(wt))
        self.merged_result(wt)
        cwd = os.getcwd()
        os.chdir(wt)  # --repo 給相對路徑，而且是 linked worktree
        self.addCleanup(os.chdir, cwd)
        out = io.StringIO()
        with mock.patch.object(iss, "query_prs", mock.Mock(return_value=[pr(1, "MERGED")])), \
                mock.patch.object(iss.time, "sleep", watch_sleep(mock.Mock(side_effect=AssertionError("不該再等")))), \
                redirect_stdout(out):
            self.assertEqual(iss.main(["--repo", ".", "--watch", "10", "--exit-on-event"]), 0)
        lines = [ln.split("] ", 1)[1] for ln in out.getvalue().splitlines()]
        self.assertEqual(len(lines), 1, lines)
        self.assert_clean_check_hint(lines[0], self.repo, wt)

    def test_one_shot_listing_has_no_clean_check_hint(self):
        a = self.add_wt("a")
        self.merged_result(a)
        _, out, _ = self.run_main(gh=[pr(1, "MERGED")])
        self.assertNotIn("next:", out)
        self.assertNotIn("worktree-clean-check", out)

    def test_watch_sees_github_side_merge_after_ttl_without_local_change(self):
        a = self.add_wt("a")
        write_result(a, status="ready for authorization", pending="merge PR")
        head = git(a, "rev-parse", "HEAD")
        gh = mock.Mock(side_effect=[[pr(1, "OPEN", head)], [pr(1, "MERGED", head)], [pr(1, "MERGED", head)]])
        with mock.patch.object(iss, "PR_CACHE_TTL", 0):
            lines = self.run_watch([lambda: None, lambda: None], gh=gh)
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith(f"delivered: {self._rel('a')} | unknown"), lines[0])
        self.assertIn("pr=#1 MERGED", lines[0])
        self.assertIn("pending=merge PR", lines[0])

    def test_watch_merged_pr_with_another_open_pr_is_not_delivered(self):
        a = self.add_wt("a")
        write_result(a)
        lines = self.run_watch([lambda: None], gh=mock.Mock(return_value=[pr(1, "MERGED"), pr(2, "OPEN")]))
        self.assertEqual(lines, [])

    def test_watch_first_arm_reports_already_delivered_and_rearm_does_not_repeat(self):
        a = self.add_wt("a")
        self.merged_result(a)
        gh = mock.Mock(return_value=[pr(1, "MERGED")])
        first = self.run_watch([], gh=gh)
        self.assertEqual(len(first), 1, first)
        self.assertTrue(first[0].startswith("delivered: "), first[0])
        b = self.add_wt("b")
        again = self.run_watch([lambda: self.merged_result(b)], gh=gh)  # 重掛：a 不重報，b 是新的
        self.assertEqual(len(again), 1, again)
        self.assertIn(self._rel("b"), again[0])

    def test_watch_state_survives_corrupt_or_wrongly_typed_file(self):
        a = self.add_wt("a")
        self.merged_result(a)
        gh = mock.Mock(return_value=[pr(1, "MERGED")])
        self.run_watch([], gh=gh)
        self.assertEqual(json.loads(iss.STATE_FILE.read_text()), [f"{a}\t{git(a, 'rev-parse', 'HEAD')}"])
        for junk in ("{not json", "[1, null]", "7"):
            iss.STATE_FILE.write_text(junk)
            self.assertEqual(len(self.run_watch([], gh=gh)), 1, junk)  # 讀不到就重報，不當掉

    def test_watch_save_keeps_keys_another_watcher_wrote(self):
        a = self.add_wt("a")
        self.merged_result(a)
        other = f"{self.repo}\tdeadbeef"
        iss.STATE_FILE.parent.mkdir(parents=True)
        iss.STATE_FILE.write_text("[]")

        def sneak():  # 另一個 watcher 在本 watcher 啟動後寫入
            iss.STATE_FILE.write_text(json.dumps([other]))

        gh = mock.Mock(side_effect=[[pr(1, "OPEN")], [pr(1, "MERGED")]])
        with mock.patch.object(iss, "PR_CACHE_TTL", 0):
            self.run_watch([sneak], gh=gh)
        self.assertIn(other, json.loads(iss.STATE_FILE.read_text()))
        self.assertEqual(len(json.loads(iss.STATE_FILE.read_text())), 2)

    def test_watch_gh_failure_does_not_make_the_same_delivery_report_twice(self):
        a = self.add_wt("a")
        self.merged_result(a)
        gh = mock.Mock(side_effect=[iss.GhError("timeout"), [pr(1, "MERGED")]])
        with mock.patch.object(iss, "PR_CACHE_TTL", 0):
            self.assertEqual(len(self.run_watch([lambda: None], gh=gh)), 1)
        self.assertEqual(self.run_watch([], gh=mock.Mock(side_effect=iss.GhError("timeout"))), [])  # 重掛時 gh 失敗

    def test_watch_follow_up_pr_reports_when_it_merges_not_while_open(self):
        a = self.add_wt("a")
        self.merged_result(a)
        self.assertEqual(len(self.run_watch([], gh=mock.Mock(return_value=[pr(1, "MERGED")]))), 1)
        self.commit(a)
        self.merged_result(a)  # result.md 還寫 merged，但同 branch 開了 #2
        still_open = [pr(1, "MERGED"), pr(2, "OPEN")]
        self.assertEqual(self.run_watch([], gh=mock.Mock(return_value=still_open)), [])
        lines = self.run_watch([], gh=mock.Mock(return_value=[pr(1, "MERGED"), pr(2, "MERGED")]))
        self.assertEqual(len(lines), 1, lines)

    def test_watch_old_merged_pr_on_a_reused_branch_is_not_delivered(self):
        a = self.add_wt("a")
        head = git(a, "rev-parse", "HEAD")
        self.assertEqual(self.run_watch([], gh=mock.Mock(return_value=[pr(12, "MERGED", head)])), [])  # 無 result.md
        write_result(a)
        self.assertEqual(self.run_watch([], gh=mock.Mock(return_value=[pr(12, "MERGED")])), [])  # PR head ≠ HEAD
        self.assertEqual(len(self.run_watch([], gh=mock.Mock(return_value=[pr(12, "MERGED", head)]))), 1)

    def test_watch_requeries_gh_only_when_head_or_result_changes(self):
        a = self.add_wt("a")
        write_result(a)
        gh = mock.Mock(return_value=[])
        self.run_watch([lambda: None, lambda: None, lambda: self.commit(a)], gh=gh)
        self.assertEqual(gh.call_count, 2)  # 第一輪一次，commit 後 HEAD 變了再一次

    def test_watch_gh_transient_failure_reuses_last_result_without_events(self):
        a = self.add_wt("a")
        write_result(a, status="ready for authorization")
        gh = mock.Mock(side_effect=[[pr(1, "OPEN")], iss.GhError("timeout"), [pr(1, "OPEN")]])
        with mock.patch.object(iss, "PR_CACHE_TTL", 0):
            lines = self.run_watch([lambda: None, lambda: None], gh=gh)
        self.assertEqual(lines, [])
        self.assertEqual(gh.call_count, 3)

    def test_watch_reports_unreadable_repo_once(self):
        a = self.add_wt("a")
        write_result(a)
        moved = self.root / "moved-away"
        lines = self.run_watch([
            lambda: self.repo.rename(moved),
            lambda: None,  # 仍讀不到：error 不重印
            lambda: moved.rename(self.repo),
        ])
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("不是 git repo 或讀不到", lines[0])

    def test_watch_repeated_round_error_is_printed_once(self):
        with mock.patch.object(iss, "collect", mock.Mock(side_effect=RuntimeError("perm"))):
            lines = self.run_watch([lambda: None, lambda: None])
        self.assertEqual(lines, ["error: 本輪讀取失敗：RuntimeError: perm"])

    def test_watch_round_failure_emits_error_and_keeps_going(self):
        a = self.add_wt("a")
        write_result(a)
        real = iss.collect
        calls = []

        def flaky(*args, **kw):
            calls.append(1)
            if len(calls) == 2:
                raise RuntimeError("disk")
            return real(*args, **kw)

        with mock.patch.object(iss, "collect", flaky):
            lines = self.run_watch([lambda: None, lambda: None])
        self.assertIn("error: 本輪讀取失敗：RuntimeError: disk", lines)
        self.assertEqual(len(calls), 3)

    def run_exit_on_event(self, steps, gh=None, rc=0):
        """--exit-on-event：回 (事件行, 沒用到的 steps 數)；steps 用完仍未結束就失敗。"""
        actions = list(steps)

        def fake_sleep(_):
            if not actions:
                raise AssertionError("steps 用完仍未結束")
            actions.pop(0)()

        out = io.StringIO()
        gh = gh if gh is not None else mock.Mock(return_value=[])
        with mock.patch.object(iss, "query_prs", gh), mock.patch.object(iss.time, "sleep", watch_sleep(fake_sleep)), \
                redirect_stdout(out):
            got = iss.main(["--repo", str(self.repo), "--watch", "10", "--exit-on-event"])
        self.assertEqual(got, rc)
        return [ln.split("] ", 1)[1] for ln in out.getvalue().splitlines()], len(actions)

    def test_exit_on_event_keeps_waiting_while_silent_and_exits_after_the_delivery_round(self):
        a = self.add_wt("a")
        b = self.add_wt("b")
        write_result(a)
        write_result(b)
        gh = mock.Mock(return_value=[pr(1, "MERGED")])
        lines, left = self.run_exit_on_event([
            lambda: write_result(a, status="blocked", blocker="等 API key"),
            lambda: (self.merged_result(a), self.merged_result(b)),
            lambda: None,
        ], gh=gh)
        self.assertEqual(len(lines), 2, lines)  # 同一輪的兩個交付都印完才結束
        self.assertTrue(all(ln.startswith("delivered: ") for ln in lines), lines)
        self.assertEqual(left, 1)  # 印完那一輪就結束，不再 sleep
        self.assertEqual(len(json.loads(iss.STATE_FILE.read_text())), 2)  # 結束前已記成報過，重掛不重報

    # --- 交付等 worktree 閒置才報（#113）---
    def test_watch_holds_delivery_while_busy_and_reports_once_when_idle(self):
        a = self.add_wt("a")
        self.merged_result(a)
        busy = mock.Mock(side_effect=[["claude session 1 狀態是 working"], ["worktree 內有還在跑的 process：2 gh"], [], [], []])
        with mock.patch.object(iss, "busy_reasons", busy):
            lines = self.run_watch([lambda: None] * 4, gh=mock.Mock(return_value=[pr(1, "MERGED")]))
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith(f"delivered: {self._rel('a')} | merged"), lines[0])
        self.assertNotIn("等閒置逾時", lines[0])
        self.assertEqual(busy.call_count, 3)  # 報過之後不再查閒置

    def test_exit_on_event_keeps_waiting_while_delivered_worktree_is_busy(self):
        a = self.add_wt("a")
        self.merged_result(a)
        busy = mock.Mock(side_effect=[["claude session 1 狀態是 quiet"], ["claude session 1 狀態是 quiet"], []])
        with mock.patch.object(iss, "busy_reasons", busy):
            lines, left = self.run_exit_on_event([lambda: None, lambda: None, lambda: None],
                                                 gh=mock.Mock(return_value=[pr(1, "MERGED")]))
        self.assertEqual(len(lines), 1, lines)
        self.assertEqual(left, 1)

    def test_watch_busy_forever_wakes_once_after_hold_max_even_across_rearms(self):
        a = self.add_wt("a")
        self.merged_result(a)
        gh = mock.Mock(return_value=[pr(1, "MERGED")])
        forever = mock.Mock(return_value=["worktree 內有還在跑的 process：3 node"])
        with mock.patch.object(iss, "busy_reasons", forever):
            self.assertEqual(self.run_watch([lambda: None] * 3, gh=gh), [])  # 上限內不叫醒
            self.assertEqual(self.run_watch([lambda: None], gh=gh), [])  # 重掛後也還在等
            key = f"{a}\t{git(a, 'rev-parse', 'HEAD')}"
            started = json.loads(iss.HELD_FILE.read_text())[key]
            iss.HELD_FILE.write_text(json.dumps({key: started - iss.HOLD_MAX}))  # 開始等的時間跨重掛保存：撥回 HOLD_MAX
            lines = self.run_watch([lambda: None] * 3, gh=gh)
            again = self.run_watch([lambda: None] * 3, gh=gh)
        self.assertEqual(len(lines), 1, lines)  # 同一筆交付最多叫醒一次
        self.assertIn("等閒置逾時（15 分）：worktree 內有還在跑的 process：3 node", lines[0])
        self.assertIn(" || next: ", lines[0])
        self.assertEqual(again, [])
        self.assertEqual(json.loads(iss.HELD_FILE.read_text()), {})  # 報出去就不再等

    def test_watch_hold_restarts_when_delivery_lapses_before_it_is_reported(self):
        """done 寫下時還沒開 PR 就開始等；PR 開出來就不再算交付，舊的起點要丟掉，merge 後重新計時，不能一來就逾時。"""
        a = self.add_wt("a")
        b = self.add_wt("b")
        write_result(a, status="done")
        key = f"{a}\t{git(a, 'rev-parse', 'HEAD')}"
        other = f"{b}\t{git(b, 'rev-parse', 'HEAD')}"
        iss.HELD_FILE.parent.mkdir(parents=True)
        iss.HELD_FILE.write_text(json.dumps({key: 0, other: 0}))  # a 很久以前開始等；b 是別的監看在等的
        prs = {"now": [pr(1, "OPEN")]}
        gh = mock.Mock(side_effect=lambda *_: prs["now"])
        forever = mock.Mock(return_value=["worktree 內有還在跑的 process：5 node"])
        with mock.patch.object(iss, "busy_reasons", forever), mock.patch.object(iss, "PR_CACHE_TTL", 0):
            self.assertEqual(self.run_watch([lambda: None], gh=gh, extra=("--repo", str(self.repo))), [])
            self.assertNotIn(key, json.loads(iss.HELD_FILE.read_text()))
            prs["now"] = [pr(1, "MERGED", git(a, "rev-parse", "HEAD"))]
            lines = self.run_watch([lambda: None], gh=gh)
        self.assertEqual(lines, [])  # 重新計時，還在上限內
        held = json.loads(iss.HELD_FILE.read_text())
        self.assertGreater(held[key], 0)
        self.assertNotIn(other, held)  # b 在這個 repo 裡、這輪看得到、沒交付 -> 也拿掉

    def test_watch_idle_check_crash_on_one_row_does_not_lose_earlier_delivery(self):
        a = self.add_wt("a")
        b = self.add_wt("b")
        self.merged_result(a)
        self.merged_result(b)
        boom = lambda path: [] if path == str(a) else (_ for _ in ()).throw(AttributeError("x"))
        with mock.patch.object(iss, "busy_reasons", side_effect=boom):
            lines = self.run_watch([], gh=mock.Mock(return_value=[pr(1, "MERGED")]))
        self.assertEqual(len(lines), 1, lines)
        self.assertEqual(len(json.loads(iss.STATE_FILE.read_text())), 1)  # a 已記成報過
        self.assertIn(f"{b}\t", next(iter(json.loads(iss.HELD_FILE.read_text()))))  # b 當成不閒置在等

    def test_watch_does_not_write_back_hold_entries_another_watch_dropped(self):
        """別的監看丟掉的等待起點，這個監看存檔時不能憑啟動時讀到的舊值寫回去。"""
        a = self.add_wt("a")
        self.merged_result(a)
        stale = f"{self.root}/elsewhere\t{'e' * 40}"
        (self.root / "elsewhere").mkdir()
        iss.HELD_FILE.parent.mkdir(parents=True)
        iss.HELD_FILE.write_text(json.dumps({stale: 100.0}))

        def other_watch_drops():
            iss.HELD_FILE.write_text("{}")
        busy = mock.Mock(return_value=["worktree 內有還在跑的 process：6 node"])
        with mock.patch.object(iss, "busy_reasons", busy):
            self.run_watch([other_watch_drops, lambda: self.merged_result(self.add_wt("b"))],  # b 開始等 -> 觸發存檔
                           gh=mock.Mock(return_value=[pr(1, "MERGED")]))
        self.assertNotIn(stale, json.loads(iss.HELD_FILE.read_text()))

    def test_watch_hold_max_is_fifteen_minutes(self):
        self.assertEqual(iss.HOLD_MAX, 15 * 60)

    def test_watch_cleaned_worktree_and_reported_delivery_do_not_report_again(self):
        a = self.add_wt("a")
        b = self.add_wt("b")
        self.merged_result(a)
        self.merged_result(b)
        gh = mock.Mock(return_value=[pr(1, "MERGED")])
        busy_b = lambda path: ["worktree 內有還在跑的 process：4 gh"] if path == str(b) else []
        with mock.patch.object(iss, "busy_reasons", side_effect=busy_b):
            self.assertEqual(len(self.run_watch([], gh=gh)), 1)  # a 報出、b 在等
        git(self.repo, "worktree", "remove", "--force", str(b))  # b 被清掉（例如使用者手動清）
        self.assertEqual(iss.load_held(), {})
        self.assertEqual(self.run_watch([lambda: None], gh=gh), [])  # a 已報過、b 已不在

    def test_held_file_survives_corrupt_content(self):
        iss.HELD_FILE.parent.mkdir(parents=True)
        for junk in ("not json", "[1, 2]", '{"x": "y"}', "null"):
            iss.HELD_FILE.write_text(junk)
            self.assertEqual(iss.load_held(), {}, junk)

    @unittest.skipUnless(shutil.which("lsof") and shutil.which("ps"), "需要 lsof 與 ps")
    def test_watch_real_process_in_worktree_holds_until_it_exits(self):
        """重現：交付時 worktree 裡還有 process（例如 issue session 背景的 gh run watch），結束後下一輪才報。用真的閒置判定。"""
        a = self.add_wt("a")
        self.merged_result(a)
        proc = subprocess.Popen(["sleep", "300"], cwd=a)
        self.addCleanup(proc.kill)
        real = mock.patch.object(iss, "busy_reasons", REAL_BUSY_REASONS)
        real.start()
        self.addCleanup(real.stop)

        def finish():
            proc.kill()
            proc.wait()
        lines, left = self.run_exit_on_event([lambda: None, finish, lambda: None],
                                             gh=mock.Mock(return_value=[pr(1, "MERGED")]))
        self.assertEqual(len(lines), 1, lines)
        self.assertNotIn("等閒置逾時", lines[0])
        self.assertEqual(left, 1)  # sleep 還在的兩輪不報，結束後那一輪報

    def test_exit_on_event_exits_on_error_line(self):
        a = self.add_wt("a")
        write_result(a)
        moved = self.root / "moved-away"
        lines, left = self.run_exit_on_event([lambda: self.repo.rename(moved), lambda: None], rc=1)
        moved.rename(self.repo)
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("不是 git repo 或讀不到", lines[0])
        self.assertEqual(left, 1)

    def test_exit_on_event_reports_unsaved_delivery_as_error(self):
        a = self.add_wt("a")
        self.merged_result(a)
        with mock.patch.object(iss, "save_announced", return_value=False):
            lines, _ = self.run_exit_on_event([], gh=mock.Mock(return_value=[pr(1, "MERGED")]), rc=1)
        self.assertEqual(len(lines), 2, lines)
        self.assertTrue(lines[0].startswith("delivered: "), lines)
        self.assertIn("寫不進", lines[1])

    def test_save_announced_returns_false_when_state_dir_is_unwritable(self):
        iss.STATE_FILE.parent.parent.mkdir(parents=True, exist_ok=True)
        iss.STATE_FILE.parent.write_text("not a dir")
        self.assertFalse(iss.save_announced({"x"}))

    def test_exit_on_event_requires_watch(self):
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            iss.main(["--repo", str(self.repo), "--exit-on-event"])

    def test_watch_rejects_short_interval_and_json(self):
        no_loop = mock.Mock(side_effect=AssertionError("不該進入監看迴圈"))
        for args in (["--watch", "5"], ["--watch", "10", "--json"]):
            with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()), \
                    mock.patch.object(iss.time, "sleep", no_loop), self.assertRaises(SystemExit):
                iss.main(["--repo", str(self.repo), *args])


if __name__ == "__main__":
    unittest.main()
