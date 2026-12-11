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
STATE_RE = re.compile(r"^(?P<sha>[0-9a-f]{7,40})(?:\+(?P<fp>[0-9a-f]{12}))?$")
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
    diff = git(repo, "diff", base, commit, "--binary", "--no-ext-diff", "--no-textconv")
    if diff.returncode != 0:
        raise StampError(f"git diff {base} {commit} 失敗：{diff.stderr.decode().strip()}")
    h = git(repo, "hash-object", "--stdin", input_bytes=diff.stdout)
    if h.returncode != 0:
        raise StampError(f"git hash-object 失敗：{h.stderr.decode().strip()}")
    return h.stdout.decode().strip()[:12]


def start_point(repo: str, base: str, fp: str | None, head: str) -> str:
    """The commit counting starts after: the first commit whose diff from base equals the fingerprint, else base."""
    if fp is None:
        return base
    r = git(repo, "rev-list", "--reverse", f"{base}..{head}")
    if r.returncode != 0:
        raise StampError(f"git rev-list {base}..{head} 失敗：{r.stderr.decode().strip()}")
    revs = r.stdout.decode().split()
    for commit in revs:
        if fingerprint(repo, base, commit) == fp:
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
        raise StampError(f"受驗狀態要是 SHA（7–40 碼小寫）或 SHA+指紋（12 碼小寫），收到 {state!r}")
    base = resolve_commit(repo, m["sha"])
    n = count_after(repo, start_point(repo, base, m["fp"], head), head, upstream)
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
