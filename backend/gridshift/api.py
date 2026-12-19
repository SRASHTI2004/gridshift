"""FastAPI application: JSON API plus static hosting of the built-in frontend."""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from . import __version__, csvio, fixtures, optimizer, scenarios, service
from .explain import inr
from .grid import GridError, build_grid
from .models import AssignmentIn, Problem
from .validator import validate_schedule

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = Path(os.environ.get("GRIDSHIFT_FRONTEND", ROOT / "frontend"))
MAX_TIME_LIMIT = float(os.environ.get("GRIDSHIFT_MAX_TIME_LIMIT_S", "60"))
_gate = threading.Semaphore(int(os.environ.get("GRIDSHIFT_MAX_CONCURRENT_SOLVES", "2")))

app = FastAPI(title="GridShift API", version=__version__,
              description="Tariff-aware production scheduling. HACKDAY 2.0, IND03, team NeuralNova.")


class RequestSizeLimit:
    """Bound JSON buffering, including requests without a Content-Length header."""

    def __init__(self, app, limit=1_048_576):
        self.app = app
        self.limit = limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if len(body) > self.limit:
                await JSONResponse({"detail": "Request exceeds 1 MiB."}, status_code=413)(scope, receive, send)
                return
            if not message.get("more_body"):
                break

        async def buffered_receive():
            nonlocal body
            if body is not None:
                message = {"type": "http.request", "body": bytes(body), "more_body": False}
                body = None
                return message
            return await receive()

        await self.app(scope, buffered_receive, send)


app.add_middleware(RequestSizeLimit)


class SolveIn(BaseModel):
    problem: Problem
    time_limit_s: float = Field(default=15.0, gt=0)
    backend: Literal["auto", "highs", "cpsat"] = "auto"


class ValidateIn(BaseModel):
    problem: Problem
    assignments: list[AssignmentIn] = Field(max_length=200)
    require_complete: bool = True


class ScenarioIn(BaseModel):
    problem: Problem
    type: str
    params: dict = Field(default_factory=dict)
    prior: Optional[list[AssignmentIn]] = Field(default=None, max_length=200)
    time_limit_s: float = Field(default=15.0, gt=0)
    backend: Literal["auto", "highs", "cpsat"] = "auto"


class FlexIn(BaseModel):
    problem: Problem
    extensions_min: list[int] = Field(default_factory=lambda: [-120, -60, 0, 60, 120, 240, 480], max_length=12)
    time_limit_s: float = Field(default=6.0, gt=0)


class ResilienceIn(BaseModel):
    problem: Problem
    prior: list[AssignmentIn] = Field(default_factory=list, max_length=200)


class CsvImportIn(BaseModel):
    machines_csv: str
    jobs_csv: str
    tariff_csv: str
    downtimes_csv: str = ""
    horizon_min: int = 2880
    power_cap_kw: Optional[float] = None
    name: str = "Imported data"


class CsvExportIn(BaseModel):
    problem: Problem


class ScheduleCsvIn(BaseModel):
    entries: list[dict] = Field(max_length=200)


def _tl(v: float) -> float:
    return max(1.0, min(float(v), MAX_TIME_LIMIT))


