#!/usr/bin/env python3
"""Print the PR acceptance stamp line (create-pr SKILL.md 2.6「驗收戳記」).

Every judgement here follows that section; the output format is read by the query in the same section, so
it must not drift from it. Pure standard library; needs git on PATH.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys

PREFIX = "Fresh-verification: "
VERDICT_ROLES = ("verifier", "sol_verifier")
FINDINGS_ROLES = ("code-review", "reviewer")
STATUSES = ("CONVERGED", "OPEN", "PROSE-ONLY", "INCONCLUSIVE")
CLOSES = ("機械結案", "delta", "未驗收", "無後續")
# Same flags as the verifier contracts' 受驗狀態 command: without fixed prefixes, diff.mnemonicPrefix prints c/ w/ for a
# worktree diff and a/ b/ for a commit diff, so the two never hash alike.
DIFF_FLAGS = "--binary --no-ext-diff --no-textconv --src-prefix=a/ --dst-prefix=b/"
STATE_RE = re.compile(r"^(?P<sha>[0-9a-f]{7,40}|[0-9a-f]{64})(?:\+(?P<fp>[0-9a-f]{12}))?$")
FINDINGS_RE = re.compile(r"^findings=\d+$")


class StampError(Exception):
    pass


def git(repo: str, *args: str, input_bytes: bytes | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", repo, *args], input=input_bytes, capture_output=True)


def resolve_commit(repo: str, rev: str) -> str:
    r = git(repo, "rev-parse", "--verify", f"{rev}^{{commit}}")
    if r.returncode != 0:
        raise StampError(f"{rev} 不是這個 repo 裡的 commit（{repo}）：{r.stderr.decode().strip()}")
    return r.stdout.decode().strip()


def fingerprint(repo: str, base: str, commit: str) -> str:
    diff = git(repo, "diff", base, commit, *DIFF_FLAGS.split())
    if diff.returncode != 0:
        raise StampError(f"git diff {base} {commit} 失敗：{diff.stderr.decode().strip()}")
    h = git(repo, "hash-object", "--stdin", input_bytes=diff.stdout)
    if h.returncode != 0:
        raise StampError(f"git hash-object 失敗：{h.stderr.decode().strip()}")
    return h.stdout.decode().strip()[:12]


def rev_list(repo: str, *args: str) -> list[str]:
    r = git(repo, "rev-list", *args)
    if r.returncode != 0:
        raise StampError(f"git rev-list {' '.join(args)} 失敗：{r.stderr.decode().strip()}")
    return r.stdout.decode().split()


def is_ancestor(repo: str, a: str, b: str) -> bool:
    r = git(repo, "merge-base", "--is-ancestor", a, b)
    if r.returncode not in (0, 1):
        raise StampError(f"git merge-base --is-ancestor {a} {b} 失敗：{r.stderr.decode().strip()}")
    return r.returncode == 0


def patch_ids(repo: str, commits: list[str]) -> dict[str, str]:
    """Verbatim patch-id per commit (whitespace, binary content and mode count); empty and merge commits get none."""
    diff = git(repo, "diff-tree", "--stdin", "-p", "--binary", "--no-ext-diff", "--no-textconv",
               input_bytes="".join(c + "\n" for c in commits).encode())
    if diff.returncode != 0:
        raise StampError(f"git diff-tree 失敗：{diff.stderr.decode().strip()}")
    r = git(repo, "patch-id", "--verbatim", input_bytes=diff.stdout)
    if r.returncode != 0:
        raise StampError(f"git patch-id 失敗：{r.stderr.decode().strip()}")
    return {commit: pid for pid, commit in (line.split() for line in r.stdout.decode().splitlines())}


def anchor(repo: str, base: str, head: str, upstream: str) -> str | None:
    """The commit in head's history that holds the same PR content as base, or None when that can't be shown.

    A rebase rewrites every PR commit, so base itself may be gone from head: the PR commits up to base must then
    pair one by one, in order, with head's first PR commits, each pair with the same patch-id and the new commit
    being exactly the old one applied cleanly onto its new parent. Checking only base's own commit would miss an
    earlier commit whose content a conflict resolution changed; patch-id alone ignores where a hunk landed."""
    old = rev_list(repo, "--reverse", "--topo-order", f"{upstream}..{base}")
    if not old:
        r = git(repo, "merge-base", head, upstream)
        if r.returncode == 1 and not r.stdout.strip():
            return None
        if r.returncode != 0:
            raise StampError(f"git merge-base {head} {upstream} 失敗：{r.stderr.decode().strip()}")
        return r.stdout.decode().strip()
    if is_ancestor(repo, base, head):
        return base
    new = rev_list(repo, "--reverse", "--topo-order", f"{upstream}..{head}")[:len(old)]
    if len(new) < len(old) or len(rev_list(repo, f"{upstream}..{new[-1]}")) != len(old):
        return None
    ids = patch_ids(repo, old + new)
    if not all(o in ids and ids.get(o) == ids.get(n) for o, n in zip(old, new)):
        return None
    if not all(clean_replay(repo, o, n) for o, n in zip(old, new)):
        return None
    return new[-1]


def clean_replay(repo: str, old: str, new: str) -> bool:
    """Whether new's tree is what merging old's change onto new's parent gives with no conflict."""
    r = git(repo, "merge-tree", "--write-tree", f"--merge-base={old}^", f"{new}^", old)
    if r.returncode == 1:
        return False
    if r.returncode != 0:
        raise StampError(f"git merge-tree {old} {new} 失敗：{r.stderr.decode().strip()}")
    return r.stdout.decode().split("\n", 1)[0].strip() == resolve_tree(repo, new)


