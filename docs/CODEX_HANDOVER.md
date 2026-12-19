# Handover for the next coding agent

## Objective
GridShift (HACKDAY 2.0, IND03, team NeuralNova, owner Srashti Choudhary) schedules factory jobs to minimise time-of-use electricity cost under hard constraints. It compares the result against a fair baseline and verifies everything independently.

## Architecture and key files
See `ARCHITECTURE.md`. Backend: `backend/gridshift/*.py` (FastAPI). UI: `frontend/` (plain ES modules, served by FastAPI at `/`). Tests: `backend/tests`, `frontend/tests`. Scripts: `scripts/benchmark.py`, `scripts/browser_check.py`.

## Completed
- Exact time-indexed optimisation (HiGHS) and a CP-SAT twin (untested), EDD baseline, independent minute-level validator, and honest comparison rules.
- Six disruption scenarios with freeze/restart semantics, infeasibility diagnosis with solver-validated fixes, and partial plans.
- Full interactive UI: KPIs, dual Gantt on the tariff strip, order inspector, changes list, validation panel, editors, flexibility chart, CSV import/export, JSON export, print report, guided demo, reset.
- Five synthetic datasets (demo, hand, no_savings, infeasible, large).
- Docs, CI config, Render blueprint, launcher.

## Mathematical assumptions
Constant kW while running and zero idle draw; jobs are non-preemptive; deadlines bound the job's end; the tariff is a daily cycle plus dated overrides; rates and kW have at most 2 decimals (exact integer cost units, ₹ = units / 600,000); the slot is the GCD of all times. Full details in `ALGORITHM.md`.

## Actual results
- pytest: 55 passed, 1 skipped (CP-SAT).
- Frontend: syntax check passes; 11 + 1 tests pass.
- Benchmarks: `docs/BENCHMARK_RESULTS.md`. Demo ₹17,963.40 → ₹12,148.80 (OPTIMAL, 1.6 s).

## Known issues and unverified items
- **No real-browser check.** The sandbox blocked Edge's renderer. Layout, overflow, the 390 px view, print CSS and console errors are all unverified.
- CP-SAT path never executed (ortools not installable offline).
- `node --test` hangs in the sandbox; `npm test` runs the files directly instead.
- Background `control_pwsh_process` failed to spawn uvicorn in the sandbox; foreground `Start-Process` worked.
- The optimiser may produce 0-slack plans. There is no minimum-slack or shift preference yet.
- Multiple-file CSV export triggers four downloads, which some browsers may prompt for.

## Highest-impact next steps
1. Run `scripts/browser_check.py` on a desktop and fix any layout issues it finds. Save the screenshots for the PPT.
2. Add an optional "minimum slack (min)" constraint and a "no night operation" toggle (implement as downtime) to the UI and model.
3. Install ortools, run the skipped test, and compare backends on the `large` fixtures.

## Commands
```powershell
.\start.cmd                                             # http://127.0.0.1:8000
.\.venv\Scripts\python.exe -m pytest -q
cd frontend; npm run check; npm test; cd ..
.\.venv\Scripts\python.exe scripts\benchmark.py
.\.venv\Scripts\python.exe scripts\browser_check.py     # needs the server running and a normal desktop session
```
Note: the `.venv` was created with `include-system-site-packages = true`, because packages could only come from the machine's existing Python installation (no network).

## Deployment
Not deployed. `render.yaml` and the CI workflow are prepared but unused. Nothing has been pushed.

## Remaining submission work
Screenshots, the slide deck built from `PPT_CONTENT.md`, a demo video recorded with `DEMO_SCRIPT.md`, and the final submission on the event portal (owner).
