"""FairPrint cycle CLI — fetch, score, settle, export.  One cycle:

    python3 -m fairprint.run [--data-dir data] [--no-fetch]

Cycle order (TailScope's orchestration, extended per PLAN.md section 3):

    1. fetch      velocity + pascal (+ mirror) snapshots under
                  data/raw/ with one shared UTC stamp.  A failed
                  fetch fails the cycle; previous data is untouched.
    2. score      scoring_perps + scoring_prediction (incl. the rules
                  birth screen, cache-first with a per-cycle fetch
                  tranche) -> data/verdicts/<stamp>.json.
    3. settle     settlement verification over newly resolved markets
                  + liquidation-print findings.
    4. desk       agent.process_snapshot over the guarded values ->
                  append-only ledger entries.
    5. autopsy    autopsy.derive_autopsies from history + settlements
                  + detected crowd unwinds -> data/autopsies.json.
    6. calibrate  calibration.calibration_table over graded verdicts
                  (exported in step 7).
    7. export     export_api.export_all -> site/api/.

Snapshot discipline (non-negotiable, PLAN.md section 2): verdicts cite
the snapshot they were computed from; a decision at snapshot T uses
only T's data; no invented numbers, no look-ahead.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import (agent, autopsy, mirror, pascal, rules_cache,
               scoring_perps, scoring_prediction, settlement, snapshots,
               velocity)

RULES_TRANCHE = 200        # new rules fetches per cycle (birth cost)
ACTIVE_TIER_OI = 0.0       # active = OI > 0 or any 24h trade


# ------------------------------------------------------------ history utils

def _verdict_files(data_dir: Path):
    base = Path(data_dir) / "verdicts"
    if not base.is_dir():
        return []
    return sorted(base.glob("*.json"))


def load_history(data_dir: Path):
    """{market_id: [verdict dicts oldest first]} across all cycles."""
    history: dict[str, list] = {}
    for path in _verdict_files(data_dir):
        payload = snapshots.load_json(path)
        for v in payload.get("verdicts") or []:
            history.setdefault(v["market_id"], []).append(v)
    return history


def _prior_inputs(data_dir: Path, stamp: str):
    """The newest verdict file older than ``stamp`` (for divergence
    persistence + unwind baselines), or {}."""
    prior = {}
    for path in _verdict_files(data_dir):
        if path.stem < stamp:
            prior = snapshots.load_json(path)
    return prior


def _fetch_mirrors(data_dir: Path, stamp: str, ppayloads) -> None:
    """Mirror snapshots (active markets + the resolved window) for
    one cycle stamp.  Used by the full cycle and by --fetch-only."""
    records = pascal.market_records(ppayloads["markets"])
    now_ms = int(ppayloads["markets"].get("server_time_ms") or 0)
    shortlist, _ = pascal.build_shortlist(records, now_ms=now_ms)
    active = [m for m in shortlist
              if (m["open_interest"] or 0) > ACTIVE_TIER_OI
              or (m["trades_24h"] or 0) > 0]
    cids = sorted({m["condition_id"] for m in active if m["condition_id"]})
    mirror.fetch_snapshot(data_dir, cids, stamp=stamp)
    resolved = pascal.resolved_records(ppayloads["resolved_24h"])
    rcids = sorted({r["condition_id"] for r in resolved
                    if r["condition_id"]})
    payloads = mirror.fetch_markets(rcids, closed=True)
    writer = snapshots.SnapshotWriter(data_dir / "raw", stamp,
                                      "mirror_closed")
    merged = {}
    for p in payloads:
        merged.update(mirror.normalise(p))
    writer.write_json("closed", {"payloads": payloads,
                                 "normalised": merged},
                      {"url": "gamma closed=true",
                       "fetched_at": snapshots.iso(snapshots.utcnow())},
                      compact=True)
    writer.finish({"condition_ids": len(rcids)})


# ------------------------------------------------------------------- cycle

def run_cycle(data_dir, fetch: bool = True, stamp: str | None = None,
              rules_tranche: int = RULES_TRANCHE) -> dict:
    data_dir = Path(data_dir)
    stamp = stamp or snapshots.snapshot_id()
    summary = {"snapshot_id": stamp}

    if fetch:
        velocity.fetch_snapshot(data_dir, stamp=stamp)
        pascal.fetch_snapshot(data_dir, stamp=stamp)
    vsnap = data_dir / "raw" / "velocity" / stamp
    psnap = data_dir / "raw" / "pascal" / stamp
    vpayloads = velocity.load_snapshot(vsnap)
    ppayloads = pascal.load_snapshot(psnap)

    # ---- prediction universe + shortlist -------------------------------
    records = pascal.market_records(ppayloads["markets"])
    by_symbol = {m["symbol"]: m for m in records}
    now_ms = int(ppayloads["markets"].get("server_time_ms") or 0)
    shortlist, unscored = pascal.build_shortlist(records, now_ms=now_ms)
    active = [m for m in shortlist
              if (m["open_interest"] or 0) > ACTIVE_TIER_OI
              or (m["trades_24h"] or 0) > 0]

    # ---- mirror snapshots -------------------------------------------------
    if fetch:
        _fetch_mirrors(data_dir, stamp, ppayloads)
    mirrors = mirror.load_snapshot(data_dir / "raw" / "mirror" / stamp)
    closed = snapshots.load_json(
        data_dir / "raw" / "mirror_closed" / stamp / "closed.json")["normalised"]

    # ---- rules screens (cache-first, tranche of new fetches) -------------
    cache_dir = data_dir / "rules_cache"
    index = rules_cache._load_index(cache_dir)
    screens: dict[str, dict] = {}
    candidates: list[dict] = []
    seen_symbols: set = set()
    for m in active + shortlist:
        symbol = m["symbol"]
        if symbol in seen_symbols or not m.get("rules_url"):
            continue
        seen_symbols.add(symbol)
        candidates.append(m)
    misses = []
    for m in candidates:
        symbol = m["symbol"]
        if symbol in index:
            screen, _ = rules_cache.screen_for(cache_dir, symbol,
                                               m["rules_url"])
            screens[symbol] = screen
        elif len(misses) < rules_tranche:
            misses.append(m)
    if misses:
        # independent fetches; the cache serialises its own index
        with ThreadPoolExecutor(max_workers=8) as pool:
            fetched = list(pool.map(
                lambda m: rules_cache.screen_for(
                    cache_dir, m["symbol"], m["rules_url"])[0], misses))
        for m, screen in zip(misses, fetched):
            screens[m["symbol"]] = screen
    summary["rules_fetches"] = len(misses)
    summary["rules_screened"] = len(screens)

    # ---- score -------------------------------------------------------------
    prior = _prior_inputs(data_dir, stamp)
    prior_div = (prior.get("prediction_inputs") or {})
    verdicts = scoring_perps.score_snapshot(vpayloads, stamp)
    perps_inputs = {}
    for m in velocity.perp_markets(vpayloads["markets"]):
        series = velocity.funding_series(vpayloads[f"funding_{m['symbol']}"])
        frac = None
        if series and series[-1]["funding_rate"] is not None \
                and series[-1]["oracle_twap"]:
            frac = series[-1]["funding_rate"] / series[-1]["oracle_twap"]
        perps_inputs[m["symbol"]] = {
            "oi_total": (m["oi_long"] or 0) + (m["oi_short_abs"] or 0),
            "funding_fraction": frac,
        }
    books = ppayloads["books"]
    holders = ppayloads["top_holders"]
    prediction_inputs: dict[str, dict] = {}
    for m in shortlist:
        symbol = m["symbol"]
        mrec = mirrors.get(m["condition_id"]) if m["condition_id"] else None
        v = scoring_prediction.score_market(
            m, mrec, screens.get(symbol),
            pascal.book_depth(books, symbol),
            pascal.holder_concentration(holders, symbol),
            stamp,
            prior_divergence_cents=(prior_div.get(symbol) or {}).get(
                "divergence_cents"),
            now_ms=now_ms, mirror_expected=mrec is not None)
        verdicts.append(v)
        # recompute the divergence the scorer used, for persistence
        if mrec is not None and mrec.get("price") is not None:
            print_price = m["mid"] if (m["spread"] is not None
                                       and m["spread"] <= 0.25) \
                else m["mark_price"]
            if print_price is not None:
                prediction_inputs[symbol] = {
                    "divergence_cents": abs(print_price - mrec["price"]) * 100}
    summary["verdicts"] = len(verdicts)

    # ---- settle ------------------------------------------------------------
    resolved = pascal.resolved_records(ppayloads["resolved_24h"])
    # screens for resolved markets, fetched in one parallel batch
    res_missing = [r for r in resolved
                   if r["symbol"] not in screens and r["rules_url"]]
    if res_missing:
        with ThreadPoolExecutor(max_workers=8) as pool:
            fetched = list(pool.map(
                lambda r: rules_cache.screen_for(
                    cache_dir, r["symbol"], r["rules_url"])[0],
                res_missing))
        for r, screen in zip(res_missing, fetched):
            screens[r["symbol"]] = screen
    settlements: dict[str, dict] = {}
    for r in resolved:
        screen = screens.get(r["symbol"])
        mrec = closed.get(r["condition_id"]) if r["condition_id"] else None
        result = settlement.verify_prediction_settlement(
            r["symbol"], r["resolution_price"], screen,
            mrec["resolved_outcome"] if mrec else None)
        result["pascal_outcome"] = r["resolution_price"]
        result["resolution_ts_ms"] = r["resolution_ts_ms"]
        settlements[r["symbol"]] = result
    summary["settlements"] = {s: settlements[s]["status"] for s in settlements}

    idx_map = velocity.market_index_map(vpayloads["markets"])
    liq_records = velocity.liquidation_records(vpayloads["liquidations"],
                                               idx_map)
    liq_findings = settlement.verify_liquidation_prints(liq_records, None)
    summary["liquidation_findings"] = len(liq_findings)

    # ---- persist verdicts ----------------------------------------------------
    verdict_payload = {
        "snapshot_id": stamp,
        "created_at": snapshots.iso(snapshots.utcnow()),
        "verdicts": [v.to_dict() for v in verdicts],
        "prediction_inputs": prediction_inputs,
        "perps_inputs": perps_inputs,
        "settlements": settlements,
        "liquidation_findings": liq_findings,
        "screens": {s: screens[s] for s in screens},
        "unscored": unscored,
    }
    vpath = data_dir / "verdicts" / f"{stamp}.json"
    vpath.parent.mkdir(parents=True, exist_ok=True)
    vpath.write_text(json.dumps(verdict_payload, indent=1, sort_keys=True),
                     encoding="utf-8")

    # ---- desk ------------------------------------------------------------------
    values: dict[str, dict] = {}
    for m in velocity.perp_markets(vpayloads["markets"]):
        symbol = m["symbol"]
        oi_long = m["oi_long"] or 0.0
        oi_short = m["oi_short_abs"] or 0.0
        values[symbol] = {
            "mark": m["mark_price"],
            "book": velocity.book_levels(vpayloads[f"book_{symbol}"]),
            "minority_side": "short" if oi_long >= oi_short else "long",
        }
    verdict_by_id = {v.market_id: v for v in verdicts}
    for m in shortlist:
        symbol = m["symbol"]
        v = verdict_by_id[symbol]
        settled = settlements.get(symbol)
        values[symbol] = {
            "mid": m["mid"],
            "print_price": m["mid"] if (m["spread"] is not None
                                        and m["spread"] <= 0.25)
                           else m["mark_price"],
            "book": pascal.book_levels(books, symbol),
            "fair_price": v.fair_price,
            "divergence_cents": (prediction_inputs.get(symbol) or {}).get(
                "divergence_cents"),
            "rules_ambiguous": bool(screens.get(symbol)
                                    and screens[symbol]["ambiguous"]),
            "settled_outcome": settled["pascal_outcome"] if settled else None,
            "settlement_status": settled["status"] if settled else None,
        }
    # settled markets have left the list — overlay their outcomes so
    # open positions in them can settle this cycle
    for symbol, s in settlements.items():
        base = values.setdefault(symbol, {
            "mid": None, "print_price": None, "book": None,
            "fair_price": None, "divergence_cents": None,
            "rules_ambiguous": False})
        base["settled_outcome"] = s["pascal_outcome"]
        base["settlement_status"] = s["status"]
    ledger_path = data_dir / "agent" / "ledger.json"
    ledger = agent.load_ledger(ledger_path)
    appended = agent.process_snapshot(ledger, verdicts, values)
    agent.save_ledger(ledger, ledger_path)
    summary["ledger_entries_appended"] = len(appended)
    summary["ledger_actions"] = [
        f"{e['kind']}:{e['market_id']}" for e in appended]

    # marks for the export: realisable exit per open position; a
    # position whose market is absent keeps its last known mark —
    # never an invented one (the marks file says which are stale)
    marks_path = data_dir / "agent" / "marks.json"
    marks = {}
    if marks_path.is_file():
        marks = snapshots.load_json(marks_path).get("marks") or {}
    portfolio = agent.derive_portfolio(ledger)
    fresh = {}
    for pos in portfolio["open_positions"]:
        value = values.get(pos["market_id"])
        if value is None:
            continue
        exit_price, _ = agent.position_exit(pos, value)
        if exit_price is not None:
            fresh[pos["market_id"]] = exit_price
    marks.update(fresh)
    marks_path.write_text(json.dumps(
        {"snapshot_id": stamp, "marks": marks,
         "fresh": sorted(fresh.keys())}, indent=1, sort_keys=True),
        encoding="utf-8")

    # ---- autopsy -----------------------------------------------------------------
    history = load_history(data_dir)
    unwinds = _detect_unwinds(data_dir, prior, perps_inputs, history)
    new_records = autopsy.derive_autopsies(history, settlements, unwinds)
    apath = data_dir / "autopsies.json"
    existing = []
    if apath.is_file():
        existing = snapshots.load_json(apath)
    seen = {(r["desk"], r["market_id"], r["cause"]) for r in existing}
    for record in new_records:
        key = (record.desk, record.market_id, record.cause)
        if key not in seen:
            filed = record.to_dict()
            filed["filed_snapshot"] = stamp
            existing.append(filed)
            seen.add(key)
    apath.write_text(json.dumps(existing, indent=1, sort_keys=True),
                     encoding="utf-8")
    summary["autopsies_total"] = len(existing)
    summary["unwinds"] = list(unwinds.keys())

    # ---- export (U6) ---------------------------------------------------------------
    from . import export_api
    index = export_api.export_all(data_dir, data_dir.parent / "site" / "api")
    summary["export_snapshot"] = index["snapshot_id"]
    return summary


def _detect_unwinds(data_dir: Path, prior: dict, current_inputs: dict,
                    history: dict) -> dict:
    """A perp unwinds when a market we previously graded CROWDED /
    FRAGILE shows, against the flagged cycle's own inputs, a funding
    sign flip or an OI collapse >= 30%."""
    unwinds = {}
    prior_inputs = prior.get("perps_inputs") or {}
    for path in _verdict_files(data_dir):
        payload = snapshots.load_json(path)
        inputs_then = payload.get("perps_inputs") or {}
        for v in payload.get("verdicts") or []:
            if v.get("desk") != "perps" \
                    or v.get("label") not in ("CROWDED", "FRAGILE"):
                continue
            symbol = v["market_id"]
            if symbol in unwinds or symbol not in current_inputs:
                continue
            then = inputs_then.get(symbol) or {}
            now = current_inputs[symbol]
            flipped = (then.get("funding_fraction") is not None
                       and now.get("funding_fraction") is not None
                       and then["funding_fraction"] != 0
                       and (then["funding_fraction"] > 0)
                       != (now["funding_fraction"] > 0))
            collapsed = (then.get("oi_total") and now.get("oi_total")
                         is not None
                         and now["oi_total"] <= 0.7 * then["oi_total"])
            if flipped or collapsed:
                unwinds[symbol] = {
                    "kind": "funding_flip" if flipped else "oi_collapse",
                    "detail": {"oi_then": then.get("oi_total"),
                               "oi_now": now.get("oi_total"),
                               "funding_then": then.get("funding_fraction"),
                               "funding_now": now.get("funding_fraction")},
                    "snapshot_id": payload["snapshot_id"],
                }
    return unwinds


def main(argv=None):
    parser = argparse.ArgumentParser(prog="fairprint.run")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--no-fetch", action="store_true",
                        help="reuse the newest stored snapshots")
    parser.add_argument("--fetch-only", action="store_true",
                        help="fetch velocity+pascal+mirror snapshots "
                             "under one fresh stamp and stop (the "
                             "score phase then runs via --no-fetch)")
    args = parser.parse_args(argv)
    data_dir = Path(args.data_dir)
    if args.fetch_only:
        stamp = snapshots.snapshot_id()
        velocity.fetch_snapshot(data_dir, stamp=stamp)
        pascal.fetch_snapshot(data_dir, stamp=stamp)
        ppayloads = pascal.load_snapshot(data_dir / "raw" / "pascal" / stamp)
        _fetch_mirrors(data_dir, stamp, ppayloads)
        print(json.dumps({"fetch_only": stamp}))
        return {"fetch_only": stamp}
    if args.no_fetch:
        vsnap = snapshots.latest_snapshot(data_dir / "raw", "velocity")
        psnap = snapshots.latest_snapshot(data_dir / "raw", "pascal")
        if vsnap is None or psnap is None or vsnap.name != psnap.name:
            raise SystemExit("--no-fetch needs a matched snapshot pair; "
                             f"velocity={vsnap}, pascal={psnap}")
        summary = run_cycle(data_dir, fetch=False, stamp=vsnap.name)
    else:
        summary = run_cycle(data_dir, fetch=True)
    print(json.dumps(summary, indent=1, sort_keys=True))
    return summary


if __name__ == "__main__":
    main()