def resolve_tree(repo: str, commit: str) -> str:
    r = git(repo, "rev-parse", f"{commit}^{{tree}}")
    if r.returncode != 0:
        raise StampError(f"git rev-parse {commit}^{{tree}} 失敗：{r.stderr.decode().strip()}")
    return r.stdout.decode().strip()


def start_point(repo: str, base: str, fp: str | None, head: str, upstream: str) -> str:
    """The commit counting starts after: base's counterpart in head (see anchor), then with a fingerprint the first
    later commit whose diff from that counterpart equals it; base itself when either step finds nothing."""
    start = anchor(repo, base, head, upstream)
    if start is None:
        return base
    if fp is None:
        return start
    for commit in rev_list(repo, "--reverse", f"{start}..{head}"):
        if fingerprint(repo, start, commit) == fp:
            return commit
    return base


def count_after(repo: str, start: str, head: str, upstream: str) -> int:
    """Commits after start that are not on the PR's base branch, so a rebase onto a newer base adds nothing."""
    r = git(repo, "rev-list", "--count", f"{start}..{head}", "--not", upstream)
    if r.returncode != 0:
        raise StampError(f"git rev-list --count {start}..{head} 失敗：{r.stderr.decode().strip()}")
    return int(r.stdout.decode().strip())


def check_verdict(role: str, verdict: str) -> None:
    if role in VERDICT_ROLES:
        if verdict not in STATUSES:
            raise StampError(f"{role} 的判定要是 {'／'.join(STATUSES)} 之一，收到 {verdict!r}")
    elif role in FINDINGS_ROLES:
        if not FINDINGS_RE.match(verdict):
            raise StampError(f"{role} 的判定要寫 findings=<件數>，收到 {verdict!r}")
    else:
        raise StampError(f"角色要是 {'／'.join(VERDICT_ROLES + FINDINGS_ROLES)} 之一，收到 {role!r}")


def format_entry(role: str, verdict: str, state: str, n: int, close: str | None) -> str:
    if n == 0:
        close = "無後續"
    elif close is None:
        close = "未驗收"
    return f"{role} {verdict} @{state} +{n} {close}"


def build_entry(repo: str, head: str, upstream: str, fields: list[str]) -> str:
    if len(fields) not in (3, 4):
        raise StampError(f"--entry 要 3 或 4 個值（角色 判定 受驗狀態 [結案方式]），收到 {len(fields)} 個：{fields}")
    role, verdict, state = fields[:3]
    close = fields[3] if len(fields) == 4 else None
    check_verdict(role, verdict)
    if close is not None and close not in CLOSES:
        raise StampError(f"結案方式要是 {'／'.join(CLOSES)} 之一或不給，收到 {close!r}")
    if state == "非 git":
        raise StampError("受驗狀態是「非 git」，沒有 commit 可以算 +<n>")
    m = STATE_RE.match(state)
    if not m:
        raise StampError(f"受驗狀態要是 SHA（小寫 hex，完整或至少 7 碼的縮寫）或 SHA+指紋（12 碼小寫），收到 {state!r}")
    base = resolve_commit(repo, m["sha"])
    if len(m["sha"]) > len(base):  # longer than this repo's hashes: git resolved a ref with that name, not a SHA
        raise StampError(f"受驗狀態的 SHA 有 {len(m['sha'])} 碼，比這個 repo 的 commit SHA（{len(base)} 碼）長：{state!r}")
    n = count_after(repo, start_point(repo, base, m["fp"], head, upstream), head, upstream)
    if n > 0 and close == "無後續":
        raise StampError(f"{state} 之後有 {n} 個 commit，結案方式不能給無後續")
    shown = base[:12] + (f"+{m['fp']}" if m["fp"] else "")
    return format_entry(role, verdict, shown, n, close)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="印出 PR 描述的 Fresh-verification 驗收戳記一行。")
    p.add_argument("-C", dest="repo", default=".", help="git repo 路徑，預設目前目錄")
    p.add_argument("--head", default="HEAD", help="PR 的 head，預設 HEAD")
    p.add_argument("--base", help="PR 的 base branch，例如 origin/main；已在它上面的 commit 不計入 +<n>（給 -e 時必填）")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("-e", "--entry", action="append", nargs="+", metavar="FIELD",
                   help="一筆 fresh 驗收：角色 判定 受驗狀態 [結案方式]，依派出順序重複給")
    g.add_argument("--none", metavar="原因", help="沒有 fresh 驗收的原因")
    a = p.parse_args(argv)
    try:
        if a.none is not None:
            if not a.none.strip():
                raise StampError("--none 的原因不可空白")
            if "\n" in a.none or "\r" in a.none:
                raise StampError("--none 的原因要在同一行，不能含換行")
            print(f"{PREFIX}無 fresh 驗收 — {a.none.strip()}")
            return 0
        if a.base is None:
            raise StampError("給 -e 時要加 --base <PR 的 base branch>，例如 --base origin/main")
        head = resolve_commit(a.repo, a.head)
        upstream = resolve_commit(a.repo, a.base)
        entries = [build_entry(a.repo, head, upstream, f) for f in a.entry]
    except StampError as e:
        print(f"fresh_stamp: {e}", file=sys.stderr)
        return 2
    print(PREFIX + "; ".join(entries))
    return 0


if __name__ == "__main__":
    sys.exit(main())
