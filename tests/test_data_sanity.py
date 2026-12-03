"""Data-sanity gate — SCAFFOLD.

TailScope's gate runs over the REAL exports every cycle (no duplicate
pairs on the wire, no zero-reserve market presented as live, every
rendered number traceable).  FairPrint's gate is re-derived for the new
fields once the adapters land:

TODO(4-5 Dec): over site/api/ exports — no duplicate market per desk on
the wire; no verdict without a snapshot citation; no market shown live
with an empty book on both desks' feeds; ledger replay == agent.json.
"""

import unittest


class TestSanityGatePlaceholder(unittest.TestCase):
    def test_gate_placeholder(self):
        self.skipTest("sanity gate lands with the adapters (PLAN.md section 5)")


if __name__ == "__main__":
    unittest.main()