def _guard(fn):
    if not _gate.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="Another optimization is running. Try again shortly.")
    try:
        return fn()
    except (GridError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    finally:
        _gate.release()


@app.get("/api/health")
def health():
    return {"status": "ok", "version": __version__, "solvers": optimizer.available_backends()}


@app.get("/api/fixtures")
def list_fixtures():
    return [{"id": k, "title": v[0]} for k, v in fixtures.FIXTURES.items()]


@app.get("/api/fixtures/{fid}")
def get_fixture(fid: str):
    if fid not in fixtures.FIXTURES:
        raise HTTPException(404, "Unknown fixture")
    return fixtures.get(fid).model_dump()


@app.post("/api/solve")
def solve(body: SolveIn):
    return _guard(lambda: service.run(body.problem, _tl(body.time_limit_s), body.backend))


@app.post("/api/validate")
def validate(body: ValidateIn):
    v = validate_schedule(body.problem, [a.model_dump() for a in body.assignments], body.require_complete)
    return {k: v[k] for k in ("valid", "checks", "cost_inr", "cost_units", "energy_kwh", "peak_kw", "scheduled_jobs", "total_jobs")}


@app.post("/api/scenarios/catalog")
def catalog(body: CsvExportIn):
    return scenarios.catalog(body.problem)


@app.post("/api/scenario")
def scenario(body: ScenarioIn):
    return _guard(lambda: scenarios.run_scenario(body.problem, body.type, body.params, [a.model_dump() for a in body.prior] if body.prior is not None else None, _tl(body.time_limit_s), body.backend))


@app.post("/api/flexibility")
def flexibility(body: FlexIn):
    def go():
        out = []
        for ext in sorted(set(body.extensions_min)):
            p = body.problem.model_copy(deep=True)
            for j in p.jobs:
                if j.fixed_machine is None:
                    j.deadline = max(1, min(j.deadline + ext, p.horizon_min))
            try:
                g = build_grid(p)
                r = optimizer.solve(g, _tl(min(5, body.time_limit_s)))
            except (GridError, ValueError) as exc:
                out.append({"extension_min": ext, "status": "ERROR", "message": str(exc), "cost_inr": None})
                continue
            cost = None
            if r["status"] in ("OPTIMAL", "FEASIBLE"):
                v = validate_schedule(p, r["assignments"], claimed_cost_units=r["objective_units"])
                cost = v["cost_inr"] if v["valid"] else None
                if not v["valid"]:
                    r["status"] = "ERROR"
            out.append({"extension_min": ext, "status": r["status"], "cost_inr": cost, "runtime_s": round(r["runtime_s"], 3)})
        return {"points": out, "note": "Each point is a separate solver run with every free job's deadline shifted by the given minutes."}
    return _guard(go)


@app.post("/api/resilience")
def resilience(body: ResilienceIn):
    def go():
        reference = (body.problem.deadline_buffer_min, body.problem.restrict_night)
        policies = [(b, reference[1]) for b in (0, 30, 60, 120)]
        policies.append((reference[0], not reference[1]))
        rows = []
        candidates = [[a.model_dump() for a in body.prior]] if body.prior else []
        for buffer, restricted in policies:
            p = body.problem.model_copy(update={"deadline_buffer_min": buffer, "restrict_night": restricted})
            row = {"buffer_min": buffer, "restrict_night": restricted, "reference": (buffer, restricted) == reference}
            try:
                r = service.run(p, _tl(5), with_diagnosis=False)
            except GridError as exc:
                rows.append({**row, "status": "ERROR", "message": str(exc), "metrics": None})
                continue
            chosen = r["comparison"]["recommended"]
            rows.append({**row, "status": r["optimized"]["solver"]["status"],
                         "metrics": r[chosen]["metrics"] if chosen else None})
            if chosen:
                candidates.append(r["recommended_schedule"])
        # A verified schedule from a tighter policy is also evidence under any looser policy it satisfies.
        # Rechecking incumbents prevents overstating the cost of flexibility at unequal search outcomes.
        for row in rows:
            if row["status"] not in ("FEASIBLE", "UNKNOWN"):
                continue
            p = body.problem.model_copy(update={
                "deadline_buffer_min": row["buffer_min"], "restrict_night": row["restrict_night"]
            })
            for candidate in candidates:
                v = validate_schedule(p, candidate)
                if v["valid"] and (row["metrics"] is None or v["cost_units"] < row["metrics"]["cost_units"]):
                    row["metrics"] = service._metrics(p, v, service._entries(p, v))
                    row["status"] = "FEASIBLE"
                    row["message"] = "Verified placement reused from another valid plan."
        ref = next(row["metrics"] for row in rows if row["reference"])
        for row in rows:
            row["delta_cost_inr"] = inr(row["metrics"]["cost_units"] - ref["cost_units"]) if ref and row["metrics"] else None
        return {"rows": rows}
    return _guard(go)


@app.post("/api/csv/import")
def csv_import(body: CsvImportIn):
    try:
        p = csvio.import_problem(body.machines_csv, body.jobs_csv, body.tariff_csv, body.downtimes_csv,
                                 body.horizon_min, body.power_cap_kw, body.name)
    except csvio.CsvError as exc:
        return JSONResponse(status_code=422, content={"detail": "CSV validation failed", "errors": exc.errors})
    return p.model_dump()


@app.post("/api/csv/export")
def csv_export(body: CsvExportIn):
    return csvio.export_problem(body.problem)


@app.post("/api/csv/schedule")
def csv_schedule(body: ScheduleCsvIn):
    return {"csv": csvio.schedule_csv(body.entries)}


@app.exception_handler(ValidationError)
async def _pyd(_, exc: ValidationError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


if FRONTEND.is_dir():
    @app.get("/")
    def index():
        return FileResponse(FRONTEND / "index.html")

    app.mount("/", StaticFiles(directory=str(FRONTEND)), name="static")
