"""Keep resident files and shared skill bodies under the ceilings in tests/size-ceilings.json.

That JSON is the only place the numbers live. A file marked known_over may stay at
its recorded size until the linked issue shrinks it, but may not grow past it.
"""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
CEILINGS = "tests/size-ceilings.json"
FIXED = [
    "global/claude/CLAUDE.md",
    "global/claude/route-card.md",
    "global/codex/AGENTS.md",
    "global/shared/rules/judgment.md",
]
GLOBS = ["global/shared/hosts/*.md", "global/shared/skills/*/SKILL.md"]


def managed_files(root: Path) -> list[str]:
    found = [p.relative_to(root).as_posix() for pattern in GLOBS for p in root.glob(pattern)]
    return FIXED + sorted(found)


def measure(path: Path, unit: str) -> int:
    # A Windows checkout with autocrlf must measure the same as the committed file.
    data = path.read_bytes().replace(b"\r\n", b"\n")
    if unit == "bytes":
        return len(data)
    if unit == "entries":
        return len(re.findall(rb"^## ", data, re.M))
    raise ValueError(f"unknown unit {unit!r}")


def problem(root: Path, name: str, ceilings: dict) -> str | None:
    """Why this file fails, or None."""
    entry = ceilings.get(name)
    if entry is None:
        return f"{name} 沒有登記上限：在 {CEILINGS} 加一筆，max 填目前大小，reason 寫一行理由。"
    if not (root / name).is_file():
        return f"{CEILINGS} 登記了 {name}，但檔案不存在：搬移或刪除時同一次修改更新這一筆。"
    if not entry["reason"].strip():
        return f"{CEILINGS} 的 {name} 沒有寫 reason。"
    size, limit, unit = measure(root / name, entry["unit"]), entry["max"], entry["unit"]
    over = entry.get("known_over")
    if over and size <= limit:
        return f"{name} 已降回上限內：刪掉 {CEILINGS} 裡這一筆的 known_over。"
    if size <= (over["size"] if over else limit):
        return None
    note = f"（已知超標，凍結在 {over['size']}，由 {over['issue']} 處理）" if over else ""
    return (
        f"{name} 是 {size} {unit}，超過上限 {limit}{note}。兩條路選一條："
        f"(1) 先做日落審查，把檔案降回上限內；"
        f"(2) 在 {CEILINGS} 調高這個檔的 max，同一筆的 reason 寫一行理由。"
        f"目前的 reason：{entry['reason']}"
    )


class SizeCeilingTests(unittest.TestCase):
    def test_every_managed_file_is_within_its_ceiling(self) -> None:
        ceilings = json.loads((REPO_ROOT / CEILINGS).read_text(encoding="utf-8"))
        for name in sorted(set(managed_files(REPO_ROOT)) | set(ceilings)):
            with self.subTest(file=name):
                message = problem(REPO_ROOT, name, ceilings)
                if message:
                    self.fail(message)


class CheckerTests(unittest.TestCase):
    NAME = "global/shared/skills/demo/SKILL.md"

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / self.NAME
        self.path.parent.mkdir(parents=True)

    def check(self, content: bytes, **entry) -> str | None:
        self.path.write_bytes(content)
        return problem(self.root, self.NAME, {self.NAME: {"max": 10, "unit": "bytes", "reason": "r", **entry}})

    def test_over_the_ceiling_names_both_ways_out(self) -> None:
        self.assertIsNone(self.check(b"x" * 10))
        message = self.check(b"x" * 11)
        self.assertIn("日落審查", message)
        self.assertIn("調高", message)

    def test_unregistered_skill_is_found_and_fails(self) -> None:
        self.path.write_bytes(b"x")
        self.assertIn(self.NAME, managed_files(self.root))
        self.assertIn("沒有登記上限", problem(self.root, self.NAME, {}))

    def test_known_over_is_frozen_and_removed_once_back_under(self) -> None:
        over = {"size": 12, "issue": "#1"}
        self.assertIsNone(self.check(b"x" * 12, known_over=over))
        self.assertIn("日落審查", self.check(b"x" * 13, known_over=over))
        self.assertIn("刪掉", self.check(b"x" * 10, known_over=over))

    def test_entries_count_headings_and_crlf_is_ignored(self) -> None:
        self.assertIsNone(self.check(b"## 1. a\n\nbody\n## 2. b\n", unit="entries", max=2))
        self.assertIsNotNone(self.check(b"## 1. a\n## 2. b\n## 3. c\n", unit="entries", max=2))
        self.assertIsNone(self.check(b"aaaa\r\nbbbb\r\n"))

    def test_reason_and_file_are_required(self) -> None:
        self.assertIn("reason", self.check(b"x", reason=" "))
        self.path.unlink()
        self.assertIn("不存在", problem(self.root, self.NAME, {self.NAME: {"max": 1, "unit": "bytes", "reason": "r"}}))


if __name__ == "__main__":
    unittest.main()
