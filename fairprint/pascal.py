"""Pascal adapter — prediction desk data (FEASIBILITY.md section 3).

Keyless, read-only.  Base: https://data.pascal.trade/api/v1 .

Conventions measured from the live payloads (3 Dec 2026):
- Every response is an envelope {status, data, seq, server_time_ms};
  fetchers return the envelope verbatim for the snapshot, and the
  normalisers read ``data``.
- /markets is one ~7.4 MB list (4,365 markets at first snapshot).
  Prices are decimal strings in probability space (0..1).
- A market's ``mark_price`` is NOT its book mid (sample: mark 0.703
  against a 0.129/0.881 book) — the normaliser computes ``mid`` from
  best bid/ask and keeps ``mark_price`` as its own field; the scorer
  decides which to trust and says so.
- /books and /top-holders accept comma-separated symbol batches;
  /trades' limit is global across symbols, so trades are fetched
  per-symbol for the markets that actually traded.
- Settled markets arrive via /markets/resolved carrying a
  ``resolution`` block {price, market_resolution_ts_ms} — price is
  the settled value of the long outcome (1 / 0 / 0.5).

Universe discipline (PLAN.md section 2): the desk scores a SHORTLIST —
live two-sided book AND (OI > 0 or any 24h trade or resolving within
30 days).  Everything else is exported as unscored with its reason,
never silently dropped.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

from . import snapshots
from .models import parse_float

API_BASE = "https://data.pascal.trade/api/v1"

BATCH = 50                    # symbols per books/holders call
SHORTLIST_RESOLUTION_DAYS = 30


# ---------------------------------------------------------------- fetchers

def fetch_markets():
    payload, _ = snapshots.http_get_json(f"{API_BASE}/markets", timeout=60.0)
    return payload


def _parallel(fn, items, workers: int = 8):
    """Map ``fn`` over ``items`` on a small thread pool, preserving
    input order in the results.  The venue calls are independent;
    a failure in any one propagates (a half-fetched snapshot is
    evidence, never a snapshot)."""
    items = list(items)
    if len(items) <= 1:
        return [fn(x) for x in items]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(fn, items))


def fetch_books(symbols):
    """Batched /books for the given symbols -> merged envelope whose
    data.books maps symbol -> {bids, asks}."""
    chunks = list(_chunks(list(symbols), BATCH))

    def one(chunk):
        payload, _ = snapshots.http_get_json(
            f"{API_BASE}/books?symbols={_join(chunk)}")
        return (payload.get("data") or {}).get("books") or {}

    merged: dict = {}
    for books in _parallel(one, chunks):
        merged.update(books)
    return {"status": "success", "data": {"books": merged}}


def fetch_trades(symbols, limit: int = 100):
    """Per-symbol /trades (the endpoint's limit is global, so a batch
    call would starve all but one symbol).  Returns {symbol: payload}."""
    symbols = list(symbols)

    def one(symbol):
        payload, _ = snapshots.http_get_json(
            f"{API_BASE}/trades?symbols={quote(symbol, safe='')}"
            f"&limit={limit}")
        return payload

    return dict(zip(symbols, _parallel(one, symbols)))


def fetch_top_holders(symbols):
    """Batched /top-holders -> merged envelope, data.holders by symbol."""
    chunks = list(_chunks(list(symbols), BATCH))

    def one(chunk):
        payload, _ = snapshots.http_get_json(
            f"{API_BASE}/top-holders?symbols={_join(chunk)}")
        return (payload.get("data") or {}).get("holders") or {}

    merged: dict = {}
    for holders in _parallel(one, chunks):
        merged.update(holders)
    return {"status": "success", "data": {"holders": merged}}


def fetch_resolved(lookback: str = "24h"):
    payload, _ = snapshots.http_get_json(
        f"{API_BASE}/markets/resolved?lookback={quote(lookback, safe='')}")
    return payload


def fetch_rules(rules_url: str):
    """The market's full resolution terms (Markdown text)."""
    text, _ = snapshots.http_get_text(rules_url)
    return text


def _chunks(items, size):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def _join(symbols) -> str:
    return ",".join(quote(s, safe="") for s in symbols)


# ---------------------------------------------------------------- snapshot

