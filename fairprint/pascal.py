"""Pascal adapter — prediction desk data (FEASIBILITY.md section 3).

Keyless, read-only.  Base: https://data.pascal.trade/api/v1 .

TODO(4 Dec): implement the fetchers below, persist raw payloads under
data/raw/ with UTC snapshot stamps, and build the desk SHORTLIST
(PLAN.md section 2): markets with a live two-sided book AND (OI > 0 or
any 24h trade or resolving within 30 days).  The rest of the universe is
exported as unscored, never silently dropped.  Verified endpoint set:

    GET /markets                            full list (7.36 MB): bid/ask,
                                            mark, OI, rules_url, stats
    GET /books?symbols=...                  depth, shortlist only
    GET /trades?symbols=...                 flow, shortlist + big movers
    GET /top-holders                        OI concentration, scored set
    GET /markets/resolved?lookback=...      settlements -> verification
    GET {rules_url}                         full resolution terms, fetched
                                            once per market at birth,
                                            cached + hash-stamped
"""

from __future__ import annotations

API_BASE = "https://data.pascal.trade/api/v1"


def fetch_markets():
    """TODO: GET /markets -> raw payload (caller persists it)."""
    raise NotImplementedError("Pascal adapter lands 4 Dec (PLAN.md section 5)")


def fetch_books(symbols):
    """TODO: GET /books?symbols=... for the shortlist."""
    raise NotImplementedError("Pascal adapter lands 4 Dec (PLAN.md section 5)")


def fetch_trades(symbols):
    """TODO: GET /trades?symbols=... for the shortlist + big movers."""
    raise NotImplementedError("Pascal adapter lands 4 Dec (PLAN.md section 5)")


def fetch_top_holders(symbols):
    """TODO: GET /top-holders for scored markets (concentration flag)."""
    raise NotImplementedError("Pascal adapter lands 4 Dec (PLAN.md section 5)")


def fetch_resolved(lookback: str = "24h"):
    """TODO: GET /markets/resolved?lookback=... -> settlement input."""
    raise NotImplementedError("Pascal adapter lands 4 Dec (PLAN.md section 5)")


def fetch_rules(rules_url: str):
    """TODO: GET the market's rules_url Markdown (birth screen input).
    Cache by URL + content hash; a market's terms are fetched once."""
    raise NotImplementedError("Pascal adapter lands 4 Dec (PLAN.md section 5)")
