"""Prediction scorer — price trust + settlement trust (PLAN.md 4.2).

Question per shortlisted market, per cycle: is this price real, and
will it settle honestly?  Verdict classes: TRUSTED / PRICED-RIGHT /
MISPRICED / UNRESOLVABLE / UNTRUSTWORTHY-SETTLEMENT /
INSUFFICIENT_DATA.

Two halves:

1. The BIRTH SCREEN (screen_rules): the market's own rules_url text,
   fetched once at birth, checked for stated settlement values, a
   named resolution source, a fallback, and the exchange's
   reserved-deviation clause.  The patterns are drawn from Pascal's
   three real templates (source-named, source-described, and
   condition-deferential — all sampled live 3 Dec 2026).  A market
   that fails on ambiguity is UNRESOLVABLE and the desk never trades
   it, however mispriced it looks — the refusal is published.

2. The PRICE VERDICT: Pascal mid vs the Polymarket mirror reference
   (mirror.py), spread/depth, OI concentration from top-holders,
   long/short imbalance, time to resolution.  fair_price — what
   calibration grades — is the mirror's price where a mirror exists
   (the deeper market is the desk's fair estimate; Pascal's mid is
   the print under examination), else Pascal's own mid, with the
   basis recorded on the verdict.

Label precedence (first match wins): UNRESOLVABLE (rules ambiguous)
> MISPRICED (mirror divergence > 5c, or dust-priced certainty — a
live, checkable price claim headlines over structural flags, which
still print in full) > UNTRUSTWORTHY-SETTLEMENT (deviation clause +
thin book, or one holder controlling a settlement-relevant share)
> INSUFFICIENT_DATA (no reference and nothing ever traded)
> PRICED-RIGHT (mirror agrees, no flags) > TRUSTED (native, clean
screen, no flags) > fallback INSUFFICIENT_DATA.  Red flags cap the
score: any flag <= 65, UNTRUSTWORTHY-SETTLEMENT <= 45,
UNRESOLVABLE <= 30.
"""

from __future__ import annotations

import re

from .models import Verdict

MIRROR_DIVERGENCE_FLAG_CENTS = 5     # sustained 2+ cycles (PLAN.md 4.2)
DUST_CERTAINTY_CENTS = (3, 97)       # mark outside this band, far-dated
DESK_SIZE_USD = 100.0                # the desk's paper size (agent.py)
CONCENTRATION_FLAG = 0.90            # top-1 share of a listed side
CONCENTRATION_WARN = 0.50

# ------------------------------------------------------------- rules screen

_SETTLES_1 = re.compile(r"settles?\s+to\s+`?1`?", re.I)
_SETTLES_0 = re.compile(
    r"(settles?\s+to\s+`?0`?|and\s+to\s+`0`|to\s+`0`\s+otherwise"
    r"|to\s+`0`\s+if\b)(?![\d.])",
    re.I)
_HALF = re.compile(r"(settles?\s+to\s+`?0\.5`?|pays?\s+out\s+50-50|50/50)", re.I)
_SOURCE_PATTERNS = (
    re.compile(r"[Tt]he (?:primary )?resolution source for this market (?:is|will be)\s+([^.,\n]+)"),
    re.compile(r"[Tt]he resolution sources for this market (?:is|will be)\s+([^.;\n]+)"),
    re.compile(r"[Tt]he primary resolution sources are\s+([^.;]+)"),
    re.compile(r"[Tt]he primary resolution source is\s+([^.,\n]+)"),
    re.compile(r"[Tt]he primary sources are\s+([^.,\n]+)"),
    re.compile(r"[Tt]he resolution sources are\s+([^.;]+)"),
    re.compile(r"[Tt]he resolution source (?:for this market )?is\s+([^.,\n]+)"),
    re.compile(r"Resolution uses (?:official )?information from\s+([^.,]+)"),
    re.compile(r"Resolution uses\s+([^.,]+)"),
    re.compile(r"Resolution is based on\s+([^.,]+)"),
    re.compile(r"resolves according to\s+([^.,\n]+)"),
    re.compile(r"[Tt]he primary resolution source will be\s+([^.,\n]+)"),
    re.compile(r"Resolution follows\s+([^.,\n]+)"),
    re.compile(r"Use\s+([^.,]+?)\s+as the primary evidence"),
    re.compile(r"will resolve according to\s+([^.\n]+)"),
    re.compile(r"settles?\s+to\s+`?1`?\s+if\s+([A-Z][\w&'’ ]+?)\s+publishes\b"),
)
_CONDITION_DECIDES = re.compile(
    r"on-chain Polygon condition referenced below decides", re.I)
