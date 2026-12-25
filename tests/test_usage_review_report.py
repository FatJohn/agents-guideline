"""Tests for .claude/skills/usage-review/scripts/report.py (normalised JSON -> cost / behaviour tables).

The fixture is a hand-written data dict in the schema_version 1 shape (see
.claude/skills/usage-review/references/schema.md). Everything in it is invented: fictional slugs, ids,
dates (2031) and models; every cost_raw is a hand-computed literal, checked against the pricing
formula once in test_fixture_costs_match_pricing_formula so a typo cannot hide behind the report.

Request timeline of the fixture (all 2031-01-02 UTC unless noted):
  alpha session   main (opus 5.5)  m1 00:00:00  m2 00:01:00  m3 02:00:00  m4 02:30:00  m5 20:00:00
                  worker ag1 (sonnet 5.5) s1 00:10:00  s2 00:20:00  s3 00:20:30
                  verifiers ag2 00:12:00 / ag3 00:50:00 / ag4 01:00:00 / ag5 00:55:00 (one request each)
  beta session    main  b1 00:02:00 (unknown model, unpriced)  b2 00:03:00 (sonnet 5.5)
"""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / ".claude" / "skills" / "usage-review" / "scripts"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


sys.path.insert(0, str(SCRIPTS))
usagelib = _load("usagelib", SCRIPTS / "usagelib.py")
report = _load("usage_review_report", SCRIPTS / "report.py")

SLUG_A, SLUG_B = "-home-user-proj-alpha", "-home-user-proj-beta"
SID_A, SID_B = "sess-aaaaaaaa-0001", "sess-bbbbbbbb-0002"
OPUS, SONNET = "claude-opus-5-5", "claude-sonnet-5-5"

# hand-computed from pricing.json (opus 4/20/0.2, sonnet 2/10/0.1 per M; cache write 1.25x / 2x input)
TOTAL_RAW = 0.93032      # sum of every cost_raw literal in the fixture
TOTAL_EST = 1.05272      # TOTAL_RAW + 9 opus requests x 680 extra output tokens x $20/M


def ts(hms: str, day: str = "02") -> str:
    return f"2031-01-{day}T{hms}.000Z"


_serial = [0]


def req(t, sid, agent, role, model, cost, inp=0, cw1h=0, cw5m=0, cr=0, out=0, cw=None, known=True, vis=0):
    _serial[0] += 1
    return {"t": ts(t) if len(t) == 8 else t, "sid": sid, "agent": agent, "role": role, "model": model,
            "mid": f"msg_{_serial[0]}", "rid": f"req_{_serial[0]}", "inp": inp,
            "cw": cw1h + cw5m if cw is None else cw, "cw1h": cw1h, "cw5m": cw5m, "cw_ttl_known": known,
            "cr": cr, "out_raw": out, "out_est": None, "vis": vis, "cost_raw": cost, "cost_est": None,
            "tools": [], "tool_result_chars": 0}


def call(t, stype, agent_id=None, result=None, note=None, background=None):
    """result/note are (time, ...) tuples: result=(t, is_error, chars), note=(t, status, tokens)."""
    res = None if result is None else {"t": ts(result[0]), "is_error": result[1], "chars": result[2], "head": ""}
    nt = None if note is None else {"t": ts(note[0]), "status": note[1], "subagent_tokens": note[2],
                                    "tool_uses": 4, "duration_ms": 1000}
    return {"t": ts(t), "subagent_type": stype, "model": None, "effort": None, "isolation": None,
            "background": background, "description": "d", "prompt_chars": 100, "prompt_head": "",
            "agent_id": agent_id, "resolved_model": None, "result": res, "notification": nt,
            "notification_count": 1 if nt else 0, "first_notification_t": nt["t"] if nt else None}


def agent(aid, atype, first, last, requests, tool_use_id, final_chars, final_head, handback=True, tools=None, card_line=""):
    return {"id": aid, "sid": SID_A, "slug": SLUG_A, "type": atype, "meta_type": atype, "retyped": False,
            "model_meta": None, "description": "d", "tool_use_id": tool_use_id, "first": ts(first), "last": ts(last),
            "requests": requests, "prompt_chars": 100, "final_chars": final_chars, "final_head": final_head,
            "handback": handback, "tools": tools or {}, "tool_errors": 0, "card_line": card_line}


SHA = "0123456789abcdef0123456789abcdef01234567"
SHA256 = "0123456789abcdef" * 4


def card(status, rnd=1, state=SHA):
    return f"狀態={status}; 受驗狀態={state}; 輪次={rnd}"


def make_data():
    reqs = [
        # alpha main: m3 follows a 1h59m gap with 90% cache write (expired rewrite); m5 follows a long gap but only reads
        req("00:00:00", SID_A, None, "main", OPUS, 0.0372, inp=1000, cw1h=1000, cw5m=1000, cr=1000, out=1000),
        req("00:01:00", SID_A, None, "main", OPUS, 0.0104, cr=2000, out=500),
        req("02:00:00", SID_A, None, "main", OPUS, 0.742, cw1h=90000, cr=10000, out=1000),
        req("02:30:00", SID_A, None, "main", OPUS, 0.022, cr=100000, out=100),
        req("20:00:00", SID_A, None, "main", OPUS, 0.1, cr=500000),
        # alpha worker ag1: s2 follows a 10 minute gap with a mostly-write request; s3 has no 1h/5m breakdown
        req("00:10:00", SID_A, "ag1", "worker", SONNET, 0.00195, inp=100, cw5m=500, out=50),
        req("00:20:00", SID_A, "ag1", "worker", SONNET, 0.00201, cw5m=800, cr=100),
        req("00:20:30", SID_A, "ag1", "worker", SONNET, 0.00136, cw=300, cw1h=300, known=False, cr=600, out=10),
        # alpha verifiers
        req("00:12:00", SID_A, "ag2", "verifier", OPUS, 0.0026, inp=100, cr=1000, out=100),
        req("00:50:00", SID_A, "ag3", "verifier", OPUS, 0.0026, inp=100, cr=1000, out=100),
        req("01:00:00", SID_A, "ag4", "verifier", OPUS, 0.0026, inp=100, cr=1000, out=100),
        req("00:55:00", SID_A, "ag5", "verifier", OPUS, 0.0026, inp=100, cr=1000, out=100),
        # beta: one request whose model matches no pricing entry, one sonnet request
        req("00:02:00", SID_B, None, "main", "claude-unknown-9", None, inp=10, out=10),
        req("00:03:00", SID_B, None, "main", SONNET, 0.003, inp=1000, out=100),
    ]
    reqs.sort(key=lambda r: r["t"])
    calls = {
        "tu1": call("00:05:00", "worker", "ag1", result=("00:05:01", False, 1100), note=("00:30:00", "completed", 5000), background="true"),
        "tu2": call("00:10:00", "verifier", "ag2", result=("00:10:01", False, 1100), note=("00:40:00", "completed", 7000)),
        "tu3": call("00:35:00", "Explore", "ag6", result=("00:35:01", False, 1100), note=("00:36:00", "killed", None)),
        "tu4": call("05:00:00", "verifier", None, result=("05:01:00", True, 200)),
        "tu5": call("06:00:00", "worker"),
        "tu6": call("05:01:00", "worker", None, result=("05:02:00", False, 300), background=False),
        "tu7": call("08:00:00", "Plan", None, result=("08:01:00", False, 400)),
        "tu8": call("07:00:00", "verifier", None, result=("07:01:00", False, 500)),
    }
    session_a = {
        "sid": SID_A, "slug": SLUG_A, "cwd": "/work/alpha", "version": "9.9.9", "title": "alpha work",
        "entrypoint": "cli", "worktree": None, "first": ts("00:00:00"), "last": ts("20:00:00"), "prs": [],
        "humans": [{"t": ts("00:00:00"), "chars": 10, "kind": "human"}, {"t": ts("00:00:01"), "chars": 5, "kind": "meta"},
                   {"t": ts("00:00:02"), "chars": 5, "kind": "ask_answer"}, {"t": ts("00:00:03"), "chars": 5, "kind": "notification"}],
        "agent_calls": calls,
        "edits": [{"t": ts(x), "tool": "Edit", "path": "/work/alpha/a.py"}
                  for x in ("00:20:00", "01:00:00", "04:59:00", "05:00:30", "05:30:00", "08:30:00")],
        "bash_writes_heuristic": [{"t": ts(x), "head": "echo a > b.md"} for x in ("00:01:00", "02:00:00", "05:00:40")],
        "sends": [], "compact_boundaries": [ts("03:00:00")],
    }
    session_b = {
        "sid": SID_B, "slug": SLUG_B, "cwd": "/work/beta", "version": "9.9.9", "title": None, "entrypoint": "cli",
        "worktree": None, "first": ts("00:02:00"), "last": ts("00:03:00"), "prs": [], "humans": [],
        "agent_calls": {}, "edits": [], "bash_writes_heuristic": [], "sends": [], "compact_boundaries": [],
    }
    agents = {
        "ag1": agent("ag1", "worker", "00:10:00", "00:20:30", 3, "tu1", 1200, "Done.", tools={"Read": 4, "SubagentHandback": 1}),
        "ag2": agent("ag2", "verifier", "00:12:00", "00:12:00", 1, "tu2", 400, "CONVERGED：停止驗收\n" + card("CONVERGED"),
                     card_line=card("CONVERGED")),
        # the first line quotes the previous round's OPEN; the field line says PROSE-ONLY
        "ag3": agent("ag3", "verifier", "00:50:00", "00:50:00", 1, "tuX3", 600, "上一輪 OPEN 的兩項已修，PROSE-ONLY：修完 read-back\n"
                     + card("PROSE-ONLY", 2, SHA + "+abcdef012345"), card_line=card("PROSE-ONLY", 2, SHA + "+abcdef012345")),
        "ag4": agent("ag4", "verifier", "01:00:00", "01:00:00", 1, "tuX4", 800, "OPEN：old-format card without a field line",
                     handback=False, card_line="1. PASS"),
        # the field line sits past the 400-char final_head: only card_line carries it
        "ag5": agent("ag5", "verifier", "00:55:00", "00:55:00", 1, "tuX5", 500, "判定說明" + "。" * 400, card_line=card("OPEN")),
    }
    return {
        "schema_version": 1, "generated_at": "2031-01-05T00:00:00.000Z", "generator": "usage-review/extract.py",
        "args": {"pricing": str(usagelib.DEFAULT_PRICING_PATH), "output_correction": False},
        "sessions": {SID_A: session_a, SID_B: session_b}, "agents": agents, "reqs": reqs,
        "unpriced": {"claude-unknown-9": 1},
    }


