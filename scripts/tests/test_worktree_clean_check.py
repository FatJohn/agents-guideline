"""scripts/worktree-clean-check.py 的測試。執行：python3 -m unittest scripts/tests/test_worktree_clean_check.py

用 tempfile 建真的 bare origin、repo 與 worktree；gh 以 patch `query_prs` 取代，閒置檢查的 process 形狀用
`idle_problems` 的純函式輸入，另有一組跑真的 lsof／ps。"""
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "worktree-clean-check.py"
spec = importlib.util.spec_from_file_location("worktree_clean_check", SCRIPT)
wcc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wcc)

GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
}


def git(path, *args):
    return subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True, text=True).stdout.strip()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(os.path.realpath(self.tmp.name))
        env = mock.patch.dict(os.environ, GIT_ENV)
        env.start()
        self.addCleanup(env.stop)
        idle = mock.patch.object(wcc, "check_idle", return_value=[])
        idle.start()
        self.addCleanup(idle.stop)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.root / "o.git")], check=True)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "remote", "add", "origin", str(self.root / "o.git"))
        (self.repo / ".git" / "info" / "exclude").write_text(".worktrees/\n*.env\nnode_modules/\n")
        (self.repo / "a.txt").write_text("a\n")
        (self.repo / "old.txt").write_text("old\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "base")
        git(self.repo, "push", "-q", "origin", "main")
        self.base = git(self.repo, "rev-parse", "HEAD")
        self.wt = self.root / "wt"
        git(self.repo, "worktree", "add", "-q", "-b", "feat/x", str(self.wt), self.base)
        (self.wt / "new.txt").write_text("new\n")
        git(self.wt, "add", ".")
        with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": "2000-06-01T00:00:00Z"}):  # reflog 也記這個時間：result.md 一定比它新
            git(self.wt, "commit", "-qm", "feat")
        self.head = git(self.wt, "rev-parse", "HEAD")

    def rebase_merge(self):
        """把交付內容以新 SHA 放上 origin/main，回 merge commit SHA。"""
        with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": "2001-01-01T00:00:00Z"}):  # 同一秒的 cherry-pick 會得到相同 SHA
            git(self.repo, "cherry-pick", self.head)
        git(self.repo, "push", "-q", "origin", "main")
        return git(self.repo, "rev-parse", "HEAD")

    def merge_commit(self):
        git(self.repo, "merge", "-q", "--no-ff", "-m", "m", "feat/x")
        git(self.repo, "push", "-q", "origin", "main")
        return git(self.repo, "rev-parse", "HEAD")

    def write(self, merged, **over):
        f = {"Status": "merged", "Pending": "無", "Blocker": "無", "Base": self.base, "Cand": self.head,
             "Dirty": "0", "Worktree": str(self.wt), "Branch": "feat/x", "Keep": "無", "extra": ""}
        f.update(over)
        d = self.wt / ".worktrees"
        d.mkdir(exist_ok=True)
        (d / "result.md").write_text(
            f"Issue: 1\nStatus: {f['Status']}\nWorktree: {f['Worktree']}    Branch: {f['Branch']}\n"
            f"Base SHA: {f['Base']}    Candidate SHA: {f['Cand']}    Dirty: {f['Dirty']}\n"
            f"Files changed: new.txt\n" + (f"Keep ignored: {f['Keep']}\n" if f["Keep"] is not None else "") +
            "Verification: CONVERGED @x\nPR / CI: x\nCross-issue risk: 無\n"
            f"Pending authorization: {f['Pending']}\nBlocker: {f['Blocker']}\nMerged: {merged}\n" + f["extra"],
            encoding="utf-8")
        later = time.time() + 2  # 比 worktree 最後一筆 reflog（只記到秒）晚，不受測試跑多快影響
        os.utime(d / "result.md", (later, later))

    def write_json(self, raw=None, **over):
        """result.json（issue #127）；over 的值為 None 時拿掉那個 key，raw 直接寫進檔。"""
        doc = {"Issue": "1", "Status": "done", "Worktree": str(self.wt), "Files changed": "new.txt", "Keep ignored": "無",
               "Verification": "CONVERGED @x", "PR / CI": "x", "Cross-issue risk": "無", "Pending authorization": "無",
               "Blocker": "無", "Open questions": "無", "Scratch copies": "無", "Notes": ""}
        doc.update(over)
        d = self.wt / ".worktrees"
        d.mkdir(exist_ok=True)
        text = raw if raw is not None else json.dumps({k: v for k, v in doc.items() if v is not None}, ensure_ascii=False)
        (d / "result.json").write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
        later = time.time() + 2
        os.utime(d / "result.json", (later, later))

    def check(self, merged, authorized=False, **pr_over):
        files = git(self.wt, "diff", "--name-only", self.base, self.head).splitlines()
        files = [f.strip('"') for f in files]
        pr = {"number": 1, "state": "MERGED", "headRefOid": self.head, "baseRefName": "main", "baseRefOid": self.base,
              "mergeCommit": {"oid": merged}, "mergedAt": "2001-01-01T00:00:00Z", "url": "u",
              "files": [{"path": f} for f in files], "changedFiles": len(files)}
        pr.update(pr_over)
        with mock.patch.object(wcc, "query_prs", return_value=[pr]):
            return wcc.evaluate(str(self.repo), str(self.wt), authorized=authorized)[0]


class Delivery(Base):
    def test_rebase_merge_passes(self):
        m = self.rebase_merge()
        self.write(m)
        self.assertEqual(self.check(m), [])

    def test_merge_commit_passes(self):
        m = self.merge_commit()
        self.write(m)
        self.assertEqual(self.check(m), [])

    def test_merge_commit_then_revert_is_blocked(self):
        m = self.merge_commit()
        git(self.repo, "rm", "-q", "new.txt")
        git(self.repo, "commit", "-qm", "revert")
        git(self.repo, "push", "-q", "origin", "main")
        self.write(m)
        self.assertTrue(any("交付內容" in p for p in self.check(m)))

    def test_fast_forward_then_base_deletes_file_is_blocked(self):
        git(self.repo, "merge", "-q", "--ff-only", "feat/x")
        git(self.repo, "rm", "-q", "new.txt")
        git(self.repo, "commit", "-qm", "del")
        git(self.repo, "push", "-q", "origin", "main")
        self.write(self.head)
        self.assertTrue(any("交付內容" in p for p in self.check(self.head)))

    def test_base_advanced_over_same_file_passes(self):
        """issue #141：兩個 PR 先後改同一個檔，先 merge 的那個的交付已在 base 的歷史上。"""
        m = self.rebase_merge()
        (self.repo / "new.txt").write_text("changed\n")
        git(self.repo, "commit", "-qam", "later")
        git(self.repo, "push", "-q", "origin", "main")
        self.write(m)
        self.assertEqual(self.check(m), [])

    def test_base_reverts_modified_file_is_blocked(self):
        """base 把這個 branch 改過的檔改回 branch 之前的內容：當成撤回，照擋並說出下一步。"""
        (self.wt / "a.txt").write_text("a2\n")
        git(self.wt, "commit", "-qam", "edit a")
        self.head = git(self.wt, "rev-parse", "HEAD")
        m = self.merge_commit()
        (self.repo / "a.txt").write_text("a\n")
        git(self.repo, "commit", "-qam", "revert a")
        git(self.repo, "push", "-q", "origin", "main")
        self.write(m)
        problems = self.check(m)
        self.assertTrue(any("交付內容" in p and "a.txt" in p and "撤回" in p for p in problems), problems)
        self.assertFalse(any("new.txt" in p for p in problems), problems)

    def test_squash_over_concurrent_base_change_is_blocked(self):
        """squash merge 時 base 已改過同一個檔（merge commit 的內容不等於 HEAD），之後 base 又改：只比物件證明不了 HEAD 的
        改動都在 merge commit 裡，照擋（2026-12-11 使用者決定不模擬 merge）。"""
        (self.wt / "old.txt").write_text("old\nwt\n")
        git(self.wt, "commit", "-qam", "wt edit")
        self.head = git(self.wt, "rev-parse", "HEAD")
        (self.repo / "old.txt").write_text("base\nold\n")
        git(self.repo, "commit", "-qam", "concurrent")
        (self.repo / "old.txt").write_text("base\nold\nwt\n")
        (self.repo / "new.txt").write_text("new\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "squash")
        m = git(self.repo, "rev-parse", "HEAD")
        (self.repo / "new.txt").write_text("later\n")
        git(self.repo, "commit", "-qam", "later")
        git(self.repo, "push", "-q", "origin", "main")
        self.assert_blocked(m, "merge commit 裡")

    def test_merge_commit_missing_head_change_is_blocked(self):
        """gh 回的 merge commit 不含 HEAD 的改動、merge 起來也沒衝突（只信 read-back 會放行）：照擋。"""
        (self.wt / "a.txt").write_text("a2\n")
        git(self.wt, "commit", "-qam", "edit a")
        self.head = git(self.wt, "rev-parse", "HEAD")
        (self.repo / "other.txt").write_text("o\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "unrelated")
        m = git(self.repo, "rev-parse", "HEAD")
        (self.repo / "a.txt").write_text("a3\n")
        (self.repo / "new.txt").write_text("new\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "later")
        git(self.repo, "push", "-q", "origin", "main")
        self.write(m)
        problems = self.check(m)
        self.assertTrue(any("交付內容" in p and "a.txt" in p and "merge commit 裡" in p for p in problems), problems)

    def test_merge_commit_conflicting_with_head_is_blocked(self):
        """merge commit 與 HEAD 對同一個檔有衝突：證明不了 HEAD 的改動都在裡面，照擋。"""
        (self.repo / "new.txt").write_text("other\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "unrelated new.txt")
        git(self.repo, "push", "-q", "origin", "main")
        m = git(self.repo, "rev-parse", "HEAD")
        self.write(m)
        problems = self.check(m)
        self.assertTrue(any("交付內容" in p and "merge commit 裡" in p for p in problems), problems)

    def commit_wt(self, msg="wt"):
        git(self.wt, "add", "-A")
        git(self.wt, "commit", "-qm", msg)
        self.head = git(self.wt, "rev-parse", "HEAD")

    def commit_repo(self, msg, push=False):
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", msg)
        if push:
            git(self.repo, "push", "-q", "origin", "main")
        return git(self.repo, "rev-parse", "HEAD")

    def restart_from(self, files):
        """base 先放上 files，worktree 重設到它：之後的交付只有測試自己改的檔。"""
        for name, body in files.items():
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / name).write_bytes(body) if isinstance(body, bytes) else (self.repo / name).write_text(body)
        self.base = self.commit_repo("setup", push=True)
        git(self.wt, "reset", "-q", "--hard", self.base)

    def assert_blocked(self, m, needle="交付內容", **pr_over):
        self.write(m)
        for auth in (False, True):
            problems = self.check(m, authorized=auth, **pr_over)
            self.assertTrue(any(needle in p for p in problems), (auth, problems))

    def test_changelog_adjacent_line_after_merge_passes(self):
        """先 merge 的 PR 在清單頂端加一行，之後的 PR 緊貼著再加一行：直接 merge 進 origin 會衝突，這裡照放行。"""
        self.restart_from({"C.md": "# C\n\n- a\n- b\n"})
        (self.wt / "C.md").write_text("# C\n\n- X\n- a\n- b\n")
        self.commit_wt()
        m = self.merge_commit()
        (self.repo / "C.md").write_text("# C\n\n- Y\n- X\n- a\n- b\n")
        self.commit_repo("later", push=True)
        self.write(m)
        self.assertEqual(self.check(m), [])
        self.assertEqual(self.check(m, authorized=True), [])

    def test_mode_change_missing_from_merge_commit_is_blocked(self):
        """HEAD 把檔設成可執行，merge commit 內容相同但沒帶 mode，之後 base 又改：只比 oid 會放行，要連 mode 一起比。"""
        self.restart_from({})
        os.chmod(self.wt / "a.txt", 0o755)
        self.commit_wt()
        m = self.commit_repo("merge without mode")
        (self.repo / "a.txt").write_text("a\nlater\n")
        self.commit_repo("later", push=True)
        self.assert_blocked(m, "merge commit 裡")

    def test_mode_change_delivered_passes(self):
        """HEAD 只把檔設成可執行，merge commit 帶了 mode，之後 base 又改內容：照放行（mode 也算這個 branch 的改動）。"""
        self.restart_from({})
        os.chmod(self.wt / "a.txt", 0o755)
        self.commit_wt()
        m = self.merge_commit()
        (self.repo / "a.txt").write_text("a\nlater\n")
        self.commit_repo("later", push=True)
        self.write(m)
        self.assertEqual(self.check(m), [])

    def test_ls_tree_unreadable_is_blocked(self):
        """ls-tree 失敗或輸出讀不懂：整批擋。只壞在 base（交付清單的起點）那次最危險：當成空的就看不出 base 把檔改回去了。"""
        self.restart_from({})
        (self.wt / "a.txt").write_text("a2\n")
        self.commit_wt()
        m = self.merge_commit()
        (self.repo / "a.txt").write_text("a\n")
        self.commit_repo("revert a", push=True)
        self.assert_blocked(m, "撤回")
        real = wcc.git_paths
        for label, fake in (("rc", (128, "")), ("garbage", (0, "garbage\0"))):
            with self.subTest(label), mock.patch.object(
                    wcc, "git_paths", side_effect=lambda path, *a, fake=fake: fake if a[:1] == ("ls-tree",) and self.base in a
                    else real(path, *a)):
                self.assert_blocked(m, "merge commit 裡")

    def test_merge_conflict_without_markers_is_blocked(self):
        """merge commit 不含 HEAD 的改動：binary、`-merge` 屬性、modify/delete（對抗性探測 P3／P4／P6）。"""
        cases = {
            "binary": ({"b.bin": b"\x00v1\x00\n"}, lambda: (self.wt / "b.bin").write_bytes(b"\x00WT\x00\n"),
                       lambda: (self.repo / "b.bin").write_bytes(b"\x00OTHER\x00\n")),
            "-merge": ({".gitattributes": "*.lock -merge\n", "x.lock": "v1\n"}, lambda: (self.wt / "x.lock").write_text("WT\n"),
                       lambda: (self.repo / "x.lock").write_text("other\n")),
            "delete/modify": ({}, lambda: git(self.wt, "rm", "-q", "a.txt"),
                              lambda: (self.repo / "a.txt").write_text("a\nkept and modified\n")),
        }
        for name, (files, wt_edit, merge_edit) in cases.items():
            with self.subTest(name):
                self.setUp()
                self.restart_from(files)
                wt_edit()
                self.commit_wt()
                merge_edit()
                m = self.commit_repo("gh says this is the merge")
                (self.repo / "z.txt").write_text("z\n")
                self.commit_repo("later", push=True)
                self.assert_blocked(m, "merge commit 裡")

    def test_rename_in_merge_commit_is_blocked(self):
        """merge commit 把 HEAD 改過的檔（或它的目錄）更名、內容不含 HEAD 的改動（對抗性探測 P2／P2b）。"""
        body = "".join(f"line {i}\n" for i in range(30))
        for src, dst, mv in (("big.txt", "moved.txt", ("big.txt", "moved.txt")), ("d/k.txt", "e/k.txt", ("d", "e"))):
            with self.subTest(src):
                self.setUp()
                self.restart_from({src: body, "d/k2.txt": body + "2\n"})
                (self.wt / src).write_text(body + "WT WORK\n")
                self.commit_wt()
                git(self.repo, "mv", *mv)
                m = self.commit_repo("gh says merge; renamed, no WT WORK", push=True)
                self.assertNotIn("WT WORK", git(self.repo, "show", f"origin/main:{dst}"))
                self.assert_blocked(m, "merge commit 裡")

    def test_pr_file_not_changed_by_head_is_blocked(self):
        """gh 的 files 列了 HEAD 沒改過的檔，base 之後又改了它：不是這個 branch 的交付，判不出是誰的改動，照擋。"""
        m = self.merge_commit()
        (self.repo / "old.txt").write_text("changed\n")
        self.commit_repo("later", push=True)
        self.write(m)
        files = [{"path": "new.txt"}, {"path": "old.txt"}]
        for auth in (False, True):
            problems = self.check(m, authorized=auth, files=files, changedFiles=2)
            self.assertTrue(any("交付內容" in p and "old.txt" in p and "不是這個 branch 改的檔" in p for p in problems), (auth, problems))

    def test_two_parent_merge_over_concurrent_base_change_passes(self):
        """兩親 merge 在同檔不同區段保留兩邊的修改時，應證明完整交付並放行。"""
        self.restart_from({"C.md": "# C\n\n- a\n- b\n"})
        (self.wt / "C.md").write_text("# C\n\n- X\n- a\n- b\n")
        self.commit_wt()
        (self.repo / "C.md").write_text("# C\n\n- a\n- b\n- tail\n")
        b1 = self.commit_repo("concurrent")
        m = self.merge_commit()
        self.assertEqual(git(self.repo, "merge-tree", "--write-tree", b1, self.head),
                         git(self.repo, "rev-parse", f"{m}^{{tree}}"))
        self.write(m)
        for authorized in (False, True):
            with self.subTest(authorized=authorized):
                self.assertEqual(self.check(m, authorized=authorized, baseRefOid=b1), [])

    def test_two_parent_merge_with_missing_feature_change_blocks(self):
        """實際 merge commit 漏掉 feature 的非衝突區段時，不能只因它有兩親就放行。"""
        self.restart_from({"C.md": "# C\n\n- a\n- b\n"})
        (self.wt / "C.md").write_text("# C\n\n- X\n- a\n- b\n")
        self.commit_wt()
        (self.repo / "C.md").write_text("# C\n\n- a\n- b\n- tail\n")
        b1 = self.commit_repo("concurrent")
        git(self.repo, "merge", "-q", "--no-commit", "feat/x")
        (self.repo / "C.md").write_text("# C\n\n- a\n- b\n- tail\n")
        git(self.repo, "add", "C.md")
        git(self.repo, "commit", "-qm", "manual merge drops feature")
        m = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "push", "-q", "origin", "main")
        self.assertNotEqual(git(self.repo, "merge-tree", "--write-tree", b1, self.head),
                            git(self.repo, "rev-parse", f"{m}^{{tree}}"))
        self.assert_blocked(m, "merge commit 裡", baseRefOid=b1)

    def test_conflict_resolution_that_drops_head_change_blocks(self):
        """衝突解決把 feature 的修改丟掉時，merge-tree 無法重建，應維持阻擋。"""
        self.restart_from({"C.md": "# C\n\n- base\n- keep\n"})
        (self.wt / "C.md").write_text("# C\n\n- feature\n- keep\n")
        self.commit_wt()
        (self.repo / "C.md").write_text("# C\n\n- other\n- keep\n")
        b1 = self.commit_repo("concurrent")
        merge = subprocess.run(["git", "-C", str(self.repo), "merge", "--no-commit", "feat/x"],
                               capture_output=True, text=True)
        self.assertNotEqual(merge.returncode, 0, merge.stdout + merge.stderr)
        (self.repo / "C.md").write_text("# C\n\n- other\n- keep\n")
        git(self.repo, "add", "C.md")
        git(self.repo, "commit", "-qm", "resolve conflict without feature")
        m = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "push", "-q", "origin", "main")
        self.assert_blocked(m, "merge commit 裡", baseRefOid=b1)

    def test_repo_merge_driver_cannot_hide_missing_feature_change(self):
        """原 repo 的 merge driver／info attributes 不能讓漏合的 merge tree 看起來完整。"""
        self.restart_from({"C.md": "# C\n\n- a\n- b\n"})
        (self.wt / "C.md").write_text("# C\n\n- X\n- a\n- b\n")
        self.commit_wt()
        (self.repo / "C.md").write_text("# C\n\n- a\n- b\n- tail\n")
        b1 = self.commit_repo("concurrent")
        git(self.repo, "merge", "-q", "--no-commit", "feat/x")
        (self.repo / "C.md").write_text("# C\n\n- a\n- b\n- tail\n")
        git(self.repo, "add", "C.md")
        git(self.repo, "commit", "-qm", "manual merge drops feature")
        m = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "push", "-q", "origin", "main")
        git(self.repo, "config", "merge.keep.driver", "true")
        (self.repo / ".git" / "info" / "attributes").write_text("C.md merge=keep\n")
        with tempfile.TemporaryDirectory() as template_text:
            template = Path(template_text)
            (template / "info").mkdir()
            (template / "info" / "attributes").write_text("C.md merge=keep\n")
            (template / "config").write_text('[merge "keep"]\n\tdriver = true\n')
            with mock.patch.dict(os.environ, {"GIT_TEMPLATE_DIR": str(template)}):
                self.assert_blocked(m, "merge commit 裡", baseRefOid=b1)
        attributes_blob = subprocess.run(
            ["git", "-C", str(self.repo), "hash-object", "-w", "--stdin"],
            input=b"C.md merge=ours\n", capture_output=True, check=True,
        ).stdout.decode().strip()
        attributes_tree = subprocess.run(
            ["git", "-C", str(self.repo), "mktree"],
            input=f"100644 blob {attributes_blob}\t.gitattributes\n".encode(),
            capture_output=True, check=True,
        ).stdout.decode().strip()
        with mock.patch.dict(os.environ, {"GIT_ATTR_SOURCE": attributes_tree}):
            self.assert_blocked(m, "merge commit 裡", baseRefOid=b1)

    def test_base_deletes_modified_file_is_blocked(self):
        """branch 改過的檔在 merge 後被 base 刪掉：交付已不在 base，當成撤回照擋（code-review 第 2 輪）。"""
        (self.wt / "a.txt").write_text("a2\n")
        self.commit_wt()
        m = self.merge_commit()
        git(self.repo, "rm", "-q", "a.txt")
        self.commit_repo("drop a", push=True)
        self.assert_blocked(m, "撤回")

    def test_git_config_cannot_hide_undelivered_change(self):
        """merge commit 不含 HEAD 的改動、之後 base 又改同一個檔：repo 設了會改寫 merge 或 diff 結果的設定也照擋（對抗性探測
        第 2～5 輪：ours driver、merge.default、merge.renormalize 加 clean filter、textconv、external diff）。HEAD 的 blob
        繞過 filter 寫入，屬性在 commit 之後才加，模擬 commit 當時還沒有這些設定。"""
        info = lambda line: (self.repo / ".git" / "info" / "attributes").write_text(line)
        cfg = lambda *kv: git(self.repo, "config", *kv)
        cases = {
            "ours driver": lambda: (cfg("merge.ours.driver", "true"), info("*.txt merge=ours\n")),
            "merge.default": lambda: (cfg("merge.keep.driver", "true"), cfg("merge.default", "keep")),
            "renormalize filter": lambda: (cfg("merge.renormalize", "true"), cfg("filter.strip.clean", "sed /^WORK/d"),
                                           cfg("filter.strip.smudge", "cat"), info("*.txt filter=strip\n")),
            "textconv": lambda: (cfg("diff.x.textconv", "sed /^WORK/d"), info("*.txt diff=x\n")),
            "external diff": lambda: (cfg("diff.external", "true"), cfg("diff.trustExitCode", "true")),
        }
        for label, setup in cases.items():
            with self.subTest(label):
                self.setUp()
                self.restart_from({"t.txt": "a\nb\nc\n"})
                oid = subprocess.run(["git", "-C", str(self.wt), "hash-object", "-w", "--no-filters", "--stdin"],
                                     input=b"a\nb\nWORK undelivered\nc\n", capture_output=True, check=True).stdout.decode().strip()
                git(self.wt, "update-index", "--cacheinfo", f"100644,{oid},t.txt")
                git(self.wt, "commit", "-qm", "work")
                git(self.wt, "checkout", "-q", "--", "t.txt")
                self.head = git(self.wt, "rev-parse", "HEAD")
                (self.repo / "t.txt").write_text("A\nb\nc\n")
                m = self.commit_repo("merge without head's change")
                (self.repo / "t.txt").write_text("A\nb\nc\nlater\n")
                self.commit_repo("later", push=True)
                t = os.path.getmtime(self.wt / "t.txt") - 100
                os.utime(self.wt / "t.txt", (t, t))
                subprocess.run(["git", "-C", str(self.wt), "update-index", "-q", "--refresh"], capture_output=True)
                setup()
                self.assertEqual(git(self.wt, "status", "--porcelain"), "")
                self.assert_blocked(m, "merge commit 裡")

    def submodule_bump(self, delivered):
        """issue #147：base 有 gitlink `sub` 與 `o.txt`，branch 把 `sub` 升版、`o.txt` 加一行，PR 的 merge commit 只帶進
        `o.txt`（delivered 時兩個都帶進）。回 merge commit SHA。"""
        old, new = self.base, self.head
        git(self.repo, "update-index", "--add", "--cacheinfo", f"160000,{old},sub")
        (self.repo / "sub").mkdir()
        self.restart_from({"o.txt": "o\n"})
        git(self.wt, "update-index", "--cacheinfo", f"160000,{new},sub")
        (self.wt / "o.txt").write_text("o\nwt\n")
        self.commit_wt()
        git(self.repo, "merge", "-q", "--no-ff", "--no-commit", "feat/x")
        if not delivered:
            git(self.repo, "update-index", "--cacheinfo", f"160000,{old},sub")
        git(self.repo, "commit", "-qm", "m")
        git(self.repo, "push", "-q", "origin", "main")
        return git(self.repo, "rev-parse", "HEAD")

    def test_undelivered_submodule_bump_is_blocked(self):
        """repo 設了 diff.ignoreSubmodules=all 也照擋，訊息列出 `sub`。"""
        for ignore in (None, "all"):
            with self.subTest(ignore=ignore):
                self.setUp()
                if ignore:
                    git(self.repo, "config", "diff.ignoreSubmodules", ignore)
                m = self.submodule_bump(delivered=False)
                self.assertEqual(git(self.wt, "status", "--porcelain", "--ignore-submodules=none"), "")
                self.assert_blocked(m, "sub")

    def test_delivered_submodule_bump_passes(self):
        for ignore in (None, "all"):
            with self.subTest(ignore=ignore):
                self.setUp()
                if ignore:
                    git(self.repo, "config", "diff.ignoreSubmodules", ignore)
                m = self.submodule_bump(delivered=True)
                self.write(m)
                for auth in (False, True):
                    self.assertEqual(self.check(m, authorized=auth), [], auth)

    def test_undecodable_filename_is_blocked(self):
        """issue #150：檔名含非 UTF-8 位元組（APFS 存不了，只放進 git 物件，所以直接判交付、不經工作區檢查），squash 只帶進
        `a.txt`。run() 解碼成 U+FFFD 後傳回 git 對不到那一筆：照擋。換成一般檔名的同一個形狀也擋。"""
        for name in (b"\xff.txt", b"x.txt"):
            with self.subTest(name=name):
                self.setUp()
                blob = lambda body: subprocess.run(["git", "-C", str(self.repo), "hash-object", "-w", "--stdin"], input=body,
                                                   capture_output=True, check=True).stdout.decode().strip()
                subprocess.run([b"git", b"-C", bytes(self.repo), b"update-index", b"--add", b"--cacheinfo",
                                b"100644," + blob(b"f\n").encode() + b"," + name], check=True)
                git(self.repo, "commit", "-qm", "setup")  # 不用 commit_repo：add -A 會把磁碟上沒有的這個檔移出 index
                git(self.repo, "push", "-q", "origin", "main")
                self.base = git(self.repo, "rev-parse", "HEAD")
                git(self.wt, "reset", "-q", self.base)
                (self.wt / "a.txt").write_text("a2\n")
                git(self.wt, "add", "a.txt")
                subprocess.run([b"git", b"-C", bytes(self.wt), b"update-index", b"--cacheinfo",
                                b"100644," + blob(b"f2\n").encode() + b"," + name], check=True)
                git(self.wt, "commit", "-qm", "work")
                self.head = git(self.wt, "rev-parse", "HEAD")
                (self.repo / "a.txt").write_text("a2\n")
                git(self.repo, "commit", "-qm", "squash", "a.txt")
                git(self.repo, "push", "-q", "origin", "main")
                m = git(self.repo, "rev-parse", "HEAD")
                pr = {"number": 1, "state": "MERGED", "headRefOid": self.head, "baseRefName": "main", "baseRefOid": self.base,
                      "mergeCommit": {"oid": m}, "url": "u", "changedFiles": 2,
                      "files": [{"path": "a.txt"}, {"path": name.decode("utf-8", "replace")}]}
                with mock.patch.object(wcc, "query_prs", return_value=[pr]):
                    problems = wcc.branch_delivery(str(self.repo), str(self.wt), "feat/x", self.head)
                self.assertTrue(any("交付" in p for p in problems), problems)

    def test_undecodable_filename_without_matching_pr_is_blocked(self):
        """issue #150：沒有 head 等於 HEAD 的 MERGED PR 時，以前 MERGED 的 PR 的檔名解不開也照擋。"""
        pr = {"number": 2, "state": "MERGED", "headRefOid": "0" * 40, "baseRefName": "main", "changedFiles": 2,
              "files": [{"path": "a.txt"}, {"path": "\ufffd.txt"}]}
        problems = wcc.head_in_default_base(str(self.repo), str(self.wt), self.base, [pr], True)
        self.assertTrue(any("解不開" in p for p in problems), problems)

    def test_previous_pr_of_same_branch_reverted_is_blocked(self):
        """同 branch 的舊 PR（squash 後 branch 重設到 merge commit）改過的檔被 base revert，新 PR 也改過同一個檔：舊 PR 的改動
        不在新 PR 的 merge commit 裡，證明不了它還在（對抗性探測 P10）。"""
        git(self.wt, "rm", "-q", "new.txt")
        (self.wt / "a.txt").write_text("pr1 line\na\n")
        self.commit_wt()
        h1 = self.head
        (self.repo / "a.txt").write_text("pr1 line\na\n")
        s1 = self.commit_repo("S1", push=True)
        git(self.wt, "reset", "-q", "--hard", s1)
        (self.wt / "a.txt").write_text("pr1 line\na\npr2 line\n")
        self.commit_wt()
        (self.repo / "a.txt").write_text("pr1 line\na\npr2 line\n")
        s2 = self.commit_repo("S2")
        git(self.repo, "revert", "--no-edit", s1)
        git(self.repo, "push", "-q", "origin", "main")
        self.assertEqual(git(self.repo, "show", "origin/main:a.txt"), "a\npr2 line")
        pr = lambda n, h, b, m: {"number": n, "state": "MERGED", "headRefOid": h, "baseRefName": "main", "baseRefOid": b,
                                 "mergeCommit": {"oid": m}, "url": "u", "files": [{"path": "a.txt"}], "changedFiles": 1}
        self.write(s2)
        with mock.patch.object(wcc, "query_prs", return_value=[pr(1, h1, self.base, s1), pr(2, self.head, s1, s2)]):
            for auth in (False, True):
                problems = wcc.evaluate(str(self.repo), str(self.wt), authorized=auth)[0]
                self.assertTrue(any("交付內容" in p and "a.txt" in p for p in problems), (auth, problems))

    def test_base_advanced_elsewhere_passes(self):
        m = self.rebase_merge()
        (self.repo / "other.txt").write_text("o\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "later")
        git(self.repo, "push", "-q", "origin", "main")
        self.write(m)
        self.assertEqual(self.check(m), [])

    def test_rename_with_old_path_still_on_base_is_blocked(self):
        git(self.wt, "mv", "old.txt", "renamed.txt")
        git(self.wt, "commit", "-qm", "mv")
        self.head = git(self.wt, "rev-parse", "HEAD")
        git(self.repo, "cherry-pick", git(self.wt, "rev-parse", "HEAD~1"))
        (self.repo / "renamed.txt").write_text("old\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "partial")
        git(self.repo, "push", "-q", "origin", "main")
        m = git(self.repo, "rev-parse", "HEAD")
        self.write(m)
        self.assertTrue(any("old.txt" in p for p in self.check(m)))

    def test_pathspec_magic_filename_is_literal(self):
        (self.wt / ":weird").write_text("w\n")
        git(self.wt, "add", "--", ":(literal):weird")
        git(self.wt, "commit", "-qm", "w")
        self.head = git(self.wt, "rev-parse", "HEAD")
        self.write(self.base)  # 內容根本沒進 base
        m = self.base
        self.assertTrue(any("交付內容" in p for p in self.check(m)))

    def test_empty_pr_files_is_blocked(self):
        m = self.rebase_merge()
        self.write(m)
        self.assertTrue(any("檔案清單" in p for p in self.check(m, files=[], changedFiles=0)))

    def test_truncated_pr_files_is_blocked(self):
        m = self.rebase_merge()
        self.write(m)
        self.assertTrue(any("檔案清單" in p for p in self.check(m, changedFiles=101)))

    def test_self_reported_base_cannot_shrink_delivery(self):
        (self.wt / "second.txt").write_text("2\n")
        git(self.wt, "add", ".")
        git(self.wt, "commit", "-qm", "second")
        self.head = git(self.wt, "rev-parse", "HEAD")
        git(self.repo, "merge", "-q", "--ff-only", "feat/x")
        git(self.repo, "rm", "-q", "new.txt")  # 第一個 commit 的檔被 base 刪掉
        git(self.repo, "commit", "-qm", "del")
        git(self.repo, "push", "-q", "origin", "main")
        self.write(self.head, Base=git(self.wt, "rev-parse", "HEAD~1"))
        self.assertTrue(any("new.txt" in p for p in self.check(self.head)))

    def test_base_field_cannot_shrink_delivery_list(self):
        """Base SHA 自報成 branch 上較新的 commit 也縮不掉交付清單：起點由 HEAD 與 PR baseRefOid 的 merge-base 算，
        更名前的舊路徑（gh 的 files 不列）仍在清單裡，base 之後把它加回來就擋。"""
        git(self.wt, "mv", "old.txt", "renamed.txt")
        git(self.wt, "commit", "-qm", "mv")
        after_mv = git(self.wt, "rev-parse", "HEAD")
        (self.wt / "second.txt").write_text("2\n")
        git(self.wt, "add", ".")
        git(self.wt, "commit", "-qm", "second")
        self.head = git(self.wt, "rev-parse", "HEAD")
        m = self.merge_commit()
        (self.repo / "old.txt").write_text("old\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "re-add")
        git(self.repo, "push", "-q", "origin", "main")
        self.write(m, Base=after_mv)
        files = [{"path": p} for p in ("new.txt", "renamed.txt", "second.txt")]
        self.assertTrue(any("交付內容" in p and "old.txt" in p for p in self.check(m, files=files, changedFiles=3)))

    def test_earlier_pr_reverted_then_second_pr_merged_is_blocked(self):
        """同 branch 的 PR#1 以 merge commit 合併後在 base 被 revert，PR#2 再合併：PR#2 的 baseRefOid 已含 C1，
        起點要把每個 MERGED PR 的 baseRefOid 都算進去，C1 的 new.txt 才會在交付清單裡。"""
        m1 = self.merge_commit()
        git(self.repo, "revert", "-m", "1", "--no-edit", m1)
        git(self.repo, "push", "-q", "origin", "main")
        reverted = git(self.repo, "rev-parse", "HEAD")
        first = self.head
        (self.wt / "new2.txt").write_text("2\n")
        git(self.wt, "add", ".")
        git(self.wt, "commit", "-qm", "second")
        self.head = git(self.wt, "rev-parse", "HEAD")
        m2 = self.rebase_merge()
        self.write(m2)
        pr1 = {"number": 1, "state": "MERGED", "headRefOid": first, "baseRefName": "main", "baseRefOid": self.base,
               "mergeCommit": {"oid": m1}, "mergedAt": "2001-01-01T00:00:00Z", "url": "u",
               "files": [{"path": "new.txt"}], "changedFiles": 1}
        pr2 = {**pr1, "number": 2, "headRefOid": self.head, "baseRefOid": reverted, "mergeCommit": {"oid": m2},
               "files": [{"path": "new2.txt"}]}
        with mock.patch.object(wcc, "query_prs", return_value=[pr2, pr1]):
            problems = wcc.evaluate(str(self.repo), str(self.wt))[0]
        self.assertTrue(any("交付內容" in p and "new.txt" in p for p in problems), problems)

    def test_earlier_pr_not_on_head_history_is_not_a_start(self):
        """同名 branch 以前的 PR（head 不在 HEAD 歷史上、base 本機也沒有）不影響起點。"""
        m = self.rebase_merge()
        self.write(m)
        old = {"number": 0, "state": "MERGED", "headRefOid": "e" * 40, "baseRefOid": "d" * 40, "baseRefName": "main",
               "files": [{"path": "a.txt"}], "changedFiles": 1}  # 只比對它的 files，base 本機沒有也不影響起點
        files = [{"path": "new.txt"}]
        pr = {"number": 1, "state": "MERGED", "headRefOid": self.head, "baseRefName": "main", "baseRefOid": self.base,
              "mergeCommit": {"oid": m}, "mergedAt": "2001-01-01T00:00:00Z", "url": "u", "files": files, "changedFiles": 1}
        with mock.patch.object(wcc, "query_prs", return_value=[pr, old]):
            self.assertEqual(wcc.evaluate(str(self.repo), str(self.wt))[0], [])

    def test_squash_merged_pr_reverted_after_reset_round_is_blocked(self):
        """PR#1 squash merge 成 S1；worktree 重設到 origin/main 做第二輪（PR#2 base=S1）也 merge；之後 base 把 S1 revert。
        PR#1 的 head 不在 HEAD 歷史上、不算進起點，但它的 files 仍要比對（第三輪對抗性探測）。"""
        first = self.head
        git(self.repo, "merge", "-q", "--squash", "feat/x")
        git(self.repo, "commit", "-qm", "squash 1")
        git(self.repo, "push", "-q", "origin", "main")
        s1 = git(self.repo, "rev-parse", "HEAD")
        git(self.wt, "fetch", "-q", "origin")
        git(self.wt, "reset", "-q", "--hard", "origin/main")
        (self.wt / "new2.txt").write_text("2\n")
        git(self.wt, "add", ".")
        git(self.wt, "commit", "-qm", "second")
        self.head = git(self.wt, "rev-parse", "HEAD")
        m2 = self.rebase_merge()
        git(self.repo, "revert", "--no-edit", s1)
        git(self.repo, "push", "-q", "origin", "main")
        self.write(m2)
        pr1 = {"number": 1, "state": "MERGED", "headRefOid": first, "baseRefName": "main", "baseRefOid": self.base,
               "mergeCommit": {"oid": s1}, "mergedAt": "2001-01-01T00:00:00Z", "url": "u",
               "files": [{"path": "new.txt"}], "changedFiles": 1}
        pr2 = {**pr1, "number": 2, "headRefOid": self.head, "baseRefOid": s1, "mergeCommit": {"oid": m2},
               "files": [{"path": "new2.txt"}]}
        with mock.patch.object(wcc, "query_prs", return_value=[pr2, pr1]):
            problems = wcc.evaluate(str(self.repo), str(self.wt))[0]
        self.assertTrue(any("交付內容" in p and "new.txt" in p for p in problems), problems)
        with mock.patch.object(wcc, "query_prs", return_value=[pr2, {**pr1, "changedFiles": 2}]):
            self.assertTrue(any("PR #1 的檔案清單" in p for p in wcc.evaluate(str(self.repo), str(self.wt))[0]))

    def test_gh_query_asks_for_pr_limit(self):
        seen = []
        with mock.patch.object(wcc, "run", side_effect=lambda cmd, cwd=None: (seen.append(cmd), (0, "[]"))[1]), \
                mock.patch.object(wcc, "git", return_value=(0, "git@github.com:o/r.git")):
            wcc.query_prs("/r", "feat/x")
        gh = next(c for c in seen if c[0] == "gh")
        self.assertEqual(gh[gh.index("--limit") + 1], str(wcc.PR_LIMIT))

    def test_pr_list_at_limit_is_blocked(self):
        m = self.rebase_merge()
        self.write(m)
        closed = [{"number": n, "state": "CLOSED", "headRefOid": "e" * 40} for n in range(2, wcc.PR_LIMIT + 1)]
        pr = {"number": 1, "state": "MERGED", "headRefOid": self.head, "baseRefName": "main", "baseRefOid": self.base,
              "mergeCommit": {"oid": m}, "mergedAt": "2001-01-01T00:00:00Z", "url": "u",
              "files": [{"path": "new.txt"}], "changedFiles": 1}
        with mock.patch.object(wcc, "query_prs", return_value=[pr, *closed]):
            self.assertTrue(any("截斷" in p for p in wcc.evaluate(str(self.repo), str(self.wt))[0]))
        with mock.patch.object(wcc, "query_prs", return_value=[pr, *closed[1:]]):
            self.assertEqual(wcc.evaluate(str(self.repo), str(self.wt))[0], [])

    def test_local_branch_named_origin_main_does_not_shadow(self):
        m = self.rebase_merge()
        git(self.repo, "rm", "-q", "new.txt")
        git(self.repo, "commit", "-qm", "revert")
        git(self.repo, "push", "-q", "origin", "main")
        git(self.repo, "branch", "origin/main", m)
        self.write(m)
        self.assertTrue(any("new.txt" in p for p in self.check(m)))

    def test_narrow_refspec_still_sees_remote_revert(self):
        m = self.rebase_merge()
        git(self.repo, "config", "remote.origin.fetch", "+refs/heads/other:refs/remotes/origin/other")
        clone = self.root / "c"
        subprocess.run(["git", "clone", "-q", str(self.root / "o.git"), str(clone)], check=True)
        git(clone, "rm", "-q", "new.txt")
        git(clone, "commit", "-qm", "revert")
        git(clone, "push", "-q", "origin", "main")
        self.write(m)
        self.assertTrue(any("new.txt" in p for p in self.check(m)))

    def test_base_field_is_not_read(self):
        m = self.rebase_merge()
        for base in ("x", "HEAD~1", m, "origin/main（abc1234）"):
            with self.subTest(base):
                self.write(m, Base=base)
                self.assertEqual(self.check(m), [])

    def test_pr_head_differs_from_worktree_head_is_blocked(self):
        m = self.rebase_merge()
        self.write(m)
        self.assertTrue(self.check(m, headRefOid="f" * 40))

    def test_open_pr_is_blocked(self):
        m = self.rebase_merge()
        self.write(m)
        self.assertTrue(self.check(m, state="OPEN"))

    def test_merged_pr_plus_open_pr_is_blocked(self):
        m = self.rebase_merge()
        self.write(m)
        merged = {"number": 1, "state": "MERGED", "headRefOid": self.head, "baseRefName": "main",
                  "mergeCommit": {"oid": m}, "url": "u", "files": [{"path": "new.txt"}], "changedFiles": 1}
        with mock.patch.object(wcc, "query_prs", return_value=[{"number": 2, "state": "OPEN"}, merged]):
            self.assertTrue(any("OPEN" in p for p in wcc.evaluate(str(self.repo), str(self.wt))[0]))

    def test_pathspec_magic_filename_delivered_passes(self):
        (self.wt / ":weird").write_text("w\n")
        git(self.wt, "add", "--", ":(literal):weird")
        git(self.wt, "commit", "--amend", "-qm", "feat")
        self.head = git(self.wt, "rev-parse", "HEAD")
        m = self.rebase_merge()
        self.write(m)
        self.assertEqual(self.check(m), [])

    def test_glob_filename_does_not_match_other_files(self):
        (self.wt / "*.txt").write_text("g\n")
        git(self.wt, "add", "--", ":(literal)*.txt")
        git(self.wt, "commit", "--amend", "-qm", "feat")
        self.head = git(self.wt, "rev-parse", "HEAD")
        m = self.rebase_merge()
        (self.repo / "a.txt").write_text("later\n")  # 不在交付清單內；glob 展開才會比到
        git(self.repo, "commit", "-qam", "later")
        git(self.repo, "push", "-q", "origin", "main")
        self.write(m)
        self.assertEqual(self.check(m), [])

    def test_merged_field_is_not_read(self):
        m = self.rebase_merge()
        for merged in ("deadbeef", "—", "PR #1 已 merge"):
            with self.subTest(merged):
                self.write(merged)
                self.assertEqual(self.check(m), [])

    def test_merge_commit_not_on_base_is_blocked(self):
        self.rebase_merge()
        self.write(self.head)
        self.assertTrue(any("不在 origin/main" in p for p in self.check(self.head)))

    def test_gh_failure_is_blocked(self):
        m = self.rebase_merge()
        self.write(m)
        with mock.patch.object(wcc, "query_prs", return_value=None):
            self.assertTrue(any("PR 查不到" in p for p in wcc.evaluate(str(self.repo), str(self.wt))[0]))

    def test_fetch_failure_is_blocked(self):
        m = self.rebase_merge()
        self.write(m)
        git(self.repo, "remote", "set-url", "origin", str(self.root / "gone.git"))
        self.assertTrue(any("fetch" in p for p in self.check(m)))


class ResultFields(Base):
    def setUp(self):
        super().setUp()
        self.m = self.rebase_merge()

    def blocked(self, **over):
        self.write(self.m, **over)
        return self.check(self.m)

    def test_status_not_merged(self):
        self.assertTrue(self.blocked(Status="ready for authorization"))

    def test_pending_not_none(self):
        self.assertTrue(self.blocked(Pending="merge"))

    def test_new_template_with_notes_passes(self):
        """issue #124 的新模板：Open questions／Notes 在 Blocker 後面，多行與全形標點都不擋。"""
        self.assertEqual(self.blocked(Status="done", extra="Open questions: 無\nNotes: Q1 已由使用者決定不做。\n"
                                                           "  發版不在本票範圍（另開票）。\n"), [])

    def test_blocker_not_none(self):
        self.assertTrue(self.blocked(Blocker="x"))

    def test_candidate_field_is_not_read(self):
        for cand in ("1234567", "uncommitted", "PR1 abc1234（已 merge）"):
            with self.subTest(cand):
                self.assertEqual(self.blocked(Cand=cand), [])

    def test_dirty_field_is_not_read(self):
        for dirty in ("1", "", "乾淨"):
            with self.subTest(dirty):
                self.assertEqual(self.blocked(Dirty=dirty), [])

    def test_derived_lines_missing_pass(self):
        """模板裡可推導的那幾行整行缺（Branch、Base／Candidate／Dirty、Merged），Blocker 變成最後一行也不擋。"""
        d = self.wt / ".worktrees"
        d.mkdir(exist_ok=True)
        (d / "result.md").write_text(
            f"Issue: 1\nStatus: merged\nWorktree: {self.wt}\nFiles changed: new.txt\nKeep ignored: 無\n"
            "Verification: CONVERGED @x\nPR / CI: x\nCross-issue risk: 無\nPending authorization: 無\nBlocker: 無\n\n",
            encoding="utf-8")
        self.assertEqual(self.check(self.m), [])

    def test_blocker_last_line_with_trailing_note_blocked(self):
        d = self.wt / ".worktrees"
        d.mkdir(exist_ok=True)
        (d / "result.md").write_text(
            f"Issue: 1\nStatus: merged\nWorktree: {self.wt}\nFiles changed: new.txt\nKeep ignored: 無\n"
            "Verification: CONVERGED @x\nPR / CI: x\nCross-issue risk: 無\nPending authorization: 無\nBlocker: 無\n"
            "其實還在等 review\n", encoding="utf-8")
        self.assertTrue(any("Blocker 欄後面" in p for p in self.check(self.m)))

    def test_worktree_field_is_prefix_path(self):
        self.assertTrue(self.blocked(Worktree=str(self.wt) + "-x"))

    def test_branch_field_is_not_read(self):
        self.assertEqual(self.blocked(Branch="other"), [])

    def test_pending_continuation_line(self):
        self.write(self.m, Pending="無\nmerge PR #2")
        self.assertTrue(any("不是下一個欄位" in p for p in self.check(self.m)))

    def test_status_repeated(self):
        self.assertTrue(any("Status" in p for p in self.blocked(extra="Status: working\n")))

    def test_bullet_blocker_in_notes(self):
        self.assertTrue(any("Blocker" in p for p in self.blocked(extra="## 備註\n- Blocker: 等人\n")))

    def test_second_worktree_line(self):
        self.write(self.m, extra=f"Worktree: {self.root}/other\n")
        self.assertTrue(any("Worktree" in p for p in self.check(self.m)))

    def test_notes_without_field_names_pass(self):
        self.assertEqual(self.blocked(extra="\n## 備註\n一般說明。\n"), [])

    def edit(self, old, new):
        self.write(self.m)
        rp = self.wt / ".worktrees" / "result.md"
        text = rp.read_text(encoding="utf-8")
        self.assertIn(old, text)
        rp.write_text(text.replace(old, new), encoding="utf-8")
        return self.check(self.m)

    def test_issue_unknown_with_reason(self):
        for value in ("unknown 沒有票", "unknown（找不到票）", "UNKNOWN: 沒票"):
            self.assertTrue(any("Issue" in p for p in self.edit("Issue: 1", f"Issue: {value}")), value)

    def test_pending_hidden_inline_after_other_field(self):
        problems = self.edit("Cross-issue risk: 無\nPending authorization: 無",
                             "Cross-issue risk: 無    Pending authorization: 無\n  等使用者授權 merge")
        self.assertTrue(any("Pending" in p for p in problems))

    def test_status_hidden_inline_after_issue(self):
        problems = self.edit("Issue: 1\nStatus: merged", "Issue: 1    Status: merged\n  其實還在等")
        self.assertTrue(any("Status" in p for p in problems))

    def test_duplicate_pending_on_one_line(self):
        problems = self.edit("Pending authorization: 無", "Pending authorization: 無    Pending authorization: merge PR")
        self.assertTrue(any("Pending" in p for p in problems))

    def test_duplicate_status_on_one_line(self):
        problems = self.edit("Status: merged", "Status: merged    Status: working")
        self.assertTrue(any("Status" in p for p in problems))

    def test_template_inline_fields_parse(self):
        self.assertEqual(self.edit("Issue: 1", "Issue: 1"), [])

    def test_inline_fields_may_be_on_their_own_lines(self):
        self.write(self.m)
        rp = self.wt / ".worktrees" / "result.md"
        text = rp.read_text(encoding="utf-8").replace("    Branch:", "\nBranch:").replace("    Candidate SHA:", "\nCandidate SHA:").replace("    Dirty:", "\nDirty:")
        rp.write_text(text, encoding="utf-8")
        self.assertEqual(self.check(self.m), [])

    def test_derived_continuation_line_blocked(self):
        """可推導欄位不讀，但不能變成判定欄之外寫自由文字的地方。"""
        self.write(self.m, extra="  但 deploy 還要等使用者授權\n")
        self.assertTrue(any("Merged 欄後面有延續行" in p for p in self.check(self.m)))
        self.write(self.m)
        rp = self.wt / ".worktrees" / "result.md"
        text = rp.read_text(encoding="utf-8").replace(f"Base SHA: {self.base}    Candidate SHA: {self.head}    Dirty: 0\n", "")
        rp.write_text(text.replace("Blocker: 無\n", "Blocker: 無\nDirty: 0\n  上面的無只指程式碼\n"), encoding="utf-8")
        self.assertTrue(any("Dirty 欄後面有延續行" in p for p in self.check(self.m)))

    def test_duplicate_derived_line_blocked(self):
        self.write(self.m, extra="Branch: 另外 hotfix branch 還沒 push\n")
        self.assertTrue(any("Branch 欄最多一行" in p for p in self.check(self.m)))

    def test_done_written_before_merge_passes(self):
        """issue #104：session 在 PR merge 前寫 done（mtime 早於 mergedAt、晚於 HEAD 最後一次移動），之後沒人改 result.md。"""
        self.write(self.m, Status="done")
        rp = self.wt / ".worktrees" / "result.md"
        os.utime(rp, (978307200 - 60, 978307200 - 60))  # mergedAt 2001-01-01T00:00:00Z 前一分鐘；commit 的 reflog 是 2000-06-01
        self.assertEqual(self.check(self.m), [])

    def test_result_older_than_head_move_blocked(self):
        """result.md 寫完後 worktree 切到另一個更早 merge 的 branch：mergedAt 比不出來，HEAD 的 reflog 比得出來。"""
        self.write(self.m)
        rp = self.wt / ".worktrees" / "result.md"
        t = time.time() - 3600
        os.utime(rp, (t, t))
        git(self.wt, "switch", "-qc", "feat/y")
        git(self.wt, "switch", "-q", "feat/x")
        self.assertTrue(any("reflog" in p for p in self.check(self.m)))
        self.assertEqual(self.check(self.m, authorized=True), [])
        moved = wcc.head_moved_at(str(self.wt))
        os.utime(rp, (moved + 0.9, moved + 0.9))  # 同一秒：判不出先後，擋
        self.assertTrue(any("reflog" in p for p in self.check(self.m)))
        os.utime(rp, (moved + 1, moved + 1))
        self.assertEqual(self.check(self.m), [])

    def test_merged_at_is_not_read(self):
        self.write(self.m, Status="done")
        for value in (None, "", "yesterday", "2001-01-01T00:00:00"):
            with self.subTest(value):
                self.assertEqual(self.check(self.m, mergedAt=value), [])

    def test_issue_unknown(self):
        self.write(self.m)
        rp = self.wt / ".worktrees" / "result.md"
        rp.write_text(rp.read_text(encoding="utf-8").replace("Issue: 1", "Issue: unknown"), encoding="utf-8")
        self.assertTrue(any("Issue" in p for p in self.check(self.m)))

    def test_missing_issue_line(self):
        self.write(self.m)
        rp = self.wt / ".worktrees" / "result.md"
        rp.write_text(rp.read_text(encoding="utf-8").replace("Issue: 1\n", ""), encoding="utf-8")
        self.assertTrue(any("Issue" in p for p in self.check(self.m)))

    def variant(self, line):
        self.write(self.m)
        rp = self.wt / ".worktrees" / "result.md"
        rp.write_text(line + rp.read_text(encoding="utf-8"), encoding="utf-8")
        return self.check(self.m)

    def test_lowercase_status_line(self):
        self.assertTrue(any("Status" in p for p in self.variant("status: working\n")))

    def test_uppercase_status_line(self):
        self.assertTrue(any("Status" in p for p in self.variant("STATUS: working\n")))

    def test_bom_before_status_line(self):
        self.assertTrue(any("Status" in p for p in self.variant("\ufeffStatus: working\n")))

    def test_zero_width_in_key(self):
        self.assertTrue(any("Status" in p for p in self.variant("Status\u200b: working\n")))

    def test_blank_then_note_after_pending(self):
        self.write(self.m, Pending="無\n\n還要等 merge 授權")
        self.assertTrue(self.check(self.m))

    def test_indented_field_does_not_count(self):
        self.write(self.m)
        rp = self.wt / ".worktrees" / "result.md"
        rp.write_text(rp.read_text(encoding="utf-8").replace("Status: merged", "  Status: merged"), encoding="utf-8")
        self.assertTrue(self.check(self.m))

    def test_no_result_md(self):
        self.assertTrue(any("來源不明" in p for p in self.check(self.m)))


BASELINE = json.loads((Path(__file__).resolve().parent / "fixtures" / "result_fields_baseline.json").read_text(encoding="utf-8"))
FIELD_MSG_KEYS = ("Pending authorization", "Blocker")


def field_value_problem(p):
    """self_report_problems 對兩個判定欄值的原因（#124 前後文字不同）；欄位行數、延續行這類結構原因不算。"""
    return p.startswith(FIELD_MSG_KEYS) and not p.startswith("result.md")


class FixedFieldValues(unittest.TestCase):
    """issue #124：Pending authorization／Blocker 只收「無」「有」，補充說明寫在 Open questions／Notes。"""

    def judge(self, text):
        fields, problems = wcc.parse_result(text)
        return problems + wcc.self_report_problems(fields)

    def doc(self, pa="無", bl="無", tail=""):
        return BASELINE["fixtures"][0]["text"].replace("Pending authorization: 無\nBlocker: 無\n",
                                                       f"Pending authorization: {pa}\nBlocker: {bl}\n") + tail

    def test_baseline_verdicts_unchanged(self):
        """改動前凍結的寫法（含 2026-12-04 之後實際出現的）：擋與過都照舊，差異只有兩欄值的擋下訊息文字。"""
        for fx in BASELINE["fixtures"]:
            with self.subTest(fx["name"]):
                now = self.judge(fx["text"])
                self.assertEqual(bool(now), fx["blocked"])
                self.assertEqual([p for p in now if not field_value_problem(p)],
                                 [p for p in fx["clean_check_problems"] if not field_value_problem(p)])
                self.assertEqual([p.split(" ")[0] for p in now if field_value_problem(p)],
                                 [p.split(" ")[0] for p in fx["clean_check_problems"] if field_value_problem(p)])
                fields, _ = wcc.parse_result(fx["text"])
                for p in filter(field_value_problem, now):
                    key = "Blocker" if p.startswith("Blocker") else "Pending authorization"
                    self.assertIn("是「有」" if fields.get(key) == "有" else "格式不對", p)

    def test_none_passes_yes_blocks(self):
        self.assertEqual(self.judge(self.doc()), [])
        for key, kw in (("Pending authorization", {"pa": "有"}), ("Blocker", {"bl": "有"})):
            with self.subTest(key):
                self.assertEqual(self.judge(self.doc(**kw)), [f"{key} 是「有」：還有題目在等使用者（題號寫在 Open questions）"])

    def test_other_values_blocked_as_format(self):
        for value in ("無（Q1 已決）", "無 (x)", "無：x", "無。", "", "None", "有（Q1）", "Q1 push", "无", "なし", "有 x"):
            for key, kw in (("Pending authorization", {"pa": value}), ("Blocker", {"bl": value})):
                with self.subTest(key=key, value=value):
                    problems = self.judge(self.doc(**kw))
                    self.assertEqual(len(problems), 1, problems)
                    self.assertIn("格式", problems[0])
                    self.assertIn("「無」或「有」", problems[0])

    def test_free_fields_do_not_affect_verdict(self):
        tail = ("Open questions: 無\n"
                "Notes: Q1 已由使用者決定不做（2026-12-08）。\n"
                "  第二行：括號（全形）、「引號」、冒號：與 ASCII (paren) 都不判讀\n"
                "- 發版不在本票範圍，另開票。\n"
                "\n## 其他\n- 發版另開票（範圍外）\n")
        self.assertEqual(self.judge(self.doc(tail=tail)), [])
        self.assertEqual(self.judge(self.doc(tail="Notes: x\n")), [])
        self.assertEqual(self.judge(self.doc(tail="\nOpen questions: 無\n")), [])
        for value, want in (("有", "是「有」"), ("無（x）", "格式不對")):
            with self.subTest(value):
                problems = self.judge(self.doc(bl=value, tail=tail))
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(want, problems[0])

    def test_judgment_fields_repeated_in_free_region_blocked(self):
        """備註段不解析欄位，但欄位行數仍數全檔：事後在檔尾補 `Status: working` 這類寫法照舊擋（舊版也擋）。"""
        for extra in ("Status: working", "Pending authorization: 有", "Blocker: Q9", "- Blocker: 等人", "  Keep ignored: x",
                      "Issue: 2", "Worktree: /other"):
            with self.subTest(extra):
                self.assertTrue(self.judge(self.doc(tail=f"Open questions: 無\nNotes: x\n{extra}\n")))
        text = self.doc().replace("Keep ignored: 無\n", "Keep ignored: 無\nDisposable secrets: .env\n")
        self.assertTrue(self.judge(text + "Notes: 更正\nDisposable secrets: 無\n"))
        fields, _ = wcc.parse_result(self.doc(tail="Notes: x\nDisposable secrets: .env\n"))
        self.assertNotIn("Disposable secrets", fields)  # 只寫在備註段的不採用：憑證照擋

    def test_open_questions_without_flag_blocked(self):
        """Open questions 寫了題目、兩個旗標卻都是「無」：擋，免得忘了改旗標就被清。"""
        for oq in ("Q1 push（授權）", "無\n  Q2 補一題", "\n- Q1 x"):
            with self.subTest(oq):
                problems = self.judge(self.doc(tail=f"Open questions: {oq}\nNotes: x\n"))
                self.assertEqual(problems, ["Open questions 還有題目，但 Pending authorization 與 Blocker 都是「無」：有待答題就把對應欄填「有」"])
        self.assertEqual(self.judge(self.doc(tail="Open questions:   無  \nNotes: Q1 已答\n")), [])
        for dup in ("Open questions: Q1 push", "  Open questions: Q1", "- Open questions: Q1", "**Open questions:** Q1",
                    "## Open questions\n- Q1 push", "open questions：Q1"):
            with self.subTest(dup=dup):
                self.assertIn("result.md 的 Open questions 出現不只一次",
                              self.judge(self.doc(tail=f"Open questions: 無\nNotes: x\n{dup}\n")))
        self.assertEqual(len(self.judge(self.doc(pa="有", tail="Open questions: Q1 push（授權）\n"))), 1)

    def test_free_region_keeps_whole_text_guards(self):
        """備註段不解析欄位，但字元白名單、HTML entity 與 Keep ignored 次數照全文檢查。"""
        for tail, want in (("Notes: \U0001F600\n", "白名單外的字元"), ("Notes: a&nbsp;b\n", "HTML entity"),
                           ("Notes: Keep ignored 也提到\n", "Keep ignored 出現不只一次")):
            with self.subTest(want):
                self.assertTrue(any(want in p for p in self.judge(self.doc(tail=tail))))

    def test_free_key_before_blocker_is_plain_text(self):
        """Blocker 之前的 Notes 行不開始備註段：後面的欄位照常解析，延續行規則照舊。"""
        text = self.doc().replace("Pending authorization:", "Notes: 寫在前面\nPending authorization:")
        self.assertEqual(self.judge(text), [])
        text = self.doc().replace("Issue: 1", "Notes: x\nBlocker: 有\nIssue: 1")
        self.assertTrue(self.judge(text))

    def test_text_between_blocker_and_notes_still_blocked(self):
        problems = self.judge(self.doc(tail="Q1 已決\nNotes: x\n"))
        self.assertIn("result.md 的 Blocker 欄後面不是下一個欄位", problems)

    def test_fields_after_notes_are_not_read(self):
        """必填欄寫在 Notes 之後等於沒寫：擋（fail-closed）。"""
        text = self.doc().replace("Pending authorization: 無\nBlocker: 無\n", "Blocker: 無\nNotes: x\nPending authorization: 無\n")
        self.assertTrue(any("Pending authorization" in p for p in self.judge(text)))


FORMAT_BASELINE = json.loads((Path(__file__).resolve().parent / "fixtures" / "result_format_baseline.json").read_text(encoding="utf-8"))
VALID_JSON = {"Issue": "1", "Status": "done", "Worktree": "/w/x", "Files changed": "a.txt", "Keep ignored": "無",
              "Verification": "CONVERGED @b", "PR / CI": "u", "Cross-issue risk": "無", "Pending authorization": "無",
              "Blocker": "無", "Open questions": "無"}


def as_json(doc):
    return json.dumps(doc, ensure_ascii=False).encode("utf-8")


class ResultMdBaseline(unittest.TestCase):
    """#127 改動前凍結的 result.md 判定（result_format_baseline.json）：擋與過、原因清單、issue-status 的解析逐字照舊。"""

    def test_md_verdicts_identical_to_frozen(self):
        spec = importlib.util.spec_from_file_location("issue_status", SCRIPT.parent / "issue-status.py")
        ist = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ist)
        self.assertEqual(len(FORMAT_BASELINE["fixtures"]), 64)
        for fx in FORMAT_BASELINE["fixtures"]:
            with self.subTest(fx["name"]):
                fields, problems = wcc.parse_result(fx["text"])
                self.assertEqual(problems, fx["parse_problems"])
                self.assertEqual(wcc.self_report_problems(fields), fx["self_report_problems"])
                self.assertEqual(fields, fx["fields"])
                self.assertEqual(ist.parse_result(fx["text"]), fx["issue_status_fields"])


class ResultJsonParse(unittest.TestCase):
    """result.json 的解析（issue #127）：結構錯擋，訊息指出哪一欄；自由文字不影響判定。"""

    def judge(self, raw):
        fields, problems = wcc.parse_result_json(raw)
        return problems + wcc.self_report_problems(fields)

    def test_valid_passes_and_fields_match_md(self):
        self.assertEqual(self.judge(as_json(VALID_JSON)), [])
        md_fields, _ = wcc.parse_result(FORMAT_BASELINE["fixtures"][0]["text"])
        js_fields, _ = wcc.parse_result_json(as_json({**VALID_JSON, "Open questions": "無"}))
        for key in ("Issue", "Status", "Keep ignored", "Pending authorization", "Blocker"):
            self.assertEqual(js_fields[key], md_fields[key], key)

    def test_structural_errors_block_with_field_named(self):
        cases = [
            (b'{"Issue": "1", ', "不是合法的 JSON"),
            (b"", "不是合法的 JSON"),
            (b"Issue: 1\nStatus: done\n", "不是合法的 JSON"),
            ("﻿".encode() + as_json(VALID_JSON), "不是合法的 JSON"),
            (b'{"Issue": "\xff"}', "不是 UTF-8"),
            (b"[" * 100000, "不是合法的 JSON"),
            (as_json(VALID_JSON)[:-1] + b', "Blocker": "\xe6\x9c\x89"}', "'Blocker' 出現不只一次"),
            (as_json(VALID_JSON)[:-1] + b', "Status": "done"}', "'Status' 出現不只一次"),
            (b'["done"]', "最外層要是一個物件"),
            (b'"done"', "最外層要是一個物件"),
            (as_json({**VALID_JSON, "Blockers": "無"}), "模板外的 key：['Blockers']"),
            (as_json({**VALID_JSON, "pending authorization": "無"}), "模板外的 key"),
            (as_json({**VALID_JSON, "Dirty": 0}), "Dirty 要是字串"),
            (as_json({**VALID_JSON, "Disposable secrets": [".env"]}), "Disposable secrets 要是字串"),
            (as_json({**VALID_JSON, "Notes": {"a": 1}}), "Notes 要是字串"),
            (as_json(VALID_JSON)[:-1] + b', "Notes": "\\ud800"}', "含無效的 Unicode"),
            (b'{"\\udfff": "x"}', "含無效的 Unicode"),
        ]
        for key in wcc.JSON_REQUIRED:
            cases.append((as_json({k: v for k, v in VALID_JSON.items() if k != key}), f"缺必要欄位：['{key}']"))
        for key in ("Pending authorization", "Blocker", "Status", "Keep ignored", "Worktree"):
            cases.append((as_json({**VALID_JSON, key: None}), f"{key} 要是字串"))
            cases.append((as_json({**VALID_JSON, key: True}), f"{key} 要是字串"))
        for raw, want in cases:
            with self.subTest(raw=raw[:60], want=want):
                problems = self.judge(raw)
                self.assertTrue(problems)
                self.assertTrue(any(want in p for p in problems), problems)

    def test_flags_only_none_or_yes(self):
        for key in ("Pending authorization", "Blocker"):
            self.assertEqual(self.judge(as_json({**VALID_JSON, key: "有"})),
                             [f"{key} 是「有」：還有題目在等使用者（題號寫在 Open questions）"])
            for value in ("無（Q1 已決）", "無 ", " 無", "無\n", "", "None", "无", "なし", "有（Q1）", "無​"):
                with self.subTest(key=key, value=value):
                    problems = self.judge(as_json({**VALID_JSON, key: value}))
                    self.assertEqual(len(problems), 1, problems)
                    self.assertIn(f"{key} 格式不對：只能填「無」或「有」", problems[0])

    def test_blank_or_unknown_issue_blocked(self):
        """值不去空白，但 Issue 只有空白、不可見字元或前面帶空白的 unknown 一樣擋（result.md 同一個值也擋）。"""
        for value in ("", " ", "\u3000", " unknown: no tracker", "\u200bunknown", "Unknown（沒有票）"):
            with self.subTest(value=value):
                fields, problems = wcc.parse_result_json(as_json({**VALID_JSON, "Issue": value}))
                self.assertIn("result.md 的 Issue 欄是空的或 unknown", wcc.self_report_problems(fields))
                self.assertIn("Issue 是空的或 unknown：填 tracker 連結或編號", wcc.value_problems(fields))

    def test_exact_values_no_trimming(self):
        """值逐字比對：不去空白、不去不可見字元（result.md 會去，但再由字元白名單擋）。"""
        self.assertTrue(self.judge(as_json({**VALID_JSON, "Status": "done "})))
        self.assertTrue(self.judge(as_json({**VALID_JSON, "Status": "Done"})))
        self.assertTrue(self.judge(as_json({**VALID_JSON, "Status": "do​ne"})))
        self.assertEqual(self.judge(as_json({**VALID_JSON, "Status": "merged"})), [])  # 與 result.md 相同，舊寫法照認

    def test_free_text_does_not_affect_verdict(self):
        notes = ("Q1 已決（2026-12-08）。\n第二行：括號（全形）、「引號」、ASCII (paren) [x] {y}\n"
                 "Blocker: 有\nPending authorization：有\n（Blocker：有）\n- Status: working\nKeep ignored: secret.txt\n"
                 "Keep-ignored、Open questions: Q9\nDisposable secrets: .env\n\U0001F600 a&nbsp;b Ünïcode ​")
        for key in ("Notes", "Verification", "Cross-issue risk", "Files changed", "PR / CI"):
            with self.subTest(key):
                fields, problems = wcc.parse_result_json(as_json({**VALID_JSON, key: notes}))
                self.assertEqual(problems + wcc.self_report_problems(fields), [])
                self.assertNotIn("Disposable secrets", fields)
                self.assertEqual(wcc.value_problems(fields, "/w/x"), [])

    def test_open_questions_needs_a_flag(self):
        self.assertEqual(self.judge(as_json({**VALID_JSON, "Open questions": "Q1 push（授權）"})),
                         ["Open questions 還有題目，但 Pending authorization 與 Blocker 都是「無」：有待答題就把對應欄填「有」"])
        self.assertEqual(len(self.judge(as_json({**VALID_JSON, "Open questions": "Q1 push（授權）", "Pending authorization": "有"}))), 1)

    def test_md_and_json_same_facts_same_verdict(self):
        """凍結基線裡每筆寫法合格（parse_problems 為空）的 result.md，把它的欄位照抄成 result.json：判定與原因相同。"""
        rows = 0
        for fx in FORMAT_BASELINE["fixtures"]:
            if fx["parse_problems"]:
                continue
            rows += 1
            doc = {k: v for k, v in fx["fields"].items() if k in wcc.JSON_REQUIRED + wcc.JSON_OPTIONAL and v is not None}
            doc.setdefault("Open questions", "無")
            with self.subTest(fx["name"]):
                fields, problems = wcc.parse_result_json(as_json(doc))
                if problems:  # result.md 裡沒被當成欄位的（例如接在別的欄後面）：result.json 對應的是缺這個 key，同樣擋
                    self.assertTrue(fx["blocked"])
                    self.assertTrue(all("缺必要欄位" in p for p in problems), problems)
                    continue
                self.assertEqual(wcc.self_report_problems(fields), fx["self_report_problems"])
                self.assertEqual(bool(wcc.self_report_problems(fields)), fx["blocked"])
        self.assertEqual(rows, 44)


class ResultJson(Base):
    """result.json 走完整的 evaluate（issue #127）。"""

    def setUp(self):
        super().setUp()
        self.m = self.rebase_merge()

    def run_both(self, md, js, authorized=False):
        d = self.wt / ".worktrees"
        shutil.rmtree(d, ignore_errors=True)
        self.write(self.m, **md)
        got_md = self.check(self.m, authorized)
        (d / "result.md").unlink()
        self.write_json(**js)
        got_js = self.check(self.m, authorized)
        return got_md, [p.replace("result.json", "result.md") for p in got_js]

    def test_same_facts_same_verdict(self):
        cases = [
            ({"Status": "done"}, {}),
            ({"Status": "merged"}, {"Status": "merged"}),
            ({"Status": "working"}, {"Status": "working"}),
            ({"Status": "ready for authorization", "Pending": "有"}, {"Status": "ready for authorization", "Pending authorization": "有"}),
            ({"Status": "done", "Blocker": "有"}, {"Blocker": "有"}),
            ({"Status": "done", "Pending": "無（x）"}, {"Pending authorization": "無（x）"}),
            ({"Status": "done", "Keep": "notes.txt（手寫）"}, {"Keep ignored": "notes.txt（手寫）"}),
            ({"Status": "done", "Worktree": "/elsewhere"}, {"Worktree": "/elsewhere"}),
            ({"Status": "done", "extra": "Open questions: Q1 x\n"}, {"Open questions": "Q1 x"}),
            ({"Status": "done", "extra": "Open questions: 無\nNotes: 多行\n  （全形）\n"}, {"Notes": "多行\n  （全形）"}),
        ]
        for md, js in cases:
            for authorized in (False, True):
                with self.subTest(md=md, authorized=authorized):
                    got_md, got_js = self.run_both(md, js, authorized)
                    self.assertEqual(got_md, got_js)

    def test_json_errors_block_and_name_the_field(self):
        for over, want in (({"raw": '{"Issue": "1"'}, "不是合法的 JSON"),
                           ({"Blocker": None}, "缺必要欄位：['Blocker']"),
                           ({"Pending authorization": "無（merge 等授權）"}, "Pending authorization 格式不對：只能填「無」或「有」"),
                           ({"raw": '{"Status": "done", "Status": "done"}'}, "'Status' 出現不只一次"),
                           ({"Dirty": 0}, "Dirty 要是字串")):
            with self.subTest(want):
                shutil.rmtree(self.wt / ".worktrees", ignore_errors=True)
                self.write_json(**over)
                problems = self.check(self.m)
                self.assertTrue(any(want in p for p in problems), problems)

    def test_free_text_does_not_affect_evaluate(self):
        """自由文字含多行、括號、全形標點、欄位名字樣、emoji 與 HTML entity：整體判定照樣通過。"""
        notes = "Q1 已決（x）。\nBlocker: 有\n（Blocker：有）\nKeep ignored: secret.txt\nStatus: working\n\U0001F600 a&nbsp;b"
        self.write_json(Notes=notes, Verification=notes, **{"Cross-issue risk": notes})
        self.assertEqual(self.check(self.m), [])

    def test_both_files_present(self):
        """兩份同時存在：自動模式擋（判不出哪份是這一輪的）；--user-authorized 不看自報，但 Disposable secrets 不採用。"""
        self.write(self.m, Status="done")
        self.write_json()
        self.assertEqual(self.check(self.m), ["result.json 與 result.md 同時存在，判不出哪份是這一輪的自報：只留一份（新寫的用 result.json，刪掉 result.md）"])
        self.assertEqual(self.check(self.m, authorized=True), ["result.json 與 result.md 同時存在，判不出哪份是這一輪的自報：只留一份（新寫的用 result.json，刪掉 result.md）"])
        (self.wt / "prod.env").write_text("K=1\n")
        self.write_json(**{"Disposable secrets": "prod.env"})
        self.assertTrue(any("憑證形狀" in p for p in self.check(self.m, authorized=True)))
        (self.wt / ".worktrees" / "result.md").unlink()
        self.assertEqual(self.check(self.m, authorized=True), [])
        self.assertEqual(self.check(self.m), [])

    def test_disposable_secrets_from_json(self):
        (self.wt / "prod.env").write_text("K=1\n")
        self.write_json()
        self.assertTrue(any("憑證形狀" in p for p in self.check(self.m)))
        self.write_json(**{"Disposable secrets": "prod.env"})
        self.assertEqual(self.check(self.m), [])
        self.write_json(**{"Disposable secrets": "prod.env", "Notes": "x", "Blockers": "無"})  # 寫法不合格：authorized 也不採用
        self.assertTrue(any("憑證形狀" in p for p in self.check(self.m, authorized=True)))

    def test_json_must_be_newer_than_head_move(self):
        self.write_json()
        old = 900000000  # 1998：比 setUp 的 commit（2000）早
        os.utime(self.wt / ".worktrees" / "result.json", (old, old))
        self.assertIn("result.json 比 worktree HEAD 最後一次移動（reflog）舊，或讀不到 reflog", self.check(self.m))

    def test_authorized_broken_file_next_to_other_still_blocks(self):
        """--user-authorized：斷掉的 symlink 或目錄型態的交付檔，旁邊再放一份也照擋（code-review：舊版擋兩條）。"""
        d = self.wt / ".worktrees"
        for shape in ("symlink", "dir", "garbage"):
            with self.subTest(shape):
                shutil.rmtree(d, ignore_errors=True)
                d.mkdir()
                (d / "result.md").symlink_to(self.root / "nope")
                if shape == "symlink":
                    (d / "result.json").symlink_to(self.root / "nope2")
                elif shape == "dir":
                    (d / "result.json").mkdir()
                else:
                    (d / "result.json").write_text("{}")
                problems = self.check(self.m, authorized=True)
                self.assertTrue(any("同時存在" in p for p in problems), problems)
                self.assertTrue(any("result.md 不是一般檔" in p for p in problems), problems)

    def test_json_not_a_regular_file(self):
        (self.wt / ".worktrees").mkdir()
        (self.wt / ".worktrees" / "result.json").mkdir()
        self.assertEqual(self.check(self.m), ["沒有 .worktrees/result.json 或 result.md，來源不明"])
        self.assertTrue(any("result.json 不是一般檔" in p for p in self.check(self.m, authorized=True)))

    def test_new_template_session_passes(self):
        """用 SKILL §2 的 result.json 範例（換成這個 worktree 的值）寫交付檔：其餘條件成立時清理檢查通過。"""
        skill = (SCRIPT.parents[1] / "global" / "shared" / "skills" / "worktree-session" / "SKILL.md").read_text(encoding="utf-8")
        block = skill.split("```json\n", 1)[1].split("```", 1)[0]
        doc = json.loads(block)
        self.assertEqual(set(doc), set(wcc.JSON_REQUIRED + wcc.JSON_OPTIONAL) - {"Disposable secrets", "Merged"})
        doc.update({"Issue": "1", "Status": "done", "Worktree": str(self.wt), "Keep ignored": "無",
                    "Pending authorization": "無", "Blocker": "無", "Open questions": "無", "Scratch copies": "無"})
        self.write_json(raw=json.dumps(doc, ensure_ascii=False))
        self.assertEqual(self.check(self.m), [])


class ScratchDeclaration(Base):
    """issue #213：result.json 要宣告暫存副本；宣告的路徑能不能刪不影響 worktree 能不能清。"""

    def setUp(self):
        super().setUp()
        self.m = self.rebase_merge()

    def test_missing_or_malformed_blocks_only_self_report_mode(self):
        for value, want in ((None, "缺必要欄位：['Scratch copies']"), ("", "只能填「無」"), ("unknown", "只能填「無」")):
            with self.subTest(value):
                self.write_json(**{"Scratch copies": value})
                self.assertEqual([want in p for p in self.check(self.m)], [True])
                self.assertEqual(self.check(self.m, authorized=True), [])

    def test_undeletable_path_does_not_block(self):
        self.write_json(**{"Scratch copies": f"/etc\n{self.root}/../x"})
        self.assertEqual(self.check(self.m), [])

    def test_result_md_is_not_asked(self):
        self.write(self.m)
        self.assertEqual(self.check(self.m), [])

    def test_missing_key_is_not_a_parse_problem(self):
        """issue-status.py 用 parse_result_json：缺欄的舊交付檔要照樣報交付，由清理檢查擋。"""
        self.write_json(**{"Scratch copies": None})
        self.assertEqual(wcc.read_result(self.wt)[2], [])

    def test_unparsable_json_prints_no_extra_reason(self):
        self.write_json(raw="{")
        self.assertFalse(any("Scratch copies" in p for p in self.check(self.m)))


class ResultCheckScript(Base):
    """scripts/result-check.py：issue session 寫完自查。合格 exit 0，每種錯誤 exit 1 並印原因。"""

    def run_check(self):
        p = subprocess.run([sys.executable, str(SCRIPT.parent / "result-check.py"), "--worktree", str(self.wt)],
                           capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def test_valid_exit_0(self):
        self.write_json(Status="working")
        rc, out = self.run_check()
        self.assertEqual(rc, 0, out)
        self.assertIn("result.json 格式合格", out)

    def test_each_error_exit_1_with_reason(self):
        cases = [
            ({"raw": "{"}, "不是合法的 JSON"),
            ({"raw": '{"Blocker": "無", "Blocker": "有"}'}, "'Blocker' 出現不只一次"),
            ({"Keep ignored": None}, "缺必要欄位：['Keep ignored']"),
            ({"Blocker": "無（Q1 已決）"}, "Blocker 只能填「無」或「有」"),
            ({"Pending authorization": "Q1 push"}, "Pending authorization 只能填「無」或「有」"),
            ({"Dirty": 0}, "Dirty 要是字串"),
            ({"Blockers": "無"}, "模板外的 key"),
            ({"Status": "finished"}, "Status 只能填"),
            ({"Worktree": "/elsewhere"}, "Worktree 要是這個 worktree 的絕對路徑"),
            ({"Issue": ""}, "Issue 是空的或 unknown"),
            ({"Open questions": "Q1 x"}, "Open questions 還有題目"),
            ({"Scratch copies": None}, "缺必要欄位：['Scratch copies']"),
            ({"Scratch copies": ""}, "Scratch copies 只能填「無」或一行一個絕對路徑（前後不留空白、沒有不可見字元），不對的行：['']"),
            ({"Scratch copies": "/tmp/a\ntmp/b"}, "不對的行：['tmp/b']"),
            ({"Scratch copies": "/tmp/a \n/tmp/b"}, "不對的行：['/tmp/a ']"),
            ({"Scratch copies": "/tmp/a\r\n/tmp/b"}, "不對的行：['/tmp/a\\r']"),
            ({"Scratch copies": "/tmp/a\u200b"}, "不對的行：['/tmp/a\\u200b']"),
        ]
        for over, want in cases:
            with self.subTest(want):
                shutil.rmtree(self.wt / ".worktrees", ignore_errors=True)
                self.write_json(**over)
                rc, out = self.run_check()
                self.assertEqual(rc, 1, out)
                self.assertIn(want, out)

    def test_parse_failure_prints_only_parse_reasons(self):
        for raw in ("{", '{"Issue": "1", "Issue": "1"}', "[]"):
            with self.subTest(raw):
                self.write_json(raw=raw)
                rc, out = self.run_check()
                self.assertEqual(rc, 1)
                self.assertNotIn("Issue 是空的", out)
                self.assertEqual(sum(1 for ln in out.splitlines() if ln.startswith("- ")), 1, out)

    def test_old_merged_status_accepted(self):
        self.write_json(Status="merged")
        self.assertEqual(self.run_check()[0], 0)

    def print_template(self):
        """在非 git 目錄跑 --template，回印出的模板物件與全文。"""
        with tempfile.TemporaryDirectory() as d:
            p = subprocess.run([sys.executable, str(SCRIPT.parent / "result-check.py"), "--template"],
                               capture_output=True, text=True, cwd=d)
            self.assertEqual((p.returncode, p.stderr, os.listdir(d)), (0, "", []))
        return json.JSONDecoder().raw_decode(p.stdout)[0], p.stdout

    def test_template_keys_match_parser(self):
        doc, out = self.print_template()
        self.assertEqual(set(doc), set(wcc.JSON_REQUIRED + wcc.JSON_OPTIONAL) - {"Merged"} - set(wcc.OPTIONAL))
        self.assertIn(f'"{wcc.OPTIONAL[0]}"', out)
        self.assertEqual(doc["Status"], f"<{' | '.join(wcc.STATUSES)}>")
        self.assertNotIn("\\\\", out)  # 反斜線放進模板會被 JSON 編碼成兩個，照抄就寫錯
        self.assertLessEqual(len(out), 3000)

    def test_template_filled_passes_and_unfilled_fails(self):
        doc, _ = self.print_template()
        self.write_json(raw=json.dumps(doc, ensure_ascii=False))
        self.assertEqual(self.run_check()[0], 1)
        doc.update({"Issue": "1", "Status": "done", "Worktree": str(self.wt), "Keep ignored": "無",
                    "Pending authorization": "無", "Blocker": "無", "Open questions": "無", "Scratch copies": "無"})
        self.write_json(raw=json.dumps(doc, ensure_ascii=False))
        rc, out = self.run_check()
        self.assertEqual(rc, 0, out)

    def test_missing_and_both_files(self):
        rc, out = self.run_check()
        self.assertEqual(rc, 1)
        self.assertIn("沒有 result.json", out)
        self.write_json()
        self.write(self.m if hasattr(self, "m") else "x", Status="done")
        rc, out = self.run_check()
        self.assertEqual(rc, 1)
        self.assertIn("同時存在", out)


class Tree(Base):
    def setUp(self):
        super().setUp()
        self.m = self.rebase_merge()
        self.write(self.m)

    def test_tracked_change(self):
        (self.wt / "a.txt").write_text("z\n")
        self.assertTrue(any("不乾淨" in p for p in self.check(self.m)))

    def test_untracked_even_when_config_hides_it(self):
        git(self.wt, "config", "status.showUntrackedFiles", "no")
        (self.wt / "u.txt").write_text("u\n")
        self.assertTrue(any("不乾淨" in p for p in self.check(self.m)))

    def test_skip_worktree(self):
        git(self.wt, "update-index", "--skip-worktree", "a.txt")
        (self.wt / "a.txt").write_text("z\n")
        self.assertTrue(any("skip-worktree" in p for p in self.check(self.m)))

    def test_assume_unchanged(self):
        git(self.wt, "update-index", "--assume-unchanged", "a.txt")
        (self.wt / "a.txt").write_text("z\n")
        self.assertTrue(any("assume-unchanged" in p for p in self.check(self.m)))

    def test_ignored_env_is_blocked(self):
        (self.wt / "x.env").write_text("s\n")
        self.assertTrue(any("ignored" in p for p in self.check(self.m)))

    def ignored(self, *rel):
        for r in rel:
            p = self.wt / r
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("x\n")
        return self.check(self.m)

    def test_ignored_secret_under_rebuildable_named_path_is_blocked(self):
        git(self.wt, "config", "core.excludesFile", str(self.root / "ex"))
        (self.root / "ex").write_text("*.key\nbin/\nsecrets/obj\n")
        self.assertTrue(any("ignored" in p for p in self.ignored("src/bin/deploy.key")))

    def test_generic_named_ignored_dir_passes(self):
        git(self.wt, "config", "core.excludesFile", str(self.root / "ex"))
        (self.root / "ex").write_text("build/\n")
        self.assertEqual(self.ignored("build/notes.md"), [])

    def test_ignored_file_named_like_rebuildable_dir_passes(self):
        """不是憑證形狀的 ignored 檔預設可清，不必靠白名單。"""
        git(self.wt, "config", "core.excludesFile", str(self.root / "ex"))
        (self.root / "ex").write_text("secrets/.gradle\n")
        self.assertEqual(self.ignored("secrets/.gradle"), [])

    def test_generic_ignored_dir_inside_rebuildable_name_is_blocked(self):
        git(self.wt, "config", "core.excludesFile", str(self.root / "ex"))
        (self.root / "ex").write_text("foo/\n")
        self.assertTrue(any("ignored" in p for p in self.ignored(".gradle/foo/s.key")))

    def test_ds_store_passes(self):
        git(self.wt, "config", "core.excludesFile", str(self.root / "ex"))
        (self.root / "ex").write_text(".DS_Store\n")
        self.assertEqual(self.ignored(".DS_Store"), [])

    def test_ignored_build_output_passes(self):
        (self.wt / "node_modules").mkdir()
        (self.wt / "node_modules" / "p.js").write_text("p\n")
        self.assertEqual(self.check(self.m), [])

    def self_ignoring(self, root, gitignore="*\n", *rel):
        """工具在自己的目錄放 `*` 的 .gitignore：status 會逐檔列出，不會回報成目錄（pytest、venv 都是這個形狀）。"""
        (self.wt / root).mkdir(parents=True, exist_ok=True)
        (self.wt / root / ".gitignore").write_text(gitignore)
        return self.ignored(*(rel or (f"{root}/README.md", f"{root}/v/cache/lastfailed")))

    def test_self_ignoring_cache_passes(self):
        self.assertEqual(self.self_ignoring(".pytest_cache", "# Created by pytest automatically.\n*\n"), [])

    def test_self_ignoring_venv_passes(self):
        self.assertEqual(self.self_ignoring(".venv", "# Created by venv\n*\n", ".venv/pyvenv.cfg"), [])

    def test_self_ignoring_dir_below_root_is_blocked(self):
        for root in ("pkg/.venv", "a\rb/.venv", "Äx/.pytest_cache"):
            with self.subTest(root=root):
                self.assertTrue(any("ignored" in p for p in self.self_ignoring(root, "*\n", f"{root}/a.key")))

    def test_root_venv_does_not_vouch_for_subdir_venv(self):
        git(self.wt, "config", "core.excludesFile", str(self.root / "ex"))
        (self.root / "ex").write_text("*.key\n")
        self.self_ignoring(".venv", "*\n", ".venv/a")
        self.assertTrue(any("pkg/.venv/a.key" in p for p in self.ignored("pkg/.venv/a.key")))

    def test_similarly_named_tracked_dir_does_not_block(self):
        (self.wt / ".venv2").mkdir()
        (self.wt / ".venv2" / "t").write_text("t\n")
        git(self.wt, "add", ".venv2/t")
        git(self.wt, "commit", "-qm", "tracked")
        self.assertFalse(any("ignored" in p for p in self.self_ignoring(".venv", "*\n", ".venv/a")))

    def test_self_ignoring_generic_dir_is_blocked(self):
        self.assertTrue(any("ignored" in p for p in self.self_ignoring("build", "*\n", "build/deploy.key")))

    def test_rebuildable_name_without_star_gitignore_is_blocked(self):
        for content in ("*.key\n.gitignore\n", "# *\n*.key\n.gitignore\n", "/*\n", " *\n.gitignore\n*.key\n"):
            with self.subTest(content=content):
                self.assertTrue(any("ignored" in p for p in self.self_ignoring(".venv", content, ".venv/a.key")))

    def test_rebuildable_name_ignored_by_outside_rule_is_blocked(self):
        git(self.wt, "config", "core.excludesFile", str(self.root / "ex"))
        (self.root / "ex").write_text("*.key\n.gitignore\n")
        self.assertTrue(any("ignored" in p for p in self.ignored(".venv/.gitignore", ".venv/a.key")))

    def test_negated_file_in_self_ignoring_dir_is_blocked(self):
        problems = self.self_ignoring(".venv", "*\n!keep.txt\n", ".venv/keep.txt", ".venv/a")
        self.assertTrue(any("不乾淨" in p for p in problems))

    def test_tracked_gitignore_in_self_ignoring_dir_is_blocked(self):
        (self.wt / ".venv").mkdir()
        (self.wt / ".venv" / ".gitignore").write_text("*\n")
        git(self.wt, "add", "-f", ".venv/.gitignore")
        git(self.wt, "commit", "-qm", "tracked")
        self.assertTrue(any("ignored" in p for p in self.ignored(".venv/a.key")))

    def test_tracked_file_in_self_ignoring_dir_is_blocked(self):
        (self.wt / ".venv").mkdir()
        (self.wt / ".venv" / "t.txt").write_text("t\n")
        git(self.wt, "add", ".venv/t.txt")
        git(self.wt, "commit", "-qm", "tracked")
        self.assertTrue(any("ignored" in p for p in self.self_ignoring(".venv", "*\n", ".venv/a.key")))

    def test_gitignore_directory_in_rebuildable_name_is_blocked(self):
        git(self.wt, "config", "core.excludesFile", str(self.root / "ex"))
        (self.root / "ex").write_text("*.key\n.gitignore\n")
        self.assertTrue(any("ignored" in p for p in self.ignored(".venv/.gitignore/x", ".venv/a.key")))

    def test_symlinked_dir_is_not_walked(self):
        """刪 worktree 只刪連結本身，目標目錄裡的憑證不受影響。"""
        git(self.wt, "config", "core.excludesFile", str(self.root / "ex"))
        (self.root / "ex").write_text(".venv\n")
        (self.root / "secrets").mkdir()
        (self.root / "secrets" / ".gitignore").write_text("*\n")
        (self.root / "secrets" / "id_rsa").write_text("k\n")
        os.symlink(self.root / "secrets", self.wt / ".venv")
        self.assertEqual(self.check(self.m), [])

    def test_symlinked_gitignore_is_blocked(self):
        git(self.wt, "config", "core.excludesFile", str(self.root / "ex"))
        (self.root / "ex").write_text(".gitignore\n*.key\n")
        (self.root / "star").write_text("*\n")
        (self.wt / ".venv").mkdir()
        os.symlink(self.root / "star", self.wt / ".venv" / ".gitignore")
        self.assertTrue(any("ignored" in p for p in self.ignored(".venv/a.key")))

    def test_unreadable_gitignore_is_blocked(self):
        (self.wt / ".venv").mkdir()
        (self.wt / ".venv" / ".gitignore").write_text("*\n")
        (self.wt / ".venv" / "a.key").write_text("a\n")
        with mock.patch.object(Path, "read_bytes", side_effect=OSError):
            self.assertTrue(any("ignored" in p for p in self.check(self.m)))

    def test_ls_files_failure_is_blocked(self):
        real = wcc.git
        fail = lambda path, *a: (1, "") if "ls-files" in a else real(path, *a)
        with mock.patch.object(wcc, "git", side_effect=fail):
            self.assertTrue(any("ls-files" in p for p in self.check(self.m)))

    def test_special_gitignore_is_not_read(self):
        """symlink 指到 FIFO 或超大檔：不能掛住，也不能放行。"""
        git(self.wt, "config", "core.excludesFile", str(self.root / "ex"))
        (self.root / "ex").write_text(".gitignore\n*.key\n")
        os.mkfifo(self.root / "pipe")
        (self.wt / ".venv").mkdir()
        os.symlink(self.root / "pipe", self.wt / ".venv" / ".gitignore")
        signal.signal(signal.SIGALRM, signal.default_int_handler)
        signal.alarm(20)
        self.addCleanup(signal.alarm, 0)
        self.assertTrue(any("ignored" in p for p in self.ignored(".venv/a.key")))

    def test_oversized_gitignore_is_blocked(self):
        self.assertTrue(self.star_rule_blocked(b"#" * wcc.MARKER_MAX_BYTES + b"\n*\n"))

    def test_tracked_file_with_literal_pathspecs_env_is_blocked(self):
        (self.wt / ".venv").mkdir()
        (self.wt / ".venv" / "t").write_text("t\n")
        git(self.wt, "add", "-f", ".venv/t")
        git(self.wt, "commit", "-qm", "tracked")
        with mock.patch.dict(os.environ, {"GIT_LITERAL_PATHSPECS": "1"}):
            self.assertTrue(any("ignored" in p for p in self.self_ignoring(".venv", "*\n", ".venv/a.key")))

    def star_rule_blocked(self, content):
        (self.wt / ".venv").mkdir(exist_ok=True)
        (self.wt / ".venv" / ".gitignore").write_bytes(content)
        return bool(self.ignored(".venv/a.key"))

    def test_line_separators_git_does_not_honor_are_blocked(self):
        """Python 的 splitlines 會切、git 不會切的字元：git 沒有 `*` 規則，a.key 是被 *.key 忽略的。"""
        for sep in (b"\f", b"\x0b", b"\x1c", b"\x1d", b"\x1e", b"\xc2\x85", b"\xe2\x80\xa8", b"\xe2\x80\xa9", b"\r"):
            with self.subTest(sep=sep):
                self.assertTrue(self.star_rule_blocked(b"*.key\n.gitignore\n#" + sep + b"*\n"))

    def test_lone_cr_file_is_blocked(self):
        self.assertTrue(self.star_rule_blocked(b"*.key\r.gitignore\r*\r"))

    def test_cr_inside_comment_hiding_star_is_blocked(self):
        git(self.wt, "config", "core.excludesFile", str(self.root / "ex"))
        (self.root / "ex").write_text("*.key\n.gitignore\n")
        self.assertTrue(self.star_rule_blocked(b"# note\r*\n"))

    def test_extra_rules_besides_star_are_blocked(self):
        for content in (b"*\n!sub/\nsub/*\n", b"*.key\n*\n", b"*\n*\n", b"\xff\n*\n"):
            with self.subTest(content=content):
                self.assertTrue(self.star_rule_blocked(content))

    def test_crlf_star_passes(self):
        self.assertFalse(self.star_rule_blocked(b"# Created by venv\r\n*\r\n"))

    def test_self_ignoring_other_rebuildable_name_is_blocked(self):
        for root in (".gradle", "__pycache__", "Pods"):
            with self.subTest(root=root):
                self.assertTrue(any("ignored" in p for p in self.self_ignoring(root, "*\n", f"{root}/a.key")))

    def test_tracked_file_with_different_case_is_blocked(self):
        (self.wt / ".VENV").mkdir()
        (self.wt / ".VENV" / "t").write_text("t\n")
        git(self.wt, "add", "-f", ".VENV/t")
        git(self.wt, "commit", "-qm", "tracked")
        if not (self.wt / ".venv").exists():
            self.skipTest("需要大小寫不敏感的檔案系統")
        os.rename(self.wt / ".VENV", self.wt / "tmpx")
        os.rename(self.wt / "tmpx", self.wt / ".venv")
        self.assertTrue(any("ignored" in p for p in self.self_ignoring(".venv", "*\n", ".venv/a.key")))

    def fresh_husky(self, root, marker="*", *names):
        """跑一個形狀後清掉，同一個 test 的下一個形狀不受前一個的檔案影響。"""
        try:
            return self.self_ignoring(root, marker, *(f"{root}/{n}" for n in (names or ("h", "pre-commit"))))
        finally:
            shutil.rmtree(self.wt / root.split("/")[0])

    def husky_blocked(self, root, marker="*", *names):
        return any("ignored" in p for p in self.fresh_husky(root, marker, *(names or ("h", "pre-commit", "id_rsa"))))

    def test_root_husky_passes(self):
        for marker in ("*", "*\n"):
            with self.subTest(marker=marker):
                self.assertEqual(self.fresh_husky(".husky/_", marker), [])

    def test_husky_below_root_is_blocked(self):
        for root in ("pkg/.husky/_", "a/b/.husky/_"):
            with self.subTest(root=root):
                self.assertTrue(self.husky_blocked(root))

    def test_husky_lookalike_paths_are_blocked(self):
        for root in (".husky/x", ".husky/_x", ".husky", "_", ".husky/_/sub"):
            with self.subTest(root=root):
                self.assertTrue(self.husky_blocked(root))

    def test_husky_marker_must_be_only_star(self):
        for marker in ("*\n!keep\n", "h\n"):
            with self.subTest(marker=marker):
                self.assertTrue(self.fresh_husky(".husky/_", marker, "keep.key", "h"))  # 沒被忽略的 keep.key 走「不乾淨」

    def test_non_generated_content_in_husky_is_blocked(self):
        for name in ("my-notes.env", "sub/precious.key", "sub/pre-commit.pem"):
            with self.subTest(name=name):
                self.assertTrue(any("ignored" in p for p in self.fresh_husky(".husky/_", "*", name)))

    def test_directory_named_like_husky_file_is_blocked(self):
        self.assertTrue(any("ignored" in p for p in self.fresh_husky(".husky/_", "*", "h/x.key")))

    def test_nested_repo_in_husky_is_blocked(self):
        (self.wt / ".husky" / "_" / "pre-push").mkdir(parents=True)
        git(self.wt / ".husky" / "_" / "pre-push", "init", "-q")
        self.assertTrue(any("ignored" in p for p in self.self_ignoring(".husky/_", "*", ".husky/_/h")))

    def test_tracked_file_in_husky_is_blocked(self):
        (self.wt / ".husky" / "_").mkdir(parents=True)
        (self.wt / ".husky" / "_" / "t").write_text("t\n")
        git(self.wt, "add", ".husky/_/t")
        git(self.wt, "commit", "-qm", "t")
        self.assertTrue(any("ignored" in p for p in self.self_ignoring(".husky/_", "*", ".husky/_/h", ".husky/_/id_rsa")))

    def test_symlinked_husky_marker_is_blocked(self):
        git(self.wt, "config", "core.excludesFile", str(self.root / "ex"))
        (self.root / "ex").write_text(".husky/_/h\n.husky/_/id_rsa\n.husky/_/.gitignore\n")
        (self.root / "star").write_text("*")
        (self.wt / ".husky" / "_").mkdir(parents=True)
        os.symlink(self.root / "star", self.wt / ".husky" / "_" / ".gitignore")
        self.assertTrue(any("ignored" in p for p in self.ignored(".husky/_/h", ".husky/_/id_rsa")))

    def test_nested_generic_dir_in_self_ignoring_root_passes(self):
        self.assertEqual(self.self_ignoring(".venv", "*\n", ".venv/lib/python/site.py", ".venv/build/x"), [])

    def test_other_file_in_dot_worktrees_is_blocked(self):
        (self.wt / ".worktrees" / "notes.md").write_text("n\n")
        self.assertTrue(any("notes.md" in p for p in self.check(self.m)))

    def test_nested_worktree_is_blocked(self):
        git(self.repo, "worktree", "add", "-q", "-b", "feat/n", str(self.wt / ".worktrees" / "n"), self.base)
        self.assertTrue(any("巢狀" in p for p in self.check(self.m)))


    def test_nested_worktree_in_rebuildable_dir_is_blocked(self):
        (self.wt / "node_modules").mkdir()
        git(self.repo, "worktree", "add", "-q", "-b", "feat/n", str(self.wt / "node_modules" / "n"), self.base)
        self.assertTrue(any("巢狀" in p for p in self.check(self.m)))



class IgnoredDefault(Base):
    """ignored 檔預設可清；Keep ignored 宣告保留就擋；憑證形狀除非列在 Disposable secrets 照擋。"""

    def setUp(self):
        super().setUp()
        self.m = self.rebase_merge()
        git(self.wt, "config", "core.excludesFile", str(self.root / "ex"))
        self.mode(self.FILES)

    # 檔案層：目錄不忽略，status 逐檔列出；目錄層：根目錄底下的目錄整個忽略，status 只列 `dir/`，腳本要自己往下走
    FILES = "*\n!*/\n!new.txt\n!a.txt\n!old.txt\n"
    DIRS = "/*/\n/.*\n/*.*\n/id_*\n/aws-*\n/kubeconfig\n!/a.txt\n!/new.txt\n!/old.txt\n"

    def mode(self, ex):
        (self.root / "ex").write_text(ex)

    def run_with(self, *rel, **over):
        for r in rel:
            p = self.wt / r
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("x\n")
        self.write(self.m, **over)
        return self.check(self.m)

    def test_build_artifacts_pass(self):
        rels = ("build/app.js", ".tools/gitleaks", ".react-router/types/a.d.ts", "test-results/r.json",
                "node_modules/p/i.js", "notes/todo.md")
        self.assertEqual(self.run_with(*rels), [])

    def test_keep_ignored_listed_is_blocked(self):
        problems = self.run_with("build/app.js", "notes/todo.md", Keep="build/app.js（手寫設定）")
        keep = [p for p in problems if "Keep ignored" in p]
        self.assertEqual(len(keep), 1, problems)
        self.assertIn("項目 2 個", keep[0])
        self.assertIn("'build/app.js'", keep[0])
        self.assertIn("'notes/todo.md'", keep[0])
        self.assertNotIn(".worktrees", keep[0])

    def test_keep_ignored_listed_blocks_even_rebuildable(self):
        self.assertTrue(any("Keep ignored" in p for p in self.run_with("node_modules/x", Keep="node_modules/x")))

    def test_missing_keep_ignored_is_blocked(self):
        self.assertTrue(any("Keep ignored" in p for p in self.run_with(Keep=None)))

    def test_missing_keep_ignored_blocks_even_without_ignored_files(self):
        self.assertTrue(self.run_with(Keep=None))

    def test_keep_ignored_continuation_is_blocked(self):
        self.assertTrue(any("Keep ignored" in p for p in self.run_with("build/a", Keep="無\n- build/a 要留")))

    def test_keep_ignored_repeated_is_blocked(self):
        self.assertTrue(any("Keep ignored" in p for p in self.run_with(extra="Keep ignored: build/a\n")))

    def test_credential_shapes_are_blocked(self):
        for ex in (self.FILES, self.DIRS):
            with self.subTest(ex=ex):
                self.mode(ex)
                self.credential_shapes_blocked()

    def credential_shapes_blocked(self):
        for rel in (".env", ".ENV", ".env.local", ".envrc", "prod.env", "secrets/x.pem", "src/Foo.PEM", "build/.env",
                    ".tools/sub/id_rsa", ".e\u200bnv", "ｃｅｒｔ.ｐｅｍ", ".env ", "android/key.properties",
                    "credentials.json", "aws-credentials", "upload.JKS", "AuthKey_X.p8", "cert.p12", "a.keystore",
                    "build/credentials/readme.txt", ".npmrc", "server.pem.bak", "server.key.old", "server.key~",
                    "serviceAccountKey.json", "credential.json", "token.json", "secrets.yml", "infra/terraform.tfstate",
                    "prod.tfvars", ".pypirc", "kubeconfig", ".pgpass", "x.ppk", "vault.kdbx", "client.ovpn",
                    ".htpasswd", "keystore.properties", "prod.env.local"):
            with self.subTest(rel=rel):
                try:
                    problems = self.run_with(rel)
                    self.assertTrue(any("憑證" in p for p in problems), problems)
                finally:
                    top = self.wt / rel.split("/")[0]
                    shutil.rmtree(top) if top.is_dir() else top.unlink()

    RECORDS = ".build/out/v5/records/0I/"
    CLASSES = "build/firebase_auth/tmp/kotlin-classes/release/io/flutter/plugins/firebase/auth/"

    def credential_verdicts(self, rels):
        """每條路徑單獨跑一次，回 {路徑: 有沒有憑證那條 problem}；兩種忽略模式都跑。"""
        out = {}
        for ex in (self.FILES, self.DIRS):
            self.mode(ex)
            for rel in rels:
                try:
                    out[(ex, rel)] = any("憑證" in p for p in self.run_with(rel))
                finally:
                    top = self.wt / rel.split("/")[0]
                    shutil.rmtree(top) if top.is_dir() else top.unlink()
        return out

    def test_compiled_artifacts_named_credential_pass(self):
        """issue #115：SDK 型別名含 Credential 的 class／dex 與 Xcode 索引 record 不是憑證。"""
        rels = (self.RECORDS + "ASCredentialIdentity.h-214US52E5C00I",
                ".build/app/DerivedData/Index.noindex/DataStore/v5/records/0W/ASPasswordCredential.h-1NJR0FODHHQ0W",
                self.CLASSES + "InternalAuthCredential$Companion.class",
                "build/a/.transforms/30fc/transformed/io/x/InternalAuthCredential$Companion.dex")
        verdicts = self.credential_verdicts(rels)
        self.assertFalse(any(verdicts.values()), verdicts)

    def test_credentials_in_compiled_artifact_dirs_still_blocked(self):
        """放行看檔名形狀，不看所在目錄；其他憑證形狀與目錄段照比。"""
        rels = tuple(d + n for d in (self.RECORDS, self.CLASSES)
                     for n in ("credentials.json", ".env", "server.pem", "client_secret_1.json"))
        rels += (self.CLASSES + "secrets.class", self.CLASSES + "Credential.class.bak", self.CLASSES + "Credential.class~",
                 self.CLASSES + "credentials.ｃｌａｓｓ", self.CLASSES + "Credential.class ", self.CLASSES + "aws-credential",
                 "build/lint-cache/androidx/credentials/Foo.class", self.RECORDS + "credentials.json-214US52E5C00I",
                 "build/x/ASCredentialIdentity.h-214US52E5C00I", ".build/records/0i/ASCredentialIdentity.h-214US52E5C00I",
                 self.RECORDS + "ASCredentialIdentity.h-214us52e5c00i", self.RECORDS + "id_rsa.h-214US52E5C00I",
                 "build/0I/ASCredentialIdentity.h-214US52E5C00I", "notes/records/AA/aws_credential.c-ZZ")
        verdicts = self.credential_verdicts(rels)
        self.assertTrue(all(verdicts.values()), [k for k, v in verdicts.items() if not v])

    def test_disposable_secret_listed_exactly_passes(self):
        self.mode(self.DIRS)
        self.assertEqual(self.run_with("build/.env", ".env.test",
                                       extra="Disposable secrets: build/.env, .env.test\n"), [])

    def test_disposable_secret_other_path_is_blocked(self):
        problems = self.run_with("build/.env", "build/b.pem", extra="Disposable secrets: build/.env\n")
        self.assertTrue(any("build/b.pem" in p for p in problems))

    def test_disposable_secret_dir_does_not_cover_contents(self):
        self.assertTrue(any("憑證" in p for p in self.run_with("build/.env", extra="Disposable secrets: build\n")))

    def test_disposable_secret_credential_dir_does_not_cover_contents(self):
        self.mode(self.DIRS)
        problems = self.run_with("build/credentials/prod-token", extra="Disposable secrets: build/credentials\n")
        self.assertTrue(any("build/credentials/prod-token" in p for p in problems), problems)

    def test_all_secret_paths_are_listed(self):
        self.mode(self.DIRS)
        problems = self.run_with(*(f"build/k{i}.pem" for i in range(12)))
        msg = next(p for p in problems if "憑證" in p)
        self.assertIn("12 個", msg)
        self.assertTrue(all(f"build/k{i}.pem" in msg for i in range(12)), msg)

    def test_keep_ignored_variants_are_blocked(self):
        """寫法變形時嚴格解析抓不到這欄，不能被當成「無」。"""
        for line in ("- Keep ignored: notes/todo.md", "**Keep ignored**: notes/todo.md", "Keep ignored：notes/todo.md",
                     "keep ignored: notes/todo.md", "Keep Ignored: notes/todo.md", " Keep ignored: notes/todo.md",
                     "Keep ignored : notes/todo.md"):
            with self.subTest(line=line):
                path = self.wt / ".worktrees" / "result.md"
                self.run_with("notes/todo.md")
                path.write_text(path.read_text(encoding="utf-8").replace("Keep ignored: 無", line), encoding="utf-8")
                problems = self.check(self.m)
                self.assertTrue(any("Keep ignored" in p for p in problems), problems)

    def test_keep_ignored_hidden_after_other_field_is_blocked(self):
        for key in ("Keep ignored", "Keep-ignored", "Keep  ignored", "Keep\tignored", "Keep_ignored", "KeepIgnored",
                    "Ｋeep ignored", "Keep\u200bignored"):
            with self.subTest(key=key):
                path = self.wt / ".worktrees" / "result.md"
                self.run_with("notes/todo.md")
                text = path.read_text(encoding="utf-8").replace(
                    "Files changed: new.txt", f"Files changed: new.txt — {key}: notes/todo.md")
                path.write_text(text, encoding="utf-8")
                self.assertTrue(any("Keep ignored 出現不只一次" in p for p in self.check(self.m)))

    def hidden_keep(self, key):
        path = self.wt / ".worktrees" / "result.md"
        self.run_with("notes/todo.md")
        text = path.read_text(encoding="utf-8").replace(
            "Files changed: new.txt", f"Files changed: new.txt — {key}: notes/todo.md")
        path.write_text(text, encoding="utf-8")
        return self.check(self.m)

    def test_characters_outside_whitelist_are_blocked(self):
        """同形字與組合字元列舉不完，白名單外的字元一律擋。"""
        for key in ("\u041a\u0435\u0435\u0440 ignored", "Keep ignor\u0435d", "Ke\u034fep ignored",
                    "Kee\ufe0fp ignored", "Keep\u00a0ignored", "Kee\u3099p ignored", "Keep ign\uffb7red"):
            with self.subTest(key=key):
                self.assertTrue(any("白名單外的字元" in p for p in self.hidden_keep(key)))

    def test_html_entity_is_blocked(self):
        for key in ("Keep&nbsp;ignored", "Keep&#32;ignored"):
            with self.subTest(key=key):
                self.assertTrue(any("HTML entity" in p for p in self.hidden_keep(key)))

    def test_letters_split_by_spaces_are_blocked(self):
        self.assertTrue(any("Keep ignored 出現不只一次" in p for p in self.hidden_keep("K e e p ignored")))

    def test_usual_chinese_notes_pass(self):
        extra = ("\n## 備註\n- 測試：155 tests OK → 全綠（`python3 -m unittest`）。\n"
                 "- 後續：「Windows 機」未驗證……§3 第 5 條 × 2 處；注音ㄅ、假名テスト、全形（１２３）。\n")
        self.assertEqual(self.run_with("build/a", extra=extra), [])

    def test_bare_repo_listed_item_by_item_is_blocked(self):
        """`mirror/*` 這種規則讓 status 逐項列出 bare repo 的內容，不會走到目錄走訪。"""
        self.mode("mirror/*\n")
        subprocess.run(["git", "init", "-q", "--bare", str(self.wt / "mirror")], check=True)
        self.assertTrue(any("巢狀 git repo" in p and "mirror" in p for p in self.run_with()))

    def test_uppercase_git_dir_in_ignored_dir_is_blocked(self):
        self.mode(self.DIRS)
        (self.wt / "vendor" / "lib").mkdir(parents=True)
        git(self.wt / "vendor" / "lib", "init", "-q")
        os.rename(self.wt / "vendor" / "lib" / ".git", self.wt / "vendor" / "lib" / ".GIT")
        self.assertTrue(any("巢狀 git repo" in p for p in self.run_with("vendor/lib/x.c")))

    def test_uppercase_gitfile_in_ignored_dir_is_blocked(self):
        """gitfile 不是 bare repo 的形狀，只能靠 `.git` 不分大小寫的比對接住。"""
        self.mode(self.DIRS)
        (self.wt / "vendor").mkdir()
        (self.wt / "vendor" / ".GIT").write_text("gitdir: /elsewhere\n")
        self.assertTrue(any("vendor/.GIT" in p for p in self.run_with("vendor/x.c")))

    def test_bare_repo_in_ignored_dir_is_blocked(self):
        self.mode(self.DIRS)
        (self.wt / "cache").mkdir()
        subprocess.run(["git", "init", "-q", "--bare", str(self.wt / "cache" / "mirror.git")], check=True)
        self.assertTrue(any("cache/mirror.git" in p for p in self.run_with("cache/x")))

    def test_disposable_secrets_repeated_is_blocked(self):
        extra = "Disposable secrets: .env\nDisposable secrets: .env\n"
        self.assertTrue(any("Disposable secrets" in p for p in self.run_with(".env", extra=extra)))

    def test_disposable_secrets_continuation_is_blocked(self):
        problems = self.run_with(".env", extra="Disposable secrets: 無\n- .env\n")
        self.assertTrue(any("Disposable secrets 欄後面有延續行" in p for p in problems), problems)

    def test_build_artifacts_pass_as_ignored_dirs(self):
        self.mode(self.DIRS)
        self.assertEqual(self.run_with("build/x/app.js", ".tools/gitleaks", ".react-router/a", "test-results/r"), [])

    def test_nested_repo_in_ignored_dir_is_blocked(self):
        self.mode(self.DIRS)
        (self.wt / "vendor" / "lib").mkdir(parents=True)
        git(self.wt / "vendor" / "lib", "init", "-q")
        self.assertTrue(any("巢狀 git repo" in p for p in self.run_with("vendor/lib/x.c")))

    def test_gitfile_in_ignored_dir_is_blocked(self):
        (self.wt / "vendor").mkdir()
        (self.wt / "vendor" / ".git").write_text("gitdir: /elsewhere\n")
        self.assertTrue(any("巢狀 git repo" in p for p in self.run_with("vendor/x.c")))

    def test_unreadable_ignored_dir_is_blocked(self):
        self.mode(self.DIRS)
        if os.geteuid() == 0:
            self.skipTest("root 讀得到 000 目錄")
        locked = self.wt / "build" / "locked"
        locked.mkdir(parents=True)
        (locked / "f").write_text("x\n")
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o755)
        self.assertTrue(any("讀不完" in p for p in self.run_with("build/a")))

    def test_rebuildable_dir_contents_are_not_walked(self):
        """舊白名單照舊整包放行（新版是舊版的超集）。"""
        self.mode(self.DIRS)
        self.assertEqual(self.run_with("node_modules/forge/tests/server.pem"), [])

    def test_swiftpm_checkouts_in_ignored_build_dir_pass(self):
        self.mode(self.DIRS)
        (self.wt / "example/build/ios/SourcePackages/checkouts/lib").mkdir(parents=True)
        git(self.wt / "example/build/ios/SourcePackages/checkouts/lib", "init", "-q")
        subprocess.run(["git", "init", "-q", "--bare", str(self.wt / "example/build/ios/SourcePackages/repositories/lib-1a")],
                       check=True)
        self.assertEqual(self.run_with("example/build/ios/SourcePackages/checkouts/lib/Package.swift"), [])

    def test_swiftpm_dir_ignored_by_its_own_rule_passes(self):
        self.mode("SourcePackages/\n")
        (self.wt / "SourcePackages/checkouts/lib").mkdir(parents=True)
        git(self.wt / "SourcePackages/checkouts/lib", "init", "-q")
        self.assertEqual(self.run_with("SourcePackages/checkouts/lib/Package.swift"), [])

    def test_swiftpm_contents_listed_item_by_item_pass(self):
        self.assertEqual(self.run_with("build/SourcePackages/artifacts/key.pem"), [])

    def test_nested_repo_beside_swiftpm_dir_is_blocked(self):
        self.mode(self.DIRS)
        (self.wt / "build/ios/checkouts/lib").mkdir(parents=True)
        git(self.wt / "build/ios/checkouts/lib", "init", "-q")
        self.assertTrue(any("巢狀 git repo" in p for p in self.run_with("build/ios/SourcePackages/x")))

    def test_lowercase_swiftpm_name_is_blocked(self):
        self.mode(self.DIRS)
        self.assertTrue(any("憑證形狀" in p for p in self.run_with("build/sourcepackages/key.pem")))

    def test_file_named_like_swiftpm_dir_is_scanned(self):
        problems = self.run_with("credentials/SourcePackages")
        self.assertTrue(any("credentials/SourcePackages" in p for p in problems), problems)

    def test_flutter_ephemeral_env_passes(self):
        self.mode("Flutter/ephemeral/\n")
        self.assertEqual(self.run_with("example/ios/Flutter/ephemeral/flutter_native_integration.env"), [])

    def test_flutter_ephemeral_inside_ignored_dir_passes(self):
        self.mode(self.DIRS)
        self.assertEqual(self.run_with("example/ios/Flutter/ephemeral/flutter_native_integration.env"), [])

    def test_ephemeral_without_flutter_parent_is_blocked(self):
        self.mode(self.DIRS)
        for rel in ("example/ios/ephemeral/a.env", "example/Flutter/x/ephemeral/a.env", "ephemeral/Flutter/a.env"):
            with self.subTest(rel):
                self.assertTrue(any("憑證形狀" in p for p in self.run_with(rel)), rel)


class NestedRebuildableGuards(Base):
    """產物目錄的放行只給沒有 tracked 檔、本身不是 git repo 的目錄。"""

    def deliver(self, *tracked):
        for rel in tracked:
            f = self.wt / rel
            f.parent.mkdir(parents=True)
            f.write_text("t\n")
        git(self.wt, "add", ".")
        git(self.wt, "commit", "-q", "--amend", "-m", "feat")
        self.head = git(self.wt, "rev-parse", "HEAD")
        self.m = self.rebase_merge()
        self.write(self.m)

    def test_ignored_secret_beside_tracked_files_is_blocked(self):
        self.deliver("pkg/SourcePackages/tracked.txt", "ios/Flutter/ephemeral/tracked.txt")
        (self.wt / "pkg/SourcePackages/prod.env").write_text("s\n")
        (self.wt / "ios/Flutter/ephemeral/prod.env").write_text("s\n")
        for authorized in (False, True):
            problems = self.check(self.m, authorized=authorized)
            self.assertTrue(any("pkg/SourcePackages/prod.env" in p and "ios/Flutter/ephemeral/prod.env" in p
                                for p in problems), problems)

    def test_nested_repo_beside_tracked_files_is_blocked(self):
        self.deliver("pkg/SourcePackages/tracked.txt")
        (self.repo / ".git" / "info" / "exclude").write_text(".worktrees/\nvendor/\n")
        (self.wt / "pkg/SourcePackages/vendor").mkdir()
        git(self.wt / "pkg/SourcePackages/vendor", "init", "-q")
        self.assertTrue(any("巢狀 git repo" in p for p in self.check(self.m)))

    def test_swiftpm_dir_that_is_itself_a_repo_is_blocked(self):
        self.deliver()
        (self.repo / ".git" / "info" / "exclude").write_text(".worktrees/\nbuild/\n")
        (self.wt / "build/SourcePackages").mkdir(parents=True)
        git(self.wt / "build/SourcePackages", "init", "-q")
        (self.wt / "build/SourcePackages/f").write_text("x\n")
        self.assertTrue(any("巢狀 git repo" in p for p in self.check(self.m)))


class Authorized(Base):
    """--user-authorized：result.md 只採用 Disposable secrets，git／gh 的證據、憑證形狀與巢狀 repo 照擋。"""

    STALE = dict(Status="ready for authorization", Pending="merge 與推 tag", Blocker="等 review", Dirty="3",
                 Cand="1234567", Worktree="/elsewhere", Branch="other", Base="1111111, 2222222",
                 extra="備註：這個 session 開了兩個 PR\n")

    def setUp(self):
        super().setUp()
        self.m = self.rebase_merge()

    def test_stale_self_report_passes_only_when_authorized(self):
        self.write("aaaaaaa, bbbbbbb", **self.STALE)
        self.assertEqual(self.check(self.m, authorized=True), [])
        problems = self.check(self.m)
        for reason in ("Status", "Pending authorization", "Blocker", "Worktree 欄"):
            self.assertTrue(any(reason in p for p in problems), (reason, problems))

    def test_no_result_md_passes_only_when_authorized(self):
        self.assertEqual(self.check(self.m, authorized=True), [])
        self.assertEqual(self.check(self.m), ["沒有 .worktrees/result.json 或 result.md，來源不明"])

    def test_merge_commit_passes(self):
        git(self.repo, "reset", "-q", "--hard", self.base)
        git(self.repo, "push", "-qf", "origin", "main")
        m = self.merge_commit()
        self.assertEqual(self.check(m, authorized=True), [])

    def blocked(self, needle, **kw):
        problems = self.check(kw.pop("merged", self.m), authorized=True, **kw)
        self.assertTrue(any(needle in p for p in problems), problems)

    def test_keep_ignored_declaration_is_not_read(self):
        """2026-11-23 使用者決定：授權清時交付已合併就夠，Keep 宣告與保護它的字元白名單、HTML entity 都不看。"""
        (self.repo / ".git" / "info" / "exclude").write_text(".worktrees/\nnotes/\n")
        (self.wt / "notes").mkdir()
        (self.wt / "notes" / "todo.md").write_text("n\n")
        for over in (dict(Keep="notes/todo.md"), dict(Keep="無（但 notes 要留）"), dict(Keep=None),
                     dict(extra="Keep ignored: notes.md\n"), dict(extra="備註：Keep-ignored 見上\n"),
                     dict(extra="備註：≥ 兩個 PR ✅\n"), dict(extra="K\u0435ep ignored: notes.md\n"),
                     dict(extra="&#75;eep ignored: notes.md\n"), dict(extra="Keep&nbsp;ignored: notes.md 要留\n")):
            with self.subTest(over):
                self.write(self.m, **over)
                self.assertEqual(self.check(self.m, authorized=True), [])
                self.assertTrue(self.check(self.m))

    def test_result_md_that_is_not_a_regular_file_blocks(self):
        d = self.wt / ".worktrees"
        d.mkdir()
        (d / "result.md").mkdir()
        self.blocked("不是一般檔")
        (d / "result.md").rmdir()
        (d / "result.md").symlink_to(self.root / "nope")
        self.blocked("不是一般檔")

    def test_disposable_secrets_from_another_worktree_are_ignored(self):
        (self.wt / "x.env").write_text("s\n")
        self.write(self.m, extra="Disposable secrets: x.env\n")
        self.assertEqual(self.check(self.m, authorized=True), [])
        self.write(self.m, Worktree=str(self.root / "other"), extra="Disposable secrets: x.env\n")
        self.blocked("憑證形狀")

    def test_disposable_secrets_need_a_well_formed_result_md(self):
        """授權模式丟掉的寫法問題不能反過來讓 Disposable secrets 生效：第二行 Worktree 就是一例。"""
        (self.wt / "x.env").write_text("s\n")
        self.write(self.m, Status="ready for authorization", Pending="merge", extra="Disposable secrets: x.env\n")
        self.assertEqual(self.check(self.m, authorized=True), [])
        for extra in ("Worktree: /other\n", "Status: working\n", "備註：✅\n", "備註&nbsp;\n"):
            with self.subTest(extra):
                self.write(self.m, extra=extra + "Disposable secrets: x.env\n")
                self.blocked("憑證形狀")
        with self.subTest("Disposable secrets 後面有延續行"):
            self.write(self.m, extra="Disposable secrets: x.env\n- 見上\n")
            self.blocked("憑證形狀")

    def test_pr_without_merge_commit_blocks(self):
        self.blocked("PR 沒有 merge commit", mergeCommit=None)
        self.blocked("PR 沒有 merge commit", mergeCommit={"oid": self.m[:12]})
        self.blocked("PR 沒有 merge commit", mergeCommit={"oid": "main"})

    def test_base_ref_oid_required(self):
        self.blocked("baseRefOid", baseRefOid=None)
        self.blocked("baseRefOid", baseRefOid="main")
        self.blocked("baseRefOid", baseRefOid="0" * 40)
        self.blocked("baseRefOid", baseRefOid=self.base[:7])
        self.blocked("baseRefOid", baseRefOid=self.base[:12])
        self.blocked("baseRefOid", baseRefOid=self.base.upper())
        self.blocked("baseRefOid", baseRefOid=["x"])

    def test_base_ref_oid_that_contains_head_blocks(self):
        """merge-base 等於 HEAD 時 diff 是空的，交付清單只剩 gh 的 files：擋下，不當成通過。"""
        git(self.repo, "reset", "-q", "--hard", self.base)
        git(self.repo, "push", "-qf", "origin", "main")
        m = self.merge_commit()
        self.blocked("baseRefOid", merged=m, baseRefOid=m)

    def test_rename_merged_by_merge_commit_with_old_path_back_on_base_blocks(self):
        git(self.repo, "reset", "-q", "--hard", self.base)
        git(self.repo, "push", "-qf", "origin", "main")
        git(self.wt, "mv", "old.txt", "renamed.txt")
        git(self.wt, "commit", "-qm", "mv")
        self.head = git(self.wt, "rev-parse", "HEAD")
        m = self.merge_commit()
        (self.repo / "old.txt").write_text("old\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "old path back")
        git(self.repo, "push", "-q", "origin", "main")
        problems = self.check(m, authorized=True, files=[{"path": "new.txt"}, {"path": "renamed.txt"}], changedFiles=2)
        self.assertTrue(any("old.txt" in p for p in problems), problems)

    def test_keep_ignored_continuation_passes(self):
        self.write(self.m)
        f = self.wt / ".worktrees" / "result.md"
        f.write_text(f.read_text(encoding="utf-8").replace("Keep ignored: 無\n", "Keep ignored: 無\n- notes.md\n"), encoding="utf-8")
        self.assertEqual(self.check(self.m, authorized=True), [])
        self.assertTrue(any("Keep ignored 欄後面不是下一個欄位" in p for p in self.check(self.m)))

    def test_disposable_secrets_format_still_blocks(self):
        (self.wt / "x.env").write_text("s\n")
        self.write(self.m, extra="Disposable secrets: x.env\nDisposable secrets: x.env\n")
        self.blocked("Disposable secrets")

    def test_credential_and_nested_repo_still_block(self):
        (self.wt / "x.env").write_text("s\n")
        self.blocked("憑證形狀")
        (self.wt / "x.env").unlink()
        (self.repo / ".git" / "info" / "exclude").write_text(".worktrees/\nvendor/\n")
        (self.wt / "vendor" / "lib").mkdir(parents=True)
        git(self.wt / "vendor" / "lib", "init", "-q")
        self.blocked("巢狀 git repo")

    def test_dirty_tree_still_blocks(self):
        (self.wt / "u.txt").write_text("u\n")
        self.blocked("不乾淨")

    def test_other_file_in_dot_worktrees_still_blocks(self):
        (self.wt / ".worktrees").mkdir()
        (self.wt / ".worktrees" / "notes.md").write_text("n\n")
        self.blocked(".worktrees/ 內除了 result.json／result.md 還有別的")

    def test_pr_evidence_still_required(self):
        self.blocked("OPEN", state="OPEN")
        self.blocked("HEAD 有不在 origin/main 的 commit", headRefOid="0" * 40)
        self.blocked("merge commit 不在", mergeCommit={"oid": self.head})
        self.blocked("PR 的檔案清單", files=[])
        with mock.patch.object(wcc, "query_prs", return_value=None):
            self.assertTrue(any("PR 查不到" in p for p in wcc.evaluate(str(self.repo), str(self.wt), authorized=True)[0]))

    def test_base_advanced_over_same_file_passes(self):
        (self.repo / "new.txt").write_text("changed\n")
        git(self.repo, "commit", "-qam", "later")
        git(self.repo, "push", "-q", "origin", "main")
        self.assertEqual(self.check(self.m, authorized=True), [])

    def test_base_deletes_delivered_file_still_blocks(self):
        git(self.repo, "rm", "-q", "new.txt")
        git(self.repo, "commit", "-qm", "del")
        git(self.repo, "push", "-q", "origin", "main")
        self.blocked("撤回")

    def test_rename_with_old_path_still_on_base_still_blocks(self):
        """交付清單的起點由 merge-base 算：gh 的 files 只列更名後的新路徑，舊路徑要靠這段 diff 補上。"""
        git(self.wt, "mv", "old.txt", "renamed.txt")
        git(self.wt, "commit", "-qm", "mv")
        self.head = git(self.wt, "rev-parse", "HEAD")
        (self.repo / "renamed.txt").write_text("old\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "partial")
        git(self.repo, "push", "-q", "origin", "main")
        problems = self.check(git(self.repo, "rev-parse", "HEAD"), authorized=True,
                              files=[{"path": "new.txt"}, {"path": "renamed.txt"}], changedFiles=2)
        self.assertTrue(any("old.txt" in p for p in problems), problems)

    def test_idle_check_still_applies(self):
        with mock.patch.object(wcc, "check_idle", return_value=["claude session 6 狀態是 working"]):
            self.blocked("working")

    def test_selection_still_applies(self):
        self.assertIn("這是 main worktree", wcc.evaluate(str(self.repo), str(self.repo), authorized=True)[0])
        git(self.repo, "worktree", "lock", str(self.wt))
        self.addCleanup(git, self.repo, "worktree", "unlock", str(self.wt))
        self.blocked("lock")

    def test_flag_reaches_evaluate(self):
        for argv, expected in ((["--user-authorized"], True), ([], False)):
            with mock.patch.object(wcc, "evaluate", return_value=(["x"], {})) as ev, \
                    mock.patch.object(wcc.sys, "argv", ["x", "--repo", "r", "--worktree", "w", "--json", *argv]), \
                    mock.patch("builtins.print"):
                self.assertEqual(wcc.main(), 1)
            self.assertEqual(ev.call_args.kwargs, {"authorized": expected})


class DoneBase(Base):
    """issue #104 測試共用：依 branch 回不同 PR 陣列。"""

    def pr(self, number, head, state, start, merged=None):
        files = [f.strip('"') for f in git(self.wt, "diff", "--name-only", start, head).splitlines()]
        return {"number": number, "state": state, "headRefOid": head, "baseRefName": "main", "baseRefOid": start,
                "mergeCommit": {"oid": merged} if merged else None, "mergedAt": "2001-01-01T00:00:00Z" if merged else None,
                "url": f"https://github.com/acme/widgets/pull/{number}", "files": [{"path": f} for f in files],
                "changedFiles": len(files)}

    def judge(self, by_branch, authorized=False):
        with mock.patch.object(wcc, "query_prs", side_effect=lambda repo, b: list(by_branch.get(b, []))):
            return wcc.evaluate(str(self.repo), str(self.wt), authorized=authorized)[0]

    def commit(self, name):
        (self.wt / name).write_text(name + "\n")
        git(self.wt, "add", ".")
        with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": "2000-06-02T00:00:00Z"}):
            git(self.wt, "commit", "-qm", name)
        return git(self.wt, "rev-parse", "HEAD")

    def merge(self, head, day):
        with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": f"2001-01-0{day}T00:00:00Z"}):
            git(self.repo, "cherry-pick", head)
        git(self.repo, "push", "-q", "origin", "main")
        return git(self.repo, "rev-parse", "HEAD")

    def no_commit(self):
        """換成一個剛從 base 開、沒做過 commit 的 worktree（reset 掉 commit 會被 reflog 那條擋）。"""
        self.wt = self.root / "wt-fresh"
        git(self.repo, "worktree", "add", "-q", "-b", "feat/x2", str(self.wt), self.base)
        self.head = self.base


class DoneSignal(DoneBase):
    """session 自報只有 Status: done，merge 由 PR 與 git 推導，不以「恰好一個 PR」為前提。"""

    def test_single_pr_open_then_merged_without_touching_result(self):
        self.write(self.base, Status="done")
        open_ = self.judge({"feat/x": [self.pr(1, self.head, "OPEN", self.base)]})
        self.assertTrue(any("OPEN 的 PR：#1 https://github.com/acme/widgets/pull/1" in p for p in open_), open_)
        m = self.merge(self.head, 1)
        self.assertEqual(self.judge({"feat/x": [self.pr(1, self.head, "MERGED", self.base, m)]}), [])

    def test_second_pr_still_in_progress_blocks(self):
        h1 = self.head
        m1 = self.merge(h1, 1)
        h2 = self.commit("second.txt")
        self.write(m1, Status="working")
        first = self.pr(1, h1, "MERGED", self.base, m1)
        self.assertTrue(self.judge({"feat/x": [first]}))
        self.assertTrue(self.judge({"feat/x": [self.pr(2, h2, "OPEN", m1), first]}))

    def test_two_merged_prs_done_passes(self):
        h1 = self.head
        m1 = self.merge(h1, 1)
        h2 = self.commit("second.txt")
        m2 = self.merge(h2, 2)
        self.write(m2, Status="done")
        self.assertEqual(self.judge({"feat/x": [self.pr(2, h2, "MERGED", m1, m2), self.pr(1, h1, "MERGED", self.base, m1)]}), [])

    def test_one_merged_one_open_names_the_open_pr(self):
        h1 = self.head
        m1 = self.merge(h1, 1)
        h2 = self.commit("second.txt")
        self.write(m1, Status="done")
        problems = self.judge({"feat/x": [self.pr(2, h2, "OPEN", m1), self.pr(1, h1, "MERGED", self.base, m1)]})
        self.assertTrue(any("OPEN 的 PR：#2 https://github.com/acme/widgets/pull/2" in p for p in problems), problems)
        self.assertFalse(any("#1" in p for p in problems), problems)

    def test_no_pr_no_commit_done_passes(self):
        self.no_commit()
        self.write(self.base, Status="done")
        self.assertEqual(self.judge({}), [])
        self.assertEqual(self.judge({"feat/x2": [self.pr(1, self.base, "CLOSED", self.base)]}), [])

    def test_no_pr_with_uncommitted_change_blocks(self):
        self.no_commit()
        self.write(self.base, Status="done")
        (self.wt / "a.txt").write_text("changed\n")
        self.assertTrue(any("工作區不乾淨" in p for p in self.judge({})))

    def test_no_pr_with_commit_not_in_base_blocks(self):
        self.write(self.base, Status="done")
        for prs in ({}, {"feat/x": [self.pr(1, self.head, "CLOSED", self.base)]}):
            with self.subTest(prs):
                self.assertTrue(any("不在 origin/main 的 commit" in p for p in self.judge(prs)))
                self.assertTrue(any("不在 origin/main 的 commit" in p for p in self.judge(prs, authorized=True)))

    def test_status_not_done_blocks_unless_authorized(self):
        self.no_commit()
        for status in ("working", "blocked", "awaiting verification", "ready for authorization", "unknown", None):
            with self.subTest(status):
                if status is None:
                    self.write(self.base, extra="")
                    rp = self.wt / ".worktrees" / "result.md"
                    rp.write_text(rp.read_text().replace("Status: merged\n", ""))
                else:
                    self.write(self.base, Status=status)
                self.assertTrue(any("不是 done" in p for p in self.judge({})))
                self.assertEqual(self.judge({}, authorized=True), [])

    def test_legacy_merged_status_is_accepted(self):
        self.no_commit()
        self.write(self.base, Status="merged")
        self.assertEqual(self.judge({}), [])

    def test_merged_then_reset_to_base_passes_until_base_reverts(self):
        m = self.merge(self.head, 1)
        first = self.pr(1, self.head, "MERGED", self.base, m)
        git(self.wt, "fetch", "-q", "origin")
        git(self.wt, "reset", "-q", "--hard", "origin/main")
        self.write(m, Status="done")
        self.assertEqual(self.judge({"feat/x": [first]}), [])
        git(self.repo, "rm", "-q", "new.txt")
        git(self.repo, "commit", "-qm", "revert")
        git(self.repo, "push", "-q", "origin", "main")
        self.assertTrue(any("交付內容" in p for p in self.judge({"feat/x": [first]})))

    def test_done_then_more_commits_blocks(self):
        m = self.merge(self.head, 1)
        first = self.pr(1, self.head, "MERGED", self.base, m)
        self.write(m, Status="done")
        rp = self.wt / ".worktrees" / "result.md"
        os.utime(rp, (time.time() - 100, time.time() - 100))
        (self.wt / "more.txt").write_text("m\n")
        git(self.wt, "add", ".")
        git(self.wt, "commit", "-qm", "more")
        problems = self.judge({"feat/x": [first]})
        self.assertTrue(any("reflog" in p for p in problems), problems)
        self.assertTrue(any("不在 origin/main 的 commit" in p for p in problems), problems)


class FallbackLeftovers(DoneBase):
    """沒有 head 等於 HEAD 的 MERGED PR 時，HEAD 停在 base 上證明不了工作沒被丟下（#104 對抗性探測 P01–P08）。"""

    def test_detached_commit_then_back_to_base_blocks(self):
        self.no_commit()
        git(self.wt, "checkout", "-q", "--detach")
        self.commit("work.txt")
        git(self.wt, "checkout", "-q", "feat/x2")
        self.write(self.base, Status="done")
        for authorized in (False, True):
            self.assertTrue(any("reflog 上有不在預設 branch" in p for p in self.judge({}, authorized)))

    def test_unpushed_commit_reset_away_blocks(self):
        m = self.merge(self.head, 1)
        first = self.pr(1, self.head, "MERGED", self.base, m)
        self.commit("second.txt")  # 第二輪的 commit 沒推
        git(self.wt, "fetch", "-q", "origin")
        git(self.wt, "reset", "-q", "--hard", "origin/main")
        self.write(m, Status="done")
        self.assertTrue(any("reflog 上有不在預設 branch" in p for p in self.judge({"feat/x": [first]})))

    def test_stash_on_this_branch_blocks(self):
        self.no_commit()
        (self.wt / "a.txt").write_text("wip\n")
        git(self.wt, "stash", "push", "-q", "-m", "wip")
        self.write(self.base, Status="done")
        self.assertTrue(any("git stash" in p for p in self.judge({})))

    def test_unreadable_pr_state_blocks(self):
        self.no_commit()
        self.write(self.base, Status="done")
        for state in (None, "open"):
            with self.subTest(state):
                p = self.pr(1, self.base, "OPEN", self.base)
                p["state"] = state
                self.assertTrue(any("state" in x for x in self.judge({"feat/x2": [p]})))

    def test_origin_head_pointing_at_own_branch_blocks(self):
        self.no_commit()
        self.commit("work.txt")
        git(self.wt, "push", "-q", "origin", "feat/x2")
        git(self.root / "o.git", "symbolic-ref", "HEAD", "refs/heads/feat/x2")
        self.write(self.base, Status="done")
        self.assertTrue(any("預設 branch feat/x2" in p for p in self.judge({})))


class MultipleBranches(DoneBase):
    """同一個 worktree 先後開過多條 branch：#104 之前只看現在這條（舊 branch 的 PR 還開著也放行），現在逐條推導。"""

    def setUp(self):
        super().setUp()
        self.old = self.head
        git(self.wt, "switch", "-qc", "feat/y", self.base)
        self.head = self.commit("y.txt")
        self.m = self.merge(self.head, 2)
        self.current = self.pr(2, self.head, "MERGED", self.base, self.m)
        self.write(self.m, Status="done")

    def test_old_branch_with_open_pr_blocks(self):
        for authorized in (False, True):
            problems = self.judge({"feat/y": [self.current], "feat/x": [self.pr(1, self.old, "OPEN", self.base)]}, authorized)
            self.assertTrue(any(p.startswith("branch feat/x") and "#1" in p for p in problems), problems)

    def test_old_branch_with_unpushed_commit_blocks(self):
        problems = self.judge({"feat/y": [self.current]})
        self.assertTrue(any(p.startswith("branch feat/x") and "不在 origin/main" in p for p in problems), problems)

    def test_old_branch_merged_passes(self):
        m1 = self.merge(self.old, 3)
        self.assertEqual(self.judge({"feat/y": [self.current], "feat/x": [self.pr(1, self.old, "MERGED", self.base, m1)]}), [])

    def test_old_branch_deleted_is_not_checked(self):
        git(self.repo, "branch", "-D", "feat/x")
        self.assertEqual(self.judge({"feat/y": [self.current]}), [])

    def test_old_branch_renamed_into_current_pr_passes(self):
        """在 Orca 自動命名的 branch 上 commit，之後 switch -c 換名開 PR、rebase merge：舊 branch 的 commit 已在現在 HEAD 上。"""
        git(self.wt, "switch", "-q", "feat/x")
        git(self.wt, "switch", "-qc", "feat/z")
        self.head = self.commit("z.txt")
        m = self.merge(self.old, 3)
        m = self.merge(self.head, 4)
        current = self.pr(3, self.head, "MERGED", self.base, m)
        self.write(m, Status="done")
        self.assertEqual(self.judge({"feat/z": [current], "feat/y": [self.current]}), [])
        problems = self.judge({"feat/z": [current], "feat/y": [self.current], "feat/x": [self.pr(1, self.old, "OPEN", self.base)]})
        self.assertTrue(any(p.startswith("branch feat/x") and "#1" in p for p in problems), problems)

    def test_branch_checked_out_in_main_worktree_is_skipped(self):
        git(self.wt, "switch", "-q", "--detach")
        git(self.repo, "switch", "-q", "feat/x")  # 舊 branch 正被主 checkout 用著：不屬於這個 worktree
        git(self.wt, "switch", "-q", "feat/y")
        self.write(self.m, Status="done")
        self.assertEqual(self.judge({"feat/y": [self.current]}), [])


class HeadOidLength(DoneBase):
    """gh 的 headRefOid 也要和這個 repo 的 SHA 一樣長：另一種長度的值在這裡只會是 ref 名，不能當成已交付的 head。"""

    HASH, OTHER = "sha1", "a" * 64

    def setUp(self):
        env = mock.patch.dict(os.environ, {"GIT_DEFAULT_HASH": self.HASH})
        env.start()
        self.addCleanup(env.stop)
        super().setUp()
        self.assertNotEqual(len(self.head), len(self.OTHER))

    def test_merged_then_reset_to_base_passes(self):
        m = self.merge(self.head, 1)
        first = self.pr(1, self.head, "MERGED", self.base, m)
        git(self.wt, "fetch", "-q", "origin")
        git(self.wt, "reset", "-q", "--hard", "origin/main")
        self.write(m, Status="done")
        self.assertEqual(self.judge({"feat/x": [first]}), [])

    def test_ref_named_like_an_oid_does_not_cover_a_dropped_commit(self):
        self.no_commit()
        git(self.wt, "checkout", "-q", "--detach")
        dropped = self.commit("work.txt")
        git(self.wt, "checkout", "-q", "feat/x2")
        git(self.repo, "update-ref", f"refs/heads/{self.OTHER}", dropped)
        self.write(self.base, Status="done")
        old = dict(self.pr(1, self.head, "MERGED", self.base, self.base), headRefOid=self.OTHER,
                   files=[{"path": "a.txt"}], changedFiles=1)
        for authorized in (False, True):
            problems = self.judge({"feat/x2": [old]}, authorized)
            self.assertTrue(any("reflog 上有不在預設 branch" in p for p in problems), problems)

    def test_ref_named_like_an_oid_is_not_an_earlier_head(self):
        """head 不是完整 SHA 的 MERGED PR 要走檔案清單那條：清單不完整就擋。"""
        m = self.merge(self.head, 1)
        git(self.repo, "update-ref", f"refs/heads/{self.OTHER}", self.base)
        self.write(m, Status="done")
        current = self.pr(2, self.head, "MERGED", self.base, m)
        self.assertEqual(self.judge({"feat/x": [current]}), [])
        old = dict(self.pr(1, self.head, "MERGED", self.base, m), headRefOid=self.OTHER, files=[], changedFiles=1)
        problems = self.judge({"feat/x": [current, old]})
        self.assertTrue(any("PR #1 的檔案清單" in p for p in problems), problems)


class Sha256(HeadOidLength):
    """SHA-256 repo：git 與 gh 的 oid 都是 64 碼（issue #184）。之前 merge_oid、baseRefOid 與 reflog 都因為不是 40 碼而照擋。"""

    HASH, OTHER = "sha256", "a" * 40

    def test_merged_pr_passes(self):
        m = self.merge(self.head, 1)
        self.write(m, Status="done")
        for authorized in (False, True):
            self.assertEqual(self.judge({"feat/x": [self.pr(1, self.head, "MERGED", self.base, m)]}, authorized), [])

    def test_no_pr_no_commit_passes_and_dropped_commit_blocks(self):
        self.no_commit()
        self.write(self.base, Status="done")
        self.assertEqual(self.judge({}), [])
        git(self.wt, "checkout", "-q", "--detach")
        self.commit("work.txt")
        git(self.wt, "checkout", "-q", "feat/x2")
        self.write(self.base, Status="done")
        self.assertTrue(any("reflog 上有不在預設 branch" in p for p in self.judge({})))

    def test_delivery_reverted_on_base_blocks(self):
        m = self.merge(self.head, 1)
        git(self.repo, "rm", "-q", "new.txt")
        git(self.repo, "commit", "-qm", "revert")
        git(self.repo, "push", "-q", "origin", "main")
        self.write(m, Status="done")
        problems = self.judge({"feat/x": [self.pr(1, self.head, "MERGED", self.base, m)]})
        self.assertTrue(any("交付內容" in p for p in problems), problems)

    def test_old_branch_with_unpushed_commit_blocks(self):
        """舊 branch 的 tip 也是 64 碼：不能因為長度被當成不存在而漏掉。"""
        git(self.wt, "switch", "-qc", "feat/y", self.base)
        self.head = self.commit("y.txt")
        m = self.merge(self.head, 2)
        self.write(m, Status="done")
        problems = self.judge({"feat/y": [self.pr(2, self.head, "MERGED", self.base, m)]})
        self.assertTrue(any(p.startswith("branch feat/x") and "不在 origin/main" in p for p in problems), problems)

    def test_malformed_oids_block(self):
        m = self.merge(self.head, 1)
        self.write(m, Status="done")
        for make in (lambda s: s[:40], lambda s: s[:41], lambda s: s[:63], lambda s: s + "0", lambda s: s * 2, str.upper,
                     lambda s: "g" + s[1:]):
            good = self.pr(1, self.head, "MERGED", self.base, m)
            for field, needle in (("mergeCommit", "PR 沒有 merge commit"), ("baseRefOid", "baseRefOid")):
                bad = dict(good, **{field: {"oid": make(m)} if field == "mergeCommit" else make(self.base)})
                with self.subTest(field=field, value=bad[field]):
                    problems = self.judge({"feat/x": [bad]}, authorized=True)
                    self.assertTrue(any(needle in p for p in problems), problems)


class ShaShapes(unittest.TestCase):
    def test_only_full_lengths_and_short_abbreviations(self):
        h = "0123456789abcdef" * 8
        for value, hex_ok, full_ok in ((h[:40], True, True), (h[:64], True, True), (h[:7], True, False), (h[:39], True, False),
                                       (h[:64].upper(), True, False), (h[:6], False, False), (h[:41], False, False),
                                       (h[:63], False, False), (h[:65], False, False), (h, False, False),
                                       ("g" + h[:63], False, False), (h[:64] + "\n", False, False)):
            with self.subTest(value):
                self.assertEqual((bool(wcc.HEX_RE.fullmatch(value)), bool(wcc.FULL_SHA_RE.fullmatch(value))), (hex_ok, full_ok))


class OidLength(DoneBase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {"GIT_DEFAULT_HASH": "sha1"})
        env.start()
        self.addCleanup(env.stop)
        super().setUp()

    def test_sha1_repo_rejects_64_hex_even_when_a_ref_has_that_name(self):
        """64 碼在 SHA-1 repo 只會是 ref 名：真的有這個名字的 branch 指到對的 commit 也照擋。"""
        m = self.merge(self.head, 1)
        self.write(m, Status="done")
        good = self.pr(1, self.head, "MERGED", self.base, m)
        self.assertEqual(self.judge({"feat/x": [good]}), [])
        git(self.repo, "branch", "a" * 64, m)
        git(self.repo, "branch", "b" * 64, self.base)
        for over, needle in ((dict(mergeCommit={"oid": "a" * 64}), "PR 沒有 merge commit"),
                             (dict(baseRefOid="b" * 64), "baseRefOid")):
            with self.subTest(needle):
                problems = self.judge({"feat/x": [dict(good, **over)]})
                self.assertTrue(any(needle in p for p in problems), problems)


class Selection(Base):
    def test_locked_worktree(self):
        git(self.repo, "worktree", "lock", str(self.wt))
        self.addCleanup(git, self.repo, "worktree", "unlock", str(self.wt))
        self.assertTrue(any("lock" in p for p in wcc.evaluate(str(self.repo), str(self.wt))[0]))

    def test_main_worktree(self):
        self.assertIn("這是 main worktree", wcc.evaluate(str(self.repo), str(self.repo))[0])

    def test_unknown_path(self):
        self.assertTrue(any("不是該 repo" in p for p in wcc.evaluate(str(self.repo), str(self.root / "nope"))[0]))

    def test_detached_head(self):
        git(self.wt, "checkout", "-q", "--detach")
        self.assertTrue(any("detached" in p for p in wcc.evaluate(str(self.repo), str(self.wt))[0]))


class IdleShapes(unittest.TestCase):
    WT = "/w/t"
    SELF = 100

    def lsof(self, *rows):
        out = f"p{self.SELF}\ncpython\nn/elsewhere\n"
        for pid, comm, cwd in rows:
            out += f"p{pid}\nc{comm}\nn{cwd}\n"
        return out

    def ps(self, *rows):
        """列是 (pid, ppid, args)（自成 process group、沒有 tty）、(pid, ppid, pgid, tpgid, args)，或再加第 6 欄 comm；
        輸出 PS_FORMAT 的欄位。"""
        out = f"{self.SELF} 1 {self.SELF} 0 python x\n"
        for row in rows:
            pid, ppid, pgid, tpgid, args = row[:5] if len(row) >= 5 else (row[0], row[1], row[0], 0, row[2])
            out += f"{pid} {ppid} {pgid} {tpgid} {args}\n"
        return out

    def comm(self, *rows):
        """`ps -axo pid=,comm=`：沒給第 6 欄時取 args 的第一個 token（macOS 的 comm 是 argv[0] 整串）。"""
        out = f"{self.SELF} python\n"
        for row in rows:
            args = row[4] if len(row) >= 5 else row[2]
            out += f"{row[0]} {row[5] if len(row) == 6 else (args.split() or [''])[0]}\n"
        return out

    def run_it(self, rows, lsof_rows, ps_rows, files_out="", allowed_pids=()):
        with mock.patch.object(wcc.os.path, "realpath", side_effect=lambda p: p):
            return wcc.idle_problems(self.WT, rows, self.lsof(*lsof_rows), self.ps(*ps_rows), self.SELF,
                                     self.comm(*ps_rows), files_out, allowed_pids)

    def test_nothing_running(self):
        self.assertEqual(self.run_it([], [], []), [])

    def test_plain_shell_passes(self):
        self.assertEqual(self.run_it([], [(5, "zsh", self.WT)], [(5, 1, "-zsh")]), [])

    def test_idle_claude_passes_by_pid_not_name(self):
        rows = [{"pid": 6, "state": "idle", "cwd": self.WT}]
        self.assertEqual(self.run_it(rows, [(6, "2.1.319", self.WT)], [(6, 1, "claude")]), [])

    def test_allowed_codex_pid_is_exact_and_detached_app_server_still_blocks(self):
        lsof = [(6, "codex", self.WT), (7, "codex", self.WT)]
        ps = [(6, 1, "codex --target"), (7, 1, "codex app-server --listen unix:// --managed-daemon")]
        default_problems = self.run_it([], lsof, ps)
        self.assertTrue(any("6 codex" in problem for problem in default_problems), default_problems)
        problems = self.run_it([], lsof, ps, allowed_pids={6})
        self.assertFalse(any("6 codex" in problem for problem in problems), problems)
        self.assertTrue(any("7 codex" in problem for problem in problems), problems)

    def test_login_shell_parent_of_idle_claude_passes(self):
        rows = [{"pid": 6, "state": "idle", "cwd": self.WT}]
        lsof = [(5, "zsh", self.WT), (6, "2.1.319", self.WT)]
        self.assertEqual(self.run_it(rows, lsof, [(5, 1, "-/bin/zsh -l"), (6, 5, "claude --x")]), [])

    def test_login_shell_parent_of_working_claude_blocked(self):
        rows = [{"pid": 6, "state": "working", "cwd": self.WT}]
        lsof = [(5, "zsh", self.WT), (6, "2.1.319", self.WT)]
        problems = self.run_it(rows, lsof, [(5, 1, "-/bin/zsh -l"), (6, 5, "claude --x")])
        self.assertTrue(any("5 zsh" in p for p in problems))

    def test_working_claude_blocked(self):
        for state in ("working", "turn", "sub", "quiet", "no-log"):
            rows = [{"pid": 6, "state": state, "cwd": self.WT}]
            self.assertTrue(self.run_it(rows, [(6, "2.1.319", self.WT)], [(6, 1, "claude")]), state)

    CLAUDE = [{"pid": 6, "state": "idle", "cwd": WT}]

    def caffeinate(self, args="caffeinate -i -t 300", ppid=6, rows=None, extra_ps=()):
        lsof = [(6, "2.1.319", self.WT), (11, "caffeinate", self.WT)]
        ps = [(6, 1, "claude"), (11, ppid, args), *extra_ps]
        return self.run_it(self.CLAUDE if rows is None else rows, lsof, ps)

    def test_caffeinate_of_idle_claude_passes(self):
        self.assertEqual(self.caffeinate(), [])
        self.assertEqual(self.caffeinate("/usr/bin/caffeinate -i -s -w 6"), [])

    def test_caffeinate_of_working_claude_blocked(self):
        problems = self.caffeinate(rows=[{"pid": 6, "state": "working", "cwd": self.WT}])
        self.assertTrue(any("11 caffeinate" in p for p in problems), problems)

    def test_caffeinate_not_owned_by_idle_claude_blocked(self):
        self.assertTrue(any("11 caffeinate" in p for p in self.caffeinate(ppid=1)))

    def test_caffeinate_running_a_command_blocked(self):
        self.assertTrue(any("11 caffeinate" in p for p in self.caffeinate("caffeinate -i make build")))

    def test_caffeinate_with_child_blocked(self):
        self.assertTrue(any("11 caffeinate" in p for p in self.caffeinate(extra_ps=[(12, 11, "make")])))

    def test_other_child_of_idle_claude_blocked(self):
        rows = [(6, "2.1.319", self.WT), (11, "node", self.WT)]
        problems = self.run_it(self.CLAUDE, rows, [(6, 1, "claude"), (11, 6, "node server.js")])
        self.assertTrue(any("11 node" in p for p in problems), problems)

    # 2026-11-30 實測形狀：claude 是 terminal 前景 group 的 leader（pgid＝tpgid＝6），LSP 與 tsserver 子孫同 group；
    # Bash 工具的指令跑在 `zsh -c` 底下、自成 group、沒有 tty（tpgid 0）。
    TREE = [(6, 5, 6, 6, "claude --x"), (11, 6, 6, 6, "node /x/typescript-language-server --stdio"),
            (12, 11, 6, 6, "/x/node /x/tsserver.js"), (13, 12, 6, 6, "/x/node /x/typingsInstaller.js")]
    TREE_LSOF = [(6, "2.1.332", WT), (11, "node", WT), (12, "node", WT), (13, "node", WT)]

    def test_lsp_under_idle_session_passes(self):
        self.assertEqual(self.run_it(self.CLAUDE, self.TREE_LSOF, self.TREE), [])

    def test_mcp_server_under_idle_session_passes(self):
        """2026-11-30 實測形狀：`npx -y <pkg>` 把 title 改成 `npm exec <pkg>`，comm 也是這串。"""
        ps = [(6, 5, 6, 6, "claude"), (21, 6, 6, 6, "npm exec @scope/some-mcp@latest   ", "npm exec @scope/some-mcp@latest"),
              (22, 21, 6, 6, "node /h/.npm/_npx/1/node_modules/.bin/mcp-server", "node")]
        lsof = [(6, "2.1.332", self.WT), (21, "node", self.WT), (22, "node", self.WT)]
        self.assertEqual(self.run_it(self.CLAUDE, lsof, ps), [])

    def test_lsp_under_working_session_blocked(self):
        problems = self.run_it([{"pid": 6, "state": "working", "cwd": self.WT}], self.TREE_LSOF, self.TREE)
        self.assertTrue(any("11 node" in p for p in problems), problems)

    def test_background_bash_job_under_idle_session_blocked(self):
        ps = self.TREE + [(20, 6, 20, 0, "/bin/zsh -c source /h/.claude/shell-snapshots/s.sh && eval 'sleep 600'"),
                          (21, 20, 20, 0, "sleep 600")]
        lsof = self.TREE_LSOF + [(20, "zsh", self.WT), (21, "sleep", self.WT)]
        problems = self.run_it(self.CLAUDE, lsof, ps)
        self.assertTrue(any("20 zsh" in p for p in problems) and any("21 sleep" in p for p in problems), problems)
        self.assertFalse(any(" node" in p for p in problems), problems)

    def test_background_job_whose_shell_exited_blocked(self):
        """shell 結束後 sleep 被收養到 launchd，不再是 session 的子孫。"""
        problems = self.run_it(self.CLAUDE, [(6, "2.1.332", self.WT), (21, "sleep", self.WT)],
                               [(6, 5, 6, 6, "claude"), (21, 1, 20, 0, "sleep 600")])
        self.assertTrue(any("21 sleep" in p for p in problems), problems)

    def test_child_in_other_process_group_blocked(self):
        for pgid, tpgid in ((31, 0), (31, 6)):
            with self.subTest(pgid=pgid, tpgid=tpgid):
                problems = self.run_it(self.CLAUDE, [(6, "2.1.332", self.WT), (31, "node", self.WT)],
                                       [(6, 5, 6, 6, "claude"), (31, 6, pgid, tpgid, "node daemon.js")])
                self.assertTrue(any("31 node" in p for p in problems), problems)

    def test_helper_descendant_in_other_process_group_blocked(self):
        ps = [(6, 5, 6, 6, "claude"), (11, 6, 6, 6, "node lsp"), (41, 11, 41, 0, "node watcher")]
        problems = self.run_it(self.CLAUDE, [(6, "2.1.332", self.WT), (11, "node", self.WT), (41, "node", self.WT)], ps)
        self.assertEqual([p for p in problems if "node" in p], ["worktree 內有還在跑的 process：41 node"], problems)

    def test_session_not_terminal_foreground_blocked(self):
        """terminal 的前景 group 不是 claude（例如有前景指令在跑）：關 terminal 時 SIGHUP 不一定送到 helper，照擋。"""
        for tpgid in (40, 0):
            with self.subTest(tpgid=tpgid):
                ps = [(6, 5, 6, tpgid, "claude"), (11, 6, 6, tpgid, "node lsp")]
                problems = self.run_it(self.CLAUDE, [(6, "2.1.332", self.WT), (11, "node", self.WT)], ps)
                self.assertTrue(any("11 node" in p for p in problems), problems)

    def test_shell_on_the_chain_blocked(self):
        for chain in ([(32, 6, 6, 6, "sh -c node x"), (33, 32, 6, 6, "node x")],
                      [(32, 6, 6, 6, "node mcp"), (33, 32, 6, 6, "/bin/bash s.sh")],
                      [(32, 6, 6, 6, "-zsh"), (33, 32, 6, 6, "node x")]):
            with self.subTest(chain[0][4]):
                comm = os.path.basename(chain[1][4].split()[0])
                problems = self.run_it(self.CLAUDE, [(6, "2.1.332", self.WT), (33, comm, self.WT)],
                                       [(6, 5, 6, 6, "claude"), *chain])
                self.assertTrue(any("33 " in p for p in problems), problems)

    def test_unknown_executable_on_the_chain_blocked(self):
        """helper 鏈只收 HELPER_NAMES：認不得的 shell、sudo、caffeinate、另一個 claude、路徑含空白的執行檔都擋。"""
        for first in ("ksh -c make", "pwsh -c make", "busybox sh -c make", "(zsh)", "/opt/homebrew/bin/zsh-5.9 -c make",
                      ("/x/node modules/.bin/bash -c make", "/x/node modules/.bin/bash"), "sudo make", "env node x",
                      "caffeinate -i make build", ("npm exec make", "npm exec make extra"), ("npm run build", "npm"),
                      "claude -p work", "make build"):
            args, comm = first if isinstance(first, tuple) else (first, (first.split() or [""])[0])
            with self.subTest(args):
                ps = [(6, 5, 6, 6, "claude"), (32, 6, 6, 6, args, comm), (33, 32, 6, 6, "node x")]
                problems = self.run_it(self.CLAUDE, [(6, "2.1.332", self.WT), (33, "node", self.WT)], ps)
                self.assertTrue(any("33 node" in p for p in problems), problems)

    def test_missing_comm_is_not_a_helper(self):
        with mock.patch.object(wcc.os.path, "realpath", side_effect=lambda p: p):
            problems = wcc.idle_problems(self.WT, self.CLAUDE, self.lsof(*self.TREE_LSOF), self.ps(*self.TREE), self.SELF, "")
        self.assertTrue(any("11 node" in p for p in problems), problems)

    def test_session_row_without_pid_elsewhere_is_ignored(self):
        rows = self.CLAUDE + [{"pid": None, "state": "idle", "cwd": "/elsewhere"}, {"state": "idle", "cwd": "/other"}]
        self.assertEqual(self.run_it(rows, self.TREE_LSOF, self.TREE), [])

    def test_other_session_on_the_chain_blocked(self):
        """鏈上經過 stall-check 列出的另一個 session（即使它的執行檔是 node、cwd 在別處）就不是這個 idle session 的 helper。"""
        rows = self.CLAUDE + [{"pid": 32, "state": "working", "cwd": "/elsewhere"}]
        ps = [(6, 5, 6, 6, "claude"), (32, 6, 6, 6, "node /x/cli.js -p work"), (33, 32, 6, 6, "node x")]
        problems = self.run_it(rows, [(6, "2.1.332", self.WT), (33, "node", self.WT)], ps)
        self.assertTrue(any("33 node" in p for p in problems), problems)

    def test_known_helper_names_pass(self):
        for args in ("/usr/bin/sourcekit-lsp", "/x/dart language-server --protocol=lsp", "/x/Python -m mcp_server",
                     "python3.13 server.py", "/x/uvx some-mcp", "gopls", "/x/bin/lua-language-server",
                     "/x/pyright-langserver --stdio", "/x/rust-analyzer"):
            with self.subTest(args):
                name = os.path.basename(args.split()[0])
                problems = self.run_it(self.CLAUDE, [(6, "2.1.332", self.WT), (11, name, self.WT)],
                                       [(6, 5, 6, 6, "claude"), (11, 6, 6, 6, args)])
                self.assertEqual(problems, [])

    def test_helper_with_parent_loop_blocked(self):
        ps = [(6, 5, 6, 6, "claude"), (50, 51, 6, 6, "node a"), (51, 50, 6, 6, "node b")]
        problems = self.run_it(self.CLAUDE, [(6, "2.1.332", self.WT), (50, "node", self.WT)], ps)
        self.assertTrue(any("50 node" in p for p in problems), problems)

    def test_foreground_command_blocked(self):
        self.assertTrue(self.run_it([], [(7, "sleep", self.WT + "/sub")], [(7, 1, "sleep 600")]))

    def test_codex_blocked(self):
        self.assertTrue(self.run_it([], [(8, "codex", self.WT)], [(8, 1, "codex")]))

    def test_shell_waiting_on_child_elsewhere_blocked(self):
        self.assertTrue(self.run_it([], [(9, "bash", self.WT)], [(9, 1, "bash"), (10, 9, "sleep 9")]))

    def test_shell_running_script_blocked(self):
        self.assertTrue(self.run_it([], [(9, "bash", self.WT)], [(9, 1, "bash s.sh")]))

    def test_shell_dash_c_blocked(self):
        self.assertTrue(self.run_it([], [(9, "zsh", self.WT)], [(9, 1, "zsh -c loop")]))

    def test_prefix_path_ignored(self):
        self.assertEqual(self.run_it([], [(7, "sleep", self.WT + "-x")], [(7, 1, "sleep 1")]), [])

    def test_escaped_non_ascii_cwd_is_blocked(self):
        """issue #148：非 UTF-8 locale 下 lsof 把非 ASCII 位元組印成 `\\xNN`、反斜線印成 `\\\\`，解回原字再比對。"""
        for wt, shown in (("/w/測試", r"/w/\xe6\xb8\xac\xe8\xa9\xa6"), ("/w/b\\xe6q", r"/w/b\\xe6q")):
            with self.subTest(wt=wt), mock.patch.object(self, "WT", wt):
                problems = self.run_it([], [(21, "sleep", shown + "/sub")], [(21, 1, "sleep 900")])
                self.assertTrue(any("21 sleep" in p for p in problems), problems)
                rows = [{"pid": 6, "state": "idle", "cwd": shown}]  # stall-check 回的 cwd 也是逸出的
                self.assertEqual(self.run_it(rows, [(6, "2.1.319", shown)], [(6, 1, "claude")]), [])

    def test_lsof_without_self_blocked(self):
        with mock.patch.object(wcc.os.path, "realpath", side_effect=lambda p: p):
            self.assertTrue(wcc.idle_problems(self.WT, [], "p5\nczsh\nn/x\n", self.ps(), self.SELF))

    def test_ps_without_self_blocked(self):
        with mock.patch.object(wcc.os.path, "realpath", side_effect=lambda p: p):
            self.assertTrue(wcc.idle_problems(self.WT, [], self.lsof(), "5 1 5 0 zsh\n", self.SELF))


class IdleDaemons(unittest.TestCase):
    """issue #141：轉給 launchd（ppid 1）常駐的開發工具 daemon（DAEMON_ROOTS）與它的子孫放行，相鄰形狀照擋。"""
    WT, SELF = IdleShapes.WT, IdleShapes.SELF
    lsof, ps, comm, run_it = IdleShapes.lsof, IdleShapes.ps, IdleShapes.comm, IdleShapes.run_it

    def files(self, *pids, extra=()):
        """`lsof -p … -Fpftn`（這裡省略 type 行）：每個 pid 只有 cwd 在 worktree、執行檔在別處；extra 是 (pid, fd, 路徑)。"""
        out = ""
        for pid in pids:
            out += f"p{pid}\nfcwd\nn{self.WT}\nftxt\nn/opt/bin/x\nf0\nn/dev/null\nf3\nnlocalhost:5037\n"
            out += "".join(f"f{fd}\nn{path}\n" for p, fd, path in extra if p == pid)
        return out

    ARGS = {"adb": "adb -L tcp:5037 fork-server server --reply-fd 4", "limactl": "limactl hostagent --pidfile ha.pid colima"}

    def daemon(self, chain, files=None):
        """chain：[(pid, ppid, comm)] 或 [(pid, ppid, comm, args)]，全部 cwd 在 worktree；沒給 args 時 adb、limactl 用 ARGS 的
        daemon 呼叫法，其他名稱用 comm。"""
        chain = [c if len(c) == 4 else (*c, self.ARGS.get(os.path.basename(c[2]), c[2])) for c in chain]
        lsof = [(pid, os.path.basename(comm), self.WT) for pid, _, comm, _ in chain]
        ps = [(pid, ppid, pid, 0, args, comm) for pid, ppid, comm, args in chain]
        return self.run_it([], lsof, ps, self.files(*(c[0] for c in chain)) if files is None else files)

    def test_daemon_args_other_uses_blocked(self):
        """adb、limactl 同名但不是 daemon 的呼叫法（nohup 的 instrument、limactl shell）：照擋。"""
        self.assertEqual(self.daemon([(20, 1, "adb", "adb -a -L tcp:5037 fork-server server --reply-fd 4")]), [])
        self.assertEqual(self.daemon([(20, 1, "limactl", "limactl usernet -p x")]), [])
        for comm, args in (("adb", "adb shell am instrument -w x/y"), ("adb", "adb -s X shell fork-server server"),
                           ("adb", "adb fork-server"), ("adb", "adb 900"), ("adb", "adb"),
                           ("adb", "adb -d shell fork-server server"), ("adb", "adb -e shell fork-server server"),
                           ("adb", "adb -P 5037 fork-server server"), ("adb", "adb -L tcp:5037 -s X fork-server server"),
                           ("limactl", "limactl shell colima"), ("limactl", "limactl 900"), ("limactl", "limactl")):
            problems = self.daemon([(20, 1, comm, args)])
            self.assertTrue(any(f"20 {comm}" in p for p in problems), (args, problems))
        problems = self.daemon([(20, 1, "limactl"), (21, 20, "adb", "adb shell am instrument")])
        self.assertEqual(problems, ["worktree 內有還在跑的 process：21 adb"])

    def test_daemon_open_file_in_escaped_worktree_blocked(self):
        """issue #148：lsof 把非 ASCII worktree 內開著的檔印成 `\\xNN` 時，解回原字照擋。"""
        with mock.patch.object(self, "WT", "/w/測試"):
            shown = r"/w/\xe6\xb8\xac\xe8\xa9\xa6"
            files = f"p20\nfcwd\nn{shown}\nftxt\nn/opt/bin/x\nf5\nn{shown}/db.lock\n"
            lsof = f"p{self.SELF}\ncpython\nn/elsewhere\np20\ncDTServiceHub\nn{shown}\n"
            ps, comm = self.ps((20, 1, 20, 0, "DTServiceHub", "DTServiceHub")), self.comm((20, 1, 20, 0, "DTServiceHub", "DTServiceHub"))
            with mock.patch.object(wcc.os.path, "realpath", side_effect=lambda p: p):
                problems = wcc.idle_problems(self.WT, [], lsof, ps, self.SELF, comm, files)
                self.assertTrue(any("20 DTServiceHub" in p for p in problems), problems)
                ok = files.replace(f"{shown}/db.lock", "/tmp/db.lock")
                self.assertEqual(wcc.idle_problems(self.WT, [], lsof, ps, self.SELF, comm, ok), [])

    def test_daemon_relative_unix_socket_blocked(self):
        """bind 相對路徑的 unix socket（名稱 `x.sock`）：相對於 bind 當下的 cwd，之後 chdir 就接不回來，一律擋（探測
        probe/p2.py；根 bind 後 chdir('/')、子程序 cwd 留在 worktree 的形狀）。未綁定的 `->0x<hex>` 與 pipe 不算（真的 adb server
        開著 `->0x…`）；`->` 開頭但不是整個 `->0x<hex>` 的檔名照擋（對抗性探測第 3 輪 F-B）。"""
        sock = lambda pid, cwd: f"p{pid}\nfcwd\ntDIR\nn{cwd}\nf3\ntunix\nnx.sock\nf4\ntunix\nn->0x1\nf5\ntPIPE\nnpipe\n"
        plain = lambda pid: f"p{pid}\nfcwd\ntDIR\nn{self.WT}\nf4\ntunix\nn->0x9fac7ca5a3367d76\nf5\ntPIPE\nnpipe\n"
        self.assertTrue(self.daemon([(20, 1, "limactl")], files=sock(20, self.WT)))
        self.assertEqual(self.daemon([(20, 1, "limactl")], files=plain(20)), [])
        self.assertEqual(self.daemon([(20, 1, "limactl"), (21, 20, "ssh")], files=sock(20, "/") + plain(21)),
                         ["worktree 內有還在跑的 process：20 limactl（ppid 1，已脫離 session 的背景程序：先查是誰起的，要停先問使用者）",
                          "worktree 內有還在跑的 process：21 ssh"])
        with mock.patch.object(wcc.os.path, "realpath", side_effect=lambda p: p):
            self.assertEqual(wcc.open_files_under("p20\nf3\ntunix\nnx.sock\n", self.WT), ({20}, {20}))
            for name in ("->x.sock", "->0x1/s.sock", "->0xZZ", "->0x", "->"):
                self.assertEqual(wcc.open_files_under(f"p20\nf3\ntunix\nn{name}\n", self.WT), ({20}, {20}), name)

    def test_daemon_roots_pass(self):
        for name in sorted(wcc.DAEMON_ROOTS):
            self.assertEqual(self.daemon([(20, 1, name)]), [], name)
        self.assertEqual(self.daemon([(20, 1, "/Applications/Xcode.app/Contents/x/DTServiceHub")]), [])

    def test_daemon_children_pass(self):
        self.assertEqual(self.daemon([(20, 1, "limactl"), (21, 20, "ssh")]), [])
        self.assertEqual(self.daemon([(20, 1, "qemu-system-aarch64"), (21, 20, "crashpad_handler"),
                                      (22, 20, "netsimd")]), [])

    def test_child_names_alone_blocked(self):
        for name in sorted(wcc.DAEMON_CHILDREN):
            problems = self.daemon([(20, 1, name)])
            self.assertTrue(any(f"20 {name}（ppid 1" in p for p in problems), (name, problems))

    def test_unknown_child_of_daemon_blocked(self):
        problems = self.daemon([(20, 1, "limactl"), (21, 20, "sleep")])
        self.assertEqual(problems, ["worktree 內有還在跑的 process：21 sleep"])

    def test_detached_unknown_name_blocked(self):
        for name in ("sleep", "node", "ADB", "adb2", "limactl.sh"):
            problems = self.daemon([(20, 1, name, self.ARGS["adb"].replace("adb", name, 1))])
            self.assertTrue(any("20 " in p and "ppid 1" in p for p in problems), (name, problems))

    def test_daemon_not_detached_blocked(self):
        """adb 掛在 shell 底下（還不是 launchd 的子程序）：照擋。"""
        problems = self.daemon([(19, 1, "bash"), (20, 19, "adb")])
        self.assertTrue(any("20 adb" in p for p in problems), problems)

    def test_daemon_under_claude_session_blocked(self):
        rows = [{"pid": 19, "state": "idle", "cwd": "/elsewhere"}]
        lsof = [(20, "adb", self.WT)]
        ps = [(19, 1, 19, 0, "claude", "2.1.341"), (20, 19, 20, 0, "adb", "adb")]
        problems = self.run_it(rows, lsof, ps, self.files(19, 20))
        self.assertTrue(any("20 adb" in p for p in problems), problems)

    def test_daemon_open_file_in_worktree_blocked(self):
        for fd in ("txt", "1w", "5r"):
            files = self.files(20, extra=[(20, fd, self.WT + "/sub/log.txt")])
            problems = self.daemon([(20, 1, "limactl")], files)
            self.assertTrue(any("20 limactl" in p for p in problems), (fd, problems))

    def test_daemon_child_open_file_blocked(self):
        files = self.files(20, 21, extra=[(21, "4u", self.WT + "/x.sock")])
        problems = self.daemon([(20, 1, "limactl"), (21, 20, "ssh")], files)
        self.assertEqual(problems, ["worktree 內有還在跑的 process：21 ssh"])

    def test_daemon_missing_from_files_out_blocked(self):
        """lsof -p 讀不到（失敗或 process 已換掉）就判不出開了哪些檔：照擋。"""
        self.assertTrue(self.daemon([(20, 1, "adb")], files=""))
        self.assertTrue(self.daemon([(20, 1, "limactl"), (21, 20, "ssh")], files=self.files(21)))

    def test_relative_names_in_files_out_are_not_paths(self):
        """pipe、socket 的名稱不是路徑：交給 realpath 會接上檢查者的 cwd，檢查者站在 worktree 內時會誤判。"""
        files = self.files(20, extra=[(20, "6u", "pipe"), (20, "7u", "->0x1234")])
        with mock.patch.object(wcc.os.path, "realpath", side_effect=lambda p: p if p.startswith("/") else f"{self.WT}/{p}"):
            self.assertEqual(wcc.open_files_under(files, self.WT), ({20}, set()))

    def test_daemon_candidates_include_ancestors(self):
        lsof = f"p{self.SELF}\nn/elsewhere\np21\nn{self.WT}\n"
        ps = "20 1 20 0 limactl\n21 20 20 0 ssh\n30 1 30 0 other\n"
        with mock.patch.object(wcc.os.path, "realpath", side_effect=lambda p: p):
            self.assertEqual(wcc.daemon_candidates(self.WT, lsof, ps), {20, 21})


class IdleTools(unittest.TestCase):
    def fake_run(self, overrides):
        real = wcc.run
        def _run(cmd, cwd=None, env=None):
            key = cmd[0] if cmd[0] != wcc.sys.executable else "stall"
            if key in overrides:
                return overrides[key]
            return real(cmd, cwd, env)
        return mock.patch.object(wcc, "run", side_effect=_run)

    def test_lsof_missing_blocked(self):
        with self.fake_run({"lsof": (127, ""), "stall": (0, "[]")}):
            self.assertTrue(any("lsof" in p for p in wcc.check_idle("/nope")))

    def test_lsof_rc1_empty_blocked(self):
        with self.fake_run({"lsof": (1, ""), "stall": (0, "[]")}):
            self.assertTrue(any("lsof" in p for p in wcc.check_idle("/nope")))

    def test_ps_failure_blocked(self):
        with self.fake_run({"ps": (1, ""), "stall": (0, "[]")}):
            self.assertTrue(any("ps" in p for p in wcc.check_idle("/nope")))

    def test_lsof_calls_run_in_c_locale(self):
        """issue #148：兩次 lsof（cwd 清單、daemon 候選開著的檔）都固定 LC_ALL=C，8-bit locale 混印的輸出才不會解不回來。"""
        real, calls = wcc.run, []
        def _run(cmd, cwd=None, env=None):
            if cmd[0] == wcc.sys.executable:
                return 0, "[]"
            if cmd[0] == "lsof":
                calls.append(env or {})
                return 0, f"p{os.getpid()}\ncpython\nn/x\np21\ncsleep\nn/nope\n" if "-d" in cmd else ""
            return real(cmd, cwd, env)
        with mock.patch.object(wcc, "run", side_effect=_run):
            wcc.check_idle("/nope")
        self.assertEqual([e.get("LC_ALL") for e in calls], ["C", "C"])

    def test_stall_check_failure_blocked(self):
        with self.fake_run({"stall": (1, "")}):
            self.assertTrue(any("stall-check" in p for p in wcc.check_idle("/nope")))

    def test_stall_check_garbage_blocked(self):
        with self.fake_run({"stall": (0, "not json")}):
            self.assertTrue(any("讀不懂" in p for p in wcc.check_idle("/nope")))

    @unittest.skipUnless(os.path.exists("/usr/sbin/lsof"), "需要 lsof")
    def test_real_tools_see_a_real_process(self):
        with tempfile.TemporaryDirectory() as d:
            d = os.path.realpath(d)
            self.assertEqual(wcc.check_idle(d), [])
            p = subprocess.Popen(["sleep", "30"], cwd=d)
            try:
                time.sleep(0.3)
                self.assertTrue(any(str(p.pid) in x for x in wcc.check_idle(d)))
            finally:
                p.kill()
                p.wait()

    @unittest.skipUnless(os.path.exists("/usr/sbin/lsof"), "需要 lsof")
    def test_real_tools_non_ascii_worktree_any_locale(self):
        """issue #148：中文路徑 worktree 裡的 process，在 LC_ALL=C、locale 全清空、UTF-8 locale 下都擋。"""
        locale_keys = [k for k in os.environ if k == "LANG" or k.startswith("LC_")]
        for label, env in (("C", {"LC_ALL": "C"}), ("none", {}), ("utf8", {"LC_ALL": "en_US.UTF-8"}),
                           ("latin1", {"LC_ALL": "en_US.ISO8859-1"})):  # 8-bit locale 會混印原始位元組與逸出
            with self.subTest(label), tempfile.TemporaryDirectory() as d:
                d = os.path.join(os.path.realpath(d), "測試x")
                os.mkdir(d)
                p = subprocess.Popen(["sleep", "30"], cwd=d)
                try:
                    time.sleep(0.3)
                    with mock.patch.dict(os.environ, env):
                        for k in locale_keys:
                            if k not in env:
                                os.environ.pop(k)
                        if label == "C":
                            shown = subprocess.run(["lsof", "-a", "-d", "cwd", "-Fn", "-p", str(p.pid)],
                                                   capture_output=True, text=True).stdout
                            self.assertIn("\\xe6", shown)  # 確認真的走到逸出輸出
                        problems = wcc.check_idle(d)
                    self.assertTrue(any(str(p.pid) in x for x in problems), (label, problems))
                finally:
                    p.kill()
                    p.wait()

    @unittest.skipUnless(sys.platform == "darwin" and os.path.exists("/usr/sbin/lsof") and shutil.which("perl"),
                         "需要 macOS 的 lsof 與 perl")
    def test_real_tools_detached_daemon(self):
        """真的 ppid 1 process：argv[0] 是 DAEMON_ROOTS 的名稱就放行，換成 sleep 照擋；同名但開著 bind 相對路徑的 unix socket
        （lsof 只列 `x.sock`）照擋（issue #141）。"""
        sock = ("import os, socket; s = socket.socket(socket.AF_UNIX); s.bind('x.sock'); os.set_inheritable(s.fileno(), True); "
                "os.execv('/bin/sleep', ['DTServiceHub', '30'])")
        for name, clean, cmd in (("DTServiceHub", True, None), ("sleep", False, None), ("DTServiceHub", False, sock)):
            with tempfile.TemporaryDirectory() as d:
                d = os.path.realpath(d)
                start = f"perl -e 'exec {{\"/bin/sleep\"}} \"{name}\", 30'" if cmd is None else f"'{sys.executable}' -c \"{cmd}\""
                out = subprocess.run(["bash", "-c", f"{start} >/dev/null 2>&1 & echo $!"],
                                     cwd=d, capture_output=True, text=True, check=True).stdout
                pid = int(out)
                try:
                    want = "DTServiceHub" if cmd else name
                    for _ in range(100):  # 等 ppid 變 1、exec 換成假名（python 版還要等 bind）
                        ps = subprocess.run(["ps", "-o", "ppid=,comm=", "-p", str(pid)], capture_output=True, text=True).stdout.split()
                        if ps[:1] == ["1"] and os.path.basename(ps[-1]) == want:
                            break
                        time.sleep(0.1)
                    else:
                        self.fail(f"{pid} 沒有變成 ppid 1 的 {want}：{ps}")
                    problems = wcc.check_idle(d)
                    self.assertEqual(problems == [], clean, (name, cmd, problems))
                finally:
                    os.kill(pid, signal.SIGKILL)


if __name__ == "__main__":
    unittest.main()
