# DESIGN BRIEF — FairPrint

Written 3 Dec 2026, for the design track starting **4 Dec 2026**.
Spec: `PLAN.md` (product), `FEASIBILITY.md` (data), `PLATFORM.md` (submission).

## The product

- **Name: FairPrint** — locked by the owner, 3 Dec 2026.
- **What it is:** a Market Integrity Bureau for two small Solana venues —
  Velocity perps and Pascal prediction markets. For every tracked market it
  publishes a two-sided integrity verdict (the evidence the price is real,
  and the strongest evidence it is painted, crowded, or gameable), trades
  its own verdicts on paper in a public append-only ledger, verifies every
  settlement, publishes an autopsy for every market that resolves or
  unwinds, and publishes its own calibration next to the verdicts.
- **Bureau voice:** the product speaks like an institution that checks
  prints before it believes them. Masthead candidate for the site:
  **"The Settlement Bureau"** (FairPrint is the product name; the bureau is
  its voice — same split TailScope used: product name up front, bureau
  masthead on the page).
- Working vocabulary the design should be able to set in type:
  FAIR PRINT · PAINTED · CROWDED · SETTLED · DISPUTED · AUTOPSY FILED ·
  the desk's fair price · the print, checked.

## The lesson this brief exists to enforce

On TailScope, concept and code were fast; **design and video were the long
poles** — design rounds ran to the submission day and the video took four
full versions. Owner's correction, 3 Dec 2026: for FairPrint the design
track starts **4 Dec**, in parallel with the adapters, and the video
storyboard is drafted 5–6 Dec against the design track's frames — neither
waits for the code to be finished. The design deliverables are therefore
scheduled like code deliverables (see PLAN.md §5):

- **4 Dec:** direction decision (below) + mockups of the key frames.
- **5 Dec:** direction applied to the site shell; storyboard frames exist.
- **6 Dec:** phone-readability pass over *real* rendered data.
- **7 Dec:** design freeze.

## The identity decision — framed for the owner, not decided here

The 1920s ticker-bureau identity built for TailScope (theme "Ticker Tape":
paper stock, mono type, rubber stamps, the wire, the morgue) is available
to adapt. FairPrint may also take its own direction. The brief frames the
choice; **the owner picks on 4 Dec.**

### Option A — Adapt the ticker-bureau identity

Reuse TailScope's design system (components, layout grammar, stamp/print
motion language) with a new masthead and name.

- **For:** proven on phones; components already exist, so 4 Dec produces
  finished frames, not explorations; the two products read as one bureau
  with two publications, which is true.
- **Against:** the two hackathons are judged by different people, but the
  entries are both ours and both public — a reskin risks reading as "the
  same entry again" to anyone who sees both, and it spends none of the
  distinctness the new name offers.

### Option B — A FairPrint-native direction: the print shop / proof desk

Lean on the name. Every price is a *print*; the bureau is the proof desk
that checks the print before it is believed. Visual language candidates:
letterpress and proofreader's marks, correction slips, red-pencil
annotations, "second impression" stamps, column rules and folio lines
instead of ticker tape. The verdict is a *proof verdict*: the print stands,
or it is marked up.

- **For:** the metaphor is the product's thesis (a print is checked, not
  trusted) and it is *not* TailScope's metaphor (a wire prints verdicts; a
  proof desk *corrects* them) — the settlement/dispute story, which is
  FairPrint's new core, is native to it: a disputed settlement is a print
  the desk refuses to pass. Clearly a new product at first glance.
- **Against:** a new system costs the 4 Dec day in exploration; unproven
  on phones until the 6 Dec real-data pass.

### Decision criteria (for the owner's pick)

1. **Speed to finished frames** — A wins outright.
2. **Distinctness from the TailScope entry** — B wins outright.
3. **Fit to the settlement-verification story** — B's correction/proof
   language carries disputes and autopsies more naturally; A's stamps
   carry verdicts and deaths more naturally.
4. **Either way:** static site, no build step, phone-first, every number
   traceable to an export, data age always shown. Those are not style
   choices; they are the product's honesty rules and both options inherit
   them.

A hybrid is allowed (A's layout grammar + B's correction-mark surface
language) if the owner wants it — but it must be picked as one decision on
4 Dec, not accreted.

## Frames the design track owes (both options)

1. **Front page / the wire** — both desks' current verdicts, the bureau's
   standing disclosures (venue risk lines), data age.
2. **Perp market page** — crowding verdict, two-sided evidence, book/OI
   chart space, order slip (the desk's stance), history.
3. **Prediction market page** — verdict + rules-screen result (the market's
   own resolution terms, quoted), mirror comparison, order slip.
4. **The desk** — paper track record: open/closed, equity, the ledger.
5. **The morgue** — autopsy feed: resolved markets, unwound crowds,
   settlement dispute files.
6. **Calibration board** — the bureau graded: Brier table, crowding
   hit/miss, n stated. This page is FairPrint's signature; give it a
   frame of its own, not a footer.

## Hard constraints (from TailScope's QA record)

- Design against **real exported data** from the first mockup that shows
  numbers — fixtures hid every TailScope bug class that mattered.
- Phone is the primary canvas; desktop is the adaptation.
- Headline-to-body clearance and stamp overlaps are checked in rendered
  frames, at phone scale, before anything is called done.