_FALLBACK_PATTERNS = (
    re.compile(r"If the[^.]*\b(unavailable|has not resolved|not resolved)\b", re.I),
    re.compile(r"If no[^.]*\breleased by\b", re.I),
    re.compile(r"If the condition has not resolved[^.]*", re.I),
    re.compile(r"[Ii]n the event of[^.]*", re.I),
)
_DEVIATION = re.compile(r"reserves the right to resolve", re.I)
_CONDITION_ID = re.compile(r"condition ID:\s*`(0x[0-9a-fA-F]{64})`")


def screen_rules(rules_text: str) -> dict:
    """Checklist-parse one market's rules Markdown.

    Returns {named_source, source_name, settlement_values_stated,
    half_settlement_stated, fallback_stated, deviation_clause,
    condition_id, ambiguous, notes}.  ``ambiguous`` is the desk veto:
    settlement values unstated OR no identifiable resolution source.
    """
    text = rules_text or ""
    notes = []
    settles = bool(_SETTLES_1.search(text)) and bool(_SETTLES_0.search(text))
    if not settles:
        notes.append("settlement values (1/0) are not stated in the rules")
    source_name = None
    for pat in _SOURCE_PATTERNS:
        m = pat.search(text)
        if m:
            source_name = m.group(1).strip()
            break
    if source_name is None and _CONDITION_DECIDES.search(text):
        source_name = "the referenced on-chain Polygon condition itself"
    if source_name is None:
        notes.append("no identifiable resolution source in the rules")
    fallback = any(p.search(text) for p in _FALLBACK_PATTERNS)
    if not fallback:
        notes.append("no fallback stated if the source fails")
    deviation = bool(_DEVIATION.search(text))
    if deviation:
        notes.append("the exchange reserves the right to resolve "
                     "differently in exceptional circumstances")
    cid = _CONDITION_ID.search(text)
    return {
        "named_source": source_name is not None,
        "source_name": source_name,
        "settlement_values_stated": settles,
        "half_settlement_stated": bool(_HALF.search(text)),
        "fallback_stated": fallback,
        "deviation_clause": deviation,
        "condition_id": cid.group(1) if cid else None,
        "ambiguous": not settles or source_name is None,
        "notes": notes,
    }


# ------------------------------------------------------------------- scorer

