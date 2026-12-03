"""U3 tests — perps scorer over the newest REAL velocity snapshot."""

import json
import unittest
from pathlib import Path

from fairprint import scoring_perps, snapshots, velocity

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SNAP = snapshots.latest_snapshot(DATA_DIR / "raw", "velocity")


@unittest.skipIf(SNAP is None, "no velocity snapshot yet")
class TestPerpsScorer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payloads = velocity.load_snapshot(SNAP)
        cls.verdicts = scoring_perps.score_snapshot(cls.payloads, SNAP.name)
        cls.by_symbol = {v.market_id: v for v in cls.verdicts}

    def test_five_verdicts_valid_classes(self):
        self.assertEqual(len(self.verdicts), 5)
        for v in self.verdicts:
            self.assertEqual(v.desk, "perps")
            self.assertIn(v.label, ("BALANCED", "LEANING", "CROWDED", "FRAGILE"))
            self.assertGreaterEqual(v.score, 0)
            self.assertLessEqual(v.score, 100)
            self.assertEqual(v.snapshot_id, SNAP.name)
            self.assertIsNone(v.fair_price)

    def test_two_sided_evidence_on_every_verdict(self):
        # bureau doctrine: no verdict is one-sided
        for v in self.verdicts:
            self.assertTrue(v.bull_evidence, v.market_id)
            self.assertTrue(v.bear_evidence, v.market_id)
            for flag in v.red_flags:
                self.assertIn(flag, v.bear_evidence, v.market_id)

    def test_eth_one_sided_crowd_flag_fires(self):
        # independently recomputed from the raw payload
        raw_m = next(m for m in self.payloads["markets"]["markets"]
                     if m["symbol"] == "ETH-PERP")
        lo = float(raw_m["openInterest"]["long"])
        sh = abs(float(raw_m["openInterest"]["short"]))
        asym = abs(lo - sh) / (lo + sh)
        self.assertGreater(asym, scoring_perps.OI_ASYMMETRY_FLAG)
        v = self.by_symbol["ETH-PERP"]
        self.assertTrue(any("One-sided crowd" in f for f in v.red_flags),
                        v.red_flags)
        self.assertIn(v.label, ("CROWDED", "FRAGILE"))

    def test_zec_stale_print_evidence(self):
        raw_m = next(m for m in self.payloads["markets"]["markets"]
                     if m["symbol"] == "ZEC-PERP")
        self.assertEqual(float(raw_m["quoteVolume"]), 0.0)
        v = self.by_symbol["ZEC-PERP"]
        self.assertTrue(any("No trades at all" in e
                            for e in v.bear_evidence), v.bear_evidence)

    def test_funding_uses_settled_records_not_stats(self):
        # SOL's settled series is negative at the end while the stats
        # print is positive: the disagreement must be published, and
        # no funding-extreme flag may be derived from the stats print.
        v = self.by_symbol["SOL-PERP"]
        self.assertTrue(any("funding prints disagree" in e
                            for e in v.bear_evidence), v.bear_evidence)

    def test_deterministic_rescore(self):
        again = scoring_perps.score_snapshot(self.payloads, SNAP.name)
        self.assertEqual([v.to_dict() for v in again],
                         [v.to_dict() for v in self.verdicts])


if __name__ == "__main__":
    unittest.main()
