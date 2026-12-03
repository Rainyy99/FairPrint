"""U6 tests — calibration computations (pure functions, settled facts)."""

import unittest

from fairprint import calibration


class TestBrier(unittest.TestCase):
    def test_brier_bounds(self):
        self.assertEqual(calibration.brier_score(1.0, 1.0), 0.0)
        self.assertEqual(calibration.brier_score(0.0, 1.0), 1.0)
        self.assertAlmostEqual(calibration.brier_score(0.5, 1.0), 0.25)

    def test_empty_board_is_honest(self):
        table = calibration.calibration_table([])
        self.assertEqual(table["n"], 0)
        self.assertIsNone(table["mean_brier"])
        self.assertEqual(table["buckets"], [])

    def test_table_buckets_and_mean(self):
        graded = [
            {"market_id": "A", "fair_price": 0.9, "outcome": 1.0,
             "snapshot_id": "T1", "basis": "x"},
            {"market_id": "B", "fair_price": 0.1, "outcome": 0.0,
             "snapshot_id": "T1", "basis": "x"},
        ]
        table = calibration.calibration_table(graded)
        self.assertEqual(table["n"], 2)
        self.assertAlmostEqual(table["mean_brier"], 0.01)
        by_bucket = {b["bucket"]: b for b in table["buckets"]}
        self.assertEqual(by_bucket["0.9-1.0"]["realised_frequency"], 1.0)
        self.assertEqual(by_bucket["0.1-0.2"]["realised_frequency"], 0.0)

    def test_ungraded_rows_are_dropped(self):
        table = calibration.calibration_table(
            [{"market_id": "A", "fair_price": None, "outcome": 1.0}])
        self.assertEqual(table["n"], 0)


class TestCrowdingCalibration(unittest.TestCase):
    def test_pending_inside_window(self):
        history = {"SOL-PERP": [{"desk": "perps", "market_id": "SOL-PERP",
                                 "snapshot_id": "20261203T000000Z",
                                 "label": "CROWDED"}]}
        out = calibration.crowding_calibration(
            history, [], "20261204T000000Z")
        self.assertEqual(out["counts"], {"hit": 0, "miss": 0, "pending": 1})

    def test_miss_after_window(self):
        history = {"SOL-PERP": [{"desk": "perps", "market_id": "SOL-PERP",
                                 "snapshot_id": "20261201T000000Z",
                                 "label": "FRAGILE"}]}
        out = calibration.crowding_calibration(
            history, [], "20261205T000000Z")
        self.assertEqual(out["counts"]["miss"], 1)

    def test_hit_when_unwind_filed_in_window(self):
        history = {"SOL-PERP": [{"desk": "perps", "market_id": "SOL-PERP",
                                 "snapshot_id": "20261201T000000Z",
                                 "label": "CROWDED"}]}
        autos = [{"desk": "perps", "market_id": "SOL-PERP",
                  "cause": "crowd_unwind", "filed_snapshot": "20261202T000000Z"}]
        out = calibration.crowding_calibration(
            history, autos, "20261205T000000Z")
        self.assertEqual(out["counts"]["hit"], 1)

    def test_balanced_verdicts_are_not_graded(self):
        history = {"SOL-PERP": [{"desk": "perps", "market_id": "SOL-PERP",
                                 "snapshot_id": "20261201T000000Z",
                                 "label": "BALANCED"}]}
        out = calibration.crowding_calibration(
            history, [], "20261205T000000Z")
        self.assertEqual(out["graded"], [])


if __name__ == "__main__":
    unittest.main()
