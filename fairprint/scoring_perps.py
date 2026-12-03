"""Perps scorer — the crowding verdict (PLAN.md section 4.1).

Question per market, per cycle: how crowded / how fragile is this perp?
Score 0-100 (100 = the healthiest print), a class on the crowding axis
(BALANCED / LEANING / CROWDED / FRAGILE), bull and bear evidence
computed from the same inputs, red flags that subtract and can veto
the paper desk.

FUNDING DOCTRINE (audit-driven, 3 Dec 2026): Velocity publishes three
funding prints that do not reconcile — the settled hourly RECORDS
(quote-denominated; consecutive records chain exactly through
cumulativeFundingRateLong, each with a txSig), the /stats/markets
instant fundingRate, and the /stats fundingRate24h aggregates
(fraction units).  Only the records are provable, so level and
persistence come from them, normalised per record to a fraction of
position value (rate / oracle TWAP).  The stats prints are carried as
cited fields, and a sign disagreement between the latest settled
record and the stats print is itself published as evidence — the
bureau does not silently pick a winner between a venue's own numbers.

Thresholds are PLAN.md 4.1 starting values, self-referential where the
plan says so (funding extreme = beyond the market's OWN 95th
percentile).  They lock here; the desk does not trade until U5 wires
the locked bar.
"""

from __future__ import annotations

from .models import Verdict, parse_float

# Locked thresholds (PLAN.md 4.1).
OI_ASYMMETRY_FLAG = 0.5          # |long-short| / (long+short)
MARK_ORACLE_FLAG_BPS = 50        # sustained over 3+ candles
FUNDING_PERSISTENCE_HOURS = 12   # same-sign run before "extreme" arms
FUNDING_EXTREME_PERCENTILE = 95  # of the market's own backfilled series
THIN_EXIT_COVERAGE = 0.05        # exit-side depth / crowded OI quote
ONE_WALLET_FLAG = 0.60           # top taker share of window flow

VENUE_DISCLOSURE = (
    "Venue risk: Velocity is a small, rebuilt venue (successor to Drift, "
    "exploited Apr 2026); it paused 25-26 Nov 2026 and deposits/new "
    "accounts remain suspended. Every figure on this page is the venue's "
    "own print, checked — not endorsed."
)


