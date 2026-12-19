"""Outcome Ledger: read-only predictions, resolutions and reliability by component.

Serves the live ledger while the live spine runs, and the committed seed otherwise. A live ledger
that cannot be read is a 503, never a quiet return to the seed. There is
no write route: only the harness records predictions and only the resolver records outcomes.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from src.live import runtime
from src.outcome_ledger import LedgerError, PredictionStore, reliability

router = APIRouter(prefix="/outcomes", tags=["outcomes"])


def _store() -> tuple[PredictionStore, str]:
    service = runtime.get_service()
    if service is not None and service.outcome_status["state"] != "NOT_RUNNING":
        if (live := service.outcomes) is None:
            raise HTTPException(503, f"outcome ledger unavailable: {service.outcome_status.get('reason', 'not open')}")
        return live, "live"
    if not runtime.OUTCOME_SEED.is_file():
        raise HTTPException(503, "outcome ledger unavailable: the committed seed is absent")
    try:
        return PredictionStore(runtime.OUTCOME_SEED), "seed"
    except LedgerError as error:
        raise HTTPException(503, f"outcome ledger unavailable: {error}") from None


@router.get("/ledger")
def ledger(resolved: bool | None = None, limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0)) -> dict:
    """Predictions in the order they were recorded, each with its resolution or null."""
    store, origin = _store()
    rows = [r for r in store.records() if resolved is None or r["resolved"] is resolved]
    return {"schema_version": "outcome-ledger/1", "origin": origin, "head": store.head, "total": len(rows),
            "items": rows[offset:offset + limit]}


@router.get("/reliability")
def by_component(by: Literal["model", "agent_architecture", "tool", "source"] = "model") -> dict:
    """Scores and calibration per component; a component with nothing resolved has null scores."""
    store, origin = _store()
    try:
        components = reliability(store.records(), by=by)
    except ValueError as error:  # synthetic and real predictions in one ledger
        raise HTTPException(409, str(error)) from None
    return {"schema_version": "outcome-reliability/1", "origin": origin, "head": store.head, "by": by,
            "components": components}
