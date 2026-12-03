"""Autopsy derivation — the morgue feed.

Pattern copied from TailScope's autopsy (PLAN.md section 3): the feed is
DERIVED from verdict history + settlement results, never hand-written,
and it files only deaths our own records witnessed:

- prediction: a market the desk scored that then resolves (the
  settlement-verification result is attached; a disputed settlement
  is filed as its own cause — the bureau's front-page exhibit).
  Only verdicts issued BEFORE the resolution count as witnessing:
  a market that resolved before our first verdict on it is not
  filed, and grading uses the last pre-resolution verdict — never
  a post-mortem computed in the cycle that lists the resolution;
- perps: a market the desk graded CROWDED/FRAGILE that then unwinds
  (the run cycle detects the unwind from consecutive snapshots —
  funding sign flip or OI collapse — and passes it in).

A market that merely leaves the feed (delisted, rotated out, venue
silence) is recorded as UNKNOWN — never declared dead.  Derivation is
idempotent: run.py persists records keyed by (desk, market_id, cause)
and files each death once.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .calibration import brier_score
from .models import AutopsyRecord


def _stamp_ms(stamp) -> int | None:
    """Snapshot id -> epoch ms, or None when unparseable."""
    try:
        return int(datetime.strptime(stamp, "%Y%m%dT%H%M%SZ")
                   .replace(tzinfo=timezone.utc).timestamp() * 1000)
    except (TypeError, ValueError):
        return None


def derive_autopsies(verdict_history, settlements, unwinds):
    """-> list[models.AutopsyRecord], newest first.

    ``verdict_history``: {market_id: [Verdict dicts, oldest first]} —
    only markets present here were witnessed.  ``settlements``:
    {market_id: verification dict + outcome}.  ``unwinds``:
    {market_id: {kind, detail, snapshot_id}} for perps.
    """
    records = []
    for market_id, result in (settlements or {}).items():
        history = (verdict_history or {}).get(market_id)
        if not history:
            continue  # resolved, but never scored by us: not our death
        outcome = result.get("pascal_outcome")
        # Only verdicts issued BEFORE the resolution witness the
        # death: a verdict computed in the same cycle that first
        # lists the market as resolved is a post-mortem, and grading
        # it would grade a probability nobody published in time.
        res_ms = result.get("resolution_ts_ms")
        if res_ms is not None:
            witnessed = [v for v in history
                         if (_stamp_ms(v.get("snapshot_id")) or 0) <= res_ms]
            if not witnessed:
                continue  # resolved before our first verdict: unwitnessed
            history = witnessed
        last = history[-1]
        brier = None
        if outcome is not None and last.get("fair_price") is not None:
            brier = brier_score(last["fair_price"], outcome)
        cause = "disputed_settlement" if result.get("status") == "disputed" \
            else "resolved"
        records.append(AutopsyRecord(
            desk="prediction", market_id=market_id, cause=cause,
            verdict_at_birth=history[0], verdict_at_peak=last,
            settlement=result, brier=brier))
    for market_id, unwind in (unwinds or {}).items():
        history = (verdict_history or {}).get(market_id)
        if not history:
            continue
        flagged = [v for v in history
                   if v.get("label") in ("CROWDED", "FRAGILE")]
        if not flagged:
            continue  # unwound, but we never called it crowded: not ours
        records.append(AutopsyRecord(
            desk="perps", market_id=market_id, cause="crowd_unwind",
            verdict_at_birth=history[0], verdict_at_peak=flagged[-1],
            settlement={"unwind": unwind}, brier=None))
    records.sort(key=lambda r: (r.desk, r.market_id))
    return records
