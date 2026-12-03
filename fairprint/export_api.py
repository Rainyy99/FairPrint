"""Static JSON trust API export — pattern copied from TailScope.

Exports the bureau's whole public record under site/api/ as static JSON
that other agents can consume (free during judging; x402 is roadmap
only, PLAN.md section 1):

    api/index.json          snapshot stamp, counts, desk summaries
    api/verdicts/<id>.json  per-market current verdict (both desks)
    api/history/<id>.json   per-market verdict history
    api/agent.json          the paper desk's derived track record
    api/autopsy.json        the morgue feed
    api/calibration.json    the bureau's own grades (with n stated)
    api/unscored.json       markets listed as unscored, with reasons —
                            the universe is never silently dropped

Every payload carries the snapshot timestamp it was derived from; the
site shows the data's age rather than hiding it.  No number is
exported that is not traceable to a snapshot payload field.
"""

from __future__ import annotations

import json
import shutil
from collections import Counter
from pathlib import Path

from . import agent as _agent
from . import calibration as _calibration
from . import scoring_perps as _perps
from . import snapshots


def _load_history(data_dir: Path) -> dict:
    history: dict[str, list] = {}
    base = data_dir / "verdicts"
    if base.is_dir():
        for path in sorted(base.glob("*.json")):
            payload = snapshots.load_json(path)
            for v in payload.get("verdicts") or []:
                history.setdefault(v["market_id"], []).append(v)
    return history


def _write(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=1, sort_keys=True),
                    encoding="utf-8")


