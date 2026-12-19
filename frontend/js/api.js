async function call(path, body) {
  const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  let r;
  try {
    r = await fetch(path, opt);
  } catch (e) {
    throw new Error("Cannot reach the GridShift server. Is it running?");
  }
  let data = null;
  try { data = await r.json(); } catch { /* non-JSON */ }
  if (!r.ok) {
    const err = new Error(typeof data?.detail === "string" ? data.detail : Array.isArray(data?.detail)
      ? data.detail.map((d) => `${(d.loc || []).slice(1).join(".")}: ${d.msg}`).join("; ") : `Request failed (${r.status})`);
    err.errors = data?.errors;
    throw err;
  }
  return data;
}

export const api = {
  health: () => call("/api/health"),
  fixtures: () => call("/api/fixtures"),
  fixture: (id) => call(`/api/fixtures/${id}`),
  solve: (problem, time_limit_s = 15) => call("/api/solve", { problem, time_limit_s }),
  catalog: (problem) => call("/api/scenarios/catalog", { problem }),
  scenario: (problem, type, params, prior, time_limit_s = 15) => call("/api/scenario", { problem, type, params, prior, time_limit_s }),
  resilience: (problem, prior) => call("/api/resilience", { problem, prior }),
  flexibility: (problem) => call("/api/flexibility", { problem }),
  csvImport: (body) => call("/api/csv/import", body),
  csvExport: (problem) => call("/api/csv/export", { problem }),
  scheduleCsv: (entries) => call("/api/csv/schedule", { entries }),
};
