import asyncio
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import partial
from typing import List

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from cats.api.schemas import (
    BatchEvaluateRequest,
    BatchEvaluateResponse,
    ContestRequest,
    ContestResolveRequest,
    ContestResolveResponse,
    ContestResponse,
    EvaluateRequest,
    EvaluateResponse,
    ExplainResponse,
    StatsResponse,
)
from cats.audit.logger import log_contest, log_evaluation
from cats.core.config import settings
from cats.core.db import get_db
from cats.core.metrics import EVALUATIONS, TRUST_SCORE
from cats.core.models import Contest, TrustScore
from cats.core.security import api_key_bearer, get_client_ip, get_tenant
from cats.pipeline.language import detect_language
from cats.pipeline.normalizer import normalize_messages
from cats.scoring.engine import (
    ENGINE_VERSION,
    aggregate_score,
    apply_domain_penalty,
    coherence_backend_status,
    determine_band,
    evidence_summary,
    requires_human_review,
)
from cats.scoring.explainer import generate_explanation
from cats.scoring.weights import get_dynamic_weights
from cats.signals.coherence import compute_coherence
from cats.signals.domain_provenance import compute_domain_provenance, popularity_table_status
from cats.signals.gaming import compute_gaming
from cats.signals.silence import compute_silence
from cats.signals.types import Message, SignalResult
from cats.signals.volatility import compute_volatility

logger = structlog.get_logger()
router = APIRouter()

# spaCy's nlp() slows down sharply when several threads call it at once. In the
# 2026-09 load test the same 12 coherence calls took 1.0 s sequentially, 9.5 s on
# 4 threads and 15.5 s on 8, and throughput at 4 concurrent clients fell 7-10x
# (docs/load_test_2026-09.md). Coherence, the only signal that runs spaCy (or the
# optional SBERT model), therefore gets one dedicated thread shared by every
# request, so NLP work queues instead of contending. The other signals stay on the
# default pool. Scheduling only: the scores are unchanged.
_NLP_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="cats-nlp")


async def _compute_behavioural_signals(msgs: List[Message], source_type: str) -> List[SignalResult]:
    """The four behavioural signals for one source, computed off the event loop."""
    loop = asyncio.get_running_loop()
    results = await asyncio.gather(
        loop.run_in_executor(_NLP_EXECUTOR, compute_coherence, msgs),
        loop.run_in_executor(None, compute_volatility, msgs),
        loop.run_in_executor(None, partial(compute_silence, msgs, source_type)),
        loop.run_in_executor(None, compute_gaming, msgs),
    )
    return list(results)


async def _evaluate_item(item: EvaluateRequest, request: Request, db: AsyncSession) -> EvaluateResponse:
    """Run the 4-signal pipeline for one source and stage the result + audit row.

    Does not commit: the caller commits so /evaluate and /batch control the
    transaction boundary (a batch is all-or-nothing).
    """
    trace_id = str(uuid.uuid4())
    tenant_id = get_tenant(request)
    msgs = normalize_messages([m.model_dump() for m in item.messages])
    context = item.context or {}

    behavioural: list[SignalResult] = await _compute_behavioural_signals(msgs, context.get("source_type", "social"))
    weights = get_dynamic_weights(context)
    score = aggregate_score(behavioural, weights)

    # Domain-provenance is an asymmetric penalty, not a weighted signal (see
    # engine.apply_domain_penalty): computed from the source URL when supplied,
    # it only lowers the score for impersonation/clone domains. It is cheap
    # (pure string structure, no NLP), so it runs inline. Included in the
    # reported/stored signals only when a URL was actually assessed.
    domain = compute_domain_provenance(str(context.get("url") or ""))
    score = apply_domain_penalty(score, domain)
    signals: list[SignalResult] = behavioural + ([domain] if domain.confidence > 0 else [])
    # Popularity-table status: a reporting flag only (is the local Tranco table
    # loaded, which version). It never changes the score, the band or
    # requires_review, and it is not persisted on the TrustScore row.
    domain_popularity = popularity_table_status()

    band = determine_band(score)
    # Response-time guardrails (risk register R3/R5): both are flags — they
    # never change the score or band. Not persisted on the TrustScore row, so
    # /explain does not report them (documented in the risk register).
    language = detect_language(msgs)
    evidence = evidence_summary(behavioural, len(msgs), settings.min_evidence_messages)
    review = requires_human_review(score, band, signals, sufficient_evidence=bool(evidence["sufficient"]))

    EVALUATIONS.labels(band=band).inc()
    TRUST_SCORE.observe(score)

    db.add(
        TrustScore(
            tenant_id=tenant_id,
            trace_id=trace_id,
            source_id=item.source_id,
            score=score,
            band=band,
            signals={s.name: {"value": s.value, "confidence": s.confidence} for s in signals},
            weights=weights,
            context_data=context,
            engine_version=ENGINE_VERSION,
        )
    )
    await log_evaluation(
        db,
        trace_id,
        {"source_id": item.source_id, "score": score, "band": band},
        ip=get_client_ip(request),
        tenant_id=tenant_id,
    )

    return EvaluateResponse(
        trace_id=trace_id,
        score=score,
        band=band,
        requires_review=review,
        signals=[
            {"name": s.name, "value": s.value, "confidence": s.confidence, "metadata": s.metadata} for s in signals
        ],
        language=language.as_dict(),
        evidence=evidence,
        domain_popularity=domain_popularity,
        # Reporting only (not persisted, never changes score/band/review).
        coherence_backend=coherence_backend_status(signals, settings.coherence_backend),
    )


