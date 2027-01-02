# CATS API Reference

Base URL: `https://your-domain/v1/cats`  
Authentication: `Authorization: Bearer <API_KEY>`

**Multi-tenancy:** each API key maps to a tenant (configured server-side via
`CATS_API_KEYS`; unlisted keys use the `default` tenant). Evaluations are stored
per tenant and reads (`/explain`, `/contest`, `/review`, `/stats`) only return
that tenant's data — a trace from another tenant returns `404`.

**API keys:** every configured key (`CATS_API_KEY`, `CATS_API_KEY_PREV`, each
`CATS_API_KEYS` entry) must be at least 32 characters, ASCII only. With
`ENVIRONMENT=production`, the default, the API refuses to start otherwise and
names the offending variable, never the key. Other environments only log
`api_key_weak` (too short) or `api_key_non_ascii`. Generate a key with
`python -c "import secrets; print(secrets.token_urlsafe(32))"`.

**Rotating the main key** without downtime:

1. Generate a new key.
2. Set `CATS_API_KEY_PREV` to the current key and `CATS_API_KEY` to the new
   one, then restart. Both keys are accepted.
3. Move every client to the new key.
4. Clear `CATS_API_KEY_PREV` and restart. The old key stops working.

A tenant key in `CATS_API_KEYS` has no second slot. To rotate it, add the new
key for the same tenant, move the client, then remove the old pair.

**Interactive docs:** `/docs`, `/redoc` and the OpenAPI schema
(`/openapi.json`) are served only when `CATS_API_DOCS=true`. They are off by
default because they map the whole API surface for any visitor. Turn them on
for local development.

---

## POST /evaluate

Compute the trust score for a source.

**Request**
```json
{
  "source_id": "twitter:account_handle",
  "messages": [
    { "timestamp": "2026-01-01T10:00:00Z", "text": "..." },
    { "timestamp": "2026-01-01T14:00:00Z", "text": "..." }
  ],
  "context": { "source_type": "social" }
}
```

