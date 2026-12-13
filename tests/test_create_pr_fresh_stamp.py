"""Assertions for global/shared/skills/create-pr/scripts/fresh_stamp.py.

The four starting-point cases run against throwaway git repos; the corpus case replays real stamp lines from
this repo's PRs (tests/fixtures/fresh-stamp/corpus.txt) through the formatter and the create-pr query.
"""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "global" / "shared" / "skills" / "create-pr" / "scripts" / "fresh_stamp.py"
SKILL = REPO_ROOT / "global" / "shared" / "skills" / "create-pr" / "SKILL.md"
CONTRACTS = [REPO_ROOT / "global" / p for p in ("claude/agents/verifier.md", "codex/agents/verifier.toml",
                                                "codex/agents/sol_verifier.toml")]
CORPUS = REPO_ROOT / "tests" / "fixtures" / "fresh-stamp" / "corpus.txt"

_spec = importlib.util.spec_from_file_location("fresh_stamp", SCRIPT)
fs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fs)

# create-pr 2.6「查詢」: the line filter, then the "only unverified" filter.
QUERY_LINE = re.compile(r"^Fresh-verification: ")
QUERY_UNVERIFIED = re.compile(r"無 fresh 驗收|未驗收")
ENTRY = re.compile(r"^(?P<role>\S+) (?P<verdict>\S+) @(?P<state>[0-9a-f]+(?:\+[0-9a-f]{12})?) "
                   r"\+(?P<n>\d+) (?P<close>無後續|機械結案|delta|未驗收)$")


def state_command(contract: Path) -> str:
    """The contract's own 受驗狀態 shell block, without its `W=<…>` placeholder line."""
    return re.search(r"```bash\nW=<[^>]*>\n(.*?)```", contract.read_text(encoding="utf-8"), re.S)[1]


def parse(line: str):
    """Field-level reading of a stamp line, by the grammar in create-pr 2.6."""
    if not QUERY_LINE.match(line):
        raise AssertionError(line)
    body = line[len("Fresh-verification: "):]
    if body.startswith("無 fresh 驗收 — "):
        return ("none", body[len("無 fresh 驗收 — "):])
    entries = []
    for part in body.split("; "):
        m = ENTRY.match(part)
        if not m:
            raise AssertionError(part)
        entries.append((m["role"], m["verdict"], m["state"], int(m["n"]), m["close"]))
    return ("entries", entries)


def query(line: str):
    return (bool(QUERY_LINE.match(line)), bool(QUERY_UNVERIFIED.search(line)))


ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.test", "GIT_COMMITTER_NAME": "t",
       "GIT_COMMITTER_EMAIL": "t@example.test", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


class GitRepoCase(unittest.TestCase):
    OBJECT_FORMAT = "sha1"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = self.tmp.name
        self.git("init", "-q", "-b", "main", f"--object-format={self.OBJECT_FORMAT}")
        self.a = self.commit("a.txt", "one\n")
        self.git("branch", "base")  # the PR's base branch; commits made on main after this are the PR's

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args, input_bytes=None) -> str:
        r = subprocess.run(["git", "-C", self.repo, *args], env=ENV, capture_output=True, input=input_bytes, check=True)
        return r.stdout.decode().strip()

    def write(self, name, text):
        Path(self.repo, name).write_text(text)

    def commit(self, name, text) -> str:
        self.write(name, text)
        self.git("add", name)
        self.git("commit", "-q", "-m", name)
        return self.git("rev-parse", "HEAD")

    def verified_state(self, contract=CONTRACTS[0]) -> str:
        """受驗狀態 as the verifier records it: the contract's command run on this worktree."""
        r = subprocess.run(["bash", "-c", state_command(contract)], env={**ENV, "W": self.repo}, capture_output=True,
                           text=True, check=True)
        return r.stdout.strip()

    def worktree_fingerprint(self) -> str:
        return self.verified_state().partition("+")[2]

    def run_cli(self, *args, base="base"):
        extra = ["--base", base] if base and "--none" not in args else []
        return subprocess.run([sys.executable, str(SCRIPT), "-C", self.repo, *extra, *args], env=ENV,
                              capture_output=True, text=True)

    def stamp(self, *args) -> str:
        r = self.run_cli(*args)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.count("\n"), 1)
        return r.stdout.rstrip("\n")