@router.post("/evaluate", response_model=EvaluateResponse, dependencies=[Depends(api_key_bearer)])
async def evaluate(req: EvaluateRequest, request: Request, db: AsyncSession = Depends(get_db)):
    result = await _evaluate_item(req, request, db)
    await db.commit()
    return result


@router.post("/batch", response_model=BatchEvaluateResponse, dependencies=[Depends(api_key_bearer)])
async def batch_evaluate(req: BatchEvaluateRequest, request: Request, db: AsyncSession = Depends(get_db)):
    # Sequential per item (signals within an item already run in parallel); a
    # single commit keeps the batch atomic.
    results = [await _evaluate_item(item, request, db) for item in req.items]
    await db.commit()
    return BatchEvaluateResponse(count=len(results), results=results)


@router.get("/explain/{trace_id}", response_model=ExplainResponse, dependencies=[Depends(api_key_bearer)])
async def explain(trace_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    r = await db.execute(
        select(TrustScore).where(TrustScore.trace_id == trace_id, TrustScore.tenant_id == get_tenant(request))
    )
    ts = r.scalars().first()
    if not ts:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Trace ID not found")
    sigs = [SignalResult(name=n, value=d["value"], confidence=d["confidence"]) for n, d in ts.signals.items()]
    explanation = generate_explanation(ts.score, ts.band, sigs, ts.weights)
    # Rows scored under an older aggregation engine cannot be faithfully
    # re-decomposed with current semantics (v1.3 changed signal polarity):
    # surface the mismatch instead of silently explaining a different score.
    if ts.engine_version != ENGINE_VERSION:
        explanation["engine_mismatch"] = {
            "scored_with": ts.engine_version or "pre-1.3",
            "explained_with": ENGINE_VERSION,
            "note": "Score was computed under a previous aggregation engine; "
            "the per-signal decomposition below uses current semantics and "
            "may not sum to the stored score. Re-evaluate for a faithful explanation.",
        }
    return ExplainResponse(trace_id=trace_id, explanation=explanation)


@router.post("/contest/{trace_id}", response_model=ContestResponse, dependencies=[Depends(api_key_bearer)])
async def contest(trace_id: str, body: ContestRequest, request: Request, db: AsyncSession = Depends(get_db)):
    tenant_id = get_tenant(request)
    r = await db.execute(select(TrustScore).where(TrustScore.trace_id == trace_id, TrustScore.tenant_id == tenant_id))
    if not r.scalars().first():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Trace ID not found")
    cid = await log_contest(db, trace_id, body.reason, tenant_id=tenant_id)  # D-02: returns cid
    await db.commit()
    return ContestResponse(contest_id=cid, status="pending")


@router.post(
    "/contest/{contest_id}/resolve",
    response_model=ContestResolveResponse,
    dependencies=[Depends(api_key_bearer)],
)
async def resolve_contest(
    contest_id: int, body: ContestResolveRequest, request: Request, db: AsyncSession = Depends(get_db)
):
    """Close a pending contest (GDPR Art. 22: the human decision on the appeal)."""
    tenant_id = get_tenant(request)
    # Row lock until commit: a concurrent resolve waits, then sees the closed status.
    r = await db.execute(
        select(Contest).where(Contest.id == contest_id, Contest.tenant_id == tenant_id).with_for_update()
    )
    c = r.scalars().first()
    if not c:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Contest not found")
    if c.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Contest already resolved ({c.status})")
    c.status = body.status
    c.response = body.response
    c.resolved_at = datetime.now(timezone.utc)
    await log_evaluation(
        db,
        c.trace_id,
        {"event": "contest_resolved", "contest_id": contest_id, "status": body.status},
        ip=get_client_ip(request),
        tenant_id=tenant_id,
    )
    await db.commit()
    return ContestResolveResponse(contest_id=contest_id, status=c.status, resolved_at=c.resolved_at.isoformat())


@router.post("/review/{trace_id}", dependencies=[Depends(api_key_bearer)])
async def review(trace_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    tenant_id = get_tenant(request)
    r = await db.execute(select(TrustScore).where(TrustScore.trace_id == trace_id, TrustScore.tenant_id == tenant_id))
    if not r.scalars().first():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Trace ID not found")
    await log_evaluation(
        db, trace_id, {"event": "human_review_requested"}, ip=get_client_ip(request), tenant_id=tenant_id
    )
    await db.commit()
    return {"message": "Review logged", "trace_id": trace_id}


@router.get("/stats", response_model=StatsResponse, dependencies=[Depends(api_key_bearer)])
async def stats(request: Request, db: AsyncSession = Depends(get_db)):
    tenant_id = get_tenant(request)
    total = await db.scalar(select(func.count(TrustScore.id)).where(TrustScore.tenant_id == tenant_id))
    avg = await db.scalar(select(func.avg(TrustScore.score)).where(TrustScore.tenant_id == tenant_id))
    bands_raw = await db.execute(
        select(TrustScore.band, func.count(TrustScore.id))
        .where(TrustScore.tenant_id == tenant_id)
        .group_by(TrustScore.band)
    )
    return StatsResponse(
        total_evaluations=total or 0,
        average_score=avg or 0.0,
        band_distribution={r[0]: r[1] for r in bands_raw.all()},
    )