| Field | Type | Required | Notes |
|---|---|---|---|
| `source_id` | string | ✅ | 1–256 chars |
| `messages` | array | ✅ | 1–500 messages |
| `messages[].timestamp` | string | ✅ | ISO 8601; a value without offset (or a bare date) is accepted and read as UTC. An unparseable value, or one out of range once converted to UTC (next to year 1 or 9999), is a `422` |
| `messages[].text` | string | ✅ | 1–10 000 chars; text made only of whitespace, invisible format (Unicode `Cf`, e.g. U+200B) or control (`Cc`) characters is a `422` |
| `messages[].metadata` | object | ❌ | Free-form |
| `context.source_type` | string | ❌ | `social` or `news`; affects weights. An array or object is a `422` |
| `context.url` | string | ❌ | Source URL; enables the [domain-provenance penalty](architecture.md#domain-provenance-penalty-engine-14) and adds a `domain_provenance` entry to `signals` when the URL was assessed. A URL that cannot be parsed (e.g. `http://[abc`) is a `422` |

Size, rate and error behaviour for every endpoint: [Limits and errors](#limits-and-errors).

**Response 200**
```json
{
  "trace_id": "550e8400-e29b-41d4-a716-446655440000",
  "score": 72.4,
  "band": "medium_high",
  "requires_review": false,
  "signals": [
    { "name": "coherence", "value": 68.2, "confidence": 0.8, "metadata": {"pairs": 5, "backend": "ner"} },
    { "name": "volatility", "value": 41.0, "confidence": 0.6, "metadata": {"threshold": 0.3} },
    { "name": "silence",    "value": 20.0, "confidence": 0.7, "metadata": {"threshold_h": 96.0, "source_type": "social"} },
    { "name": "gaming",     "value": 15.3, "confidence": 0.9, "metadata": {"token_count": 420} }
  ],
  "language": { "detected": "italian", "confidence": 0.85, "marker_ratio": 0.23, "latin_script_ratio": 1.0 },
  "evidence": { "messages": 12, "min_messages": 3, "sufficient": true, "mean_signal_confidence": 0.75 },
  "coherence_backend": { "configured": "ner", "effective": "ner", "fallback": false },
  "domain_popularity": { "loaded": false, "entries": null, "version": null }
}
```

Two response-time guardrail blocks (both **flags**: they never change `score`
or `band`, and they are not persisted — `/explain` does not report them):

- **`language`** (risk R3) — the NLP stack is Italian-optimised;
  `detected: "other"` means the input does not look Italian and signal quality
  is degraded. Values: `italian` / `other` / `unknown` (insufficient text).
- **`evidence`** (risk R5) — message count vs the configured
  `CATS_MIN_EVIDENCE_MESSAGES` (default 3). Below the minimum,
  `sufficient: false` and `requires_review` is forced `true`: with a
  near-empty history the negative-polarity signals cannot fire, so the raw
  score alone can look deceptively high. With a single message it can be very high: `coherence`
  returns 100 at zero confidence (`metadata.reason: insufficient_messages`),
  which can lift the score into the `high` band. When `sufficient` is `false`,
  treat `score` and `band` as not informative. The score itself is not
  penalised yet: that is a signal change, deferred to the next recalibration
  cycle (risk R5).

**`coherence_backend`** — the configured coherence backend
(`COHERENCE_BACKEND`), the one that actually measured coherence (`effective`,
from the coherence signal's `metadata.backend`; `null` when coherence was not
measured) and `fallback`. `fallback: true` means `sbert` was configured but
coherence was measured with NER (SBERT unavailable or failed), so the score is
not comparable with an SBERT install; fix with
`pip install -r requirements-sbert.txt`. Reporting only: it never changes
`score` or `band`, does not set `requires_review`, and is not persisted.

`requires_review` is `true` when any of these holds:

- evidence is insufficient (`evidence.sufficient: false`, above);
- a signal is degraded, i.e. could not be measured and fell back to a
  placeholder (`metadata.reason: nlp_unavailable`, e.g. `coherence` without the
  spaCy model);
- the band is `low` or `very_low`;
- any signal has confidence below 0.3 and the score is under 50.

A third block, **`domain_popularity`**, reports the local Tranco popularity
table used by the domain-provenance penalty: `loaded` (bool), `entries` (row
count, `null` when not loaded) and `version` (`list_id` / `list_date` /
`downloaded_at` from the hand-written `.meta.json` file next to the table, or
`null`). It is a reporting flag only: it never changes `score`, `band` or
`requires_review`, and it is not persisted, so `/explain` does not report it.
For what a missing table changes, see *Domain-provenance penalty* in
[`docs/architecture.md`](architecture.md).

---

## POST /batch

Evaluate multiple sources in a single request. Each item has the same shape as
the `/evaluate` body. All items are scored and persisted atomically (one
transaction); each result carries its own `trace_id`.

**Request**
```json
{
  "items": [
    { "source_id": "twitter:a", "messages": [ ... ], "context": { "source_type": "social" } },
    { "source_id": "news:b",    "messages": [ ... ], "context": { "source_type": "news" } }
  ]
}
```

| Field | Type | Required | Notes |
|---|---|---|---|
| `items` | array | ✅ | 1–50 evaluation items, each validated like an `/evaluate` body |

The whole request body must also fit the proxy's 2 MB cap (see
[Limits and errors](#limits-and-errors)). Fifty items at the per-item maximum
would be far larger than that, so for big histories send fewer items per call.

**Response 200**
```json
{
  "count": 2,
  "results": [
    { "trace_id": "...", "score": 72.4, "band": "medium_high", "requires_review": false, "signals": [...], "language": {...}, "evidence": {...}, "domain_popularity": {...} },
    { "trace_id": "...", "score": 41.0, "band": "medium",      "requires_review": true,  "signals": [...], "language": {...}, "evidence": {...} }
  ]
}
```

Each item has the same shape as an `/evaluate` response, including the
`language` and `evidence` guardrail blocks, `coherence_backend` and the `domain_popularity` flag.

---

## GET /explain/{trace_id}

GDPR Art. 14/22 — explainability endpoint.

**Response 200**
```json
{
  "trace_id": "550e8400-...",
  "explanation": {
    "trust_score": 72.4,
    "band": "medium_high",
    "signals": [
      {"signal": "coherence", "value": 71.2, "polarity": "positive", "reliability_value": 71.2,
       "weight": 0.35, "contribution": 24.92, "score_share_pct": 41.0,
       "confidence": 0.8, "metadata": {"pairs": 5}}
    ],
    "primary_driver": "coherence",
    "methodology": "Weighted aggregation of 4 behavioural signals on a common reliability axis (negative-polarity signals inverted as 100 - value); score_share_pct is each signal's share of the weighted score. Domain-provenance, when present, is applied afterwards as an asymmetric penalty (see domain_penalty).",
    "disclaimer": "Scores are ordinal rankings of source reliability patterns..."
  }
}
```

`contribution` and `score_share_pct` are computed on the reliability axis:
`reliability_value` equals `value` for a `positive`-polarity signal
(`coherence`) and `100 - value` for a `negative` one (`volatility`, `silence`,
`gaming`). `score_share_pct` is each signal's share of the weighted score (a
linear-model attribution), and `primary_driver` is the signal that contributed
the most — both surface *why* a source got its score. `primary_driver` is the
largest contribution, not a verdict on the source.

`cats.lite.score`, the `cats score` CLI and the MCP tools add two optional,
presentation-only fields to their explanation (the score, band and signal
values are unchanged):

- **`observable: false`** on the `silence` entry of `signals`, when the
  observed history spans no more than the silence threshold (96 h) or has
  fewer than two messages: `silence` cannot fire on such a window, so its 0
  is missing evidence, not quiet behaviour. The key is absent otherwise.
- **`driver_note`** — when `primary_driver` is an unobservable or
  zero-confidence signal: the largest contribution then comes from missing
  evidence. `cats.lite.compare_feeds` / `compare_sources` rows carry the
  matching `silence_observable` (`false`, `true`, or `null` if unknown).

`GET /explain/{trace_id}` does **not** report `observable` or `driver_note`:
it rebuilds the signals from the stored value/confidence only, and the
observed history span is not persisted.

Two optional blocks can appear in `explanation`:

- **`domain_penalty`** — only when a URL was assessed (`context.url`). Fields:
  `domain_red_flag_score`, `penalty_weight`, `penalty_applied`, `confidence`,
  `metadata`, `note`. The penalty is subtracted after the weighted mean and
  only ever lowers the score.
- **`engine_mismatch`** — only when the trace was scored under an older
  aggregation engine. Fields: `scored_with`, `explained_with`, `note`. The
  per-signal decomposition then uses current semantics and may not sum to the
  stored score; re-evaluate for a faithful explanation.

---

## POST /contest/{trace_id}

GDPR Art. 22 — contest an automated decision.

**Request**
```json
{ "reason": "The source was temporarily inactive due to..." }
```
`reason`: 10–2000 chars.

**Response 200**
```json
{ "contest_id": 42, "status": "pending" }
```

---

## POST /contest/{contest_id}/resolve

Close a pending contest (the human decision on a GDPR Art. 22 appeal).
Tenant-scoped; resolving an already-resolved contest returns **409**.

**Request**
```json
{ "status": "upheld", "response": "Re-evaluated with fresh messages; band corrected." }
```
`status` must be `upheld` or `rejected`; `response`: 10–4000 chars.

**Response 200**
```json
{ "contest_id": 42, "status": "upheld", "resolved_at": "2026-07-05T12:00:00+00:00" }
```

---

## POST /review/{trace_id}

Request a human review of an evaluation. No request body. Tenant-scoped: an
unknown trace, or one from another tenant, returns **404**. Writes a
`human_review_requested` audit event.

**Response 200**
```json
{ "message": "Review logged", "trace_id": "550e8400-..." }
```

---

## GET /stats

Aggregate statistics across all evaluations.

---

## GET /health

Served at the app root (`/health`), not under `/v1/cats`; no authentication.
Deep health check — returns status of API, Redis, PostgreSQL, NLP model.

**Response 200**
```json
{
  "status": "healthy",
  "checks": { "api": "ok", "redis": "ok", "database": "ok", "nlp": "ok" },
  "version": "1.12.0"
}
```

`status` is `degraded` when any check is not `ok`: `redis`/`database` report
`error` (details are logged, not returned), and `nlp` reports `not_loaded` when
the spaCy model is missing.

---

## GET /metrics

Served at the app root (`/metrics`), not under `/v1/cats`.

Prometheus exposition format (`text/plain`). Includes HTTP request
count/latency (labelled by route template), `cats_evaluations_total` by band,
and a `cats_trust_score` histogram.

With several uvicorn workers, every scrape returns the sum over all of them.
The Docker image sets `PROMETHEUS_MULTIPROC_DIR`, which switches
prometheus_client to its multiprocess mode. In that mode the default
`process_*` and `python_*` metrics are not exported.

The app serves it **without authentication**, so the bundled nginx proxy does
**not** serve it: a request for `/metrics` through the public entry point gets
`403`. Scrape the app directly on the internal network instead, at
`http://app:8000/metrics` in the bundled `docker-compose.yml`. The app port is
exposed only to the compose network, never published on the host.

Do not replace the `deny all` with an allow-list of private ranges such as
`172.16.0.0/12`. Behind Docker's userland proxy, an external client can reach
nginx with the bridge gateway (`172.x.0.1`) as its source address, so such a
rule would open `/metrics` to everyone. To serve it through nginx for one
scraper, allow that scraper's IP explicitly (see the comment in
`deploy/nginx.conf`).

---

## Limits and errors

These are enforced by the request schemas (`cats/api/schemas.py`), the auth
layer (`cats/core/security.py`) and the bundled proxy (`deploy/nginx.conf`).

**Request size**

| Limit | Value | Where | On violation |
|---|---|---|---|
| Request body | 2 MB | nginx `client_max_body_size` | `413` |
| `source_id` | 1–256 chars | schema | `422` |
| `messages` per evaluation | 1–500 | schema | `422` |
| `messages[].text` | 1–10 000 chars, not only whitespace or invisible characters | schema | `422` |
| `messages[].timestamp` | ISO 8601, in range once converted to UTC | schema | `422` |
| `context.source_type` | not an array or object | schema | `422` |
| `context.url` | parseable URL | schema | `422` |
| `items` per `/batch` | 1–50 | schema | `422` |
| Contest `reason` | 10–2000 chars | schema | `422` |
| Resolve `response` | 10–4000 chars | schema | `422` |

The 2 MB body cap is set only in nginx. The app itself does not cap the body,
which is one more reason never to publish the app port directly.

nginx waits up to **120 s** for the app's answer (`proxy_read_timeout`), then
returns `504`. That covers one request at the body cap, about 2 M characters
or 50–80 s of NLP work ([`load_test_2026-09.md`](load_test_2026-09.md)). A
large request queued behind others on the same worker can still exceed it.

**Rate limits** (both answer `429`)

| Layer | Limit | Keyed by |
|---|---|---|
| nginx | 30 requests/min, burst 10 | client IP |
| app (Redis sliding window) | `REDIS_RATE_LIMIT_MAX` requests per `REDIS_RATE_LIMIT_WINDOW_SECONDS` (default 30 per 60 s) | API key (hashed); failed authentications separately by client IP |

The app's failed-authentication limit does not stop key guessing. Over the
limit, an invalid key gets `429` instead of `401`, but every key is still
verified: a correct one is accepted even from an IP that is over that limit.
The app does not block the IP, because that would also lock out legitimate
clients behind the same proxy or shared network. Requests with no Bearer
credentials are not counted. Against guessing, rely on long random keys;
nginx's per-IP limit also slows a single address.

**Status codes**

| Code | When |
|---|---|
| `401` | Missing or invalid API key |
| `404` | Unknown `trace_id` or contest, or one that belongs to another tenant |
| `409` | Resolving a contest that is already resolved |
| `413` | Body over 2 MB (from nginx, before the app sees it) |
| `422` | Schema validation failed. The body is an RFC 7807 problem document, whose `detail` lists the failing fields |
| `429` | Rate limit exceeded (nginx or app) |
| `500` | Unexpected error. RFC 7807 body with a generic `detail`; the cause is only logged server-side |
| `504` | The app did not answer within nginx's 120 s `proxy_read_timeout` |

---

## Score Bands

| Score | Band | Recommended action |
|---|---|---|
| 80–100 | `high` | Lower review priority; still cross-check key claims |
| 60–79  | `medium_high` | Cross-validate key claims |
| 40–59  | `medium` | Human review recommended |
| 20–39  | `low` | Human review required |
| 0–19   | `very_low` | Do not use without validation |

> **Note**: scores are ordinal rankings, not absolute probabilities (WP 4.3).

---

## Library: scoring from a feed

Everything above is the FastAPI deployment. For research, notebooks or quick
evaluation, `cats.lite` runs the same signal pipeline with no database, Redis
or API key — see the module docstring for `score(messages, ...)`.

`score_feed(url)` goes one step further: given just a source's URL, it fetches
its RSS/Atom feed and scores it directly, without building the `messages` list
by hand.

```python
from cats.lite import score_feed

result = score_feed("https://example-news-outlet.it", source_type="news")
print(result["trust_score"], result["band"])
print(result["source"])  # feed_url, message count, time span, how it was found
```

If `url` is not itself a feed, `score_feed` tries autodiscovery in order:
1. the page's `<link rel="alternate" type="application/rss+xml|atom+xml">` tags,
2. well-known paths (`/feed`, `/rss`, `/feed.xml`, `/rss.xml`, `/atom.xml`, `/index.xml`, `/rss/`),
3. feed index pages: when a well-known path answers with an HTML page (a
   site's "RSS" directory, e.g. `corriere.it/rss/`), its feed-looking
   `<a href>` links (`.xml`/`.rss`/`.atom`, or ending in `/rss`, `/feed`,
   `/atom`), in page order, at most 5 per page. `source.discovery` is
   `feed_index`.

A feed whose newest item is older than `CATS_FEED_STALE_DAYS` (default 30;
`stale_after_days=` per call, `0` disables) is **stale**: `silence` only
measures gaps between items, so an abandoned feed does not look silent and
would be scored as if it were current. A discovered stale feed is kept only as
a fallback while discovery looks for a live one. If it is still the one
scored (or `url` is itself a stale feed), `source.stale` is `true` and
`requires_human_review` is forced on, with review reason
`stale feed (newest item YYYY-MM-DD)`. Score and band are unchanged.

`FeedNotFoundError` is raised if the host answers but no feed is found;
`FeedFetchError` if the host (and every candidate path) is unreachable.
`UnsafeURLError` is raised if `url` is not http(s), or if it (or a redirect
from it) resolves to a loopback, private or link-local address (threat model
T9); pass `allow_private=True` for deliberate local use. As
with `score()`, `ValueError` is raised if the feed yields zero usable
messages after normalisation. The domain-provenance penalty (see
[architecture.md](architecture.md#domain-provenance-penalty-engine-14)) is
applied against the source `url`, not the feed URL.

`score_feed` accepts an injectable `client: httpx.Client` — useful for tests,
or to reuse a client with custom headers/proxies across calls — plus
`max_messages`, `timeout`, and any `score()` keyword argument
(`weights`, `explain`, `load_nlp`, …).
