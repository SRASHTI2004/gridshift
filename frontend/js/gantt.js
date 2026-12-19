import { esc, fmtClock, fmtMin, makeScale, ticks, DAY } from "./lib.js";

const LEFT = 142, RIGHT = 36, ROW = 34, STRIP = 26, AXIS = 22, TITLE = 24, LOAD = 40;

function loadSteps(entries, powerOf) {
  const ev = [];
  for (const e of entries) { const p = powerOf[e.machine_id]; ev.push([e.start, p], [e.end, -p]); }
  ev.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const pts = []; let cur = 0;
  for (let i = 0; i < ev.length; i++) {
    cur += ev[i][1];
    if (i + 1 === ev.length || ev[i + 1][0] !== ev[i][0]) pts.push([ev[i][0], Math.round(cur * 100) / 100]);
  }
  return pts;
}

function loadPath(pts, sx, y0, h, maxKw, t0, t1) {
  if (!pts.length) return "";
  const yv = (v) => y0 + h - (v / maxKw) * h;
  let d = `M ${sx(Math.max(t0, pts[0][0]))} ${yv(0)}`;
  let prev = 0;
  for (const [t, v] of pts) {
    if (t > t1) break;
    d += ` L ${sx(Math.max(t, t0))} ${yv(prev)} L ${sx(Math.max(t, t0))} ${yv(v)}`;
    prev = v;
  }
  d += ` L ${sx(t1)} ${yv(prev)} L ${sx(t1)} ${yv(0)} Z`;
  return d;
}

/**
 * One SVG: time axis, tariff heat strip, baseline gantt (+load), optimized gantt (+load).
 * opts: {width, range:[t0,t1], machines, segments, baseline, optimized, changes:Map(job->change), selected, capKw, labels}
 */
