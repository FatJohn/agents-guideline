"""scripts/queue-diff.py 的測試。執行：python3 -m unittest scripts/tests/test_queue_diff.py

佇列檔的格式照 worktree-session `references/queue.md`；tracker 回應的形狀照 ClickUp MCP
`clickup_filter_tasks` 帶 `fields: ["custom_id"]` 的實際回應（tasks／count／page／has_more／next_page）。"""
import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "queue-diff.py"
spec = importlib.util.spec_from_file_location("queue_diff", SCRIPT)
qd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qd)

QUEUE = """# 票佇列：shop
涵蓋：~/Projects/acme/shop-workspace、~/Projects/acme/shop-sdk
Tracker：ClickUp，folder_ids 90120001，assignee 是我、未關
比對：2026-12-08

## web
- SHOP-812 | ready | 登入頁改版
- SHOP-820 | blocked | 會員等級 API 串接 | 等 SHOP-815 的 API 上 staging（後端 Lin）
- SHOP-833 | waiting-me | 退款流程文案 | 回 PM 的三個文案選項（票留言 12-09）

## sdk
- SHOP-790 | doing | iOS SDK 0.7.0 發版 | sub-shop-790
- 86abc1 | ready | 補 SDK 接入指南的錯誤碼表 | 先做，SHOP-812 要引用
"""


def task(tid, custom, name="t"):
    return {"id": tid, "custom_id": custom, "name": name, "url": f"https://app.clickup.com/t/{tid}"}


def page(tasks, page_no=0, has_more=False, count=None):
    return {"tasks": tasks, "count": len(tasks) if count is None else count, "page": page_no,
            "has_more": has_more, "next_page": page_no + 1 if has_more else None}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def write(self, name, content):
        p = self.dir / name
        p.write_text(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False), encoding="utf-8")
        return str(p)

    def run_main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = qd.main(list(argv))
        return code, out.getvalue()


class ParseQueue(Base):
    def test_valid_file_parses_every_ticket(self):
        tickets, errors = qd.parse_queue(QUEUE)
        self.assertEqual(errors, [])
        self.assertEqual([t["id"] for t in tickets], ["SHOP-812", "SHOP-820", "SHOP-833", "SHOP-790", "86abc1"])
        self.assertEqual([t["state"] for t in tickets], ["ready", "blocked", "waiting-me", "doing", "ready"])
        self.assertEqual(tickets[1]["reason"], "等 SHOP-815 的 API 上 staging（後端 Lin）")
        self.assertEqual(tickets[0]["reason"], "")

    def test_format_only_run_prints_counts(self):
        code, out = self.run_main("--queue", self.write("q.md", QUEUE))
        self.assertEqual(code, 0)
        self.assertIn("佇列檔：5 張（ready 2、doing 1、blocked 1、waiting-me 1）", out)

    def assert_error(self, text, fragment):
        _, errors = qd.parse_queue(text)
        self.assertTrue(any(fragment in e for e in errors), errors)
        code, out = self.run_main("--queue", self.write("bad.md", text))
        self.assertEqual(code, 2)
        self.assertIn("沒有比對", out)

    def test_unknown_state_is_an_error(self):
        self.assert_error(QUEUE.replace("SHOP-812 | ready", "SHOP-812 | done"), "狀態只能是")

    def test_blocked_without_reason_is_an_error(self):
        self.assert_error(QUEUE.replace(" | 等 SHOP-815 的 API 上 staging（後端 Lin）", ""), "blocked 的票要有第四欄")

    def test_doing_and_waiting_me_without_reason_are_errors(self):
        self.assert_error(QUEUE.replace(" | sub-shop-790", ""), "doing 的票要有第四欄")
        self.assert_error(QUEUE.replace(" | 回 PM 的三個文案選項（票留言 12-09）", ""), "waiting-me 的票要有第四欄")

    def test_duplicate_ticket_is_an_error(self):
        self.assert_error(QUEUE + "- SHOP-812 | ready | 重複的一行\n", "票號 SHOP-812 在第 7 行已經出現過")

    def test_extra_separator_is_an_error(self):
        self.assert_error(QUEUE.replace("登入頁改版", "登入頁 | 改版 | 第二期"), "讀到 5 欄")

    def test_prose_line_in_body_is_an_error(self):
        self.assert_error(QUEUE + "已完成：SHOP-700\n", "底下只能是 `- ` 開頭的票")

    def test_missing_header_key_is_an_error(self):
        self.assert_error(QUEUE.replace("比對：2026-12-08\n", ""), "檔頭缺 比對：")

    def test_unknown_header_line_is_an_error(self):
        self.assert_error(QUEUE.replace("比對：2026-12-08\n", "比對：2026-12-08\n備註：先做 web\n"), "檔頭只能有")

    def test_compared_date_must_be_a_date_or_never(self):
        self.assert_error(QUEUE.replace("比對：2026-12-08", "比對：上週"), "要是 YYYY-MM-DD 或「未比對」")
        _, errors = qd.parse_queue(QUEUE.replace("比對：2026-12-08", "比對：未比對"))
        self.assertEqual(errors, [])

    def test_missing_title_is_an_error(self):
        self.assert_error(QUEUE.replace("# 票佇列：shop\n", "票佇列：shop\n"), "第 1 行")


