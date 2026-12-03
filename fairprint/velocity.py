"""Velocity DEX adapter — perps desk data (FEASIBILITY.md section 2).

Keyless, read-only.  Base: https://data.velocity.exchange ;
book: https://dlob.velocity.exchange .  Use the /market/{symbol}/...
routes — the docs' /fundingRates?symbol= example forms 404 live.

TODO(4 Dec): implement the fetchers below against the live endpoints,
persist raw payloads under data/raw/ with UTC snapshot stamps, and
normalise into fairprint.models records.  Verified endpoint set:

    GET /stats/markets                          all perps: mark, oracle,
                                                OI long/short, funding
    GET /market/{symbol}/fundingRates           hourly funding (paginated;
                                                dated partitions for backfill)
    GET /market/{symbol}/trades                 per-trade flow
    GET /market/{symbol}/candles/60             hourly fill + oracle OHLC
    GET /stats/liquidations                     forced-exit prints
    GET dlob /l2?marketName={symbol}            live book depth
"""

from __future__ import annotations

DATA_BASE = "https://data.velocity.exchange"
DLOB_BASE = "https://dlob.velocity.exchange"

PERP_SYMBOLS = ("SOL-PERP", "BTC-PERP", "ETH-PERP", "HYPE-PERP", "ZEC-PERP")


def fetch_markets():
    """TODO: GET /stats/markets -> raw payload (caller persists it)."""
    raise NotImplementedError("Velocity adapter lands 4 Dec (PLAN.md section 5)")


def fetch_funding(symbol: str):
    """TODO: GET /market/{symbol}/fundingRates (latest page; partitions
    for the day-1 backfill)."""
    raise NotImplementedError("Velocity adapter lands 4 Dec (PLAN.md section 5)")


def fetch_trades(symbol: str):
    """TODO: GET /market/{symbol}/trades since the last snapshot."""
    raise NotImplementedError("Velocity adapter lands 4 Dec (PLAN.md section 5)")


def fetch_candles(symbol: str, resolution: int = 60):
    """TODO: GET /market/{symbol}/candles/{resolution}."""
    raise NotImplementedError("Velocity adapter lands 4 Dec (PLAN.md section 5)")


def fetch_liquidations():
    """TODO: GET /stats/liquidations -> settlement-verification input."""
    raise NotImplementedError("Velocity adapter lands 4 Dec (PLAN.md section 5)")


def fetch_book(symbol: str, depth: int = 20):
    """TODO: GET dlob /l2?marketName={symbol}&depth={depth} -> live book
    for the settlement guard's realisability checks."""
    raise NotImplementedError("Velocity adapter lands 4 Dec (PLAN.md section 5)")
