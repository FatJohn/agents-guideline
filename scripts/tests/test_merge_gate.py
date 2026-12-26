"""scripts/merge-gate.py 的測試。執行：python3 -m unittest scripts/tests/test_merge_gate.py

gh 以 patch `gh_json` 取代（回應形狀照 GitHub REST），時鐘以 patch `now` 取代。每個 case 對應
worktree-session SKILL §2「條件式 merge」例子表的一列。"""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "merge-gate.py"
spec = importlib.util.spec_from_file_location("merge_gate", SCRIPT)
mg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mg)

REPO = "me/widgets"
HEAD = None  # setUp 建的暫存 git repo 的 HEAD
DONE_AT = "2026-12-10T10:00:00Z"
LATER = mg.ts(DONE_AT) + 600


def world(**over):
    head = over.pop("head", HEAD)
    w = {
        "login": "me",
        "owner": {"login": "me", "type": "User"},
        "pr": {"state": "open", "draft": False, "merged": False, "head": {"sha": head}, "user": {"login": "me"},
               "requested_reviewers": [], "requested_teams": []},
        "files": [{"filename": "docs/a.md"}],
        "reviews": [], "inline": [], "comments": [],
        "runs": [{"name": "ci", "status": "completed", "conclusion": "success", "completed_at": DONE_AT}],
        "statuses": [],
    }
    w.update(over)
    return w


def fake_gh(w):
    def gh(args):
        if args[:2] == ["api", "user"]:
            return {"login": w["login"]}
        path = args[1]
        table = {
            f"repos/{REPO}": {"owner": w["owner"]},
            f"repos/{REPO}/pulls/7": w["pr"],
            f"repos/{REPO}/pulls/7/files": w["files"],
            f"repos/{REPO}/pulls/7/reviews": w["reviews"],
            f"repos/{REPO}/pulls/7/comments": w["inline"],
            f"repos/{REPO}/issues/7/comments": w["comments"],
            f"repos/{REPO}/commits/{w['pr']['head']['sha']}/check-runs": {"total_count": len(w["runs"]), "check_runs": w["runs"]},
            f"repos/{REPO}/commits/{w['pr']['head']['sha']}/status": {"total_count": w.get("status_total", len(w["statuses"])), "statuses": w["statuses"]},
        }
        if path not in table:
            raise RuntimeError(f"unexpected gh {args}")
        return table[path]
    return gh