class StartingPoints(GitRepoCase):
    def test_clean_sha_counts_every_later_commit(self):
        self.commit("b.txt", "b\n")
        self.commit("c.txt", "c\n")
        out = self.stamp("-e", "verifier", "OPEN", self.a, "機械結案")
        self.assertEqual(out, f"Fresh-verification: verifier OPEN @{self.a[:12]} +2 機械結案")

    def test_fingerprint_found_skips_the_commit_that_holds_the_verified_change(self):
        self.write("a.txt", "one\ntwo\n")
        fp = self.worktree_fingerprint()
        self.git("commit", "-q", "-am", "verified change")
        self.commit("c.txt", "c\n")
        out = self.stamp("-e", "verifier", "CONVERGED", f"{self.a}+{fp}", "機械結案")
        self.assertEqual(out, f"Fresh-verification: verifier CONVERGED @{self.a[:12]}+{fp} +1 機械結案")

    def test_fingerprint_not_found_falls_back_to_the_sha(self):
        # PR #156: the verified state left new files untracked, so no commit's diff hashes to the fingerprint.
        self.write("a.txt", "one\ntwo\n")
        fp = self.worktree_fingerprint()
        self.write("new.txt", "untracked at verification time\n")
        self.git("add", "new.txt")
        self.git("commit", "-q", "-am", "verified change plus new file")
        self.commit("c.txt", "c\n")
        out = self.stamp("-e", "verifier", "CONVERGED", f"{self.a}+{fp}")
        self.assertEqual(out, f"Fresh-verification: verifier CONVERGED @{self.a[:12]}+{fp} +2 未驗收")

    def test_no_later_commit_is_always_no_followup(self):
        head = self.commit("b.txt", "b\n")
        for close in ([], ["delta"], ["機械結案"], ["未驗收"]):
            with self.subTest(close=close):
                out = self.stamp("-e", "verifier", "CONVERGED", head, *close)
                self.assertEqual(out, f"Fresh-verification: verifier CONVERGED @{head[:12]} +0 無後續")


class FingerprintAlgorithm(GitRepoCase):
    def test_fingerprint_follows_the_verified_repo_not_the_cwd(self):
        """hash-object uses the object format of the repo it runs in, and the verifier's cwd may be another repo."""
        self.write("a.txt", "one\ntwo\n")
        with tempfile.TemporaryDirectory() as other:
            for fmt in ("sha1", "sha256"):
                cwd = Path(other, fmt)
                subprocess.run(["git", "init", "-q", f"--object-format={fmt}", str(cwd)], env=ENV, check=True)
                for contract in CONTRACTS:
                    with self.subTest(cwd=fmt, contract=contract.name):
                        r = subprocess.run(["bash", "-c", state_command(contract)], env={**ENV, "W": self.repo}, cwd=cwd,
                                           capture_output=True, text=True, check=True)
                        self.assertEqual(r.stdout.strip(), f"{self.a}+{PrefixConfig.PINNED}")