export function timelineSvg(o) {
  const [t0, t1] = o.range;
  const W = o.width;
  const sx = makeScale(t0, t1, LEFT, W - RIGHT).x;
  const nm = o.machines.length;
  const powerOf = Object.fromEntries(o.machines.map((m) => [m.id, m.power_kw]));
  const caps = [{ at_min: 0, power_cap_kw: o.capKw }, ...(o.capChanges || [])];
  const beforeLoad = loadSteps(o.baseline || [], powerOf);
  const afterLoad = loadSteps(o.optimized || [], powerOf);
  const maxKw = Math.max(1, ...caps.map((c) => c.power_cap_kw || 0), ...beforeLoad.map((p) => p[1]), ...afterLoad.map((p) => p[1]));
  let y = AXIS + STRIP + 8;
  const parts = [];

  // axis ticks + tariff strip
  const spans = t1 - t0;
  const step = spans > DAY * 4 ? DAY : spans > DAY * 2 ? 360 : spans > 1500 ? 180 : 120;
  const tk = ticks(t0, t1, step);
  parts.push(`<g class="axis">`);
  for (const t of tk) {
    const lab = t % DAY === 0 ? fmtMin(t) : fmtClock(t);
    parts.push(`<text x="${sx(t)}" y="14" text-anchor="middle" class="tick${t % DAY === 0 ? " day" : ""}">${lab}</text>`);
  }
  parts.push(`</g>`);
  parts.push(`<text x="${LEFT - 8}" y="${AXIS + 17}" text-anchor="end" class="rowlabel">Tariff &#8377;/kWh</text>`);
  for (const s of o.segments) {
    if (s.end <= t0 || s.start >= t1) continue;
    const a = sx(Math.max(s.start, t0)), b = sx(Math.min(s.end, t1));
    parts.push(`<g><title>${esc(fmtMin(s.start))} to ${esc(fmtMin(s.end))}: \u20B9${s.rate_inr_kwh.toFixed(2)}/kWh (${esc(s.label || s.tier)})</title>` +
      `<rect x="${a}" y="${AXIS}" width="${Math.max(0, b - a)}" height="${STRIP}" class="tier-${s.tier}"/>` +
      (s.tier === "high" ? `<rect x="${a}" y="${AXIS}" width="${Math.max(0, b - a)}" height="${STRIP}" fill="url(#hatch)"/>` : "") +
      (b - a > 34 ? `<text x="${(a + b) / 2}" y="${AXIS + 17}" text-anchor="middle" class="ratelabel">${s.rate_inr_kwh.toFixed(2)}</text>` : "") + `</g>`);
  }

  const block = (title, sched, isOpt) => {
    const top = y;
    parts.push(`<text x="4" y="${top + 16}" class="sectiontitle">${esc(title)}</text>`);
    y += TITLE;
    const rowsTop = y;
    for (let i = 0; i < nm; i++) {
      const m = o.machines[i];
      const ry = rowsTop + i * ROW;
      parts.push(`<rect x="${LEFT}" y="${ry}" width="${W - RIGHT - LEFT}" height="${ROW - 2}" class="lane"/>`);
      const mx = LEFT - 10;
      const machineName = m.name.length > 20 ? m.name.slice(0, 19) + "\u2026" : m.name;
      parts.push('<text x="' + mx + '" y="' + (ry + 13) + '" text-anchor="end" class="rowlabel">' +
        '<title>' + esc(m.name) + '</title>' + esc(machineName) + '</text>' +
        '<text x="' + mx + '" y="' + (ry + 26) + '" text-anchor="end" class="ticksm">' +
        esc(m.id) + ' &middot; ' + m.power_kw + ' kW</text>');
      for (const seg of o.segments) {
        const a = Math.max(seg.start, t0), b = Math.min(seg.end, t1);
        if (a < b) parts.push('<rect x="' + sx(a) + '" y="' + ry + '" width="' + (sx(b) - sx(a)) +
          '" height="' + (ROW - 2) + '" class="tariff-lane tier-' + seg.tier + '"/>');
      }
      if (o.restrictNight) {
        for (let day = Math.floor(t0 / DAY) * DAY; day < t1; day += DAY) {
          for (const [start, end] of [[day, day + 360], [day + 1320, day + DAY]]) {
            const a = Math.max(start, t0), b = Math.min(end, t1);
            if (a < b) parts.push('<rect x="' + sx(a) + '" y="' + ry + '" width="' + (sx(b) - sx(a)) +
              '" height="' + (ROW - 2) + '" class="night"><title>Night operation restricted</title></rect>');
          }
        }
      }
      for (const d of m.downtimes || []) {
        if (d.end <= t0 || d.start >= t1) continue;
        const a = sx(Math.max(d.start, t0)), b = sx(Math.min(d.end, t1));
        parts.push(`<g><title>Downtime ${esc(m.name)}: ${esc(fmtMin(d.start))} to ${esc(fmtMin(d.end))} ${esc(d.reason || "")}</title><rect x="${a}" y="${ry}" width="${b - a}" height="${ROW - 2}" class="down"/><rect x="${a}" y="${ry}" width="${b - a}" height="${ROW - 2}" fill="url(#hatchDown)"/></g>`);
      }
    }
    for (const e of sched) {
      const i = o.machines.findIndex((m) => m.id === e.machine_id);
      if (i < 0 || e.end <= t0 || e.start >= t1) continue;
      const a = sx(Math.max(e.start, t0)), b = sx(Math.min(e.end, t1));
      const w = Math.max(2, b - a);
      const ch = o.changes && o.changes.get(e.job_id);
      const moved = !!(ch && ch.moved);
      const cls = ["bar", isOpt ? (moved ? "moved" : "same") : (moved ? "was" : "same"), e.fixed ? "fixed" : "", e.urgent ? "urgent" : "",
        o.selected === e.job_id ? "sel" : ""].join(" ");
      const ry = rowsTop + i * ROW + 3;
      const label = w > 100 ? `${isOpt && moved ? "\u2192 " : ""}${e.job_id} \u00B7 ${Math.round(e.duration_min / 6) / 10}h` : w > 26 ? e.job_id : "";
      parts.push(`<g class="${cls}" tabindex="0" role="button" data-job="${esc(e.job_id)}" data-plan="${isOpt ? "after" : "before"}" aria-pressed="${o.selected === e.job_id}" aria-label="${esc(e.job_id + " " + e.name + ", " + e.machine_id + ", " + fmtMin(e.start) + " to " + fmtMin(e.end) + ", cost " + e.cost_inr.toFixed(2) + " rupees")}">` +
        `<title>${esc(e.job_id)} ${esc(e.name)}\n${esc(e.machine_id)} ${esc(fmtMin(e.start))}-${esc(fmtMin(e.end))}\n\u20B9${e.cost_inr.toFixed(2)} \u00B7 avg \u20B9${e.avg_rate.toFixed(2)}/kWh \u00B7 slack ${e.slack_min} min${e.fixed ? "\nFixed / already started" : ""}</title>` +
        `<rect x="${a}" y="${ry}" width="${w}" height="${ROW - 8}" rx="3"/>` +
        (e.fixed ? `<rect x="${a}" y="${ry}" width="${w}" height="${ROW - 8}" rx="3" fill="url(#hatchFixed)" pointer-events="none"/>` : "") +
        (label ? `<text x="${a + 5}" y="${ry + 14}">${esc(label)}</text>` : "") + `</g>`);
    }
    // ghost of original position for selected job on the optimized chart
    if (isOpt && o.selected && o.changes) {
      const ch = o.changes.get(o.selected);
      if (ch && ch.moved && ch.old) {
        const i = o.machines.findIndex((m) => m.id === ch.old.machine_id);
        if (i >= 0 && ch.old.end > t0 && ch.old.start < t1) parts.push(`<rect x="${sx(Math.max(t0, ch.old.start))}" y="${rowsTop + i * ROW + 3}" width="${sx(Math.min(t1, ch.old.end)) - sx(Math.max(t0, ch.old.start))}" height="${ROW - 8}" rx="3" class="ghost"><title>Original position of ${esc(o.selected)}</title></rect>`);
      }
    }
    y = rowsTop + nm * ROW + 2;
    const pts = isOpt ? afterLoad : beforeLoad;
    parts.push(`<text x="${LEFT - 8}" y="${y + 14}" text-anchor="end" class="rowlabel">Load kW</text>`);
    parts.push(`<rect x="${LEFT}" y="${y}" width="${W - RIGHT - LEFT}" height="${LOAD}" class="lane"/>`);
    parts.push(`<path d="${loadPath(pts, sx, y, LOAD, maxKw, t0, t1)}" class="load"/>`);
    for (let i = 0; i < caps.length; i++) {
      const cap = caps[i].power_cap_kw;
      const from = Math.max(t0, caps[i].at_min);
      const to = Math.min(t1, caps[i + 1]?.at_min ?? t1);
      if (cap == null || from >= to) continue;
      const cy = y + LOAD - cap / maxKw * LOAD;
      parts.push('<line x1="' + sx(from) + '" x2="' + sx(to) + '" y1="' + cy + '" y2="' + cy + '" class="cap"><title>Cap ' + cap +
        ' kW</title></line><text x="' + (sx(to) - 2) + '" y="' + (cy + 11) + '" text-anchor="end" class="ticksm">cap ' + cap + ' kW</text>');
    }
    const peak = Math.max(0, ...pts.map((p) => p[1]));
    parts.push(`<text x="${LEFT + 4}" y="${y + 12}" class="ticksm">peak ${peak} kW</text>`);
    y += LOAD + 10;
  };

  if (o.baseline) block(o.labels?.baseline || "Baseline", o.baseline, false);
  if (o.optimized) block(o.labels?.optimized || "Optimized", o.optimized, true);
  const H = y + 2;
  // vertical gridlines drawn first (prepend)
  const grid = tk.map((t) => `<line x1="${sx(t)}" x2="${sx(t)}" y1="${AXIS}" y2="${H - 2}" class="grid${t % DAY === 0 ? " dayline" : ""}"/>`).join("");
  const defs = `<defs>
    <pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" class="hatchline"/></pattern>
    <pattern id="hatchDown" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)"><line x1="0" y1="0" x2="0" y2="6" class="hatchdown"/></pattern>
    <pattern id="hatchFixed" width="5" height="5" patternUnits="userSpaceOnUse"><circle cx="1.5" cy="1.5" r="0.9" class="fixeddot"/></pattern></defs>`;
  return `<svg class="timeline" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="group" aria-label="Production timelines with tariff heat strip">${defs}${grid}${parts.join("")}</svg>`;
}

