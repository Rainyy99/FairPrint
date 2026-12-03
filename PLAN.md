# BUILD PLAN — Solana Perps & Prediction Markets Hackathon

**Deadline: 9 Dec 2026, 04:00 WIB.** Pool $50,000, 6 paid places.
**Concept (locked by owner):** a *Market Integrity Bureau* — one bureau, two
desks (perps + prediction), one end-to-end lifecycle, run in public.
**This is a separate new repo/project.** It never touches the TailScope repo;
TailScope code is *copied in* as a skeleton, then diverged.

Data grounding: `FEASIBILITY.md` (verified live from the build VM, 3 Dec 2026,
keyless, no accounts). Drift is dead — perps run on **Velocity DEX** (Drift's
rebuilt successor), prediction runs on **Pascal**.

---

## 1. Product definition

### Name candidates (bureau-voiced; pick one on day 1, do not bikeshed)

1. **The Settlement Bureau** — names the end of the lifecycle, where integrity
   is decided; works for both desks (perps liquidations are forced settlements).
2. **FairPrint** — every price is a "print"; the bureau's question is whether
   the print was fair. Short, brandable, works as a domain/API name.
3. **The Odds Morgue** — leans into the autopsy identity TailScope proved;
   strongest voice, weakest fit for the perps desk's live-verdict side.

Recommendation: **FairPrint** as the product name, "The Settlement Bureau" as
the site masthead voice. (Owner decides.)

### What it is (one paragraph)

FairPrint watches two small Solana venues end-to-end — Velocity perps and
Pascal prediction markets — and publishes, for every market it tracks, a
two-sided integrity verdict: the evidence the price is real, and the strongest
evidence it is painted, crowded, or gameable. A paper desk trades only the
verdicts that clear the bar, in a public append-only ledger. Every market that
resolves, and every crowded perp that unwinds, gets a public autopsy: was our
verdict right, was the settlement honest, where did we misread. The bureau's
own calibration — how often its verdicts were right, scored properly — is
published next to the verdicts, and other agents can query the whole record
through a free JSON trust API. The product is not predictions. The product is
*proof about prices*.

### The lifecycle, mapped per desk

| Stage | Perps desk (Velocity) | Prediction desk (Pascal) |
|---|---|---|
| **1. Birth screen** | Market appears in `/stats/markets` (5 perps today; screen is a standing check, not a launch event): book depth vs OI, mark–oracle spread at first sight, funding already extreme at birth = flagged | Every new market in `/api/v1/markets`: fetch its `rules_url` full text; screen for named resolution source, unambiguous settlement (1/0/0.5 stated), fallback sources, and the exchange's reserved-deviation clause. Markets with vague rules are flagged **at birth**, before any position |
| **2. Two-sided verdict** | Crowding verdict per perp, each cycle: funding-rate level + persistence, OI long/short asymmetry, book depth on the crowded side, mark–oracle divergence. Bull case ("flow is informed") and bear case ("crowd is painted into a corner") printed from the same inputs | Mispricing verdict per scored market: Pascal mark vs the Polymarket mirror's price (for the 97% mirrored), vs base rate where a reference exists; spread width, OI concentration (top-holders), long/short interest imbalance. Both cases printed |
| **3. Paper desk** | Opens a paper position *against or with* a verdict only when it clears the locked bar (verdict class + score floor + zero unresolved red flags + realisable exit exists). Fixed paper stake, locked exit rules. Append-only ledger, corrections appended, originals stand | Same desk, same ledger, same rules. A market whose birth screen failed on rules ambiguity is **never** traded, however mispriced it looks — that refusal is itself published |
| **4. Flow forensics** | Per-trade flow from `/market/{symbol}/trades`: is new flow adding to the crowded side or fading it? One-wallet dominance in recent flow (txSig clustering), flow vs book depth (can this flow even exit?) | Trades + book changes from `/trades` and `/books` for the ~41 markets/day that actually trade: odds moves on real notional vs odds moves on dust; book pulled or stacked around news |
| **5. Settlement verification** | Liquidation prints from `/stats/liquidations`: forced exits settled at mark/oracle, or at prices a thin book invented? The realisability guard reprices every forced exit against what the book could actually pay | At resolution: pull `/api/v1/markets/resolved`, compare Pascal's settled outcome against (a) the mirror's published Polymarket result (condition ID from the rules text) and (b) the named resolution source in the rules (e.g. Pyth). Any deviation = a settlement dispute file, published with the rules text quoted |
| **6. Autopsy + calibration** | Every crowded verdict that unwinds (cascade or orderly) gets an autopsy: verdict at birth, peak crowding, what the flow said, how the exit actually settled | Every resolved market the desk scored or traded gets an autopsy: verdict, settlement check result, and the desk's own forecast scored (Brier) against the outcome |
| **7. Trust API** | Static JSON under `api/`: per-market verdict + history, desk track record, autopsy feed, **calibration record** — free during judging, x402 as roadmap only | Same export, one API for both desks |

