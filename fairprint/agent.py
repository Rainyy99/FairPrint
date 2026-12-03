"""FairPrint paper desk — the ledger engine.

Pattern copied from TailScope's agent (PLAN.md section 3) and generalised
to two desks.  The desk trades the bureau's OWN verdicts, on paper, and
publishes every decision.  It never holds keys, never signs anything and
never touches a wallet.  Paper only, forever.

Accounting: the ledger (data/agent/ledger.json) is APPEND-ONLY.  Every
action is an entry; portfolio state is DERIVED by replaying entries, so
the numbers can never drift from the record.  Fixes are appended as
CORRECTION entries — originals stand, corrections adjust.

Desk rules (to lock with the scorers, 5-6 Dec; the shape is TailScope's):
- OPEN only when a verdict clears the locked bar for its desk (verdict
  class + score floor + zero unresolved red flags) AND a realisable exit
  exists at the entry value (settlement guard, see settlement.py).
- A prediction market whose birth screen failed on rules ambiguity is
  NEVER traded, however mispriced it looks.
- CLOSE on the locked exit rules for the desk (verdict decay / class
  change, take-profit, stop-loss, settlement).
- Decisions at snapshot T use only T's data — no look-ahead.  A market
  absent from a snapshot is marked at its last known value, never exited
  at an invented price.
"""

from __future__ import annotations

import json
from pathlib import Path

STARTING_BALANCE = 10_000.0   # paper USD, both desks share one desk book
STAKE_USD = 100.0             # fixed paper stake per position (TailScope rule)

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


def derive_portfolio(ledger: dict) -> dict:
    """Replay entries -> {cash, equity inputs, open_positions, closed}.

    TODO(6 Dec): full replay with per-desk position derivation, marks at
    last known values, and CORRECTION adjustment — port TailScope's
    derive_portfolio semantics onto models.Position (desk-aware).
    """
    open_positions, closed = [], []
    cash = float(ledger.get("starting_balance", STARTING_BALANCE))
    for entry in ledger["entries"]:
        if entry["kind"] == "OPEN":
            cash -= float(entry["stake"])
            open_positions.append(entry)
        elif entry["kind"] == "CLOSE":
            cash += float(entry["stake"]) + float(entry.get("pnl", 0.0))
            closed.append(entry)
        # CORRECTION adjusts cash/pnl of a prior close; NOTE is inert.
        elif entry["kind"] == "CORRECTION":
            cash += float(entry.get("pnl_delta", 0.0))
    return {"cash": cash, "open_positions": open_positions,
            "closed": closed}


def process_snapshot(ledger: dict, verdicts, values):
    """TODO(6 Dec): apply the locked open/close rules for one snapshot.
    ``values`` maps market_id -> the snapshot's own realisable value for
    that market (post settlement-guard); decisions use nothing else."""
    raise NotImplementedError("Desk wiring lands 6 Dec (PLAN.md section 5)")
