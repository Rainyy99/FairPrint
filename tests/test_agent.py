"""U5 tests — settlement guard, desk mechanics, autopsy derivation.

Engine mechanics are tested on small hand-built inputs (the ledger is
a machine; its gears are checked directly).  The liquidation check
and the full-cycle audit run on REAL data — see test_run_cycle.py.
"""

import unittest
from pathlib import Path

from fairprint import agent, autopsy, settlement, snapshots, velocity

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
VSNAP = snapshots.latest_snapshot(DATA_DIR / "raw", "velocity")


def verdict(desk, market_id, label, score=80.0, flags=(), fair=None):
    from fairprint.models import Verdict
    return Verdict(desk=desk, market_id=market_id, snapshot_id="T1",
                   score=score, label=label, bull_evidence=["x"],
                   bear_evidence=["y"], red_flags=list(flags),
                   fair_price=fair)


def fresh_ledger():
    return {"version": 1, "starting_balance": 10_000.0, "entries": []}


class TestWalkExit(unittest.TestCase):
    def test_full_cover_is_vwap(self):
        w = settlement.walk_exit(
            [{"price": 0.9, "size": 50}, {"price": 0.8, "size": 100}], 120)
        self.assertAlmostEqual(w["value"], (50 * 0.9 + 70 * 0.8) / 120)
        self.assertEqual(w["unfilled_units"], 0)

    def test_partial_fill_blends_worst_visible(self):
        w = settlement.walk_exit([{"price": 0.9, "size": 50}], 120)
        self.assertAlmostEqual(w["value"], (50 * 0.9 + 70 * 0.9) / 120)
        self.assertEqual(w["unfilled_units"], 70)

    def test_no_book_no_exit(self):
        w = settlement.walk_exit([], 10)
        self.assertIsNone(w["value"])
        self.assertIsNone(settlement.realisable_value(
            "perps", 100.0, {"levels": [], "size": 10}))


@unittest.skipIf(VSNAP is None, "no velocity snapshot yet")
class TestLiquidationPrintsReal(unittest.TestCase):
    def test_real_prints_grade_near_oracle(self):
        payloads = velocity.load_snapshot(VSNAP)
        idx = velocity.market_index_map(payloads["markets"])
        prints = velocity.liquidation_records(payloads["liquidations"], idx)
        findings = settlement.verify_liquidation_prints(prints, None)
        self.assertEqual(len(findings), len(prints))
        for f in findings:
            # the venue's own prints: fill vs its own oracle
            self.assertLess(abs(f["deviation_bps"]), 500, f)


