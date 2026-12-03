"""FairPrint cycle CLI — fetch, score, settle, export.  One cycle:

    python3 -m fairprint.run [--data-dir data] [--no-fetch]

Cycle order (TailScope's orchestration, extended per PLAN.md section 3):

    1. fetch      velocity.fetch_* + pascal.fetch_* -> one immutable
                  raw snapshot under data/raw/ (UTC stamp).  A failed
                  fetch fails the cycle; previous data is untouched.
    2. score      scoring_perps + scoring_prediction (incl. the rules
                  birth screen for new Pascal markets) -> verdicts
                  appended to data/verdicts/<stamp>.json.
    3. settle     settlement.verify_* over newly resolved markets and
                  new liquidation prints -> settlement results +
                  dispute files.
    4. desk       agent.process_snapshot over the guarded values ->
                  append-only ledger entries.
    5. autopsy    autopsy.derive_autopsies from history + settlements.
    6. calibrate  calibration tables from newly graded verdicts.
    7. export     export_api.export_all -> site/api/.

Snapshot discipline (non-negotiable, PLAN.md section 2): verdicts cite
the snapshot they were computed from; a decision at snapshot T uses only
T's data; no invented numbers, no look-ahead.

TODO(4-6 Dec): wire the steps as the adapters/scorers land.
"""

from __future__ import annotations


def main(argv=None):
    raise NotImplementedError("Cycle wiring lands with the adapters (PLAN.md section 5)")


if __name__ == "__main__":
    main()
