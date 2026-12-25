"""scripts/scratch-clean.py 的測試。執行：python3 -m unittest scripts/tests/test_scratch_clean.py

暫存根目錄換成 tempfile 建的夾具目錄，刪除只發生在夾具裡；lsof 跑真的，gh 與開著的 session 清單用夾具取代。"""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


base = load("worktree_clean_check_tests", HERE / "test_worktree_clean_check.py")
sc = load("scratch_clean", HERE.parent / "scratch-clean.py")
git = base.git


class ScratchClean(base.Base):
    def setUp(self):
        super().setUp()
        self.tmpdir = self.root / "tmproot"
        self.tmpdir.mkdir()
        self.sessions = self.root / "sessions"
        self.projects = self.root / "projects"
        self.sessions.mkdir()
        self.projects.mkdir()
        self.merged = self.rebase_merge()
        self.pr = {"number": 1, "state": "MERGED", "headRefOid": self.head, "baseRefName": "main", "baseRefOid": self.base,
                   "mergeCommit": {"oid": self.merged}, "mergedAt": "2001-01-01T00:00:00Z", "url": "u",
                   "files": [{"path": "new.txt"}], "changedFiles": 1}
        for target, name, value in (
                (sc, "ROOTS", (str(self.tmpdir),)), (sc.stall, "SESSIONS", self.sessions), (sc.stall, "PROJECTS", self.projects),
                (sc, "JOBS", self.root / "jobs"), (sc.stall, "running_claude_processes", lambda: []), (sc.wcc, "check_idle", lambda wt: []),
                (sc.wcc, "query_prs", lambda repo, branch: [self.pr])):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def copy(self, rel="copy"):
        d = self.tmpdir / rel
        (d / "sub").mkdir(parents=True)
        (d / "sub" / "f.txt").write_text("x")
        return d

    def clean(self, *paths, authorized=False, **over):
        """寫交付檔、跑整支 main，回 (exit code, 輸出)。"""
        self.write_json(**{"Scratch copies": "\n".join(map(str, paths)) if paths else "無", **over})
        return self.run_main(authorized)

    def run_main(self, authorized=False):
        out = io.StringIO()
        argv = ["scratch-clean.py", "--repo", str(self.repo), "--worktree", str(self.wt)] + ["--user-authorized"] * authorized
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out):
            rc = sc.main()
        return rc, out.getvalue()

    def assert_kept(self, declared, why, survivor=None):
        """兩種模式都不刪、印出 why。"""
        for authorized in (False, True):
            rc, out = self.clean(declared, authorized=authorized)
            self.assertEqual(rc, 0, out)
            self.assertTrue(out.startswith("保留："), out)
            self.assertIn(why, out)
            self.assertTrue(os.path.lexists(survivor or declared))

    def live(self, scratch, pid=None, cwd=None):
        """登記一個開著的 session（pid 用測試自己的）；scratch 是 None 時它的 jsonl 沒有暫存目錄。"""
        (self.sessions / "1.json").write_text(json.dumps({"pid": pid or os.getpid(), "sessionId": "abc-1", "cwd": str(self.root if cwd is None else cwd)}))
        (self.projects / "p").mkdir(exist_ok=True)
        line = {"type": "attachment", "x": {"scratchpadDirectory": str(scratch)}} if scratch else {"type": "user"}
        (self.projects / "p" / "abc-1.jsonl").write_text(json.dumps(line, separators=(",", ":"), ensure_ascii=False) + "\n")

    # --- 會刪的 ---
    def test_declared_copies_are_deleted(self):
        a, b, other = self.copy("a"), self.copy("b"), self.copy("other")
        rc, out = self.clean(a, b)
        self.assertEqual((rc, out), (0, f"已刪除：{a}\n已刪除：{b}\n"))
        self.assertFalse(a.exists() or b.exists())
        self.assertTrue(other.exists())
        self.assertTrue(self.tmpdir.exists())

    def test_clone_with_its_own_worktree_and_submodule_style_gitfile_is_deleted(self):
        d = self.copy()
        subprocess.run(["git", "clone", "-q", str(self.root / "o.git"), str(d / "clone")], check=True, capture_output=True)
        git(d / "clone", "worktree", "add", "-q", "-b", "t", str(d / "linked"))
        self.assertIn("已刪除", self.clean(d)[1])
        self.assertFalse(d.exists())

    def test_symlink_inside_copy_does_not_touch_target(self):
        d, outside = self.copy(), self.root / "outside"
        outside.mkdir()
        (outside / "keep").write_text("x")
        (d / "link").symlink_to(outside)
        self.assertIn("已刪除", self.clean(d)[1])
        self.assertTrue((outside / "keep").exists())

    def test_read_only_directory_is_deleted(self):
        d = self.copy()
        os.chmod(d / "sub", 0o555)
        self.assertIn("已刪除", self.clean(d)[1])
        self.assertFalse(d.exists())

    def test_missing_path_is_not_a_failure(self):
        gone = self.tmpdir / "gone" / "deeper"
        self.assertEqual(self.clean(gone), (0, f"已不存在：{gone}\n"))

    def test_one_kept_path_does_not_stop_the_others(self):
        d = self.copy()
        rc, out = self.clean("/etc", d)
        self.assertEqual(rc, 0)
        self.assertEqual([ln.split("：")[0] for ln in out.splitlines()], ["保留", "已刪除"])

    def test_closed_session_scratch_is_deleted(self):
        d = self.copy("claude-501/s/123456789012/scratchpad")
        dead = subprocess.Popen(["true"])
        dead.wait()
        self.live(d, pid=dead.pid)
        self.assertIn("已刪除", self.clean(d)[1])

    # --- 不刪的 ---
    def test_outside_root(self):
        d = self.root / "elsewhere"
        d.mkdir()
        self.assert_kept(d, "不在允許的暫存根目錄底下")

    def test_root_itself(self):
        self.assert_kept(self.tmpdir, "是暫存根目錄本身")

    def test_home(self):
        self.assert_kept(Path.home(), "不在允許的暫存根目錄底下")
        d = self.copy("home")  # 家目錄設在暫存根目錄底下時（容器）也不刪，連它的上層與底下都不刪
        with mock.patch.dict(os.environ, {"HOME": str(d / "sub")}):
            self.assert_kept(d / "sub", "家目錄")
            self.assert_kept(d, "家目錄")

    def test_main_checkout_of_this_repo(self):
        with mock.patch.object(sc, "ROOTS", (str(self.root),)):
            self.assert_kept(self.repo, "repo 的主 checkout")

    def test_registered_worktree_of_this_repo(self):
        with mock.patch.object(sc, "ROOTS", (str(self.root),)):
            self.assert_kept(self.wt, "登記中的 worktree")

    def test_directory_containing_registered_worktree(self):
        d = self.copy()
        git(self.repo, "worktree", "add", "-q", "-b", "in-tmp", str(d / "sub" / "wt"))
        self.assert_kept(d, "登記中的 worktree")

    def test_checkouts_of_another_repo(self):
        """不是這個 repo 的：主 checkout 在外面還有 worktree、或自己是外面那個 repo 登記的 worktree。"""
        d, away = self.copy(), self.root / "away"
        subprocess.run(["git", "clone", "-q", str(self.root / "o.git"), str(d / "clone")], check=True, capture_output=True)
        git(d / "clone", "worktree", "add", "-q", "-b", "t", str(away))
        self.assert_kept(d, "外面還有登記中的 worktree")
        e = self.copy("e")
        git(away, "worktree", "add", "-q", "-b", "u", str(e / "linked"))
        self.assert_kept(e, "是別的 repo 登記的 worktree")

    def test_inside_a_checkout_of_another_repo(self):
        """宣告的是別的 repo 的 checkout 或 git 目錄裡面的一層。"""
        main, away = self.tmpdir / "main2", self.root / "away"
        subprocess.run(["git", "clone", "-q", str(self.root / "o.git"), str(main)], check=True, capture_output=True)
        (main / "src").mkdir()
        self.assertIn("已刪除", self.clean(main / "src")[1])  # 外面沒有 worktree 的獨立 clone
        (main / "src").mkdir()
        git(main, "worktree", "add", "-q", "-b", "t", str(away))
        for d in (main / "src", main / ".git", main / ".git" / "objects"):
            self.assert_kept(d, "外面還有登記中的 worktree")
        linked = self.tmpdir / "linked"
        git(away, "worktree", "add", "-q", "-b", "u", str(linked))
        (linked / "src").mkdir()
        self.assert_kept(linked / "src", "是別的 repo 登記的 worktree")

    def test_bare_repo_with_worktree_outside(self):
        bare = self.tmpdir / "bare"
        subprocess.run(["git", "clone", "-q", "--bare", str(self.root / "o.git"), str(bare)], check=True, capture_output=True)
        git(bare, "worktree", "add", "-q", "-b", "t", str(self.root / "away"))
        for d in (bare, bare / "objects"):
            self.assert_kept(d, "外面還有登記中的 worktree")

    def test_unreadable_git_data_above(self):
        d = self.copy("main2/src")
        (self.tmpdir / "main2" / ".git" / "worktrees").mkdir(parents=True)
        os.chmod(self.tmpdir / "main2" / ".git" / "worktrees", 0)
        self.addCleanup(os.chmod, self.tmpdir / "main2" / ".git" / "worktrees", 0o700)
        self.assert_kept(d, "讀不到上層的內容")

    def test_worktree_list_of_a_live_session_unreadable(self):
        """開著的 session 在外面的 worktree、主 checkout 在暫存根目錄：git 失敗時不能當成沒有要保護的。"""
        d, main, away = self.copy(), self.tmpdir / "main2", self.root / "away"
        subprocess.run(["git", "clone", "-q", str(self.root / "o.git"), str(main)], check=True, capture_output=True)
        git(main, "worktree", "add", "-q", "-b", "t", str(away))
        self.live(self.tmpdir / "none", cwd=away / "deleted" / "deeper")
        self.assert_kept(main, "repo 的主 checkout")
        real = sc.wcc.run
        with mock.patch.object(sc.wcc, "run", side_effect=lambda cmd, **k: (124, "") if str(away) in cmd else real(cmd, **k)):
            self.assert_kept(d, "讀不到")
        self.live(self.tmpdir / "none", cwd="")
        self.assert_kept(d, "不知道 session 的 cwd")

    def test_symlink_to_outside(self):
        outside = self.root / "outside"
        (outside / "deep").mkdir(parents=True)
        link = self.tmpdir / "link"
        link.symlink_to(outside)
        self.assert_kept(link, "經過 symlink", outside)
        self.assert_kept(link / "deep", "經過 symlink", outside / "deep")

    def test_dot_dot(self):
        d = self.copy()
        self.assert_kept(f"{self.tmpdir}/other/../copy", "路徑含 . 或 ..", d)

    def test_process_cwd_inside(self):
        d = self.copy()
        p = subprocess.Popen(["sleep", "60"], cwd=d / "sub")
        try:
            self.assert_kept(d, f"有 process 在用：{p.pid} sleep")
        finally:
            p.kill()
            p.wait()
        self.assertIn("已刪除", self.clean(d)[1])

    def test_open_file_inside(self):
        d = self.copy()
        with open(d / "sub" / "f.txt") as f:
            p = subprocess.Popen(["sleep", "60"], stdin=f)
        try:
            self.assert_kept(d, f"有 process 在用：{p.pid} sleep")
        finally:
            p.kill()
            p.wait()

    def test_non_ascii_path_in_use(self):
        d = self.copy("副本 a")
        p = subprocess.Popen(["sleep", "60"], cwd=d)
        try:
            self.assert_kept(d, "有 process 在用")
        finally:
            p.kill()
            p.wait()
        self.assertIn("已刪除", self.clean(d)[1])

    def test_lsof_unusable(self):
        d = self.copy()
        with mock.patch.object(sc.wcc, "run", side_effect=lambda cmd, real=sc.wcc.run, **k: (127, "") if cmd[0] == "lsof" else real(cmd, **k)):
            self.assert_kept(d, "lsof 沒有列出自己")

    def test_empty_string(self):
        """空字串會先被清理檢查的格式擋下；帶授權旗標時不看格式，由路徑檢查擋。cwd 在副本裡時也不能刪到 cwd。"""
        d = self.copy()
        old = os.getcwd()
        os.chdir(d)
        self.addCleanup(os.chdir, old)
        rc, out = self.clean("")
        self.assertEqual(rc, 1)
        self.assertIn("只能填「無」或一行一個絕對路徑", out)
        self.assertEqual(self.clean("", authorized=True), (0, "保留：''：空字串\n"))
        self.assertEqual(self.clean("copy", authorized=True), (0, "保留：'copy'：不是絕對路徑\n"))
        self.assertTrue(d.exists())

    def test_live_session_scratch(self):
        d = self.copy("claude-501/s/123456789012/scratchpad")
        self.live(d)
        for path in (d, d / "sub", d.parent):
            self.assert_kept(path, "還開著的 session 的暫存目錄")
        (d.parent / "tasks").mkdir()
        self.assert_kept(d.parent / "tasks", "還開著的 session 的暫存目錄")

    def test_live_session_scratch_outside_the_numbered_layout(self):
        d = self.copy("custom/pad")
        self.live(d)
        for path in (d, d / "sub", d.parent):
            self.assert_kept(path, "還開著的 session 的暫存目錄")

    def test_live_session_without_known_scratch(self):
        d, plain = self.copy("claude-501/s/123456789012/scratchpad"), self.copy("plain")
        self.live(None)
        self.assert_kept(d, "查不到暫存目錄")
        self.assertIn("已刪除", self.clean(plain)[1])

    def test_unreadable_session_records(self):
        """讀不到或寫壞的 session 紀錄算查不到暫存目錄，不是整支失敗。"""
        d, log = self.copy("claude-501/s/123456789012/scratchpad"), self.projects / "p" / "abc-1.jsonl"
        self.live(self.tmpdir / "other")
        good = log.read_bytes()
        for bad in (b'{"scratchpadDirectory":"\\x41"}\n', b'{"scratchpadDirectory":"/a\xff"}\n'):
            log.write_bytes(good + bad)
            self.assert_kept(d, "查不到暫存目錄")
        os.chmod(log, 0)
        self.assert_kept(d, "查不到暫存目錄")
        os.chmod(log, 0o600)
        self.live(self.tmpdir / "other", pid=10 ** 30)
        self.assert_kept(d, "查不到暫存目錄")

    def test_claude_process_without_session_file(self):
        d = self.copy("claude-501/s/123456789012/scratchpad")
        with mock.patch.object(sc.stall, "running_claude_processes", lambda: [(4242, str(self.root), None)]):
            self.assert_kept(d, "['4242']")

    # --- 背景服務與還沒跑過任何一輪的背景 session（issue #225）---
    SOURCE, OWNER, BG = "aaaa-1", "bbbb-2", "cccc-3"

    def log(self, sid, scratch):
        (self.projects / "p").mkdir(exist_ok=True)
        (self.projects / "p" / f"{sid}.jsonl").write_text(
            json.dumps({"type": "attachment", "x": {"scratchpadDirectory": str(scratch)}}, separators=(",", ":")) + "\n")

    def background(self, info=(), state=()):
        """一個移到背景、還沒跑過任何一輪的 session。回 (別的已結束 session 的暫存目錄, 原 session 的暫存目錄)。"""
        mine, source = (self.copy(f"claude-501/s/{n}/scratchpad") for n in ("111111111111", "222222222222"))
        self.log(self.OWNER, mine)
        self.log(self.SOURCE, source)
        self.register(info, state)
        return mine, source

    @staticmethod
    def proc_start():
        return subprocess.run(["ps", "-o", "lstart=", "-p", str(os.getpid())], capture_output=True, text=True,
                              env={**os.environ, "LC_ALL": "C", "TZ": "UTC"}).stdout.strip()

    def register(self, info=(), state=()):
        entry = {"pid": os.getpid(), "sessionId": self.BG, "cwd": str(self.root), "kind": "bg", "status": "idle", "jobId": "cccc",
                 "procStart": self.proc_start(), **dict(info)}
        (self.sessions / "1.json").write_text(json.dumps({k: v for k, v in entry.items() if v is not None}))
        job = self.root / "jobs" / "cccc"
        job.mkdir(parents=True, exist_ok=True)
        entry = {"sessionId": self.BG, "resumeSessionId": self.BG, "movedFromSessionId": self.SOURCE, **dict(state)}
        (job / "state.json").write_text(json.dumps({k: v for k, v in entry.items() if v is not None}))

    def test_unstarted_background_session(self):
        mine, source = self.background()
        for path in (source, source / "sub", source.parent):
            self.assert_kept(path, "還開著的 session 的暫存目錄")
        nobody = self.copy("claude-501/s/333333333333/scratchpad")
        self.assert_kept(nobody, "沒有別的 session 登記過")
        self.assertIn("已刪除", self.clean(mine / "sub")[1])
        self.assertIn("已刪除", self.clean(mine)[1])

    def test_background_session_without_enough_evidence(self):
        mine, source = self.background()
        for info, state in (({"kind": "interactive"}, {}), ({"kind": None}, {}), ({"status": "busy"}, {}), ({"promptedAt": 1}, {}),
                            ({"procStart": None}, {}), ({"procStart": "Mon Jan  1 00:00:00 2001"}, {}),
                            ({}, {"resumeSessionId": "other"}), ({}, {"resumeSessionId": None}),
                            ({"jobId": None}, {}), ({"jobId": "../jobs/cccc"}, {}), ({"jobId": "dddd"}, {}),
                            ({}, {"sessionId": "other"}), ({}, {"movedFromSessionId": None}), ({}, {"movedFromSessionId": 5}),
                            ({}, {"movedFromSessionId": self.BG}), ({}, {"movedFromSessionId": "eeee-5"}), ({}, {"movedFromSessionId": "*"})):
            with self.subTest(info=info, state=state):
                self.register(info, state)
                self.assert_kept(mine, "查不到暫存目錄")
        self.register()
        source_log = self.projects / "p" / f"{self.SOURCE}.jsonl"
        source_log.write_text('{"type":"user"}\n')
        self.assert_kept(mine, "查不到暫存目錄")
        self.log(self.SOURCE, source)
        source_log.write_bytes(source_log.read_bytes() + b'{"scratchpadDirectory":"\\x41"}\n')
        self.assert_kept(mine, "查不到暫存目錄")  # 原 session 的紀錄檔讀不完
        self.log(self.SOURCE, source)
        for text in ("{", "[]"):
            (self.root / "jobs" / "cccc" / "state.json").write_text(text)
            self.assert_kept(mine, "查不到暫存目錄")

    def test_background_session_with_a_log(self):
        """有 jsonl 就不是還沒跑過：查不到暫存目錄照擋，查得到的那個不刪。"""
        mine, _source = self.background()
        own = self.copy("claude-501/s/444444444444/scratchpad")
        (self.projects / "p" / f"{self.BG}.jsonl").write_text('{"type":"user"}\n')
        self.assert_kept(mine, "查不到暫存目錄")
        self.register({"sessionId": "sess_xyz"}, {"sessionId": "sess_xyz", "resumeSessionId": "sess_xyz"})
        self.log("sess_xyz", own)
        for path in (own, mine):  # 認不得的 sessionId 格式：沒去查 jsonl，不能當成沒有
            self.assert_kept(path, "查不到暫存目錄")
        self.register()
        self.log(self.BG, own)
        self.assert_kept(own, "還開著的 session 的暫存目錄")
        self.assertIn("已刪除", self.clean(mine)[1])

    def test_service_processes_do_not_block(self):
        d = self.copy("claude-501/s/123456789012/scratchpad")
        with mock.patch.object(sc.stall, "running_claude_processes", lambda: [(4242, str(self.root), None), (4343, str(self.root), None)]):
            with mock.patch.object(sc, "is_service", lambda pid: pid == 4242):
                self.assert_kept(d, "['4343']")
            with mock.patch.object(sc, "is_service", lambda pid: True):
                self.assertIn("已刪除", self.clean(d)[1])

    def during_scan(self, action, *declared):
        """第一次掃完內容之後、重查之前跑 action。"""
        real, todo = sc.scan, [action]

        def scan(top, protected):
            result = real(top, protected)
            if todo:
                todo.pop()()
            return result
        with mock.patch.object(sc, "scan", scan):
            return self.clean(*declared)[1]

    def test_session_appears_during_checks(self):
        """檢查期間備用程序被認領：成了查不到的 session、用這個目錄的 session，或 worktree 在這個目錄裡的 session。"""
        d = self.copy("claude-501/s/123456789012/scratchpad")
        git(self.repo, "branch", "in-tmp")
        for action, why in ((lambda: self.live(None), "查不到暫存目錄"), (lambda: self.live(d), "還開著的 session 的暫存目錄"),
                            (lambda: self.live(self.tmpdir / "none", cwd=""), "不知道 session 的 cwd"),
                            (lambda: git(self.repo, "worktree", "add", "-q", str(d / "sub" / "wt"), "in-tmp"), "登記中的 worktree")):
            with self.subTest(why):
                (self.sessions / "1.json").unlink(missing_ok=True)
                self.assertIn(why, self.during_scan(action, d))
                self.assertTrue(d.exists())

    def test_unrelated_session_during_checks(self):
        a, b, other = self.copy("a"), self.copy("b"), self.copy("other")
        self.assertEqual(self.during_scan(lambda: self.live(other), a, b), f"已刪除：{a}\n已刪除：{b}\n")

    def test_copy_disappears_during_checks(self):
        """檢查途中目錄消失、又多出無關的保護目錄：只保留這一條，後面的照刪，不丟例外。"""
        a, b, other = self.copy("a"), self.copy("b"), self.copy("other")
        lines = self.during_scan(lambda: (self.live(other), shutil.rmtree(a)), a, b).splitlines()
        self.assertTrue(lines[0].startswith("保留："), lines)
        self.assertEqual(lines[1:], [f"已刪除：{b}"])

    def test_process_enters_during_recheck(self):
        """重查期間才進到目錄裡的 process：in_use 是最後一關，看得到它。"""
        d, real, procs = self.copy(), sc.changed_since, []

        def recheck(*args):
            why = real(*args)
            procs.append(subprocess.Popen(["sleep", "60"], cwd=d / "sub"))
            return why
        try:
            with mock.patch.object(sc, "changed_since", recheck):
                self.assertIn("有 process 在用", self.clean(d)[1])
            self.assertTrue(d.exists())
        finally:
            for p in procs:
                p.kill()
                p.wait()

    def test_claude_shared_directories(self):
        self.copy("claude-501/s/123456789012/scratchpad")
        self.copy("claude-501/-Users-x/sid")
        for rel in ("claude-501", "claude-501/s", "claude-501/-Users-x/sid"):
            self.assert_kept(self.tmpdir / rel, "各 session 共用的目錄")

    def test_other_shapes(self):
        d = self.copy("Copy")
        self.assert_kept(d / "sub" / "f.txt", "不是目錄")
        if (self.tmpdir / "copy").exists():  # 大小寫不敏感的檔案系統
            self.assert_kept(self.tmpdir / "copy", "寫法和磁碟上的名稱不同")
        with mock.patch.object(sc.os, "getuid", return_value=os.getuid() + 1):
            self.assert_kept(d, "擁有者不是自己")
        os.chmod(d / "sub", 0)
        self.addCleanup(os.chmod, d / "sub", 0o700)
        self.assert_kept(d, "讀不完裡面的內容")

    def test_mount_point_inside(self):
        d = self.copy()
        real = os.lstat

        def fake(path, *a, **k):
            st = real(path, *a, **k)
            if str(path) != str(d / "sub"):
                return st
            return os.stat_result(st[:2] + (st.st_dev + 1,) + st[3:])

        with mock.patch.object(sc.os, "lstat", fake):
            self.assert_kept(d, "裡面有掛載點")

    def test_mount_point_itself_or_above(self):
        d, real = self.copy(), os.lstat

        def fake(path, *a, **k):
            st = real(path, *a, **k)
            if not str(path).startswith(str(d)):
                return st
            return os.stat_result(st[:2] + (st.st_dev + 1,) + st[3:])

        with mock.patch.object(sc.os, "lstat", fake):
            self.assert_kept(d, "就是掛載點")
            self.assert_kept(d / "sub", "在掛載點裡")

    def test_path_swapped_after_checks(self):
        """檢查完、刪除前，上層被換成 symlink 或本身被換成別的目錄。"""
        victim, real = self.root / "victim", sc.in_use
        (victim / "leaf" / "sub").mkdir(parents=True)
        os.chmod(victim / "leaf" / "sub", 0o500)

        def swap_parent(top):
            why, par = real(top), os.path.dirname(top)
            os.rename(par, par + ".bak")
            os.symlink(victim, par)
            return why

        def swap_self(top):
            why = real(top)
            os.rename(top, top + ".bak")
            os.mkdir(top)
            return why

        for i, swap in enumerate((swap_parent, swap_self)):
            for locked in (False, True):
                d = self.copy(f"p{i}{locked}/leaf")
                if locked:
                    os.chmod(d / "sub", 0o500)
                with mock.patch.object(sc, "in_use", swap):
                    out = self.clean(d)[1]
                self.assertIn("刪除失敗", out)
                self.assertTrue(d.exists())
                self.assertEqual(os.stat(victim / "leaf" / "sub").st_mode & 0o777, 0o500)

    def test_declared_with_invisible_characters(self):
        d = self.copy()
        for tail in (" ", "\r", "\u200b"):
            self.assertEqual(self.clean(f"{d}{tail}")[0], 1)
            self.assertIn("前後有空白，或含不可見字元", self.clean(f"{d}{tail}", authorized=True)[1])
        self.assertTrue(d.exists())

    def test_failed_delete_is_reported(self):
        d = self.copy()
        with mock.patch.object(sc.shutil, "rmtree", side_effect=PermissionError("x")):
            self.assert_kept(d, "刪除失敗")
        with mock.patch.object(sc.shutil, "rmtree"):
            self.assert_kept(d, "刪除後路徑還在")

    # --- 前置條件 ---
    def test_nothing_deleted_when_clean_check_fails(self):
        d = self.copy()
        (self.wt / "dirty.txt").write_text("x")
        for authorized in (False, True):
            rc, out = self.clean(d, authorized=authorized)
            self.assertEqual(rc, 1)
            self.assertIn("暫存副本一份都不刪", out)
            self.assertTrue(d.exists())

    def test_authorized_ignores_untrusted_declaration(self):
        d = self.copy()
        for over in ({"Worktree": "/elsewhere"}, {"Blockers": "無"}, {"Scratch copies": None}):
            with self.subTest(over):
                rc, out = self.clean(d, authorized=True, **over)
                self.assertEqual(rc, 3)
                self.assertIn("一份都不刪", out)
                self.assertTrue(d.exists())

    def test_nothing_declared(self):
        self.assertEqual(self.clean(), (0, "交付檔宣告沒有暫存副本\n"))
        (self.wt / ".worktrees" / "result.json").unlink()
        self.write(self.merged)
        self.assertEqual(self.run_main(), (0, "沒有 result.json，沒有暫存副本的宣告：不刪\n"))