class Sha256StartingPoints(StartingPoints):
    """The same starting-point cases in a repo whose commit hashes are 64 characters (issue #184)."""

    OBJECT_FORMAT = "sha256"

    def test_full_and_abbreviated_sha_give_the_same_stamp(self):
        self.assertEqual(len(self.a), 64)
        self.commit("b.txt", "b\n")
        expected = f"Fresh-verification: verifier OPEN @{self.a[:12]} +1 未驗收"
        for state in (self.a, self.a[:40], self.a[:7]):
            with self.subTest(length=len(state)):
                self.assertEqual(self.stamp("-e", "verifier", "OPEN", state), expected)

    def test_other_lengths_and_characters_are_rejected(self):
        for state in (self.a[:41], self.a[:63], self.a + "0", self.a * 2, self.a[:6], "A" * 64, "g" + self.a[1:]):
            for suffix in ("", "+abcdef012345"):
                with self.subTest(state=state, suffix=suffix):
                    r = self.run_cli("-e", "verifier", "OPEN", state + suffix)
                    self.assertEqual((r.returncode, r.stdout), (2, ""))
                    self.assertIn("受驗狀態要是 SHA", r.stderr)


class PrefixConfig(GitRepoCase):
    """The fingerprint must not depend on the user's diff prefix settings (issue #163)."""

    # What the command without prefix flags gave for this change under default config; stamps already in PRs use it.
    PINNED = "b5388c31e6ff"

    def test_verified_change_is_found_whatever_the_prefix_config(self):
        configs = {
            "mnemonicPrefix": {"diff.mnemonicPrefix": "true"},
            "noprefix": {"diff.noprefix": "true"},
            "srcPrefix and dstPrefix": {"diff.srcPrefix": "x/", "diff.dstPrefix": "y/"},
        }
        for name, config in configs.items():
            for contract in CONTRACTS:
                with self.subTest(config=name, contract=contract.name):
                    self.git("reset", "-q", "--hard", self.a)
                    for key, value in config.items():
                        self.git("config", key, value)
                    self.write("a.txt", "one\ntwo\n")
                    state = self.verified_state(contract)
                    self.git("commit", "-q", "-am", "verified change")
                    self.commit("c.txt", "c\n")
                    self.assertEqual(state, f"{self.a}+{self.PINNED}")
                    self.assertEqual(self.stamp("-e", "verifier", "CONVERGED", state),
                                     f"Fresh-verification: verifier CONVERGED @{self.a[:12]}+{self.PINNED} +1 未驗收")
                    for key in config:
                        self.git("config", "--unset", key)

    def test_default_config_fingerprint_is_unchanged(self):
        self.write("a.txt", "one\ntwo\n")
        self.assertEqual(self.verified_state(), f"{self.a}+{self.PINNED}")

    def test_contracts_rule_and_script_use_the_same_flags(self):
        for contract in CONTRACTS:
            with self.subTest(contract=contract.name):
                self.assertEqual(state_command(contract), state_command(CONTRACTS[0]))
                self.assertIn(f" diff HEAD {fs.DIFF_FLAGS} | git -C \"$W\" hash-object", state_command(contract))
        self.assertIn(f"`{fs.DIFF_FLAGS}`", SKILL.read_text(encoding="utf-8"))


