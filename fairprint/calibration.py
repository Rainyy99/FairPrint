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
    """Bucket graded prediction verdicts by predicted probability.

    ``graded``: [{market_id, fair_price, outcome, snapshot_id,
    basis}].  Returns {n, mean_brier, buckets, graded} — only settled
    facts; an empty input yields an honestly-empty board (n=0), never
    a fabricated score.
    """
    rows = []
    for g in graded or []:
        if g.get("fair_price") is None or g.get("outcome") is None:
            continue
        rows.append({**g, "brier": brier_score(g["fair_price"],
                                               g["outcome"])})
    buckets = []
    for lo in [i / 10 for i in range(10)]:
        hi = lo + 0.1
        members = [r for r in rows
                   if lo <= r["fair_price"] < hi
                   or (hi == 1.0 and r["fair_price"] == 1.0)]
        if not members:
            continue
        buckets.append({
            "bucket": f"{lo:.1f}-{hi:.1f}",
            "n": len(members),
            "predicted_mean": sum(r["fair_price"] for r in members)
                              / len(members),
            "realised_frequency": sum(r["outcome"] for r in members)
                                  / len(members),
        })
    return {
        "n": len(rows),
        "mean_brier": (sum(r["brier"] for r in rows) / len(rows)
                       if rows else None),
        "buckets": buckets,
        "graded": rows,
    }


def _stamp_ts(stamp: str) -> float:
    from datetime import datetime, timezone
    return datetime.strptime(stamp, "%Y%m%dT%H%M%SZ") \
        .replace(tzinfo=timezone.utc).timestamp()


def crowding_calibration(verdict_history, autopsy_records, now_stamp,
                         window_hours: int = 72):
    """Grade CROWDED/FRAGILE perps verdicts on outcome (PLAN.md 4.3).

    A flagged verdict is a HIT when a crowd_unwind autopsy exists for
    its market within ``window_hours`` of the verdict; a MISS when
    the window has fully passed with no unwind; PENDING while the
    window is still open.  Only witnessed facts are graded.
    """
    now_ts = _stamp_ts(now_stamp)
    unwind_times: dict[str, list] = {}
    for r in autopsy_records or []:
        if r.get("desk") == "perps" and r.get("cause") == "crowd_unwind":
            filed = r.get("filed_snapshot")
            if filed:
                unwind_times.setdefault(r["market_id"], []).append(
                    _stamp_ts(filed))
    graded = []
    for market_id, history in (verdict_history or {}).items():
        for v in history:
            if v.get("desk") != "perps" \
                    or v.get("label") not in ("CROWDED", "FRAGILE"):
                continue
            t0 = _stamp_ts(v["snapshot_id"])
            age_h = (now_ts - t0) / 3600
            hit = any(t0 <= t <= t0 + window_hours * 3600
                      for t in unwind_times.get(market_id, []))
            if hit:
                outcome = "hit"
            elif age_h >= window_hours:
                outcome = "miss"
            else:
                outcome = "pending"
            graded.append({"market_id": market_id,
                           "snapshot_id": v["snapshot_id"],
                           "label": v["label"], "outcome": outcome})
    counts = {"hit": 0, "miss": 0, "pending": 0}
    for g in graded:
        counts[g["outcome"]] += 1
    return {"window_hours": window_hours, "counts": counts,
            "graded": graded}
