from typing import Optional

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # extra="ignore": .env also holds variables only docker-compose reads (POSTGRES_PASSWORD, …).
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    cats_api_key: str
    cats_api_key_prev: Optional[str] = None

    # Optional multi-tenant API keys: CSV of "key:tenant" pairs. Keys not listed
    # here (e.g. cats_api_key / cats_api_key_prev) resolve to the "default" tenant.
    # Documented as CATS_API_KEYS; the bare API_KEYS spelling is also accepted.
    api_keys: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("CATS_API_KEYS", "API_KEYS"),
    )

    database_url: str
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_timeout: int = 30
    db_pool_recycle: int = 3600
    db_pool_pre_ping: bool = True

    redis_url: str
    redis_rate_limit_max: int = 30
    redis_rate_limit_window_seconds: int = 60
    redis_validator_ttl_seconds: int = 120

    audit_encryption_key: str
    audit_retention_days: int = 90

    spacy_model: str = "it_core_news_lg"
    nlp_gaming_min_tokens: int = 10

    # Domain-provenance popularity corroboration: path to a local Tranco-format
    # "rank,domain" CSV (https://tranco-list.eu, refreshed periodically offline
    # — never fetched live during scoring). Missing/unreadable file degrades to
    # the pre-existing behaviour (corroboration never fires), same pattern as
    # the optional SBERT coherence backend.
    domain_popularity_path: str = "data/tranco_top1m.csv"

    # Sentiment backend for the volatility signal: "textblob" (default, light)
    # or "bert" (requires requirements-bert.txt; falls back to textblob if the
    # transformers model is unavailable).
    sentiment_backend: str = "textblob"
    sentiment_model: str = "neuraly/bert-base-italian-cased-sentiment"

    # Coherence backend: "ner" (default, spaCy NER + Jaccard) or "sbert"
    # (requires requirements-sbert.txt; falls back to "ner" if the
    # sentence-transformers model is unavailable).
    coherence_backend: str = "ner"
    coherence_model: str = "paraphrase-multilingual-MiniLM-L12-v2"

    # Optional path to a calibrated weights file (see cats.calibration);
    # falls back to the static per-source-type estimates when unset.
    # Documented as CATS_WEIGHTS_FILE; the bare WEIGHTS_FILE spelling is also
    # accepted.
    weights_file: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("CATS_WEIGHTS_FILE", "WEIGHTS_FILE"),
    )

    # Minimum message count for an evaluation to count as sufficiently
    # evidenced (risk register R5): below it the result is flagged
    # `requires_review` and `evidence.sufficient=false`. Scores and bands are
    # NOT changed (that would need recalibration). Documented as
    # CATS_MIN_EVIDENCE_MESSAGES; the bare spelling is also accepted.
    min_evidence_messages: int = Field(
        default=3,
        validation_alias=AliasChoices("CATS_MIN_EVIDENCE_MESSAGES", "MIN_EVIDENCE_MESSAGES"),
    )

    # Age in days after which a feed's newest item makes the feed stale for
    # `cats.lite.score_feed`: discovery prefers a live feed, and a stale one
    # that is still scored is flagged `source.stale` and `requires_review`.
    # Scores and bands are NOT changed. 0 disables the check. Documented as
    # CATS_FEED_STALE_DAYS; the bare spelling is also accepted.
    feed_stale_days: float = Field(
        default=30,
        validation_alias=AliasChoices("CATS_FEED_STALE_DAYS", "FEED_STALE_DAYS"),
    )

    # Trust X-Forwarded-For / proxy headers for client-IP extraction (rate
    # limiting, audit). Off by default (threat model T3): only a proxy that
    # overwrites the header, like the bundled nginx, makes it trustworthy, and
    # docker-compose.yml enables it next to that nginx. Enabled without such a
    # proxy, any client can forge the IP recorded in the audit log and evade the
    # failed-authentication limiter.
    trust_proxy_headers: bool = False

    # Serve the interactive API docs (/docs, /redoc) and the OpenAPI schema
    # (/openapi.json). Off by default (threat model T8): they map the whole
    # attack surface for any visitor, and the public nginx proxies every path.
    # Turn on for local development. Documented as CATS_API_DOCS; the bare
    # API_DOCS spelling is also accepted.
    api_docs: bool = Field(
        default=False,
        validation_alias=AliasChoices("CATS_API_DOCS", "API_DOCS"),
    )

    environment: str = "production"
    log_level: str = "INFO"

    cors_origins: str = ""


settings = Settings()  # type: ignore[call-arg]  # values populated from env / .env