---

## 2. Data adapters

One adapter per venue, both keyless, both verified in `FEASIBILITY.md`.
Cycle cadence **every 2 hours** (12 cycles/day), matching TailScope.

### Velocity adapter (perps desk)

Base: `https://data.velocity.exchange`, book: `https://dlob.velocity.exchange`

| Call | Purpose | Per cycle |
|---|---|---|
| `GET /stats/markets` | All 5 perps: mark, oracle, OI long/short, funding long/short + 24h, volume | 1 |
| `GET /market/{symbol}/fundingRates` | Hourly funding series (cursor pagination; dated partitions for backfill) | 5 (latest page each) |
| `GET /market/{symbol}/trades` | Per-trade flow since last snapshot | 5 |
| `GET /market/{symbol}/candles/60` | Hourly fill + oracle OHLC | 5 |
| `GET /stats/liquidations` | Forced-exit prints for settlement verification | 1 |
| `GET https://dlob.velocity.exchange/l2?marketName={symbol}&depth=…` | Live book depth for realisability checks | 5 |

≈22 calls/cycle. No key, no stated rate limit (docs declare none); be polite
anyway (sequential, cached `/stats/*` respected). **Use the `/market/{symbol}/…`
routes** — the docs' `/fundingRates?symbol=` example forms 404 on the live host.
Backfill on day 1: funding + candles history via dated partitions so verdicts
start with context, not amnesia.

### Pascal adapter (prediction desk)

Base: `https://data.pascal.trade/api/v1`

| Call | Purpose | Per cycle |
|---|---|---|
| `GET /markets` | Full list (7.36 MB): bid/ask, mark, OI, long/short interest, resolution time, `rules_url`, 24h/all-time stats | 1 |
| `GET /books?symbols=…` | Depth for scored/traded shortlist only | batched, shortlist only |
| `GET /trades?symbols=…` | Flow for shortlist + any market with a big odds move | batched |
| `GET /top-holders` | OI concentration for scored markets | shortlist only |
| `GET /markets/resolved?lookback=…` | Settlements since last cycle → settlement verification + calibration | 1 |
| `GET {rules_url}` | Full resolution terms — fetched **once per market at birth**, cached, hash-stamped | new markets only |

Universe discipline: 4,348 markets is a liability, not a feature. The desk
scores a **shortlist** — markets with a live two-sided book AND (OI > 0 or any
24h trade or resolving within 30 days) — expected in the low hundreds; the
rest are listed as *unscored — no book / no interest*, never silently dropped.
Mirror reference prices: Polymarket's public price for the mirror condition
(the rules text carries the condition ID) — day-1 task to verify a keyless
Polymarket read for the mirror set; if it fails, mispricing falls back to
spread/OI-internal signals only and the plan says so honestly.

### Snapshot discipline (copied from TailScope, non-negotiable)

- Every cycle writes one immutable snapshot (UTC timestamp ID) of raw payloads
  before any scoring; verdicts cite the snapshot they were computed from.
- Every exported number is traceable to a payload field; the site shows the
  data's age. **No invented numbers, no look-ahead**: a verdict uses only data
  the desk had at that cycle.
- Failed fetch = failed cycle, logged, previous data untouched. Never patch
  data to make a cycle pass.

---

## 3. Reuse map (TailScope → FairPrint)

Copy the skeleton into the new repo on day 1; rename the package; diverge.

