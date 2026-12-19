import { api } from "./api.js";
import { esc, fmtClock, fmtDur, fmtInr, fmtMin, fmtPct, kpis, parseDec2, parseMin, statusInfo } from "./lib.js";
import { moveExplainerSvg, timelineSvg } from "./gantt.js";

const $ = (id) => document.getElementById(id);
const S = {
  fixtures: [], fixtureId: "demo", problem: null, result: null, lastGood: null, catalog: [], scen: "normal", params: {},
  selected: null, sideTab: "job", lowTab: "orders", busy: null, error: null, range: "all", flex: null, dirty: false,
  guide: null, showAll: false, pendingProblem: null, editErr: "",
};
if (["localhost", "127.0.0.1"].includes(window.location?.hostname) || !window.location) window.__S = S;

/* ------------------------------------------------------------- helpers */
const clone = (o) => JSON.parse(JSON.stringify(o));
function download(name, text, mime = "text/plain") {
  const url = URL.createObjectURL(new Blob([text], { type: mime + ";charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
const changeList = () => (S.result ? (S.result.scenario ? S.result.scenario_changes : S.result.changes) || [] : []);
const changeMap = () => new Map(changeList().map((c) => [c.job_id, c]));
const beforeLabel = () => (S.result?.scenario ? "Previous plan" : "Baseline");
const optSchedule = () => {
  const r = S.result;
  if (!r) return { sched: [], partial: false };
  if (r.comparison.recommended === "baseline") return { sched: r.recommended_schedule, partial: false };
  if (r.optimized.schedule.length) return { sched: r.optimized.schedule, partial: false };
  if (r.partial_plan?.valid !== false && r.partial_plan) return { sched: r.partial_plan.schedule, partial: true };
  return { sched: [], partial: false };
};

/* ------------------------------------------------------------- data flow */
async function busy(label, fn) {
  if (S.busy) return;
  S.busy = label; S.error = null; renderBusy(); $("optHint").textContent = label;
  try { await fn(); } catch (e) { S.error = e; } finally { S.busy = null; renderAll(); }
}

async function loadFixture(id, solve = true) {
  const problem = await api.fixture(id);
  const catalog = await api.catalog(problem);
  S.fixtureId = id; S.selected = null; S.flex = null; S.lastGood = null; S.pendingProblem = null; S.dirty = false;
  S.scen = "normal"; S.params = {}; S.editErr = "";
  S.problem = problem;
  S.catalog = catalog;
  S.result = null;
  if (solve) await optimize(true);
}

async function optimize(inner = false) {
  const run = async () => {
    if ((!inner && document.querySelector(".lower .invalid"))) throw new Error("Correct the highlighted input before optimizing.");
    const res = await api.solve(S.problem);
    S.result = res; S.dirty = false; S.pendingProblem = null; S.flex = null;
    S.lastGood = res.recommended_schedule.length ? res.recommended_schedule : null;
    if (!inner) S.catalog = await api.catalog(S.problem);
  };
  if (inner) { S.busy = "Optimizing\u2026"; renderBusy(); await run(); } else await busy("Optimizing\u2026", run);
}

async function runScenario() {
  if (S.scen === "normal") { S.flex = null; return optimize(); }
  await busy("Applying event and re-optimizing\u2026", async () => {
    if (S.dirty || document.querySelector("#scenParams .invalid")) throw new Error(
      S.dirty ? "Optimize the edited inputs before simulating an event." : "Correct the highlighted event field.");
    const prior = S.lastGood;
    if (!prior?.length) throw new Error("Optimize a feasible starting plan before simulating an event.");
    const res = await api.scenario(S.problem, S.scen, S.params, prior);
    S.result = res; S.flex = null;
    const st = res.optimized.solver.status;
    if (res.recommended_schedule.length) {
      S.problem = res.problem; S.lastGood = res.recommended_schedule; S.pendingProblem = null;
      S.catalog = await api.catalog(S.problem);
    } else S.pendingProblem = st === "INFEASIBLE" ? res.problem : null; // not committed
    S.selected = null;
  });
}

async function applyFix(sugg) {
  await busy("Applying validated fix\u2026", async () => {
    const p = clone(S.pendingProblem || S.problem);
    const ch = sugg.changes || {};
    for (const j of p.jobs) if (ch.deadlines && ch.deadlines[j.id] != null) j.deadline = ch.deadlines[j.id];
    if (ch.power_cap_kw) p.power_cap_kw = ch.power_cap_kw;
    if (ch.uniform_deadline_extension_min) for (const j of p.jobs) if (!j.fixed_machine) j.deadline = Math.min(j.deadline + ch.uniform_deadline_extension_min, p.horizon_min);
    const res = await api.solve(p);
    S.result = res;
    if (res.recommended_schedule.length) {
      S.problem = p; S.lastGood = res.recommended_schedule; S.pendingProblem = null;
      S.flex = null; S.dirty = false; S.catalog = await api.catalog(p);
    }
  });
}

/* ------------------------------------------------------------- renderers */
function renderAll() {
  renderHeader(); renderDecision(); renderScen(); renderBanner(); renderTimeline(); renderSide(); renderLower(); renderGuide(); renderBusy();
}

function renderHeader() {
  const sel = $("fixtureSel");
  if (!sel.dataset.ready || sel.options.length !== S.fixtures.length + 1) {
    sel.innerHTML = S.fixtures.map((f) => `<option value="${esc(f.id)}">${esc(f.title)}</option>`).join("") + `<option value="__csv">Imported CSV data</option>`;
    sel.dataset.ready = "1";
  }
  sel.value = S.fixtureId in Object.fromEntries(S.fixtures.map((f) => [f.id, 1])) ? S.fixtureId : "__csv";
  const sim = $("simTag");
  sim.textContent = S.problem && S.problem.simulated === false ? "User-supplied data" : "Simulated data";
  for (const id of ["btnOptimize", "btnReset", "btnGuide"]) $(id).disabled = !!S.busy;
}

function renderDecision() {
  const r = S.result;
  const k = r ? kpis(r) : null;

  let title = "Loading plan\u2026", sub = S.problem ? S.problem.description : "";
  if (S.error && !r) title = "Could not load the plan";
  if (r) {
    const st = r.optimized.solver.status, c = r.comparison;
    if (st === "INFEASIBLE") title = `No valid schedule exists for all ${r.jobs.length} orders`;
    else if (st === "ERROR" || st === "UNKNOWN") title = `Solver returned ${statusInfo(st).label.toLowerCase()}: no verified schedule`;
    else if (c.savings_inr === null) title = `Optimized plan found, but no valid baseline to compare against`;
    else if (c.savings_inr > 0) title = `${fmtInr(c.savings_inr)} cheaper (${fmtPct(c.savings_pct)}) for the same ${r.jobs.length} orders, every deadline met`;
    else title = st === "OPTIMAL" ? "No cheaper feasible plan" : "No savings found within the search target";
    if (st === "FEASIBLE") title += " (best found within search target)";
  }
  $("qTitle").textContent = title;
  $("qTitle").classList.toggle("has-savings", (k?.savings || 0) > 0);
  if (k?.savings > 0) {
    $("qTitle").innerHTML = '<span class="hero-amount">' + fmtInr(k.savings) + '</span>' +
      '<span class="hero-caption">Verified savings &middot; ' + r.comparison.savings_pct.toFixed(2) + '% cheaper</span>' +
      '<span class="vh"> for the same ' + r.jobs.length + ' orders, every deadline met</span>';
  }
  $("qSub").textContent = sub;
  const tiles = [];
  if (k) {
    const stI = statusInfo(k.status);
    const scale = Math.max(1, k.baselineCost || 0, k.optimizedCost || 0);
    const rail = (value) => value == null ? "" : '<span class="cost-rail" aria-hidden="true"><span style="width:' +
      (value / scale * 100) + '%"></span></span>';
    tiles.push(tile("Baseline cost", fmtInr(k.baselineCost),
      (r.baseline.valid ? "Earliest-feasible plan" : "No valid baseline") + rail(k.baselineCost), "baseline-cost"));
    tiles.push(tile("Optimized cost", fmtInr(k.optimizedCost),
      (k.valid ? (r.comparison.recommended === "baseline" ? "Verified incumbent · baseline recommended" : "Independently verified") : "Unavailable") + rail(k.optimizedCost), "optimized-cost"));
    tiles.push(tile("Orders on time", k.onTime, "hard deadlines", k.valid && r.optimized.metrics.on_time === r.jobs.length ? "" : "bad"));
    tiles.push(tile("Peak demand", k.peak == null ? "\u2014" : `${k.peak} kW`, k.basePeak == null ? "" : `baseline ${k.basePeak} kW` + (r.grid.power_cap_changes?.length ? " · dated cap" : r.grid.power_cap_kw ? ` \u00B7 cap ${r.grid.power_cap_kw} kW` : "")));

    tiles.push(tile("Solver status", `<span class="badge ${stI.tone}">${esc(stI.label)}</span>`, esc(stI.note)));
    const solver = r.optimized.solver;
    tiles.push(tile("Solve elapsed", k.runtime.toFixed(2) + " s", solver.search_runtime_s == null
      ? esc(solver.backend || "Presolve") + " &middot; " + solver.slot_min + "-min grid"
      : "Search " + solver.search_runtime_s.toFixed(2) + " s &middot; " + solver.time_limit_s + " s search target"));
  } else {
    for (let i = 0; i < 6; i++) tiles.push(tile("\u2026", "\u2014", "waiting for solver"));
  }
  $("kpis").innerHTML = tiles.join("");
  if (S.problem) {
    $("bufferSel").value = String(S.problem.deadline_buffer_min || 0);
    $("nightSel").value = S.problem.restrict_night ? "day" : "all";
  }
  $("optHint").textContent = S.dirty ? "Inputs changed: re-optimize to refresh." : S.busy || (r ? `Server elapsed ${r.total_runtime_s}s` : "");
  $("btnOptimize").textContent = S.busy ? "Working\u2026" : "Optimize schedule";
}
function tile(l, v, s, cls = "") { return `<div class="kpi ${cls} fade-in"><div class="l">${l}</div><div class="v">${v}</div><div class="s">${s || "&nbsp;"}</div></div>`; }

function paramDefault(p) { return S.params[p.key] ?? p.default; }
function renderScen() {
  const tabs = $("scenTabs");
  tabs.innerHTML = S.catalog.map((c) => `<button role="tab" data-scen="${c.id}" aria-selected="${c.id === S.scen}">${esc(c.title)}</button>`).join("");
  const c = S.catalog.find((x) => x.id === S.scen);
  if (!c) { $("scenParams").innerHTML = ""; return; }
  const fields = c.params.map((p) => {
    const v = paramDefault(p);
    const id = `sp_${p.key}`;
    let input;
    if (p.type === "machine") input = `<select id="${id}" data-p="${p.key}">${S.problem.machines.map((m) => `<option value="${esc(m.id)}" ${m.id === v ? "selected" : ""}>${esc(m.id)} ${esc(m.name)}</option>`).join("")}</select>`;
    else if (p.type === "job") input = `<select id="${id}" data-p="${p.key}">${S.problem.jobs.filter((j) => !j.fixed_machine).map((j) => `<option value="${esc(j.id)}" ${j.id === v ? "selected" : ""}>${esc(j.id)} ${esc(j.name)}</option>`).join("")}</select>`;
    else if (p.type === "text") input = `<input type="text" class="wide" id="${id}" data-p="${p.key}" value="${esc(v)}" maxlength="60">`;
    else if (/^(at_min|start_min|end_min|deadline)$/.test(p.key)) input = `<input type="text" id="${id}" data-p="${p.key}" data-time="1" value="${esc(fmtMin(v))}" inputmode="text" title="Format D1 14:30 or minutes">`;
    else input = `<input type="number" id="${id}" data-p="${p.key}" value="${esc(v)}" step="${p.type === "float" ? "0.1" : "30"}" min="0">`;
    return `<label class="field" for="${id}">${esc(p.label)}${input}</label>`;
  }).join("");
  $("scenParams").innerHTML = `<div class="desc">${esc(c.description)}</div>${fields}${S.scen === "normal" ? "" : '<button class="btn event-btn" id="btnRun">Simulate event</button>'}`;
}

function renderBanner() {
  const out = [];
  const r = S.result;
  if (S.error) {
    out.push(`<div class="note bad" role="alert"><b>Something went wrong.</b> ${esc(S.error.message)}${S.error.errors ? "<ul>" + S.error.errors.map((e) => `<li>${esc(e)}</li>`).join("") + "</ul>" : ""}<div class="acts"><button class="btn small" id="btnRetry">Retry</button></div></div>`);
  }
  if (S.editErr) out.push(`<div class="note warn" role="alert">${esc(S.editErr)}</div>`);
  if (S.dirty) out.push(`<div class="note warn"><b>Inputs edited.</b> The numbers above reflect the previous inputs. Press <b>Optimize schedule</b> to refresh.</div>`);
  if (r?.scenario && r.scenario.type !== "normal") {
    const s = r.scenario;
    const bits = [`<b>${esc(s.title)}.</b> ${esc(s.event_text)}`];
    if (s.frozen.length) bits.push(`Kept as-is: ${s.frozen.filter((f) => f.state === "completed").length} completed, ${s.frozen.filter((f) => f.state === "running").length} running.`);
    if (s.interrupted.length) bits.push(`Interrupted: ${s.interrupted.map((i) => `${esc(i.job_id)} (ran ${fmtDur(i.ran_min)}, sunk ${fmtInr(i.sunk_cost_inr)})`).join(", ")}; restarted from scratch.`);
    if (s.plan_plus_restart_loss_inr != null && s.cumulative_restart_loss_inr > 0) bits.push(
      "Schedule plus cumulative restart losses: " + fmtInr(s.plan_plus_restart_loss_inr) + ".");
    if (s.stability === "minimum_moves") bits.push("Fewest changes among equal-cost plans.");
    const aff = s.affected.length;
    if (r.recommended_schedule.length) bits.push(`${aff} order${aff === 1 ? "" : "s"} moved or added; ${r.jobs.length - aff} unaffected.`);
    if (r.stale_plan && !r.stale_plan.valid) bits.push(`The previous plan is no longer valid under these conditions (${esc(r.stale_plan.violations[0] || "constraint violated")}).`);
    else if (r.stale_plan) bits.push(`Previous plan would now cost ${fmtInr(r.stale_plan.cost_inr)}; the re-optimized plan costs ${fmtInr(r.comparison.optimized_cost_inr)}.`);
    out.push(`<div class="note ev fade-in">${bits.join(" ")}</div>`);
  }
  if (r) {
    for (const n of r.comparison.notes) out.push(`<div class="note warn">${esc(n)}</div>`);
    if (r.optimized.solver.status === "INFEASIBLE") {
      const d = r.diagnosis, pp = r.partial_plan?.valid ? r.partial_plan : null;
      let h = `<div class="note bad fade-in" role="alert"><b>Infeasible: this exact set of orders cannot be delivered.</b> ${esc(r.optimized.solver.message)}`;
      if (d?.findings?.length) h += `<ul>${d.findings.map((f) => `<li>${esc(f.message)} ${f.verified ? '<span class="badge mute">Verified</span>' : ""}</li>`).join("")}</ul>`;
      if (pp) h += `<p>Partial plan (solver status ${esc(pp.status)}): <b>${pp.delivered.length} of ${r.jobs.length}</b> orders delivered on time${pp.undeliverable.length ? `; unscheduled: <b>${pp.undeliverable.map(esc).join(", ")}</b>` : ""}. ${S.pendingProblem ? "This event was <b>not committed</b>: the previous feasible plan remains the working plan." : ""}</p>`;
      if (d?.suggestions?.length) {
        h += d.suggestions.map((s, i) => `<p><span class="badge ${s.validated ? "ok" : "warn"}">${s.validated ? "Validated by solver run" : "Suggestion only"}</span> ${esc(s.text)}. ${esc(s.validation_note)} <button class="btn small" data-fix="${i}">Apply this fix &amp; re-optimize</button></p>`).join("");
      }
      h += `</div>`;
      out.push(h);
    }
  }
  $("banner").innerHTML = out.join("");
}

function renderBusy() {
  $("fixtureSel").disabled = !!S.busy;
  for (const id of ["bufferSel", "nightSel", "btnResilience", "btnFlex", "csvGo", "guideNext"]) {
    if ($(id)) $(id).disabled = !!S.busy || (id !== "csvGo" && !S.problem) || (id === "btnFlex" && !!S.flex);
  }
  document.querySelectorAll(".lower input, #scenParams input, #scenParams select").forEach((e) => { e.disabled = !!S.busy; });
  const w = $("chartWrap");
  let b = w.querySelector(".chart-busy");
  if (S.busy) {
    if (!b) { b = document.createElement("div"); b.className = "chart-busy"; b.setAttribute("role", "status"); w.appendChild(b); }
    b.innerHTML = `<span class="spin"></span>${esc(S.busy)}`;
  } else if (b) b.remove();
  for (const id of ["btnOptimize", "btnReset", "btnGuide", "btnRun"]) {
    const e = $(id);
    if (e) e.disabled = !!S.busy || (id === "btnOptimize" && !S.problem);
  }
}

function renderTimeline() {
  const w = $("chartWrap"), r = S.result;
  if (!r) { w.innerHTML = `<div class="empty">${S.error ? "No plan available." : "Preparing the plan\u2026"}</div>`; renderBusy(); renderLegend(); return; }
  const horizon = r.grid.horizon_min;
  const rs = $("rangeSel");
  const days = Math.ceil(horizon / 1440);
  if (rs.dataset.days !== String(days)) {
    rs.dataset.days = String(days);
    rs.innerHTML = '<option value="all">Full horizon</option>' + Array.from({ length: days }, (_, i) =>
      '<option value="d' + (i + 1) + '">Day ' + (i + 1) + '</option>').join("");
  }
  const day = S.range === "all" ? 0 : Number(S.range.slice(1));
  if (day > days) S.range = "all";
  rs.value = S.range;
  const range = S.range === "all" ? [0, horizon] : [(day - 1) * 1440, Math.min(day * 1440, horizon)];
  const width = Math.max(w.clientWidth || 800, 800);
  const scroll = w.scrollLeft;
  const { sched, partial } = optSchedule();
  const base = r.baseline.schedule;
  const beforeSched = r.scenario ? beforeScheduleFromChanges() : base;
  const labels = {
    baseline: r.scenario ? `${beforeLabel()} re-costed under new conditions` : `Baseline: ${base.length} of ${r.jobs.length} orders placed earliest-feasible` + (r.baseline.valid ? "" : " (incomplete)"),
    optimized: r.comparison.recommended === "baseline" ? "Recommended earliest-feasible plan" :
      partial ? `Partial plan: ${sched.length} of ${r.jobs.length} orders` : r.optimized.solver.status === "FEASIBLE" ? "Optimized (best found, not proven optimal)" : r.optimized.solver.status === "OPTIMAL" ? "Optimized (proven optimal)" : "Optimized: no schedule",
  };
  w.innerHTML = timelineSvg({
    width, range, machines: r.machines, segments: r.grid.tariff_segments, baseline: beforeSched, optimized: sched,
    changes: changeMap(), selected: S.selected, capKw: r.grid.power_cap_kw,
    capChanges: r.grid.power_cap_changes, restrictNight: r.grid.restrict_night, labels,
  });
  w.scrollLeft = scroll;
  renderBusy(); renderLegend();
}
function beforeScheduleFromChanges() { return changeList().filter((c) => c.old).map((c) => c.old); }

function renderLegend() {
  $("legend").innerHTML = `
    <span><i style="background:var(--low)"></i>Low tariff</span><span><i style="background:var(--mid)"></i>Mid</span>
    <span><i style="background:var(--high);background-image:repeating-linear-gradient(45deg,rgba(154,106,0,.6) 0 1px,transparent 1px 5px)"></i>High tariff (hatched)</span>
    <span><i style="background:var(--blue)"></i>Moved order (&rarr;)</span><span><i style="background:#cfd9ee"></i>Unchanged order</span>
    <span><i style="background:#e8eefc;border:1px dashed var(--blue)"></i>Original slot</span><span><i style="background:#d9d4c6"></i>Downtime (striped)</span>`;
}

function renderSide() {
  document.querySelectorAll("#sideTabs button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === S.sideTab)));
  const el = $("sideBody");
  if (!S.result) { el.innerHTML = `<div class="empty">Waiting for results.</div>`; return; }
  el.innerHTML = S.sideTab === "job" ? jobPanel() : S.sideTab === "changes" ? changesPanel() : validPanel();
}

function jobPanel() {
  const r = S.result, ch = changeMap().get(S.selected);
  if (!ch) return `<div class="empty">Select an order on the timeline, or from the Changes tab, to see its machine, start time, tariff exposure, cost and deadline slack before and after.</div>`;
  const o = ch.old, n = ch.new, bl = beforeLabel();
  const row = (label, a, b) => `<tr><td>${label}</td><td>${a}</td><td>${b}</td></tr>`;
  const f = (e, k) => (e ? k(e) : "\u2014");
  const d = ch.delta_cost_inr;
  let h = `<h3>${esc(ch.job_id)} &middot; ${esc(ch.name)}</h3><div>${ch.moved ? `<span class="badge info">Moved (${esc(ch.kind)})</span>` : ch.kind === "new" ? `<span class="badge info">New order</span>` : ch.kind === "unscheduled" ? `<span class="badge bad">Unscheduled</span>` : `<span class="badge mute">Unchanged</span>`}
    ${(n || o)?.urgent ? '<span class="badge warn">Urgent</span>' : ""} ${(n || o)?.fixed ? '<span class="badge mute">Fixed / started</span>' : ""}</div>
    <div class="summary ${d != null && d < 0 ? "save" : ""}">${esc(ch.summary)}${ch.event_reason ? `<br><b>Event impact:</b> ${esc(ch.event_reason)}` : ""}</div>
    <div class="tbl-wrap"><table class="cmp"><thead><tr><th></th><th>${bl}</th><th>Optimized</th></tr></thead><tbody>
    ${row("Machine", f(o, (e) => esc(e.machine_name || e.machine_id)), f(n, (e) => esc(e.machine_name || e.machine_id)))}
    ${row("Start", f(o, (e) => fmtMin(e.start)), f(n, (e) => fmtMin(e.start)))}
    ${row("End", f(o, (e) => fmtMin(e.end)), f(n, (e) => fmtMin(e.end)))}
    ${row("Avg tariff", f(o, (e) => fmtInr(e.avg_rate) + "/kWh"), f(n, (e) => fmtInr(e.avg_rate) + "/kWh"))}
    ${row("Energy", f(o, (e) => e.energy_kwh + " kWh"), f(n, (e) => e.energy_kwh + " kWh"))}
    ${row("Electricity cost", f(o, (e) => fmtInr(e.cost_inr)), f(n, (e) => `<b>${fmtInr(e.cost_inr)}</b>`))}
    ${row("Deadline", f(o || n, (e) => fmtMin(e.deadline)), f(n || o, (e) => fmtMin(e.deadline)))}
    ${row("Slack to deadline", f(o, (e) => fmtDur(e.slack_min)), f(n, (e) => fmtDur(e.slack_min)))}
    </tbody></table></div>`;
  if (d != null) h += `<p>Cost change for this order: <span class="${d < 0 ? "save-t" : "cost-t"}">${d < 0 ? "-" : d > 0 ? "+" : ""}${fmtInr(Math.abs(d))}</span></p>`;
  if (ch.tariff_breakdown?.length) {
    const mx = Math.max(...ch.tariff_breakdown.flatMap((t) => [t.minutes_old, t.minutes_new]), 1);
    h += `<h3>Tariff exposure (minutes at each rate)</h3><div class="minibars">` + ch.tariff_breakdown.map((t) =>
      `<span>${fmtInr(t.rate_inr_kwh)}</span><span><span class="bar-o" style="width:${(t.minutes_old / mx) * 100}%" title="${bl}: ${t.minutes_old} min"></span><span class="bar-n" style="width:${(t.minutes_new / mx) * 100}%;margin-top:2px" title="Optimized: ${t.minutes_new} min"></span><small class="muted">${bl} ${t.minutes_old} min &middot; optimized ${t.minutes_new} min</small></span>`).join("") + `</div>`;
  }
  if (ch.moved) h += `<h3>Where it moved on the tariff</h3>${moveExplainerSvg(330, r.grid.tariff_segments, r.grid.horizon_min, ch)}`;
  if (ch.facts?.length) h += `<h3>Evidence</h3><ul class="facts">${ch.facts.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;
  if (ch.isolated_best) h += `<p class="muted">Cheapest conceivable placement for this order alone: ${fmtInr(ch.isolated_best.cost_inr)} on ${esc(ch.isolated_best.machine_id)} at ${fmtMin(ch.isolated_best.start)} (ignores other orders).</p>`;
  return h;
}

function changesPanel() {
  const list = changeList();
  if (!list.length) return `<div class="empty">No comparison available (no valid optimized schedule).</div>`;
  const moved = list.filter((c) => c.moved || c.kind === "new" || c.kind === "unscheduled");
  const net = list.reduce((a, c) => a + (c.delta_cost_inr || 0), 0);
  const rows = (S.showAll ? list : moved).slice().sort((a, b) => Math.abs(b.delta_cost_inr || 0) - Math.abs(a.delta_cost_inr || 0));
  return `<p><b>${moved.length}</b> of ${list.length} orders changed. Sum of per-order cost changes: <span class="${net < 0 ? "save-t" : "cost-t"}">${net < 0 ? "-" : "+"}${fmtInr(Math.abs(net))}</span>${S.result.scenario ? "" : ""}</p>
    <label class="muted"><input type="checkbox" id="chkAll" ${S.showAll ? "checked" : ""}> show unchanged orders</label>
    <ul class="chlist">${rows.map((c) => `<li tabindex="0" data-job="${esc(c.job_id)}"><div class="t"><span>${esc(c.job_id)} ${esc(c.name)}</span><span class="${(c.delta_cost_inr || 0) < 0 ? "save-t" : "cost-t"}">${c.delta_cost_inr == null ? "" : (c.delta_cost_inr < 0 ? "-" : "+") + fmtInr(Math.abs(c.delta_cost_inr))}</span></div>
      <div class="d">${c.old && c.new ? `${esc(c.old.machine_id)} ${fmtMin(c.old.start)} &rarr; ${esc(c.new.machine_id)} ${fmtMin(c.new.start)}` : esc(c.summary)}${c.event_reason && c.moved ? `<br>${esc(c.event_reason)}` : ""}</div></li>`).join("") || `<li class="muted">Nothing moved.</li>`}</ul>`;
}

function checksHtml(title, v, extra = "") {
  if (!v) return `<h3>${title}</h3><p class="muted">No schedule to validate.${extra}</p>`;
  return `<h3>${title} <span class="badge ${v.valid ? "ok" : "bad"}">${v.valid ? "All checks passed" : "Violations found"}</span></h3><ul class="chk">${v.checks.map((c) =>
    `<li class="${c.passed ? "pass" : "fail"}"><span class="ic" aria-hidden="true">${c.passed ? "\u2713" : "\u2717"}</span><span>${esc(c.label)} <span class="vh">${c.passed ? "passed" : "failed"}</span>${c.violations.map((x) => `<div class="viol">${esc(x)}</div>`).join("")}</span></li>`).join("")}</ul>`;
}
function validPanel() {
  const r = S.result;
  let h = `<p class="muted">Every schedule is re-checked minute by minute by a validator that shares no code with the solver, then costs are recomputed independently.</p>`;
  h += checksHtml("Optimized schedule", r.optimized.validation);
  if (!r.optimized.validation && r.partial_plan) h += checksHtml("Best achievable (partial) plan", r.partial_plan.validation);
  h += checksHtml("Baseline schedule", r.baseline.validation);
  if (r.baseline.unscheduled.length) h += `<p class="err">Baseline could not place: ${r.baseline.unscheduled.map((u) => esc(u.job_id)).join(", ")}</p>`;
  return h;
}

/* ---------- lower panel: editable inputs */
function renderLower() {
  document.querySelectorAll("#lowTabs button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === S.lowTab)));
  const el = $("lowBody");
  if (!S.problem) { el.innerHTML = ""; return; }
  if (S.lowTab === "orders") el.innerHTML = ordersEditor();
  else if (S.lowTab === "tariff") el.innerHTML = tariffEditor();
  else el.innerHTML = flexPanel();
}
const dtText = (m) => m.downtimes.map((d) => `${fmtMin(d.start)}-${fmtMin(d.end)}`).join("; ");
function ordersEditor() {
  const p = S.problem;
  return `<div class="actions"><button class="btn small" id="btnAddJob">+ Add order</button><button class="btn small" id="btnImport">Import CSV&hellip;</button>
    <label class="field" style="flex-direction:row;align-items:center;gap:6px">Facility power cap (kW)<input type="number" class="n" data-kind="cap" value="${p.power_cap_kw ?? ""}" placeholder="none" min="1" step="0.5"></label>
    <span class="muted">Times: <code>D1 14:30</code> or minutes. Edits apply on the next optimization.</span></div>
    <details class="machine-editor"><summary>Machine settings and downtime</summary><div class="tbl-wrap"><table><caption class="vh">Machines</caption><thead><tr><th>Machine</th><th>Name</th><th class="num">kW</th><th>Downtime windows (start-end; ...)</th></tr></thead><tbody>
    ${p.machines.map((m, i) => `<tr><td>${esc(m.id)}</td><td><input type="text" class="nm" data-kind="m" data-i="${i}" data-f="name" value="${esc(m.name)}" aria-label="Machine name"></td>
      <td class="num"><input type="number" class="n" data-kind="m" data-i="${i}" data-f="power_kw" value="${m.power_kw}" min="0.01" step="0.01" aria-label="Power kW"></td>
      <td><input type="text" style="width:100%;min-width:220px" data-kind="m" data-i="${i}" data-f="downtimes" value="${esc(dtText(m))}" placeholder="D1 13:00-D1 15:00" aria-label="Downtime windows"></td></tr>`).join("")}</tbody></table></div></details>
    <div class="tbl-wrap"><table class="order-editor"><caption class="vh">Orders</caption><thead><tr><th>ID</th><th>Order</th><th class="num">Duration (min)</th><th>Eligible machines</th><th>Earliest start</th><th>Deadline</th><th></th></tr></thead><tbody>
    ${p.jobs.map((j, i) => `<tr><td>${esc(j.id)}${j.fixed_machine ? ` <span class="badge mute" title="${esc(j.fixed_reason)}">fixed</span>` : ""}</td>
      <td data-label="Order"><input type="text" class="nm" data-kind="j" data-i="${i}" data-f="name" value="${esc(j.name)}" aria-label="Order name"></td>
      <td data-label="Duration (min)" class="num"><input type="number" class="n" data-kind="j" data-i="${i}" data-f="duration_min" value="${j.duration_min}" min="1" step="15" aria-label="Duration minutes"></td>
      <td data-label="Eligible machines"><input type="text" class="el" data-kind="j" data-i="${i}" data-f="eligible_machines" value="${esc(j.eligible_machines.join(","))}" aria-label="Eligible machines"></td>
      <td data-label="Earliest start"><input type="text" class="t" data-kind="j" data-i="${i}" data-f="earliest_start" value="${esc(fmtMin(j.earliest_start))}" aria-label="Earliest start"></td>
      <td data-label="Deadline"><input type="text" class="t" data-kind="j" data-i="${i}" data-f="deadline" value="${esc(fmtMin(j.deadline))}" aria-label="Deadline"></td>
      <td><button class="btn small danger" data-delj="${i}" aria-label="Delete order ${esc(j.id)}">Delete</button></td></tr>`).join("")}</tbody></table></div>`;
}
function tariffEditor() {
  const p = S.problem;
  return `<div class="actions"><button class="btn small" id="btnAddPeriod">+ Add period</button>
    <span class="muted">Daily cycle repeated every day. Periods must tile 00:00&ndash;24:00. Rates in &#8377;/kWh with at most 2 decimals. <b>Simulated illustrative tariff.</b></span></div>
    <div class="tbl-wrap"><table><thead><tr><th>From</th><th>To</th><th class="num">&#8377;/kWh</th><th>Label</th><th></th></tr></thead><tbody>
    ${p.tariff.periods.map((t, i) => `<tr><td><input class="t" type="text" data-kind="t" data-i="${i}" data-f="start_min" value="${fmtClock(t.start_min)}" aria-label="Period start"></td>
      <td><input class="t" type="text" data-kind="t" data-i="${i}" data-f="end_min" value="${t.end_min === 1440 ? "24:00" : fmtClock(t.end_min)}" aria-label="Period end"></td>
      <td class="num"><input class="n" type="text" inputmode="decimal" data-kind="t" data-i="${i}" data-f="rate_inr_kwh" value="${t.rate_inr_kwh.toFixed(2)}" aria-label="Rate"></td>
      <td><input class="nm" type="text" data-kind="t" data-i="${i}" data-f="label" value="${esc(t.label)}" aria-label="Label"></td>
      <td><button class="btn small danger" data-delp="${i}" aria-label="Delete period">Delete</button></td></tr>`).join("")}</tbody></table></div>
    ${p.tariff.overrides.length ? `<h3>Active price overrides (from scenarios)</h3><ul class="facts">${p.tariff.overrides.map((o, i) => `<li>${fmtMin(o.start_min)}&ndash;${fmtMin(o.end_min)}: ${fmtInr(o.rate_inr_kwh)}/kWh ${esc(o.label)}</li>`).join("")}</ul><button class="btn small" id="btnClearOv">Remove all overrides</button>` : ""}`;
}
function flexPanel() {
  const f = S.flex;
  const action = '<div class="actions"><button class="btn primary" id="btnFlex">Run policy comparison</button>' +
    '<span class="muted">Five bounded solves. Cost differences use the current policy as the reference.</span></div>';
  const rows = f?.rows?.map((r) => {
    const m = r.metrics, d = r.delta_cost_inr;
    const status = statusInfo(r.status);
    return '<tr' + (r.reference ? ' class="reference"' : '') + '><th scope="row">' + r.buffer_min + ' min' +
      (r.reference ? ' <span class="badge info">Current</span>' : '') + '</th><td>' + (r.restrict_night ? "06:00 to 22:00" : "Any hour") + '</td>' +
      '<td><span class="badge ' + status.tone + '">' + esc(status.label) + '</span>' +
      (r.message ? '<small>' + esc(r.message) + '</small>' : '') + '</td><td>' +
      (m ? m.on_time + "/" + m.jobs_total : "—") + '</td><td>' + (m ? fmtDur(m.min_slack_min) : "—") +
      '</td><td>' + (m?.zero_slack_orders ?? "—") + '</td><td class="num">' + fmtInr(m?.total_cost_inr) +
      '</td><td class="num">' + (d == null ? "—" : (d > 0 ? "+" : d < 0 ? "—" : "") + fmtInr(Math.abs(d))) + '</td></tr>';
  }).join("");
  return action + (rows ? '<div class="tbl-wrap"><table class="resilience-table"><thead><tr><th>Buffer</th><th>Run window</th><th>Solver outcome</th><th>On time</th><th>Minimum slack</th><th>Zero slack</th><th class="num">Cost</th><th class="num">Cost difference</th></tr></thead><tbody>' +
    rows + '</tbody></table></div><p class="muted">Best-found rows use verified schedules at the search limit. Their cost differences can change if a cheaper plan is found.</p>' :
    '<p class="empty">Compare deadline protection and daytime-only operation using your current orders and tariff.</p>');
}

/* ---------- guided demo */
const GUIDE_STEPS = 5;
function renderGuide() {
  const g = $("guide");
  if (!S.guide) { g.hidden = true; return; }
  g.hidden = false;
  g.innerHTML = `<span class="gs">Guided demo ${S.guide.step}/${GUIDE_STEPS}</span><span class="gt" id="guideText">${S.guide.text}</span>
    ${S.guide.step < GUIDE_STEPS ? `<button class="btn" id="guideNext" ${S.busy ? "disabled" : ""}>Next &#9656;</button>` : ""}<button class="btn" id="guideStop">${S.guide.step < GUIDE_STEPS ? "Stop" : "Close"}</button>`;
}
async function guideStep(step) {
  try { await guideStepInner(step); } catch (e) {
    S.busy = null; S.error = e; S.guide = { step, text: "This step failed: " + esc(e.message) };
    renderAll();
  }
}
async function guideStepInner(step) {
  S.guide = { step, text: "Working\u2026" };
  renderGuide();
  if (step === 1) {
    if (S.fixtureId !== "demo" || S.dirty || S.result?.scenario || !S.result?.comparison.optimized_valid)
      await busy("Loading guided demo…", () => loadFixture("demo", true));
    const c = S.result.comparison;
    S.sideTab = "changes";
    S.guide.text = `The factory starts with an ordinary earliest-feasible plan costing <b>${fmtInr(c.baseline_cost_inr)}</b>. GridShift re-plans the same ${S.result.jobs.length} orders for <b>${fmtInr(c.optimized_cost_inr)}</b>: verified savings <b>${fmtInr(c.savings_inr)} (${fmtPct(c.savings_pct)})</b>, ${S.result.optimized.metrics.on_time}/${S.result.jobs.length} on time, status ${statusInfo(S.result.optimized.solver.status).label}.`;
  } else if (step === 2) {
    S.scen = "breakdown"; S.params = {};
    await runScenario();
    const s = S.result.scenario;
    S.sideTab = "changes";
    S.guide.text = S.result.scenario ? `${esc(s.event_text)} Completed work stays fixed; ${s.interrupted.length ? esc(s.interrupted[0].job_id) + " restarts (sunk " + fmtInr(s.sunk_cost_inr) + ")" : "no job was running"}. ${s.affected.length} orders were re-planned.` : "Scenario failed.";
  } else if (step === 3) {
    const m = S.result.optimized.metrics;
    S.sideTab = "valid";
    S.guide.text = m ? `Verify: <b>${m.on_time}/${S.result.jobs.length}</b> orders still deliver on time, peak demand ${m.peak_kw} kW, and the validation panel shows every constraint re-checked independently. New cost ${fmtInr(m.total_cost_inr)}.` : "No valid plan.";
  } else if (step === 4) {
    S.scen = "impossible"; S.params = {};
    await runScenario();
    S.sideTab = "changes";
    const d = S.result.diagnosis;
    S.guide.text = d?.findings?.length ? `A customer demands the impossible. GridShift refuses to fake it: ${esc(d.findings[0].message)} ${d.suggestions?.[0] ? "Fix " + (d.suggestions[0].validated ? "validated by a solver run: " : "(suggestion only): ") + esc(d.suggestions[0].text) + "." : ""}` : "Unexpectedly feasible: see results.";
  } else {
    S.guide.text = `That is the full loop: optimize, disrupt, verify, and an honest "no". Use <b>Reset to demo data</b> to start over, or edit any order, machine or tariff below.`;
  }
  S.guide.step = step;
  renderAll();
}

/* ---------- report */
function buildReport() {
  const r = S.result; if (!r) return;
  const k = kpis(r), c = r.comparison;
  const bl = r.scenario ? beforeScheduleFromChanges() : r.baseline.schedule;
  const bm = new Map(bl.map((e) => [e.job_id, e]));
  const rows = (S.result.recommended_schedule.length ? S.result.recommended_schedule : optSchedule().sched).map((e) => {
    const b = bm.get(e.job_id);
    return `<tr><td>${esc(e.job_id)}</td><td>${esc(e.name)}</td><td>${b ? esc(b.machine_id) + " " + fmtMin(b.start) : "\u2014"}</td><td>${esc(e.machine_id)} ${fmtMin(e.start)}</td><td>${b ? fmtInr(b.cost_inr) : "\u2014"}</td><td>${fmtInr(e.cost_inr)}</td><td>${fmtDur(e.slack_min)}</td></tr>`;
  }).join("");
  const si = statusInfo(k.status);
  $("report").innerHTML = `<h1>GridShift executive report</h1><p>${esc(r.problem_name)} &middot; IND03 &middot; HACKDAY 2.0 &middot; Team NeuralNova &middot; ${r.simulated ? "<b>SIMULATED DATA</b>" : "User-supplied data"}</p>
    ${r.scenario && r.scenario.type !== "normal" ? `<p><b>Scenario:</b> ${esc(r.scenario.title)}: ${esc(r.scenario.event_text)}</p>` : ""}
    <div class="kv"><div>Baseline cost<br><b>${fmtInr(k.baselineCost)}</b></div><div>Optimized cost<br><b>${fmtInr(k.optimizedCost)}</b></div><div>Verified savings<br><b>${k.savings == null ? "n/a" : fmtInr(k.savings) + " (" + fmtPct(k.savingsPct) + ")"}</b></div>
    <div>Orders on time<br><b>${k.onTime}</b></div><div>Peak demand<br><b>${k.peak ?? "\u2014"} kW</b></div><div>Solver<br><b>${si.label} (${si.note}), ${k.runtime.toFixed(2)} s</b></div></div>
    <p>Schedule validity (independent validator): baseline ${r.baseline.validation.valid ? "valid" : "invalid"}, optimized ${r.optimized.validation ? (r.optimized.validation.valid ? "valid" : "invalid") : "none"}.</p>
    ${c.notes.map((n) => `<p><i>${esc(n)}</i></p>`).join("")}
    <p>Deadline buffer: ${r.grid.deadline_buffer_min || 0} min. Run window: ${r.grid.restrict_night ? "06:00 to 22:00" : "any hour"}.
    ${r.scenario?.sunk_cost_inr > 0 ? 'Restart loss: ' + fmtInr(r.scenario.sunk_cost_inr) + '. Schedule plus loss: ' + fmtInr(r.scenario.plan_plus_restart_loss_inr) + '.' : ""}</p>
    <h2>Order-level changes</h2><table><thead><tr><th>ID</th><th>Order</th><th>${beforeLabel()}</th><th>Displayed plan</th><th>Cost before</th><th>Cost after</th><th>Slack</th></tr></thead><tbody>${rows}</tbody></table>
    <p>Method: energy kWh = kW &times; hours; cost summed over every minute at the tariff rate in force; hard deadlines, machine eligibility, downtime, non-overlap and power cap enforced and re-verified. Generated ${new Date().toLocaleString()}.</p>`;
}

/* ------------------------------------------------------------- editing */
function applyEdit(t) {
  const { kind, i, f } = t.dataset;
  const p = S.problem; let ok = true, msg = "";
  const val = t.value.trim();
  if (kind === "cap") { if (val === "") p.power_cap_kw = null; else { const v = parseDec2(val); if (v === null || v <= 0) { ok = false; msg = "Power cap must be a positive number with at most 2 decimals."; } else p.power_cap_kw = v; } }
  else if (kind === "m") {
    const m = p.machines[+i];
    if (f === "name") m.name = val || m.name;
    else if (f === "power_kw") { const v = parseDec2(val); if (v === null || v <= 0) { ok = false; msg = "Machine power must be positive with at most 2 decimals."; } else m.power_kw = v; }
    else if (f === "downtimes") {
      const out = [];
      for (const part of val.split(";").map((s) => s.trim()).filter(Boolean)) {
        const bits = part.split(/\s*-\s*(?=[dD]?\d)/);
        const a = bits.length === 2 ? parseMin(bits[0]) : null, b = bits.length === 2 ? parseMin(bits[1]) : null;
        if (a === null || b === null || b <= a) { ok = false; msg = `Downtime "${part}" must look like "D1 13:00-D1 15:00" with end after start.`; break; }
        out.push({ start: a, end: b, reason: "Edited downtime" });
      }
      if (ok) m.downtimes = out;
    }
  } else if (kind === "j") {
    const j = p.jobs[+i];
    if (f === "name") j.name = val || j.name;
    else if (f === "duration_min") { const v = Number(val); if (!Number.isInteger(v) || v <= 0) { ok = false; msg = "Duration must be a positive whole number of minutes."; } else j.duration_min = v; }
    else if (f === "eligible_machines") { const ids = val.split(/[,;\s]+/).filter(Boolean); const bad = ids.filter((x) => !p.machines.some((m) => m.id === x)); if (!ids.length || bad.length) { ok = false; msg = `Unknown or empty machine list${bad.length ? ": " + bad.join(", ") : ""}.`; } else j.eligible_machines = ids; }
    else { const v = parseMin(val); if (v === null || v < 0 || v > p.horizon_min) { ok = false; msg = `Time must look like "D1 14:30" within the ${p.horizon_min}-minute horizon.`; } else j[f] = v; }
  } else if (kind === "t") {
    const row = p.tariff.periods[+i];
    if (f === "label") row.label = val;
    else if (f === "rate_inr_kwh") { const v = parseDec2(val); if (v === null) { ok = false; msg = "Rate must be a number with at most 2 decimals."; } else row.rate_inr_kwh = v; }
    else { const v = val === "24:00" ? 1440 : parseMin(val); if (v === null || v < 0 || v > 1440) { ok = false; msg = "Use HH:MM between 00:00 and 24:00."; } else row[f] = v; }
  }
  t.classList.toggle("invalid", !ok);
  S.editErr = ok ? "" : msg;
  if (ok) { S.dirty = true; S.flex = null; S.pendingProblem = null; }
  renderBanner(); $("optHint").textContent = S.dirty ? "Inputs changed: re-optimize to refresh." : "";
}

/* ------------------------------------------------------------- events */
document.addEventListener("click", async (ev) => {
  const t = ev.target.closest("button, .bar, .chlist li, [data-scen]");
  if (!t || S.busy) return;
  if (t.matches(".bar, .chlist li")) { S.selected = t.dataset.job; S.sideTab = "job"; renderTimeline(); renderSide();
    if (ev.isTrusted && ev.detail > 0 && window.matchMedia("(max-width: 1080px)").matches)
      $("orderInspector").scrollIntoView({ block: "start" });
    if (ev.detail === 0) {
      const bars = [...$("chartWrap").querySelectorAll?.(".bar") || []];
      (bars.find((b) => b.dataset.job === S.selected && b.dataset.plan === t.dataset.plan) ||
       bars.find((b) => b.dataset.job === S.selected))?.focus({ preventScroll: true });
    }
    return;
  }
  if (t.dataset.scen) { S.scen = t.dataset.scen; S.params = {}; renderScen(); return; }
  if (t.dataset.fix !== undefined) return applyFix(S.result.diagnosis.suggestions[+t.dataset.fix]);
  if (t.dataset.delj !== undefined) { S.problem.jobs.splice(+t.dataset.delj, 1); if (!S.problem.jobs.length) S.problem.jobs.push({ id: "J01", name: "New order", duration_min: 60, eligible_machines: [S.problem.machines[0].id], earliest_start: 0, deadline: S.problem.horizon_min }); S.dirty = true; S.flex = null; S.pendingProblem = null; renderLower(); renderBanner(); return; }
  if (t.dataset.delp !== undefined) { if (S.problem.tariff.periods.length > 1) { const ps = S.problem.tariff.periods, i = +t.dataset.delp; if (i) ps[i - 1].end_min = ps[i].end_min; else ps[1].start_min = ps[0].start_min; ps.splice(i, 1); S.dirty = true; S.flex = null; S.pendingProblem = null; renderLower(); renderBanner(); } return; }
  if (t.closest("#sideTabs")) { S.sideTab = t.dataset.tab; return renderSide(); }
  if (t.closest("#lowTabs")) { S.lowTab = t.dataset.tab; return renderLower(); }
  switch (t.id) {
    case "btnOptimize": return optimize();
    case "btnRun": return runScenario();
    case "btnRetry": S.error = null; return S.problem ? optimize() : init();
    case "btnReset": S.guide = null; return busy("Resetting\u2026", () => loadFixture(S.fixtureId in Object.fromEntries(S.fixtures.map((f) => [f.id, 1])) ? S.fixtureId : "demo", true));
    case "btnGuide": return guideStep(1);
    case "guideNext": return guideStep(S.guide.step + 1);
    case "guideStop": S.guide = null; return renderGuide();
    case "btnAddJob": { let n = S.problem.jobs.length + 1; const ids = new Set(S.problem.jobs.map((j) => j.id)); while (ids.has("J" + String(n).padStart(2, "0"))) n++; S.problem.jobs.push({ id: "J" + String(n).padStart(2, "0"), name: "New order", duration_min: 60, eligible_machines: S.problem.machines.map((m) => m.id), earliest_start: 0, deadline: S.problem.horizon_min, fixed_machine: null, fixed_start: null, fixed_reason: "", urgent: false }); S.dirty = true; S.flex = null; S.pendingProblem = null; renderLower(); renderBanner(); return; }
    case "btnAddPeriod": { const ps = S.problem.tariff.periods; const last = ps[ps.length - 1]; const split = last.start_min + Math.floor((last.end_min - last.start_min) / 2); if (split <= last.start_min) return flashNote("The last period is too short to split."); ps.push({ start_min: split, end_min: last.end_min, rate_inr_kwh: last.rate_inr_kwh, label: "New period" }); last.end_min = split; S.dirty = true; S.flex = null; S.pendingProblem = null; renderLower(); renderBanner(); return; }
    case "btnClearOv": S.problem.tariff.overrides = []; S.dirty = true; S.flex = null; S.pendingProblem = null; renderLower(); renderBanner(); return;
    case "btnImport": $("csvErrors").textContent = ""; return $("csvDialog").showModal();
    case "csvCancel": return $("csvDialog").close();
    case "csvGo": return busy("Importing and optimizing CSV…", importCsv);
    case "btnResilience":
      S.lowTab = "flex";
      renderLower();
      $("lowBody").scrollIntoView?.({ block: "start" });
      return;
    case "btnFlex": return busy("Comparing operating policies…", async () => {
      if (!S.flex) S.flex = await api.resilience(S.problem, S.dirty ? [] : S.lastGood || []);
    });
    case "exSchedule": {
      $("exportMenu").open = false;
      if (!S.result?.recommended_schedule.length) return flashNote("No validated schedule to export.");
      try {
        const r = await api.scheduleCsv(S.result.recommended_schedule);
        download("gridshift_schedule.csv", r.csv, "text/csv");
      } catch (e) { flashNote(e.message); }
      return;
    }
    case "exResults": $("exportMenu").open = false; if (S.result) download("gridshift_results.json", JSON.stringify(S.result, null, 2), "application/json"); return;
    case "exInputs": {
      $("exportMenu").open = false;
      if (!S.problem) return;
      try {
        const inputs = await api.csvExport(S.problem);
        for (const [key, value] of Object.entries(inputs)) download(key.replace("_csv", "") + ".csv", value, "text/csv");
      } catch (e) { flashNote(e.message); }
      return;
    }
    case "exReport": $("exportMenu").open = false; if (!S.result) return; buildReport(); return setTimeout(() => window.print(), 50);
  }
});
function flashNote(t) { S.editErr = t; renderBanner(); }

document.addEventListener("change", (ev) => {
  const t = ev.target;
  if (S.busy) return;
  if (t.id === "bufferSel" || t.id === "nightSel") {
    if (t.id === "bufferSel") S.problem.deadline_buffer_min = Number(t.value);
    else S.problem.restrict_night = t.value === "day";
    S.dirty = true; S.flex = null; S.pendingProblem = null;
    renderDecision(); renderBanner(); renderLower();
    return;
  }
  if (t.id === "fixtureSel") { if (t.value === "__csv") { $("csvDialog").showModal(); return renderHeader(); } S.guide = null; return busy("Loading dataset\u2026", () => loadFixture(t.value, true)); }
  if (t.id === "rangeSel") { S.range = t.value; return renderTimeline(); }
  if (t.id === "chkAll") { S.showAll = t.checked; return renderSide(); }
  if (t.dataset.p) {
    const c = S.catalog.find((x) => x.id === S.scen), p = c.params.find((x) => x.key === t.dataset.p);
    let v;
    if (t.dataset.time) { v = parseMin(t.value); t.classList.toggle("invalid", v === null); if (v === null) return; }
    else if (p.type === "float") v = parseFloat(t.value);
    else if (p.type === "int") v = /^\d+$/.test(t.value) ? Number(t.value) : NaN;
    else v = t.value;
    if (typeof v === "number" && !Number.isFinite(v)) { t.classList.add("invalid"); return; }
    t.classList.remove("invalid"); S.params[p.key] = v; return;
  }
  if (t.dataset.kind) applyEdit(t);
});

async function importCsv() {
  const rd = (id) => $(id).files[0] ? $(id).files[0].text() : Promise.resolve("");
  try {
    const [machines_csv, jobs_csv, tariff_csv, downtimes_csv] = await Promise.all([rd("fMachines"), rd("fJobs"), rd("fTariff"), rd("fDown")]);
    const cap = $("fCap").value;
    const p = await api.csvImport({ machines_csv, jobs_csv, tariff_csv, downtimes_csv, horizon_min: parseInt($("fHorizon").value, 10) || 2880, power_cap_kw: cap ? parseFloat(cap) : null, name: "Imported CSV data" });
    $("csvDialog").close();
    S.fixtureId = "__csv"; S.problem = p; S.lastGood = null; S.selected = null; S.flex = null; S.scen = "normal";
    S.params = {}; S.result = null; S.dirty = false; S.pendingProblem = null; S.editErr = "";
    S.catalog = await api.catalog(p);
    await optimize(true);
  } catch (e) {
    if (!$("csvDialog").open) throw e;
    $("csvErrors").innerHTML = (e.errors || [e.message]).map((m) => `<div>${esc(m)}</div>`).join("");
  }
}

document.addEventListener("keydown", (ev) => {
  if ((ev.key === "Enter" || ev.key === " ") && ev.target.matches?.(".bar, .chlist li")) { ev.preventDefault(); ev.target.dispatchEvent(new MouseEvent("click", { bubbles: true, detail: 0 })); }
  const tab = ev.target.closest?.('[role="tab"]');
  if (tab && ["ArrowLeft", "ArrowRight", "Home", "End"].includes(ev.key)) {
    const tabs = [...tab.parentElement.querySelectorAll('[role="tab"]')];
    const i = tabs.indexOf(tab);
    const next = ev.key === "Home" ? tabs[0] : ev.key === "End" ? tabs.at(-1) :
      tabs[(i + (ev.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length];
    ev.preventDefault();
    next?.click();
    if (tab.parentElement?.id === "scenTabs" || tab.dataset.scen) {
      [...$("scenTabs").querySelectorAll("button")].find((b) => b.dataset.scen === next?.dataset.scen)?.focus();
    } else next?.focus();
  }
  if (ev.key === "Escape") $("exportMenu").open = false;
});
let rz; window.addEventListener("resize", () => { clearTimeout(rz); rz = setTimeout(renderTimeline, 150); });

/* ------------------------------------------------------------- start */
async function init() {
  S.error = null; S.busy = "Loading demo data…"; renderBusy();
  try {
    S.fixtures = await api.fixtures();
    renderHeader();
    await loadFixture("demo", true);
    const c = changeList().filter((x) => x.moved).sort((a, b) => (a.delta_cost_inr || 0) - (b.delta_cost_inr || 0))[0];
    if (c) S.selected = c.job_id;
  } catch (e) { S.error = e; }
  S.busy = null; renderAll();
}
renderAll();
init();
