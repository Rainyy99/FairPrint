# FairPrint — The Settlement Bureau

A Market Integrity Bureau for Solana perps and prediction markets.

FairPrint watches two small Solana venues end-to-end — **Velocity** perps
and **Pascal** prediction markets — and publishes, for every market it
tracks, a two-sided integrity verdict: the evidence the price is real, and
the strongest evidence it is painted, crowded, or gameable. A paper desk
trades only the verdicts that clear the bar, in a public append-only
ledger. Every market that resolves, and every crowded perp that unwinds,
gets a public autopsy — and the bureau publishes its own calibration next
to the verdicts. Other agents can query the whole record through a free
JSON trust API.

The product is not predictions. The product is *proof about prices*.

Built for the **Solana Perps & Prediction Markets Hackathon**
(hackathons.solana.com) — submissions close 8 Dec 2026, 4:00pm ET.
Main track, one submission covering both desks.

## Docs

- `PLAN.md` — the build plan (product definition, adapters, reuse map,
  scoring sketches, milestones, risks).
- `FEASIBILITY.md` — the data verification behind the plan (Velocity +
  Pascal APIs, verified keyless from the build machine, 3 Dec 2026).
- `PLATFORM.md` — the hackathon platform verification (track structure,
  submission requirements, judging criteria).
- `DESIGN-BRIEF.md` — the design track's brief (identity decision framed
  for 4 Dec).

## Layout

- `fairprint/` — the cycle engine: adapters (`velocity.py`, `pascal.py`),
  scorers (`scoring_perps.py`, `scoring_prediction.py`), the paper desk
  and ledger (`agent.py`), autopsy derivation (`autopsy.py`), settlement
  verification (`settlement.py`), calibration (`calibration.py`), static
  API export (`export_api.py`), orchestration (`run.py`).
- `site/` — the static site (front wire, market pages, desk, morgue,
  calibration board) + the exported JSON trust API under `site/api/`.
- `data/` — raw snapshots, verdict history, the append-only ledger.
- `tests/` — unit tests per module + the data-sanity gate + the real-data
  matrix pattern.

## Disclosure

FairPrint adapts the skeleton of our own earlier hackathon project
(TailScope: ledger engine pattern, autopsy derivation, export/site/test
patterns), copied in and diverged during this hackathon's build window.
All scoring, adapters, settlement verification and calibration are new.
Data: Velocity and Pascal public APIs, keyless, read-only. The desk is
paper-only — it holds no keys and signs nothing.
