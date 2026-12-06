"""Pydantic models: the API contract for scale tickets."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Severity = Literal["block", "review"]


class ScaleTicket(BaseModel):
    ticket_id: str = Field(..., examples=["T00001"])
    truck_id: str = Field(..., examples=["TRK-073"])
    grower_id: str = Field(..., examples=["G058"])
    station: str = Field("SCALE-1", examples=["SCALE-1"])
    delivered_at: datetime
    gross_kg: float = Field(..., gt=0)
    tare_kg: float = Field(..., gt=0)
    net_kg: float
    sucrose_pct: float = Field(..., ge=0, le=100)


class RuleHit(BaseModel):
    rule_id: str
    severity: Severity
    message: str


class ValidationResult(BaseModel):
    ticket_id: str
    status: Literal["ok", "review", "blocked"]
    hits: list[RuleHit]
    postable: bool


class BatchRequest(BaseModel):
    tickets: list[ScaleTicket] = Field(..., min_length=1, max_length=5000)


class BatchSummary(BaseModel):
    total: int
    ok: int
    review: int
    blocked: int
    by_rule: dict[str, int]
    results: list[ValidationResult]
