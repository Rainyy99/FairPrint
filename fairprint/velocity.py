"""Velocity DEX adapter — perps desk data (FEASIBILITY.md section 2).

Keyless, read-only.  Data base: https://data.velocity.exchange ;
book: https://dlob.velocity.exchange .  The /market/{symbol}/...
routes are the live ones — the docs' /fundingRates?symbol= example
forms 404 on the live host (verified 3 Dec 2026).

Conventions measured from the live payloads (do not assume — the audit
tests re-derive them every cycle):
- /stats/markets numbers are decimal strings ("66.011500"); the perp
  openInterest.short is NEGATIVE as published (-1260.83 = 1260.83 short).
- fundingRates / trades / candles records arrive newest-first.
- Pagination is ?page=<meta.nextPage cursor>.
- The DLOB book is Drift-style scaled integers: prices x1e6, sizes
  x1e9.  It serves at most 100 levels per side whatever depth is asked
  for, so the visible book spans only ~±1% around the mark — depth
  helpers report whether the requested band was fully visible.
- /stats/liquidations carries a stats block whose 24h count read 0
  while its own records page held 89 records (audit, 3 Dec 2026):
  the venue's summary block is not trusted; only records are read.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import snapshots
from .models import parse_float

DATA_BASE = "https://data.velocity.exchange"
DLOB_BASE = "https://dlob.velocity.exchange"

PERP_SYMBOLS = ("SOL-PERP", "BTC-PERP", "ETH-PERP", "HYPE-PERP", "ZEC-PERP")

PRICE_PRECISION = 1_000_000        # DLOB prices / oracle integers
BASE_PRECISION = 1_000_000_000     # DLOB sizes (perp precision = 9)

BOOK_DEPTH = 100                   # server cap per side, verified live


# ---------------------------------------------------------------- fetchers
# Each returns the raw payload exactly as served (callers persist it).

def fetch_markets():
    payload, _ = snapshots.http_get_json(f"{DATA_BASE}/stats/markets")
    return payload


def fetch_funding(symbol: str, pages: int = 1):
    """Latest page(s) of hourly funding records for one perp."""
    return _fetch_paged(f"{DATA_BASE}/market/{symbol}/fundingRates", pages)


def fetch_trades(symbol: str, pages: int = 1):
    """Latest page(s) of per-trade records for one perp."""
    return _fetch_paged(f"{DATA_BASE}/market/{symbol}/trades", pages)


def fetch_candles(symbol: str, resolution: int = 60):
    payload, _ = snapshots.http_get_json(
        f"{DATA_BASE}/market/{symbol}/candles/{resolution}")
    return payload


def fetch_liquidations(pages: int = 1):
    return _fetch_paged(f"{DATA_BASE}/stats/liquidations", pages)


def fetch_book(symbol: str, depth: int = BOOK_DEPTH):
    payload, _ = snapshots.http_get_json(
        f"{DLOB_BASE}/l2?marketName={symbol}&depth={depth}")
    return payload


def _fetch_paged(url: str, pages: int):
    """Fetch up to ``pages`` pages, merging records; the returned
    payload keeps the first page's envelope with records concatenated
    and meta.pages_fetched recorded.  Merging happens on the raw
    records only — no field is altered."""
    payload, _ = snapshots.http_get_json(url)
    if pages <= 1 or not isinstance(payload, dict):
        return payload
    records = list(payload.get("records") or [])
    cursor = (payload.get("meta") or {}).get("nextPage")
    fetched = 1
    while cursor and fetched < pages:
        page, _ = snapshots.http_get_json(f"{url}?page={cursor}")
        records.extend(page.get("records") or [])
        cursor = (page.get("meta") or {}).get("nextPage")
        fetched += 1
    merged = dict(payload)
    merged["records"] = records
    merged.setdefault("meta", {})["pages_fetched"] = fetched
    return merged


# ---------------------------------------------------------------- snapshot

def fetch_snapshot(data_dir, symbols=PERP_SYMBOLS, funding_pages: int = 4,
                   trade_pages: int = 1, stamp: str | None = None) -> Path:
    """Fetch the full perps snapshot into data/raw/velocity/<stamp>/.

    Funding defaults to 4 pages (80 hourly records) so the scorer's
    72h persistence window is covered from the first snapshot.  Any
    failed fetch raises FetchError and the half-written directory is
    left on disk as evidence but never treated as a snapshot by
    callers (they key off manifest.json, written only on success).
    """
    stamp = stamp or snapshots.snapshot_id()
    writer = snapshots.SnapshotWriter(Path(data_dir) / "raw", stamp, "velocity")

    markets, meta = snapshots.http_get_json(f"{DATA_BASE}/stats/markets")
    writer.write_json("markets", markets, meta)

    def fetch_market(symbol):
        funding = fetch_funding(symbol, pages=funding_pages)
        writer.write_json(f"funding_{symbol}", funding, {
            "url": f"{DATA_BASE}/market/{symbol}/fundingRates",
            "pages_requested": funding_pages,
            "fetched_at": snapshots.iso(snapshots.utcnow())})
        trades = fetch_trades(symbol, pages=trade_pages)
        writer.write_json(f"trades_{symbol}", trades, {
            "url": f"{DATA_BASE}/market/{symbol}/trades",
            "pages_requested": trade_pages,
            "fetched_at": snapshots.iso(snapshots.utcnow())})
        candles, meta = snapshots.http_get_json(
            f"{DATA_BASE}/market/{symbol}/candles/60")
        writer.write_json(f"candles_{symbol}", candles, meta)
        book, meta = snapshots.http_get_json(
            f"{DLOB_BASE}/l2?marketName={symbol}&depth={BOOK_DEPTH}")
        writer.write_json(f"book_{symbol}", book, meta)

    # the five markets are independent of each other (pages within a
    # market stay sequential); the writer's manifest is lock-guarded
    with ThreadPoolExecutor(max_workers=len(symbols) or 1) as pool:
        list(pool.map(fetch_market, symbols))
    liqs, meta = snapshots.http_get_json(f"{DATA_BASE}/stats/liquidations")
    writer.write_json("liquidations", liqs, meta)
    writer.finish({"symbols": list(symbols)})
    return writer.dir


def load_snapshot(snapshot_dir) -> dict:
    """Load every payload of one snapshot dir, keyed by file stem."""
    out = {}
    for path in sorted(Path(snapshot_dir).glob("*.json")):
        if path.name == "manifest.json":
            continue
        out[path.stem] = snapshots.load_json(path)
    return out


# ------------------------------------------------------------- normalisers
# Raw payload -> plain dicts of parsed numbers.  Nothing is invented:
# a missing field stays None (models.parse_float), never 0.

def perp_markets(markets_payload) -> list[dict]:
    """The perp entries of /stats/markets, parsed.  OI keeps the
    venue's own sign convention (short is negative as published);
    ``oi_short_abs`` is provided for asymmetry maths."""
    out = []
    for m in (markets_payload or {}).get("markets") or []:
        if m.get("marketType") != "perp":
            continue
        oi = m.get("openInterest") or {}
        funding = m.get("fundingRate") or {}
        oi_long = parse_float(oi.get("long"))
        oi_short = parse_float(oi.get("short"))
        out.append({
            "symbol": m.get("symbol"),
            "market_index": m.get("marketIndex"),
            "status": m.get("status"),
            "base_asset": m.get("baseAsset"),
            "mark_price": parse_float(m.get("markPrice")),
            "oracle_price": parse_float(m.get("oraclePrice")),
            "last_price": parse_float(m.get("price")),
            "oi_long": oi_long,
            "oi_short": oi_short,
            "oi_short_abs": abs(oi_short) if oi_short is not None else None,
            "funding_long": parse_float(funding.get("long")),
            "funding_short": parse_float(funding.get("short")),
            "funding_rate_24h": parse_float(m.get("fundingRate24h")),
            "funding_update_ts": m.get("fundingRateUpdateTs"),
            "base_volume_24h": parse_float(m.get("baseVolume")),
            "quote_volume_24h": parse_float(m.get("quoteVolume")),
            "price_high_fill_24h": parse_float((m.get("priceHigh") or {}).get("fill")),
            "price_low_fill_24h": parse_float((m.get("priceLow") or {}).get("fill")),
            "price_high_oracle_24h": parse_float((m.get("priceHigh") or {}).get("oracle")),
            "price_low_oracle_24h": parse_float((m.get("priceLow") or {}).get("oracle")),
        })
    return out


def funding_series(funding_payload) -> list[dict]:
    """Hourly funding records, oldest first."""
    rows = []
    for r in (funding_payload or {}).get("records") or []:
        rows.append({
            "ts": r.get("ts"),
            "funding_rate": parse_float(r.get("fundingRate")),
            "funding_long": parse_float(r.get("fundingRateLong")),
            "funding_short": parse_float(r.get("fundingRateShort")),
            "oracle_twap": parse_float(r.get("oraclePriceTwap")),
            "mark_twap": parse_float(r.get("markPriceTwap")),
            "tx_sig": r.get("txSig"),
        })
    rows.sort(key=lambda r: r["ts"] or 0)
    return rows


def candle_series(candles_payload) -> list[dict]:
    """Hourly candles, oldest first."""
    rows = []
    for r in (candles_payload or {}).get("records") or []:
        rows.append({
            "ts": r.get("ts"),
            "fill_open": parse_float(r.get("fillOpen")),
            "fill_high": parse_float(r.get("fillHigh")),
            "fill_low": parse_float(r.get("fillLow")),
            "fill_close": parse_float(r.get("fillClose")),
            "oracle_open": parse_float(r.get("oracleOpen")),
            "oracle_high": parse_float(r.get("oracleHigh")),
            "oracle_low": parse_float(r.get("oracleLow")),
            "oracle_close": parse_float(r.get("oracleClose")),
            "base_volume": parse_float(r.get("baseVolume")),
            "quote_volume": parse_float(r.get("quoteVolume")),
        })
    rows.sort(key=lambda r: r["ts"] or 0)
    return rows


def trade_flow(trades_payload) -> list[dict]:
    """Per-trade flow, oldest first.

    ``taker_direction`` is the venue's published taker side — it is
    BLANK on fills against the vAMM (actionExplanation
    'orderFilledWithAmm': 6 of 100 records in the first snapshot).
    For those, ``flow_side`` derives the taker's side as the opposite
    of the AMM's published maker direction — a mechanical property of
    a two-sided fill — and ``flow_side_inferred`` marks it as derived,
    never presented as published.  Records with neither stay None.
    """
    rows = []
    for r in (trades_payload or {}).get("records") or []:
        taker_dir = r.get("takerOrderDirection") or None
        maker_dir = r.get("makerOrderDirection") or None
        flow_side, inferred = taker_dir, False
        if flow_side is None and maker_dir in ("long", "short") \
                and r.get("actionExplanation") == "orderFilledWithAmm":
            flow_side = "short" if maker_dir == "long" else "long"
            inferred = True
        rows.append({
            "ts": r.get("ts"),
            "taker_direction": taker_dir,
            "maker_direction": maker_dir,
            "flow_side": flow_side,
            "flow_side_inferred": inferred,
            "base_filled": parse_float(r.get("baseAssetAmountFilled")),
            "quote_filled": parse_float(r.get("quoteAssetAmountFilled")),
            "oracle_price": parse_float(r.get("oraclePrice")),
            "taker": r.get("taker"),
            "maker": r.get("maker"),
            "tx_sig": r.get("txSig"),
        })
    rows.sort(key=lambda r: r["ts"] or 0)
    return rows


def book_levels(book_payload) -> dict:
    """DLOB book with scaled integers converted to real prices/sizes.

    Bids sorted best-first (descending price), asks best-first
    (ascending).  ``mark_price`` / ``oracle_price`` come from the book
    payload's own scaled fields, cross-checked by the audit against
    /stats/markets.  Each level also carries its source split —
    ``vamm_size`` (the venue's own AMM curve) vs ``dlob_size``
    (genuine resting orders): on the first snapshot the ±2% book was
    >99.9% vAMM, so depth consumers must know which they are reading.
    """
    def conv(levels):
        out = []
        for lv in levels or []:
            price = parse_float(lv.get("price"))
            size = parse_float(lv.get("size"))
            if price is None or size is None:
                continue
            sources = lv.get("sources") or {}
            out.append({
                "price": price / PRICE_PRECISION,
                "size": size / BASE_PRECISION,
                "vamm_size": (parse_float(sources.get("vamm")) or 0.0) / BASE_PRECISION,
                "dlob_size": (parse_float(sources.get("dlob")) or 0.0) / BASE_PRECISION,
            })
        return out

    bids = sorted(conv((book_payload or {}).get("bids")),
                  key=lambda lv: -lv["price"])
    asks = sorted(conv((book_payload or {}).get("asks")),
                  key=lambda lv: lv["price"])
    mark = parse_float((book_payload or {}).get("markPrice"))
    oracle = parse_float((book_payload or {}).get("oracle"))
    return {
        "bids": bids,
        "asks": asks,
        "mark_price": mark / PRICE_PRECISION if mark is not None else None,
        "oracle_price": oracle / PRICE_PRECISION if oracle is not None else None,
        "slot": (book_payload or {}).get("slot"),
        "ts_ms": (book_payload or {}).get("ts"),
    }


def book_depth(book: dict, pct: float) -> dict:
    """Quote depth within ±pct of the book's mark, per side.

    Returns {bid_quote, ask_quote, band_covered, bid_vamm_share,
    ask_vamm_share}: band_covered is False when the visible book
    (100 levels/side max) does not reach the band edge — the depth is
    then a lower bound and callers must say so.  The vamm shares say
    how much of the band depth is the venue's own AMM curve rather
    than resting orders."""
    mark = book.get("mark_price")
    if mark is None:
        return {"bid_quote": None, "ask_quote": None, "band_covered": False,
                "bid_vamm_share": None, "ask_vamm_share": None}
    lo, hi = mark * (1 - pct), mark * (1 + pct)

    def side(levels, in_band):
        total = sum(lv["price"] * lv["size"] for lv in levels if in_band(lv))
        vamm = sum(lv["price"] * lv.get("vamm_size", 0.0)
                   for lv in levels if in_band(lv))
        share = (vamm / total) if total > 0 else None
        return total, share

    bid_quote, bid_share = side(book["bids"], lambda lv: lv["price"] >= lo)
    ask_quote, ask_share = side(book["asks"], lambda lv: lv["price"] <= hi)
    covered = bool(book["bids"] and book["asks"]
                   and book["bids"][-1]["price"] <= lo
                   and book["asks"][-1]["price"] >= hi)
    return {"bid_quote": bid_quote, "ask_quote": ask_quote,
            "band_covered": covered,
            "bid_vamm_share": bid_share, "ask_vamm_share": ask_share}


def liquidation_records(liq_payload, index_to_symbol: dict) -> list[dict]:
    """Perp liquidation prints only (the endpoint mixes spot and perp
    liquidations), oldest first.  ``base_amount`` keeps the venue's
    sign: negative = a short position was liquidated."""
    rows = []
    for r in (liq_payload or {}).get("records") or []:
        if r.get("liquidationType") != "liquidatePerp":
            continue
        idx = r.get("liquidatePerp_marketIndex")
        rows.append({
            "ts": r.get("ts"),
            "market_id": index_to_symbol.get(idx),
            "market_index": idx,
            "oracle_price": parse_float(r.get("liquidatePerp_oraclePrice")),
            "base_amount": parse_float(r.get("liquidatePerp_baseAssetAmount")),
            "quote_amount": parse_float(r.get("liquidatePerp_quoteAssetAmount")),
            "bankrupt": bool(r.get("bankrupt")),
            "liquidation_id": r.get("liquidationId"),
            "tx_sig": r.get("txSig"),
        })
    rows.sort(key=lambda r: r["ts"] or 0)
    return rows


def market_index_map(markets_payload) -> dict:
    """marketIndex -> symbol for perp markets (liquidation join key)."""
    return {m["market_index"]: m["symbol"] for m in perp_markets(markets_payload)
            if m["market_index"] is not None}
