"""Perps scorer — the crowding verdict (PLAN.md section 4.1).

Question per market, per cycle: how crowded / how fragile is this perp?
Same verdict grammar as the bureau's other desk: score 0-100, a class on
the crowding axis (BALANCED / LEANING / CROWDED / FRAGILE), bull and bear
evidence computed from the same inputs, red flags subtract and can veto
the paper desk.

Inputs (Velocity, see velocity.py): funding level + persistence, OI
long/short asymmetry, book depth near mark, mark-oracle divergence,
turnover.  Red flags: funding extreme, one-sided crowd, thin exit,
mark-oracle divergence.  A standing venue-risk disclosure rides every
verdict (Velocity paused 25-26 Nov 2026; deposits suspended) — disclosed,
never scored.

TODO(5 Dec): implement scoring against the day-1 backfill; thresholds in
PLAN.md section 4.1 are starting values to backtest and lock before the
desk trades.
"""

from __future__ import annotations

# Starting thresholds (PLAN.md 4.1) — lock after backtest, 5 Dec.
OI_ASYMMETRY_FLAG = 0.5          # |long-short| / (long+short)
MARK_ORACLE_FLAG_BPS = 50        # sustained over 3+ candles
FUNDING_PERSISTENCE_HOURS = 12   # same-sign funding before "extreme" arms

VENUE_DISCLOSURE = (
    "Venue risk: Velocity is a small, rebuilt venue (successor to Drift, "
    "exploited Apr 2026); it paused 25-26 Nov 2026 and deposits/new "
    "accounts remain suspended. Every figure on this page is the venue's "
    "own print, checked — not endorsed."
)


def score_market(market_snapshot, history):
    """TODO: -> models.Verdict (desk='perps')."""
    raise NotImplementedError("Perps scorer lands 5 Dec (PLAN.md section 5)")
