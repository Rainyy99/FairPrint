"""Autopsy derivation — the morgue feed.

Pattern copied from TailScope's autopsy (PLAN.md section 3): the feed is
DERIVED from verdict history + settlement results, never hand-written,
and it files only deaths our own records witnessed:

- prediction: a shortlisted market that resolves (settlement.py result
  attached) — including disputed settlements, which are the bureau's
  front-page exhibits;
- perps: a market the desk graded CROWDED/FRAGILE that then unwinds
  (funding flip, OI collapse, liquidation cluster) within the grading
  window.

A market that merely leaves the feed (delisted, rotated out, venue
silence) is recorded as UNKNOWN — never declared dead.

TODO(6 Dec): derive from data/verdicts/ history + settlement results.
"""

from __future__ import annotations


def derive_autopsies(verdict_history, settlements, unwinds):
    """TODO: -> list[models.AutopsyRecord], newest first."""
    raise NotImplementedError("Autopsy derivation lands 6 Dec (PLAN.md section 5)")