def fetch_snapshot(data_dir, stamp: str | None = None,
                   rules_sample: int = 25) -> Path:
    """Fetch the prediction snapshot into data/raw/pascal/<stamp>/:
    markets list, resolved (24h), then — for the shortlist derived
    from THIS payload — books + top-holders, trades for the markets
    that traded in 24h, and rules text for a sample of the shortlist.
    """
    stamp = stamp or snapshots.snapshot_id()
    writer = snapshots.SnapshotWriter(Path(data_dir) / "raw", stamp, "pascal")

    markets, meta = snapshots.http_get_json(f"{API_BASE}/markets",
                                            timeout=60.0)
    writer.write_json("markets", markets, meta, compact=True)
    resolved, meta = snapshots.http_get_json(
        f"{API_BASE}/markets/resolved?lookback=24h")
    writer.write_json("resolved_24h", resolved, meta, compact=True)

    records = market_records(markets)
    now_ms = int((markets or {}).get("server_time_ms") or 0) or None
    shortlist, _unscored = build_shortlist(records, now_ms=now_ms)
    symbols = [m["symbol"] for m in shortlist]

    books = fetch_books(symbols)
    writer.write_json("books", books, {
        "url": f"{API_BASE}/books", "symbols": len(symbols),
        "fetched_at": snapshots.iso(snapshots.utcnow())})
    holders = fetch_top_holders([m["symbol"] for m in shortlist
                                 if (m["open_interest"] or 0) > 0])
    writer.write_json("top_holders", holders, {
        "url": f"{API_BASE}/top-holders",
        "fetched_at": snapshots.iso(snapshots.utcnow())})

    traded = [m["symbol"] for m in shortlist if (m["trades_24h"] or 0) > 0]
    trades = fetch_trades(traded)
    writer.write_json("trades", trades, {
        "url": f"{API_BASE}/trades", "symbols": traded,
        "fetched_at": snapshots.iso(snapshots.utcnow())})

    rules_index = {}
    for m in shortlist[:rules_sample]:
        if not m.get("rules_url"):
            continue
        text, meta = snapshots.http_get_text(m["rules_url"])
        fname = f"rules/{m['symbol']}.md"
        writer.write_text(fname, text, meta)
        rules_index[m["symbol"]] = fname
    writer.finish({"shortlist": len(symbols), "universe": len(records),
                   "rules_sample": rules_index})
    return writer.dir


def load_snapshot(snapshot_dir) -> dict:
    out = {}
    for path in sorted(Path(snapshot_dir).glob("*.json")):
        if path.name == "manifest.json":
            continue
        out[path.stem] = snapshots.load_json(path)
    return out


# ------------------------------------------------------------- normalisers

def market_records(markets_payload) -> list[dict]:
    """The /markets list, parsed.  ``mid`` is computed from best
    bid/ask (None without a two-sided book); ``mark_price`` is the
    venue's own field, carried separately on purpose."""
    out = []
    for m in (markets_payload or {}).get("data") or []:
        attrs = m.get("display_attributes") or {}
        ref = attrs.get("reference") or {}
        stats = m.get("stats") or {}
        h24 = stats.get("last_24h") or {}
        all_time = stats.get("all_time") or {}
        bid = parse_float(m.get("best_bid"))
        ask = parse_float(m.get("best_ask"))
        has_book = bid is not None and ask is not None and 0 < bid < ask
        trades_24h = (int(parse_float(h24.get("taker_buy_trade_count")) or 0)
                      + int(parse_float(h24.get("taker_sell_trade_count")) or 0))
        out.append({
            "symbol": m.get("symbol"),
            "mark_price": parse_float(m.get("mark_price")),
            "best_bid": bid,
            "best_ask": ask,
            "mid": (bid + ask) / 2 if has_book else None,
            "spread": (ask - bid) if has_book else None,
            "has_book": has_book,
            "open_interest": parse_float(m.get("open_interest")),
            "long_interest": parse_float(m.get("long_interest")),
            "short_interest": parse_float(m.get("short_interest")),
            "listing_ts_ms": int(parse_float(m.get("listing_ts_ms")) or 0) or None,
            "expected_resolution_ts_ms":
                int(parse_float(attrs.get("expected_resolution_time_ms")) or 0) or None,
            "event_description": attrs.get("event_description"),
            "market_description": attrs.get("market_description"),
            "reference_kind": ref.get("kind"),
            "condition_id": ref.get("condition_id"),
            "rules_url": m.get("rules_url"),
            "trades_24h": trades_24h,
            "notional_24h": (parse_float(h24.get("taker_buy_volume_notional")) or 0.0)
                             + (parse_float(h24.get("taker_sell_volume_notional")) or 0.0),
            "trades_all_time": (int(parse_float(all_time.get("taker_buy_trade_count")) or 0)
                                + int(parse_float(all_time.get("taker_sell_trade_count")) or 0)),
        })
    return out


def build_shortlist(records, now_ms: int | None = None):
    """Split the universe into (shortlist, unscored) per PLAN.md §2.

    Shortlist: live two-sided book AND (OI > 0 OR any 24h trade OR
    expected resolution within 30 days).  Unscored entries carry the
    reason(s); nothing is silently dropped.
    """
    if now_ms is None:
        raise ValueError("now_ms required — the desk does not guess 'now' "
                         "from a wall clock the payload cannot cite")
    horizon = now_ms + SHORTLIST_RESOLUTION_DAYS * 86_400_000
    shortlist, unscored = [], []
    for m in records:
        reasons = []
        if not m["has_book"]:
            reasons.append("no two-sided book")
        live = ((m["open_interest"] or 0) > 0 or (m["trades_24h"] or 0) > 0
                or (m["expected_resolution_ts_ms"] is not None
                    and m["expected_resolution_ts_ms"] <= horizon))
        if not live:
            reasons.append("no OI, no 24h trades, resolution > 30d out")
        if reasons:
            unscored.append({"symbol": m["symbol"], "reasons": reasons})
        else:
            shortlist.append(m)
    return shortlist, unscored


