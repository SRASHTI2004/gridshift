// Pure helpers (no DOM). Unit-tested with `node --test frontend/tests`.

export const DAY = 1440;

export function pad2(n) { return String(n).padStart(2, "0"); }

/** minutes from day-1 00:00 -> "D1 14:30" */
export function fmtMin(m) {
  const d = Math.floor(m / DAY);
  const r = m - d * DAY;
  return `D${d + 1} ${pad2(Math.floor(r / 60))}:${pad2(r % 60)}`;
}

export function fmtClock(m) {
  const r = ((m % DAY) + DAY) % DAY;
  return `${pad2(Math.floor(r / 60))}:${pad2(r % 60)}`;
}

/** Accepts "D2 06:30", "06:30" (day 1), "6:30", or a plain integer minute count. Returns null if invalid. */
export function parseMin(text) {
  const t = String(text).trim();
  if (/^\d+$/.test(t)) return parseInt(t, 10);
  const m = /^(?:[dD](\d+)\s+)?(\d{1,2}):(\d{2})$/.exec(t);
  if (!m) return null;
  const day = m[1] ? parseInt(m[1], 10) - 1 : 0;
  const h = parseInt(m[2], 10), mi = parseInt(m[3], 10);
  if (day < 0 || h > 24 || mi > 59 || (h === 24 && mi > 0)) return null;
  return day * DAY + h * 60 + mi;
}

export function fmtInr(v, digits = 2) {
  if (v === null || v === undefined || Number.isNaN(v)) return "\u2014";
  return "\u20B9" + Number(v).toLocaleString("en-IN", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function fmtPct(v) {
  if (v === null || v === undefined) return "\u2014";
  return `${Number(v).toFixed(1)}%`;
}

export function fmtDur(min) {
  const h = Math.floor(Math.abs(min) / 60), m = Math.abs(min) % 60;
  return `${min < 0 ? "-" : ""}${h ? h + "h " : ""}${m ? m + "m" : h ? "" : "0m"}`.trim();
}

export function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

const STATUS = {
  OPTIMAL: { label: "Optimal", note: "proven optimal", tone: "ok" },
  FEASIBLE: { label: "Feasible", note: "not proven optimal", tone: "warn" },
  INFEASIBLE: { label: "Infeasible", note: "no valid schedule exists", tone: "bad" },
  UNKNOWN: { label: "Unknown", note: "no solution within time limit", tone: "warn" },
  ERROR: { label: "Error", note: "solver or validation error", tone: "bad" },
};
export function statusInfo(s) { return STATUS[s] || { label: s || "\u2014", note: "", tone: "warn" }; }

/** Linear scale for the timeline. */
export function makeScale(t0, t1, x0, x1) {
  const k = (x1 - x0) / (t1 - t0);
  return { x: (t) => x0 + (t - t0) * k, t: (x) => t0 + (x - x0) / k };
}

/** Hour tick positions in [t0,t1]; step in minutes. */
export function ticks(t0, t1, step) {
  const out = [];
  for (let t = Math.ceil(t0 / step) * step; t <= t1; t += step) out.push(t);
  return out;
}

/** KPI model from a backend result; never invents numbers. */
export function kpis(res) {
  const c = res.comparison, b = res.baseline, o = res.optimized;
  const om = o.metrics, bm = b.metrics;
  return {
    baselineCost: c.baseline_valid ? bm.total_cost_inr : null,
    optimizedCost: om ? om.total_cost_inr : null,
    savings: c.savings_inr,
    savingsPct: c.savings_pct,
    onTime: om ? `${om.on_time}/${om.jobs_total}` : `0/${res.jobs.length}`,
    peak: om ? om.peak_kw : null,
    basePeak: bm ? bm.peak_kw : null,
    valid: !!(o.validation && o.validation.valid),
    baselineValid: c.baseline_valid,
    status: o.solver.status,
    runtime: o.solver.runtime_s,
  };
}

/** Parse a decimal string with at most 2 decimals. Returns null if invalid. */
export function parseDec2(text) {
  const t = String(text).trim();
  if (!/^\d+(\.\d{1,2})?$/.test(t)) return null;
  return parseFloat(t);
}

export function csvEscape(v) {
  const s = String(v ?? "");
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

/** Build a diverging-safe path for a cost-vs-flexibility chart; infeasible points are skipped. */
export function flexPoints(points) {
  return points.filter((p) => p.cost_inr !== null && p.cost_inr !== undefined);
}