def tables(rep, window=0):
    return {t["id"]: t for t in rep["windows"][window]["tables"]}


def rows(rep, tid, window=0):
    t = tables(rep, window)[tid]
    return [dict(zip(t["columns"], r)) for r in t["rows"]]


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = make_data()

    def rep(self, command, **kw):
        kw.setdefault("tz", "+08:00")
        return report.make_report(copy.deepcopy(self.data), command, **kw)

    # -- fixture sanity ---------------------------------------------------------

    def test_current_models_have_their_own_price_entry(self):
        # without an own entry claude-opus-5-6 falls back to the pricier claude-opus-5
        pricing = usagelib.load_pricing(None)
        for model, want in (("claude-opus-5-6", (4, 20, 0.20)), ("claude-sonnet-5-6", (2, 10, 0.10))):
            e = usagelib.price_for(model, pricing)
            self.assertEqual((e["match"], e["input"], e["output"], e["cache_read"]), (model, *want))

    def test_fixture_costs_match_pricing_formula(self):
        pricing = usagelib.load_pricing(None)
        for r in self.data["reqs"]:
            if r["cost_raw"] is None:
                self.assertIsNone(usagelib.price_for(r["model"], pricing))
            else:
                self.assertAlmostEqual(usagelib.cost(r, pricing), r["cost_raw"], places=9, msg=r["mid"])
        self.assertAlmostEqual(sum(r["cost_raw"] for r in self.data["reqs"] if r["cost_raw"] is not None), TOTAL_RAW, places=9)

    # -- cost -------------------------------------------------------------------

    def test_cost_total_and_breakdowns(self):
        rep = self.rep("cost")
        s = rows(rep, "summary")[0]
        self.assertEqual((s["reqs"], s["priced_reqs"], s["unpriced_reqs"]), (14, 13, 1))
        self.assertAlmostEqual(s["cost_usd"], TOTAL_RAW, places=9)
        by_model = {r["model"]: r for r in rows(rep, "by_model")}
        self.assertAlmostEqual(by_model[OPUS]["cost_usd"], 0.9116 + 4 * 0.0026, places=9)
        self.assertAlmostEqual(by_model[SONNET]["cost_usd"], 0.00532 + 0.003, places=9)
        by_role = {(r["role"], r["family"]): r["cost_usd"] for r in rows(rep, "by_role_family")}
        self.assertAlmostEqual(by_role[("worker", "sonnet")], 0.00532, places=9)
        self.assertAlmostEqual(by_role[("verifier", "opus")], 4 * 0.0026, places=9)
        by_slug = {r["slug"]: r for r in rows(rep, "by_slug")}
        self.assertAlmostEqual(by_slug[SLUG_B]["cost_usd"], 0.003, places=9)
        self.assertEqual(by_slug[SLUG_B]["sessions"], 1)

    def test_top_folds_the_remaining_slugs_into_one_row(self):
        slugs = rows(self.rep("cost", top=1), "by_slug")
        self.assertEqual([r["slug"] for r in slugs], [SLUG_A, "(其餘 1 個)"])
        rest = slugs[1]
        self.assertEqual((rest["sessions"], rest["reqs"]), (1, 1))   # the unpriced request is not in the by-slug tables
        self.assertAlmostEqual(rest["cost_usd"], 0.003, places=9)
        self.assertAlmostEqual(slugs[0]["cost_share"] + rest["cost_share"], 1.0, places=9)
        self.assertEqual(len(rows(self.rep("cost", top=2), "by_slug")), 2)   # nothing to fold

    def test_unknown_model_is_listed_unpriced_and_never_counted_as_zero(self):
        rep = self.rep("cost")
        self.assertEqual(rows(rep, "unpriced"), [{"model": "claude-unknown-9", "reqs": 1}])
        s = rows(rep, "summary")[0]
        self.assertEqual(s["priced_reqs"], 13)
        self.assertNotIn("claude-unknown-9", [r["model"] for r in rows(rep, "by_model")])

    def test_cost_components_use_the_pricing_table(self):
        rep = self.rep("cost", windows=["first=2031-01-02T00:00:00Z..2031-01-02T00:00:30Z"])
        comp = {r["component"]: r for r in rows(rep, "components")}
        self.assertEqual(comp["cache_read"]["tokens"], 1000)
        self.assertAlmostEqual(comp["cache_read"]["cost_usd"], 0.0002, places=9)
        self.assertAlmostEqual(comp["cache_write_1h"]["cost_usd"], 0.008, places=9)   # 1000 x 4 x 2.0
        self.assertAlmostEqual(comp["cache_write_5m"]["cost_usd"], 0.005, places=9)   # 1000 x 4 x 1.25
        self.assertAlmostEqual(comp["input"]["cost_usd"], 0.004, places=9)
        self.assertAlmostEqual(comp["output"]["cost_usd"], 0.02, places=9)
        self.assertAlmostEqual(sum(r["cost_share"] for r in comp.values()), 1.0, places=9)
        self.assertAlmostEqual(rows(rep, "summary")[0]["cost_usd"], 0.0372, places=9)

    def test_by_day_uses_the_display_timezone(self):
        local = {r["day"]: r for r in rows(self.rep("cost", tz="+08:00"), "by_day")}
        self.assertEqual(sorted(local), ["2031-01-02", "2031-01-03"])   # m5 at 20:00Z is 04:00 the next day in +08:00
        self.assertAlmostEqual(local["2031-01-03"]["cost_usd"], 0.1, places=9)
        self.assertAlmostEqual(local["2031-01-03"]["main_usd"], 0.1, places=9)
        self.assertAlmostEqual(local["2031-01-02"]["main_usd"], 0.0372 + 0.0104 + 0.742 + 0.022 + 0.003, places=9)
        self.assertAlmostEqual(local["2031-01-02"]["subagent_usd"], 0.00532 + 4 * 0.0026, places=9)
        utc = rows(self.rep("cost", tz="UTC"), "by_day")
        self.assertEqual([r["day"] for r in utc], ["2031-01-02"])

    def test_corrected_flag_prices_estimated_output_next_to_raw(self):
        rep = self.rep("cost", corrected=True)
        s = rows(rep, "summary")[0]
        self.assertAlmostEqual(s["cost_usd"], TOTAL_EST, places=9)
        self.assertAlmostEqual(s["cost_raw_usd"], TOTAL_RAW, places=9)
        out = {r["component"]: r for r in rows(rep, "components")}["output"]
        self.assertEqual(out["tokens"], 3160 + 9 * 680)   # raw output of the 13 priced requests + 680 on each of 9 opus requests

    def test_without_the_flag_there_is_no_estimate_column(self):
        self.assertNotIn("cost_raw_usd", tables(self.rep("cost"))["summary"]["columns"])

    # -- filters and windows ----------------------------------------------------

    def test_project_and_exclude_session_filters(self):
        only_b = rows(self.rep("cost", projects=["beta"]), "summary")[0]
        self.assertEqual(only_b["reqs"], 2)
        self.assertAlmostEqual(only_b["cost_usd"], 0.003, places=9)
        no_a = rows(self.rep("cost", exclude=["sess-aaaa"]), "summary")[0]
        self.assertEqual(no_a["reqs"], 2)
        self.assertAlmostEqual(no_a["cost_usd"], 0.003, places=9)

    def test_windows_split_the_totals_and_end_is_exclusive(self):
        rep = self.rep("cost", windows=["a=..2031-01-02T02:00:00Z", "b=2031-01-02T02:00:00Z.."])
        self.assertEqual([w["name"] for w in rep["windows"]], ["a", "b"])
        a, b = rows(rep, "summary", 0)[0], rows(rep, "summary", 1)[0]
        self.assertEqual((a["reqs"], b["reqs"]), (11, 3))   # m3 sits exactly on the boundary and belongs to b only
        self.assertAlmostEqual(a["cost_usd"] + b["cost_usd"], TOTAL_RAW, places=9)
        self.assertAlmostEqual(b["cost_usd"], 0.742 + 0.022 + 0.1, places=9)

    def test_window_bounds_are_read_in_the_given_timezone(self):
        tz = usagelib.parse_tz("+08:00")
        win = report.parse_windows(["x=2031-01-02T08:00..2031-01-02T09:00+00:00"], tz)[0]
        self.assertEqual(win.lo, "2031-01-02T00:00:00.000Z")   # naive bound read as +08:00
        self.assertEqual(win.hi, "2031-01-02T09:00:00.000Z")   # explicit offset wins
        self.assertEqual([w.name for w in report.parse_windows([], tz)], ["all"])

    def test_bad_window_specs_are_rejected(self):
        tz = usagelib.parse_tz("UTC")
        for bad in ("2031-01-01..2031-01-02", "w=2031-01-01", "=2031-01-01..2031-01-02"):
            with self.assertRaises(ValueError, msg=bad):
                report.parse_windows([bad], tz)
        with self.assertRaises(ValueError):
            report.parse_windows(["w=2031-01-01..2031-01-02", "w=2031-01-03.."], tz)
        with self.assertRaises(ValueError):
            report.parse_windows(["w=2031-01-02..2031-01-01"], tz)

    # -- cache ------------------------------------------------------------------

    def test_cache_gap_buckets_and_expired_rewrites(self):
        rep = self.rep("cache", projects=["alpha"])
        gaps = {r["scope"]: r for r in rows(rep, "gaps")}
        self.assertEqual((gaps["main"]["intervals"], gaps["main"]["le5m"], gaps["main"]["m5_60"], gaps["main"]["gt60m"]), (4, 1, 1, 2))
        self.assertAlmostEqual(gaps["main"]["gt60m_share"], 0.5)
        self.assertEqual((gaps["subagent"]["intervals"], gaps["subagent"]["le5m"], gaps["subagent"]["m5_60"], gaps["subagent"]["gt60m"]), (2, 1, 1, 0))
        rw = {r["scope"]: r for r in rows(rep, "rewrites")}
        # main: m3 and m5 follow a gap > 60m, only m3 is mostly cache write (90000 of 100000)
        self.assertEqual((rw["main"]["reqs_after_gap"], rw["main"]["rewrite_reqs"]), (2, 1))
        self.assertAlmostEqual(rw["main"]["rewrite_cw_usd"], 0.72, places=9)
        # subagent: s2 follows a 10 minute gap and is 800 of 900 cache write
        self.assertEqual((rw["subagent"]["reqs_after_gap"], rw["subagent"]["rewrite_reqs"]), (1, 1))
        self.assertAlmostEqual(rw["subagent"]["rewrite_cw_usd"], 0.002, places=9)

    def test_cache_gap_belongs_to_the_window_of_the_later_request(self):
        rep = self.rep("cache", projects=["alpha"], windows=["late=2031-01-02T01:00:00Z.."])
        main = {r["scope"]: r for r in rows(rep, "gaps")}["main"]
        # m3 is the first main request in the window but still has its 1h59m gap from m2; m1 -> m2 is outside
        self.assertEqual((main["intervals"], main["le5m"], main["m5_60"], main["gt60m"]), (3, 0, 1, 2))

    def test_cache_write_ttl_table_counts_unknown_breakdowns(self):
        ttl = {r["scope"]: r for r in rows(self.rep("cache", projects=["alpha"]), "cw_ttl")}
        self.assertEqual((ttl["main"]["cw_reqs"], ttl["main"]["ttl_unknown_reqs"]), (2, 0))
        self.assertEqual((ttl["main"]["cw1h_tokens"], ttl["main"]["cw5m_tokens"]), (91000, 1000))
        self.assertEqual((ttl["subagent"]["cw_reqs"], ttl["subagent"]["ttl_unknown_reqs"]), (3, 1))
        self.assertAlmostEqual(ttl["subagent"]["ttl_unknown_share"], 1 / 3)
        self.assertEqual((ttl["subagent"]["cw1h_tokens"], ttl["subagent"]["cw5m_tokens"]), (0, 1300))
        self.assertEqual(rows(self.rep("cost"), "summary")[0]["cw_ttl_unknown_reqs"], 1)

    # -- context ----------------------------------------------------------------

    def test_context_percentiles_buckets_and_first_request(self):
        rep = self.rep("context", projects=["alpha"])
        main = rows(rep, "main_ctx")[0]
        self.assertEqual((main["reqs"], main["median"], main["p90"], main["max"]), (5, 100000, 340000, 500000))
        self.assertAlmostEqual(main["gt400k_share"], 0.2)
        buckets = {r["bucket"]: r["reqs"] for r in rows(rep, "buckets")}
        self.assertEqual(buckets, {"lt100k": 2, "100k_200k": 2, "200k_400k": 0, "gt400k": 1})   # 100,000 is in 100k_200k
        first = {r["type"]: r for r in rows(rep, "sub_first_ctx")}
        self.assertEqual((first["worker"]["agents"], first["worker"]["median"]), (1, 600))
        self.assertEqual((first["verifier"]["agents"], first["verifier"]["median"]), (4, 1100))
        self.assertEqual(rows(rep, "compact"), [{"compact_boundaries": 1, "sessions_with_compact": 1}])

    # -- reports / agents -------------------------------------------------------

    def test_report_lengths_and_agent_tool_result_lengths(self):
        rep = self.rep("reports")
        by = {r["type"]: r for r in rows(rep, "final_chars")}
        self.assertEqual((by["worker"]["median"], by["worker"]["max"]), (1200, 1200))
        self.assertEqual((by["verifier"]["agents"], by["verifier"]["median"], by["verifier"]["max"]), (4, 550, 800))
        self.assertAlmostEqual(by["verifier"]["handback_share"], 0.75)
        self.assertEqual(by["ALL"]["agents"], 5)
        res = {(r["subagent_type"], r["mode"]): r for r in rows(rep, "result_chars")}
        self.assertEqual(res[("worker", "async")]["median"], 1100)
        self.assertEqual(res[("worker", "sync")]["median"], 300)
        self.assertEqual((res[("verifier", "sync")]["calls"], res[("verifier", "sync")]["median"]), (1, 500))   # tu8; tu4 is an is_error result

    def test_agent_sizes_come_from_requests_and_notifications(self):
        rows_ = {r["type"]: r for r in rows(self.rep("agents"), "agents")}
        w = rows_["worker"]
        self.assertEqual((w["agents"], w["reqs_median"], w["tools_median"]), (1, 3, 5))
        self.assertAlmostEqual(w["wall_min_median"], 15.5)          # dispatched 00:05:00 -> 00:20:30
        self.assertAlmostEqual(w["cost_usd"], 0.00532, places=9)
        self.assertEqual(w["notif_tokens_median"], 5000)
        v = rows_["verifier"]
        self.assertEqual(v["agents"], 4)
        self.assertEqual(v["notif_tokens_median"], 7000)            # only ag2 has a matching Agent call

    def test_subagent_starts_at_the_agent_call_not_at_an_earlier_first_record(self):
        # a subagent file can open with parent records that keep their old timestamps: 10 minutes before the call here
        data = copy.deepcopy(self.data)
        data["agents"]["ag2"].update(first=ts("00:00:00"), last=ts("00:14:00"))      # tu2 is called at 00:10:00
        data["agents"] = {"ag2": data["agents"]["ag2"]}
        wins = ["before=2031-01-01T00:00..2031-01-02T00:05", "after=2031-01-02T00:05..2031-01-03T00:00"]
        rep = report.make_report(data, "agents", tz="UTC", windows=wins)
        self.assertEqual(rows(rep, "agents", 0), [])
        v = rows(rep, "agents", 1)[0]
        self.assertAlmostEqual(v["wall_min_median"], 4.0)
        self.assertEqual((v["agents"], v["no_call_agents"]), (1, 0))

    def test_subagent_without_an_agent_call_is_listed_counted_and_starts_at_its_first_record(self):
        data = copy.deepcopy(self.data)
        data["agents"]["ag3"]["last"] = ts("00:57:00")                               # first record 00:50:00, no call
        data["agents"] = {k: data["agents"][k] for k in ("ag2", "ag3")}
        v = rows(report.make_report(data, "agents", tz="UTC"), "agents")[0]
        self.assertEqual((v["agents"], v["no_call_agents"]), (2, 1))
        self.assertAlmostEqual(v["wall_min_median"], (2 + 7) / 2)                    # ag2 00:10 -> 00:12, ag3 7 min

    # -- dispatch ---------------------------------------------------------------

    def test_dispatch_parallelism_groups_overlapping_calls(self):
        rep = self.rep("dispatch")
        p = rows(rep, "parallelism")[0]
        # tu1 [00:05, 00:30], tu2 [00:10, 00:40], tu3 [00:35, 00:36] chain into one group with two in flight at most;
        # tu4 ends exactly when tu6 starts (no overlap); tu5 never got a notification or result, so it runs to the
        # session's last event (20:00) and chains tu8 [07:00, 07:01] and tu7 [08:00, 08:01] into a second group
        self.assertEqual((p["calls"], p["parallel_groups"], p["calls_in_groups"], p["max_concurrency"]), (8, 2, 6, 2))
        self.assertEqual(p["unterminated_calls"], 1)
        top = rows(rep, "top_groups")
        self.assertEqual((len(top), sum(r["calls"] for r in top), top[0]["calls"], top[0]["sid"]), (2, 6, 3, SID_A[:8]))

    def test_dispatch_counts_parameters_errors_and_notification_status(self):
        rep = self.rep("dispatch")
        combos = {(r["subagent_type"], r["background"]): r["calls"] for r in rows(rep, "combos")}
        self.assertEqual(combos[("worker", "true")], 1)    # tu1
        self.assertEqual(combos[("worker", "false")], 1)   # tu6
        self.assertEqual(combos[("worker", None)], 1)      # tu5
        calls = rows(rep, "calls")[0]
        self.assertEqual((calls["calls"], calls["result_is_error"], calls["no_result"], calls["with_notification"]), (8, 1, 1, 3))
        status = {r["status"]: r["calls"] for r in rows(rep, "notification_status")}
        self.assertEqual(status, {"completed": 2, "killed": 1, "(none)": 5})

    # -- controller -------------------------------------------------------------

    def test_controller_counts_edits_between_worker_return_and_next_verifier(self):
        row = rows(self.rep("controller"), "controller")[0]
        self.assertEqual(row["slug"], SLUG_A)
        self.assertEqual((row["agent_calls"], row["main_edits"], row["bash_writes_heuristic"]), (8, 6, 3))
        self.assertAlmostEqual(row["direct_per_call"], 9 / 8)
        # worker tu1 returns 00:30 and the next verifier goes out 05:00: edits at 01:00 and 04:59 count; worker tu6 returns
        # 05:02 and the next verifier (tu8) goes out 07:00: the edit at 05:30 counts. Not counted: 00:20 (before any worker
        # returned), 05:00:30 (between a verifier dispatch and the next worker return) and 08:30 (after tu8; the Plan call
        # tu7 returning at 08:01 is not a worker)
        self.assertEqual(row["edits_after_worker_heuristic"], 3)
        self.assertEqual(row["bash_writes_after_worker_heuristic"], 1)   # 02:00 only; 00:01 is early, 05:00:40 follows a verifier dispatch
        all_row = rows(self.rep("controller"), "controller")[-1]
        self.assertEqual((all_row["slug"], all_row["main_edits"], all_row["sessions"]), ("ALL", 6, 1))

    # -- verifier ---------------------------------------------------------------

    def test_verifier_verdict_reads_the_card_field_line(self):
        v = {r["verdict"]: r for r in rows(self.rep("verifier"), "verdicts")}
        self.assertEqual(v["CONVERGED"]["agents"], 1)
        self.assertEqual(v["PROSE-ONLY"]["agents"], 1)          # the OPEN quoted at the start of line 1 is ignored
        self.assertEqual(v["OPEN"]["agents"], 1)                # field line beyond the first 400 chars
        self.assertEqual(v["(invalid-fields)"]["agents"], 1)    # old format: no field line, no fallback to the text
        self.assertEqual(v["ALL"]["agents"], 4)
        self.assertAlmostEqual(v["CONVERGED"]["cost_usd"], 0.0026, places=9)
        self.assertAlmostEqual(v["ALL"]["cost_usd"], 4 * 0.0026, places=9)
        self.assertIn("verdict", tables(self.rep("verifier"))["verdicts"]["columns"])
        early = {r["verdict"]: r for r in rows(self.rep("verifier", windows=["early=..2031-01-02T00:40:00Z"]), "verdicts")}
        self.assertEqual(sorted(early), ["ALL", "CONVERGED"])   # only ag2 starts before 00:40; a subagent belongs to the window it starts in

    def test_verdict_of_directly(self):
        bad = "(invalid-fields)"
        for line, expected in ((card("INCONCLUSIVE"), "INCONCLUSIVE"), (card("OPEN", 3, "非 git"), "OPEN"),
                               (card("OPEN", 1, SHA + "+abcdef012345"), "OPEN"), ("", bad), ("OPEN", bad),
                               (card("REOPENED"), bad), (card("open"), bad), (card("OPEN", "?"), bad), (card("OPEN", 0), bad),
                               (card("OPEN", 1, SHA[:12]), bad), (card("OPEN", 1, SHA.upper()), bad),
                               ("**" + card("OPEN") + "**", bad), (card("OPEN").replace("; ", "；"), bad),
                               (card("OPEN") + " 其餘略", bad)):
            self.assertEqual(report.verdict_of({"card_line": line, "final_head": "CONVERGED：x"}), expected, line)
        self.assertEqual(report.verdict_of({"final_head": "CONVERGED：old data without card_line"}), bad)
        self.assertEqual(report.card_of({"card_line": card("OPEN", 12, "非 git")}), ("OPEN", "非 git", 12))

    def test_card_state_accepts_full_sha1_or_sha256_only(self):
        for state in (SHA, SHA256, SHA + "+abcdef012345", SHA256 + "+abcdef012345"):
            line = {"card_line": card("OPEN", 2, state)}
            self.assertEqual((report.card_of(line), report.card_invalid_reason(line)), (("OPEN", state, 2), None), state)
        for state in (SHA256[:39], SHA256[:41], SHA256[:63], SHA256 + "0", SHA256 * 2, SHA256.upper(), "g" + SHA256[1:],
                      SHA256 + "+abcdef01234", SHA256 + "+"):
            line = {"card_line": card("OPEN", 2, state)}
            self.assertEqual((report.card_of(line), report.card_invalid_reason(line)), (None, "bad_verified_state"), state)

    # -- sessions ---------------------------------------------------------------

    def test_sessions_are_ranked_by_cost(self):
        rep = self.rep("sessions", top=1)
        out = rows(rep, "sessions")
        self.assertEqual(len(out), 1)
        s = out[0]
        self.assertEqual((s["sid"], s["slug"], s["title"]), (SID_A[:8], SLUG_A, "alpha work"))
        self.assertAlmostEqual(s["cost_usd"], TOTAL_RAW - 0.003, places=9)   # main + subagents of alpha
        self.assertEqual((s["reqs"], s["agent_calls"], s["human_msgs"]), (12, 8, 2))   # human + ask_answer only
        both = rows(self.rep("sessions", top=5), "sessions")
        self.assertEqual([r["sid"] for r in both], [SID_A[:8], SID_B[:8]])

    # -- output formats and the command line ------------------------------------

    def run_cli(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = report.main(argv)
        return code, out.getvalue()

    def test_cli_json_and_markdown_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.json"
            path.write_text(json.dumps(self.data), encoding="utf-8")
            code, text = self.run_cli(["cost", "--data", str(path), "--format", "json", "--tz", "UTC", "--window", "w=2031-01-02T00:00:00Z.."])
            self.assertEqual(code, 0)
            rep = json.loads(text)
            self.assertEqual((rep["command"], rep["windows"][0]["name"]), ("cost", "w"))
            summary = next(t for t in rep["windows"][0]["tables"] if t["id"] == "summary")
            self.assertAlmostEqual(summary["rows"][0]["cost_usd"], TOTAL_RAW, places=6)
            code, text = self.run_cli(["verifier", "--data", str(path)])
            self.assertEqual(code, 0)
            self.assertTrue(text.startswith("# usage-review: verifier"))
            self.assertIn("| verdict |", text)
            self.assertIn("| CONVERGED | 1 |", text)

    def test_cli_rejects_bad_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.json"
            path.write_text(json.dumps(self.data), encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as cm:
                    report.main(["cost", "--data", str(path), "--window", "nonsense"])
                self.assertEqual(cm.exception.code, 2)
                old = dict(self.data, schema_version=99)
                bad = Path(tmp) / "old.json"
                bad.write_text(json.dumps(old), encoding="utf-8")
                self.assertEqual(report.main(["cost", "--data", str(bad)]), 1)
                self.assertEqual(report.main(["cost", "--data", str(Path(tmp) / "missing.json")]), 1)

    def test_markdown_escapes_pipes_and_marks_empty_tables(self):
        self.assertEqual(report.fmt_cell("title", "a|b\nc"), "a\\|b c")
        self.assertEqual(report.fmt_cell("cost_usd", 1234.5), "$1,234.50")
        self.assertEqual(report.fmt_cell("cost_usd", 0.0026), "$0.003")
        self.assertEqual(report.fmt_cell("x_share", 0.25), "25.0%")
        self.assertEqual(report.fmt_cell("n", None), "-")
        empty = report.render_table_md(report.table("t", "Title", ["a"], []))
        self.assertIn("（無資料）", empty)

    # -- contract with extract.py ------------------------------------------------

    def test_every_command_runs_on_real_extract_output(self):
        spec = importlib.util.spec_from_file_location("usage_review_extract_tests", REPO_ROOT / "tests" / "test_usage_review_extract.py")
        assert spec and spec.loader
        helpers = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helpers)
        with tempfile.TemporaryDirectory() as tmp:
            data = helpers.run_extract(helpers.build_root(tmp))
        self.assertGreater(len(data["reqs"]), 0)
        for command in report.COMMANDS:
            rep = report.make_report(data, command, tz="UTC", **({"prs": []} if command == "escapes" else {}))
            json.loads(report.to_json(rep))
            self.assertIn("usage-review", report.render_md(rep))
        total = rows(report.make_report(data, "cost", tz="UTC"), "summary")[0]["cost_usd"]
        self.assertAlmostEqual(total, sum(r["cost_raw"] for r in data["reqs"] if r["cost_raw"] is not None), places=9)
        calls = rows(report.make_report(data, "dispatch", tz="UTC"), "calls")[0]
        self.assertEqual((calls["calls"], calls["with_notification"], calls["no_result"]), (3, 2, 0))
        self.assertEqual(len(rows(report.make_report(data, "agents", tz="UTC"), "agents")), 1)


class SkillsReportTests(unittest.TestCase):
    """Alpha main (opus: 1h write $8/M, read $0.2/M). 100k non-CJK chars = 46,000 estimated tokens."""

    WRITE, READ = 46_000 * 8 / 1e6, 46_000 * 0.2 / 1e6

    def rep(self, loads, windows=None, **kw):
        data = make_data()
        data["sessions"][SID_A]["skill_loads"] = loads
        return report.make_report(data, "skills", tz="UTC", windows=windows, **kw)

    @staticmethod
    def load(t, skill="alpha", file="SKILL.md", via="file", partial=False, agent=None):
        return {"t": ts(t), "agent": agent, "skill": skill, "file": file, "via": via, "partial": partial, "chars": 100_000, "cjk": 0}

    def test_write_then_cache_read_until_compact(self):
        # written by m3 (02:00), read by m4 (02:30); the compact at 03:00 drops it before m5
        r = rows(self.rep([self.load("01:30:00")]), "skills")[0]
        self.assertAlmostEqual(r["write_usd"], self.WRITE)
        self.assertAlmostEqual(r["reread_usd"], self.READ)
        self.assertAlmostEqual(r["total_share"], (self.WRITE + self.READ) / TOTAL_RAW)

    def test_reinjection_at_the_boundary_belongs_to_the_new_context(self):
        r = rows(self.rep([self.load("01:30:00"), self.load("03:00:00", via="compact")]), "skills")[0]
        self.assertEqual(r["repeats"], 0)
        self.assertAlmostEqual(r["write_usd"], 2 * self.WRITE)   # m3, then m5 after the compact

    def test_expired_cache_is_written_again(self):
        # written by m2 (00:01), whose cache write is 0 so the position is its cache read of 2,000; m3 reads 10,000
        data = make_data()
        m3 = next(r for r in data["reqs"] if r["t"] == ts("02:00:00"))
        m3["cr"] = 1000
        data["sessions"][SID_A]["skill_loads"] = [self.load("00:00:30")]
        r = rows(report.make_report(data, "skills", tz="UTC"), "skills")[0]
        self.assertAlmostEqual(r["write_usd"], 2 * self.WRITE)
        self.assertAlmostEqual(r["reread_usd"], self.READ)

    def test_counts_repeats_within_one_context(self):
        loads = [self.load("01:00:00", via="invoke"), self.load("01:10:00", partial=True), self.load("01:20:00"),
                 self.load("01:25:00", file="references/a.md"), self.load("03:30:00", via="compact"),
                 self.load("00:11:00", agent="ag1")]   # after the compact / in a subagent: a new context, not a repeat
        rep = self.rep(loads)
        r = rows(rep, "skills")[0]
        self.assertEqual((r["sessions"], r["invokes"], r["file_reads"], r["compact_reinjects"], r["repeats"], r["repeats_partial"]),
                         (1, 1, 4, 1, 2, 1))
        self.assertEqual({x["file"]: x["file_reads"] for x in rows(rep, "files")}, {"SKILL.md": 3, "references/a.md": 1})

    def test_cost_follows_the_request_window(self):
        r = rows(self.rep([self.load("01:30:00")], windows=["w=2031-01-02T02:15:00Z.."]), "skills")[0]
        self.assertEqual((r["file_reads"], r["write_usd"]), (0, 0))
        self.assertAlmostEqual(r["reread_usd"], self.READ)

    def test_top_folds_the_rest_and_keeps_the_total(self):
        rs = rows(self.rep([self.load("01:30:00", skill=s) for s in ("a", "b", "c")], top=1), "skills")
        self.assertEqual([x["skill"] for x in rs], ["a", "(其餘 2 個)", "ALL"])
        self.assertAlmostEqual(rs[2]["total_usd"], 3 * (self.WRITE + self.READ))
        self.assertAlmostEqual(rs[1]["total_share"], 2 * (self.WRITE + self.READ) / TOTAL_RAW)

    def test_old_data_file_asks_for_a_new_extract(self):
        self.assertIn("extract.py", report.render_md(report.make_report(make_data(), "skills", tz="UTC")))


def make_weekly_data():
    """make_data() plus a fresh-review call whose agent ag7 has a forked child ag8 (no Agent call, like the built-in
    code-review skill), verifier descriptions / heads for the round heuristics, and nothing else changed."""
    data = make_data()
    data["agents"]["ag2"]["final_head"] = "CONVERGED\n\n機械結案"
    data["agents"]["ag3"]["description"] = "delta re-check"
    data["sessions"][SID_A]["agent_calls"]["tu9"] = dict(call("03:00:00", "general-purpose", "ag7"), description="fresh code-review")
    data["agents"]["ag7"] = dict(agent("ag7", "general-purpose", "03:00:05", "03:00:05", 1, "tu9", 100, "no findings"))
    data["agents"]["ag8"] = dict(agent("ag8", "general-purpose", "03:00:10", "03:00:10", 1, None, 100, "fork"), description="/code-review")
    data["reqs"] += [req("03:00:05", SID_A, "ag7", "general-purpose", OPUS, 0.01, inp=2500),
                     req("03:00:10", SID_A, "ag8", "general-purpose", OPUS, 0.02, inp=5000)]
    data["reqs"].sort(key=lambda r: r["t"])
    return data


def with_delta_brief(data, prompt="Delta 驗收。上一輪 OPEN 的唯一 FAIL：x 沒有測試。"):
    """Give the delta verifier ag3 an Agent call carrying `prompt` as its brief (make_weekly_data leaves it without one)."""
    data["sessions"][SID_A]["agent_calls"]["tuX3"] = dict(call("00:49:00", "verifier", "ag3"), description="delta re-check",
                                                          prompt_head=prompt)
    return data


PRS = [{"mergedAt": "2031-01-02T01:00:00Z"}, {"closedAt": "2031-01-02T03:00:00Z"}, {"mergedAt": "2030-12-01T00:00:00Z"}]


class WeeklyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = make_weekly_data()

    def rep(self, **kw):
        kw.setdefault("tz", "UTC")
        kw.setdefault("windows", ["w=2031-01-01T00:00:00Z.."])
        return report.make_report(copy.deepcopy(self.data), "weekly", **kw)

    def test_summary_per_pr_and_active_hours(self):
        s = rows(self.rep(prs=PRS), "summary")[0]
        total = TOTAL_RAW + 0.03
        self.assertEqual(s["merged_prs"], 2)                 # the December PR is outside the window; closedAt is the fallback
        self.assertAlmostEqual(s["active_hours"], 1.5)       # 9 distinct 10-minute buckets
        self.assertAlmostEqual(s["cost_usd"], total, places=9)
        self.assertAlmostEqual(s["per_pr_usd"], total / 2, places=9)
        self.assertAlmostEqual(s["reqs_per_pr"], 16 / 2)
        self.assertAlmostEqual(s["agent_calls_per_pr"], 9 / 2)
        self.assertAlmostEqual(s["main_per_pr_usd"], (0.9116 + 0.003) / 2, places=9)
        no_prs = rows(self.rep(), "summary")[0]
        self.assertIsNone(no_prs["merged_prs"])
        self.assertIsNone(no_prs["per_pr_usd"])

    def test_main_ctx_threshold_columns_and_exclude_project(self):
        m = rows(self.rep(ctx_threshold=100_000), "main_ctx")[0]
        self.assertEqual((m["reqs"], m["sessions_crossed"], m["reqs_at_or_above_median"]), (7, 1, 3))
        self.assertAlmostEqual(m["at_or_above_cost_share"], (0.742 + 0.022 + 0.1) / (0.9116 + 0.003), places=9)
        self.assertEqual(rows(self.rep(ctx_threshold=500_000), "main_ctx")[0]["sessions_crossed"], 1)   # m5 sits exactly on it
        self.assertEqual(rows(self.rep(ctx_threshold=600_000), "main_ctx")[0]["sessions_crossed"], 0)
        self.assertEqual(rows(self.rep(exclude_projects=["beta"]), "main_ctx")[0]["reqs"], 5)

    def test_verifier_first_round_and_mechanical_close_then_delta(self):
        v = rows(report.make_report(with_delta_brief(make_weekly_data()), "weekly", tz="UTC"), "verifier_rounds")[0]
        self.assertEqual((v["agents"], v["invalid_fields"], v["first_round"], v["first_round_open"], v["mech_close_then_delta"]),
                         (4, 1, 2, 1, 1))   # first round = ag2 + ag5 (輪次=1); ag3 is round 2, ag4 has no field line
        self.assertAlmostEqual(v["converged_share"], 0.25)
        self.assertEqual(rows(self.rep(), "verifier_rounds")[0]["mech_close_then_delta"], 0)   # no brief to point back at
        data = with_delta_brief(make_weekly_data())
        data["agents"]["ag2"]["final_head"] = "CONVERGED"     # no 機械結案 -> the delta after it is not counted
        self.assertEqual(rows(report.make_report(data, "weekly", tz="UTC"), "verifier_rounds")[0]["mech_close_then_delta"], 0)

    def test_mechanical_close_ignores_negated_and_conditional_clauses(self):
        def count(head):
            data = with_delta_brief(make_weekly_data())
            data["agents"]["ag2"]["final_head"] = head
            return rows(report.make_report(data, "weekly", tz="UTC"), "verifier_rounds")[0]["mech_close_then_delta"]
        self.assertEqual(count("OPEN。下一步：低風險，可機械結案，不必再派 fresh delta。"), 1)
        self.assertEqual(count("OPEN。修完後派 fresh delta 重驗（高風險，不是機械結案）。"), 0)
        self.assertEqual(count("OPEN。如果只刪那一列，屬低風險，可以機械結案，證據是 rg。"), 0)
        self.assertEqual(count("INCONCLUSIVE。只補一句說明的話，屬低風險，可以機械結案；改程式就要另派 delta。"), 0)
        self.assertEqual(count("OPEN。如果改程式要另派 delta。只改文件的部分屬低風險，可機械結案。"), 1)   # the condition sits in another clause
        self.assertEqual(count("OPEN。不可以機械結案，要派 fresh delta。"), 0)
        self.assertEqual(count("OPEN。可機械結案，非機械結案的部分另派 delta。"), 1)   # the first occurrence is not negated
        self.assertEqual(count("OPEN。可機械結案（若干措辭問題不影響行為）。"), 1)        # 若干 is not a condition

    def test_delta_after_mechanical_close_must_recheck_the_prior_round(self):
        def count(prompt):
            data = with_delta_brief(make_weekly_data(), prompt)
            return rows(report.make_report(data, "weekly", tz="UTC"), "verifier_rounds")[0]["mech_close_then_delta"]
        self.assertEqual(count("第 1 輪（commit abc1234）判 OPEN：F1 沒有測試。"), 1)
        self.assertEqual(count("上一輪 verifier（受驗 abc1234＋diff）判 INCONCLUSIVE。"), 1)
        self.assertEqual(count("Delta 驗收：父 commit 已在前一輪驗收收斂。目標（使用者當次要求）：拔掉 IP 列表。"), 0)   # the session's next change
        self.assertEqual(count("Delta 驗收（第二輪，判 OPEN 的 F1 已修）。"), 1)
        self.assertEqual(count("上一次判 open：F1 沒有測試。"), 1)
        self.assertEqual(count("上一輪 PROSE-ONLY 的兩處引用已修。"), 1)
        self.assertEqual(count("上一輪受驗 abc1234。結論 OPEN。"), 0)   # the verdict must sit in the same sentence
        self.assertEqual(count(""), 0)

    def test_review_cost_folds_the_forked_child_into_its_parent(self):
        by = {(r["kind"], r["family"]): r for r in rows(self.rep(prs=PRS), "reviews")}
        self.assertEqual(sorted(by), [("review", "opus"), ("verifier", "opus")])
        rv = by[("review", "opus")]
        self.assertEqual((rv["calls"], rv["sessions"]), (1, 1))
        self.assertAlmostEqual(rv["cost_usd"], 0.03, places=9)   # 0.01 parent + 0.02 fork
        self.assertAlmostEqual(by[("verifier", "opus")]["cost_usd"], 0.0026, places=9)   # tu4 / tu8 never started an agent
        self.assertEqual(report.fork_parents(report.Ctx(copy.deepcopy(self.data))), {"ag8": "ag7"})

    def test_handoff_simulation(self):
        r = rows(self.rep(sim_thresholds=[100_000, 600_000]), "handoff_sim")
        base = (4000 + 10) / 2 + report.HANDOFF_CARD_TOKENS     # median first-request ctx (m1 4000, b1 10) + card
        self.assertEqual((r[0]["threshold"], r[0]["sessions"], r[0]["reqs_after_median"]), (100_000, 1, 3))
        self.assertAlmostEqual(r[0]["gross_usd"], 2 * (100_000 - base) * 0.2 / 1e6, places=12)
        self.assertAlmostEqual(r[0]["handoff_usd"], base * 4 * 2 / 1e6, places=12)
        self.assertAlmostEqual(r[0]["net_usd"], r[0]["gross_usd"] - r[0]["handoff_usd"], places=12)
        self.assertEqual((r[1]["sessions"], r[1]["net_usd"]), (0, 0.0))

    def test_fork_goes_to_the_call_in_flight_one_per_parallel_call(self):
        data = make_weekly_data()
        calls = data["sessions"][SID_A]["agent_calls"]
        calls["tu9"]["notification"] = {"t": ts("03:05:00"), "status": "completed", "subagent_tokens": 1, "tool_uses": 1, "duration_ms": 1}
        calls["tu9"]["first_notification_t"] = ts("03:05:00")
        calls["tu10"] = dict(call("03:00:02", None, "ag9", note=("03:05:00", "completed", 1)), description="fresh code-review")
        data["agents"]["ag9"] = agent("ag9", "general-purpose", "03:00:06", "03:00:06", 1, "tu10", 100, "ok")
        data["agents"]["ag10"] = dict(agent("ag10", "general-purpose", "03:00:12", "03:00:12", 1, None, 100, "fork"), description="")
        data["agents"]["ag11"] = dict(agent("ag11", "general-purpose", "04:00:00", "04:00:00", 1, None, 100, "fork"), description="/code-review x")
        data["agents"]["ag12"] = dict(agent("ag12", "general-purpose", "03:00:20", "03:00:20", 1, None, 100, "other"), description="research")
        self.assertEqual(report.fork_parents(report.Ctx(data)), {"ag8": "ag7", "ag10": "ag9"})   # ag11: nothing in flight; ag12: not a fork
        data["reqs"].append(req("03:00:06", SID_A, "ag9", "general-purpose", OPUS, 0.04, inp=10000))
        by = {(r["kind"], r["family"]): r for r in rows(report.make_report(data, "weekly", tz="UTC"), "reviews")}
        self.assertEqual(by[("review", "opus")]["calls"], 2)   # tu10 has no subagent_type; the agent's type decides
        self.assertAlmostEqual(by[("review", "opus")]["cost_usd"], 0.07, places=9)

    def test_fork_with_a_first_record_older_than_the_call_is_still_folded(self):
        data = make_weekly_data()
        data["agents"]["ag8"]["first"] = ts("02:50:00")    # copied parent record; tu9 is called at 03:00:00
        self.assertEqual(report.fork_parents(report.Ctx(data)), {"ag8": "ag7"})

    def test_review_regex_needs_word_boundaries(self):
        self.assertIsNone(report.REVIEW_RE.search("refresh the preview cache"))
        self.assertIsNotNone(report.REVIEW_RE.search("Fresh code-review of PR-1"))

    def test_main_by_family_cost_share_and_sessions(self):
        fam = {r["family"]: r for r in rows(self.rep(windows=["w=2031-01-02T00:01:00Z..2031-01-02T20:00:00Z"]), "main_by_family")}
        main_usd = 0.0104 + 0.742 + 0.022 + 0.003            # both ends apply: m1 (00:00) and m5 (20:00) are outside
        self.assertEqual(list(fam), ["opus", "sonnet", "other"])
        self.assertEqual((fam["opus"]["reqs"], fam["opus"]["sessions"]), (3, 1))
        self.assertAlmostEqual(fam["opus"]["cost_usd"], 0.7744, places=9)
        self.assertAlmostEqual(fam["opus"]["cost_share"], 0.7744 / main_usd, places=9)
        self.assertEqual((fam["sonnet"]["sessions"], fam["other"]["reqs"], fam["other"]["cost_usd"]), (1, 1, 0.0))
        self.assertNotIn("worker", fam)                       # subagent requests are not main

    def wake_data(self):
        data = copy.deepcopy(self.data)
        data["sessions"][SID_A]["wakes"] = [{"t": ts("01:59:00"), "kind": "monitor_event"},
                                            {"t": ts("02:29:00"), "kind": "monitor_expired"},
                                            {"t": ts("19:59:00"), "kind": "bash_exit"},
                                            {"t": ts("23:59:00", "01"), "kind": "bash_exit"}]
        by_t = {r["t"]: r for r in data["reqs"] if r["agent"] is None}
        for t, wt, kind in (("02:00:00", ts("01:59:00"), "monitor_event"), ("02:30:00", ts("02:29:00"), "monitor_expired"),
                            ("20:00:00", ts("19:59:00"), "bash_exit"), ("00:00:00", ts("23:59:00", "01"), "bash_exit")):
            by_t[ts(t)].update(wake_t=wt, wake_kind=kind)
        return data

    def test_wakes_by_kind_per_wall_hour_and_per_pr(self):
        rep = report.make_report(self.wake_data(), "weekly", tz="UTC", prs=PRS, windows=["w=2031-01-02T00:00:00Z..2031-01-03T00:00:00Z"])
        w = {r["kind"]: r for r in rows(rep, "wakes")}
        self.assertEqual(list(w), ["monitor_event", "monitor_expired", "bash_exit", "ALL"])
        self.assertEqual((w["monitor_event"]["wakes"], w["monitor_event"]["reqs"]), (1, 1))
        self.assertAlmostEqual(w["monitor_event"]["cost_usd"], 0.742, places=9)
        self.assertAlmostEqual(w["monitor_event"]["per_wall_hour_usd"], 0.742 / 24, places=9)
        self.assertAlmostEqual(w["monitor_event"]["per_pr_usd"], 0.742 / 2, places=9)
        # the 00:00 request belongs to a wake-up from the day before: by the wake's time it is outside the window
        self.assertEqual((w["bash_exit"]["wakes"], w["bash_exit"]["reqs"]), (1, 1))
        self.assertAlmostEqual(w["bash_exit"]["cost_usd"], 0.1, places=9)
        self.assertEqual((w["ALL"]["wakes"], w["ALL"]["reqs"], w["ALL"]["sessions"]), (3, 3, 1))
        self.assertAlmostEqual(w["ALL"]["cost_usd"], 0.864, places=9)
        self.assertIn("24 小時", tables(rep)["wakes"]["title"])
        open_end = rows(report.make_report(self.wake_data(), "weekly", tz="UTC", windows=["w=2031-01-02T00:00:00Z.."]), "wakes")
        self.assertAlmostEqual(open_end[-1]["per_wall_hour_usd"], 0.864 / 20, places=9)   # open end: last request at 20:00
        self.assertIsNone(open_end[-1]["per_pr_usd"])
        old = {r["kind"]: r for r in rows(self.rep(), "wakes")}                           # data without wakes fields
        self.assertEqual((old["ALL"]["wakes"], old["ALL"]["reqs"]), (0, 0))

    def test_invalid_reasons_add_up_to_invalid_fields(self):
        rep = self.rep()
        reasons = {r["reason"]: r["agents"] for r in rows(rep, "invalid_reasons")}
        self.assertEqual(reasons, {"no_fields": 1, "ALL": 1})                             # ag4: "1. PASS"
        self.assertEqual(reasons["ALL"], rows(rep, "verifier_rounds")[0]["invalid_fields"])
        ver = {r["reason"]: r["agents"] for r in rows(report.make_report(copy.deepcopy(self.data), "verifier", tz="UTC"), "invalid_reasons")}
        self.assertEqual(ver["ALL"], 1)

    def test_card_invalid_reason_directly(self):
        for line, expected in ((card("OPEN"), None), (card("OPEN", 3, "非 git"), None), ("", "missing_line"), ("  ", "missing_line"),
                               ("1. PASS", "no_fields"), ("OPEN：低風險", "no_fields"),
                               (card("REOPENED"), "bad_status"), (card("open"), "bad_status"),
                               (f"受驗狀態={SHA}; 輪次=1", "bad_status"),
                               (card("OPEN", 1, "portal " + SHA), "bad_verified_state"), (card("OPEN", 1, SHA[:12]), "bad_verified_state"),
                               (f"狀態=OPEN; 輪次=1", "bad_verified_state"),
                               (card("OPEN", "delta（read-back 級）"), "bad_round"), (card("OPEN", 0), "bad_round"),
                               (card("OPEN").replace("; ", "；"), "format"), (card("OPEN").replace("; ", ";"), "format"),
                               ("判定：" + card("OPEN"), "format"),
                               (f"受驗狀態={SHA}; 狀態=OPEN; 輪次=1", "format")):   # 受驗狀態= is not read as 狀態=
            self.assertEqual(report.card_invalid_reason({"card_line": line}), expected, line)
        self.assertEqual(report.card_invalid_reason({}), "missing_line")

    def test_tokens_count_unpriced_output(self):
        s = rows(self.rep(prs=PRS), "summary")[0]
        total = sum(r["inp"] + r["cw"] + r["cr"] + r["out_raw"] for r in self.data["reqs"])
        self.assertEqual(s["tokens_per_pr"], round(total / 2))

    def test_cli_weekly_options(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, prs = Path(tmp) / "data.json", Path(tmp) / "prs.json"
            path.write_text(json.dumps(self.data), encoding="utf-8")
            prs.write_text(json.dumps(PRS), encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = report.main(["weekly", "--data", str(path), "--prs", str(prs), "--tz", "UTC", "--format", "json",
                                    "--sim-threshold", "100000", "--exclude-project", "beta"])
            self.assertEqual(code, 0)
            tabs = {t["id"]: t for t in json.loads(out.getvalue())["windows"][0]["tables"]}
            self.assertEqual(tabs["summary"]["rows"][0]["merged_prs"], 3)   # default window 'all'
            self.assertEqual([x["threshold"] for x in tabs["handoff_sim"]["rows"]], [100_000])
            self.assertEqual(tabs["main_ctx"]["rows"][0]["reqs"], 5)
            for bad in ("{}", '["x"]'):
                prs.write_text(bad, encoding="utf-8")
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    report.main(["weekly", "--data", str(path), "--prs", str(prs)])
        self.assertEqual(report.fmt_cell("reqs_per_pr", 1.984), "1.98")


# -- escapes ------------------------------------------------------------------------------------------------------

REPO = "acme/widgets"


def pr(n, merged, files, title, author="dev", body="", branch="dev/x"):
    return {"url": f"https://github.com/{REPO}/pull/{n}", "number": n, "title": title, "body": body,
            "mergedAt": merged, "headRefName": branch, "author": {"login": author}, "files": [{"path": f} for f in files]}


# Originals are by "dev"; follow-ups by "other" (so --author keeps them out of the originals).
ESC_PRS = [
    pr(1, "2031-01-02T01:00:00Z", ["src/a.py", "src/b.py"], "feat(core): parse input"),
    pr(2, "2031-01-05T01:00:00Z", ["src/a.py"], "fix(core): empty input crashes the parser", "other", "Fixes the parser from #1."),
    pr(3, "2031-01-02T02:00:00Z", ["src/c.py"], "feat: c"),
    pr(4, "2031-01-03T02:00:00Z", ["src/d.py"], "fix: d (#3)", "other"),                       # no shared file
    pr(5, "2031-01-02T03:00:00Z", ["src/e.py"], "feat: e"),
    pr(6, "2031-01-20T03:00:00Z", ["src/e.py"], "修正 #5 的邊界", "other"),                        # 18 days later
    pr(7, "2031-01-02T04:00:00Z", ["src/g.py"], "feat: g"),
    pr(8, "2031-01-03T04:00:00Z", ["src/g.py"], 'Revert "feat: g"', "other", f"Reverts {REPO}#7", "revert-7-dev/g"),
    pr(9, "2031-01-20T05:00:00Z", ["src/h.py"], "feat: h"),                                    # too young at --as-of
    pr(10, "2031-01-04T00:00:00Z", ["src/a.py"], "fix: unrelated a", "other", "See #10 and #11."),  # shared file, no citation
    pr(11, "2031-01-03T00:00:00Z", ["src/b.py"], "調整 #1 的文字", "other"),                       # nature unknown
    pr(12, "2031-01-22T05:00:00Z", ["src/h.py"], "fix: h edge case", "other", "follow-up of #9"),
]
ESC_WIN = ["w=2031-01-01T00:00:00Z..2031-02-01T00:00:00Z"]


def esc_rep(data, prs=ESC_PRS, windows=ESC_WIN, **kw):
    kw.setdefault("as_of", "2031-01-25T00:00:00Z")
    return report.make_report(copy.deepcopy(data), "escapes", tz="UTC", windows=windows, prs=copy.deepcopy(prs),
                              author=["dev"], **kw)


class EscapesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = make_data()
        data["sessions"][SID_A]["prs"] = [f"https://github.com/{REPO}/pull/1"]   # verifier ag2 ran at 00:12, PR merged 01:00
        data["sessions"][SID_B]["prs"] = [f"https://github.com/{REPO}/pull/3"]   # beta has no Agent calls
        cls.data = data

    def test_counted_pairs_need_window_shared_file_citation_and_fix_or_revert(self):
        pairs = {(r["original"], r["followup"]): r for r in rows(esc_rep(self.data), "escapes")}
        key = lambda n: f"{REPO}#{n}"
        self.assertIn((key(1), key(2)), pairs)            # (a) within 14 days, shared file, fix
        self.assertNotIn((key(3), key(4)), pairs)         # (b) no shared file
        self.assertNotIn((key(5), key(6)), pairs)         # (c) beyond 14 days
        self.assertIn((key(7), key(8)), pairs)            # (d) GitHub revert
        self.assertNotIn((key(1), key(10)), pairs)        # shared file and fix, but #1 is not cited
        self.assertEqual(sorted(pairs), [(key(1), key(2)), (key(7), key(8)), (key(9), key(12))])
        a, d = pairs[(key(1), key(2))], pairs[(key(7), key(8))]
        self.assertEqual((a["nature"], a["nature_basis"], a["shared_files"], a["gap_days"]), ("fix", "title:fix", 1, 3.0))
        self.assertEqual((d["nature"], d["nature_basis"]), ("revert", "title:github-revert"))
        self.assertEqual(a["should_catch"], "")

    def test_fix_days_flag_moves_the_cutoff(self):
        pairs = {(r["original"], r["followup"]) for r in rows(esc_rep(self.data, fix_days=20), "escapes")}
        self.assertIn((f"{REPO}#5", f"{REPO}#6"), pairs)

    def test_summary_counts_and_censored_originals(self):
        s = rows(esc_rep(self.data), "summary")[0]
        self.assertEqual((s["status"], s["original_prs"], s["with_fix"], s["mature_prs"], s["mature_with_fix"], s["censored_prs"]),
                         ("ok", 5, 3, 4, 2, 1))
        self.assertAlmostEqual(s["mature_with_fix_share"], 0.5)
        self.assertEqual((s["overlap_only_pairs"], s["unknown_nature_pairs"]), (1, 1))
        flagged = {r["original"]: r["censored"] for r in rows(esc_rep(self.data), "escapes")}
        self.assertEqual(flagged, {f"{REPO}#1": False, f"{REPO}#7": False, f"{REPO}#9": True})   # (f)
        self.assertEqual([(r["original"], r["followup"]) for r in rows(esc_rep(self.data), "unknown_nature")],
                         [(f"{REPO}#1", f"{REPO}#11")])

    def test_empty_window_says_it_cannot_compute_instead_of_zero_percent(self):
        rep = esc_rep(self.data, windows=["w=2032-01-01T00:00:00Z.."])
        s = rows(rep, "summary")[0]
        self.assertTrue(s["status"].startswith("無法計算"))                    # (e)
        self.assertEqual(s["original_prs"], 0)
        self.assertIsNone(s["with_fix_share"])
        self.assertIsNone(s["mature_with_fix_share"])
        self.assertNotIn("0.0%", report.render_md(rep).split("### 成熟")[0])

    def test_without_bodies_or_files_the_rate_is_not_computed(self):
        for drop in ("body", "files"):
            prs = [{k: v for k, v in p.items() if k != drop} for p in ESC_PRS]
            s = rows(esc_rep(self.data, prs=prs), "summary")[0]
            self.assertTrue(s["status"].startswith("無法計算"), drop)
            self.assertIsNone(s["with_fix_share"], drop)
            self.assertIsNone(s["mature_with_fix_share"], drop)

    def test_followups_without_files_are_counted_not_dropped_silently(self):
        prs = copy.deepcopy(ESC_PRS)
        prs[1]["files"] = None   # #2, the fix of #1
        s = rows(esc_rep(self.data, prs=prs), "summary")[0]
        self.assertEqual((s["with_fix"], s["no_file_list"], s["followups_no_file_list"]), (2, 0, 1))

    def test_a_fork_that_ran_after_the_merge_does_not_count_even_if_its_first_record_is_older(self):
        data = copy.deepcopy(self.data)                                              # PR #1 merged at 01:00
        data["agents"]["ag10"] = dict(agent("ag10", "general-purpose", "00:55:00", "01:12:00", 1, None, 100, "fork"),
                                      description="/code-review")
        data["reqs"].append(req("01:10:00", SID_A, "ag10", "general-purpose", OPUS, 0.02, inp=5000))
        hits = {r["original"]: r["fresh_coverage"] for r in rows(esc_rep(data), "escapes")}
        self.assertEqual(hits[f"{REPO}#1"], "verifier")

    def test_a_code_review_fork_folded_into_a_non_review_call_still_counts(self):
        data = copy.deepcopy(self.data)
        data["sessions"][SID_A]["agent_calls"]["tu10"] = call("00:20:00", "general-purpose", "ag9", note=("00:40:00", "completed", 10))
        data["agents"]["ag9"] = agent("ag9", "general-purpose", "00:20:05", "00:30:00", 1, "tu10", 100, "found callers")
        data["agents"]["ag10"] = dict(agent("ag10", "general-purpose", "00:21:00", "00:25:00", 1, None, 100, "fork"),
                                      description="/code-review")
        self.assertEqual(report.fork_parents(report.Ctx(data, tz="UTC")).get("ag10"), "ag9")
        hits = {r["original"]: r["fresh_coverage"] for r in rows(esc_rep(data), "escapes")}
        self.assertEqual(hits[f"{REPO}#1"], "verifier+code-review")

    def test_fresh_coverage_from_sessions_linking_the_pr(self):
        cov = {r["fresh_coverage"]: r for r in rows(esc_rep(self.data), "by_coverage")}
        self.assertEqual((cov["verifier"]["mature_prs"], cov["verifier"]["with_fix"]), (1, 1))    # #1, only SID_A links it
        self.assertEqual((cov["none"]["mature_prs"], cov["none"]["with_fix"]), (1, 0))            # #3, beta made no calls
        self.assertEqual((cov["unknown"]["mature_prs"], cov["unknown"]["with_fix"]), (2, 1))      # #5, #7: no session
        hits = {r["original"]: r["fresh_coverage"] for r in rows(esc_rep(self.data), "escapes")}
        self.assertEqual(hits[f"{REPO}#1"], "verifier")

    def test_coverage_is_unknown_when_only_a_multi_pr_session_made_calls(self):
        data = copy.deepcopy(self.data)
        data["sessions"][SID_A]["prs"] = [f"https://github.com/{REPO}/pull/1", f"https://github.com/{REPO}/pull/7"]
        hits = {r["original"]: r["fresh_coverage"] for r in rows(esc_rep(data), "escapes")}
        self.assertEqual(hits[f"{REPO}#1"], "unknown")

    def test_calls_after_the_merge_do_not_count(self):
        data = copy.deepcopy(self.data)
        prs = copy.deepcopy(ESC_PRS)
        prs[0]["mergedAt"] = "2031-01-02T00:05:00Z"   # before the verifier call at 00:10
        hits = {r["original"]: r["fresh_coverage"] for r in rows(esc_rep(data, prs=prs), "escapes")}
        self.assertEqual(hits[f"{REPO}#1"], "none")

    def test_pr_nature(self):
        n = report.pr_nature
        self.assertEqual(n("[ABC-1] fix(ui): x", ""), ("fix", "title:fix"))
        self.assertEqual(n("feat: x", "fix/y"), ("other", "title:feat"))
        self.assertEqual(n("修正換題時的錯誤", "JohnDoe/x"), ("fix", "title:word"))
        self.assertEqual(n("撤回滾輪接手", "JohnDoe/x"), ("revert", "title:word"))
        self.assertEqual(n("新功能", "revert-12-dev/x"), ("revert", "branch:revert-N"))
        self.assertEqual(n("新功能", "dev/hotfix/x"), ("fix", "branch:hotfix"))   # one user/ segment allowed
        self.assertEqual(n("新功能", "hotfix/x"), ("fix", "branch:hotfix"))
        self.assertEqual(n("Release 1.2.0", "staging"), ("other", "title:merge-or-release"))
        self.assertEqual(n("新增頁面", "dev/x"), ("unknown", "-"))
        self.assertEqual(n("iOS: fix login crash", "dev/x"), ("fix", "title:word"))     # area prefix, not a type
        self.assertEqual(n("Android: 新增頁面", "fix/x"), ("fix", "branch:fix"))

    def test_cites(self):
        key = f"{REPO}#1"
        self.assertTrue(report.cites("follow-up of #1.", key))
        self.assertTrue(report.cites(f"Reverts {REPO}#1", key))
        self.assertTrue(report.cites(f"https://github.com/{REPO}/pull/1", key))
        self.assertFalse(report.cites("see #10 and #21", key))
        self.assertFalse(report.cites("other/repo#1", key))
        self.assertTrue(report.cites("修正#1的邊界", key))
        self.assertFalse(report.cites("PR#1", key))
        self.assertFalse(report.cites("big" + REPO + "#1", key))

    def test_cli_escapes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, prs = Path(tmp) / "data.json", Path(tmp) / "prs.json"
            path.write_text(json.dumps(self.data), encoding="utf-8")
            prs.write_text(json.dumps(ESC_PRS), encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = report.main(["escapes", "--data", str(path), "--prs", str(prs), "--tz", "UTC", "--format", "json",
                                    "--window", ESC_WIN[0], "--author", "dev", "--as-of", "2031-01-25T00:00:00Z", "--fix-days", "14"])
            self.assertEqual(code, 0)
            tabs = {t["id"]: t for t in json.loads(out.getvalue())["windows"][0]["tables"]}
            self.assertEqual(tabs["summary"]["rows"][0]["with_fix"], 3)
            for argv in (["escapes", "--data", str(path)], ["escapes", "--data", str(path), "--prs", str(prs), "--fix-days", "0"]):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    report.main(argv)


if __name__ == "__main__":
    unittest.main()
