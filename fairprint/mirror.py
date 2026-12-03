"""Polymarket mirror read — the prediction desk's reference market.

97% of Pascal's markets are mirrors of Polymarket conditions (the
rules text carries the Polygon condition ID).  Polymarket's public
gamma API is keyless and reachable from the build VM (verified
3 Dec 2026), which gives the bureau two things it cannot get from
Pascal alone:

- a REFERENCE PRICE for the same event, priced by a deeper market —
  the mispricing lens (PLAN.md 4.2);
- an INDEPENDENT SETTLED OUTCOME for settlement verification —
  Pascal's published result is checked against the mirror's.

Gamma quirks measured live: batching works via repeated
``condition_ids`` params (comma-joined returns nothing); closed
markets are excluded unless ``closed=true`` is passed, so prices and
outcomes are two separate query modes; and the endpoint silently
caps results at 20 per call unless ``limit`` is passed — every call
here passes limit=500 (audit finding, 3 Dec 2026: the first mirror
snapshot held 60 records for 246 requested conditions).
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

from . import snapshots
from .models import parse_float

GAMMA_BASE = "https://gamma-api.polymarket.com"
BATCH = 100


def fetch_markets(condition_ids, closed: bool = False):
    """Raw gamma payloads (one list per batch), verbatim."""
    payloads = []
    ids = [c for c in condition_ids if c]
    for i in range(0, len(ids), BATCH):
        chunk = ids[i:i + BATCH]
        params = "&".join(f"condition_ids={quote(c, safe='')}" for c in chunk)
        params += "&limit=500"
        if closed:
            params += "&closed=true"
        payload, _ = snapshots.http_get_json(f"{GAMMA_BASE}/markets?{params}")
        payloads.append(payload)
    return payloads


def fetch_snapshot(data_dir, condition_ids, stamp: str | None = None) -> Path:
    """Store the open-market mirror payloads for a set of condition
    IDs under data/raw/mirror/<stamp>/."""
    stamp = stamp or snapshots.snapshot_id()
    writer = snapshots.SnapshotWriter(Path(data_dir) / "raw", stamp, "mirror")
    ids = [c for c in condition_ids if c]
    returned = 0
    for i in range(0, len(ids), BATCH):
        chunk = ids[i:i + BATCH]
        params = "&".join(f"condition_ids={quote(c, safe='')}" for c in chunk)
        params += "&limit=500"
        payload, meta = snapshots.http_get_json(f"{GAMMA_BASE}/markets?{params}")
        returned += len(payload or [])
        writer.write_json(f"gamma_{i // BATCH:03d}", payload, meta, compact=True)
    writer.finish({"condition_ids": len(ids), "markets_returned": returned})
    return writer.dir


def load_snapshot(snapshot_dir) -> dict:
    """condition_id -> normalised mirror record, from a stored snapshot."""
    out = {}
    for path in sorted(Path(snapshot_dir).glob("gamma_*.json")):
        out.update(normalise(snapshots.load_json(path)))
    return out


def normalise(gamma_payload) -> dict:
    """gamma list -> {condition_id: record}.

    ``price`` is outcomePrices[0] — the Yes/long probability — the same
    side Pascal's mark prices.  ``resolved_outcome`` is set only when
    the market is closed AND its prices are terminal (1/0, 0/1 or
    0.5/0.5); a closed market still priced mid-way is a settlement in
    dispute upstream, and the record says so instead of guessing.
    """
    out = {}
    for m in gamma_payload or []:
        cid = m.get("conditionId")
        if not cid:
            continue
        prices = _parse_prices(m.get("outcomePrices"))
        price = prices[0] if prices else None
        resolved = None
        if m.get("closed") and prices and len(prices) == 2:
            a, b = prices
            if (a, b) in ((1.0, 0.0), (0.0, 1.0), (0.5, 0.5)):
                resolved = a
        out[cid] = {
            "condition_id": cid,
            "question": m.get("question"),
            "price": price,
            "best_bid": parse_float(m.get("bestBid")),
            "best_ask": parse_float(m.get("bestAsk")),
            "closed": bool(m.get("closed")),
            "resolved_outcome": resolved,
            "uma_statuses": m.get("umaResolutionStatuses"),
        }
    return out


def _parse_prices(raw):
    if raw is None:
        return None
    if isinstance(raw, str):
        import json
        try:
            raw = json.loads(raw)
        except ValueError:
            return None
    if not isinstance(raw, list):
        return None
    out = [parse_float(p) for p in raw]
    return out if all(p is not None for p in out) else None
