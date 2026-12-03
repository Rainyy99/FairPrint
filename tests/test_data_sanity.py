"""Data-sanity gate + real-data matrix over the REAL exports.

Runs over site/api/ as the last step of every cycle (TailScope's
gate, re-derived for FairPrint's fields):

- index counts equal independent recounts of the verdict files;
- no duplicate market per desk on the wire;
- every verdict carries its snapshot citation and two-sided evidence;
- agent.json cash equals an independent ledger replay;
- the matrix renders EVERY exported verdict / position / autopsy
  through the same field accesses the site performs, and counts the
  renders — a field the page needs but the export lacks fails here,
  not on the owner's phone.
"""

import json
import re
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = ROOT / "site" / "api"
DATA = ROOT / "data"


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


@unittest.skipIf(not (API / "index.json").is_file(), "no export yet")
class TestSanityGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = load(API / "index.json")
        cls.verdicts = {}
        for path in sorted((API / "verdicts").glob("*.json")):
            cls.verdicts[path.stem] = load(path)

    def test_index_counts_match_files(self):
        perps = Counter(v["label"] for v in self.verdicts.values()
                        if v["desk"] == "perps")
        pred = Counter(v["label"] for v in self.verdicts.values()
                       if v["desk"] == "prediction")
        self.assertEqual(dict(perps), self.index["desks"]["perps"]["labels"])
        self.assertEqual(dict(pred), self.index["desks"]["prediction"]["labels"])
        self.assertEqual(sum(perps.values()),
                         self.index["desks"]["perps"]["markets"])
        self.assertEqual(sum(pred.values()),
                         self.index["desks"]["prediction"]["scored"])

    def test_no_duplicate_market_per_desk(self):
        seen = Counter((v["desk"], v["market_id"])
                       for v in self.verdicts.values())
        for key, n in seen.items():
            self.assertEqual(n, 1, key)

    def test_every_verdict_cites_snapshot_and_is_two_sided(self):
        for mid, v in self.verdicts.items():
            self.assertEqual(v["snapshot_id"], self.index["snapshot_id"], mid)
            self.assertTrue(v["bull_evidence"] or v["bear_evidence"], mid)
            self.assertGreaterEqual(v["score"], 0, mid)
            self.assertLessEqual(v["score"], 100, mid)
            # The flag cap is the PREDICTION scorer's documented rule
            # (scoring_prediction.py: "any flag <= 65").  The perps
            # scorer has no cap by design — its label carries the
            # verdict (a flagged market is CROWDED/FRAGILE, and the
            # desk's zero-flags bar is enforced in test_agent).
            if v["desk"] == "prediction" and v["red_flags"]:
                self.assertLessEqual(v["score"], 65.0, mid)

    def test_agent_cash_matches_independent_replay(self):
        # independent MATCHED replay: a close removes the most recent
        # unmatched open of its market; unmatched closes are
        # anomalies and move no money (the 3 Dec derive bug made 154
        # of them — the gate encodes the correct semantics itself,
        # it does not trust the engine's derivation)
        ledger = load(DATA / "agent" / "ledger.json")
        cash = float(ledger["starting_balance"])
        stack = {}
        anomalies = 0
        for e in ledger["entries"]:
            if e["kind"] == "OPEN":
                cash -= float(e["stake"])
                stack.setdefault(e["market_id"], []).append(e)
            elif e["kind"] == "CLOSE":
                open_stack = stack.get(e["market_id"]) or []
                if not open_stack:
                    anomalies += 1
                    continue
                open_stack.pop()
                cash += float(e["stake"]) + float(e.get("pnl", 0.0))
            elif e["kind"] == "CORRECTION":
                cash += float(e.get("pnl_delta", 0.0))
        exported = load(API / "agent.json")
        self.assertAlmostEqual(cash, exported["cash"], places=6)
        self.assertEqual(exported["entries_total"], len(ledger["entries"]))
        self.assertEqual(len(exported.get("anomalies") or []), anomalies)
        truly_open = sum(len(s) for s in stack.values())
        self.assertEqual(len(exported["open_positions"]), truly_open)

    def test_universe_partition_is_total(self):
        unscored = load(API / "unscored.json")
        self.assertEqual(unscored["count"], len(unscored["markets"]))
        self.assertEqual(unscored["count"],
                         self.index["desks"]["prediction"]["unscored"])
        scored_ids = {v["market_id"] for v in self.verdicts.values()
                      if v["desk"] == "prediction"}
        unscored_ids = {m["symbol"] for m in unscored["markets"]}
        self.assertFalse(scored_ids & unscored_ids)


