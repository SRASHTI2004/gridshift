# CONTEXT: project state (updated 19 Dec 2026)

## State
Feature-complete for the hackathon scope. All automated tests pass. Real-browser verification and screenshots are still outstanding.

## Environment facts
- No internet access in the build sandbox: pip and npm downloads fail.
- `.venv` uses system site-packages (FastAPI 0.115.6, Uvicorn 0.34.0, Pydantic 2.14.4, SciPy 1.15.2, NumPy 2.2.4, pytest 8.3.4, httpx 0.28.1).
- `ortools` is not available, so the HiGHS backend is in use. The UI has no npm dependencies.
- Headless Edge renderer is blocked by the sandbox, and `node --test` hangs. Run test files directly.

## Work completed
| Milestone | Files |
|---|---|
| Engine and API | `backend/gridshift/{models,grid,baseline,optimizer,validator,service,explain,diagnose,scenarios,csvio,fixtures,api}.py` |
| Tests | `backend/tests/test_engine.py`, `backend/tests/test_api.py`, `frontend/tests/*.js` (+ `frontend/tests/data/*.json`, real API outputs) |
| UI | `frontend/index.html`, `styles.css`, `favicon.svg`, `js/{app,gantt,lib,api}.js` |
| Tooling | `start.cmd`, `requirements*.txt`, `pytest.ini`, `render.yaml`, `.github/workflows/ci.yml`, `.env.example`, `.gitignore`, `.dockerignore`, `scripts/*.py` |
| Docs | `README.md`, `ARCHITECTURE.md`, `ALGORITHM.md`, `TEST_REPORT.md`, `DEMO_SCRIPT.md`, `PPT_CONTENT.md`, `SUBMISSION_CHECKLIST.md`, `HANDOVER.md`, `docs/*.md` |

## Test results
pytest: 55 passed, 1 skipped. Frontend: 12/12 pass, and the syntax check passes. Benchmark: see `docs/BENCHMARK_RESULTS.md`.

## Known issues / remaining tasks
See `docs/CODEX_HANDOVER.md` → "Known issues" and "Highest-impact next steps".
