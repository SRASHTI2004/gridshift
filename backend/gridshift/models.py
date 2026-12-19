"""Input data models for GridShift.

All times are integer minutes from the schedule origin (day 1, 00:00).
Rates are INR/kWh with at most 2 decimals; power is kW with at most 2 decimals.
These limits let every cost be computed as an exact integer (see COST_UNITS_PER_INR).
"""
from __future__ import annotations

from decimal import Decimal
from fractions import Fraction
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

DAY_MIN = 1440
# cost_units = kW*100 * (INR/kWh)*100 * minutes ; INR = cost_units / 600000
COST_UNITS_PER_INR = 600_000


def x100(value: float, what: str) -> int:
    """Exact conversion of a decimal with <=2 places to an integer x100."""
    d = Decimal(str(value)) * 100
    if d != d.to_integral_value():
        raise ValueError(f"{what} must have at most 2 decimal places (got {value})")
    return int(d)


class Downtime(BaseModel):
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    reason: str = ""

    @model_validator(mode="after")
    def _order(self):
        if self.end <= self.start:
            raise ValueError("downtime end must be after start")
        return self


class Machine(BaseModel):
    id: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=80)
    power_kw: float = Field(gt=0, le=100000)
    available_from: int = Field(default=0, ge=0)
    available_until: Optional[int] = None
    downtimes: list[Downtime] = Field(default_factory=list, max_length=100)

    @field_validator("power_kw")
    @classmethod
    def _p(cls, v):
        x100(v, "power_kw")
        return v


class Job(BaseModel):
    id: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=120)
    duration_min: int = Field(gt=0)
    eligible_machines: list[str] = Field(min_length=1, max_length=24)
    earliest_start: int = Field(default=0, ge=0)
    deadline: int = Field(gt=0)
    fixed_machine: Optional[str] = None
    fixed_start: Optional[int] = Field(default=None, ge=0)
    fixed_reason: str = ""
    urgent: bool = False

    @model_validator(mode="after")
    def _fixed(self):
        if (self.fixed_machine is None) != (self.fixed_start is None):
            raise ValueError(f"job {self.id}: fixed_machine and fixed_start must be given together")
        return self


class TariffPeriod(BaseModel):
    start_min: int = Field(ge=0, lt=DAY_MIN)
    end_min: int = Field(gt=0, le=DAY_MIN)
    rate_inr_kwh: float = Field(ge=0, le=1000)
    label: str = ""

    @field_validator("rate_inr_kwh")
    @classmethod
    def _r(cls, v):
        x100(v, "rate_inr_kwh")
        return v


class TariffOverride(BaseModel):
    start_min: int = Field(ge=0)
    end_min: int = Field(gt=0)
    rate_inr_kwh: float = Field(ge=0, le=1000)
    label: str = ""

    @field_validator("rate_inr_kwh")
    @classmethod
    def _r(cls, v):
        x100(v, "rate_inr_kwh")
        return v

    @model_validator(mode="after")
    def _o(self):
        if self.end_min <= self.start_min:
            raise ValueError("override end must be after start")
        return self


class Tariff(BaseModel):
    periods: list[TariffPeriod] = Field(min_length=1, max_length=96)
    overrides: list[TariffOverride] = Field(default_factory=list, max_length=256)

    @model_validator(mode="after")
    def _cover(self):
        ps = sorted(self.periods, key=lambda p: p.start_min)
        pos = 0
        for p in ps:
            if p.end_min <= p.start_min:
                raise ValueError("tariff period end must be after start")
            if p.start_min != pos:
                raise ValueError(f"tariff periods must tile 00:00-24:00 without gaps/overlap (problem near minute {pos})")
            pos = p.end_min
        if pos != DAY_MIN:
            raise ValueError("tariff periods must end at 24:00 (1440)")
        return self


class PowerCapChange(BaseModel):
    at_min: int = Field(ge=0)
    power_cap_kw: float = Field(gt=0, le=2_000_000)

    @field_validator("power_cap_kw")
    @classmethod
    def _cap(cls, v):
        x100(v, "power_cap_kw")
        return v


class Problem(BaseModel):
    name: str = "Untitled"
    description: str = ""
    simulated: bool = True
    horizon_min: int = Field(gt=0, le=14 * DAY_MIN)
    machines: list[Machine] = Field(min_length=1, max_length=24)
    jobs: list[Job] = Field(min_length=1, max_length=200)
    tariff: Tariff
    power_cap_kw: Optional[float] = Field(default=None, gt=0, le=2_000_000)
    power_cap_changes: list[PowerCapChange] = Field(default_factory=list, max_length=32)
    deadline_buffer_min: Literal[0, 30, 60, 120] = 0
    restrict_night: bool = False
    last_event_min: int = Field(default=0, ge=0)
    sunk_cost_units: int = Field(default=0, ge=0, le=10**20)

    @model_validator(mode="after")
    def _consistency(self):
        if self.last_event_min >= self.horizon_min:
            raise ValueError("last_event_min must be inside the horizon")
        times = [c.at_min for c in self.power_cap_changes]
        if times != sorted(set(times)) or any(t >= self.horizon_min for t in times):
            raise ValueError("power cap changes must have distinct, ascending times inside the horizon")
        mids = [m.id for m in self.machines]
        if len(set(mids)) != len(mids):
            raise ValueError("duplicate machine ids")
        jids = [j.id for j in self.jobs]
        if len(set(jids)) != len(jids):
            raise ValueError("duplicate job ids")
        ms = set(mids)
        for j in self.jobs:
            bad = [m for m in j.eligible_machines if m not in ms]
            if bad:
                raise ValueError(f"job {j.id}: unknown eligible machine(s) {bad}")
            if len(set(j.eligible_machines)) != len(j.eligible_machines):
                raise ValueError(f"job {j.id}: duplicate eligible machines")
            if j.deadline > self.horizon_min:
                raise ValueError(f"job {j.id}: deadline {j.deadline} is beyond horizon {self.horizon_min}")
            if j.fixed_machine is not None:
                if j.fixed_machine not in j.eligible_machines:
                    raise ValueError(f"job {j.id}: fixed machine {j.fixed_machine} is not eligible")
        for m in self.machines:
            if m.available_until is not None and m.available_until <= m.available_from:
                raise ValueError(f"machine {m.id}: available_until must exceed available_from")
        if self.power_cap_kw is not None:
            x100(self.power_cap_kw, "power_cap_kw")
        return self


class AssignmentIn(BaseModel):
    job_id: str
    machine_id: str
    start: int


def frac_inr(units: int) -> Fraction:
    return Fraction(units, COST_UNITS_PER_INR)
