"""Prediction scorer — price trust + settlement trust (PLAN.md 4.2).

Question per shortlisted market, per cycle: is this price real, and will
it settle honestly?  Verdict classes: TRUSTED / PRICED-RIGHT / MISPRICED /
UNRESOLVABLE / UNTRUSTWORTHY-SETTLEMENT (+ INSUFFICIENT_DATA).

Two halves:
  1. The BIRTH SCREEN (this module's screen_rules): the market's own
     rules_url text, fetched once at birth, checked for a named
     resolution source, stated settlement values, a fallback source, and
     the exchange's reserved-deviation clause.  A market that fails on
     ambiguity is UNRESOLVABLE and the desk never trades it, however
     mispriced it looks — the refusal is published.
  2. The PRICE VERDICT: Pascal mark vs the Polymarket mirror reference
     (condition ID from the rules text; keyless mirror read is a day-1
     verification task — if it fails, no MISPRICED class is issued and
     the scorer degrades to internal signals, honestly), spread/depth,
     OI concentration, long/short imbalance, time to resolution.

TODO(5 Dec): implement both halves; thresholds in PLAN.md 4.2 are
starting values to backtest and lock before the desk trades.
"""

from __future__ import annotations

MIRROR_DIVERGENCE_FLAG_CENTS = 5     # sustained 2+ cycles (PLAN.md 4.2)
DUST_CERTAINTY_CENTS = (3, 97)       # mark outside this band, far-dated


def screen_rules(rules_text: str) -> dict:
    """TODO: checklist-parse the rules Markdown -> {named_source: bool,
    settlement_values_stated: bool, fallback_stated: bool,
    deviation_clause: bool, ambiguous: bool, notes: [...]}."""
    raise NotImplementedError("Rules screen lands 5 Dec (PLAN.md section 5)")


def score_market(market_snapshot, mirror_reference, rules_screen):
    """TODO: -> models.Verdict (desk='prediction'), incl. fair_price
    (the desk's implied probability) for calibration."""
    raise NotImplementedError("Prediction scorer lands 5 Dec (PLAN.md section 5)")
