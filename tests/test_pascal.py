"""U2 tests — Pascal adapter, over the newest REAL snapshot.

Recomputations here are independent of the adapter's helpers (direct
field reads from the raw payloads).  Skips if no snapshot exists yet.
"""

import hashlib
import json
import unittest
from pathlib import Path

from fairprint import pascal, snapshots

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SNAP = snapshots.latest_snapshot(DATA_DIR / "raw", "pascal")


def raw(name):
    return json.loads((SNAP / f"{name}.json").read_text(encoding="utf-8"))


@unittest.skipIf(SNAP is None, "no pascal snapshot yet")
class TestPascalSnapshot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = raw("markets")
        cls.records = pascal.market_records(cls.payload)
        cls.by_symbol = {m["symbol"]: m for m in cls.records}
        cls.now_ms = int(cls.payload["server_time_ms"])

    def test_manifest_hashes_match_files(self):
        manifest = json.loads((SNAP / "manifest.json").read_text())
        self.assertEqual(manifest["venue"], "pascal")
        for fname, meta in manifest["files"].items():
            body = (SNAP / fname).read_bytes()
            self.assertEqual(hashlib.sha256(body).hexdigest(),
                             meta["sha256"], fname)

    def test_universe_size_and_parse(self):
        self.assertEqual(len(self.records),
                         len(self.payload["data"]))
        self.assertGreater(len(self.records), 4000)
        for m in self.records:
            self.assertTrue(m["symbol"])
            if m["mark_price"] is not None:
                self.assertGreaterEqual(m["mark_price"], 0.0)
                self.assertLessEqual(m["mark_price"], 1.0)

    def test_mid_and_book_flags_recomputed(self):
        raw_by_symbol = {m["symbol"]: m for m in self.payload["data"]}
        for sym, m in self.by_symbol.items():
            r = raw_by_symbol[sym]
            bid = float(r["best_bid"]) if r.get("best_bid") else None
            ask = float(r["best_ask"]) if r.get("best_ask") else None
            expect_book = bid is not None and ask is not None and 0 < bid < ask
            self.assertEqual(m["has_book"], expect_book, sym)
            if expect_book:
                self.assertAlmostEqual(m["mid"], (bid + ask) / 2, msg=sym)
                self.assertAlmostEqual(m["spread"], ask - bid, msg=sym)
            else:
                self.assertIsNone(m["mid"], sym)

    def test_shortlist_partition_is_total(self):
        shortlist, unscored = pascal.build_shortlist(self.records,
                                                     now_ms=self.now_ms)
        self.assertEqual(len(shortlist) + len(unscored), len(self.records))
        self.assertTrue(shortlist)
        for m in shortlist:
            self.assertTrue(m["has_book"], m["symbol"])
            live = ((m["open_interest"] or 0) > 0 or m["trades_24h"] > 0
                    or (m["expected_resolution_ts_ms"] is not None
                        and m["expected_resolution_ts_ms"]
                        <= self.now_ms + 30 * 86_400_000))
            self.assertTrue(live, m["symbol"])
        for u in unscored:
            self.assertTrue(u["reasons"], u["symbol"])

    def test_books_cover_shortlist(self):
        shortlist, _ = pascal.build_shortlist(self.records, now_ms=self.now_ms)
        books = raw("books")["data"]["books"]
        self.assertEqual(set(books.keys()),
                         {m["symbol"] for m in shortlist})
        for sym, book in books.items():
            depth = pascal.book_depth(raw("books"), sym)
            self.assertIsNotNone(depth, sym)
            raw_bids = book["bids"]
            if raw_bids and book["asks"]:
                self.assertAlmostEqual(
                    depth["mid"],
                    (float(raw_bids[0][0]) + float(book["asks"][0][0])) / 2,
                    msg=sym)

    def test_trades_only_for_traded_markets(self):
        trades = raw("trades")
        shortlist, _ = pascal.build_shortlist(self.records, now_ms=self.now_ms)
        expect = {m["symbol"] for m in shortlist if m["trades_24h"] > 0}
        self.assertEqual(set(trades.keys()), expect)
        for sym, payload in trades.items():
            rows = pascal.trade_records(trades, sym)
            raw_items = payload["data"]["items"]
            self.assertEqual(len(rows), len(raw_items), sym)
            for row in rows:
                self.assertIn(row["taker_side"], ("BID", "ASK"), sym)
                self.assertGreater(row["size"], 0, sym)

    def test_holder_concentration_bounds(self):
        holders = raw("top_holders")
        checked = 0
        both_sides = 0
        for sym in holders["data"]["holders"]:
            conc = pascal.holder_concentration(holders, sym)
            self.assertIsNotNone(conc, sym)
            present = []
            for side in ("longs", "shorts"):
                share = conc[side]["top1_share_of_listed"]
                if share is not None:
                    self.assertGreater(share, 0, sym)
                    self.assertLessEqual(share, 1.0, sym)
                    self.assertGreaterEqual(
                        conc[side]["top3_share_of_listed"], share, sym)
                    checked += 1
                    present.append(side)
            if len(present) == 2:
                both_sides += 1
        self.assertGreater(checked, 0)
        # the real snapshot has markets with holders on BOTH sides
        # (short sizes are negative as published — magnitudes must
        # still produce shares, never a silent None)
        self.assertGreater(both_sides, 0)

    def test_resolved_records_have_outcomes(self):
        rows = pascal.resolved_records(raw("resolved_24h"))
        raw_rows = raw("resolved_24h")["data"]
        self.assertEqual(len(rows), len(raw_rows))
        for r in rows:
            self.assertIn(r["resolution_price"], (0.0, 0.5, 1.0),
                          r["symbol"])
            self.assertIsNotNone(r["resolution_ts_ms"], r["symbol"])

    def test_rules_sample_present_and_nonempty(self):
        manifest = json.loads((SNAP / "manifest.json").read_text())
        sample = manifest["rules_sample"]
        self.assertTrue(sample)
        for sym, fname in sample.items():
            text = (SNAP / fname).read_text(encoding="utf-8")
            self.assertGreater(len(text), 200, sym)
            self.assertIn("settles", text.lower(), sym)


if __name__ == "__main__":
    unittest.main()
