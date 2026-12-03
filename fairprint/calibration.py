"""Calibration — the bureau grades itself (PLAN.md section 4.3).

- Prediction: every verdict's fair_price (implied probability) is stored
  with its timestamp; at settlement it is scored with the Brier score and
  folded into a running calibration table (predicted bucket vs realised
  frequency), published in api/calibration.json with its n stated.
- Perps: crowding verdicts are graded on outcome — did a CROWDED/FRAGILE
  market unwind (funding flip, OI collapse >= 30%, liquidation cluster)
  within 72h?  Hit/miss, published the same way.
- Paper PnL is published NEXT TO calibration, never instead of it.
"""

from __future__ import annotations


def brier_score(fair_price: float, outcome: float) -> float:
    """Brier score for one probabilistic verdict.  ``outcome`` is the
    settled value (1.0 / 0.0; 0.5 where the market's own rules settle a
    half — Pascal settles 1/0/0.5).  Lower is better; 0 is perfect."""
    return (fair_price - outcome) ** 2


def calibration_table(graded):
    """TODO(7 Dec): bucket graded verdicts by predicted probability and
    compare with realised frequency -> the published table + mean Brier
    + n.  Only settled facts — no projected calibration."""
    raise NotImplementedError("Calibration table lands 7 Dec (PLAN.md section 5)")
