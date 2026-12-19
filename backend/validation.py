"""422 responses that never echo the request body."""
from __future__ import annotations

import json

from fastapi import Request, Response
from fastapi.exceptions import RequestValidationError


async def validation_error(_: Request, exc: RequestValidationError) -> Response:
    """FastAPI's default repeats the rejected input: it can leak a password, and it crashes (500) on
    a lone surrogate or NaN. Say where and why instead, as ASCII JSON."""
    detail = [{"type": e["type"], "loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
    return Response(json.dumps({"detail": detail}, default=str), status_code=422, media_type="application/json")