class Diff(Base):
    def run_diff(self, *pages):
        files = [self.write(f"p{i}.json", p) for i, p in enumerate(pages)]
        return self.run_main("--queue", self.write("q.md", QUEUE), "--tickets", *files)

    def test_same_set_reports_two_empty_lists(self):
        code, out = self.run_diff(page([task("a1", "SHOP-812"), task("a2", "SHOP-820"), task("a3", "SHOP-833"),
                                        task("a4", "SHOP-790"), task("86abc1", None)]))
        self.assertEqual(code, 0)
        self.assertIn("檔裡缺的票（tracker 有、佇列檔沒有）：0", out)
        self.assertIn("檔裡多的票（佇列檔有、tracker 沒有）：0", out)

    def test_missing_and_extra_are_listed_separately(self):
        code, out = self.run_diff(page([task("a1", "SHOP-812"), task("a2", "SHOP-820"), task("a4", "SHOP-790"),
                                        task("86abc1", None), task("a9", "SHOP-901", "新開的票"),
                                        task("86zzz9", None, "沒有 custom id 的新票")]))
        self.assertEqual(code, 0)
        missing, extra = out.split("檔裡多的票")
        self.assertIn("檔裡缺的票（tracker 有、佇列檔沒有）：2", missing)
        self.assertIn("- SHOP-901 | 新開的票", missing)
        self.assertIn("- 86zzz9 | 沒有 custom id 的新票", missing)
        self.assertNotIn("SHOP-812", missing)
        self.assertIn("（佇列檔有、tracker 沒有）：1", extra)
        self.assertIn("- SHOP-833 | waiting-me | 退款流程文案", extra)
        self.assertNotIn("86abc1", extra)

    def test_queue_id_matches_native_id_when_task_has_custom_id(self):
        queue = QUEUE.replace("- SHOP-812 |", "- a1 |")
        files = self.write("p.json", page([task("a1", "SHOP-812"), task("a2", "SHOP-820"), task("a3", "SHOP-833"),
                                           task("a4", "SHOP-790"), task("86abc1", None)]))
        code, out = self.run_main("--queue", self.write("q.md", queue), "--tickets", files)
        self.assertEqual(code, 0)
        self.assertIn("沒有）：0\n檔裡多的票（佇列檔有、tracker 沒有）：0", out)

    def test_pages_are_merged_and_deduplicated(self):
        first = page([task("a1", "SHOP-812"), task("a2", "SHOP-820")], 0, has_more=True)
        second = page([task("a2", "SHOP-820"), task("a3", "SHOP-833"), task("a4", "SHOP-790"), task("86abc1", None)], 1)
        code, out = self.run_diff(first, second)
        self.assertEqual(code, 0)
        self.assertIn("tracker：5 張（2 個檔）", out)
        self.assertIn("沒有）：0\n檔裡多的票（佇列檔有、tracker 沒有）：0", out)

    def test_missing_next_page_blocks_the_diff(self):
        code, out = self.run_diff(page([task("a1", "SHOP-812")], 0, has_more=True))
        self.assertEqual(code, 2)
        self.assertIn("沒有給第 1 頁的回應", out)
        self.assertNotIn("檔裡多的票", out)

    def test_missing_first_page_blocks_the_diff(self):
        code, out = self.run_diff(page([task("a1", "SHOP-812")], 1))
        self.assertEqual(code, 2)
        self.assertIn("沒有給第 0 頁的回應", out)
        self.assertNotIn("檔裡多的票", out)

    def test_missing_middle_page_names_the_page(self):
        code, out = self.run_diff(page([task("a1", "SHOP-812")], 0), page([task("a2", "SHOP-820")], 2))
        self.assertEqual(code, 2)
        self.assertIn("沒有給第 1 頁的回應", out)

    def test_non_integer_page_blocks_the_diff(self):
        bad = page([task("a1", "SHOP-812")])
        bad["page"] = "0"
        code, out = self.run_diff(bad)
        self.assertEqual(code, 2)
        self.assertIn("`page` 要是 0 以上的整數", out)
        self.assertNotIn("檔裡多的票", out)

    def test_count_mismatch_blocks_the_diff(self):
        code, out = self.run_diff(page([task("a1", "SHOP-812")], count=29))
        self.assertEqual(code, 2)
        self.assertIn("`count` 是 29，`tasks` 有 1 張", out)
        self.assertNotIn("檔裡多的票", out)

    def test_bare_array_is_accepted(self):
        code, out = self.run_diff([task("a1", "SHOP-812")])
        self.assertEqual(code, 0)
        self.assertIn("tracker：1 張", out)

    def test_task_without_id_blocks_the_diff(self):
        code, out = self.run_diff(page([{"custom_id": "SHOP-812", "name": "x"}]))
        self.assertEqual(code, 2)
        self.assertIn("沒有字串的 `id`", out)

    def test_unreadable_inputs_exit_2(self):
        code, out = self.run_main("--queue", str(self.dir / "nope.md"))
        self.assertEqual(code, 2)
        self.assertIn("讀不了佇列檔", out)
        code, out = self.run_main("--queue", self.write("q.md", QUEUE), "--tickets", self.write("x.json", "{not json"))
        self.assertEqual(code, 2)
        self.assertIn("讀不了", out)

    def test_format_error_blocks_the_diff(self):
        bad = self.write("bad.md", QUEUE.replace("SHOP-812 | ready", "SHOP-812 | todo"))
        code, out = self.run_main("--queue", bad, "--tickets", self.write("p.json", page([task("a1", "SHOP-812")])))
        self.assertEqual(code, 2)
        self.assertNotIn("檔裡缺的票", out)


if __name__ == "__main__":
    unittest.main()
