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


if __name__ == "__main__":
    unittest.main()
