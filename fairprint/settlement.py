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
    """TODO: -> settlement dict {status: 'clean'|'disputed', evidence...}.
    A 'disputed' result is published, never silently absorbed."""
    raise NotImplementedError("Settlement verification lands 6 Dec (PLAN.md section 5)")


def verify_liquidation_prints(prints, books):
    """TODO: -> per-print realisability findings for the autopsy feed."""
    raise NotImplementedError("Settlement verification lands 6 Dec (PLAN.md section 5)")