def score_market(market, mirror_rec, rules_screen, book, concentration,
                 snapshot_id, prior_divergence_cents=None, now_ms=None,
                 mirror_expected=False):
    """Score one shortlisted Pascal market -> models.Verdict.

    ``mirror_expected`` distinguishes a mirror the desk chose not to
    fetch (inactive tier — no deduction, the gap is ours) from one it
    tried and failed to get (a deduction — the reference is missing).
    """
    symbol = market["symbol"]
    bull, bear, flags = [], [], []
    score = 100.0
    mid = market["mid"]
    mark = market["mark_price"]

    # --- birth screen ---------------------------------------------------
    deviation = False
    if rules_screen is None:
        bear.append("Birth screen pending: this market's rules have not "
                    "been fetched yet, so its settlement terms are unchecked.")
        score -= 5
    else:
        deviation = rules_screen["deviation_clause"]
        if rules_screen["ambiguous"]:
            flags.append("Unresolvable as written: " +
                         "; ".join(n for n in rules_screen["notes"]
                                   if "not stated" in n
                                   or "no identifiable" in n) + ".")
            bear.append(flags[-1])
        else:
            bull.append(f"Rules name their source "
                        f"({rules_screen['source_name']}) and state their "
                        f"settlement values.")
        if deviation:
            bear.append("The rules reserve the exchange a right to resolve "
                        "differently in exceptional circumstances.")

    # --- book thinness (needed by the deviation combination) ------------
    exit_depth = None
    if book is not None and book.get("mid") is not None:
        exit_depth = min(book["bid_depth_2pct_usd"] or 0.0,
                         book["ask_depth_2pct_usd"] or 0.0)
    thin = exit_depth is not None and exit_depth < DESK_SIZE_USD
    if deviation and thin:
        flags.append(f"Deviation clause + thin book: the exchange may "
                     f"resolve differently, and the ±2% book holds only "
                     f"${exit_depth:,.0f} — too thin to make an appeal "
                     f"economic.")
        bear.append(flags[-1])
        score -= 15

    # --- mirror divergence ------------------------------------------------
    # The comparison print is the book MID only when the book is a
    # real two-sided market (spread <= 25c).  On a wider book the mid
    # is the midpoint of a nonsense range (audit finding, 3 Dec 2026:
    # an 82c-wide book produced a phantom 38c "divergence" while the
    # venue's own mark agreed with the mirror to 0.3c) — there the
    # venue's MARK is the print under examination, and the evidence
    # says which print was compared.
    divergence_cents = None
    if market["spread"] is not None and market["spread"] <= 0.25:
        pascal_print, print_kind = mid, "mid"
    else:
        pascal_print, print_kind = mark, "mark (book too wide to mid)"
    if mirror_rec is not None and mirror_rec.get("price") is not None \
            and pascal_print is not None:
        divergence_cents = abs(pascal_print - mirror_rec["price"]) * 100
        if divergence_cents <= 2:
            bull.append(f"Pascal's {print_kind} is within "
                        f"{divergence_cents:.1f}¢ of the Polymarket "
                        f"mirror ({mirror_rec['price']:.3f}).")
        elif divergence_cents <= MIRROR_DIVERGENCE_FLAG_CENTS:
            bear.append(f"Pascal's {print_kind} sits "
                        f"{divergence_cents:.1f}¢ from the Polymarket "
                        f"mirror.")
            score -= 8
        else:
            bear.append(f"Pascal's {print_kind} sits "
                        f"{divergence_cents:.1f}¢ from the Polymarket "
                        f"mirror — one of the two prints is wrong.")
            score -= 15
            if prior_divergence_cents is not None \
                    and prior_divergence_cents > MIRROR_DIVERGENCE_FLAG_CENTS:
                flags.append(f"Mirror divergence sustained: "
                             f"{divergence_cents:.1f}¢ now, "
                             f"{prior_divergence_cents:.1f}¢ last cycle.")
                bear.append(flags[-1])
            else:
                bear.append("Divergence flag arms if this gap survives a "
                            "second cycle.")
    elif market.get("condition_id"):
        if mirror_expected:
            bear.append("The mirror's price could not be fetched this "
                        "cycle — this print is unchecked against its "
                        "reference.")
            score -= 5
        else:
            bear.append("Not checked against its Polymarket mirror this "
                        "cycle (inactive tier: no OI, no 24h trades).")

    # --- spread -----------------------------------------------------------
    if market["spread"] is not None:
        spread_cents = market["spread"] * 100
        if spread_cents <= 2:
            bull.append(f"Tight book: {spread_cents:.1f}¢ spread.")
        elif spread_cents <= 10:
            bear.append(f"Spread is {spread_cents:.1f}¢ — the print is a "
                        f"range, not a point.")
            score -= 5
        elif spread_cents <= 25:
            bear.append(f"Spread is {spread_cents:.1f}¢ wide.")
            score -= 12
        else:
            bear.append(f"Spread is {spread_cents:.1f}¢ wide — there is "
                        f"no single price here to trust.")
            score -= 20

    # --- depth --------------------------------------------------------------
    if exit_depth is not None:
        if exit_depth >= 10 * DESK_SIZE_USD:
            bull.append(f"The ±2% book holds ${exit_depth:,.0f} on the thin "
                        f"side — the desk's size can exit at this print.")
        elif thin:
            bear.append(f"The ±2% book holds only ${exit_depth:,.0f} on the "
                        f"thin side — the desk's own size could not exit at "
                        f"this print.")
            score -= 10

    # --- concentration ------------------------------------------------------
    # A top-1 share is only a settlement-relevant FLAG when the side
    # it controls is worth at least the desk's own size; below that,
    # one holder owning 100% of a $12 register is evidence, not a flag
    # (audit finding, 3 Dec 2026: the raw share flagged 238 markets,
    # most of them trivially small registers).
    concentrated = False
    if concentration is not None and mid is not None:
        worst = 0.0
        worst_side = None
        worst_notional = 0.0
        for side, price_side in (("longs", mid), ("shorts", 1 - mid)):
            share = concentration[side]["top1_share_of_listed"]
            notional = (concentration[side]["total_size"] or 0.0) * price_side
            if share is not None and share > worst:
                worst, worst_side, worst_notional = share, side, notional
        if worst >= CONCENTRATION_FLAG and worst_notional >= DESK_SIZE_USD:
            flags.append(f"Concentrated OI: one holder is {worst:.1%} of the "
                         f"listed {worst_side[:-1]} side "
                         f"(${worst_notional:,.0f} listed) — a "
                         f"settlement-relevant share in one hand.")
            bear.append(flags[-1])
            concentrated = True
            score -= 15
        elif worst >= CONCENTRATION_WARN:
            bear.append(f"One holder is {worst:.1%} of the listed "
                        f"{worst_side[:-1]} side (${worst_notional:,.0f} "
                        f"listed).")
            score -= 10
        elif worst > 0:
            bull.append("No single holder dominates the listed register.")

    # --- interest imbalance ---------------------------------------------------
    li = market["long_interest"] or 0.0
    si = market["short_interest"] or 0.0
    if li + si > 0:
        imbalance = abs(li - si) / (li + si)
        if imbalance > 0.8:
            bear.append(f"Interest is one-sided ({imbalance:.0%} imbalance: "
                        f"{li:,.0f} long / {si:,.0f} short).")
            score -= 6

    # --- dust-priced certainty --------------------------------------------------
    days_out = None
    if now_ms is not None and market["expected_resolution_ts_ms"]:
        days_out = (market["expected_resolution_ts_ms"] - now_ms) / 86_400_000
    ref_price = pascal_print
    if ref_price is not None and days_out is not None and days_out > 30:
        cents = ref_price * 100
        if cents >= DUST_CERTAINTY_CENTS[1] or cents <= DUST_CERTAINTY_CENTS[0]:
            flags.append(f"Dust-priced certainty: the print is {cents:.1f}¢ "
                         f"with resolution {days_out:.0f} days out and no "
                         f"source publication yet — certainty wearing a suit.")
            bear.append(flags[-1])
            score -= 12

    # --- liveness -----------------------------------------------------------------
    if (market["trades_all_time"] or 0) == 0 and (market["open_interest"] or 0) == 0:
        bear.append("No trade has ever tested this book and no interest is "
                    "open — the print is untested.")
        score -= 8

    # --- fair price -----------------------------------------------------------------
    if mirror_rec is not None and mirror_rec.get("price") is not None:
        fair_price, basis = mirror_rec["price"], "polymarket_mirror"
    elif mid is not None:
        fair_price, basis = mid, "pascal_mid"
    else:
        fair_price, basis = mark, "pascal_mark"

    # --- label -------------------------------------------------------------------------
    ambiguous = bool(rules_screen and rules_screen["ambiguous"])
    mispriced = (divergence_cents is not None
                 and divergence_cents > MIRROR_DIVERGENCE_FLAG_CENTS) \
        or any(f.startswith("Dust-priced certainty") for f in flags)
    if ambiguous:
        label = "UNRESOLVABLE"
        score = min(score, 30.0)
    elif mispriced:
        # A live, checkable price disagreement is the headline claim;
        # structural flags still print in full beneath it.
        label = "MISPRICED"
    elif any(f.startswith("Deviation clause + thin book") for f in flags) \
            or concentrated:
        label = "UNTRUSTWORTHY-SETTLEMENT"
        score = min(score, 45.0)
    elif mirror_rec is None and (market["trades_all_time"] or 0) == 0 \
            and (market["open_interest"] or 0) == 0:
        label = "INSUFFICIENT_DATA"
    elif mirror_rec is not None and divergence_cents is not None \
            and divergence_cents <= MIRROR_DIVERGENCE_FLAG_CENTS \
            and not flags:
        label = "PRICED-RIGHT"
    elif mirror_rec is None and not flags and rules_screen is not None \
            and not ambiguous and (market["spread"] or 99) <= 0.10:
        label = "TRUSTED"
    else:
        label = "INSUFFICIENT_DATA"
    if label == "INSUFFICIENT_DATA":
        # No fair claim exists for a market the bureau cannot judge:
        # the mid/mark is a reference print, not a fair price, and
        # publishing it as one invites a consumer (the desk did, in
        # the 3 Dec cycles) to trade mark-mid noise against it.
        fair_price, basis = None, None
    if flags:
        score = min(score, 65.0)
    score = max(0.0, min(100.0, score))

    return Verdict(
        desk="prediction", market_id=symbol, snapshot_id=snapshot_id,
        score=round(score, 2), label=label,
        bull_evidence=bull, bear_evidence=bear, red_flags=flags,
        fair_price=fair_price, fair_price_basis=basis,
        data_timestamp=None,
    )
