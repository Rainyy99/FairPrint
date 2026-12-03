"""Data models for FairPrint.

Venue payloads (Velocity perps, Pascal prediction markets) are normalised
into the records below so the scorers never touch raw API dicts.  All
numeric fields are parsed defensively: both APIs return a mix of numbers
and numeric strings, and thin markets routinely carry nulls.

Records are desk-aware from birth (PLAN.md section 3: TailScope's models,
adapted): every verdict / position / autopsy names its desk and market so
one ledger, one autopsy feed and one API can serve both desks.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional

DESKS = ("perps", "prediction")

# Verdict classes (PLAN.md section 4).  Perps grades the crowding axis;
# prediction grades price trust + settlement trust.
PERPS_CLASSES = ("BALANCED", "LEANING", "CROWDED", "FRAGILE")
PREDICTION_CLASSES = (
    "TRUSTED",
    "PRICED-RIGHT",
    "MISPRICED",
    "UNRESOLVABLE",
    "UNTRUSTWORTHY-SETTLEMENT",
    "INSUFFICIENT_DATA",
)


def parse_float(value) -> Optional[float]:
    """Defensive float parse: numbers and numeric strings pass, the rest
    (None, '', 'n/a') become None.  Never raises, never invents a 0."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


@dataclass
class Verdict:
    """One desk's integrity verdict on one market, from one snapshot.

    ``bull_evidence`` / ``bear_evidence`` are computed from the SAME inputs
    (the bureau's two-sided rule): the case the price is real, and the
    strongest case it is painted, crowded, or gameable.  ``fair_price`` is
    the desk's own estimate where the scorer produces one (prediction:
    implied probability 0..1; perps: None unless the scorer defines one) —
    it is what calibration grades at settlement.
    """

    desk: str                       # "perps" | "prediction"
    market_id: str                  # venue-native id (symbol)
    snapshot_id: str                # UTC stamp of the snapshot used
    score: float                    # 0..100 integrity score
    label: str                      # one of the desk's verdict classes
    bull_evidence: list = field(default_factory=list)
    bear_evidence: list = field(default_factory=list)
    red_flags: list = field(default_factory=list)
    fair_price: Optional[float] = None
    fair_price_basis: Optional[str] = None   # e.g. "polymarket_mirror" | "pascal_mid"
    data_timestamp: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Position:
    """A paper position, derived by replaying the ledger (see agent.py).

    ``unit`` is desk-defined: perps positions are sized in USD notional
    against a mark price; prediction positions in contracts against a
    probability price.  The ledger stores the raw entry/exit values; this
    record is the derived view.
    """

    desk: str
    market_id: str
    stake: float
    entry_value: float
    opened_snapshot: str
    exit_value: Optional[float] = None
    closed_snapshot: Optional[str] = None
    close_reason: Optional[str] = None
    pnl: Optional[float] = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class AutopsyRecord:
    """A witnessed death: a resolved prediction market or an unwound
    crowded perp, with the bureau's verdict history and the settlement
    check result.  Only deaths our own records witnessed are filed —
    a market that merely leaves the feed is recorded as unknown, never
    declared dead (TailScope autopsy rule, carried over)."""

    desk: str
    market_id: str
    cause: str                      # e.g. "resolved", "crowd_unwind", "disputed_settlement"
    verdict_at_birth: Optional[dict] = None
    verdict_at_peak: Optional[dict] = None
    settlement: Optional[dict] = None   # settlement-verification result
    brier: Optional[float] = None       # calibration grade, prediction desk

    def to_dict(self) -> dict:
        return asdict(self)
