"""scripts/frontmatter.py 的測試。執行：python3 -m unittest scripts/tests/test_frontmatter.py"""
import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "frontmatter.py"
spec = importlib.util.spec_from_file_location("frontmatter", SCRIPT)
fm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fm)

KEYS = ("issue", "report_to")


class Parse(unittest.TestCase):
    def bad(self, text, line, part):
        with self.assertRaises(fm.FrontmatterError) as c:
            fm.parse(text, KEYS)
        self.assertTrue(str(c.exception).startswith(f"第 {line} 行："), str(c.exception))
        self.assertIn(part, str(c.exception))

    def test_values_and_line_numbers(self):
        got = fm.parse("---\nissue: 42\nreport_to:  main-ag-1-1（有 (2)、(3) 的送最大的） \n---\n# 內文\nissue: 9\n", KEYS)
        self.assertEqual(got, {"issue": ("42", 2), "report_to": ("main-ag-1-1（有 (2)、(3) 的送最大的）", 3)})

    def test_text_yaml_reads_the_same_is_accepted(self):
        for v in ("https://github.com/a/b/issues/1", "a#b", "-x", "origin/feat-1", "10:30"):
            with self.subTest(v=v):
                self.assertEqual(fm.parse(f"---\nissue: {v}\n---\n", KEYS)["issue"][0], v)

    def test_no_frontmatter(self):
        for text in ("", "# Brief\n\n---\nissue: 1\n---\n", "----\nissue: 1\n"):
            with self.subTest(text=text):
                self.assertIsNone(fm.parse(text, KEYS))

    def test_not_on_the_first_line(self):
        self.bad("\n \n---\nissue: 1\n---\n", 3, "檔案第一行")
        self.bad(" ---\nissue: 1\n---\n", 1, "行首不空格")

    def test_bom_does_not_hide_frontmatter(self):
        self.assertEqual(fm.parse("\ufeff---\nissue: 1\n---\n", KEYS)["issue"][0], "1")

    def test_unclosed(self):
        self.bad("---\nissue: 1\n", 1, "沒有結尾")
        self.bad("---\nissue: 1", 1, "沒有結尾")

    def test_unclosed_with_rule_in_body(self):
        self.bad("---\nissue: 1\n# Brief\n\n---\n", 3, "結尾")

    def test_unknown_duplicate_empty(self):
        self.bad("---\nissue: 1\nmodel: opus\n---\n", 3, "'model'")
        self.bad("---\nissue: 1\nreport_to: x\nissue: 2\n---\n", 4, "第 2 行已經有了")
        self.bad("---\nissue: 1\nreport_to:\n---\n", 3, "是空的")
        self.bad("---\nissue: 1\nreport_to:   \n---\n", 3, "是空的")

    def test_line_that_is_not_key_value(self):
        for line in ("  issue: 1", "- issue: 1", "issue:1", "issue：1", "", "# 註解", "issue", "'issue': 1"):
            with self.subTest(line=line):
                self.bad(f"---\n{line}\n---\n", 2, "key: value")

    def test_unsupported_value(self):
        for v in ("[1, 2]", "{a: 1}", '"1"', "'1'", "|", ">-", "- 1", "-", "&a 1", "*a", "!x 1", "# 空", "1 # 註解", "a: b", "a:",
                  "`x`", "@x", "%x", "~", ",x", "? x", "?", "1\u3000", "1\u00a0", "a\tb", "a\x01b"):
            with self.subTest(v=v):
                self.bad(f"---\nissue: {v}\n---\n", 2, "不支援的寫法")


if __name__ == "__main__":
    unittest.main()
