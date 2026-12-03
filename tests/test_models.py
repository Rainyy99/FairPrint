"""Smoke tests for the FairPrint scaffold (models + ledger mechanics).

The full pattern — unit tests per module, the data-sanity gate and the
real-data matrix over live exports — is copied from TailScope's tests/
and grows as the modules land (PLAN.md sections 3, 5).
"""

import unittest

from fairprint import agent, models


class TestParseFloat(unittest.TestCase):
    def test_numbers_and_strings(self):
        self.assertEqual(models.parse_float(3), 3.0)
        self.assertEqual(models.parse_float("2.5"), 2.5)

    def test_junk_becomes_none_not_zero(self):
        self.assertIsNone(models.parse_float(None))
        self.assertIsNone(models.parse_float(""))
        self.assertIsNone(models.parse_float("n/a"))
        self.assertIsNone(models.parse_float(True))


class TestLedgerMechanics(unittest.TestCase):
    def test_open_close_replay(self):
        ledger = {"version": 1, "starting_balance": 10_000.0, "entries": []}
        agent.append_entry(ledger, "OPEN", desk="perps",
                           market_id="SOL-PERP", stake=100.0)
        agent.append_entry(ledger, "CLOSE", desk="perps",
                           market_id="SOL-PERP", stake=100.0, pnl=25.0)
        portfolio = agent.derive_portfolio(ledger)
        self.assertEqual(portfolio["cash"], 10_025.0)
        self.assertEqual(len(portfolio["closed"]), 1)

    def test_unknown_kind_refused(self):
        ledger = {"version": 1, "starting_balance": 0.0, "entries": []}
        with self.assertRaises(agent.LedgerError):
            agent.append_entry(ledger, "EDIT", market_id="SOL-PERP")


if __name__ == "__main__":
    unittest.main()
