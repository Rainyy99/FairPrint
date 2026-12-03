"""U4 tests — prediction scorer, rules screen, settlement verification.

All inputs are REAL: the stored Pascal snapshot, the stored mirror
snapshots (open + closed), and the rules cache populated from live
rules_urls.  Skips when the prep data is absent.
"""

import json
import unittest
from pathlib import Path

from fairprint import (mirror, pascal, rules_cache, scoring_prediction,
                       settlement, snapshots)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
PSNAP = snapshots.latest_snapshot(DATA_DIR / "raw", "pascal")
MSNAP = snapshots.latest_snapshot(DATA_DIR / "raw", "mirror")
CSNAP = snapshots.latest_snapshot(DATA_DIR / "raw", "mirror_closed")
CACHE = DATA_DIR / "rules_cache"

READY = PSNAP is not None and MSNAP is not None and CSNAP is not None \
    and (CACHE / "index.json").is_file()


@unittest.skipIf(not READY, "U4 prep data missing")
class TestPredictionScorer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = snapshots.load_json(PSNAP / "markets.json")
        cls.records = pascal.market_records(cls.payload)
        cls.by_symbol = {m["symbol"]: m for m in cls.records}
        cls.now_ms = int(cls.payload["server_time_ms"])
        cls.shortlist, _ = pascal.build_shortlist(cls.records,
                                                  now_ms=cls.now_ms)
        cls.books = snapshots.load_json(PSNAP / "books.json")
        cls.holders = snapshots.load_json(PSNAP / "top_holders.json")
        cls.mirrors = mirror.load_snapshot(MSNAP)
        cls.closed = snapshots.load_json(CSNAP / "closed.json")["normalised"]
        cls.screens = {}
        index = json.loads((CACHE / "index.json").read_text())
        for sym in index:
            screen, _ = rules_cache.screen_for(
                CACHE, sym, cls.by_symbol.get(sym, {}).get("rules_url")
                or index[sym]["rules_url"])
            cls.screens[sym] = screen

    def score(self, symbol, **kw):
        m = self.by_symbol[symbol]
        mrec = self.mirrors.get(m["condition_id"]) if m["condition_id"] else None
        return scoring_prediction.score_market(
            m, mrec, self.screens.get(symbol),
            pascal.book_depth(self.books, symbol),
            pascal.holder_concentration(self.holders, symbol),
            PSNAP.name, now_ms=self.now_ms,
            mirror_expected=mrec is not None, **kw)

    # ---------------------------------------------------------- fair price discipline
    def test_insufficient_data_carries_no_fair_price(self):
        # Regression (3 Dec desk bug): an INSUFFICIENT_DATA verdict
        # must not publish a fair price — the desk opened 99
        # positions against the placeholder mid before the gate was
        # fixed to require the MISPRICED label.
        found = 0
        for m in self.shortlist:
            v = self.score(m["symbol"])
            if v.label == "INSUFFICIENT_DATA":
                self.assertIsNone(v.fair_price, m["symbol"])
                self.assertIsNone(v.fair_price_basis, m["symbol"])
                found += 1
                if found >= 25:
                    break
        self.assertGreater(found, 0)

    # ---------------------------------------------------------- rules screen
    def test_screen_covers_cached_rules(self):
        self.assertGreater(len(self.screens), 50)
        for sym, s in self.screens.items():
            self.assertIn("ambiguous", s, sym)
            if sym in self.by_symbol:
                self.assertEqual(s["condition_id"],
                                 self.by_symbol[sym]["condition_id"], sym)

    def test_screen_real_templates_pass(self):
        # Pascal's three real templates (sampled live) all state their
        # settlement values and name a source — none may screen as
        # ambiguous.  If a template changes, this test is the alarm.
        for sym in ("FED_DECISION_26DEC.HIKE_25BPS",
                    "AAPL_HIT_26DEC.HIGH360",
                    "PGL_26DEC03_VITAST_TT.2"):
            if sym in self.screens:
                s = self.screens[sym]
                self.assertFalse(s["ambiguous"], (sym, s["notes"]))
                self.assertTrue(s["settlement_values_stated"], sym)
                self.assertTrue(s["named_source"], sym)
                self.assertTrue(s["deviation_clause"], sym)

    def test_screen_negative_control(self):
        # Parser control: a text that states settlement values but
        # never identifies who decides MUST screen ambiguous — the
        # screen is a veto, not a rubber stamp.
        text = ("# Some event by Friday\n\n"
                "This market settles to `1` if the thing happens. "
                "Otherwise it settles to `0`. The outcome will be "
                "announced in due course.\n")
        s = scoring_prediction.screen_rules(text)
        self.assertTrue(s["settlement_values_stated"])
        self.assertFalse(s["named_source"])
        self.assertTrue(s["ambiguous"])
        # and a text missing settlement values is ambiguous too
        s2 = scoring_prediction.screen_rules(
            "The resolution source for this market is Pyth. "
            "The market resolves somehow.")
        self.assertTrue(s2["ambiguous"])

    # --------------------------------------------------------------- scoring
    def test_fed_concentration_flag(self):
        v = self.score("FED_DECISION_26DEC.HIKE_25BPS")
        self.assertTrue(any(f.startswith("Concentrated OI")
                            for f in v.red_flags), v.red_flags)
        self.assertEqual(v.label, "UNTRUSTWORTHY-SETTLEMENT")
        self.assertLessEqual(v.score, 45.0)
        # the price itself agrees with the mirror — both facts print
        self.assertTrue(any("within" in e and "mirror" in e
                            for e in v.bull_evidence), v.bull_evidence)
        self.assertEqual(v.fair_price_basis, "polymarket_mirror")

    def test_all_shortlist_verdicts_wellformed(self):
        labels = set()
        for m in self.shortlist:
            v = self.score(m["symbol"])
            self.assertIn(v.label, ("TRUSTED", "PRICED-RIGHT", "MISPRICED",
                                    "UNRESOLVABLE", "UNTRUSTWORTHY-SETTLEMENT",
                                    "INSUFFICIENT_DATA"), m["symbol"])
            self.assertTrue(v.bull_evidence or v.bear_evidence, m["symbol"])
            self.assertGreaterEqual(v.score, 0)
            self.assertLessEqual(v.score, 100)
            if v.red_flags:
                self.assertLessEqual(v.score, 65.0, m["symbol"])
            labels.add(v.label)
        # the real universe must exercise more than one class
        self.assertGreater(len(labels), 1)

    def test_deterministic_rescore(self):
        a = self.score("NETANYAHU_OUT_BY.26DEC31")
        b = self.score("NETANYAHU_OUT_BY.26DEC31")
        self.assertEqual(a.to_dict(), b.to_dict())

    # ------------------------------------------------- settlement verification
    def test_settlement_verification_over_real_resolved(self):
        resolved = pascal.resolved_records(
            snapshots.load_json(PSNAP / "resolved_24h.json"))
        self.assertTrue(resolved)
        statuses = {}
        verified = 0
        for r in resolved:
            mrec = self.closed.get(r["condition_id"]) if r["condition_id"] else None
            mirror_outcome = mrec["resolved_outcome"] if mrec else None
            result = settlement.verify_prediction_settlement(
                r["symbol"], r["resolution_price"],
                self.screens.get(r["symbol"]), mirror_outcome)
            statuses[result["status"]] = statuses.get(result["status"], 0) + 1
            if result["status"] == "clean":
                verified += 1
                self.assertEqual(r["resolution_price"], mirror_outcome)
            elif result["status"] == "disputed":
                self.assertNotEqual(r["resolution_price"], mirror_outcome)
        # the real 24h window must contain at least one fully
        # cross-checked settlement — the module is wired, not decorative
        self.assertGreater(verified, 0, statuses)


if __name__ == "__main__":
    unittest.main()