| TailScope component | Verdict | Notes |
|---|---|---|
| `tailscope/agent.py` — paper desk + append-only ledger engine | **Copy as-is** (rename) | Locked rules pattern (open bar, exit priority, CORRECTION entries, originals stand) carries over verbatim; only the verdict interface changes |
| `tailscope/autopsy.py` — autopsy derivation from history | **Copy as-is** (pattern) | "Deaths our records witnessed only; rotated-out = unknown, never declared dead" rule carries over → resolved-vs-delisted discipline on Pascal |
| `tailscope/export_api.py` + `site/api/` static JSON pattern | **Copy as-is** | Same export shape: index, per-market verdict files, history, agent.json, autopsy.json; add calibration.json |
| `site/` shell (index.html, assets, ticker-bureau design system) | **Copy as-is** (re-skin) | Proven phone-readable layout; new masthead/name, same components: wire, per-market page, order slip, desk ledger, morgue |
| `tailscope/run.py` cycle orchestration (fetch → score → agent → autopsy → export) | **Copy as-is** (pattern) | Add the settlement-verification + calibration steps between autopsy and export |
| Realisability guard (`agent.py`, round-15) | **Copy, generalise** | Becomes the **settlement guard**: perp side — reprice forced/liquidation exits against live book depth; prediction side — a market's mark is only "realisable" if book depth at that price covers the desk's paper size |
| `tests/` pattern: unit tests per module + data-sanity gate + real-data matrix + staleness/held-coverage gates | **Copy as-is** (pattern) | Matrix renders *every* live market/position/autopsy from the real exports each cycle; sanity gate (no dup pairs, no zero-reserve on the wire) re-derived for the new fields |
| Video pipeline (mockup-first storyboard → narrated build) | **Copy as-is** (process) | Same discipline that produced the TailScope v31 film: storyboard approved before build, real numbers only |
| `tailscope/fetch.py` + `api.py` (GeckoTerminal client) | **New** | Replaced by the two adapters in §2 |
| `tailscope/scoring.py` (pool scoring) | **New** | Two new scorers, §4. The *shape* (0–100, two-sided evidence, red-flag subtractions) is copied; the inputs are all new |
| `tailscope/models.py` | **Adapt** | Verdict/position/autopsy records gain desk + market-type fields; ledger record unchanged |
| Calibration computation | **New** | §4.3 — no TailScope equivalent |
| Rules-text screen (Pascal birth screen) | **New** | Fetch + hash + checklist-parse of `rules_url` Markdown; ambiguity flags from §4.2 |

---

## 4. Scoring sketches

Same verdict grammar as TailScope: score 0–100, label, bull evidence and bear
evidence computed from the same inputs, red flags subtract and can veto.
Thresholds below are *starting* values — day-2 task is to backtest them
against the backfilled history and lock them before the desk trades.

### 4.1 Perps verdict (per market, per cycle) — "how crowded / how fragile"

Inputs (all from §2 Velocity calls):
- Funding rate now (long/short), 24h mean, and % of last 72 hourly records
  with the same sign (persistence).
- OI asymmetry: |long − short| / (long + short); OI level vs its own 7d mean.
- Book depth within ±1% / ±2% of mark, per side (DLOB L2).
- Mark–oracle divergence (bps) now and over the candle window.
- 24h volume vs OI (turnover), recent trade-flow side imbalance.

Red flags (each subtracts; two or more = desk cannot open):
- **Funding extreme**: |funding| beyond the market's own 95th percentile of
  the backfilled series, same sign ≥ 12h.
- **One-sided crowd**: OI asymmetry > 0.5 (e.g. SOL-PERP at feasibility time:
  842 long vs −1,261 short ≈ 0.20 — elevated shorts, not yet a flag; the
  scale must be honest about how small this venue is).
- **Thin exit**: book depth on the crowded side within ±2% < the paper
  position's exit size ×3 — the crowd cannot all leave; cascade fuel.
- **Mark–oracle divergence** > 50 bps sustained over 3+ candles (the venue's
  own price disagreeing with its oracle).
- **Venue risk flag** (standing, disclosed on every perp verdict): venue
  paused 25–26 Nov 2026; deposits suspended. Not a score input — a permanent
  disclosure line, so the bureau never pretends the venue is bigger than it is.

Verdict classes: **BALANCED / LEANING / CROWDED / FRAGILE** (crowding axis),
each with the two-sided evidence block.

### 4.2 Prediction verdict (per shortlisted market, per cycle) — "is this price real, and will it settle honestly"

Inputs:
- Pascal mark / mid vs mirror reference (Polymarket price for the same
  condition ID), in cents.
- Spread (bid/ask) and book depth at best levels.
- OI and long/short interest split; top-holder concentration (`/top-holders`).
- 24h trades + notional (stats block), time to expected resolution.
- **Rules screen result** (from birth): named source present? settlement
  values stated? fallback stated? deviation clause present? question wording
  single-interpretation?

Red flags:
- **Mirror divergence**: |Pascal mid − Polymarket price| > 5¢ sustained over
  2+ cycles with no corresponding news move in the mirror itself (one venue
  is painting, or one is stale — either way the price is not trustworthy).
- **Unresolvable as written**: rules lack a named source, or the question
  admits two readings — desk veto regardless of price.
