"""FinSight coding-agent research environment and observer API.

Assembles the API: configures the app, adds CORS, and includes the routers from
``backend/routes``. The same :class:`MarketDataService` and analytics modules
that power the browser terminal back these endpoints, so logic is never
duplicated.

Run locally from the project root:

    uvicorn backend.main:app --reload
"""

from __future__ import annotations

import os
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

# Make the project root importable when launched via uvicorn from anywhere.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse

from backend.validation import validation_error
from backend.routes import (
    agent,
    analytics,
    assets,
    auth,
    backtest,
    context,
    dynamics,
    factors,
    fundamentals,
    forge,
    graph,
    health,
    intelligence,
    live,
    macro,
    market_data,
    ml,
    news,
    paper,
    portfolio,
    pricing,
    quote,
    regime,
    research,
    research_os,
    risk,
    risk_manager,
    strategy,
    tape,
    universe,
)
from src import config
from src.auth import db
from src.auth.db import init_db
from src.auth.security import verify_session
from src.utils.logging_utils import get_logger

logger = get_logger(__name__)

if config.SENTRY_DSN:
    try:
        import sentry_sdk

        sentry_sdk.init(
            dsn=config.SENTRY_DSN,
            environment=config.APP_ENV,
            release=f"finsight-alpha@{config.APP_VERSION}",
            traces_sample_rate=float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.1")),
            send_default_pii=False,
        )
        logger.info("Sentry error reporting configured.")
    except ImportError:
        logger.error("SENTRY_DSN is set but sentry-sdk is not installed.")


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    config.validate_runtime_config()
    init_db()
    logger.info("Metadata database initialized and production configuration validated.")
    # The live spine runs only when `python -m finsight live` sets FINSIGHT_LIVE.
    from src.live import runtime as live_runtime

    await live_runtime.start_from_env()
    yield
    await live_runtime.stop()


app = FastAPI(
    title=config.APP_NAME,
    description=(
        "Point-in-time finance environment and evaluation substrate for coding agents."
    ),
    version=config.APP_VERSION,
    lifespan=_lifespan,
)


app.add_exception_handler(RequestValidationError, validation_error)


@app.exception_handler(Exception)
async def _unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
    """Emit a correlation id to structured platform logs without leaking internals."""
    error_id = uuid.uuid4().hex
    logger.exception(
        "Unhandled request error id=%s method=%s path=%s",
        error_id,
        request.method,
        request.url.path,
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "error_id": error_id},
    )


# Paths reachable WITHOUT a session (login flow, health probes, login page).
_PUBLIC_PATHS = {"/login", "/health", "/health/ready", "/favicon.ico"}
_PUBLIC_PREFIXES = ("/auth/",)


@app.middleware("http")
async def _auth_gate(request: Request, call_next):
    """Require a valid session for everything except the public paths above."""
    path = request.url.path
    if (
        request.method == "OPTIONS"
        or path in _PUBLIC_PATHS
        or any(path.startswith(p) for p in _PUBLIC_PREFIXES)
    ):
        return await call_next(request)

    user_id = verify_session(request.cookies.get("fs_session"))
    if user_id:
        principal = db.resolve_principal(
            user_id, request.headers.get("x-finsight-organization")
        )
        if principal is None:
            return JSONResponse(
                {"detail": "Organization access denied."}, status_code=403
            )
        request.state.user_id = principal.user_id
        request.state.organization_id = principal.organization_id
        request.state.role = principal.role
        return await call_next(request)

    # Not authenticated: send browsers to the login page, APIs a 401.
    accept = request.headers.get("accept", "")
    if "text/html" in accept:
        return RedirectResponse(url="/login", status_code=303)
    return JSONResponse({"detail": "Authentication required."}, status_code=401)


# CORS: allow browser frontends to call the API. Added after the auth gate so it
# wraps it: a 401 or 403 from the gate then carries CORS headers, and a
# cross-origin page can read "sign in" instead of seeing a network failure.
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Accept", "X-FinSight-Organization", "X-FinSight-Paper-Owner"],
)


# Register routers.
from backend.routes import data_organ
app.include_router(data_organ.router)
from backend.routes import factor_evidence
app.include_router(factor_evidence.router)
from backend.routes import regimes as regimes_routes
app.include_router(regimes_routes.router)
app.include_router(auth.router)
app.include_router(health.router)
app.include_router(assets.router)
app.include_router(market_data.router)
app.include_router(universe.router)
app.include_router(macro.router)
app.include_router(analytics.router)
app.include_router(graph.router)
app.include_router(quote.router)
app.include_router(research.router)
app.include_router(research_os.router)
app.include_router(pricing.router)
app.include_router(risk.router)
app.include_router(risk_manager.router)
app.include_router(news.router)
app.include_router(portfolio.router)
app.include_router(backtest.router)
app.include_router(context.router)
app.include_router(dynamics.router)
app.include_router(intelligence.router)
app.include_router(factors.router)
app.include_router(strategy.router)
app.include_router(fundamentals.router)
app.include_router(forge.router)
app.include_router(agent.router)
app.include_router(regime.router)
app.include_router(tape.router)
app.include_router(ml.router)
app.include_router(paper.router)
app.include_router(live.router)
from backend.routes import truth as truth_routes
app.include_router(truth_routes.router)
from backend.routes import geo_graph
app.include_router(geo_graph.router)
from backend.routes import world_forks
app.include_router(world_forks.router)


# The NEW front-end (frontend-v2 / FinSight Terminal) is the primary UI.
# FRONTEND_URL can override the production web project for custom domains.
FRONTEND_URL = os.getenv(
    "FRONTEND_URL",
    "https://finsight-alpha-web.vercel.app",
).rstrip("/")


@app.get("/terminal", include_in_schema=False)
def terminal() -> RedirectResponse:
    # The legacy terminal is retired; old links land on the Model Observatory.
    return RedirectResponse(url=f"{FRONTEND_URL}/observatory", status_code=307)


@app.get("/risk", include_in_schema=False)
def risk_page() -> RedirectResponse:
    return RedirectResponse(url=f"{FRONTEND_URL}/risk", status_code=307)


@app.get("/login", include_in_schema=False)
def login_page() -> RedirectResponse:
    return RedirectResponse(url=f"{FRONTEND_URL}/login", status_code=307)


@app.get("/", tags=["system"])
def root() -> RedirectResponse:
    """Hand browsers to the FinSight Terminal front-end."""
    return RedirectResponse(url=FRONTEND_URL, status_code=307)

from backend.routes import outcomes as outcomes_routes
app.include_router(outcomes_routes.router)