@unittest.skipUnless(sys.platform == "darwin", "背景服務的形狀只在 macOS 實測過")
class Service(unittest.TestCase):
    """ps 的名稱與參數用夾具，socket 與 cwd 是真的 process、真的 lsof。"""
    HOLD = ("import os,socket,sys\nif sys.argv[1]:\n s=socket.socket(socket.AF_UNIX); s.bind(sys.argv[1]); s.listen()\n"
            "os.chdir(sys.argv[2]); print('ok',flush=True); sys.stdin.read()")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")  # unix socket 路徑長度有上限，$TMPDIR 太長
        self.addCleanup(tmp.cleanup)
        self.dir = f"{tmp.name}/0a1b"
        os.makedirs(self.dir + "/spare")
        p = mock.patch.object(sc, "SERVICE_DIR", tmp.name + "/[0-9a-f]+")
        p.start()
        self.addCleanup(p.stop)

    def check(self, comm, args, sock, cwd, unlink=False):
        """起一個真的開著 sock 的 process，讓 ps 說它叫 comm、參數是 args。"""
        p = subprocess.Popen([sys.executable, "-c", self.HOLD, sock, cwd], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        try:
            p.stdout.readline()
            if unlink:
                os.unlink(sock)
            real = sc.wcc.run
            fake = {"comm=": comm, "args=": args}
            with mock.patch.object(sc.wcc, "run", side_effect=lambda cmd, **k: (0, fake[cmd[2]] + "\n") if cmd[0] == "ps" else real(cmd, **k)):
                return sc.is_service(p.pid)
        finally:
            p.communicate()
            if sock and os.path.exists(sock):
                os.unlink(sock)

    def test_daemon(self):
        sock, exe = self.dir + "/control.sock", "/x/.local/bin/claude"
        args = exe + " daemon run --origin transient"
        self.assertTrue(self.check(exe, args, sock, "/"))
        self.assertFalse(self.check(exe, args, "", "/"))  # 只有參數像
        self.assertFalse(self.check(exe, args, self.dir + "/other.sock", "/"))
        self.assertFalse(self.check(exe, exe + " -p daemon run", sock, "/"))
        self.assertFalse(self.check("node", args, sock, "/"))

    def test_pty_host(self):
        sock, spare = self.dir + "/spare/ab12.pty.sock", self.dir + "/spare"
        args = f"claude bg-pty-host --bg-pty-host {sock} 200 50 -- /x/claude --bg-spare y"
        self.assertTrue(self.check("claude bg-pty-host", args, sock, spare))
        self.assertFalse(self.check("claude bg-pty-host", args, "", spare))
        self.assertFalse(self.check("claude", args, sock, spare))
        self.assertFalse(self.check("claude bg-pty-host", args, self.dir + "/spare/cd34.pty.sock", spare))

    def test_spare(self):
        sock, spare = self.dir + "/spare/ab12.claim.sock", self.dir + "/spare"
        args = f"claude bg-spare --bg-spare {sock}"
        self.assertTrue(self.check("claude bg-spare", args, sock, spare))
        self.assertFalse(self.check("claude bg-spare", args, "", spare))
        self.assertFalse(self.check("claude", args, sock, spare))
        self.assertFalse(self.check("claude bg-spare", args + " more", sock, spare))
        with socket.socket(socket.AF_UNIX) as other:  # socket 檔在，但開著它的是別的 process
            other.bind(sock)
            self.assertFalse(self.check("claude bg-spare", args, "", spare))
        os.unlink(sock)
        self.assertFalse(self.check("claude bg-spare", args, sock, "/"))  # 認領後換了 cwd
        self.assertFalse(self.check("claude bg-spare", args, sock, spare, unlink=True))  # 認領後 socket 檔不見

    def test_gone_process(self):
        p = subprocess.Popen(["true"])
        p.wait()
        self.assertFalse(sc.is_service(p.pid))


class Roots(unittest.TestCase):
    def test_real_roots(self):
        self.assertEqual(sc.split_root("/tmp/a/b"), (os.path.realpath("/tmp"), ["a", "b"]))
        for path in ("/", "/etc", "/tmpx/a", "/usr/tmp", os.path.expanduser("~/x"), "/var/folders", "/private/var/db/x"):
            self.assertIsNone(sc.split_root(path), path)


if __name__ == "__main__":
    unittest.main()