- **Deviation clause + thin book**: exchange reserves the right to resolve
  differently *and* the book is thin enough to make an appeal uneconomic.
- **Concentrated OI**: top holders control a settlement-relevant share on
  one side (from `/top-holders`).
- **Dust-priced certainty**: mark ≥ 97¢ or ≤ 3¢ on a market whose resolution
  is > 30 days out and whose source has not published anything yet — the
  "certain" price is a guess wearing a suit.

Verdict classes: **TRUSTED / PRICED-RIGHT / MISPRICED / UNRESOLVABLE /
UNTRUSTWORTHY-SETTLEMENT**, with evidence both ways.

### 4.3 Calibration — the bureau grades itself

- Every prediction verdict that implies a probability (the desk's fair-price
  estimate) is stored with its timestamp. At settlement, score it:
  **Brier score** per verdict and a running mean; publish a calibration
  table (predicted bucket vs realised frequency) in `api/calibration.json`
  and on the site.
- Perp side: crowding verdicts are graded on outcome — did a CROWDED/FRAGILE
  market actually unwind (funding flip, OI collapse ≥ 30%, liquidation cluster)
  within 72h? Hit/miss published the same way.
- The desk's paper PnL is published *next to* calibration, never instead of
  it. A bureau that is well-calibrated and slightly losing is succeeding;
  one that is winning and uncalibrated is lucky. That sentence goes in the
  submission text.

---

## 5. Milestones (3 Dec → 8 Dec; deadline 9 Dec 04:00 WIB)

Build days assume the TailScope skeleton copies over on day 1 — the schedule
below is only possible because of that reuse. Submission target: **8 Dec**,
one buffer day before the deadline.

**Owner's correction (3 Dec): the slow parts are design and video, not
concept or code.** The code track below therefore runs with two parallel
tracks that start early and never wait for the code to finish: design from
4 Dec, video storyboard + mockups across 5–6 Dec (against the design track's
frames, with placeholder-then-real numbers), final render 7–8 Dec once the
desk has real cycles to show.

| Day | Code track | Design track (parallel) | Video track (parallel) |
|---|---|---|---|
| **Thu 3 Dec (tonight)** | Owner locks name (FairPrint) + this plan. **Submission-platform verification (see §7 + PLATFORM.md) — done first, before code.** Create the new repo (separate from TailScope). Copy skeleton (ledger, autopsy, export, site shell, test patterns), rename package. DESIGN-BRIEF.md written | Brief exists (in the scaffold); no design work yet tonight | — |
| **Fri 4 Dec** | Velocity adapter + Pascal adapter live against real endpoints; snapshot discipline in place; day-1 backfill (Velocity funding/candle partitions; Pascal full list + rules fetch for shortlist). Raw-data sanity gate green on real payloads | **Design track starts.** Direction decision framed in DESIGN-BRIEF.md (adapt the 1920s ticker-bureau identity vs a FairPrint-native direction) → owner pick; design shortlist/mockups of the key frames (masthead, wire, market page, desk, morgue, calibration board) against the copied site shell | — |
| **Sat 5 Dec** | Perps scorer + prediction scorer (incl. rules screen) with unit tests; thresholds drafted from backfill. First full cycle runs end-to-end on real data; verdicts render on the copied site shell (real-data matrix green) | Chosen direction applied to the site shell; components re-skinned (masthead, verdict cards, order slip, ledger, autopsy) | **Storyboard drafted** on the mockup-first discipline: scenes mapped to the lifecycle, frame mockups built from the design track's frames with the day's real exports; owner approval pass |
| **Sun 6 Dec** | Paper desk wired to both scorers (locked rules, realisability/settlement guard); ledger + autopsy derivation live; settlement verification against `/markets/resolved` + liquidation prints. Cycle cron starts (2h) — track record begins accruing | Design polish + phone-readability pass on live data (every market/position/autopsy rendered, the TailScope QA lesson) | **Storyboard mockups completed + approved**; narration script drafted; voice picked |
| **Mon 7 Dec** | Calibration computation + calibration.json + site pages (wire, market pages, desk, morgue, calibration board); trust API frozen. Full audit pass: unit suite + matrix + sanity over the live exports; fixes only from audit findings | Final design freeze; any audit-driven layout fixes | **Final render begins**: narrated build with the freshest real numbers; stills verified frame-by-frame |
| **Tue 8 Dec** | Submission package assembled against the *verified* form fields (PLATFORM.md) | — | **Final render delivered** + **submission submitted by evening**. 9 Dec 04:00 remains pure buffer |