def export_all(data_dir, site_api_dir):
    """Read snapshots/verdicts/ledger/autopsies/calibration and write
    the static export set.  Returns the index payload."""
    data_dir = Path(data_dir)
    site_api_dir = Path(site_api_dir)
    verdict_files = sorted((data_dir / "verdicts").glob("*.json"))
    if not verdict_files:
        raise ValueError("no verdict files — run a cycle first")
    current = snapshots.load_json(verdict_files[-1])
    stamp = current["snapshot_id"]
    verdicts = current["verdicts"]
    history = _load_history(data_dir)
    perps_labels = Counter(v["label"] for v in verdicts
                           if v["desk"] == "perps")
    pred_labels = Counter(v["label"] for v in verdicts
                          if v["desk"] == "prediction")

    # ---- desk ------------------------------------------------------------
    ledger = _agent.load_ledger(data_dir / "agent" / "ledger.json")
    marks_payload = {}
    marks_path = data_dir / "agent" / "marks.json"
    if marks_path.is_file():
        marks_payload = snapshots.load_json(marks_path)
    marks = marks_payload.get("marks") or {}
    portfolio = _agent.derive_portfolio(ledger, marks)
    agent_payload = {
        "snapshot_id": stamp,
        "starting_balance": ledger.get("starting_balance"),
        "cash": portfolio["cash"],
        "equity": portfolio["equity"],
        "realised_pnl": portfolio["realised_pnl"],
        "open_positions": portfolio["open_positions"],
        "closed_positions": portfolio["closed"],
        "anomalies": portfolio.get("anomalies") or [],
        "notes": [e for e in ledger["entries"] if e["kind"] == "NOTE"],
        "entries_total": len(ledger["entries"]),
        "marks_freshness": {
            "fresh": marks_payload.get("fresh") or [],
            "note": "positions not in 'fresh' are marked at their last "
                    "known realisable value, never an invented one",
        },
    }
    _write(site_api_dir / "agent.json", agent_payload)

    # ---- autopsies ----------------------------------------------------------
    autopsies = []
    apath = data_dir / "autopsies.json"
    if apath.is_file():
        autopsies = snapshots.load_json(apath)
    _write(site_api_dir / "autopsy.json",
           {"snapshot_id": stamp, "count": len(autopsies),
            "records": autopsies})

    # ---- calibration -----------------------------------------------------------
    graded = []
    for r in autopsies:
        if r.get("desk") != "prediction":
            continue
        peak = r.get("verdict_at_peak") or {}
        outcome = (r.get("settlement") or {}).get("pascal_outcome")
        if peak.get("fair_price") is not None and outcome is not None:
            graded.append({"market_id": r["market_id"],
                           "fair_price": peak["fair_price"],
                           "outcome": outcome,
                           "snapshot_id": peak.get("snapshot_id"),
                           "basis": peak.get("fair_price_basis")})
    pred_cal = _calibration.calibration_table(graded)
    perps_cal = _calibration.crowding_calibration(history, autopsies, stamp)
    _write(site_api_dir / "calibration.json", {
        "snapshot_id": stamp,
        "prediction": pred_cal,
        "perps_crowding": perps_cal,
        "desk_realised_pnl": portfolio["realised_pnl"],
        "note": "Paper PnL is published next to calibration, never "
                "instead of it. A bureau that is well-calibrated and "
                "slightly losing is succeeding; one that is winning "
                "and uncalibrated is lucky.",
    })

    # ---- per-market verdicts + history -----------------------------------------
    for sub in ("verdicts", "history"):
        target = site_api_dir / sub
        if target.is_dir():
            shutil.rmtree(target)
        target.mkdir(parents=True, exist_ok=True)
    screens = current.get("screens") or {}
    pred_inputs = current.get("prediction_inputs") or {}
    for v in verdicts:
        payload = dict(v)
        if v["desk"] == "prediction":
            payload["rules_screen"] = screens.get(v["market_id"])
            payload["divergence_cents"] = (pred_inputs.get(v["market_id"])
                                           or {}).get("divergence_cents")
            payload["standing_note"] = None
        else:
            payload["venue_disclosure"] = _perps.VENUE_DISCLOSURE
        _write(site_api_dir / "verdicts" / f"{v['market_id']}.json", payload)
        _write(site_api_dir / "history" / f"{v['market_id']}.json",
               {"market_id": v["market_id"], "desk": v["desk"],
                "verdicts": history.get(v["market_id"], [])})

    _write(site_api_dir / "unscored.json",
           {"snapshot_id": stamp, "count": len(current.get("unscored") or []),
            "markets": current.get("unscored") or []})

    # ---- the wire (front-page selection) --------------------------------------
    def wire_payload(v):
        payload = dict(v)
        if v["desk"] == "prediction":
            payload["rules_screen"] = screens.get(v["market_id"])
            payload["divergence_cents"] = (pred_inputs.get(v["market_id"])
                                           or {}).get("divergence_cents")
        else:
            payload["venue_disclosure"] = _perps.VENUE_DISCLOSURE
        return payload

    perps_wire = [wire_payload(v) for v in verdicts if v["desk"] == "perps"]
    pred_sorted = sorted(
        (v for v in verdicts if v["desk"] == "prediction"),
        key=lambda v: (len(v["red_flags"]),
                       abs((pred_inputs.get(v["market_id"]) or {})
                           .get("divergence_cents") or 0),
                       v["score"]),
        reverse=True)
    _write(site_api_dir / "wire.json", {
        "snapshot_id": stamp,
        "perps": perps_wire,
        "prediction_highlights": [wire_payload(v) for v in pred_sorted[:20]],
        "prediction_total": sum(pred_labels.values()),
    })

    # ---- index ---------------------------------------------------------------------
    settlements = current.get("settlements") or {}
    index = {
        "snapshot_id": stamp,
        "created_at": current.get("created_at"),
        "desks": {
            "perps": {"markets": sum(perps_labels.values()),
                      "labels": dict(perps_labels),
                      "venue_disclosure": _perps.VENUE_DISCLOSURE},
            "prediction": {"scored": sum(pred_labels.values()),
                           "labels": dict(pred_labels),
                           "unscored": len(current.get("unscored") or [])},
        },
        "desk": {"cash": portfolio["cash"], "equity": portfolio["equity"],
                 "open": len(portfolio["open_positions"]),
                 "closed": len(portfolio["closed"]),
                 "realised_pnl": portfolio["realised_pnl"]},
        "settlements_this_cycle": {
            s: settlements[s]["status"] for s in settlements},
        "autopsies": len(autopsies),
        "calibration": {"prediction_n": pred_cal["n"],
                        "perps_crowding": perps_cal["counts"]},
    }
    _write(site_api_dir / "index.json", index)
    return index
