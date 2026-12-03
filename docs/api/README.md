# FairPrint trust API (static JSON)

Exported by `fairprint.export_api` from the bureau's own records.
Every payload carries the snapshot timestamp it was derived from.

- `index.json` — snapshot stamp, counts, per-desk summaries
- `verdicts/<market_id>.json` — current verdict per market (both desks):
  score, class, bull/bear evidence, red flags, standing disclosures
- `history/<market_id>.json` — the market's verdict history
- `agent.json` — the paper desk's derived track record (ledger replay)
- `autopsy.json` — resolved markets + unwound crowds, with settlement
  verification results and dispute files
- `calibration.json` — the bureau's own grades: Brier table (prediction),
  crowding hit/miss (perps), n stated

Free during judging. Paid access (x402) is roadmap only.