@unittest.skipIf(not (API / "index.json").is_file(), "no export yet")
class TestRealDataMatrix(unittest.TestCase):
    """Render every exported item the way the site does; count them."""

    def test_render_every_verdict(self):
        rendered = 0
        for path in sorted((API / "verdicts").glob("*.json")):
            v = load(path)
            # the exact field accesses site/assets/app.js performs
            text = (f"{v['market_id']} — {v['label']} · score {v['score']} "
                    f"· snapshot {v['snapshot_id']} · "
                    f"for: {len(v['bull_evidence'])} · "
                    f"against: {len(v['bear_evidence'])} · "
                    f"flags: {len(v['red_flags'])}")
            self.assertTrue(text)
            rendered += 1
        self.assertEqual(rendered, len(list((API / 'verdicts').glob('*.json'))))
        self.assertGreater(rendered, 1000)  # the full shortlist + perps

    def test_render_every_position_and_autopsy(self):
        agent_data = load(API / "agent.json")
        for p in agent_data["open_positions"]:
            self.assertIn("entry_price", p)
            self.assertIn("side", p)
        autopsy = load(API / "autopsy.json")
        self.assertEqual(autopsy["count"], len(autopsy["records"]))
        for r in autopsy["records"]:
            self.assertIn("cause", r)
            self.assertIsNotNone(r.get("verdict_at_birth"), r["market_id"])

    def test_calibration_board_honesty(self):
        cal = load(API / "calibration.json")
        self.assertEqual(cal["prediction"]["n"],
                         len(cal["prediction"]["graded"]))
        if cal["prediction"]["n"] == 0:
            self.assertIsNone(cal["prediction"]["mean_brier"])
        counts = cal["perps_crowding"]["counts"]
        self.assertEqual(sum(counts.values()),
                         len(cal["perps_crowding"]["graded"]))

    def test_history_exists_for_every_verdict(self):
        for path in (API / "verdicts").glob("*.json"):
            hist = API / "history" / path.name
            self.assertTrue(hist.is_file(), path.name)
            payload = load(hist)
            self.assertTrue(payload["verdicts"], path.name)


SITE = ROOT / "site"
DOCS = ROOT / "docs"
PROD_PAGES = ["index.html", "perps.html", "prediction.html", "desk.html",
              "settlements.html", "calibration.html", "api.html"]
SECTION_LINKS = ["perps.html", "prediction.html", "desk.html",
                 "settlements.html", "calibration.html", "api.html"]