class Closing(GitRepoCase):
    def test_later_commits_without_close_print_unverified(self):
        self.commit("b.txt", "b\n")
        self.assertEqual(self.stamp("-e", "code-review", "findings=3", self.a),
                         f"Fresh-verification: code-review findings=3 @{self.a[:12]} +1 未驗收")

    def test_two_entries_open_then_delta_converged(self):
        b = self.commit("a.txt", "fix\n")
        out = self.stamp("-e", "verifier", "OPEN", self.a, "delta", "-e", "verifier", "CONVERGED", b)
        self.assertEqual(out, f"Fresh-verification: verifier OPEN @{self.a[:12]} +1 delta; "
                              f"verifier CONVERGED @{b[:12]} +0 無後續")

    def test_none_form(self):
        self.assertEqual(self.stamp("--none", "只改 README 錯字"), "Fresh-verification: 無 fresh 驗收 — 只改 README 錯字")

    def rebase_onto_newer_base(self) -> str:
        """Verify an uncommitted change on main, commit it, advance base by two commits, rebase main onto it and add
        one more commit. Returns the 受驗狀態 the verifier recorded."""
        self.write("a.txt", "one\ntwo\n")
        state = f"{self.a}+{self.worktree_fingerprint()}"
        self.git("commit", "-q", "-am", "verified change")
        self.git("checkout", "-q", "base")
        self.commit("b1.txt", "b1\n")
        self.commit("b2.txt", "b2\n")
        self.git("checkout", "-q", "main")
        self.git("rebase", "-q", "base")
        self.commit("c.txt", "c\n")
        return state

    def test_rebase_onto_newer_base_does_not_count_base_commits(self):
        # PR #159: after the rebase the formula without the base counted #158's three commits too.
        state = self.rebase_onto_newer_base()
        self.assertEqual(self.stamp("-e", "verifier", "OPEN", state, "機械結案"),
                         f"Fresh-verification: verifier OPEN @{state[:12]}{state[40:]} +1 機械結案")

    def test_verified_sha_rewritten_by_rebase_still_counts(self):
        self.commit("f.txt", "f\n")
        verified = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "base")
        self.commit("b1.txt", "b1\n")
        self.git("checkout", "-q", "main")
        self.git("rebase", "-q", "base")
        self.commit("c.txt", "c\n")
        self.assertEqual(self.stamp("-e", "verifier", "OPEN", verified, "delta"),
                         f"Fresh-verification: verifier OPEN @{verified[:12]} +1 delta")

    def test_codex_roles(self):
        self.assertIn("sol_verifier PROSE-ONLY", self.stamp("-e", "sol_verifier", "PROSE-ONLY", self.a))
        self.assertIn("reviewer findings=0", self.stamp("-e", "reviewer", "findings=0", self.a))


