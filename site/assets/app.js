// FairPrint site app — renders the wire / desk / morgue / calibration
// sections from the static exports under api/ (see
// fairprint/export_api.py).  Real data only: every number on the page
// comes from an export payload, and the data's age is shown in the
// masthead.  Design direction is the owner's pick (DESIGN-BRIEF.md);
// this wiring is skin-neutral.

const $ = (id) => document.getElementById(id);

function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

function verdictCard(v) {
  const card = el("article", null, "verdict");
  card.appendChild(el("h3", `${v.market_id} — ${v.label}`));
  card.appendChild(el("p", `Score ${v.score} · snapshot ${v.snapshot_id}`, "meta"));
  const list = (title, items) => {
    if (!items || !items.length) return;
    card.appendChild(el("p", title, "ev-title"));
    const ul = el("ul");
    items.forEach((t) => ul.appendChild(el("li", t)));
    card.appendChild(ul);
  };
  list("For the print:", v.bull_evidence);
  list("Against:", v.bear_evidence);
  if (v.red_flags && v.red_flags.length) list("Red flags:", v.red_flags);
  if (v.venue_disclosure) card.appendChild(el("p", v.venue_disclosure, "note"));
  return card;
}

async function load(path) {
  const resp = await fetch(path);
  if (!resp.ok) throw new Error(`${path}: ${resp.status}`);
  return resp.json();
}

async function main() {
  const index = await load("api/index.json");
  const age = $("data-age");
  if (age) age.textContent = index.created_at || index.snapshot_id;

  // The wire — the export's own front-page selection.
  const wire = $("wire");
  const wireData = await load("api/wire.json");
  (wireData.perps || []).forEach((v) => wire.appendChild(verdictCard(v)));
  (wireData.prediction_highlights || []).forEach((v) =>
    wire.appendChild(verdictCard(v)));
  const labels = index.desks.prediction.labels || {};
  wire.appendChild(el("p",
    `Prediction desk: ${index.desks.prediction.scored} markets scored ` +
    `(${Object.entries(labels).map(([k, n]) => `${k} ${n}`).join(" · ")}); ` +
    `${index.desks.prediction.unscored} more listed as unscored, with ` +
    `reasons, in the API.`, "note"));

  // The desk.
  const desk = $("desk");
  const agentData = await load("api/agent.json");
  const d = index.desk;
  desk.appendChild(el("p",
    `Cash $${Number(d.cash).toFixed(2)} · Equity ` +
    `${d.equity == null ? "—" : "$" + Number(d.equity).toFixed(2)} · ` +
    `Open ${d.open} · Closed ${d.closed} · Realised ` +
    `$${Number(d.realised_pnl).toFixed(2)}`));
  (agentData.open_positions || []).forEach((p) => {
    desk.appendChild(el("p",
      `OPEN ${p.desk} ${p.market_id} — ${p.side} @ ${p.entry_price} · ` +
      `stake $${p.stake}` +
      (p.unrealised_pnl != null
        ? ` · unrealised $${Number(p.unrealised_pnl).toFixed(2)}` : "")));
  });
  (agentData.notes || []).forEach((n) => {
    desk.appendChild(el("p", `NOTE ${n.market_id}: ${n.note}`, "note"));
  });
  const anomalies = agentData.anomalies || [];
  if (anomalies.length) {
    desk.appendChild(el("p",
      `${anomalies.length} duplicate CLOSE entries from the 3 Dec ` +
      `replay bug are published in the API as anomalies — they match ` +
      `no open position and move no money. See the ledger NOTE.`, "note"));
  }

  // The morgue.
  const morgue = $("morgue");
  const autopsy = await load("api/autopsy.json");
  morgue.appendChild(el("p", `${autopsy.count} autopsies filed.`));
  (autopsy.records || []).slice(0, 20).forEach((r) => {
    morgue.appendChild(el("p",
      `${r.desk} ${r.market_id} — ${r.cause}` +
      (r.brier != null ? ` · Brier ${Number(r.brier).toFixed(4)}` : "")));
  });

  // Calibration.
  const cal = $("calibration");
  const c = await load("api/calibration.json");
  cal.appendChild(el("p",
    `Prediction calibration: n = ${c.prediction.n}` +
    (c.prediction.mean_brier != null
      ? ` · mean Brier ${Number(c.prediction.mean_brier).toFixed(4)}`
      : " — no verdict has settled yet; the board publishes only settled facts.")));
  const pc = c.perps_crowding.counts;
  cal.appendChild(el("p",
    `Perps crowding grades (72h window): ${pc.hit} hit · ${pc.miss} miss · ` +
    `${pc.pending} pending.`));
  cal.appendChild(el("p", c.note, "note"));
}

main().catch((err) => {
  const age = $("data-age");
  if (age) age.textContent = `export unavailable (${err.message})`;
});
