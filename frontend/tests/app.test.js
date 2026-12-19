// Critical-interaction test for app.js, using a minimal DOM shim and a fake fetch that
// replays real backend responses. This is not a substitute for a real browser.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const data = (n) => JSON.parse(readFileSync(new URL(`./data/${n}`, import.meta.url)));
const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");

class El {
  constructor(id, tag = "div") { this.id = id; this.tagName = tag.toUpperCase(); this._html = ""; this.textContent = ""; this.dataset = {}; this.disabled = false; this.hidden = false; this.value = ""; this.open = false; this.options = []; this.clientWidth = 1100; this.classList = { add() {}, remove() {}, toggle() {} }; this.files = []; }
  set innerHTML(v) { this._html = v; if (this.tagName === "SELECT") this.options = (v.match(/<option/g) || []); }
  get innerHTML() { return this._html; }
  setAttribute() {} querySelector() { return null; } appendChild() {} remove() {} showModal() { this.open = true; } close() { this.open = false; }
  closest() { return null; } matches() { return false; }
}
const ids = [...html.matchAll(/id="([^"]+)"/g)].map((m) => m[1]);
const els = Object.fromEntries(ids.map((id) => [id, new El(id, /<select[^>]*id="/.test(html.slice(html.indexOf(`id="${id}"`) - 40, html.indexOf(`id="${id}"`) + 2)) ? "select" : "div")]));
const listeners = {};
let prints = 0;
globalThis.window = { addEventListener() {}, print() { prints++; } };
globalThis.document = {
  getElementById: (id) => els[id] || null,
  querySelectorAll: () => [],
  querySelector: () => null,
  addEventListener: (t, f) => { (listeners[t] ||= []).push(f); },
  createElement: (t) => new El("", t),
  body: new El("body"),
};
const calls = [];
const demo = data("demo_result.json");
const impossible = data("impossible_result.json");
const problem = { name: "demo", simulated: true, horizon_min: 2880, machines: demo.machines, jobs: demo.jobs,
  tariff: { periods: [{ start_min: 0, end_min: 1440, rate_inr_kwh: 5, label: "x" }], overrides: [] }, power_cap_kw: 170, description: "Simulated" };
globalThis.fetch = async (url, opt = {}) => {
  calls.push(url);
  const body = opt.body ? JSON.parse(opt.body) : null;
  const ok = (j) => ({ ok: true, status: 200, json: async () => j });
  if (url === "/api/fixtures") return ok([{ id: "demo", title: "Demo" }]);
  if (url.startsWith("/api/fixtures/")) return ok(problem);
  if (url === "/api/scenarios/catalog") return ok([{ id: "normal", title: "Normal", description: "", params: [] },
    { id: "impossible", title: "Impossible", description: "", params: [{ key: "job_id", label: "Order", type: "job", default: "J01" }] }]);
  if (url === "/api/solve") return ok(demo);
  if (url === "/api/resilience") {
    assert.equal(body.problem.deadline_buffer_min, 60);
    return ok({ rows: [{ buffer_min: 60, restrict_night: false, reference: true, status: "OPTIMAL",
      metrics: { on_time: 14, jobs_total: 14, min_slack_min: 60, zero_slack_orders: 0, total_cost_inr: 100 }, delta_cost_inr: 0 }] });
  }
  if (url === "/api/scenario") { assert.equal(body.type, "impossible"); return ok(impossible); }
  return { ok: false, status: 404, json: async () => ({ detail: "nope" }) };
};

const click = async (target) => { for (const f of listeners.click) await f({ target: { closest: () => target } }); };

test("app boots, optimizes, shows verified savings, handles infeasible event honestly", async () => {
  await import("../js/app.js");
  for (let i = 0; i < 50 && !(window.__S && window.__S.result && !window.__S.busy); i++) await new Promise((r) => setTimeout(r, 10));
  const S = window.__S;
  assert.ok(S.result, S.error?.stack || "result loaded");
  assert.ok(calls.includes("/api/solve"));
  assert.match(els.qTitle.textContent, /cheaper/);
  assert.match(els.qTitle.innerHTML, /Verified savings/);
  assert.match(els.kpis.innerHTML, /Optimal/);
  assert.ok(els.chartWrap.innerHTML.includes("<svg"), "timeline rendered");
  assert.ok(S.selected, "a moved job is preselected");
  assert.match(els.sideBody.innerHTML, /Electricity cost/);

  // select a bar
  const bar = { matches: (s) => s.includes(".bar"), dataset: { job: demo.changes[0].job_id }, id: "" };
  await click(bar);
  assert.equal(S.selected, demo.changes[0].job_id);

  // run impossible scenario
  S.scen = "impossible";
  await click({ matches: () => false, dataset: {}, id: "btnRun", closest: () => null });
  assert.equal(S.result.optimized.solver.status, "INFEASIBLE");
  assert.ok(S.pendingProblem, "infeasible event is not committed");
  assert.match(els.banner.innerHTML, /Infeasible/);
  assert.match(els.banner.innerHTML, /Validated by solver run|Suggestion only/);
  assert.match(els.qTitle.textContent, /No valid schedule/);
  assert.doesNotMatch(els.kpis.innerHTML, /save fade-in/);
});


test("reset, guided demo, print and on-demand policy comparison", async () => {
  const button = (id) => ({ id, matches: () => false, dataset: {}, closest: () => null });
  const beforeReset = calls.filter((c) => c === "/api/solve").length;
  await click(button("btnReset"));
  assert.equal(window.__S.result.optimized.solver.status, "OPTIMAL");
  assert.equal(calls.filter((c) => c === "/api/solve").length, beforeReset + 1);
  await click(button("btnGuide"));
  assert.equal(window.__S.guide.step, 1);
  assert.equal(calls.filter((c) => c === "/api/solve").length, beforeReset + 1);
  await click(button("exReport"));
  await new Promise((r) => setTimeout(r, 80));
  assert.equal(prints, 1);
  assert.match(els.report.innerHTML, /SIMULATED DATA/);
  assert.match(els.report.innerHTML, /Deadline buffer/);
  for (const f of listeners.change) f({ target: { id: "bufferSel", value: "60" } });
  assert.ok(window.__S.dirty);
  await click(button("btnResilience"));
  assert.ok(!calls.includes("/api/resilience"));
  await Promise.all([click(button("btnFlex")), click(button("btnFlex"))]);
  assert.equal(calls.filter((c) => c === "/api/resilience").length, 1);
  assert.match(els.lowBody.innerHTML, /60 min/);
  assert.ok(els.lowBody.innerHTML.includes("14/14"));
});
