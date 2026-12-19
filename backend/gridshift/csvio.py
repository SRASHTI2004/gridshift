"""CSV import/export with row-level validation. Times are integer minutes from day-1 00:00."""
from __future__ import annotations

import csv
import io
from typing import Optional

from pydantic import ValidationError

from .models import Problem

MAX_BYTES = 1_000_000
MAX_ROWS = 500

HEADERS = {
    "machines": ["id", "name", "power_kw", "available_from", "available_until"],
    "downtimes": ["machine_id", "start", "end", "reason"],
    "jobs": ["id", "name", "duration_min", "eligible_machines", "earliest_start", "deadline", "fixed_machine", "fixed_start"],
    "tariff": ["start_min", "end_min", "rate_inr_kwh", "label"],
}


class CsvError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors[:5]))
        self.errors = errors


def _rows(kind: str, text: str, required: bool, errors: list[str]) -> list[dict]:
    text = (text or "").lstrip("\ufeff")
    if len(text.encode("utf-8")) > MAX_BYTES:
        errors.append(f"{kind}.csv: file larger than {MAX_BYTES} bytes")
        return []
    if not text.strip():
        if required:
            errors.append(f"{kind}.csv: file is empty")
        return []
    reader = csv.DictReader(io.StringIO(text))
    need = {"machines": ["id", "name", "power_kw"], "downtimes": HEADERS["downtimes"][:3],
            "jobs": ["id", "name", "duration_min", "eligible_machines", "deadline"],
            "tariff": HEADERS["tariff"][:3]}[kind]
    got = [h.strip() for h in (reader.fieldnames or [])]
    miss = [h for h in need if h not in got]
    if miss:
        errors.append(f"{kind}.csv: missing column(s) {', '.join(miss)} (found: {', '.join(got) or 'none'})")
        return []
    rows = []
    for i, r in enumerate(reader, start=2):
        if len(rows) >= MAX_ROWS:
            errors.append(f"{kind}.csv: more than {MAX_ROWS} rows")
            break
        if None in r:
            errors.append(f"{kind}.csv line {i}: too many columns")
            continue
        r = {(k or "").strip(): (v or "").strip() for k, v in r.items()}
        if not any(r.values()):
            continue
        r["_line"] = i
        rows.append(r)
    return rows


def _num(kind, r, key, errors, cast=int, optional=False, default=None):
    v = r.get(key, "")
    if v == "":
        if optional:
            return default
        errors.append(f"{kind}.csv line {r['_line']}: '{key}' is required")
        return None
    try:
        return cast(v)
    except ValueError:
        errors.append(f"{kind}.csv line {r['_line']}: '{key}' must be {'an integer' if cast is int else 'a number'} (got '{v}')")
        return None


def import_problem(machines_csv: str, jobs_csv: str, tariff_csv: str, downtimes_csv: str = "",
                   horizon_min: int = 2880, power_cap_kw: Optional[float] = None, name: str = "Imported data") -> Problem:
    errors: list[str] = []
    m_rows = _rows("machines", machines_csv, True, errors)
    j_rows = _rows("jobs", jobs_csv, True, errors)
    t_rows = _rows("tariff", tariff_csv, True, errors)
    d_rows = _rows("downtimes", downtimes_csv, False, errors)
    machines, jobs, periods = {}, [], []
    for r in m_rows:
        pw = _num("machines", r, "power_kw", errors, float)
        af = _num("machines", r, "available_from", errors, int, True, 0)
        au = _num("machines", r, "available_until", errors, int, True, None)
        machines[r["id"]] = {"id": r["id"], "name": r["name"], "power_kw": pw, "available_from": af, "available_until": au, "downtimes": []}
    for r in d_rows:
        s, e = _num("downtimes", r, "start", errors), _num("downtimes", r, "end", errors)
        mid = r.get("machine_id", "")
        if mid not in machines:
            errors.append(f"downtimes.csv line {r['_line']}: unknown machine '{mid}'")
        elif s is not None and e is not None:
            machines[mid]["downtimes"].append({"start": s, "end": e, "reason": r.get("reason", "")})
    for r in j_rows:
        d = _num("jobs", r, "duration_min", errors)
        es = _num("jobs", r, "earliest_start", errors, int, True, 0)
        dl = _num("jobs", r, "deadline", errors)
        fs = _num("jobs", r, "fixed_start", errors, int, True, None)
        elig = [x.strip() for x in r["eligible_machines"].replace("|", ";").split(";") if x.strip()]
        jobs.append({"id": r["id"], "name": r["name"], "duration_min": d, "eligible_machines": elig, "earliest_start": es,
                     "deadline": dl, "fixed_machine": r.get("fixed_machine") or None, "fixed_start": fs, "_line": r["_line"]})
    for r in t_rows:
        s, e = _num("tariff", r, "start_min", errors), _num("tariff", r, "end_min", errors)
        rate = _num("tariff", r, "rate_inr_kwh", errors, float)
        periods.append({"start_min": s, "end_min": e, "rate_inr_kwh": rate, "label": r.get("label", "")})
    if errors:
        raise CsvError(errors)
    # per-row model validation for precise messages
    from .models import Job, Machine, TariffPeriod
    for m in machines.values():
        try:
            Machine(**m)
        except ValidationError as exc:
            errors.append(f"machines.csv ({m['id']}): " + _msg(exc))
    for j in jobs:
        line = j.pop("_line")
        try:
            Job(**j)
        except ValidationError as exc:
            errors.append(f"jobs.csv line {line} ({j['id']}): " + _msg(exc))
    for p in periods:
        try:
            TariffPeriod(**p)
        except ValidationError as exc:
            errors.append(f"tariff.csv ({p['label'] or p['start_min']}): " + _msg(exc))
    if errors:
        raise CsvError(errors)
    try:
        return Problem(name=name, description="Imported from CSV. Treat as user-supplied data.", simulated=False,
                       horizon_min=horizon_min, machines=list(machines.values()), jobs=jobs,
                       tariff={"periods": periods}, power_cap_kw=power_cap_kw)
    except ValidationError as exc:
        raise CsvError([_msg(exc)])


def _msg(exc: ValidationError) -> str:
    return "; ".join(f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" if e["loc"] else e["msg"] for e in exc.errors()[:3])


def _write(headers, rows) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(headers)
    w.writerows(rows)
    return buf.getvalue()


def export_problem(p: Problem) -> dict:
    return {
        "machines_csv": _write(HEADERS["machines"], [[m.id, m.name, m.power_kw, m.available_from, "" if m.available_until is None else m.available_until] for m in p.machines]),
        "downtimes_csv": _write(HEADERS["downtimes"], [[m.id, d.start, d.end, d.reason] for m in p.machines for d in m.downtimes]),
        "jobs_csv": _write(HEADERS["jobs"], [[j.id, j.name, j.duration_min, ";".join(j.eligible_machines), j.earliest_start, j.deadline,
                                              j.fixed_machine or "", "" if j.fixed_start is None else j.fixed_start] for j in p.jobs]),
        "tariff_csv": _write(HEADERS["tariff"], [[t.start_min, t.end_min, t.rate_inr_kwh, t.label] for t in p.tariff.periods]),
    }


def schedule_csv(entries: list[dict]) -> str:
    cols = ["job_id", "name", "machine_id", "start_min", "end_min", "energy_kwh", "cost_inr", "avg_rate_inr_kwh", "deadline_min", "slack_min"]
    return _write(cols, [[e["job_id"], e["name"], e["machine_id"], e["start"], e["end"], e["energy_kwh"], e["cost_inr"], e["avg_rate"], e["deadline"], e["slack_min"]] for e in entries])
