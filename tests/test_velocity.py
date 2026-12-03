"""U1 tests — Velocity adapter, over the newest REAL snapshot.

These tests read the raw payloads stored under data/raw/velocity/ and
recompute the adapter's normalised values with independent code paths
(direct json field reads), so a normaliser bug cannot hide behind its
own helper.  If no snapshot exists yet the module skips — run one cycle
fetch first (fairprint.velocity.fetch_snapshot).
"""

import hashlib
import json
import unittest
from pathlib import Path

from fairprint import snapshots, velocity

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SNAP = snapshots.latest_snapshot(DATA_DIR / "raw", "velocity")


def raw(name):
    return json.loads((SNAP / f"{name}.json").read_text(encoding="utf-8"))


@unittest.skipIf(SNAP is None, "no velocity snapshot yet")
class TestVelocitySnapshot(unittest.TestCase):
    def test_manifest_hashes_match_files(self):
        manifest = json.loads((SNAP / "manifest.json").read_text())
        self.assertEqual(manifest["venue"], "velocity")
        for fname, meta in manifest["files"].items():
            body = (SNAP / fname).read_bytes()
            digest = hashlib.sha256(body).hexdigest()
            # files are written with sorted keys + indent; the manifest
            # hash is over the exact text written
            self.assertEqual(digest, meta["sha256"], fname)

    def test_five_perps_with_expected_symbols(self):
        perps = velocity.perp_markets(raw("markets"))
        self.assertEqual(sorted(m["symbol"] for m in perps),
                         sorted(velocity.PERP_SYMBOLS))
        for m in perps:
            self.assertEqual(m["status"], "active")

    def test_market_numbers_recomputed_from_raw(self):
        raw_markets = {m["symbol"]: m for m in raw("markets")["markets"]
                       if m["marketType"] == "perp"}
        for m in velocity.perp_markets(raw("markets")):
            r = raw_markets[m["symbol"]]
            self.assertAlmostEqual(m["mark_price"], float(r["markPrice"]))
            self.assertAlmostEqual(m["oracle_price"], float(r["oraclePrice"]))
            self.assertAlmostEqual(m["oi_long"],
                                   float(r["openInterest"]["long"]))
            # venue publishes short OI negative; adapter must keep it
            self.assertAlmostEqual(m["oi_short"],
                                   float(r["openInterest"]["short"]))
            self.assertAlmostEqual(m["oi_short_abs"],
                                   abs(float(r["openInterest"]["short"])))

    def test_funding_series_ascending_and_complete(self):
        for symbol in velocity.PERP_SYMBOLS:
            series = velocity.funding_series(raw(f"funding_{symbol}"))
            self.assertGreaterEqual(len(series), 72, symbol)  # 4 pages
            ts = [r["ts"] for r in series]
            self.assertEqual(ts, sorted(ts), symbol)
            for r in series:
                self.assertIsNotNone(r["funding_rate"], symbol)

    def test_candles_100_ascending(self):
        for symbol in velocity.PERP_SYMBOLS:
            series = velocity.candle_series(raw(f"candles_{symbol}"))
            self.assertEqual(len(series), 100, symbol)
            ts = [r["ts"] for r in series]
            self.assertEqual(ts, sorted(ts), symbol)
            for c in series:
                self.assertGreaterEqual(c["fill_high"], c["fill_low"])

    def test_trades_have_real_directions(self):
        for symbol in velocity.PERP_SYMBOLS:
            raw_recs = {r["txSig"]: r
                        for r in raw(f"trades_{symbol}")["records"]}
            flow = velocity.trade_flow(raw(f"trades_{symbol}"))
            self.assertTrue(flow, symbol)
            for t in flow:
                self.assertGreater(t["base_filled"], 0)
                r = raw_recs[t["tx_sig"]]
                published = r.get("takerOrderDirection") or None
                # the published field is carried faithfully, never filled in
                self.assertEqual(t["taker_direction"], published, symbol)
                if published is not None:
                    self.assertEqual(t["flow_side"], published, symbol)
                    self.assertFalse(t["flow_side_inferred"], symbol)
                else:
                    # blank only happens on vAMM fills in the real data;
                    # the derived side must be the AMM's opposite
                    self.assertEqual(r.get("actionExplanation"),
                                     "orderFilledWithAmm", symbol)
                    self.assertTrue(t["flow_side_inferred"], symbol)
                    self.assertEqual(
                        t["flow_side"],
                        "short" if r["makerOrderDirection"] == "long"
                        else "long", symbol)

    def test_book_scaling_cross_checked_against_stats(self):
        # The DLOB book is scaled x1e6; its mark must land within 2% of
        # the /stats/markets mark fetched in the same snapshot.
        stats = {m["symbol"]: m
                 for m in velocity.perp_markets(raw("markets"))}
        for symbol in velocity.PERP_SYMBOLS:
            book = velocity.book_levels(raw(f"book_{symbol}"))
            self.assertIsNotNone(book["mark_price"], symbol)
            drift = abs(book["mark_price"] - stats[symbol]["mark_price"])
            self.assertLess(drift / stats[symbol]["mark_price"], 0.02,
                            symbol)
            self.assertTrue(book["bids"] and book["asks"], symbol)
            self.assertGreater(book["bids"][0]["price"],
                               book["bids"][-1]["price"], symbol)
            self.assertLess(book["asks"][0]["price"],
                            book["asks"][-1]["price"], symbol)
            self.assertLess(book["bids"][0]["price"],
                            book["asks"][0]["price"], symbol)

    def test_book_depth_band_honesty(self):
        for symbol in velocity.PERP_SYMBOLS:
            book = velocity.book_levels(raw(f"book_{symbol}"))
            d1 = velocity.book_depth(book, 0.01)
            d2 = velocity.book_depth(book, 0.02)
            self.assertIsNotNone(d1["bid_quote"], symbol)
            # a wider band can never hold less depth
            self.assertGreaterEqual(d2["bid_quote"], d1["bid_quote"], symbol)
            self.assertGreaterEqual(d2["ask_quote"], d1["ask_quote"], symbol)

    def test_book_source_split_is_vamm_dominated(self):
        # Real-data property (audit, 3 Dec 2026): the visible book is
        # the venue's own vAMM curve; resting dlob orders are ~zero.
        # If this ever flips, the scorer's caveat wording must be
        # revisited — the test exists to make that day loud.
        book = velocity.book_levels(raw("book_SOL-PERP"))
        for lv in book["bids"] + book["asks"]:
            self.assertIn("vamm_size", lv)
            self.assertIn("dlob_size", lv)
            self.assertAlmostEqual(lv["vamm_size"] + lv["dlob_size"],
                                   lv["size"], places=6)
        d = velocity.book_depth(book, 0.02)
        self.assertGreater(d["bid_vamm_share"], 0.9)
        self.assertGreater(d["ask_vamm_share"], 0.9)

    def test_liquidations_joined_to_perp_symbols(self):
        idx = velocity.market_index_map(raw("markets"))
        rows = velocity.liquidation_records(raw("liquidations"), idx)
        self.assertTrue(rows)
        for r in rows:
            self.assertIn(r["market_id"], velocity.PERP_SYMBOLS)
            self.assertIsNotNone(r["oracle_price"])
        # the raw payload mixes types; perp-only filter must be strict
        raw_types = {r["liquidationType"] for r in raw("liquidations")["records"]}
        self.assertIn("liquidatePerp", raw_types)


if __name__ == "__main__":
    unittest.main()
