# GridShift final handover

HACKDAY 2.0 · IND03 · Team NeuralNova · Srashti Choudhary

## Completed

- Retained the Kiro FastAPI, HiGHS and native JavaScript architecture. The Windows launcher uses the existing .venv-local and creates it for a fresh Python 3.12 setup.
- Added selectable 0, 30, 60 and 120 minute buffers and a daily 06:00–22:00 run window. The same policies apply to the earliest-feasible baseline, the optimizer and the independent validator.
- Added a five-policy comparison with validated cost, cost difference from current policy, completion, minimum deadline slack and zero-slack count. Complete schedules can be independently rechecked under matching or less restrictive policies when a search stops early.
- Corrected the effective time of cap changes, overlapping tariff overrides, locked and interrupted work, and separate/cumulative restart energy accounting. Eligible disruption runs minimize moved placements among equal-cost plans when time permits.
- Redesigned the workspace around verified savings and a direct cost comparison. The Gantt and load plots share a time axis and load scale. The order inspector, scenario workflow, mobile editor, and print report expose the decision evidence.
- Serialized working-plan requests, bounded request/model sizes and public concurrency, and separated search-call, solve-stage and request elapsed time.

## Verified demo

For the simulated 14-order, 4-machine factory, the recorded optimal run measured INR 17,963.40 baseline cost, INR 12,148.80 optimized cost, INR 5,814.60 savings (32.37%), 14/14 on time and zero independent violations. See [benchmark results](BENCHMARK_RESULTS.md) for every scenario and policy result. Timing and equal-cost placements can vary between runs. In the desktop and mobile browser runs, the breakdown tie-break proved a minimum of six changes at the same optimal schedule cost. The benchmark's different starting placement and time-limited breakdown incumbent yielded eleven affected orders. The historical screenshots alone cannot establish which factor produced the earlier eight and ten.

## Startup

Run these commands from the repository root on Windows with Python 3.12.

```powershell
.\start.cmd
```

Open http://127.0.0.1:8050. The launcher installs pinned dependencies only when required. If 8050 is occupied, use a free port without stopping other software.

```powershell
$env:PORT = '8051'
.\start.cmd
```

To use the preinstalled environment directly:

```powershell
.\.venv-local\Scripts\python.exe -m uvicorn gridshift.api:app --app-dir backend --host 127.0.0.1 --port 8050
```

## Verification

| Check | Actual result |
|---|---|
| `.\.venv-local\Scripts\python.exe -m pytest -q` | PASS. 65 passed, 1 skipped in 69.44 s. The skip is optional CP-SAT. Starlette emitted one TestClient deprecation warning. |
| `npm.cmd run check` and `npm.cmd test` from frontend | PASS. Module syntax and all 13 tests, including request serialization and the policy workflow. |
| `.\.venv-local\Scripts\python.exe scripts\benchmark.py` | PASS. All six scenario modes evaluated, including a verified 13/14 partial result for the impossible event. The breakdown had a complete verified incumbent at the search limit. |
| `.\.venv-local\Scripts\python.exe -m pip check` | PASS. No broken requirements in the existing environment. |
| `cmd /c start.cmd` with PORT=8051 | PASS. The server started and health returned OK. The default 8050 was already occupied. |
| Clean tracked-source archive with existing dependencies | PASS. Uvicorn served the UI and API with no keys. The exported source contained no environments or browser profiles. The hand example returned INR 200 in validated savings. |
| Edge 1366×768 and 390×844 | PASS. No page-level horizontal overflow or console errors in the completed run. Both viewports exercised initial solve, order inspection, validation, breakdown, impossible deadline, reset and guided entry. Desktop also exercised price spike, urgent order, power limit, CSV import, policy comparison and print layout. |
| Edge guided walkthrough using --guide-only | PASS. Completed all five steps at 1366×768. The breakdown retained 14/14 deliveries and the impossible deadline produced a solver-validated fix. |
| Clean dependency install and hosted deployment | NOT RUN. Existing installed dependencies were used. No public deployment was made. |

With the server running, reproduce the browser checks from a normal Windows desktop using the existing Python environment. Use the server's actual port.

```powershell
.\.venv-local\Scripts\python.exe scripts\browser_check.py http://127.0.0.1:8050
.\.venv-local\Scripts\python.exe scripts\browser_check.py http://127.0.0.1:8050 --guide-only
```

## Screenshots

New Edge captures are under screenshots/codex/ on the owner's machine. These files are excluded from Git and Docker so they remain local.

- Desktop workspace and inspector: desktop1366_01_main.png and desktop1366_02_inspector.png.
- Mobile workspace and inspector: mobile390_01_main.png and mobile390_02_inspector.png.
- Both viewport runs also captured the breakdown, impossible deadline, tariff editor and guided entry.
- desktop1366_07_resilience.png and desktop1366_08_print.png show the browser test using the simulated hand example imported from CSV. The import workflow labels it as user-supplied.
- verification.json records the browser outcomes, console results and width checks. guided_verification.json and desktop1366_09_guide_complete.png record the complete guided walkthrough. The earlier screenshots in screenshots/ were preserved.

## Judging and demo

The repository demonstrates the IND03 problem through a costed baseline, a validated schedule, and a decision about operating flexibility. Lead with the verified savings, inspect one moved order, simulate a breakdown, then show the deadline-buffer premium or an infeasible alternative. Use the seven-slide outline for the technical and business explanation. Official rubric weights are still unverified.

## Deployment

The repository ships a Render blueprint in render.yaml. After the owner authorizes deployment, create a Render Blueprint from the owner-controlled repository. Build with pip install -r requirements.txt and serve with uvicorn gridshift.api:app --app-dir backend --host 0.0.0.0 --port $PORT. The health path is /api/health. The blueprint uses one solver request at a time, a 15-second per-solve search target and a reduced matrix-coverage budget. Check host resource usage, fixtures, policy comparison and the public health URL once deployed.

## Remaining limitations and owner actions

- The search target is not a hard wall-clock request deadline. Solver cleanup can overrun, and diagnosis and partial scheduling run additional searches. An equal-cost plan may retain different placements if the move tie-break is incomplete or multiple solutions tie.
- The planner assumes constant running power, zero idle power and non-preemptive orders. Setup/changeovers, demand charges, real tariffs, staffing capacity, and live MES or utility integration are outside scope. Broken work's historical energy cost is carried separately from the new schedule and its load plot.
- Working edits are in memory. Input CSV round-trips base tables. Full-results JSON preserves the exact solved scenario input, including policy and dated overrides.
- CP-SAT remains optional and unverified in this environment. No official rules document or HACKATHON.md was supplied or found in the project, and online verification was unavailable. Verify eligibility, AI/reuse permission, solver and stack requirements, scoring weights, deadlines in IST, and submission deliverables with the organizer.
- Verify a clean dependency installation where package downloads are available. The current Windows environment already has the pinned packages. Public deployment and submission have not been authorized.
- Build the seven-slide deck from [PPT_CONTENT.md](../PPT_CONTENT.md), record the walkthrough and submit it through the event portal after final review. No presentation or video was generated.