class TestDeskMechanics(unittest.TestCase):
    def test_perps_open_and_flag_close(self):
        ledger = fresh_ledger()
        values = {"SOL-PERP": {
            "mark": 100.0, "minority_side": "short",
            "book": {"bids": [{"price": 99.0, "size": 50}],
                     "asks": [{"price": 101.0, "size": 50}]}}}
        out = agent.process_snapshot(
            ledger, [verdict("perps", "SOL-PERP", "LEANING", 80)], values)
        self.assertEqual([e["kind"] for e in out], ["OPEN"])
        self.assertEqual(out[0]["side"], "short")
        # next snapshot: the market crowds -> the desk leaves
        values["SOL-PERP"]["mark"] = 95.0
        out = agent.process_snapshot(
            ledger, [verdict("perps", "SOL-PERP", "CROWDED", 50,
                             flags=["One-sided crowd"])], values)
        self.assertEqual([e["kind"] for e in out], ["CLOSE"])
        self.assertEqual(out[0]["close_reason"], "red_flags")
        portfolio = agent.derive_portfolio(ledger)
        self.assertEqual(len(portfolio["closed"]), 1)

    def test_flags_block_perps_open(self):
        ledger = fresh_ledger()
        values = {"SOL-PERP": {
            "mark": 100.0, "minority_side": "short",
            "book": {"bids": [{"price": 99.0, "size": 50}],
                     "asks": [{"price": 101.0, "size": 50}]}}}
        out = agent.process_snapshot(
            ledger, [verdict("perps", "SOL-PERP", "LEANING", 90,
                             flags=["Funding extreme"])], values)
        self.assertEqual(out, [])

    def test_prediction_refusal_is_published(self):
        ledger = fresh_ledger()
        values = {"MKT": {
            "mid": 0.40, "print_price": 0.40, "fair_price": 0.60,
            "divergence_cents": 20.0, "rules_ambiguous": True,
            "book": {"bids": [{"price": 0.39, "size": 1000}],
                     "asks": [{"price": 0.41, "size": 1000}]},
            "settled_outcome": None, "settlement_status": None}}
        out = agent.process_snapshot(
            ledger, [verdict("prediction", "MKT", "UNRESOLVABLE", 20,
                             flags=["Unresolvable as written"])], values)
        self.assertEqual([e["kind"] for e in out], ["NOTE"])
        self.assertIn("refused", out[0]["note"])
        self.assertEqual(agent.derive_portfolio(ledger)["cash"], 10_000.0)

    def test_prediction_entry_walks_the_book(self):
        ledger = fresh_ledger()
        values = {"MKT": {
            "mid": 0.40, "print_price": 0.40, "fair_price": 0.60,
            "divergence_cents": 20.0, "rules_ambiguous": False,
            "book": {"bids": [{"price": 0.39, "size": 1000}],
                     "asks": [{"price": 0.41, "size": 100},
                              {"price": 0.50, "size": 1000}]},
            "settled_outcome": None, "settlement_status": None}}
        out = agent.process_snapshot(
            ledger, [verdict("prediction", "MKT", "MISPRICED", 70,
                             fair=0.60)], values)
        self.assertEqual([e["kind"] for e in out], ["OPEN"])
        # $41 buys 100 units @0.41; the remaining $59 buys 118 @0.50
        self.assertAlmostEqual(out[0]["units"], 218.0)
        self.assertAlmostEqual(out[0]["entry_price"], 100.0 / 218.0)
        self.assertGreater(out[0]["entry_price"], 0.41)

    def test_prediction_entry_needs_book_cover(self):
        ledger = fresh_ledger()
        values = {"MKT": {
            "mid": 0.40, "print_price": 0.40, "fair_price": 0.60,
            "divergence_cents": 20.0, "rules_ambiguous": False,
            "book": {"bids": [{"price": 0.39, "size": 1000}],
                     "asks": [{"price": 0.41, "size": 10}]},
            "settled_outcome": None, "settlement_status": None}}
        out = agent.process_snapshot(
            ledger, [verdict("prediction", "MKT", "MISPRICED", 70,
                             fair=0.60)], values)
        self.assertEqual(out, [])  # 10 shares cannot fill a $100 stake

    def test_insufficient_data_never_opens(self):
        # Regression (3 Dec desk bug): 99 real opens were placed on
        # INSUFFICIENT_DATA verdicts whose placeholder fair price sat
        # far from the mark.  The label gate must refuse them even
        # when a fair price and a fat edge are present.
        ledger = fresh_ledger()
        values = {"MKT": {
            "mid": 0.40, "print_price": 0.05, "fair_price": 0.40,
            "divergence_cents": 35.0, "rules_ambiguous": False,
            "book": {"bids": [{"price": 0.39, "size": 1000}],
                     "asks": [{"price": 0.41, "size": 1000}]},
            "settled_outcome": None, "settlement_status": None}}
        out = agent.process_snapshot(
            ledger, [verdict("prediction", "MKT", "INSUFFICIENT_DATA", 57,
                             fair=0.40)], values)
        self.assertEqual(out, [])
        self.assertEqual(agent.derive_portfolio(ledger)["cash"], 10_000.0)

    def test_flagged_mispriced_never_opens(self):
        # Every real MISPRICED verdict on 3 Dec carried a structural
        # flag (dust certainty, deviation clause, concentration) —
        # the zero-flags bar is what keeps the desk out of them.
        ledger = fresh_ledger()
        values = {"MKT": {
            "mid": 0.40, "print_price": 0.40, "fair_price": 0.60,
            "divergence_cents": 20.0, "rules_ambiguous": False,
            "book": {"bids": [{"price": 0.39, "size": 1000}],
                     "asks": [{"price": 0.41, "size": 1000}]},
            "settled_outcome": None, "settlement_status": None}}
        out = agent.process_snapshot(
            ledger, [verdict("prediction", "MKT", "MISPRICED", 53,
                             flags=["Dust-priced certainty"],
                             fair=0.60)], values)
        self.assertEqual(out, [])

    def test_insufficient_data_position_decays_closed(self):
        ledger = fresh_ledger()
        values = {"MKT": {
            "mid": 0.40, "print_price": 0.40, "fair_price": 0.60,
            "divergence_cents": 20.0, "rules_ambiguous": False,
            "book": {"bids": [{"price": 0.39, "size": 1000}],
                     "asks": [{"price": 0.41, "size": 1000}]},
            "settled_outcome": None, "settlement_status": None}}
        agent.process_snapshot(
            ledger, [verdict("prediction", "MKT", "MISPRICED", 70,
                             fair=0.60)], values)
        out = agent.process_snapshot(
            ledger, [verdict("prediction", "MKT", "INSUFFICIENT_DATA", 40)],
            values)
        self.assertEqual([e["kind"] for e in out], ["CLOSE"])
        self.assertEqual(out[0]["close_reason"], "verdict_decay")

    def test_prediction_open_and_settlement_close(self):
        ledger = fresh_ledger()
        values = {"MKT": {
            "mid": 0.40, "print_price": 0.40, "fair_price": 0.60,
            "divergence_cents": 20.0, "rules_ambiguous": False,
            "book": {"bids": [{"price": 0.39, "size": 1000}],
                     "asks": [{"price": 0.41, "size": 1000}]},
            "settled_outcome": None, "settlement_status": None}}
        out = agent.process_snapshot(
            ledger, [verdict("prediction", "MKT", "MISPRICED", 70,
                             fair=0.60)], values)
        self.assertEqual([e["kind"] for e in out], ["OPEN"])
        self.assertEqual(out[0]["side"], "yes")
        self.assertAlmostEqual(out[0]["entry_price"], 0.41)
        # settlement arrives: outcome 1 -> stake + profit
        values["MKT"]["settled_outcome"] = 1.0
        values["MKT"]["settlement_status"] = "clean"
        out = agent.process_snapshot(ledger, [], values)
        self.assertEqual([e["kind"] for e in out], ["CLOSE"])
        self.assertEqual(out[0]["close_reason"], "settlement")
        expected = (1.0 - 0.41) * (100.0 / 0.41)
        self.assertAlmostEqual(out[0]["pnl"], round(expected, 4))


