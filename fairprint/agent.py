"""FairPrint paper desk — the ledger engine.

Pattern copied from TailScope's agent (PLAN.md section 3) and generalised
to two desks.  The desk trades the bureau's OWN verdicts, on paper, and
publishes every decision.  It never holds keys, never signs anything and
never touches a wallet.  Paper only, forever.

Accounting: the ledger (data/agent/ledger.json) is APPEND-ONLY.  Every
action is an entry; portfolio state is DERIVED by replaying entries, so
the numbers can never drift from the record.  Fixes are appended as
CORRECTION entries — originals stand, corrections adjust.

Desk rules (locked 3 Dec 2026, with the scorers):
- OPEN only when a verdict clears the locked bar for its desk (verdict
  class + score floor + zero unresolved red flags) AND a realisable
  exit exists at the entry value (settlement guard, see settlement.py).
  Prediction entries fill by walking the book and only when the
  visible book covers the stake in full — no phantom top-of-book
  fills.
- A prediction market whose birth screen failed on rules ambiguity is
  NEVER traded, however mispriced it looks; when such a market also
  showed a tradeable mispricing, the refusal is published as a NOTE.
- Perps stance: the desk stands on the MINORITY side of a market that
  is BALANCED or LEANING (score >= 70, no flags) — it provides the
  side the crowd is not on, and leaves when the market crowds.
- Prediction stance: the desk trades a first-sighting MISPRICED
  verdict (divergence >= 3c against its own fair price, no flags,
  screen passed) against the Pascal print, toward the fair price.
- CLOSE on the locked exit rules for the desk (verdict decay / class
  change, take-profit, stop-loss, settlement).
- Decisions at snapshot T use only T's data — no look-ahead.  A market
  absent from a snapshot is marked at its last known value, never exited
  at an invented price.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import settlement as _settlement

STARTING_BALANCE = 10_000.0   # paper USD, both desks share one desk book
STAKE_USD = 100.0             # fixed paper stake per position (TailScope rule)

# Locked bars (PLAN.md sections 1, 4; agent docstring above).
PERPS_OPEN_LABELS = ("BALANCED", "LEANING")
PERPS_SCORE_FLOOR = 70.0
PREDICTION_EDGE_CENTS = 3.0
TAKE_PROFIT = 0.50            # +50% of stake
STOP_LOSS = -0.30             # -30% of stake

ENTRY_KINDS = ("OPEN", "CLOSE", "CORRECTION", "NOTE")


class LedgerError(Exception):
    """The ledger exists but cannot be replayed.  Callers refuse to run
    rather than trade on a record they cannot read."""


def load_ledger(path: Path) -> dict:
    """Load the ledger file, or return a fresh one if it does not exist."""
    if not path.is_file():
        return {"version": 1, "starting_balance": STARTING_BALANCE,
                "entries": []}
    try:
        ledger = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise LedgerError(f"unreadable ledger {path}: {exc}") from exc
    if not isinstance(ledger, dict) or not isinstance(
            ledger.get("entries"), list):
        raise LedgerError(f"malformed ledger {path}")
    return ledger


def append_entry(ledger: dict, kind: str, **fields) -> dict:
    """Append one entry.  Entries are never edited or removed after this."""
    if kind not in ENTRY_KINDS:
        raise LedgerError(f"unknown entry kind {kind!r}")
    entry = {"seq": len(ledger["entries"]) + 1, "kind": kind, **fields}
    ledger["entries"].append(entry)
    return entry


def save_ledger(ledger: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ledger, indent=2), encoding="utf-8")


def derive_portfolio(ledger: dict, marks: dict | None = None) -> dict:
    """Replay entries -> {cash, open_positions, closed, realised_pnl,
    equity, anomalies}.

    The replay is MATCHED: a CLOSE removes the most recent unmatched
    OPEN of its market; a CLOSE with nothing to match is an anomaly
    (published, money-inert) — see the 3 Dec derive bug note in the
    ledger.  Open positions are the OPEN entries enriched with their
    derived fields (side, units, entry).  ``marks`` optionally maps
    market_id -> current realisable exit price; with marks, each open
    position gains mark + unrealised_pnl and the portfolio gains an
    equity figure.  Without marks there is no equity — the desk does
    not mark at invented prices.
    """
    open_positions, closed = [], []
    anomalies = []
    cash = float(ledger.get("starting_balance", STARTING_BALANCE))
    realised = 0.0
    for entry in ledger["entries"]:
        if entry["kind"] == "OPEN":
            cash -= float(entry["stake"])
            open_positions.append(dict(entry))
        elif entry["kind"] == "CLOSE":
            # A close matches the most recent unmatched open of the
            # same market.  A close with nothing to match is an
            # ANOMALY (the pre-fix replay never removed closed
            # positions, so the 3 Dec cycles re-closed the same
            # positions repeatedly): it is published as an anomaly
            # and moves no money — the true state is the matched
            # replay, and the ledger keeps the duplicates visible.
            match = None
            for i in range(len(open_positions) - 1, -1, -1):
                if open_positions[i]["market_id"] == entry["market_id"]:
                    match = i
                    break
            if match is None:
                anomalies.append(entry)
                continue
            open_positions.pop(match)
            cash += float(entry["stake"]) + float(entry.get("pnl", 0.0))
            realised += float(entry.get("pnl", 0.0))
            closed.append(entry)
        # CORRECTION adjusts cash/pnl of a prior close; NOTE is inert.
        elif entry["kind"] == "CORRECTION":
            cash += float(entry.get("pnl_delta", 0.0))
            realised += float(entry.get("pnl_delta", 0.0))
    equity = None
    if marks is not None:
        equity = cash
        for pos in open_positions:
            mark = marks.get(pos["market_id"])
            if mark is None:
                equity = None
                break
            pnl = _pnl_at(pos, mark)
            pos["mark"] = mark
            pos["unrealised_pnl"] = pnl
            equity += float(pos["stake"]) + pnl
    return {"cash": cash, "open_positions": open_positions,
            "closed": closed, "realised_pnl": realised, "equity": equity,
            "anomalies": anomalies}


def _pnl_at(position: dict, exit_price: float) -> float:
    """PnL of a position exited at ``exit_price`` (per-unit)."""
    units = float(position["units"])
    entry = float(position["entry_price"])
    side = position["side"]
    if position["desk"] == "perps":
        return (exit_price - entry) * units if side == "long" \
            else (entry - exit_price) * units
    # prediction: the position holds one side of a binary; its price
    # is quoted directly (yes price for "yes", 1-yes for "no" — the
    # caller passes the side's own exit price)
    return (exit_price - entry) * units


def position_exit(position: dict, value: dict):
    """Current realisable exit for one open position.

    ``value`` is the run cycle's per-market value dict (see
    process_snapshot).  Returns (exit_price, walk) or (None, None)
    when the book offers no exit — the position then holds at its
    last known mark, never an invented one.
    """
    book = value.get("book")
    if not book:
        return None, None
    units = float(position["units"])
    if position["desk"] == "perps":
        levels = book["bids"] if position["side"] == "long" else book["asks"]
        walk = _settlement.walk_exit(levels, units)
        return walk["value"], walk
    # prediction
    if position["side"] == "yes":
        walk = _settlement.walk_exit(book["bids"], units)
        return walk["value"], walk
    # holding "no": exit by selling No; No levels derive from Yes asks
    no_levels = sorted(
        ({"price": 1 - lv["price"], "size": lv["size"]} for lv in book["asks"]),
        key=lambda lv: -lv["price"])
    walk = _settlement.walk_exit(no_levels, units)
    return walk["value"], walk


def process_snapshot(ledger: dict, verdicts, values):
    """Apply the locked open/close rules for one snapshot.

    ``values`` maps market_id -> the snapshot's own data for that
    market: perps {mark, book, minority_side}; prediction {mid,
    print_price, book, fair_price, divergence_cents, rules_ambiguous,
    settled_outcome, settlement_status}.  Decisions use nothing else.
    Returns the entries appended.
    """
    by_id = {v.market_id: v for v in verdicts}
    appended = []
    portfolio = derive_portfolio(ledger)
    open_by_id = {p["market_id"]: p for p in portfolio["open_positions"]}
    cash = portfolio["cash"]
    snapshot_id = verdicts[0].snapshot_id if verdicts else None

    # ---- CLOSE pass ----------------------------------------------------
    for market_id, pos in list(open_by_id.items()):
        value = values.get(market_id)
        if value is None:
            continue  # absent this snapshot: hold at last known mark
        verdict = by_id.get(market_id)
        stake = float(pos["stake"])

        # settlement first — it overrides every other exit
        if pos["desk"] == "prediction" \
                and value.get("settled_outcome") is not None:
            outcome = float(value["settled_outcome"])
            exit_price = outcome if pos["side"] == "yes" else 1 - outcome
            pnl = _pnl_at(pos, exit_price)
            appended.append(append_entry(
                ledger, "CLOSE", desk=pos["desk"], market_id=market_id,
                snapshot_id=snapshot_id, stake=stake, pnl=round(pnl, 4),
                exit_price=exit_price, close_reason="settlement",
                settlement_status=value.get("settlement_status")))
            cash += stake + pnl
            del open_by_id[market_id]
            continue

        exit_price, walk = position_exit(pos, value)
        if exit_price is None:
            continue  # no realisable exit: hold
        pnl = _pnl_at(pos, exit_price)
        reason = None
        if verdict is not None and verdict.red_flags:
            reason = "red_flags"
        elif verdict is not None and pos["desk"] == "perps" \
                and verdict.label in ("CROWDED", "FRAGILE"):
            reason = "verdict_decay"
        elif verdict is not None and pos["desk"] == "prediction" \
                and verdict.label in ("UNRESOLVABLE",
                                      "UNTRUSTWORTHY-SETTLEMENT",
                                      "INSUFFICIENT_DATA"):
            # INSUFFICIENT_DATA: the bureau holds no view on this
            # market — a position without a thesis is closed at the
            # realisable price, not held on hope (this is also how
            # the 3 Dec phantom positions unwind).
            reason = "verdict_decay"
        elif pnl >= TAKE_PROFIT * stake:
            reason = "take_profit"
        elif pnl <= STOP_LOSS * stake:
            reason = "stop_loss"
        elif pos["desk"] == "prediction" \
                and (value.get("divergence_cents") is not None
                     and value["divergence_cents"] <= 2.0):
            reason = "thesis_complete"   # the mispricing closed
        elif pos["desk"] == "perps" and verdict is not None \
                and verdict.label == "BALANCED" \
                and pos.get("opened_label") == "LEANING":
            reason = "verdict_decay"
        if reason is None:
            continue
        appended.append(append_entry(
            ledger, "CLOSE", desk=pos["desk"], market_id=market_id,
            snapshot_id=snapshot_id, stake=stake, pnl=round(pnl, 4),
            exit_price=exit_price, close_reason=reason,
            print_price=value.get("mark") or value.get("print_price"),
            guard_filled_units=walk["filled_units"] if walk else None,
            guard_unfilled_units=walk["unfilled_units"] if walk else None))
        cash += stake + pnl
        del open_by_id[market_id]

    # ---- OPEN pass -------------------------------------------------------
    for verdict in verdicts:
        market_id = verdict.market_id
        if market_id in open_by_id:
            continue
        value = values.get(market_id)
        if value is None or cash < STAKE_USD:
            continue
        if verdict.desk == "perps":
            if verdict.label not in PERPS_OPEN_LABELS \
                    or verdict.score < PERPS_SCORE_FLOOR \
                    or verdict.red_flags:
                continue
            mark = value.get("mark")
            side = value.get("minority_side")
            if mark is None or side is None:
                continue
            units = STAKE_USD / mark
            # the bar includes a realisable exit for the would-be size
            probe = {"desk": "perps", "side": side, "units": units}
            exit_price, _ = position_exit(probe, value)
            if exit_price is None:
                continue
            appended.append(append_entry(
                ledger, "OPEN", desk="perps", market_id=market_id,
                snapshot_id=snapshot_id, stake=STAKE_USD, side=side,
                entry_price=mark, units=units,
                verdict_label=verdict.label, verdict_score=verdict.score,
                opened_label=verdict.label))
            cash -= STAKE_USD
            open_by_id[market_id] = {"market_id": market_id}
        else:  # prediction
            # The desk trades the bureau's JUDGEMENT, not a raw price
            # gap: only a MISPRICED verdict (the scorer's disciplined,
            # mirror-based, spread-aware call) may open.  A raw
            # fair-vs-print edge on any other label — above all
            # INSUFFICIENT_DATA, whose "fair" was a reference print —
            # is mark-mid noise on ghost markets (the 3 Dec desk bug:
            # 99 opens, zero of them MISPRICED).
            if verdict.label != "MISPRICED":
                if verdict.red_flags and value.get("rules_ambiguous") \
                        and (value.get("divergence_cents") or 0) \
                        > PREDICTION_EDGE_CENTS:
                    appended.append(append_entry(
                        ledger, "NOTE", desk="prediction",
                        market_id=market_id, snapshot_id=snapshot_id,
                        note="refused: rules screen failed (ambiguous) "
                             "on a market showing a "
                             f"{value['divergence_cents']:.1f}c divergence "
                             "— the desk does not trade unresolvable "
                             "markets, however mispriced they look"))
                continue
            if verdict.red_flags:
                continue
            if value.get("rules_ambiguous"):
                continue
            fair = value.get("fair_price")
            print_price = value.get("print_price")
            book = value.get("book")
            if fair is None or print_price is None or not book:
                continue
            edge_cents = (fair - print_price) * 100
            if abs(edge_cents) < PREDICTION_EDGE_CENTS:
                continue
            if edge_cents > 0:   # Pascal prints cheap vs fair: buy Yes
                levels = book["asks"]
                side = "yes"
            else:                # Pascal prints rich vs fair: buy No —
                # No asks derive from Yes bids (1 - bid), best first
                levels = sorted(
                    ({"price": 1 - lv["price"], "size": lv["size"]}
                     for lv in book["bids"]),
                    key=lambda lv: lv["price"])
                side = "no"
            if not levels:
                continue
            # The entry fills by WALKING the book with the stake, and
            # only when the visible book can absorb the full $100.
            # A fill the book cannot pay for is a phantom, however
            # good the top print looks (the entry-side twin of the
            # exit guard in settlement.py).
            if levels[0]["price"] <= 0 or levels[0]["price"] >= 1:
                continue
            remaining, units, spent = STAKE_USD, 0.0, 0.0
            for lv in levels:
                if lv["price"] <= 0 or lv["price"] >= 1:
                    break
                take = min(lv["size"], remaining / lv["price"])
                units += take
                spent += take * lv["price"]
                remaining -= take * lv["price"]
                if remaining <= 1e-9:
                    break
            if remaining > 1e-6 or units <= 0:
                continue  # the book cannot cover the desk's stake
            entry_price = spent / units
            probe = {"desk": "prediction", "side": side, "units": units}
            exit_price, _ = position_exit(probe, value)
            if exit_price is None:
                continue
            appended.append(append_entry(
                ledger, "OPEN", desk="prediction", market_id=market_id,
                snapshot_id=snapshot_id, stake=STAKE_USD, side=side,
                entry_price=entry_price, units=units,
                verdict_label=verdict.label, verdict_score=verdict.score,
                opened_label=verdict.label))
            cash -= STAKE_USD
            open_by_id[market_id] = {"market_id": market_id}
    return appended