/** Mini explainer: tariff strip with old (hollow) and new (solid) placements of one job. */
export function moveExplainerSvg(width, segments, horizon, ch) {
  const H = 62, P = 6, sx = makeScale(0, horizon, P, width - P).x;
  const s = segments.map((g) => `<rect x="${sx(g.start)}" y="6" width="${sx(g.end) - sx(g.start)}" height="22" class="tier-${g.tier}"/>` +
    (g.tier === "high" ? `<rect x="${sx(g.start)}" y="6" width="${sx(g.end) - sx(g.start)}" height="22" fill="url(#hatch2)"/>` : "")).join("");
  const mark = (e, cls, y, text) => `<rect x="${sx(e.start)}" y="${y}" width="${Math.max(3, sx(e.end) - sx(e.start))}" height="12" rx="2" class="${cls}"/>` +
    `<text x="${Math.min(width - 4, Math.max(4, sx(e.start)))}" y="${y + 24 > H ? y - 2 : y + 22}" class="ticksm" ${sx(e.start) > width - 70 ? 'text-anchor="end"' : ""}>${esc(text)}</text>`;
  return `<svg viewBox="0 0 ${width} ${H}" width="100%" role="img" aria-label="Original versus new placement over the tariff"><defs><pattern id="hatch2" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" class="hatchline"/></pattern></defs>${s}` +
    (ch.old ? mark(ch.old, "mx-old", 31, "was " + fmtMin(ch.old.start)) : "") + (ch.new ? mark(ch.new, "mx-new", 31, "now " + fmtMin(ch.new.start)) : "") + `</svg>`;
}