class TestDeriveMatching(unittest.TestCase):
    def test_close_removes_the_open(self):
        ledger = fresh_ledger()
        agent.append_entry(ledger, "OPEN", desk="prediction",
                           market_id="M", stake=100.0, side="yes",
                           entry_price=0.5, units=200.0)
        agent.append_entry(ledger, "CLOSE", desk="prediction",
                           market_id="M", stake=100.0, pnl=10.0)
        pf = agent.derive_portfolio(ledger)
        self.assertEqual(pf["open_positions"], [])
        self.assertEqual(len(pf["closed"]), 1)
        self.assertAlmostEqual(pf["cash"], 10_010.0)
        self.assertEqual(pf["anomalies"], [])

    def test_unmatched_close_is_an_anomaly_and_moves_no_money(self):
        # the 3 Dec derive bug produced 154 of these in the real
        # ledger; the fixed replay must publish them, not pay them
        ledger = fresh_ledger()
        agent.append_entry(ledger, "CLOSE", desk="prediction",
                           market_id="GHOST", stake=100.0, pnl=-99.0)
        pf = agent.derive_portfolio(ledger)
        self.assertEqual(len(pf["anomalies"]), 1)
        self.assertAlmostEqual(pf["cash"], 10_000.0)
        self.assertAlmostEqual(pf["realised_pnl"], 0.0)
        self.assertEqual(pf["closed"], [])

    def test_reopen_after_close_is_a_new_position(self):
        ledger = fresh_ledger()
        for _ in range(2):
            agent.append_entry(ledger, "OPEN", desk="prediction",
                               market_id="M", stake=100.0, side="yes",
                               entry_price=0.5, units=200.0)
            agent.append_entry(ledger, "CLOSE", desk="prediction",
                               market_id="M", stake=100.0, pnl=-50.0)
        agent.append_entry(ledger, "OPEN", desk="prediction",
                           market_id="M", stake=100.0, side="yes",
                           entry_price=0.5, units=200.0)
        pf = agent.derive_portfolio(ledger)
        self.assertEqual(len(pf["open_positions"]), 1)
        self.assertEqual(len(pf["closed"]), 2)
        # 3 opens (-300), 2 matched closes (+50 each net of stake)
        self.assertAlmostEqual(pf["cash"], 10_000.0 - 300.0 + 100.0)