def _percentile(values, pct):
    """Nearest-rank percentile of a non-empty list."""
    ordered = sorted(values)
    rank = max(1, -(-len(ordered) * pct // 100))  # ceil
    return ordered[min(rank, len(ordered)) - 1]


def _trailing_run(series, key):
    """Length of the trailing run of same-sign values (0 if the latest
    value is 0 or the series is empty)."""
    if not series:
        return 0
    last = series[-1][key]
    if last is None or last == 0:
        return 0
    sign = 1 if last > 0 else -1
    run = 0
    for row in reversed(series):
        v = row[key]
        if v is None or v == 0 or (1 if v > 0 else -1) != sign:
            break
        run += 1
    return run


def score_market(market, funding, candles, trades, book, snapshot_id):
    """Score one perp market from one snapshot's normalised inputs
    (velocity.perp_markets / funding_series / candle_series /
    trade_flow / book_levels outputs) -> models.Verdict."""
    symbol = market["symbol"]
    bull, bear, flags = [], [], []
    score = 100.0

    mark = market["mark_price"]
    oracle = market["oracle_price"]
    oi_long = market["oi_long"] or 0.0
    oi_short = market["oi_short_abs"] or 0.0
    oi_total = oi_long + oi_short
    crowded_side = "long" if oi_long >= oi_short else "short"
    crowded_oi = max(oi_long, oi_short)

    # --- OI asymmetry -------------------------------------------------
    asymmetry = (abs(oi_long - oi_short) / oi_total) if oi_total > 0 else None
    if asymmetry is None:
        bear.append("No open interest on either side — the print is untested.")
        score -= 15
    elif asymmetry <= 0.2:
        bull.append(f"Open interest is two-sided (asymmetry {asymmetry:.2f}: "
                  f"{oi_long:,.2f} long / {oi_short:,.2f} short).")
    elif asymmetry <= OI_ASYMMETRY_FLAG:
        bear.append(f"Open interest leans {crowded_side} "
                    f"(asymmetry {asymmetry:.2f}: {oi_long:,.2f} long / "
                    f"{oi_short:,.2f} short).")
        score -= 10 * (asymmetry - 0.2) / 0.3
    else:
        flags.append(f"One-sided crowd: OI asymmetry {asymmetry:.2f} "
                     f"({crowded_side} side holds {crowded_oi:,.2f} of "
                     f"{oi_total:,.2f} total).")
        bear.append(flags[-1])
        score -= 10 + 25 * (asymmetry - OI_ASYMMETRY_FLAG) / 0.5

    # --- Funding: level + persistence from the settled records --------
    fractions = []
    for r in funding:
        if r["funding_rate"] is not None and r["oracle_twap"]:
            fractions.append({**r, "fraction": r["funding_rate"] / r["oracle_twap"]})
    if fractions:
        latest = fractions[-1]["fraction"]
        run = _trailing_run(fractions, "fraction")
        p95 = _percentile([abs(f["fraction"]) for f in fractions],
                          FUNDING_EXTREME_PERCENTILE)
        if abs(latest) >= p95 and run >= FUNDING_PERSISTENCE_HOURS:
            run_txt = (f"a {run}h same-sign run — the entire backfilled "
                       f"window; this market's settled funding has not "
                       f"flipped sign in the data the desk holds"
                       if run >= len(fractions) else
                       f"a {run}h same-sign run")
            flags.append(f"Funding extreme: settled rate {latest:+.5f}/h is at "
                         f"the market's own 95th percentile with {run_txt}.")
            bear.append(flags[-1])
            score -= 20
        elif abs(latest) >= p95:
            bear.append(f"Funding at its own 95th percentile ({latest:+.5f}/h) "
                        f"but the same-sign run is only {run}h.")
            score -= 8
        else:
            bull.append(f"Settled funding is unremarkable against its own "
                        f"history ({latest:+.5f}/h, {run}h same-sign run, "
                        f"n={len(fractions)}).")
        # The venue's other funding print, cited — and checked.
        stats_funding = market["funding_long"]
        if stats_funding is not None and latest != 0 \
                and (stats_funding > 0) != (latest > 0):
            bear.append(f"The venue's own funding prints disagree: settled "
                        f"records say {latest:+.5f}/h while /stats/markets "
                        f"prints {stats_funding:+.6f} with the opposite sign.")
            score -= 5
    else:
        bear.append("No settled funding records in this snapshot.")

    # --- Mark-oracle divergence ---------------------------------------
    if mark is not None and oracle:
        div_bps = (mark - oracle) / oracle * 10_000
        if abs(div_bps) <= 25:
            bull.append(f"Mark and oracle agree ({div_bps:+.0f} bps).")
        elif abs(div_bps) <= MARK_ORACLE_FLAG_BPS:
            bear.append(f"Mark sits {div_bps:+.0f} bps from the oracle.")
            score -= 5
        else:
            bear.append(f"Mark sits {div_bps:+.0f} bps from the oracle.")
            score -= 12
        sustained = 0
        for c in reversed(candles):
            if c["fill_close"] is None or not c["oracle_close"]:
                break
            d = abs(c["fill_close"] - c["oracle_close"]) / c["oracle_close"] * 10_000
            if d > MARK_ORACLE_FLAG_BPS:
                sustained += 1
            else:
                break
        if sustained >= 3:
            flags.append(f"Mark-oracle divergence > {MARK_ORACLE_FLAG_BPS} bps "
                         f"sustained over {sustained} straight candles.")
            bear.append(flags[-1])
            score -= 10

    # --- Book depth vs the crowd's exit -------------------------------
    if book is not None and mark:
        from . import velocity as _v  # local import: adapter helpers
        depth = _v.book_depth(book, 0.02)
        # the crowd exits by hitting the opposite side of the book
        exit_quote = depth["bid_quote"] if crowded_side == "long" \
            else depth["ask_quote"]
        exit_vamm_share = depth["bid_vamm_share"] if crowded_side == "long" \
            else depth["ask_vamm_share"]
        crowded_quote = crowded_oi * mark
        if exit_vamm_share is not None and exit_vamm_share >= 0.9:
            bear.append(f"The exit-side book is {exit_vamm_share:.1%} the "
                        f"venue's own vAMM curve, not resting orders — "
                        f"depth that reprices as it is consumed, printed "
                        f"by the venue itself.")
            score -= 5
        if exit_quote is not None and crowded_quote > 0:
            coverage = exit_quote / crowded_quote
            if depth["band_covered"] and coverage < THIN_EXIT_COVERAGE:
                flags.append(f"Thin exit: the visible book within ±2% holds "
                             f"${exit_quote:,.0f} against ${crowded_quote:,.0f} "
                             f"of crowded-side open interest "
                             f"(coverage {coverage:.1%}).")
                bear.append(flags[-1])
                score -= 15
            elif coverage >= 0.5:
                bull.append(f"The visible book within ±2% covers "
                            f"{coverage:.0%} of the crowded side's open "
                            f"interest in raw dollars — subject to the "
                            f"vAMM caveat in the evidence, the crowd can "
                            f"leave at quoted prices.")
            else:
                bear.append(f"Exit coverage is partial: ${exit_quote:,.0f} of "
                            f"visible ±2% book against ${crowded_quote:,.0f} "
                            f"crowded OI ({coverage:.0%})"
                            + ("" if depth["band_covered"] else
                               "; the venue serves only ~±1% of book, so "
                               "this depth is a lower bound") + ".")
                score -= 8

    # --- Flow: is new flow fading or feeding the crowd? ---------------
    if trades:
        by_side = {"long": 0.0, "short": 0.0}
        by_taker: dict[str, float] = {}
        total = 0.0
        for t in trades:
            q = t["quote_filled"] or 0.0
            total += q
            if t["flow_side"] in by_side:
                by_side[t["flow_side"]] += q
            if t["taker"]:
                by_taker[t["taker"]] = by_taker.get(t["taker"], 0.0) + q
        if total > 0:
            crowd_flow = by_side[crowded_side] / total
            if crowd_flow <= 0.35:
                bull.append(f"Recent flow fades the crowd: only "
                            f"{crowd_flow:.0%} of ${total:,.0f} window flow "
                            f"adds to the {crowded_side} side.")
            elif crowd_flow >= 0.65:
                bear.append(f"Recent flow feeds the crowd: {crowd_flow:.0%} "
                            f"of ${total:,.0f} window flow adds to the "
                            f"{crowded_side} side.")
            if by_taker:
                top = max(by_taker.values()) / total
                if top > ONE_WALLET_FLAG:
                    bear.append(f"One wallet is {top:.0%} of the window's "
                                f"flow — the tape is substantially one hand.")
                    score -= 8

    # --- Liveness -------------------------------------------------------
    if (market["quote_volume_24h"] or 0) == 0:
        bear.append("No trades at all in the last 24h — this print is stale, "
                    "however tidy it looks.")
        score -= 10

    score = max(0.0, min(100.0, score))
    if len(flags) >= 2 or score < 40:
        label = "FRAGILE"
    elif flags or score < 65:
        label = "CROWDED"
    elif score < 85:
        label = "LEANING"
    else:
        label = "BALANCED"

    return Verdict(
        desk="perps", market_id=symbol, snapshot_id=snapshot_id,
        score=round(score, 2), label=label,
        bull_evidence=bull, bear_evidence=bear, red_flags=flags,
        fair_price=None,
        data_timestamp=_ts_iso(market["funding_update_ts"]),
    )


def _ts_iso(ts):
    if ts is None:
        return None
    from datetime import datetime, timezone
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def score_snapshot(payloads, snapshot_id):
    """Score every perp in one loaded velocity snapshot (see
    velocity.load_snapshot) -> list[Verdict]."""
    from . import velocity
    markets = velocity.perp_markets(payloads["markets"])
    out = []
    for m in markets:
        symbol = m["symbol"]
        out.append(score_market(
            m,
            velocity.funding_series(payloads[f"funding_{symbol}"]),
            velocity.candle_series(payloads[f"candles_{symbol}"]),
            velocity.trade_flow(payloads[f"trades_{symbol}"]),
            velocity.book_levels(payloads[f"book_{symbol}"]),
            snapshot_id,
        ))
    return out