def book_levels(books_payload, symbol: str) -> dict | None:
    """One symbol's raw book levels (best-first), for the settlement
    guard's exit walking: {bids: [{price, size}], asks: [...]}."""
    book = ((books_payload or {}).get("data") or {}).get("books", {}).get(symbol)
    if not book:
        return None

    def conv(levels, reverse):
        out = []
        for price, size in levels or []:
            p, s = parse_float(price), parse_float(size)
            if p is None or s is None:
                continue
            out.append({"price": p, "size": s})
        return sorted(out, key=lambda lv: -lv["price"] if reverse else lv["price"])

    return {"bids": conv(book.get("bids"), True),
            "asks": conv(book.get("asks"), False)}


def book_depth(books_payload, symbol: str) -> dict | None:
    """One symbol's book: parsed levels + quote depth at best and
    within ±2% / ±5% of mid.  Sizes are in contracts; depth is quoted
    in USD terms (price x size summed) so desks can compare."""
    book = ((books_payload or {}).get("data") or {}).get("books", {}).get(symbol)
    if not book:
        return None

    def conv(levels, reverse):
        out = []
        for price, size in levels or []:
            p, s = parse_float(price), parse_float(size)
            if p is None or s is None:
                continue
            out.append({"price": p, "size": s})
        return sorted(out, key=lambda lv: -lv["price"] if reverse else lv["price"])

    bids = conv(book.get("bids"), reverse=True)
    asks = conv(book.get("asks"), reverse=False)
    if not bids or not asks:
        return {"bids": bids, "asks": asks, "mid": None,
                "bid_depth_usd": None, "ask_depth_usd": None}
    mid = (bids[0]["price"] + asks[0]["price"]) / 2

    def depth(levels, lo, hi):
        return sum(lv["price"] * lv["size"] for lv in levels
                   if lo <= lv["price"] <= hi)

    return {
        "bids": bids, "asks": asks, "mid": mid,
        "bid_depth_usd": depth(bids, mid * 0.95, mid),
        "ask_depth_usd": depth(asks, mid, mid * 1.05),
        "bid_depth_2pct_usd": depth(bids, mid * 0.98, mid),
        "ask_depth_2pct_usd": depth(asks, mid, mid * 1.02),
    }


def trade_records(trades_by_symbol, symbol: str) -> list[dict]:
    """One symbol's trades from a fetch_trades() result, oldest first."""
    payload = (trades_by_symbol or {}).get(symbol) or {}
    rows = []
    for t in ((payload.get("data") or {}).get("items") or []):
        rows.append({
            "trade_id": t.get("trade_id"),
            "ts_ms": int(parse_float(t.get("trade_ts_ms")) or 0) or None,
            "taker_side": t.get("taker_side"),       # "BID" | "ASK"
            "price": parse_float(t.get("price")),
            "size": parse_float(t.get("size")),
            "maker": t.get("maker"),
            "taker": t.get("taker"),
        })
    rows.sort(key=lambda r: r["ts_ms"] or 0)
    return rows


def holder_concentration(holders_payload, symbol: str) -> dict | None:
    """Top-holder concentration for one market: the largest single
    holder's share of each side, and the top-3 share.  Shares are of
    the side's total *listed* holder size (the endpoint returns the
    top holders, not the full register — the field names say so)."""
    holders = ((holders_payload or {}).get("data") or {}).get("holders", {})
    entry = holders.get(symbol)
    if not entry:
        return None

    def side(rows):
        # Position sizes are signed as published: longs positive,
        # shorts NEGATIVE (verified on the real payload) — shares are
        # computed on magnitudes.
        sizes = sorted((abs(parse_float((r.get("position") or {}).get("size")) or 0.0)
                        for r in rows or []), reverse=True)
        total = sum(sizes)
        if total <= 0:
            return {"n": len(sizes), "total_size": total,
                    "top1_share_of_listed": None, "top3_share_of_listed": None}
        return {"n": len(sizes), "total_size": total,
                "top1_share_of_listed": sizes[0] / total,
                "top3_share_of_listed": sum(sizes[:3]) / total}

    return {"longs": side(entry.get("longs")),
            "shorts": side(entry.get("shorts"))}


def resolved_records(resolved_payload) -> list[dict]:
    """Settled markets from /markets/resolved: symbol, the settled
    price of the long outcome, when, and the mirror join keys."""
    out = []
    for m in (resolved_payload or {}).get("data") or []:
        res = m.get("resolution") or {}
        attrs = m.get("display_attributes") or {}
        ref = attrs.get("reference") or {}
        out.append({
            "symbol": m.get("symbol"),
            "resolution_price": parse_float(res.get("price")),
            "resolution_ts_ms":
                int(parse_float(res.get("market_resolution_ts_ms")) or 0) or None,
            "condition_id": ref.get("condition_id"),
            "reference_kind": ref.get("kind"),
            "rules_url": m.get("rules_url"),
            "event_description": attrs.get("event_description"),
            "market_description": attrs.get("market_description"),
        })
    return out
