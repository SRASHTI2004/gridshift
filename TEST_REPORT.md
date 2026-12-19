# Kiro baseline test report

Historical results from before the takeover. See [final handover](docs/FINAL_HANDOVER.md) for current tests and browser evidence.

Run on 19 Dec 2026 with Windows 11, Python 3.12.2 and Node 20.11.0. The solver backend was HiGHS (SciPy 1.15.2).

## Backend: `python -m pytest -q`
**Result: 55 passed, 1 skipped** (about 24–56 s, depending on load).
The skipped test compares CP-SAT with HiGHS and requires `ortools`, which could not be installed offline.

| Area | Tests |
|---|---|
| Energy = kW × h, cost at flat rate | `test_energy_kwh_is_power_times_hours` |
| Tariff boundary crossing, overrides, day-2 cycle | `test_job_spanning_tariff_boundary_is_split_correctly`, `test_overrides_apply_and_second_day_repeats_cycle` |
| Grid cost equals validator cost (integer exact) | `test_grid_cost_matches_validator_everywhere` |
| Input validation (decimals, tariff gaps, bad jobs, duplicates, fixed) | 8 tests |
| Baseline correctness and constraint respect | 2 tests |
| Validator detects release, overlap, deadline, downtime, eligibility, cap, missing/duplicate, cost mismatch and moved fixed jobs | 2 tests |
| **Optimality vs exhaustive enumeration** (14 random instances incl. downtime and caps; also checks INFEASIBLE agreement) | `test_optimizer_matches_exhaustive_enumeration[0-13]` |
| Exact hand example (₹400 → ₹200, 50%) | `test_hand_example_exact_numbers` |
| Zero savings reported honestly | `test_no_savings_reports_zero_honestly` |
| Demo: savings > 0, all on time, same energy, eligibility, downtime, deadlines | 4 tests |
| Power cap enforced | `test_power_cap_is_enforced` |
| Infeasible: no savings %, partial plan, solver-validated fix | `test_infeasible_has_no_savings_and_validated_suggestion` |
| Power-cap-binding diagnosis | `test_diagnose_power_cap_binding` |
| Scenarios: breakdown freeze/restart/sunk cost, spike overrides, urgent insertion, impossible deadline, unknown type | 4 tests |
| CSV round trip, line-level errors, missing columns, unknown machine, oversize | 4 tests |
| Grid too fine is rejected | 1 test |
| API contracts (health, fixtures, solve, 422, validate, scenarios, flexibility, CSV) | 8 tests in `test_api.py` |

## Frontend
- `npm run check` (`node --check` on all 4 modules): **pass**
- `node tests/lib.test.js`: **11/11 pass**. Covers time parsing and formatting, 2-decimal parsing, the status labels (FEASIBLE is never called optimal), and KPIs taken directly from real backend outputs (demo, infeasible, zero-savings). SVG timeline rendering is checked for bar count, moved highlighting, ghost of the original slot, high-tariff hatching, no NaN, and sub-range clipping. The flexibility and move-explainer charts are checked too.
- `node tests/app.test.js`: **1/1 pass**. It boots `app.js` against a DOM shim and a fetch stub that replays real API responses, then checks the headline, KPI tiles, timeline rendering, job selection, and the impossible scenario (banner, validated-fix label, event not committed, no savings tile).
- `node --test` (the runner itself) hangs in this sandbox because it cannot spawn workers. The test files are therefore run directly, which is what `npm test` does.
- There is no TypeScript or Vite build. npm packages could not be downloaded, so the UI is dependency-free ES modules and needs no build.

## HTTP checks
- With a real Uvicorn server, `POST /api/solve` on the demo dataset returned OPTIMAL with ₹5,814.60 savings in 2.49 s round trip.
- Using TestClient, `/`, `/styles.css`, `/js/*.js` and `/favicon.svg` all returned 200 with correct MIME types. Unknown paths return 404.

## Real-browser verification: NOT PERFORMED
Headless Microsoft Edge 159 started, and the DevTools protocol answered browser-level commands. However, the renderer process never responded: `Runtime.evaluate` timed out, and `--screenshot` timed out after 60 s. This is consistent with the OS sandbox blocking renderer processes. We did not disable Edge's sandbox to get around it.
Therefore **none of the following has been checked**: visual layout at 1366×768 and 390 px, chart clipping, horizontal overflow, console errors, real click/keyboard behaviour, and print layout. No screenshots exist. `scripts/browser_check.py` automates all of these and writes screenshots to `screenshots/`. Run it on a normal desktop session:
```powershell
.\start.cmd        # in one terminal
.\.venv\Scripts\python.exe scripts\browser_check.py   # in another
```

## Benchmarks
See `docs/BENCHMARK_RESULTS.md`. All 11 runs had 0 constraint violations on validated plans.
