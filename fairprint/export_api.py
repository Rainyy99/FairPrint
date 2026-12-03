"""Static JSON trust API export — pattern copied from TailScope.

Exports the bureau's whole public record under site/api/ as static JSON
that other agents can consume (free during judging; x402 is roadmap
only, PLAN.md section 1):

    api/index.json        snapshot stamp, counts, desk summaries
    api/verdicts/<id>.json  per-market current verdict (both desks)
    api/history/<id>.json   per-market verdict history
    api/agent.json          the paper desk's derived track record
    api/autopsy.json        the morgue feed
    api/calibration.json    the bureau's own grades (with n stated)

Every payload carries the snapshot timestamp it was derived from; the
site shows the data's age rather than hiding it.  No number is exported
that is not traceable to a snapshot payload field.

TODO(7 Dec): implement against the live data/ tree.
"""

from __future__ import annotations


def export_all(data_dir, site_api_dir):
    """TODO: read snapshots/verdicts/ledger/autopsies/calibration and
    write the static export set.  Returns the index payload."""
    raise NotImplementedError("Export lands 7 Dec (PLAN.md section 5)")
