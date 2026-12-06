"""FastAPI app for Service 1. Run: uvicorn lsk_ops.validator.app:app --port 8001"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import Depends, Query

from lsk_ops.common import create_app
from lsk_ops.security import require_auth
from lsk_ops.validator import repository
from lsk_ops.validator.rules import validate_many
from lsk_ops.validator.schemas import BatchRequest, BatchSummary, ScaleTicket, ValidationResult


@asynccontextmanager
async def lifespan(_app):
    repository.seed_if_empty()
    yield


app = create_app(
    "lsk-validator",
    "Service 1 - validates cane weighbridge tickets against SOP-WB-001 before grower payment.",
    lifespan=lifespan,
)
_quotas: dict[str, float] = {}


def quotas() -> dict[str, float]:
    if not _quotas:
        _quotas.update(repository.load_quotas_kg())
    return _quotas


@app.post("/tickets/validate", response_model=ValidationResult, tags=["tickets"])
def validate_ticket(ticket: ScaleTicket, _: dict = Depends(require_auth)) -> ValidationResult:
    """Validate one ticket. Quota is checked against this ticket alone (no season history)."""
    return validate_many([ticket], {})[0]


@app.post("/tickets/validate-batch", response_model=BatchSummary, tags=["tickets"])
def validate_batch(body: BatchRequest, _: dict = Depends(require_auth)) -> dict:
    return repository.to_summary(validate_many(body.tickets, quotas()))


@app.get("/tickets/exceptions/summary", tags=["reports"])
def exceptions_summary(_: dict = Depends(require_auth)) -> dict:
    return repository.exception_summary()


@app.get("/tickets/exceptions", tags=["reports"])
def exceptions(limit: int = Query(50, ge=1, le=500), _: dict = Depends(require_auth)) -> list[dict]:
    return repository.list_exceptions(limit)
