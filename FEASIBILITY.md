# Data Feasibility — Solana Perps + Prediction Markets

Checked 3 Dec 2026 (~13:40–14:30 UTC), read-only, keyless, from the build VM.
Question: can a 2-hourly scoring cycle be fed over public HTTP from this VM for
(a) Solana perp markets and (b) Solana prediction/event markets?

## Headline context: Drift no longer exists as a live venue

- 1 Apr 2026: Drift Protocol was exploited (~$285M) and paused.
- The same team rebuilt it as **Velocity DEX**: rebranded 1 Jul 2026, public
  trading from 29 Sep 2026, perps-only, USDT-settled, new program
  (`vELoC1audYbSYVRXn1vPaV8Axoa9oU6BYmNGZZBDZ1P`).
- **Drift's prediction markets (BET) were NOT carried over to Velocity**
  (bitcoin.com guide: "the spot order book, high-leverage mode and Drift's
  prediction markets were not carried over").
- Velocity paused 25–26 Nov 2026 over an insurance-fund bug; trading resumed
  for existing users, but new accounts and deposits remain suspended
  (OnchainBeat / CoinMarketCap, late Nov 2026). Open interest was ~$241,647 on
  27 Nov 2026 (DefiLlama via OnchainBeat) — a small, rebuilding venue.
- Sources: Solana Compass Drift review (crawled ~19h before this check),
  bitcoin.com Velocity guide, CoinMarketCap, OnchainBeat.

## VM network note

All egress goes through an HTTP CONNECT proxy. App/marketing hosts
(app.drift.trade, www.drift.trade, velocity.exchange, app.velocity.exchange)
return 200 through it, and the Solana public RPC answers (getHealth → 200).
Drift's API subdomains behave differently — see below.

## 1. Drift Protocol endpoints — BLOCKED from this VM, venue dead anyway

Every route below completed the proxy tunnel and TLS handshake, then the
server closed the connection with **no HTTP response** (curl code 000;
Python: `RemoteDisconnected: Remote end closed connection without response`):

| Endpoint | Result from VM |
|---|---|
| `GET https://data.api.drift.trade/` | empty reply |
| `GET https://data.api.drift.trade/fundingRates/0` | empty reply |
| `GET https://data.api.drift.trade/fundingRates?marketName=SOL-PERP` (documented format) | empty reply |
| `GET https://data.api.drift.trade/market/SOL-PERP/trades` | empty reply |
| `GET https://data.api.drift.trade/market/SOL-PERP/candles/60` | empty reply |
| `GET https://data.api.drift.trade/auctions` | empty reply |
| `GET https://data.api.drift.trade/markets` | empty reply |
| `GET https://dlob.drift.trade/l2?marketName=SOL-PERP&depth=3` | empty reply (after CONNECT 200) |
| `GET https://mainnet-beta.api.drift.trade/markets` | 000 |

Retries with a browser User-Agent, HTTP/2, and proxy bypass changed nothing.
A third-party Drift skill doc (crawled ~45 days before this check) reported
the DLOB returning 503 while the protocol is paused — consistent with what we
see. Even a perfect connection would only reach a market frozen since
Apr 2026, so this is doubly dead: **unreachable from here, and not live
anywhere.**

**Drift BET / prediction markets: ABSENT.** No public Drift route lists them;
the product was discontinued and not migrated to Velocity. (Velocity's API
does expose legacy `/market/{symbol}/predictions` paths from the fork's data
schema — those are indexed records of an old Drift feature, not live event
markets. Velocity is perps-only.)

## 2. Velocity DEX (Drift's successor) — WORKS from this VM, keyless

Docs: docs.velocity.exchange ("Data API", "Reading Data", "Orderbook + DLOB").
The spec declares **no security scheme and no API key**; the docs state the
OpenAPI spec "declares no rate limit, no quota header, and no 429 response on
any operation." `/stats/*` responses are CloudFront-cached. 101 paths in
`/openapi.json`.

Verified live from this VM (HTTP 200, real data, 3 Dec 2026):

| Endpoint | Evidence |
|---|---|
| `GET https://data.velocity.exchange/stats/markets` | 10 markets: 5 spot + **5 perps (SOL, BTC, ETH, HYPE, ZEC-PERP)**, all `active`. Per perp: `markPrice`, `oraclePrice`, `openInterest {long, short}`, `fundingRate {long, short}`, `fundingRate24h`, `fundingRateUpdateTs`, 24h volume/high/low. SOL-PERP sample: mark 64.112, oracle 64.243830, OI long 842.18 / short −1260.83 SOL, funding long 0.005844, 24h quote volume $100,676 |
| `GET https://data.velocity.exchange/market/SOL-PERP/fundingRates` | 20 records/page, **hourly** funding records (ts, slot, txSig, fundingRate, fundingRateLong/Short…); latest page spans 19h (ts 1796234411→1796302811); cursor pagination via `meta.nextPage`; deeper history via dated partitions `/market/{symbol}/fundingRates/{year}/{month}/{day}` |
| `GET https://data.velocity.exchange/market/SOL-PERP/trades` | 20 records/page, cursor pagination; fields ts, slot, txSig, base/quote amounts filled, fees. Latest 20 trades spanned ~69 min (thin flow) |
| `GET https://data.velocity.exchange/market/SOL-PERP/candles/60` | 100 hourly candles per call (~4.1 days), fill + oracle OHLC, base/quote volume |
| `GET https://data.velocity.exchange/stats/fundingRates` | Per-market funding aggregates: 24h / 7d / 30d / 1y |
| `GET https://dlob.velocity.exchange/l2?marketName=SOL-PERP&depth=3` | Live orderbook (vAMM bids/asks, per-level sources, slot-stamped) |
| Also in spec | `/amm/openInterest` (OI series), `/amm/oraclePrice`, `/amm/spreads`, `/stats/liquidations`, `/stats/markets/prices`, `/stats/{symbol}/rateHistory/{type}`, `/market/{symbol}/swaps`, dated partitions for trades/candles |

Notes:
- The docs' example URLs `GET /fundingRates?symbol=...` and `GET /trades?symbol=...`
  on the data host return 404 — the live routes are the `/market/{symbol}/...`
  forms above (per the OpenAPI spec, which the docs call the authority).
- Wrong-TLD guesses (`data.api.velocity.trade`, `dlob.velocity.trade`,
  `mainnet-beta.api.velocity.trade`) return 000; the real hosts are
  `*.velocity.exchange`.
- History depth verdict: (i) funding series — hourly, paginated + date
  partitions, sufficient; (ii) price series — hourly candles ~100/call plus
  partitions, sufficient; (iii) trade flow — per-trade records, paginated,
  sufficient (but the venue's own flow is thin).
- **Caveats:** only 5 perp markets; SOL-PERP total OI ≈ 2,103 SOL (~$135K)
  and 24h volume ~$100K — crowding signals have a very small universe.
  Deposits/new accounts suspended since late Nov 2026 (data API unaffected).
- Fallback if REST ever dies: Solana RPC is reachable from the VM and the
  `@velocity-exchange/sdk` can decode market accounts on-chain — heavier,
  not needed tonight.

## 3. Prediction markets

### Pascal (Solana-native CLOB prediction exchange) — WORKS from this VM, keyless

Read API base: `https://data.pascal.trade/api/v1` (docs: docs.pascal.trade;
Rust SDK `df-pascal-core` names `data.pascal.trade` as the read host).
Pascal is non-custodial: USDC collateral in a Solana program, off-chain
matching, on-chain settlement. ~2,600+ markets are mirrors of Polymarket
events; it also lists native sports/macro markets.

Verified live from this VM (HTTP 200, real data, 3 Dec 2026):

| Endpoint | Evidence |
|---|---|
| `GET /api/v1/markets` | 200, 7.36 MB, **4,348 markets**. Per market: `symbol`, `best_bid`, `best_ask`, `mark_price`, `open_interest`, `long_interest`, `short_interest`, `listing_ts_ms`, `display_attributes {event_description, market_description, expected_resolution_time_ms, reference {kind, condition_id, outcome token ids}, tags, topic}`, `rules_url`, `stats {last_24h, all_time: taker counts + notional}`, fee fields |
| `GET /api/v1/books?symbols=FED_DECISION_26DEC.HIKE_25BPS` | 200, real two-sided depth (price/size levels) |
| `GET /api/v1/trades?symbols=NETANYAHU_OUT_BY.26DEC31&limit=5` | 200, real trades (trade_id, price 0.799, size, maker/taker, seq) |
| Also documented | `/api/v1/trade-candles`, `/api/v1/mark-price-candles`, `/api/v1/top-holders`, `/api/v1/markets/search`, `/api/v1/markets/resolved?lookback=24h` (settled outcomes), `/api/v1/time` |

Market counts measured from the live payload (3 Dec 2026):
- 4,348 total markets · **3,306 with a live two-sided book** · 4,307 with a
  future expected resolution time · 4,224 Polymarket-mirrored (97%) ·
  332 with open interest > 0 · **only 41 with any trade in the last 24h** ·
  367 ever traded.
- Most active (24h): `NETANYAHU_OUT_BY.26DEC31` — 64 trades, ~$422 notional.
- Largest book: `FED_DECISION_26DEC.HIKE_25BPS` — OI 115,668 contracts
  (long 115,668 / short 58,035).

**Resolution terms: fully available.** Each market's `rules_url` points to a
Markdown file with the complete terms — verified by fetching one: settlement
to 1 / 0 / 0.5, the named resolution source (Pyth, for the sampled AAPL
market), the referenced Polymarket Polygon condition ID, fallback sources,
and Pascal's reserved right to resolve differently in exceptional cases.
Mirrored markets settle to Polymarket's published result; Pascal resolves
directly (no on-chain oracle). `expected_resolution_time_ms` is in the list
payload, and `/markets/resolved` exposes settled markets.

Caveats: trade flow is thin — odds/book/OI scoring works across thousands of
markets, but flow-based signals exist only for a few dozen active markets.
Pascal advertises up to 100 req/s on its REST API (per its docs summaries);
a 2-hourly cycle needs one list call plus targeted books/trades — trivial.

### Hedgehog Markets — ABSENT for build purposes

Site loads, but the venue is dormant: TVL flat at $46,005 (DefiLlama,
3 Dec 2026), newest Classic markets closed in 2025, the Versus escrow program
had **zero transactions in the 30 days to 24 Oct 2026** (Solana Compass),
team X silent ~a year, docs domain dead, GitHub untouched since Jan 2025.
The W.E.T. prediction-venue registry lists Hedgehog as "No public feed
live". `app.hedgehog.markets` was unreachable from this VM (000). No public
API or feed found.

### Other leads (not verified as feeds in this pass)

- skewtape's venue registry lists Drift BET and Hedgehog as tracked —
  historical coverage; BET is dead (above).
- Oct 2026 roundups name Jupiter Predict and Triad as Solana prediction
  venues, but no keyless public market-data API for either was verified here.
  Open lead only — do not plan on them.
- Hyperliquid excluded per instructions (not Solana).

## Verdict table

| Data need | Source | Endpoint | Status | Evidence |
|---|---|---|---|---|
| Perp list + OI + funding | Velocity Data API | `GET data.velocity.exchange/stats/markets` | **Works** | 200 from VM; 5 perps (SOL/BTC/ETH/HYPE/ZEC), each with mark, oracle, OI long/short, funding long/short, 24h stats in one call |
| Perp price + trade history | Velocity Data API | `GET /market/{symbol}/candles/{resolution}`, `/trades`, `/fundingRates` (+ dated partitions, cursor pagination) | **Works** | 100 hourly candles/call (~4.1 days); hourly funding records; per-trade flow with txSig/slot — all 200 from VM |
| Prediction markets list + odds | Pascal read API | `GET data.pascal.trade/api/v1/markets` (+ `/books`, `/trades`) | **Works** | 200 from VM; 4,348 markets, 3,306 with live books, bid/ask + mark + OI per market; flow thin (41 traded in 24h) |
| Prediction resolution terms | Pascal | per-market `rules_url` + `expected_resolution_time_ms` + `GET /api/v1/markets/resolved` | **Works** | Full-text terms fetched: settlement 1/0/0.5, named resolution source, Polymarket condition ID for mirrors |
| (Original target) Drift perps | Drift Data API / DLOB | `data.api.drift.trade`, `dlob.drift.trade`, `mainnet-beta.api.drift.trade` | **Blocked** (and venue dead) | Every route: connection closed with no HTTP response from this VM; protocol paused since Apr 2026 exploit regardless |
| (Original target) Drift BET | Drift | — | **Absent** | Product discontinued; not migrated to Velocity; no public route lists it |

## Bottom line

**Both desks can be fed tonight — but neither from Drift.** Drift is gone:
paused since the Apr 2026 exploit, its API subdomains unreachable from this
VM, and its prediction product (BET) discontinued outright.

- **Perps desk: YES**, via **Velocity** (Drift's own rebuilt successor) —
  keyless Data API + DLOB verified live from this VM with everything the
  cycle needs (market list, OI, funding now + hourly history, candles,
  trades, book). The honest limit is the venue itself: 5 perp markets,
  ~$135K SOL-PERP open interest, ~$100K daily volume.
- **Prediction desk: YES**, via **Pascal** — keyless read API verified live
  from this VM: 4,348 markets with books/odds/OI and complete per-market
  resolution rules. The honest limit is flow: only ~41 markets trade on a
  given day (top market ~$422/day), so the scoreable universe is the book,
  not the tape.

A 2-hourly cycle is cheap on both (Velocity ≈ 6 calls; Pascal = 1 list call
+ targeted books/trades; no keys, no stated rate limits on Velocity, Pascal
advertises 100 req/s). Scope warning for the concept: there is no big,
deep Solana-native perps or prediction venue with a public feed tonight —
what exists is two small, thin, very *auditable* venues. An integrity-bureau
concept aimed at thin, paintable markets fits the data that actually exists;
a concept that needs Hyperliquid-scale flow does not.