class RebasedVerifiedState(GitRepoCase):
    """The verified SHA was rewritten by a rebase onto a newer base (issue #166)."""

    def advance_base(self, name, text):
        self.git("checkout", "-q", "base")
        self.commit(name, text)
        self.git("checkout", "-q", "main")

    def rebase(self, *resolutions):
        """Rebase main onto base, answering each stop with the next (file, text) resolution."""
        pending = list(resolutions)
        r = subprocess.run(["git", "-C", self.repo, "rebase", "-q", "base"], env=ENV, capture_output=True)
        while r.returncode:
            name, text = pending.pop(0)
            self.write(name, text)
            self.git("add", name)
            r = subprocess.run(["git", "-C", self.repo, "-c", "core.editor=true", "rebase", "--continue"], env=ENV,
                               capture_output=True)
        self.assertEqual(pending, [])

    def pr_commits(self) -> list[str]:
        return self.git("rev-list", "--reverse", "base..main").split()

    def test_rebase_only_prints_no_followup(self):
        self.commit("p1.txt", "p1\n")
        verified = self.commit("p2.txt", "p2\n")
        self.advance_base("b1.txt", "b1\n")
        self.rebase()
        self.assertNotIn(verified, self.pr_commits())
        self.assertEqual(self.stamp("-e", "verifier", "CONVERGED", verified),
                         f"Fresh-verification: verifier CONVERGED @{verified[:12]} +0 無後續")

    def test_rebase_then_one_new_commit_prints_plus_one(self):
        self.commit("p1.txt", "p1\n")
        verified = self.commit("p2.txt", "p2\n")
        self.advance_base("b1.txt", "b1\n")
        self.rebase()
        self.commit("CHANGELOG.md", "entry\n")
        self.assertEqual(self.stamp("-e", "verifier", "CONVERGED", verified),
                         f"Fresh-verification: verifier CONVERGED @{verified[:12]} +1 未驗收")

    def test_conflict_resolution_that_changes_the_verified_commit_counts_it(self):
        verified = self.commit("a.txt", "one\nmine\n")
        self.advance_base("a.txt", "one\ntheirs\n")
        self.rebase(("a.txt", "one\nmine and theirs\n"))
        self.assertEqual(self.stamp("-e", "verifier", "CONVERGED", verified),
                         f"Fresh-verification: verifier CONVERGED @{verified[:12]} +1 未驗收")

    def test_earlier_commit_changed_by_conflict_counts_even_if_the_verified_commit_matches(self):
        # The verified commit's own patch-id survives the rebase; the commit before it does not.
        self.commit("a.txt", "one\nmine\n")
        verified = self.commit("p2.txt", "p2\n")
        self.advance_base("a.txt", "one\ntheirs\n")
        self.rebase(("a.txt", "one\nmine and theirs\n"))
        self.assertEqual(self.stamp("-e", "verifier", "CONVERGED", verified),
                         f"Fresh-verification: verifier CONVERGED @{verified[:12]} +2 未驗收")

    def test_resolution_that_differs_only_in_whitespace_counts(self):
        # The resolution drops base's trailing space; without --verbatim patch-id would call the two commits equal.
        self.commit("a.txt", "one\nx=1\nthree\n")
        self.git("branch", "-f", "base")
        verified = self.commit("a.txt", "one\nx=2\nthree\n")
        self.advance_base("a.txt", "one\nx=1 \nthree\n")
        self.rebase(("a.txt", "one\nx=2\nthree\n"))
        self.assertEqual(self.stamp("-e", "verifier", "CONVERGED", verified),
                         f"Fresh-verification: verifier CONVERGED @{verified[:12]} +1 未驗收")

    def test_commit_without_a_patch_id_counts(self):
        # An empty commit has no patch-id, so the pair can't be shown equal.
        self.git("commit", "-q", "--allow-empty", "-m", "empty")
        verified = self.commit("p2.txt", "p2\n")
        self.advance_base("b1.txt", "b1\n")
        self.rebase()
        self.assertEqual(len(self.pr_commits()), 2)
        self.assertEqual(self.stamp("-e", "verifier", "CONVERGED", verified),
                         f"Fresh-verification: verifier CONVERGED @{verified[:12]} +2 未驗收")

    def test_change_moved_to_an_identical_block_counts(self):
        # patch-id ignores line numbers: the rewritten commit puts the same hunk into the second identical block.
        block = "c1\nc2\nc3\nX\nc4\nc5\nc6\n"
        self.commit("r.txt", "HEAD1\n" + block + "mid\n" + block)
        self.git("branch", "-f", "base")
        verified = self.commit("r.txt", "HEAD1\n" + block.replace("X", "Y") + "mid\n" + block)
        self.advance_base("r.txt", "HEAD2\n" + block + "mid\n" + block)
        self.git("reset", "-q", "--hard", "base")
        self.commit("r.txt", "HEAD2\n" + block + "mid\n" + block.replace("X", "Y"))
        ids = self.git("diff-tree", "--stdin", "-p", input_bytes=f"{verified}\nHEAD\n".encode())
        self.assertEqual(len({l.split()[0] for l in self.git("patch-id", "--verbatim", input_bytes=ids.encode()
                                                             + b"\n").splitlines()}), 1)
        self.assertEqual(self.stamp("-e", "verifier", "CONVERGED", verified),
                         f"Fresh-verification: verifier CONVERGED @{verified[:12]} +1 未驗收")

    def test_commit_hidden_behind_merges_with_skewed_dates_counts(self):
        # By date, Y (same patch as p1) sorts first and c (same patch as the verified commit) second, so the anchor
        # would be c, whose history holds p: p1's change plus unverified extra.txt. Topo order pairs p instead.
        self.commit("p1.txt", "p1\n")
        verified = self.commit("p2.txt", "p2\n")
        self.advance_base("u.txt", "u\n")
        base = self.git("rev-parse", "base")
        self.git("checkout", "-q", "-B", "main", base)
        self.write("extra.txt", "UNVERIFIED\n")
        self.git("add", "extra.txt")
        p = self.commit_at("p1.txt", "p1\n", self.dated("2026-01-05"))
        self.commit_at("p2.txt", "p2\n", self.dated("2026-01-03"))
        self.git("checkout", "-q", "-b", "z", p)
        self.commit_at("z.txt", "z\n", self.dated("2026-01-06"))
        self.git("checkout", "-q", "-b", "y", base)
        self.commit_at("p1.txt", "p1\n", self.dated("2026-01-01"))
        self.git("checkout", "-q", "main")
        for branch, day in (("z", "2026-01-07"), ("y", "2026-01-08")):
            subprocess.run(["git", "-C", self.repo, "merge", "-q", "--no-ff", "-m", f"merge {branch}", branch],
                           env={**ENV, **self.dated(day)}, check=True, capture_output=True)
        self.assertEqual(self.stamp("-e", "verifier", "CONVERGED", verified),
                         f"Fresh-verification: verifier CONVERGED @{verified[:12]} +6 未驗收")

    @staticmethod
    def dated(day):
        return {"GIT_COMMITTER_DATE": f"{day}T00:00:00", "GIT_AUTHOR_DATE": f"{day}T00:00:00"}

    def test_paired_commits_on_parallel_branches_count_like_before(self):
        # Both pairs match, but the rewritten verified commit no longer has the rewritten p1 under it.
        self.commit("p1.txt", "p1\n")
        verified = self.commit("pv.txt", "v\n")
        self.advance_base("b1.txt", "b1\n")
        self.git("reset", "-q", "--hard", "base")
        self.commit("p1.txt", "p1\n")
        self.git("checkout", "-q", "-b", "side", "base")
        self.commit("pv.txt", "v\n")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "M", "side")
        self.assertEqual(self.stamp("-e", "verifier", "CONVERGED", verified),
                         f"Fresh-verification: verifier CONVERGED @{verified[:12]} +3 未驗收")

    def commit_at(self, name, text, dates) -> str:
        self.write(name, text)
        self.git("add", name)
        subprocess.run(["git", "-C", self.repo, "commit", "-q", "-m", name], env={**ENV, **dates}, check=True,
                       capture_output=True)
        return self.git("rev-parse", "HEAD")

    def test_head_unrelated_to_base_counts_like_before(self):
        # The verified SHA is on the base and head shares no history with it: no branch point, no error.
        self.git("checkout", "-q", "--orphan", "other")
        self.git("rm", "-rqf", ".")
        self.commit("q.txt", "q\n")
        r = self.run_cli("--head", "other", "-e", "verifier", "CONVERGED", self.a)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, f"Fresh-verification: verifier CONVERGED @{self.a[:12]} +1 未驗收\n")

    def test_fingerprint_found_after_rebase_of_a_verified_pr_commit(self):
        p1 = self.commit("p1.txt", "p1\n")
        self.write("a.txt", "one\ntwo\n")
        fp = self.worktree_fingerprint()
        self.git("commit", "-q", "-am", "verified change")
        self.advance_base("b1.txt", "b1\n")
        self.rebase()
        self.commit("CHANGELOG.md", "entry\n")
        self.assertEqual(self.stamp("-e", "verifier", "OPEN", f"{p1}+{fp}", "機械結案"),
                         f"Fresh-verification: verifier OPEN @{p1[:12]}+{fp} +1 機械結案")

    def test_fingerprint_not_found_after_rebase_counts_every_pr_commit(self):
        # Same as before #166: the verified state left new.txt untracked, so no commit matches the fingerprint and
        # counting starts at the SHA before "+", which the rebase removed from the branch.
        p1 = self.commit("p1.txt", "p1\n")
        self.write("a.txt", "one\ntwo\n")
        fp = self.worktree_fingerprint()
        self.write("new.txt", "untracked at verification time\n")
        self.git("add", "new.txt")
        self.git("commit", "-q", "-am", "verified change plus new file")
        self.advance_base("b1.txt", "b1\n")
        self.rebase()
        self.commit("CHANGELOG.md", "entry\n")
        self.assertEqual(self.stamp("-e", "verifier", "OPEN", f"{p1}+{fp}"),
                         f"Fresh-verification: verifier OPEN @{p1[:12]}+{fp} +3 未驗收")

    def test_fingerprint_commit_changed_by_conflict_counts(self):
        self.write("a.txt", "one\nmine\n")
        fp = self.worktree_fingerprint()
        self.git("commit", "-q", "-am", "verified change")
        self.advance_base("a.txt", "one\ntheirs\n")
        self.rebase(("a.txt", "one\nmine and theirs\n"))
        self.assertEqual(self.stamp("-e", "verifier", "CONVERGED", f"{self.a}+{fp}"),
                         f"Fresh-verification: verifier CONVERGED @{self.a[:12]}+{fp} +1 未驗收")