Bittensor CP#2 is a minutes-long update inside its 13–22 Dec window — it is
**not** on this plan's critical path and does not appear above.

---

## 6. Risks + honest limits — and how the design uses them

| # | Risk / limit (verified) | Design response — part of the story, not hidden |
|---|---|---|
| 1 | **Velocity is tiny**: 5 perps, SOL-PERP OI ≈ $135K, ~$100K/day volume. Crowding statistics on 5 markets are anecdotes with good record-keeping | The bureau says so on every perp verdict (standing venue disclosure). The pitch is *depth of audit per market*, not breadth: with 5 markets, every market gets the full lifecycle treatment — the smallness is what makes end-to-end coverage honest instead of sampled |
| 2 | **Velocity already broke once**: exploited as Drift (Apr 2026, ~$285M), paused again 25–26 Nov 2026 (insurance fund), deposits/new accounts still suspended | This is the bureau's founding exhibit: the venue's own history is why settlement/liquidation prints need independent verification. The desk is paper-only and keyless-read-only, so a venue failure costs the product nothing but data — and a venue failure *during judging* becomes a live autopsy, not an outage |
| 3 | **Pascal flow is thin**: 41 of 4,348 markets traded in 24h; top market ~$422/day. Flow forensics has almost nothing to chew on most cycles | Score the *book*, not the tape (feasibility verdict): spread, depth, OI concentration, mirror divergence all work without trades. Thin flow is itself a published verdict input — "this market's price is set by a book nobody has tested" is an integrity finding, and the shortlist discipline (§2) keeps the desk honest about which markets have any signal at all |
| 4 | **97% of Pascal is Polymarket mirrors** — "Solana prediction markets" are mostly a Solana wrapper on someone else's market | Turned into the core check: a mirror is a *claim* that two venues price the same event. Mirror divergence (§4.2) is only measurable because the mirror exists, and settlement verification has an independent published result to check against. Native markets (3%) get the base-rate treatment. The submission text states the 97% figure openly |
| 5 | **Mirror reference dependency**: mispricing needs a keyless Polymarket price read; not yet verified | Day-1 verification task (§2). Fallback designed in advance: internal signals only (spread/OI/rules), and the verdict label set degrades honestly (no MISPRICED class without a reference) |
| 6 | **Few settlements inside the build window**: markets resolving before 9 Dec are a subset; calibration may have a small n at submission | Calibration is published with its n stated, however small; perp crowding grading (72h window) produces graded verdicts faster and carries the calibration board early. No projected or simulated calibration — only settled facts |
| 7 | **Velocity data API is a single point of failure** (docs declare no rate limits — and no SLA) | Snapshot discipline: a dead venue = a failed cycle, logged, site shows data age. Solana RPC decode of Velocity market accounts is the documented fallback (feasibility §2), not built unless needed |
| 8 | **Schedule**: 5 build days, one team, Bittensor + TailScope judging in the background | The reuse map (§3) is the mitigation — roughly half the system is copied. Descope order, if a day slips (owner decides, per standing rule): (a) perp flow forensics depth, (b) prediction shortlist size, (c) calibration board visuals. Never descope: ledger integrity, settlement verification, the audit gates |

---

## 7. Submission unknowns — verify on day 1 (3–4 Dec), do not guess

**The hackathon's platform and form are NOT yet verified.** Known: pool
$50,000, 6 paid places ($9,900 → $7,100), deadline 9 Dec 2026 04:00 WIB,
theme "Solana Perps & Prediction Markets". Unknown — all of it must be read
off the real listing/form before the submission package is drafted (standing
lesson: map the real form first, then write):

- [ ] Platform: DoraHacks? Superteam Earn? a native Solana/hackathon site? —
      find the official listing and record its URL.
- [ ] Track structure: is "Perps" vs "Prediction Markets" one combined track
      or two separate submissions? (Determines whether FairPrint files once
      or twice — the two-desk design survives either answer.)
- [ ] Exact required fields: project name, description limits, repo link,
      demo video (length cap? host restrictions — the X-2:20 lesson from
      TailScope applies), live demo link, X handle/post requirements,
      wallet address for prizes.
- [ ] Eligibility/registration prerequisites: account creation, team rules,
      any geographic or KYC gate *before* submission (not just at payout).
- [ ] Judging criteria as published, and whether a live/running product at
      judging time is expected (drives how long the cycle cron must run).
- [ ] Whether the repo must be public from submission, and any license terms.

Until this list is closed, §5's 8 Dec submission step is provisional in form
only — the build itself does not depend on any of the answers.