class MergeGateTest(unittest.TestCase):
    OBJECT_FORMAT = "sha1"

    def setUp(self):
        global HEAD
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        (d / "wt" / ".worktrees").mkdir(parents=True)
        self.wt = d / "wt"
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
               "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
        for cmd in (["init", "-q", f"--object-format={self.OBJECT_FORMAT}"], ["commit", "-q", "--allow-empty", "-m", "x"]):
            subprocess.run(["git", "-C", str(self.wt), *cmd], check=True, env=env, capture_output=True)
        HEAD = subprocess.run(["git", "-C", str(self.wt), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
        self.set_verification(f"CONVERGED @{HEAD[:7]}；修正輪數 0")
        self.brief = d / "brief.md"
        self.brief.write_text("# Brief\n## 授權\n使用者原話：「#7 條件式 merge」（對象 #7）\n條件式 merge：#7\n## 交付檔\nx\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def set_verification(self, v):
        doc = {"Issue": "https://github.com/me/widgets/issues/7", "Verification": v}
        (self.wt / ".worktrees" / "result.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")

    def run_gate(self, w, risk="general", at=LATER):
        argv = ["merge-gate.py", "--repo", REPO, "--pr", "7", "--brief", str(self.brief), "--risk", risk, "--worktree", str(self.wt)]
        out = io.StringIO()
        with mock.patch.object(mg, "gh_json", fake_gh(w)), mock.patch.object(mg, "now", lambda: at), \
                mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out):
            code = mg.main()
        return code, out.getvalue()

    def assert_verdict(self, w, code, line, **kw):
        got, out = self.run_gate(w, **kw)
        self.assertEqual(got, code, out)
        self.assertIn(line, out)
        return out

    # 例子表
    def test_all_conditions_hold_merge(self):
        out = self.assert_verdict(world(), 0, f"結論：MERGE，執行 gh pr merge 7 -R {REPO} --match-head-commit {HEAD}")
        self.assertNotIn("ASK", out)

    def test_ci_running_wait(self):
        w = world(runs=[{"name": "ci", "status": "in_progress", "conclusion": None, "completed_at": None}])
        self.assert_verdict(w, 2, "WAIT CI：還在跑：ci")

    def test_quiet_period_after_last_check_wait(self):
        self.assert_verdict(world(), 2, "靜置期 300 秒未滿", at=mg.ts(DONE_AT) + 30)

    def test_high_risk_ask(self):
        self.assert_verdict(world(), 1, "ASK  風險：session 宣告 high", risk="high")

    def test_ci_config_change_ask(self):
        w = world(files=[{"filename": "docs/a.md"}, {"filename": ".github/workflows/ci.yml"}])
        self.assert_verdict(w, 1, "ASK  CI 設定：改到 .github/workflows/ci.yml")

    def test_ci_config_rename_out_ask(self):
        w = world(files=[{"filename": "ci-old.yml", "previous_filename": ".github/workflows/ci.yml"}])
        self.assert_verdict(w, 1, "ASK  CI 設定：改到 .github/workflows/ci.yml")

    def test_auto_reviewer_comment_ask(self):
        w = world(reviews=[{"user": {"login": "github-advanced-security[bot]"}, "state": "COMMENTED"}],
                  inline=[{"user": {"login": "github-advanced-security[bot]"}}])
        self.assert_verdict(w, 1, "ASK  review 留言：review by github-advanced-security[bot]；inline by github-advanced-security[bot]")

    def test_human_reviewer_comment_ask(self):
        w = world(comments=[{"user": {"login": "alice"}}])
        self.assert_verdict(w, 1, "ASK  review 留言：留言 by alice")

    def test_author_own_comment_ask(self):
        # 個人 repo 的 PR 作者就是使用者本人，本人的「先別 merge」也要擋
        self.assert_verdict(world(comments=[{"user": {"login": "me"}, "body": "先別 merge"}]), 1, "ASK  review 留言：留言 by me")

    def test_pending_review_request_wait(self):
        pr = dict(world()["pr"], requested_reviewers=[{"login": "copilot"}])
        self.assert_verdict(world(pr=pr), 2, "WAIT review request：還有 1 個待回應")

    def test_brief_without_quote_ask(self):
        self.brief.write_text("# Brief\n## 授權\n無。\n## 交付檔\n使用者原話：條件式 merge（別段不算）\n", encoding="utf-8")
        self.assert_verdict(world(), 1, "ASK  授權：授權段要剛好一行")

    def test_brief_frontmatter_does_not_change_the_verdict(self):
        head = "---\nissue: 7\nbase_ref: origin/main\nreport_to: main-wi-1226-1\n---\n"
        quote = "使用者原話：「#7 條件式 merge」（對象 #7）\n"
        for marker, code in ((quote + "條件式 merge：#7\n", 0), ("預設授權：push feature branch、開 PR\n", 1),
                             (quote + "條件式 merge：#8\n", 1)):
            with self.subTest(marker=marker):
                body = f"# Brief\n## 授權\n{marker}## 交付檔\nx\n"
                self.brief.write_text(body, encoding="utf-8")
                plain = self.run_gate(world())
                self.brief.write_text(head + body, encoding="utf-8")
                self.assertEqual(self.run_gate(world()), plain)
                self.assertEqual(plain[0], code, plain[1])

    def test_head_moved_after_green_not_merge(self):
        # PR 上的 head 已不是 worktree 驗過的 HEAD（別處 push 或驗收後才 commit）
        self.assert_verdict(world(head="b" * 40), 1, "ASK  PR 狀態：PR head " + "b" * 40)
        self.assert_verdict(world(head="b" * 40), 1, "ASK  驗收：受驗")

    def test_verification_sha_must_equal_head(self):
        self.set_verification("CONVERGED @1234567；修正輪數 0")
        self.assert_verdict(world(), 1, "驗收後的改動要重驗")

    def test_verification_loose_forms_ask(self):
        for v in (f"CONVERGED-ish @{HEAD[:7]}", f"CONVERGED? no — OPEN @{HEAD[:7]}", f"CONVERGED @{HEAD[:7]}+abcdef123456", "CONVERGED"):
            self.set_verification(v)
            self.assert_verdict(world(), 1, "ASK  驗收：Verification 不是")

    def test_brief_tricks_ask(self):
        cases = {
            "否定句": "## 授權\n使用者原話：「#7 先不要條件式 merge」（對象 #7）\n",
            "引用與條件式分兩行": "## 授權\n使用者原話：「#7 push 與開 PR」（對象 #7）\n條件式 merge：無\n",
            "別的 issue": "## 授權\n使用者原話：「#99 條件式 merge」（對象 #99）\n",
            "issue 前綴相同": "## 授權\n使用者原話：「#70 條件式 merge」（對象 #70）\n",
            "fence 裡的範本": "```\n## 授權\n使用者原話：「#7 條件式 merge」（對象 #7）\n```\n## 授權\n無。\n",
            "標題只是含授權": "# Brief：#7 merge 條件式授權\n使用者原話：「#7 條件式 merge」（對象 #7）\n## 授權\n無。\n",
            "兩個授權段": "## 授權\n使用者原話：「#7 條件式 merge」（對象 #7）\n## 授權補充\n無。\n",
            "沒有標記": "## 授權\n使用者原話：「#7 條件式 merge」（對象 #7）\n",
            "標記是別的 issue": "## 授權\n使用者原話：「#7 條件式 merge」（對象 #7）\n條件式 merge：#8\n",
            "兩行標記": "## 授權\n使用者原話：「#7 條件式 merge」（對象 #7）\n條件式 merge：#7\n條件式 merge：#7\n",
            "只有標記沒有原話": "## 授權\n條件式 merge：#7\n",
            "合格引用後又改口": "## 授權\n使用者原話：「#7 條件式 merge」（對象 #7）\n使用者原話：「#7 先不要條件式 merge」（對象 #7）\n條件式 merge：#7\n",
            "一句講兩個 issue": "## 授權\n使用者原話：「#93 跟 #7 都可以開 PR，#93 條件式 merge」（對象 #7）\n條件式 merge：#7\n",
            "沒": "## 授權\n使用者原話：「#7 還沒要條件式 merge」（對象 #7）\n條件式 merge：#7\n",
            "問句": "## 授權\n使用者原話：「#7 可以條件式 merge 嗎」（對象 #7）\n條件式 merge：#7\n",
            "等我看過": "## 授權\n使用者原話：「#7 等我看過再條件式 merge」（對象 #7）\n條件式 merge：#7\n",
            "英文否定": "## 授權\n使用者原話：「#7 do NOT 條件式 merge」（對象 #7）\n條件式 merge：#7\n",
            "其他行提到": "## 授權\n使用者原話：「#7 條件式 merge」（對象 #7）\n條件式 merge：#7\n條件式 merge 暫不適用發版\n",
            "子標題下才出現": "## 授權\n無。\n### 背景\n使用者原話：「#7 條件式 merge」（對象 #7）\n",
            "只有預設授權句": "## 授權\n預設授權：push feature branch、開 PR\n",
            "預設授權句加原話但沒標記": "## 授權\n預設授權：push feature branch、開 PR\n使用者原話：「#7 條件式 merge」（對象 #7）\n",
        }
        for name, text in cases.items():
            with self.subTest(name):
                self.brief.write_text(text, encoding="utf-8")
                got, out = self.run_gate(world())
                self.assertEqual(got, 1, out)
                self.assertIn("ASK  授權", out)

    def test_brief_legit_shapes_pass(self):
        q = "使用者原話：「#7 條件式 merge」（對象 #7）\n條件式 merge：#7\n"
        cases = {
            "fence 裡有範本": "```\n## 授權\n無。\n```\n## 授權\n" + q,
            "H1 標題含授權字樣": "# Brief：#7 merge 條件式授權\n## 授權\n" + q,
            "內文行以 #7 開頭": "## 授權\n#7 的授權如下\n" + q,
            "預設授權句在前": "## 授權\n預設授權：push feature branch、開 PR\n" + q,
        }
        for name, text in cases.items():
            with self.subTest(name):
                self.brief.write_text(text, encoding="utf-8")
                got, out = self.run_gate(world())
                self.assertEqual(got, 0, out)

    def test_all_skipped_ask(self):
        w = world(runs=[{"name": "ci", "status": "completed", "conclusion": "skipped", "completed_at": DONE_AT}])
        self.assert_verdict(w, 1, "全部是 skipped／neutral")

    def test_truncated_lists_ask(self):
        self.assert_verdict(world(comments=[{"user": {"login": "me"}}] * 100), 1, "沒讀完")
        self.assert_verdict(world(statuses=[{"context": "s", "state": "success", "updated_at": DONE_AT}], status_total=2), 1, "沒讀完")

    def test_help_exit_3(self):
        with mock.patch.object(sys, "argv", ["merge-gate.py", "-h"]), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(mg.main(), 3)

    def test_unexpected_shape_exit_3(self):
        (self.wt / ".worktrees" / "result.json").write_text("[]", encoding="utf-8")
        argv = ["merge-gate.py", "--repo", REPO, "--pr", "7", "--brief", str(self.brief), "--risk", "general", "--worktree", str(self.wt)]
        with mock.patch.object(mg, "gh_json", fake_gh(world())), mock.patch.object(sys, "argv", argv), \
                contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(mg.main(), 3)

    # 其餘條件
    def test_org_repo_ask(self):
        self.assert_verdict(world(owner={"login": "acme", "type": "Organization"}), 1, "ASK  個人 repo：owner acme（Organization）")

    def test_other_users_repo_ask(self):
        self.assert_verdict(world(owner={"login": "bob", "type": "User"}), 1, "ASK  個人 repo：owner bob（User）")

    def test_no_ci_ask(self):
        self.assert_verdict(world(runs=[]), 1, "沒有任何 check run 或 commit status，判不出 CI 綠")

    def test_failed_check_ask(self):
        w = world(runs=[{"name": "ci", "status": "completed", "conclusion": "failure", "completed_at": DONE_AT}])
        self.assert_verdict(w, 1, "ASK  CI：未通過：ci=failure")

    def test_commit_status_pending_wait_and_failure_ask(self):
        self.assert_verdict(world(statuses=[{"context": "ext", "state": "pending", "updated_at": DONE_AT}]), 2, "還在跑：ext")
        self.assert_verdict(world(statuses=[{"context": "ext", "state": "failure", "updated_at": DONE_AT}]), 1, "未通過：ext=failure")

    def test_draft_or_closed_ask(self):
        self.assert_verdict(world(pr=dict(world()["pr"], draft=True)), 1, "ASK  PR 狀態")
        self.assert_verdict(world(pr=dict(world()["pr"], state="closed", merged=True)), 1, "ASK  PR 狀態")

    def test_verification_open_ask(self):
        self.set_verification(f"OPEN @{HEAD[:7]}；修正輪數 1")
        self.assert_verdict(world(), 1, "ASK  驗收：Verification 不是「CONVERGED|PROSE-ONLY")

    def test_bad_args_exit_3_not_wait(self):
        with mock.patch.object(sys, "argv", ["merge-gate.py", "--repo", REPO]), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(mg.main(), 3)

    def test_gh_failure_exit_3(self):
        def boom(args):
            raise RuntimeError("gh 壞了")
        argv = ["merge-gate.py", "--repo", REPO, "--pr", "7", "--brief", str(self.brief), "--risk", "general", "--worktree", str(self.wt)]
        with mock.patch.object(mg, "gh_json", boom), mock.patch.object(sys, "argv", argv), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(mg.main(), 3)


class Sha256MergeGateTest(MergeGateTest):
    """同一組 case 在 commit 是 64 碼的 SHA-256 repo 再跑一次（issue #184）。"""

    OBJECT_FORMAT = "sha256"

    def test_full_sha_merges(self):
        self.assertEqual(len(HEAD), 64)
        for sha in (HEAD, HEAD[:40], HEAD[:7]):
            with self.subTest(length=len(sha)):
                self.set_verification(f"CONVERGED @{sha}；修正輪數 0")
                self.assert_verdict(world(), 0, f"--match-head-commit {HEAD}")

    def test_other_lengths_and_characters_ask(self):
        for sha in (HEAD[:41], HEAD[:63], HEAD + "0", HEAD * 2, HEAD[:6], "A" * 64, "g" + HEAD[1:], HEAD + "+abcdef123456"):
            with self.subTest(sha):
                self.set_verification(f"CONVERGED @{sha}；修正輪數 0")
                self.assert_verdict(world(), 1, "ASK  驗收：Verification 不是")

    def test_full_sha_of_another_commit_asks(self):
        self.set_verification(f"CONVERGED @{'0' * 64}；修正輪數 0")
        self.assert_verdict(world(), 1, "驗收後的改動要重驗")


if __name__ == "__main__":
    unittest.main()