class TestAutopsyDerivation(unittest.TestCase):
    def test_resolved_with_history_files_autopsy(self):
        history = {"MKT": [{"desk": "prediction", "market_id": "MKT",
                            "snapshot_id": "T1", "label": "MISPRICED",
                            "fair_price": 0.6}]}
        settlements = {"MKT": {"status": "clean", "pascal_outcome": 1.0}}
        records = autopsy.derive_autopsies(history, settlements, {})
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].cause, "resolved")
        self.assertAlmostEqual(records[0].brier, (0.6 - 1.0) ** 2)

    def test_unwitnessed_resolution_files_nothing(self):
        records = autopsy.derive_autopsies(
            {}, {"MKT": {"status": "clean", "pascal_outcome": 1.0}}, {})
        self.assertEqual(records, [])

    def test_dispute_is_its_own_cause(self):
        history = {"MKT": [{"desk": "prediction", "market_id": "MKT",
                            "snapshot_id": "T1", "label": "TRUSTED",
                            "fair_price": 0.5}]}
        settlements = {"MKT": {"status": "disputed", "pascal_outcome": 0.0}}
        records = autopsy.derive_autopsies(history, settlements, {})
        self.assertEqual(records[0].cause, "disputed_settlement")

    def test_post_mortem_verdict_does_not_witness(self):
        # resolved 2026-12-03 10:00 UTC; our only verdict is from
        # 16:00 the same day -> the death was never witnessed live
        from datetime import datetime, timezone
        res_ms = int(datetime(2026, 12, 3, 10, 0,
                              tzinfo=timezone.utc).timestamp() * 1000)
        history = {"MKT": [{"desk": "prediction", "market_id": "MKT",
                            "snapshot_id": "20261203T160000Z",
                            "label": "PRICED-RIGHT", "fair_price": 0.9}]}
        settlements = {"MKT": {"status": "clean", "pascal_outcome": 1.0,
                               "resolution_ts_ms": res_ms}}
        records = autopsy.derive_autopsies(history, settlements, {})
        self.assertEqual(records, [])

    def test_grading_uses_last_pre_resolution_verdict(self):
        from datetime import datetime, timezone
        res_ms = int(datetime(2026, 12, 3, 10, 0,
                              tzinfo=timezone.utc).timestamp() * 1000)
        history = {"MKT": [
            {"desk": "prediction", "market_id": "MKT",
             "snapshot_id": "20261203T080000Z", "label": "MISPRICED",
             "fair_price": 0.6},
            {"desk": "prediction", "market_id": "MKT",
             "snapshot_id": "20261203T160000Z", "label": "PRICED-RIGHT",
             "fair_price": 0.99}]}
        settlements = {"MKT": {"status": "clean", "pascal_outcome": 1.0,
                               "resolution_ts_ms": res_ms}}
        records = autopsy.derive_autopsies(history, settlements, {})
        self.assertEqual(len(records), 1)
        self.assertAlmostEqual(records[0].brier, (0.6 - 1.0) ** 2)
        self.assertEqual(records[0].verdict_at_peak["fair_price"], 0.6)


if __name__ == "__main__":
    unittest.main()
