// FairPrint production site — renders every page from the static
// exports under api/ (see fairprint/export_api.py).  No figure is
// hard-coded: each number on each page is read out of an export
// payload at load, and the snapshot stamp is shown in the nav and
// footer rather than hidden.

const $ = (id) => document.getElementById(id);

function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

async function load(path) {
  const resp = await fetch(path);
  if (!resp.ok) throw new Error(`${path}: ${resp.status}`);
  return resp.json();
}

const fmtInt = (n) => Number(n).toLocaleString("en-US");

function fmtMoney(n) {
  if (n == null) return "—";
  const v = Number(n);
  const s = Math.abs(v).toLocaleString("en-US",
    { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return (v < 0 ? "−$" : "$") + s;
}

function fmtPrice(n) {
  if (n == null) return "—";
  const v = Number(n);
  if (Math.abs(v) >= 100) return v.toLocaleString("en-US",
    { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  if (Math.abs(v) >= 1) return v.toFixed(3);
  return v.toFixed(4);
}

const fmtCents = (dollars) => `${(Number(dollars) * 100).toFixed(1)}¢`;

function chip(label) {
  const slug = String(label || "").toLowerCase().replace(/[^a-z0-9]+/g, "-");
  return el("span", label, `chip chip-${slug}`);
}

function statCard(value, label, sub, negative) {
  const card = el("div", null, "stat-card");
  const v = el("div", value, "stat-value" + (negative ? " negative" : ""));
  card.appendChild(v);
  card.appendChild(el("div", label, "stat-label"));
  if (sub) card.appendChild(el("div", sub, "stat-sub"));
  return card;
}

/* A verdict card — the same field accesses on the perps and
   prediction pages: market, label, score, two-sided evidence,
   red flags, and (prediction) the rules screen + mirror figures. */
function verdictCard(v) {
  const card = el("article", null, "verdict");
  const head = el("div", null, "verdict-head");
  const left = el("div");
  left.appendChild(el("div", v.market_id, "v-market"));
  left.appendChild(el("div",
    v.data_timestamp ? `market data ${v.data_timestamp}` : `snapshot ${v.snapshot_id}`,
    "v-meta"));
  head.appendChild(left);
  const right = el("div", null, "v-right");
  const score = el("div", null, "v-score");
  score.appendChild(document.createTextNode(Number(v.score).toFixed(1)));
  const small = el("small", " / 100");
  score.appendChild(small);
  right.appendChild(score);
  const lab = el("div", null, "v-label");
  lab.appendChild(chip(v.label));
  right.appendChild(lab);
  head.appendChild(right);
  card.appendChild(head);

  if (v.desk === "prediction" &&
      (v.fair_price != null || v.divergence_cents != null)) {
    const facts = el("div", null, "v-facts");
    if (v.fair_price != null) {
      const s = el("span");
      s.appendChild(document.createTextNode("Fair price "));
      s.appendChild(el("b", fmtCents(v.fair_price)));
      if (v.fair_price_basis) s.appendChild(document.createTextNode(
        ` (${v.fair_price_basis.replace(/_/g, " ")})`));
      facts.appendChild(s);
    }
    if (v.divergence_cents != null) {
      const s = el("span");
      s.appendChild(document.createTextNode("Mirror divergence "));
      s.appendChild(el("b", `${Number(v.divergence_cents).toFixed(1)}¢`));
      facts.appendChild(s);
    }
    card.appendChild(facts);
  }

  const ev = el("div", null, "evidence");
  const mk = (title, items, cls) => {
    const col = el("div", null, cls);
    col.appendChild(el("h4", title));
    const ul = el("ul");
    (items || []).forEach((t) => ul.appendChild(el("li", t)));
    col.appendChild(ul);
    return col;
  };
  ev.appendChild(mk("For the print", v.bull_evidence, "for"));
  ev.appendChild(mk("Against", v.bear_evidence, "against"));
  card.appendChild(ev);

  if (v.red_flags && v.red_flags.length) {
    const flags = el("div", null, "flags");
    flags.appendChild(el("h4", "Red flags"));
    const ul = el("ul");
    v.red_flags.forEach((t) => ul.appendChild(el("li", t)));
    flags.appendChild(ul);
    card.appendChild(flags);
  }

  if (v.desk === "prediction" && v.rules_screen) {
    const rs = v.rules_screen;
    const box = el("div", null, "rules-screen");
    box.appendChild(el("div", "Settlement rules — screened", "rs-title"));
    const items = el("div", null, "rs-items");
    const yn = (b) => (b ? "yes" : "no");
    const add = (label, val) => {
      const s = el("span");
      s.appendChild(document.createTextNode(`${label}: `));
      s.appendChild(el("b", val));
      items.appendChild(s);
    };
    add("Resolution source named", yn(rs.named_source));
    add("Settlement values stated", yn(rs.settlement_values_stated));
    add("Deviation clause", rs.deviation_clause ? "present" : "none");
    add("Fallback if source fails", yn(rs.fallback_stated));
    add("Half-settlement stated", yn(rs.half_settlement_stated));
    add("Ambiguous wording", yn(rs.ambiguous));
    add("Rules changed since listing", yn(rs.rules_changed_since_birth));
    box.appendChild(items);
    if (rs.notes && rs.notes.length) {
      box.appendChild(el("div", rs.notes.join(" · "), "rs-notes"));
    }
    card.appendChild(box);
  }
  return card;
}

/* The disputed funding print, extracted from the SOL-PERP verdict's
   own evidence in the export — the hero panel shows the venue's two
   prints side by side, exactly as filed. */
function disputedFunding(wire) {
  for (const v of wire.perps || []) {
    for (const line of v.bear_evidence || []) {
      const m = line.match(/settled records say (-?[\d.]+)\/h while \/stats\/markets prints ([+-]?[\d.]+)/);
      if (m) return { market: v.market_id, settled: m[1], stats: m[2], sentence: line };
    }
  }
  return null;
}

/* ---------------- pages ---------------- */

async function pageHome(index) {
  const wire = await load("api/wire.json");
  const d = disputedFunding(wire);
  if (d) {
    $("cp-market").textContent = `${d.market} · funding`;
    $("cp-settled").textContent = `${d.settled} /h`;
    $("cp-settled").classList.add(Number(d.settled) < 0 ? "neg" : "pos");
    $("cp-stats").textContent = `${d.stats} /h`;
    $("cp-stats").classList.add(Number(d.stats) < 0 ? "neg" : "pos");
    $("cp-sentence").textContent = d.sentence;
  } else {
    $("cp-rows").style.display = "none";
    $("cp-sentence").textContent =
      "No funding disagreement in the current snapshot.";
  }

  const perps = index.desks.perps;
  const pred = index.desks.prediction;
  const desk = index.desk;
  const totalVerdicts = perps.markets + pred.scored;
  const settlements = index.settlements_this_cycle || {};
  const sVals = Object.values(settlements);
  const sClean = sVals.filter((s) => s === "clean").length;

  const stats = $("home-stats");
  stats.appendChild(statCard(fmtInt(totalVerdicts), "verdicts on file",
    `${perps.markets} perpetuals · ${fmtInt(pred.scored)} prediction markets`));
  stats.appendChild(statCard(`${sClean} / ${sVals.length}`,
    "settlements verified clean",
    "checked this cycle against each market's own rules"));
  stats.appendChild(statCard(fmtMoney(desk.equity), "paper desk equity",
    desk.equity < 0
      ? "published as-is — the desk is underwater and says so"
      : "the desk's own book, losses included",
    desk.equity < 0));
  stats.appendChild(statCard(`n = ${index.calibration.prediction_n}`,
    "calibration grades so far",
    index.calibration.prediction_n === 0
      ? "no scored verdict has settled yet — the board stays empty until one does"
      : "settled verdicts, graded"));

  const hl = $("home-highlights");
  const card = (href, kicker, title, text, figure, negative) => {
    const a = el("a", null, "hl-card");
    a.href = href;
    a.appendChild(el("div", kicker, "hl-kicker"));
    a.appendChild(el("h3", title));
    a.appendChild(el("p", text));
    a.appendChild(el("div", figure, "hl-figure" + (negative ? " negative" : "")));
    return a;
  };
  const pl = perps.labels || {};
  const dl = pred.labels || {};
  hl.appendChild(card("perps.html", "Perpetuals · Velocity",
    "Crowding checks",
    "Open interest, settled funding, mark against oracle, and the book a crowd would have to exit through.",
    `${perps.markets} markets · ${pl.CROWDED || 0} crowded · ${pl.LEANING || 0} leaning`));
  hl.appendChild(card("prediction.html", "Prediction · Pascal",
    "Price & settlement checks",
    "The book, the mirror, the holders — and the settlement rules, read in full, because a market is only as good as the clause that ends it.",
    `${fmtInt(pred.scored)} scored · ${dl.MISPRICED || 0} mispriced · ${dl["UNTRUSTWORTHY-SETTLEMENT"] || 0} untrustworthy settlements`));
  hl.appendChild(card("desk.html", "The bureau's own book",
    "The paper desk",
    "One desk trades both sets of verdicts, settles only at prices the book could actually pay, and keeps an append-only ledger.",
    `Equity ${fmtMoney(desk.equity)} · ${desk.open} open · ${desk.closed} closed`,
    desk.equity < 0));
  hl.appendChild(card("settlements.html", "Endings, verified",
    "Settlement checks",
    "When a market ends, its settlement is a print like any other. Each one is re-read against the market's own rules.",
    `${sVals.length} checked this cycle · ${sClean} clean · ${index.autopsies} autopsies`));
  const pc = index.calibration.perps_crowding || {};
  hl.appendChild(card("calibration.html", "The bureau, graded",
    "Calibration",
    "The bureau scores its own verdicts once they settle — published next to the desk's paper result, never instead of it.",
    `Prediction n = ${index.calibration.prediction_n} · crowding ${pc.pending || 0} pending`));
  hl.appendChild(card("api.html", "For other agents",
    "The trust API",
    "Everything on this site is an export. Any agent can read the verdicts, the ledger and the grades as static JSON.",
    `${fmtInt(totalVerdicts)} verdict records · ${fmtInt(pred.unscored)} unscored, listed with reasons`));
}

async function pagePerps(index) {
  const wire = await load("api/wire.json");
  $("venue-disclosure").textContent =
    index.desks.perps.venue_disclosure || "";
  const list = $("perps-list");
  (wire.perps || []).forEach((v) => list.appendChild(verdictCard(v)));
  $("perps-count").textContent =
    `${(wire.perps || []).length} markets · snapshot ${wire.snapshot_id}`;
}

async function pagePrediction(index) {
  const wire = await load("api/wire.json");
  const pred = index.desks.prediction;
  const summary = $("label-summary");
  Object.entries(pred.labels || {}).forEach(([label, n]) => {
    const item = el("span", null, "ls-item");
    item.appendChild(chip(label));
    item.appendChild(el("b", fmtInt(n)));
    summary.appendChild(item);
  });
  $("pred-count").textContent =
    `${fmtInt(pred.scored)} markets scored · snapshot ${index.snapshot_id}`;
  const list = $("pred-highlights");
  (wire.prediction_highlights || []).forEach((v) =>
    list.appendChild(verdictCard(v)));

  const unscored = await load("api/unscored.json");
  $("unscored-summary").textContent =
    `${fmtInt(unscored.count)} markets are listed as unscored — each with ` +
    `its reason, in api/unscored.json. The universe is never silently dropped.`;
  const byReason = {};
  (unscored.markets || []).forEach((m) => {
    (m.reasons || []).forEach((r) => { byReason[r] = (byReason[r] || 0) + 1; });
  });
  const reasons = $("unscored-reasons");
  Object.entries(byReason).sort((a, b) => b[1] - a[1]).forEach(([r, n]) => {
    const item = el("span", null, "ls-item");
    item.appendChild(el("span", r));
    item.appendChild(el("b", fmtInt(n)));
    reasons.appendChild(item);
  });
}

async function pageDesk() {
  const a = await load("api/agent.json");
  const stats = $("desk-stats");
  stats.appendChild(statCard(fmtMoney(a.starting_balance), "starting balance",
    "paper funds, fixed at the ledger's first entry"));
  stats.appendChild(statCard(fmtMoney(a.cash), "cash",
    "after every matched open and close", a.cash < 0));
  stats.appendChild(statCard(fmtMoney(a.equity), "equity",
    "cash plus open positions at their last realisable marks", a.equity < 0));
  stats.appendChild(statCard(fmtMoney(a.realised_pnl), "realised P&L",
    `${a.closed_positions.length} matched closes`, a.realised_pnl < 0));

  const openBody = $("open-rows");
  (a.open_positions || []).forEach((p) => {
    const tr = el("tr");
    tr.appendChild(el("td", p.market_id, "market"));
    tr.appendChild(el("td", p.desk));
    tr.appendChild(el("td", p.side));
    tr.appendChild(el("td", fmtPrice(p.entry_price), "num"));
    tr.appendChild(el("td", fmtPrice(p.mark), "num"));
    tr.appendChild(el("td", fmtMoney(p.stake), "num"));
    const pnl = el("td", fmtMoney(p.unrealised_pnl), "num " +
      (p.unrealised_pnl < 0 ? "neg" : "pos"));
    tr.appendChild(pnl);
    openBody.appendChild(tr);
  });
  $("open-count").textContent = `${(a.open_positions || []).length} open`;

  const notes = $("audit-notes");
  (a.notes || []).forEach((n) => {
    const box = el("div", null, "audit-note");
    box.appendChild(el("div",
      `Ledger note · seq ${n.seq} · snapshot ${n.snapshot_id}`, "an-title"));
    box.appendChild(document.createTextNode(n.note));
    notes.appendChild(box);
  });

  const anomalies = a.anomalies || [];
  $("anomaly-note").textContent =
    `${anomalies.length} CLOSE entries in the ledger match no open position — ` +
    `the residue of the 3 Dec replay bug described in the note above. They are ` +
    `published in api/agent.json as anomalies and move no money. ` +
    `Ledger entries in total: ${a.entries_total}.`;

  const closedBody = $("closed-rows");
  (a.closed_positions || []).forEach((p) => {
    const tr = el("tr");
    tr.appendChild(el("td", p.market_id, "market"));
    tr.appendChild(el("td", p.desk));
    tr.appendChild(el("td", (p.close_reason || "").replace(/_/g, " ")));
    tr.appendChild(el("td", fmtPrice(p.print_price), "num"));
    tr.appendChild(el("td", fmtPrice(p.exit_price), "num"));
    tr.appendChild(el("td", fmtMoney(p.stake), "num"));
    const pnl = el("td", fmtMoney(p.pnl), "num " + (p.pnl < 0 ? "neg" : "pos"));
    tr.appendChild(pnl);
    closedBody.appendChild(tr);
  });
  $("closed-count").textContent = `${(a.closed_positions || []).length} closed`;
  $("marks-note").textContent =
    (a.marks_freshness && a.marks_freshness.note) || "";
}

async function pageSettlements(index) {
  const settlements = index.settlements_this_cycle || {};
  const entries = Object.entries(settlements);
  const clean = entries.filter(([, s]) => s === "clean").length;
  const stats = $("settle-stats");
  stats.appendChild(statCard(fmtInt(entries.length), "settlements checked",
    "in the latest cycle's resolution window"));
  stats.appendChild(statCard(fmtInt(clean), "clean",
    "the published outcome matches the market's own rules"));
  stats.appendChild(statCard(fmtInt(entries.length - clean), "disputed",
    "outcomes that failed their own rules"));
  stats.appendChild(statCard(fmtInt(index.autopsies), "autopsies filed",
    "scored markets re-read after settling"));

  const list = $("settle-list");
  entries.forEach(([market, status]) => {
    const item = el("div", null, "settle-item");
    item.appendChild(el("span", market));
    item.appendChild(el("span", status, "pill pill-clean"));
    list.appendChild(item);
  });

  const autopsy = await load("api/autopsy.json");
  const block = $("autopsy-block");
  if (!autopsy.records || !autopsy.records.length) {
    const empty = el("div", null, "empty-state");
    empty.appendChild(el("div", "No autopsies yet", "es-big"));
    empty.appendChild(el("p",
      "An autopsy is filed when a market the bureau scored settles: the " +
      "verdict is re-read against the outcome, and the settlement is " +
      "checked against the market's own rules. None of the bureau's " +
      "scored markets has settled yet, so this shelf is empty — " +
      "and it will not be padded."));
    block.appendChild(empty);
  } else {
    autopsy.records.forEach((r) => {
      const p = el("p");
      p.appendChild(el("b", `${r.desk} ${r.market_id} — `));
      p.appendChild(document.createTextNode(r.cause || ""));
      block.appendChild(p);
    });
  }
}

async function pageCalibration() {
  const c = await load("api/calibration.json");
  const pred = $("cal-pred");
  if (c.prediction.n === 0) {
    const empty = el("div", null, "empty-state");
    empty.appendChild(el("div", "n = 0 — nothing to grade yet", "es-big"));
    empty.appendChild(el("p",
      "No prediction verdict of ours has settled, so there is no Brier " +
      "score to publish. The board publishes only settled facts: when " +
      "the first verdict settles, its grade appears here."));
    pred.appendChild(empty);
  } else {
    pred.appendChild(el("p",
      `n = ${c.prediction.n} · mean Brier ` +
      `${Number(c.prediction.mean_brier).toFixed(4)}`));
  }

  const counts = c.perps_crowding.counts;
  $("cal-counts").textContent =
    `${counts.hit} hit · ${counts.miss} miss · ${counts.pending} pending ` +
    `(${c.perps_crowding.graded.length} graded verdicts inside the 72h window)`;
  const body = $("cal-perps-rows");
  (c.perps_crowding.graded || []).forEach((g) => {
    const tr = el("tr");
    tr.appendChild(el("td", g.market_id, "market"));
    const lab = el("td");
    lab.appendChild(chip(g.label));
    tr.appendChild(lab);
    tr.appendChild(el("td", g.snapshot_id, "num"));
    tr.appendChild(el("td", g.outcome));
    body.appendChild(tr);
  });

  $("cal-note").textContent = c.note;
  $("cal-desk-pnl").textContent =
    `Desk realised P&L, published alongside: ${fmtMoney(c.desk_realised_pnl)}`;
}

async function pageApi(index) {
  const agent = await load("api/agent.json");
  const autopsy = await load("api/autopsy.json");
  const unscored = await load("api/unscored.json");
  const wire = await load("api/wire.json");
  const perps = index.desks.perps;
  const pred = index.desks.prediction;
  const totalVerdicts = perps.markets + pred.scored;
  const rows = [
    ["api/index.json", "Snapshot stamp, per-desk label counts, the desk summary, this cycle's settlement checks.", "1 file"],
    ["api/wire.json", "The front selection: every perps verdict plus the prediction highlights.", `${(wire.perps || []).length} perps · ${(wire.prediction_highlights || []).length} highlights`],
    ["api/verdicts/<market>.json", "The current verdict for one market — score, label, two-sided evidence, red flags, rules screen.", `${fmtInt(totalVerdicts)} files`],
    ["api/history/<market>.json", "Every verdict the bureau has filed on one market, oldest first.", `${fmtInt(totalVerdicts)} files`],
    ["api/agent.json", "The paper desk's derived record: cash, equity, open and closed positions, anomalies, ledger notes.", `${agent.entries_total} ledger entries`],
    ["api/autopsy.json", "Autopsies of scored markets that settled, with the settlement re-checked.", `${autopsy.count} records`],
    ["api/calibration.json", "The bureau's own grades: prediction Brier table and perps crowding outcomes, n always stated.", `prediction n = ${index.calibration.prediction_n}`],
    ["api/unscored.json", "Markets listed but not scored, each with its reason. The universe is never silently dropped.", `${fmtInt(unscored.count)} markets`],
  ];
  const body = $("api-rows");
  rows.forEach(([path, what, count]) => {
    const tr = el("tr");
    const td = el("td", null, "market");
    const a = document.createElement("a");
    a.href = path.replace("<market>", "SOL-PERP");
    a.textContent = path;
    a.className = "mono";
    td.appendChild(a);
    tr.appendChild(td);
    tr.appendChild(el("td", what));
    tr.appendChild(el("td", count, "num"));
    body.appendChild(tr);
  });
  $("api-stamp").textContent =
    `Current snapshot ${index.snapshot_id} · exported ${index.created_at}`;
}

/* ---------------- boot ---------------- */

async function main() {
  const index = await load("api/index.json");
  const snap = $("nav-snap");
  if (snap) snap.innerHTML = `snapshot <b>${index.snapshot_id}</b>`;
  const stamp = $("f-stamp");
  if (stamp) stamp.textContent =
    `Snapshot ${index.snapshot_id} · exported ${index.created_at || ""}`;
  const page = document.body.dataset.page;
  if (page === "home") await pageHome(index);
  else if (page === "perps") await pagePerps(index);
  else if (page === "prediction") await pagePrediction(index);
  else if (page === "desk") await pageDesk();
  else if (page === "settlements") await pageSettlements(index);
  else if (page === "calibration") await pageCalibration();
  else if (page === "api") await pageApi(index);
}

main().catch((err) => {
  const main = document.querySelector("main");
  if (main) {
    const box = el("div", `Export unavailable (${err.message}). ` +
      "The static JSON under api/ could not be loaded.", "load-error");
    main.prepend(box);
  }
});
