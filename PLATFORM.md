# PLATFORM VERIFICATION — Solana Perps & Prediction Markets Hackathon

Verified read-only, 3 Dec 2026 (~21:00 WIB), from the official page and
corroborating coverage. Closes the open questions in PLAN.md §7.

## Official page

- **https://hackathons.solana.com/hackathons/perps-and-prediction-markets**
- Platform: **hackathons.solana.com** — the Solana Foundation's own hackathon
  hub (launched September 2026). NOT DoraHacks, NOT Superteam Earn.
- Organiser: Solana Foundation. Judges for the main track: **World, Phoenix,
  Solflare** (listed as partners "Judging the main track").

## Prize structure

- **Main track: $50,000, ONE combined track**, awarded by the Solana
  Foundation, "judged across every submission". Six places:
  1st $9,900 · 2nd $9,000 · 3rd $8,500 · 4th $8,000 · 5th $7,500 · 6th $7,100.
- Sponsor bounties alongside (judged and paid by each sponsor):
  - **PREDICT Spark — best use of the pm-AMM: $1,000.** The prize is a
    **$1,000 investment** (not a grant) plus support to raise up to $25,000
    on Backable. Eligibility: the $PREDICT pm-AMM must be a *core* part of
    the product, working code with a public repo and a short demo. Judged
    heaviest on real traction (users/trades/volume/fees on the pm-AMM).
    → FairPrint does not use the pm-AMM; this bounty is **out of scope**
    unless the design changes. Noted, not chased.
  - **OrbitFlare — free RPC for all participants** (Developer plan, $49/mo,
    free for one week). Perk, not judged. Claim: sign up at orbitflare.com,
    open a Discord support ticket with account email + hackathon name.
  - **Helius — free RPC for all participants** (Developer plan, $49/mo,
    free for one month, 10M credits). Perk, not judged. Claim: sign up at
    dashboard.helius.dev, message @bradyowen on Telegram with the signup
    email.

## Timeline

- Build window opened 1 Dec 2026.
- **Submissions close: Tuesday 8 December, 4:00pm ET** (= 21:00 UTC =
  **9 Dec 04:00 WIB** — matches the deadline in PLAN.md).
- Judging through 15 December; winners announced on the hackathon page.
- Winners are **contacted through the site about payout**.

## Track structure — the PLAN.md §7 question, answered

- **Perps vs Prediction is NOT split.** There is a single main track judged
  across every submission. **FairPrint files ONE submission** covering both
  desks. The two-desk design survives unchanged — and the combined framing
  matches the track's own structure.
- "What to build" categories on the page (guidance, not separate tracks):
  Perpetuals · Prediction markets · Trading · Infrastructure · Consumer.
  FairPrint sits most naturally in **Infrastructure** ("price feeds, data
  and analytics, risk dashboards, settlement") with a Trading/agent angle.

## Submission requirements (from the page's "Submitting" section)

- **Register, then "Submit Project"** before the deadline — registration is
  a prerequisite step on hackathons.solana.com.
- **Include at least one link: GitHub, live demo, or video.** (No published
  video length cap or host restriction on the page — unlike the Superteam
  form, nothing here imposes the X-2:20 constraint; a YouTube/Loom-style
  link is fine as far as the public page states.)
- **Invite teammates from the submit form.**
- **Edits are allowed until submissions close.**
- If extending an existing project, the description must say what was added
  during the hackathon. (FairPrint is new; not applicable beyond noting the
  TailScope skeleton reuse as open-source-own-code, see Eligibility.)
- The exact in-form field list (character limits, field order) is **not
  published on the public page** — it is visible only inside the registered
  submit flow. Standing lesson applies: once the owner registers, the real
  form gets mapped before the package text is finalised. What is known is
  enough to build against: name, description, ≥1 link (we will supply all
  three: repo + live demo + video), teammates.

## Judging criteria (main track, as published)

One question: **"could this be a real product that people will actually
use?"** Judges look for:

- a real user and a real problem,
- a **working end-to-end demo**,
- a reason it belongs on Solana,
- quality of execution.

For extended projects, judges score only what was built during the
hackathon. (The pm-AMM bounty has its own criteria — traction-weighted —
not applicable to FairPrint.)

## Eligibility

- Individuals and teams; **one submission per team**.
- The submitted work must have been **built during the hackathon** (new
  projects and new features both welcome).
- **Open-source components are fine if you say so** — the TailScope skeleton
  reuse should be disclosed in the repo/submission as our own prior code
  adapted during the window. No geographic or KYC gate is stated on the
  page; payout contact happens through the site after judging.

## Owner-side steps (Musa must do these himself)

1. **Register on hackathons.solana.com** for the "Perps and Prediction
   Markets" hackathon (account + Register button on the page above).
   Nothing can be submitted until this exists.
2. *(Optional perks, his call)* Claim the free OrbitFlare and/or Helius
   Developer RPC weeks using the steps above — only if the build wants a
   private RPC; the current design is keyless-HTTP and does not need one.
3. **Submit Project** from the same account before 8 Dec 4:00pm ET /
   9 Dec 04:00 WIB (ORYN prepares the full package text + links first,
   per standing practice; the form gets mapped once registration exists).
4. Create/own the GitHub repo if the connector cannot (see scaffold
   report).

## Sources

- Official page: https://hackathons.solana.com/hackathons/perps-and-prediction-markets
  (fetched 3 Dec 2026; all quotes above are from it)
- Hub index: https://hackathons.solana.com/hackathons
- Corroboration: Solana Compass news (prizes/deadline table),
  https://solanacompass.com/news/solana-perps-and-prediction-markets-hackathon-offers-51k-as-superteam-and-coingecko-open-the-long-tail-hackathon
- Corroboration: Crypto Briefing,
  https://cryptobriefing.com/solana-hackathon-perps-prediction-markets/
- Note: one aggregator (web3voyager.com) listed a different close date
  (5 Dec) and pool ($100K); both contradict the official page and every
  other source — disregarded.