/** Cost versus deadline-flexibility line chart (points from /api/flexibility). */
export function flexSvg(width, points) {
  const H = 190, L = 56, R = 14, T = 16, B = 40;
  const ok = points.filter((p) => p.cost_inr != null);
  if (!points.length) return "";
  const xs = points.map((p) => p.extension_min);
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  const costs = ok.map((p) => p.cost_inr);
  const lo = costs.length ? Math.min(...costs) : 0, hi = costs.length ? Math.max(...costs) : 1;
  const pad = (hi - lo) * 0.15 || hi * 0.1 || 1;
  const sx = makeScale(x0, x1 === x0 ? x0 + 1 : x1, L, width - R).x;
  const sy = (v) => T + (H - T - B) * (1 - (v - (lo - pad)) / ((hi + pad) - (lo - pad)));
  const path = ok.map((p, i) => `${i ? "L" : "M"} ${sx(p.extension_min)} ${sy(p.cost_inr)}`).join(" ");
  const yt = [lo, (lo + hi) / 2, hi].map((v) => `<text x="${L - 6}" y="${sy(v) + 4}" text-anchor="end" class="ticksm">\u20B9${Math.round(v).toLocaleString("en-IN")}</text><line x1="${L}" x2="${width - R}" y1="${sy(v)}" y2="${sy(v)}" class="grid"/>`).join("");
  const dots = points.map((p) => p.cost_inr != null
    ? `<circle cx="${sx(p.extension_min)}" cy="${sy(p.cost_inr)}" r="5" class="fx-dot"><title>${p.extension_min >= 0 ? "+" : ""}${p.extension_min} min: \u20B9${p.cost_inr.toFixed(2)} (${p.status})</title></circle>`
    : `<g><title>${p.extension_min} min: ${p.status}, no feasible schedule</title><path d="M ${sx(p.extension_min) - 5} ${H - B - 8} l 10 10 m 0 -10 l -10 10" class="fx-bad"/></g>`).join("");
  const xl = points.map((p) => `<text x="${sx(p.extension_min)}" y="${H - B + 18}" text-anchor="middle" class="ticksm">${p.extension_min > 0 ? "+" : ""}${p.extension_min}</text>` +
    (p.cost_inr != null ? `<text x="${sx(p.extension_min)}" y="${sy(p.cost_inr) - 9}" text-anchor="middle" class="ticksm">${p.status === "OPTIMAL" ? "" : "~"}\u20B9${Math.round(p.cost_inr).toLocaleString("en-IN")}</text>` : "")).join("");
  return `<svg viewBox="0 0 ${width} ${H}" width="100%" role="img" aria-label="Optimized cost versus deadline flexibility">${yt}<path d="${path}" class="fx-line"/>${dots}${xl}` +
    `<text x="${(L + width - R) / 2}" y="${H - 4}" text-anchor="middle" class="ticksm">Deadline shift for all free orders (minutes); \u00D7 = infeasible</text></svg>`;
}
