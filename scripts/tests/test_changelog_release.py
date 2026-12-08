"""scripts/changelog-release.py 的測試。執行：python3 -m unittest scripts/tests/test_changelog_release.py"""
import importlib.util
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "changelog-release.py"
spec = importlib.util.spec_from_file_location("changelog_release", SCRIPT)
cr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cr)

INTRO = "# Changelog\n\n讀者：說明一。\n\n說明二 `## 2026-01-01` 不是標題。\n\n"


class TopSectionTest(unittest.TestCase):
    def test_takes_only_the_topmost_section(self):
        text = INTRO + "## 2026-12-08\n\n- 新的一筆\n- 第二筆\n\n## 2026-12-05\n\n- 舊的\n"
        self.assertEqual(cr.top_section(text), ("2026-12-08", "- 新的一筆\n- 第二筆\n"))

    def test_keeps_blank_lines_inside_the_section(self):
        text = INTRO + "## 2026-12-04\n\n- 第一筆\n\n- 第二筆\n\n\n## 2026-12-01\n\n- 舊的\n"
        self.assertEqual(cr.top_section(text), ("2026-12-04", "- 第一筆\n\n- 第二筆\n"))

    def test_single_section_runs_to_end_of_file(self):
        text = INTRO + "## 2026-11-26\n\n- 唯一一筆\n  續行\n"
        self.assertEqual(cr.top_section(text), ("2026-11-26", "- 唯一一筆\n  續行\n"))

    def test_intro_without_date_heading_returns_none(self):
        self.assertIsNone(cr.top_section(INTRO))

    def test_non_date_heading_is_not_a_section_start(self):
        text = INTRO + "## Notes\n\n- 不算\n\n## 2026-12-08\n\n- 算\n"
        self.assertEqual(cr.top_section(text), ("2026-12-08", "- 算\n"))


class MainTest(unittest.TestCase):
    def test_prints_date_and_writes_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            changelog = Path(tmp, "CHANGELOG.md")
            notes = Path(tmp, "notes.md")
            changelog.write_text(INTRO + "## 2026-12-08\n\n- 一筆\n", encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                code = cr.main(["--changelog", str(changelog), "--notes-file", str(notes)])
            self.assertEqual(code, 0)
            self.assertEqual(out.getvalue(), "2026-12-08\n")
            self.assertEqual(notes.read_text(encoding="utf-8"), "- 一筆\n")

    def test_exits_1_without_date_section(self):
        with tempfile.TemporaryDirectory() as tmp:
            changelog = Path(tmp, "CHANGELOG.md")
            changelog.write_text(INTRO, encoding="utf-8")
            code = cr.main(["--changelog", str(changelog), "--notes-file", str(Path(tmp, "n.md"))])
            self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
