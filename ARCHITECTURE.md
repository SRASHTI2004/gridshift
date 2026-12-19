# Architecture

One Python process (FastAPI + Uvicorn) serves both the JSON API and the static UI. There is no database. The problem state lives in the browser and is sent with every request, so the server is stateless and horizontally scalable. SQLite was not needed for the demo scope.

```mermaid
flowchart LR
  subgraph Browser["Browser UI (ES modules, custom SVG)"]
    A[app.js: state, events, panels] --> G[gantt.js: timelines, tariff strip, charts]
    A --> L[lib.js: formatting, parsing, KPI model]
    A --> P[api.js: fetch wrapper]
  end
  P -- JSON --> API
  subgraph Server["FastAPI (backend/gridshift)"]
    API[api.py: routes, limits, static files] --> SV[service.py: orchestration]
    API --> SC[scenarios.py: disruptions, freezing]
    API --> CSV[csvio.py: import/export]
    SC --> SV
    SV --> GR[grid.py: slot discretisation, feasible starts, cost tables]
    GR --> BL[baseline.py: EDD earliest-feasible]
    GR --> OP[optimizer.py: time-indexed model, HiGHS / CP-SAT]
    SV --> VA[validator.py: independent minute-level checks + cost]
    SV --> EX[explain.py: per-order evidence]
    SV --> DG[diagnose.py: infeasibility facts, solver-validated fixes]
    M[models.py: Pydantic input contracts]
  end
```

## Request flow for `/api/solve`
1. Pydantic validates the input: id uniqueness, eligible machines exist, tariff tiles 00:00–24:00, at most 2 decimals for kW and ₹/kWh, deadlines inside the horizon, and fixed jobs consistent.
2. `grid.build_grid` chooses the slot size as the GCD of every time in the input. This makes the model exact, not approximate. It then enumerates feasible (job, machine, start) triples against release, deadline, availability, downtime and the power rating vs cap, and precomputes the integer cost of each.
3. `baseline.build_baseline` builds an EDD earliest-feasible schedule.
4. `optimizer.solve` minimises integer cost under one-start-per-job, machine non-overlap and the per-slot power cap.
5. `validator.validate_schedule` re-checks both schedules **minute by minute from the raw input**. It shares no code with the grid or solver. It also recomputes cost and compares it with the solver's claimed objective. A solver result that fails validation is reported as `ERROR`.
6. `explain` attaches per-order facts. If the result is infeasible, `diagnose` and a partial "maximum orders delivered" solve run.

## Files
| File | Role |
|---|---|
| `backend/gridshift/models.py` | Input schema and the exact integer cost units (`COST_UNITS_PER_INR = 600000`) |
| `backend/gridshift/grid.py` | Slot grid, feasible start options, prefix-sum costs |
| `backend/gridshift/baseline.py` | Deterministic EDD earliest-feasible list scheduler |
| `backend/gridshift/optimizer.py` | MILP (HiGHS) and CP-SAT formulations, status mapping, time limit |
| `backend/gridshift/validator.py` | Independent validator |
| `backend/gridshift/service.py` | Comparison logic, honest savings rules |
| `backend/gridshift/scenarios.py` | Six disruption types, freezing of completed/running work |
| `backend/gridshift/diagnose.py` | Infeasibility explanation, validated relaxations |
| `backend/gridshift/explain.py` | Per-order evidence, tariff segments |
| `backend/gridshift/csvio.py` | CSV import/export with line-numbered errors, size and row limits |
| `backend/gridshift/fixtures.py` | Five synthetic datasets |
| `backend/gridshift/api.py` | Routes, solve concurrency gate, time-limit cap, static hosting |
| `frontend/` | `index.html`, `styles.css`, `favicon.svg`, `js/*.js`, `tests/` |
| `scripts/benchmark.py` | Reproducible benchmark table |
| `scripts/browser_check.py` | Edge DevTools-protocol UI check and screenshots (could not run here; see TEST_REPORT) |

## API
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Liveness and available solver backends |
| GET | `/api/fixtures`, `/api/fixtures/{id}` | Built-in datasets |
| POST | `/api/solve` | Baseline, optimized plan, validation, comparison, explanations, diagnosis |
| POST | `/api/validate` | Validate any user-supplied assignment |
| POST | `/api/scenarios/catalog` | Scenario definitions with defaults for this problem |
| POST | `/api/scenario` | Apply a disruption to a prior plan and re-optimize |
| POST | `/api/flexibility` | Cost vs deadline-shift curve |
| POST | `/api/csv/import`, `/api/csv/export`, `/api/csv/schedule` | CSV handling |

## Resource limits

- JSON request bodies are capped at 1 MiB. The model also bounds jobs, machines and input intervals.
- Grid construction admits up to 1,200 slots and 200,000 placements, subject to a cumulative placement-slot coverage limit. The local default is 1,000,000 and the Render blueprint uses 250,000.
- One public solve runs at a time. Busy requests receive HTTP 429. The public solver search target is capped at 15 s per main solve.
- The browser serializes working-plan operations. Five resilience variants use separate search targets of up to five seconds and run only on request.

POST /api/resilience accepts the current problem and compares four buffer settings under the chosen run window plus the same buffer under the opposite run window. Rows report solver status and independently validated cost, completion and slack metrics when a complete plan exists. The older deadline-shift API is retained.
