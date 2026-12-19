# Deployment

**Status: not deployed.** Nothing has been published or pushed.

## Local (Windows)
`.\start.cmd`. `PORT` defaults to 8050, and the server binds to 127.0.0.1.

## Render (prepared, not executed)
`render.yaml` defines a free-plan Python web service:
- build: `pip install -r requirements.txt`
- start: `uvicorn gridshift.api:app --app-dir backend --host 0.0.0.0 --port $PORT`
- health check: `GET /api/health`

Steps for the owner: push to a private GitHub repo → in Render, choose New ▸ Blueprint → select the repo. Free instances have limited CPU, so the blueprint sets `GRIDSHIFT_MAX_TIME_LIMIT_S=15` and one concurrent solve.

## Configuration
See `.env.example`. There are no secrets. Variables: `PORT`, `GRIDSHIFT_MAX_TIME_LIMIT_S`, `GRIDSHIFT_MAX_CONCURRENT_SOLVES`, `GRIDSHIFT_SOLVER`, `GRIDSHIFT_FRONTEND`.

## CI
`.github/workflows/ci.yml` runs pytest, the frontend syntax check and tests, and the benchmark on Ubuntu with Python 3.12 and Node 20. It has not run, because nothing was pushed.

## Security notes
- No authentication. It is intended as a single-user tool or demo; add auth before exposing it publicly with real plant data.
- Inputs are validated by Pydantic. CSV import is limited to 1 MB and 500 rows per file. Model size, solve time and concurrency are capped. All user strings are HTML-escaped in the UI.
- `.dockerignore` and `.gitignore` exclude both virtual environments, caches, the browser profile and `.env`.

The Render blueprint uses one active solve, a 15-second search target per main solve, a lower sparse-matrix coverage cap and HiGHS. It accepts anonymous requests and returns 429 when the solve slot is busy. Confirm current hosting terms and peak memory on the chosen instance before publishing. All public startup and health checks remain owner actions.
