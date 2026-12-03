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

TODO(6 Dec): implement both jobs.
"""

from __future__ import annotations


def realisable_value(desk: str, print_value, depth):
    """TODO: -> the value the desk may honestly settle/mark at."""
    raise NotImplementedError("Settlement guard lands 6 Dec (PLAN.md section 5)")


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
    """TODO: -> per-print realisability findings for the autopsy feed."""
    raise NotImplementedError("Settlement verification lands 6 Dec (PLAN.md section 5)")
