import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fmtMin, parseMin, fmtInr, fmtDur, esc, kpis, parseDec2, statusInfo, ticks, makeScale } from "../js/lib.js";
import { timelineSvg, flexSvg, moveExplainerSvg } from "../js/gantt.js";

const load = (n) => JSON.parse(readFileSync(new URL(`./data/${n}`, import.meta.url)));

test("time formatting and parsing round-trip", () => {
  assert.equal(fmtMin(0), "D1 00:00");
  assert.equal(fmtMin(1440 + 390), "D2 06:30");
  for (const m of [0, 59, 720, 1439, 1440, 2879]) assert.equal(parseMin(fmtMin(m)), m);
  assert.equal(parseMin("14:30"), 870);
  assert.equal(parseMin("600"), 600);
  assert.equal(parseMin("25:00"), null);
  assert.equal(parseMin("abc"), null);
  assert.equal(parseMin("D0 01:00"), null);
});

test("decimal parsing enforces 2 decimals", () => {
  assert.equal(parseDec2("7.25"), 7.25);
  assert.equal(parseDec2("7.255"), null);
  assert.equal(parseDec2("-1"), null);
});

test("currency, duration and escaping", () => {
  assert.equal(fmtInr(null), "\u2014");
  assert.match(fmtInr(1234.5), /1,234\.50/);
  assert.equal(fmtDur(150), "2h 30m");
  assert.equal(fmtDur(0), "0m");
  assert.equal(esc('<a href="x">'), "&lt;a href=&quot;x&quot;&gt;");
});

test("status labels never call FEASIBLE optimal", () => {
  assert.equal(statusInfo("OPTIMAL").note, "proven optimal");
  assert.match(statusInfo("FEASIBLE").note, /not proven/);
  assert.equal(statusInfo("INFEASIBLE").tone, "bad");
});

test("scale and ticks", () => {
  const s = makeScale(0, 100, 0, 1000);
  assert.equal(s.x(50), 500);
  assert.deepEqual(ticks(0, 360, 120), [0, 120, 240, 360]);
});

test("kpis come straight from backend result", () => {
  const r = load("demo_result.json");
  const k = kpis(r);
  assert.equal(k.savings, r.comparison.savings_inr);
  assert.equal(k.baselineCost, r.baseline.metrics.total_cost_inr);
  assert.equal(k.status, "OPTIMAL");
  assert.equal(k.onTime, `${r.jobs.length}/${r.jobs.length}`);
});

test("infeasible result yields no savings and no baseline cost", () => {
  const k = kpis(load("impossible_result.json"));
  assert.equal(k.savings, null);
  assert.equal(k.baselineCost, null);
  assert.equal(k.status, "INFEASIBLE");
});

test("zero-savings result reports exactly zero", () => {
  const k = kpis(load("nosave_result.json"));
  assert.equal(k.savings, 0);
  assert.equal(k.savingsPct, 0);
});

test("timeline svg renders every scheduled job for both plans", () => {
  const r = load("demo_result.json");
  const changes = new Map(r.changes.map((c) => [c.job_id, c]));
  const svg = timelineSvg({ width: 1000, range: [0, r.grid.horizon_min], machines: r.machines, segments: r.grid.tariff_segments,
    baseline: r.baseline.schedule, optimized: r.optimized.schedule, changes, selected: r.changes.find((c) => c.moved).job_id, capKw: r.grid.power_cap_kw });
  const bars = svg.match(/data-job="/g) || [];
  assert.equal(bars.length, r.baseline.schedule.length + r.optimized.schedule.length);
  assert.ok(svg.includes('class="ghost"'));
  assert.ok(svg.includes("tier-high"));
  assert.ok(!svg.includes("NaN"));
  const moved = r.changes.filter((c) => c.moved).length;
  assert.equal((svg.match(/class="bar moved/g) || []).length, moved);
});

test("timeline svg clips to a sub-range without NaN", () => {
  const r = load("demo_result.json");
  const svg = timelineSvg({ width: 700, range: [1440, 2880], machines: r.machines, segments: r.grid.tariff_segments,
    baseline: r.baseline.schedule, optimized: r.optimized.schedule, changes: new Map(), capKw: null });
  assert.ok(!svg.includes("NaN"));
  assert.ok(!/width="-/.test(svg));
});

test("flex and move-explainer charts", () => {
  const pts = [{ extension_min: -60, status: "INFEASIBLE", cost_inr: null }, { extension_min: 0, status: "OPTIMAL", cost_inr: 1000 }, { extension_min: 60, status: "OPTIMAL", cost_inr: 900 }];
  const s = flexSvg(600, pts);
  assert.ok(s.includes("fx-bad") && s.includes("fx-line") && !s.includes("NaN"));
  const r = load("demo_result.json");
  const ch = r.changes.find((c) => c.moved);
  const m = moveExplainerSvg(330, r.grid.tariff_segments, r.grid.horizon_min, ch);
  assert.ok(m.includes("mx-old") && m.includes("mx-new"));
});
