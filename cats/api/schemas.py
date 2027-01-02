from datetime import timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator

from cats.pipeline.normalizer import is_blank
from cats.signals.domain_provenance import extract_host


class MessageSchema(BaseModel):
    timestamp: str = Field(..., description="ISO 8601 UTC (e.g. 2024-01-15T10:00:00Z)")
    text: str = Field(..., min_length=1, max_length=10_000)
    metadata: Optional[Dict[str, Any]] = None

    @field_validator("timestamp")
    @classmethod
    def validate_timestamp(cls, v: str) -> str:
        from datetime import datetime

        try:
            dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("timestamp must be ISO 8601 UTC")
        # The normaliser converts to UTC, which overflows next to year 1 or 9999.
        if dt.tzinfo is not None:
            try:
                dt.astimezone(timezone.utc)
            except OverflowError:
                raise ValueError("timestamp is out of range once converted to UTC")
        return v

    @field_validator("text")
    @classmethod
    def validate_text(cls, v: str) -> str:
        if is_blank(v):
            raise ValueError("text must not be blank")
        return v


class EvaluateRequest(BaseModel):
    source_id: str = Field(..., min_length=1, max_length=256)
    messages: List[MessageSchema] = Field(..., min_length=1, max_length=500)
    context: Optional[Dict[str, Any]] = None

    @field_validator("context")
    @classmethod
    def validate_context(cls, v: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if v is None:
            return v
        # source_type is used as a dict key; other scalars fall back to the default group.
        if isinstance(v.get("source_type"), (list, dict)):
            raise ValueError("context.source_type must be a string")
        # Same expression the route passes to the domain check.
        try:
            extract_host(str(v.get("url") or ""))
        except ValueError as exc:
            raise ValueError(f"context.url is not a valid URL: {exc}")
        return v


class EvaluateResponse(BaseModel):
    trace_id: str
    score: float
    band: str
    requires_review: bool
    signals: List[Dict[str, Any]]
    # Input-language assessment (risk R3): flags non-Italian input, which the
    # Italian-optimised NLP degrades on. Never affects the score.
    language: Optional[Dict[str, Any]] = None
    # Evidence summary (risk R5): message count vs the configured minimum;
    # insufficient evidence forces requires_review, never changes the score.
    evidence: Optional[Dict[str, Any]] = None
    # Popularity-table status: whether the local Tranco table is loaded and its
    # version file. Reporting only — never affects score, band or requires_review.
    domain_popularity: Optional[Dict[str, Any]] = None
    # Coherence backend actually used vs the configured one:
    # {configured, effective, fallback}; fallback is true when "sbert" is
    # configured but NER measured coherence. Reporting only: it never changes
    # the score, band or requires_review.
    coherence_backend: Optional[Dict[str, Any]] = None


class BatchEvaluateRequest(BaseModel):
    items: List[EvaluateRequest] = Field(..., min_length=1, max_length=50)


class BatchEvaluateResponse(BaseModel):
    count: int
    results: List[EvaluateResponse]


class ExplainResponse(BaseModel):
    trace_id: str
    explanation: Dict[str, Any]


class ContestRequest(BaseModel):
    reason: str = Field(..., min_length=10, max_length=2000)


class ContestResponse(BaseModel):
    contest_id: int
    status: str


class ContestResolveRequest(BaseModel):
    status: str = Field(..., pattern="^(upheld|rejected)$")
    response: str = Field(..., min_length=10, max_length=4000)


class ContestResolveResponse(BaseModel):
    contest_id: int
    status: str
    resolved_at: str


class StatsResponse(BaseModel):
    total_evaluations: int
    average_score: float
    band_distribution: Dict[str, int]


class HealthResponse(BaseModel):
    status: str
    checks: Dict[str, str]
    version: str
