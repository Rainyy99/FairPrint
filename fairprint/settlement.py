"""Settlement verification + the settlement guard — FairPrint's new core.

Two jobs (PLAN.md sections 1, 3, 4):

1. VERIFY every settlement against an independent reference:
   - prediction: Pascal's settled outcome (via /markets/resolved) vs
     (a) the mirror's published Polymarket result for the rules text's
     condition ID and (b) the named resolution source in the rules.
     Any deviation -> a published dispute file quoting the rules text.
   - perps: liquidation prints (/stats/liquidations) repriced against
     what the live book could actually pay at that moment.

2. The GUARD (TailScope's realisability guard, generalised): a price is
   honoured in full only while the exit is realisable — perp side, book
   depth at the print covers the desk's exit size; prediction side, book
   depth at the mark covers the desk's paper size.  Below that, the
   realisable value scales with the depth that actually exists.  The
   desk settles and marks at realisable values, and every guarded
   settlement records the print, the settled value, and the depth
   figures in its ledger entry.
"""

from __future__ import annotations


def walk_exit(levels, size_units):
    """Walk a book side to exit ``size_units``.

    ``levels`` are best-first {"price", "size"} dicts in the units of
    the thing held (base asset for perps, contracts for prediction).
    Returns {value, filled_units, unfilled_units, worst_price}:
    ``value`` is the blended per-unit exit price — filled units at
    their walk VWAP, unfilled units at the worst VISIBLE price (the
    most conservative price the book itself prints; the desk never
    invents a price beyond the book).  With no levels at all, value
    is None: there is no realisable exit, and callers must not exit.
    """
    if not levels or size_units is None or size_units <= 0:
        return {"value": None, "filled_units": 0.0,
                "unfilled_units": float(size_units or 0.0),
                "worst_price": None}
    remaining = float(size_units)
    proceeds = 0.0
    filled = 0.0
    worst = None
    for lv in levels:
        if remaining <= 0:
            break
        take = min(remaining, lv["size"])
        proceeds += take * lv["price"]
        filled += take
        remaining -= take
        worst = lv["price"]
    if remaining > 0 and worst is not None:
        proceeds += remaining * worst
    value = proceeds / float(size_units) if filled or worst is not None else None
    return {"value": value, "filled_units": filled,
            "unfilled_units": remaining, "worst_price": worst}


def realisable_value(desk: str, print_value, depth):
    """The value the desk may honestly settle/mark at.

    ``depth`` = {"levels": [...], "size": units held}.  Returns the
    blended realisable per-unit value from walk_exit, or None when
    the book offers no exit at all.  When the book covers the size,
    this equals the walk VWAP (which may differ from the print —
    that difference IS the guard working)."""
    if not depth:
        return None
    result = walk_exit(depth.get("levels") or [], depth.get("size"))
    return result["value"]


def verify_prediction_settlement(market_id, pascal_outcome, rules_screen,
                                 mirror_outcome):
    """Compare Pascal's settled outcome against the mirror's.

    -> {market_id, status, pascal_outcome, mirror_outcome, evidence}
    Statuses:
    - "clean": both published results exist and agree.
    - "disputed": both exist and DISAGREE — a settlement dispute
      file, published with the rules text quoted, never absorbed.
    - "unverifiable": the mirror outcome is unavailable (not closed
      upstream yet, or prices not terminal).  The bureau says so
      rather than grading its own homework — Pascal checking Pascal
      is not verification.
    A market whose own rules were ambiguous is annotated: even a
    "clean" agreement settles a question that was never well-posed.
    """
    evidence = []
    if pascal_outcome is None:
        return {"market_id": market_id, "status": "unverifiable",
                "pascal_outcome": None, "mirror_outcome": mirror_outcome,
                "evidence": ["Pascal has not published an outcome."]}
    if mirror_outcome is None:
        return {"market_id": market_id, "status": "unverifiable",
                "pascal_outcome": pascal_outcome, "mirror_outcome": None,
                "evidence": ["The mirror's settled outcome is not "
                             "available — Pascal's result stands "
                             "unchecked, and the bureau says so."]}
    if pascal_outcome == mirror_outcome:
        status = "clean"
        evidence.append(f"Pascal settled {pascal_outcome} and the "
                        f"Polymarket mirror settled {mirror_outcome} — "
                        f"the two publications agree.")
    else:
        status = "disputed"
        evidence.append(f"SETTLEMENT DISPUTE: Pascal settled "
                        f"{pascal_outcome} but the Polymarket mirror "
                        f"settled {mirror_outcome} for the same "
                        f"condition.")
    if rules_screen and rules_screen.get("ambiguous"):
        evidence.append("Note: this market's own rules screened as "
                        "ambiguous at birth — agreement settles a "
                        "question that was never well-posed.")
    if rules_screen and rules_screen.get("deviation_clause"):
        evidence.append("The rules reserved Pascal a right to resolve "
                        "differently in exceptional circumstances.")
    return {"market_id": market_id, "status": status,
            "pascal_outcome": pascal_outcome,
            "mirror_outcome": mirror_outcome, "evidence": evidence}


def verify_liquidation_prints(prints, books):
    """Per-print realisability findings for perp liquidations.

    Each print carries its own oracle price and its fill amounts, so
    the check needs no timing assumptions: the implied fill price
    (quote / |base|) is compared with the print's own oracle price.
    A fill that executed far from the oracle is a print the book
    invented; a fill at the oracle is a forced exit at a fair price.
    ``books`` (current DLOB state per symbol) is attached as context
    — how much genuine (non-vAMM) depth exists now — never as the
    standard the past print is graded against.
    """
    findings = []
    for p in prints or []:
        base = p.get("base_amount")
        quote = p.get("quote_amount")
        oracle = p.get("oracle_price")
        if not base or quote is None or not oracle:
            continue
        fill_price = quote / abs(base)
        deviation_bps = (fill_price - oracle) / oracle * 10_000
        findings.append({
            "market_id": p.get("market_id"),
            "ts": p.get("ts"),
            "liquidation_id": p.get("liquidation_id"),
            "fill_price": fill_price,
            "oracle_price": oracle,
            "deviation_bps": deviation_bps,
            "bankrupt": bool(p.get("bankrupt")),
            "verdict": ("filled_away_from_oracle" if abs(deviation_bps) > 500
                        else "filled_near_oracle"),
        })
    return findings
