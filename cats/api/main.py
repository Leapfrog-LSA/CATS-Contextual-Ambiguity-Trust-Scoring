import logging
import time
from contextlib import asynccontextmanager

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST

import cats
from cats.api.routes.evaluate import router as evaluate_router
from cats.audit.logger import purge_expired_audits
from cats.core.config import settings
from cats.core.db import AsyncSessionLocal
from cats.core.metrics import HTTP_LATENCY, HTTP_REQUESTS, render_latest
from cats.core.security import check_api_key_strength, init_redis
from cats.signals.coherence import init_nlp

# N-06: JSON structured logging. Use structlog-native processors + a filtering
# bound logger so level filtering works without a stdlib logging backend (the
# stdlib `filter_by_level` processor calls isEnabledFor(), which PrintLogger
# lacks, and would crash on every log call).
structlog.configure(
    processors=[
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.JSONRenderer(),
    ],
    wrapper_class=structlog.make_filtering_bound_logger(getattr(logging, settings.log_level.upper(), logging.INFO)),
    logger_factory=structlog.PrintLoggerFactory(),
    cache_logger_on_first_use=True,
)
logger = structlog.get_logger()


def init_nlp_or_degrade() -> None:
    """Load the spaCy model, degrading instead of blocking startup.

    A missing/broken model must not prevent the API from serving: NER coherence
    already returns a neutral zero-confidence value when `nlp` is None, and
    /health reports the state as "not_loaded" (WP 4.1 graceful degradation).
    """
    try:
        init_nlp(settings.spacy_model)  # N-01: singleton
    except Exception as exc:
        logger.warning("spacy_model_unavailable", model=settings.spacy_model, error=str(exc), mode="degraded")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("startup", env=settings.environment)
    check_api_key_strength()  # T7: before any connection is opened
    await init_redis()  # S-03
    init_nlp_or_degrade()

    # Q-03: max_instances=1 prevents overlapping purge jobs
    sched = AsyncIOScheduler()
    sched.add_job(_purge_job, "cron", hour=2, minute=0, max_instances=1, coalesce=True, misfire_grace_time=3600)
    sched.start()
    yield
    sched.shutdown()
    logger.info("shutdown")


async def _purge_job():
    async with AsyncSessionLocal() as db:
        await purge_expired_audits(db)


def docs_urls(enabled: bool) -> dict:
    """FastAPI keyword arguments that serve or hide the API docs and schema."""
    if enabled:
        return {"docs_url": "/docs", "redoc_url": "/redoc", "openapi_url": "/openapi.json"}
    return {"docs_url": None, "redoc_url": None, "openapi_url": None}


# The docs and the OpenAPI schema are opt-in (CATS_API_DOCS, threat model T8).
app = FastAPI(title="CATS API", version=cats.__version__, lifespan=lifespan, **docs_urls(settings.api_docs))

if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.include_router(evaluate_router, prefix="/v1/cats", tags=["cats"])


# N-07: Prometheus request metrics. Label by the matched route template (not the
# raw path) to keep label cardinality bounded.
@app.middleware("http")
async def _prometheus_middleware(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    route = request.scope.get("route")
    path = getattr(route, "path", None) or "unmatched"
    HTTP_REQUESTS.labels(request.method, path, response.status_code).inc()
    HTTP_LATENCY.labels(request.method, path).observe(time.perf_counter() - start)
    return response


# A-03: RFC 7807 Problem Details
@app.exception_handler(RequestValidationError)
async def _val_err(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={
            "type": "about:blank",
            "title": "Validation Error",
            "status": 422,
            # A validator's ValueError sits in errors()[...]["ctx"] and is not JSON serialisable.
            "detail": jsonable_encoder(exc.errors()),
            "instance": str(request.url),
        },
    )


@app.exception_handler(Exception)
async def _generic_err(request: Request, exc: Exception):
    logger.error("unhandled", error=str(exc), path=str(request.url))
    return JSONResponse(
        status_code=500,
        content={
            "type": "about:blank",
            "title": "Internal Server Error",
            "status": 500,
            "detail": "Unexpected error",
            "instance": str(request.url),
        },
    )


# Q-02: deep health check
@app.get("/health")
async def health():
    from cats.core.db import engine
    from cats.core.security import redis_client
    from cats.signals.coherence import nlp

    checks: dict = {"api": "ok"}
    # Exception details are logged, not returned: raw error strings can leak
    # DSNs/internal hostnames to any caller of an unauthenticated endpoint.
    try:
        await redis_client.ping()
        checks["redis"] = "ok"
    except Exception as e:
        logger.warning("health_check_failed", component="redis", error=str(e))
        checks["redis"] = "error"
    try:
        from sqlalchemy import text

        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            checks["database"] = "ok"
    except Exception as e:
        logger.warning("health_check_failed", component="database", error=str(e))
        checks["database"] = "error"
    checks["nlp"] = "ok" if nlp else "not_loaded"

    overall = "healthy" if all(v == "ok" for v in checks.values()) else "degraded"
    return {"status": overall, "checks": checks, "version": cats.__version__}


@app.get("/metrics")
async def metrics():
    return Response(render_latest(), media_type=CONTENT_TYPE_LATEST)
