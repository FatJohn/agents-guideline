"""agl.py 的端到端測試：真的跑指令，家目錄、repo 與 origin 都是暫時的。"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
HOST_KEY = "windows" if platform.system() == "Windows" else "macos"
PASS_THROUGH = {
    "status": ("issue-status.py", ["--repo", "/no/such/repo"]),
    "stall": ("stall-check.py", ["--quiet-min", "x"]),
    "clean-check": ("worktree-clean-check.py", ["--repo", "/no/such", "--worktree", "/no/such"]),
    "result-check": ("result-check.py", ["--worktree", "/no/such"]),
    "queue": ("queue-diff.py", ["--queue", "/no/such"]),
    "usage": ("dispatch-usage.py", ["--days", "x"]),
    "sync-profile": ("sync-profile.py", ["--host-key", "../x"]),
    "sync-codex": ("sync-codex-agents.py", ["--update"]),
}


def snapshot(root: Path) -> dict[str, object]:
    return {
        str(path.relative_to(root)): (
            os.readlink(path) if path.is_symlink() else path.read_bytes() if path.is_file() else "dir"
        )
        for path in sorted(root.rglob("*"))
    }


@unittest.skipIf(platform.system() == "Windows", "symlink 與 .cmd 入口在 Windows 未實跑")
class AglTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        self.repo = self.root / "repo"
        ignore = shutil.ignore_patterns("__pycache__", ".DS_Store")
        shutil.copytree(REPO_ROOT / "global", self.repo / "global", ignore=ignore)
        shutil.copytree(REPO_ROOT / "scripts", self.repo / "scripts", ignore=ignore)
        shutil.copy(REPO_ROOT / ".gitignore", self.repo / ".gitignore")
        self.env = {
            **os.environ,
            "HOME": str(self.home),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            **{f"GIT_{who}_{what}": "t@example.com" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")},
        }
        self.git("init", "-q", "-b", "main")
        self.commit("first")
        self.git("clone", "-q", "--bare", str(self.repo), str(self.root / "origin.git"))
        self.git("remote", "add", "origin", str(self.root / "origin.git"))

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(self.repo), *args], env=self.env, check=True, capture_output=True, text=True
        ).stdout

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def agl(self, *args: str) -> tuple[int, str]:
        result = subprocess.run(
            [sys.executable, str(self.repo / "scripts" / "agl.py"), *args],
            env=self.env, capture_output=True, text=True, cwd=self.root,
        )
        return result.returncode, result.stdout + result.stderr

    def install(self, *args: str) -> str:
        code, output = self.agl("install", "--apply", "--host-key", HOST_KEY, *args)
        self.assertEqual(code, 0, output)
        if "--only" not in args or "claude" in args:
            shutil.copy(self.repo / "global" / "claude" / "settings.snippets.json", self.settings)
        return output

    @property
    def settings(self) -> Path:
        return self.home / ".claude" / "settings.json"

    def assert_doctor(self, code: int, *needles: str) -> None:
        actual, output = self.agl("doctor")
        self.assertEqual(actual, code, output)
        for needle in needles:
            self.assertTrue(
                any(needle in line and ("修法：" in line or "查不出來：" in line) for line in output.splitlines()),
                f"{needle!r} 沒被點名：\n{output}",
            )

    def push_upstream(self, path: str, content: str, remove_skills: tuple[str, ...] = ()) -> None:
        """從另一個 clone 讓 origin/main 往前一個 commit，本機 checkout 留在原地。"""

        clone = Path(tempfile.mkdtemp(dir=self.root)) / "clone"
        self.git("clone", "-q", str(self.root / "origin.git"), str(clone))
        target = clone / path
        target.write_text(content, encoding="utf-8")
        for skill in remove_skills:
            shutil.rmtree(clone / "global" / "shared" / "skills" / skill)
        for args in (["add", "-A"], ["commit", "-q", "-m", "upstream"], ["push", "-q", "origin", "main"]):
            subprocess.run(["git", "-C", str(clone), *args], env=self.env, check=True, capture_output=True)

    def test_preview_writes_nothing(self) -> None:
        for args in ((), ("--copy",)):
            before = snapshot(self.root)
            code, output = self.agl("install", *args)
            self.assertEqual(code, 0, output)
            self.assertEqual(snapshot(self.root), before)
            self.assertIn("controller-context.sh", output)

    def test_install_then_doctor_is_clean_and_reinstall_changes_nothing(self) -> None:
        for args in ((), ("--copy",)):
            with self.subTest(args=args):
                shutil.rmtree(self.home)
                self.home.mkdir()
                self.install(*args)
                self.assertEqual((self.home / ".claude" / "CLAUDE.md").is_symlink(), not args)
                before = snapshot(self.root)
                self.assert_doctor(0)
                self.assertEqual(snapshot(self.root), before)
                code, output = self.agl("install", "--apply")
                self.assertEqual(code, 0, output)
                self.assertEqual(snapshot(self.root), before)

    def test_doctor_names_a_missing_link_a_broken_link_and_a_foreign_link(self) -> None:
        self.install()
        link = self.home / ".claude" / "skills" / "handoff"
        source = os.readlink(link)
        link.unlink()
        self.assert_doctor(1, str(link))
        # 內容相同但不是本 repo（例如舊的 clone）：現在看不出差別，之後不會跟著更新。
        elsewhere = shutil.copytree(source, self.root / "elsewhere")
        link.symlink_to(elsewhere)
        self.assert_doctor(1, str(link))
        link.unlink()
        link.symlink_to(source)
        self.assert_doctor(0)
        retired = self.home / ".claude" / "skills" / "retired"
        retired.symlink_to(self.repo / "global" / "shared" / "skills" / "retired")
        self.assert_doctor(1, str(retired))

    def test_doctor_names_a_damaged_copy_and_install_repairs_a_missing_one(self) -> None:
        self.install("--copy")
        damaged = self.home / ".claude" / "skills" / "handoff" / "SKILL.md"
        original = damaged.read_bytes()
        damaged.write_bytes(original + b"x")
        self.assert_doctor(1, str(damaged))
        damaged.unlink()
        self.assert_doctor(1, str(damaged))
        self.assertEqual(self.agl("install", "--apply")[0], 0)
        self.assertEqual(damaged.read_bytes(), original)
        self.assert_doctor(0)

    def test_doctor_names_a_damaged_codex_agent(self) -> None:
        self.install()
        agent = self.home / ".codex" / "agents" / "verifier.toml"
        original = agent.read_bytes()
        agent.write_bytes(b"x")
        self.assert_doctor(1, str(agent))
        agent.write_bytes(original)
        self.assert_doctor(0)

    def test_doctor_names_a_missing_or_narrowed_required_hook(self) -> None:
        self.install()
        complete = json.loads(self.settings.read_text(encoding="utf-8"))
        missing = json.loads(json.dumps(complete))
        missing["hooks"]["SessionStart"] = []
        narrowed = json.loads(json.dumps(complete))
        narrowed["hooks"]["SessionStart"][0]["matcher"] = "startup"
        for settings in (missing, narrowed):
            self.settings.write_text(json.dumps(settings), encoding="utf-8")
            self.assert_doctor(1, "controller-context.sh")
        self.settings.write_text(json.dumps({**complete, "disableAllHooks": True}), encoding="utf-8")
        self.assert_doctor(1, "disableAllHooks")
        self.settings.write_text("{", encoding="utf-8")
        self.assert_doctor(1, "查不出來：hook 登記")
        self.settings.write_text(json.dumps({"hooks": {"SessionStart": complete["hooks"]["SessionStart"]}}), encoding="utf-8")
        self.assert_doctor(0)

    def test_doctor_reports_a_checkout_behind_origin(self) -> None:
        self.install()
        self.push_upstream("global/claude/route-card.md", "# new\n")
        self.assert_doctor(1, "落後 origin/main")
        self.git("fetch", "-q", "origin", "main")
        self.assert_doctor(1, "落後 origin/main 1 個 commit")
        self.assertEqual(self.agl("update")[0], 0)
        self.assert_doctor(0)

    def test_doctor_does_not_treat_an_unreachable_origin_as_fine(self) -> None:
        self.install()
        self.git("remote", "set-url", "origin", str(self.root / "gone.git"))
        self.assert_doctor(1, "查不出來：")

    def test_doctor_on_a_fresh_home_says_not_installed(self) -> None:
        (self.home / ".claude").mkdir()
        (self.home / ".claude" / "CLAUDE.md").write_text("mine", encoding="utf-8")
        self.assert_doctor(1, "還沒安裝")

    def test_one_side_install_is_complete_for_doctor_and_update(self) -> None:
        self.install("--only", "claude")
        self.assertFalse((self.home / ".codex").exists())
        self.assert_doctor(0)
        self.assertEqual(self.agl("update")[0], 0)
        self.assertFalse((self.home / ".codex").exists())

    def test_printed_fixes_stay_on_the_installed_side(self) -> None:
        for side, other, link in (
            ("codex", ".claude", ".agents/skills/handoff"),
            ("claude", ".codex", ".claude/skills/handoff"),
        ):
            with self.subTest(side=side):
                shutil.rmtree(self.home)
                self.home.mkdir()
                self.install("--only", side)
                (self.home / link).unlink()
                self.assert_doctor(1, "install --apply")
                self.assertEqual(self.agl("install", "--apply")[0], 0)
                self.assert_doctor(0)
                self.assertFalse((self.home / other).exists())

    def test_an_old_copy_inside_a_symlink_install_is_not_sent_to_update(self) -> None:
        self.install()
        card = self.home / ".claude" / "route-card.md"
        old = card.read_bytes()
        card.unlink()
        card.write_bytes(old)
        self.push_upstream("global/claude/route-card.md", "# new\n")
        self.agl("update")
        output = self.agl("doctor")[1]
        line = next(line for line in output.splitlines() if "舊版內容" in line)
        self.assertIn("移走它再跑", line)
        card.unlink()
        self.assertEqual(self.agl("install", "--apply")[0], 0)
        self.assert_doctor(0)

    def test_fixes_for_a_copy_install_follow_the_whole_batch(self) -> None:
        self.install("--copy")
        self.push_upstream("global/claude/route-card.md", "# new\n")
        self.git("pull", "-q", "--ff-only", "origin", "main")
        missing = self.home / ".claude" / "ripgreprc"
        missing.unlink()
        (self.home / ".claude" / "skills" / "handoff" / "SKILL.md").unlink()
        self.assertEqual(self.agl("doctor")[1].count("agl.py\" update"), 3)
        edited = self.home / ".claude" / "CLAUDE.md"
        edited.write_text("edited", encoding="utf-8")
        output = self.agl("doctor")[1]
        self.assertEqual(output.count("先處理內容不是本 repo 任何版本的檔"), 3, output)
        code, update = self.agl("update")
        self.assertEqual(code, 1)
        self.assertIn("這一批都沒有更新", update)
        command = re.search(r"sync-profile --apply --update --host-key \w+", output)
        assert command
        self.assertEqual(self.agl(*command.group().split())[0], 0)
        self.assert_doctor(0)

    def test_the_host_file_titled_with_this_hostname_wins_over_the_platform_default(self) -> None:
        mine = self.repo / "global" / "shared" / "hosts" / "zz-mine.md"
        mine.write_text(f"# 本機事實：我的機器（hostname：`{socket.gethostname()}`）\n", encoding="utf-8")
        for other in mine.parent.glob("*.md"):
            if other != mine:
                other.write_text("# 本機事實：別台\n", encoding="utf-8")
        self.commit("hosts")
        self.assertEqual(self.agl("install", "--apply")[0], 0)
        facts = self.home / ".claude" / "host-facts.md"
        self.assertEqual(Path(os.readlink(facts)), mine)

    def test_codex_side_needs_no_host_facts_on_other_platforms(self) -> None:
        for facts in (self.repo / "global" / "shared" / "hosts").glob("*.md"):
            facts.write_text("# 本機事實：別台\n", encoding="utf-8")
        self.commit("hosts")
        self.git("push", "-q", "origin", "main")
        patch = self.root / "patch"
        patch.mkdir()
        (patch / "sitecustomize.py").write_text("import platform\nplatform.system = lambda: 'Linux'\n", encoding="utf-8")
        self.env["PYTHONPATH"] = str(patch)
        for command in (("install", "--apply", "--only", "codex"), ("update",), ("install", "--apply"), ("doctor",)):
            code, output = self.agl(*command)
            self.assertEqual(code, 0, output)
        self.assertEqual(self.agl("install", "--apply", "--only", "claude")[0], 1)

    def test_an_own_entry_file_counts_only_when_everything_is_merged(self) -> None:
        entry = self.home / ".claude" / "CLAUDE.md"
        entry.parent.mkdir()
        entry.write_text("my own rules\n", encoding="utf-8")
        self.assertEqual(self.agl("install", "--apply")[0], 1)
        shutil.copy(self.repo / "global" / "claude" / "settings.snippets.json", self.settings)
        self.assert_doctor(1, str(entry))
        ours = (self.repo / "global" / "claude" / "CLAUDE.md").read_text(encoding="utf-8")
        merged = "my own rules\n\n" + ours
        entry.write_text(merged, encoding="utf-8")
        self.assert_doctor(0)
        self.assertEqual(self.agl("update")[0], 0)
        self.assertEqual(entry.read_text(encoding="utf-8"), merged)
        entry.write_text(merged.replace(ours.splitlines()[-1], ""), encoding="utf-8")
        self.assert_doctor(1, str(entry))

    def test_git_failures_keep_the_real_reason(self) -> None:
        self.install()
        ssh = self.root / "ssh"
        ssh.write_text("#!/bin/sh\necho 'ssh: Could not resolve hostname example.invalid' >&2\nexit 255\n", encoding="utf-8")
        ssh.chmod(0o755)
        self.env["GIT_SSH"] = str(ssh)
        self.git("remote", "set-url", "origin", "git@example.invalid:a/b.git")
        self.assert_doctor(1, "Could not resolve hostname")
        self.assertIn("Could not resolve hostname", self.agl("update")[1])

    def test_install_keeps_and_names_files_it_did_not_create(self) -> None:
        mine = {
            self.home / ".claude" / "CLAUDE.md": b"mine",
            self.home / ".codex" / "agents" / "verifier.toml": b"mine",
            self.home / ".local" / "bin" / "agl": b"mine",
        }
        for args in ((), ("--copy",)):
            with self.subTest(args=args):
                shutil.rmtree(self.home)
                for path, content in mine.items():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(content)
                code, output = self.agl("install", "--apply", *args)
                self.assertEqual(code, 1, output)
                for path, content in mine.items():
                    self.assertEqual(path.read_bytes(), content)
                    self.assertIn(str(path), output)

    def test_update_refreshes_old_copies_but_not_edited_ones(self) -> None:
        self.install("--copy")
        self.push_upstream("global/claude/route-card.md", "# new\n")
        card = self.home / ".claude" / "route-card.md"
        code, output = self.agl("update")
        self.assertEqual(code, 0, output)
        self.assertEqual(card.read_text(encoding="utf-8"), "# new\n")
        self.assert_doctor(0)

        card.write_text("edited here\n", encoding="utf-8")
        self.push_upstream("global/claude/CLAUDE.md", "# new entry\n")
        code, output = self.agl("update")
        self.assertEqual(code, 1, output)
        self.assertIn(str(card), output)
        self.assertEqual(card.read_text(encoding="utf-8"), "edited here\n")

    def test_update_refreshes_codex_agents(self) -> None:
        self.install()
        agent = "global/codex/agents/verifier.toml"
        changed = (self.repo / agent).read_text(encoding="utf-8") + "\n# new\n"
        self.push_upstream(agent, changed)
        self.assertEqual(self.agl("update")[0], 0)
        self.assertEqual((self.home / ".codex" / "agents" / "verifier.toml").read_text(encoding="utf-8"), changed)

    def remove_a_skill_upstream(self) -> None:
        source = self.repo / "scripts" / "sync-profile.py"
        shorter = source.read_text(encoding="utf-8").replace('    "layer-audit",\n', "")
        self.push_upstream("scripts/sync-profile.py", shorter, remove_skills=("layer-audit",))
        code, output = self.agl("update")
        self.assertEqual(code, 0, output)

    def test_update_survives_a_removed_skill_in_a_copy_install(self) -> None:
        self.install("--copy")
        self.remove_a_skill_upstream()
        self.assert_doctor(0)

    def test_doctor_names_the_link_of_a_removed_skill_after_update(self) -> None:
        self.install()
        self.remove_a_skill_upstream()
        self.assert_doctor(1, str(self.home / ".claude" / "skills" / "layer-audit"))

    def test_update_refuses_a_dirty_tree_and_another_branch(self) -> None:
        self.install()
        self.push_upstream("global/claude/route-card.md", "# new\n")
        head = self.git("rev-parse", "HEAD")
        (self.repo / "note.txt").write_text("x", encoding="utf-8")
        self.assertEqual(self.agl("update")[0], 1)
        (self.repo / "note.txt").unlink()
        self.git("switch", "-q", "-c", "topic")
        self.assertEqual(self.agl("update")[0], 1)
        self.git("switch", "-q", "main")
        self.assertEqual(self.git("rev-parse", "HEAD"), head)

    def test_update_refuses_to_merge_diverged_history(self) -> None:
        self.install()
        self.push_upstream("global/claude/route-card.md", "# new\n")
        (self.repo / "local.txt").write_text("x", encoding="utf-8")
        self.commit("local")
        head = self.git("rev-parse", "HEAD")
        self.assertEqual(self.agl("update")[0], 1)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)

    def test_a_linked_worktree_is_never_an_install_source(self) -> None:
        self.git("worktree", "add", "-q", str(self.root / "issue"))
        for command in (["install", "--apply"], ["update"]):
            result = subprocess.run(
                [sys.executable, str(self.root / "issue" / "scripts" / "agl.py"), *command],
                env=self.env, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn(str(self.repo / "scripts" / "agl.py"), result.stderr)
        self.assertEqual(snapshot(self.home), {})
        doctor = subprocess.run(
            [sys.executable, str(self.root / "issue" / "scripts" / "agl.py"), "doctor"],
            env=self.env, capture_output=True, text=True,
        )
        self.assertIn(f'{self.repo / "scripts" / "agl.py"}" install', doctor.stdout)

    def test_the_installed_command_runs(self) -> None:
        self.install()
        result = subprocess.run([str(self.home / ".local" / "bin" / "agl"), "doctor"], env=self.env, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_pass_through_matches_the_original_script(self) -> None:
        listed = re.findall(r"（([a-z-]+\.py)）", self.agl("--help")[1])
        self.assertEqual(sorted(listed), sorted(script for script, _ in PASS_THROUGH.values()))
        for name, (script, failing) in PASS_THROUGH.items():
            for args, fails in ((["--help"], False), (failing, True)):
                with self.subTest(name=name, args=args):
                    runs = [
                        subprocess.run([sys.executable, *command, *args], env=self.env, capture_output=True, cwd=self.root)
                        for command in (
                            [str(self.repo / "scripts" / script)],
                            [str(self.repo / "scripts" / "agl.py"), name],
                        )
                    ]
                    self.assertEqual(runs[0].returncode != 0, fails, runs[0])
                    for field in ("returncode", "stdout", "stderr"):
                        self.assertEqual(getattr(runs[0], field), getattr(runs[1], field))


class InstallTableTests(unittest.TestCase):
    def test_the_skill_row_in_install_md_matches_the_installed_list(self) -> None:
        source = (REPO_ROOT / "scripts" / "sync-profile.py").read_text(encoding="utf-8")
        listed = re.search(r"^SHARED_SKILLS = \((.*?)^\)", source, re.S | re.M)
        row = re.search(r"name ∈ ([^|]+?) \|", (REPO_ROOT / "docs" / "install.md").read_text(encoding="utf-8"))
        assert listed and row
        self.assertEqual(row.group(1).split("、"), re.findall(r'"([^"]+)"', listed.group(1)))


if __name__ == "__main__":
    unittest.main()