class Rejections(GitRepoCase):
    def assert_rejected(self, *args, says: str, base="base"):
        r = self.run_cli(*args, base=base)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(r.stdout, "")
        self.assertIn(says, r.stderr)

    def test_bad_verdict(self):
        self.assert_rejected("-e", "verifier", "PASS", self.a, says="判定")
        self.assert_rejected("-e", "code-review", "OPEN", self.a, says="findings=")

    def test_unknown_role(self):
        self.assert_rejected("-e", "reviewer-bot", "OPEN", self.a, says="角色")

    def test_sha_not_in_repo(self):
        self.assert_rejected("-e", "verifier", "OPEN", "0123456789ab", says="不是這個 repo 裡的 commit")

    def test_ref_named_like_a_longer_sha(self):
        self.git("branch", "a" * 64, self.a)
        self.assert_rejected("-e", "verifier", "OPEN", "a" * 64, says="比這個 repo 的 commit SHA")

    def test_bad_close(self):
        self.commit("b.txt", "b\n")
        self.assert_rejected("-e", "verifier", "OPEN", self.a, "done", says="結案方式")

    def test_bad_state_shape(self):
        self.assert_rejected("-e", "verifier", "OPEN", f"{self.a}+xyz", says="受驗狀態")

    def test_no_followup_with_later_commits(self):
        self.commit("b.txt", "b\n")
        self.assert_rejected("-e", "verifier", "OPEN", self.a, "無後續", says="不能給無後續")

    def test_multiline_reason(self):
        self.assert_rejected("--none", "a\nb", says="換行")

    def test_not_git_state(self):
        self.assert_rejected("-e", "verifier", "OPEN", "非 git", says="沒有 commit 可以算")

    def test_one_bad_entry_prints_nothing(self):
        self.assert_rejected("-e", "verifier", "OPEN", self.a, "-e", "verifier", "NOPE", self.a, says="判定")

    def test_base_required_and_must_exist(self):
        self.assert_rejected("-e", "verifier", "OPEN", self.a, base=None, says="--base")
        self.assert_rejected("-e", "verifier", "OPEN", self.a, base="origin/nope", says="不是這個 repo 裡的 commit")

    def test_blank_reason(self):
        self.assert_rejected("--none", "  ", says="原因")


class Corpus(unittest.TestCase):
    def test_replayed_corpus_lines_read_the_same(self):
        lines = [l.split(" ", 1)[1] for l in CORPUS.read_text().splitlines() if l.strip()]
        self.assertGreaterEqual(len(lines), 10)
        for original in lines:
            with self.subTest(line=original):
                kind, entries = parse(original)
                self.assertEqual(kind, "entries")
                rebuilt = "Fresh-verification: " + "; ".join(
                    fs.format_entry(role, verdict, state, n, None if close == "未驗收" else close)
                    for role, verdict, state, n, close in entries)
                self.assertEqual(parse(rebuilt), parse(original))
                self.assertEqual(query(rebuilt), query(original))
                self.assertEqual(rebuilt, original)


if __name__ == "__main__":
    unittest.main()