@unittest.skipIf(not (API / "index.json").is_file(), "no export yet")
class TestProductionSite(unittest.TestCase):
    """The multi-page production site, guarded the way it is built:
    every page renders from the exports through the same field
    accesses site/assets/app.js performs; the home page carries no
    TailScope device (wording, layout furniture, or section order);
    docs/ is a byte-identical publish copy of the pages + assets."""

    @classmethod
    def setUpClass(cls):
        cls.index = load(API / "index.json")
        cls.wire = load(API / "wire.json")
        cls.agent = load(API / "agent.json")
        cls.calibration = load(API / "calibration.json")
        cls.autopsy = load(API / "autopsy.json")
        cls.unscored = load(API / "unscored.json")
        cls.pages = {}
        for name in PROD_PAGES:
            path = SITE / name
            if path.is_file():
                cls.pages[name] = path.read_text(encoding="utf-8")
        cls.app_js = (SITE / "assets" / "app.js").read_text(encoding="utf-8")

    # ---- structure -----------------------------------------------------

    def test_all_pages_exist_with_nav(self):
        for name in PROD_PAGES:
            self.assertIn(name, self.pages, f"{name} missing")
            html = self.pages[name]
            self.assertIn('class="nav"', html, name)
            self.assertIn('href="index.html"', html, name)  # wordmark
            for link in SECTION_LINKS:
                self.assertIn(f'href="{link}"', html, f"{name} -> {link}")
            self.assertIn('href="assets/style.css"', html, name)
            self.assertIn('src="assets/app.js"', html, name)

    def test_exactly_one_active_nav_state_per_section_page(self):
        for name in PROD_PAGES:
            currents = self.pages[name].count('aria-current="page"')
            if name == "index.html":
                self.assertEqual(currents, 0, name)
            else:
                self.assertEqual(currents, 1, name)
                self.assertIn(f'href="{name}" class="active" '
                              f'aria-current="page"', self.pages[name], name)

    def test_no_tailscope_dna_on_production_pages(self):
        # The owner's absolute constraint: the home page (and, by
        # construction, every production page + the shared assets)
        # shares nothing with TailScope — no tape/ticker band, no
        # nameplate/dateline, no drop cap, no "Explore verdicts"
        # ticket, no edition index, no Standing Orders.
        forbidden = ["ticker", "tape band", "dateline", "nameplate",
                     "drop-cap", "drop cap", "Inside this edition",
                     "Standing Orders", "Explore verdicts",
                     "The Wire", "The Morgue", "edition"]
        targets = dict(self.pages)
        targets["assets/app.js"] = self.app_js
        targets["assets/style.css"] = (SITE / "assets" / "style.css") \
            .read_text(encoding="utf-8")
        for name, text in targets.items():
            for phrase in forbidden:
                self.assertNotIn(phrase, text, f"{phrase!r} in {name}")

    def test_no_placeholders_or_scaffold_left(self):
        for name, html in self.pages.items():
            for junk in ("TODO", "SCAFFOLD", "Lorem", "lorem"):
                self.assertNotIn(junk, html, f"{junk} in {name}")
        for junk in ("TODO", "SCAFFOLD"):
            self.assertNotIn(junk, self.app_js)

    def test_docs_is_byte_identical_publish_copy(self):
        for name in PROD_PAGES + ["assets/style.css", "assets/app.js"]:
            site_file = SITE / name
            docs_file = DOCS / name
            self.assertTrue(docs_file.is_file(), f"docs/{name} missing")
            self.assertEqual(site_file.read_bytes(), docs_file.read_bytes(),
                             f"docs/{name} differs from site/{name}")
        for top in ("index.json", "wire.json", "agent.json",
                    "autopsy.json", "calibration.json", "unscored.json"):
            self.assertEqual((API / top).read_bytes(),
                             (DOCS / "api" / top).read_bytes(), top)
        for sub in ("verdicts", "history"):
            self.assertEqual(len(list((API / sub).glob("*.json"))),
                             len(list((DOCS / "api" / sub).glob("*.json"))),
                             sub)

    # ---- per-page render matrix (mirrors app.js accesses) --------------

    def test_home_matrix(self):
        perps = self.index["desks"]["perps"]
        pred = self.index["desks"]["prediction"]
        total = perps["markets"] + pred["scored"]
        self.assertGreater(total, 2000)
        self.assertEqual(total, len(list((API / "verdicts").glob("*.json"))))
        desk = self.index["desk"]
        # the desk figures the home stats render must agree with agent.json
        self.assertAlmostEqual(desk["equity"], self.agent["equity"], places=6)
        self.assertAlmostEqual(desk["cash"], self.agent["cash"], places=6)
        self.assertNotEqual(desk["equity"], 0)  # not zero-collapsed
        self.assertEqual(desk["open"], len(self.agent["open_positions"]))
        self.assertEqual(self.index["calibration"]["prediction_n"],
                         self.calibration["prediction"]["n"])
        # the disputed funding print the hero panel extracts
        found = None
        for v in self.wire["perps"]:
            for line in v["bear_evidence"]:
                m = re.search(r"settled records say (-?[\d.]+)/h while "
                              r"/stats/markets prints ([+-]?[\d.]+)", line)
                if m:
                    found = (v["market_id"], float(m.group(1)),
                             float(m.group(2)))
        self.assertIsNotNone(found, "hero panel would have no disputed print")
        _, settled, stats = found
        self.assertLess(settled * stats, 0, "the two prints must disagree in sign")

    def test_perps_matrix(self):
        self.assertTrue(self.index["desks"]["perps"]["venue_disclosure"])
        rendered = 0
        for v in self.wire["perps"]:
            text = (f"{v['market_id']} — {v['label']} · {v['score']} · "
                    f"{v['data_timestamp']} · for {len(v['bull_evidence'])} "
                    f"· against {len(v['bear_evidence'])} "
                    f"· flags {len(v['red_flags'])}")
            self.assertTrue(text)
            rendered += 1
        self.assertEqual(rendered, self.index["desks"]["perps"]["markets"])

    def test_prediction_matrix(self):
        pred = self.index["desks"]["prediction"]
        self.assertEqual(sum(pred["labels"].values()), pred["scored"])
        rendered = 0
        for v in self.wire["prediction_highlights"]:
            _ = (v["market_id"], v["label"], v["score"],
                 v["bull_evidence"], v["bear_evidence"], v["red_flags"],
                 v["fair_price"], v["fair_price_basis"],
                 v["divergence_cents"])
            rs = v["rules_screen"]
            if rs is not None:
                for key in ("named_source", "settlement_values_stated",
                            "deviation_clause", "fallback_stated",
                            "half_settlement_stated", "ambiguous",
                            "rules_changed_since_birth", "notes"):
                    self.assertIn(key, rs, v["market_id"])
            rendered += 1
        self.assertEqual(rendered, len(self.wire["prediction_highlights"]))
        self.assertGreater(rendered, 0)
        # the unscored block the page renders: every market has a reason
        self.assertEqual(self.unscored["count"],
                         len(self.unscored["markets"]))
        for m in self.unscored["markets"]:
            self.assertTrue(m["reasons"], m["symbol"])
            self.assertTrue(m["symbol"])

    def test_desk_matrix(self):
        a = self.agent
        self.assertEqual(a["starting_balance"], 10000.0)
        for p in a["open_positions"]:
            _ = (p["market_id"], p["desk"], p["side"], p["entry_price"],
                 p["mark"], p["stake"], p["unrealised_pnl"])
        for p in a["closed_positions"]:
            _ = (p["market_id"], p["desk"], p["close_reason"],
                 p["print_price"], p["exit_price"], p["stake"], p["pnl"])
        self.assertTrue(a["notes"], "the audit note must be on the desk page")
        self.assertTrue(any("AUDIT NOTE" in n["note"] for n in a["notes"]))
        self.assertGreater(len(a["anomalies"]), 0)
        self.assertTrue(a["marks_freshness"]["note"])

    def test_settlements_matrix(self):
        entries = self.index["settlements_this_cycle"]
        self.assertGreater(len(entries), 0)
        for market, status in entries.items():
            self.assertTrue(market)
            self.assertEqual(status, "clean", market)
        self.assertEqual(self.autopsy["count"],
                         len(self.autopsy["records"]))
        self.assertEqual(self.index["autopsies"], self.autopsy["count"])

    def test_calibration_matrix(self):
        c = self.calibration
        self.assertAlmostEqual(c["desk_realised_pnl"],
                               self.agent["realised_pnl"], places=6)
        self.assertTrue(c["note"])
        counts = c["perps_crowding"]["counts"]
        self.assertEqual(counts["hit"] + counts["miss"] + counts["pending"],
                         len(c["perps_crowding"]["graded"]))
        for g in c["perps_crowding"]["graded"]:
            _ = (g["market_id"], g["label"], g["snapshot_id"], g["outcome"])

    def test_api_page_matrix(self):
        for top in ("index.json", "wire.json", "agent.json",
                    "autopsy.json", "calibration.json", "unscored.json"):
            self.assertTrue((API / top).is_file(), top)
        total = (self.index["desks"]["perps"]["markets"]
                 + self.index["desks"]["prediction"]["scored"])
        self.assertEqual(len(list((API / "verdicts").glob("*.json"))), total)
        self.assertEqual(len(list((API / "history").glob("*.json"))), total)


if __name__ == "__main__":
    unittest.main()
