# CATS Architecture

## Pipeline Overview

```
Client (HTTPS + API key)
    │
nginx (TLS 1.3 when enabled — template in deploy/nginx.conf, not enabled by default · rate 30 req/min per IP)
    │
FastAPI (async, Python 3.15 in the image; >=3.11 supported)
    │
    ├─ POST /v1/cats/evaluate
    │       │
    │       ├─ Phase 1: normalize_messages()    validate · sort UTC · dedup
    │       ├─ Phase 2: compute_coherence()     spaCy NER + Jaccard similarity
    │       ├─ Phase 3: compute_volatility()    TextBlob sentiment spike detection
    │       ├─ Phase 4: compute_silence()       temporal gap analysis
    │       ├─ Phase 5: compute_gaming()        TTR + burst + repetition
    │       ├─ Phase 6: get_dynamic_weights()   context-aware weight selection
    │       ├─ Phase 7: aggregate_score()       weighted mean
    │       ├─ Phase 7b: apply_domain_penalty() − 0.6 × domain_red_flag (if context.url)
    │       ├─ Phase 8: determine_band()        score → ordinal band
    │       └─ Phase 9: log_evaluation()        AES-256-GCM audit log
    │
    ├─ POST /v1/cats/batch
    ├─ GET  /v1/cats/explain/{trace_id}  GDPR Art.14/22
    ├─ POST /v1/cats/contest/{trace_id}  GDPR Art.22
    ├─ POST /v1/cats/contest/{contest_id}/resolve
    ├─ POST /v1/cats/review/{trace_id}
    ├─ GET  /v1/cats/stats
    ├─ GET  /health
    └─ GET  /metrics
                │              │
            Redis 7         PostgreSQL 16
        (rate limiting)   (trust_scores, audit_logs, contests)
                          + APScheduler nightly purge (GDPR Art.5)
```

## Signal Details

### Coherence
- Extracts named entities (PER, ORG, GPE, LOC) via spaCy `it_core_news_lg`
- Computes Jaccard similarity between consecutive messages
- Score = average overlap × 100
- Optional backend: SBERT cosine similarity (`COHERENCE_BACKEND=sbert`),
  falling back to NER when unavailable
- Without the spaCy model: neutral 50 at confidence 0 (`metadata.reason:
  nlp_unavailable`), flagged degraded, forces human review

### Volatility
- TextBlob polarity per message with Italian negation correction
- Counts spikes where |Δsentiment| > 0.3 between consecutive messages
  (retuned from 0.4 — 2026-08-26, `docs/volatility_retune_2026-08.md` — a
  threshold sweep found 0.4 was locally the worst choice on both calibration
  splits; changing this value alters signal semantics and requires
  recalibration)
- Score = (spikes / pairs) × 100

### Silence
- Sorts message timestamps; computes inter-message gaps in hours
- Anomaly = gap > threshold (`signals/silence.py:SOURCE_TYPE_THRESHOLDS`, per
  source type; currently 96 h for every type — retuned from 72 h 2026-08-26,
  `docs/silence_retune_2026-08.md`, where rho plateaus — changing a value
  alters signal semantics and requires recalibration)
- Score = (anomalies / gaps) × 100

### Gaming
- **TTR** (Type-Token Ratio): vocabulary diversity
- **Repetition**: max bigram frequency normalised over 10
- **Burst**: fraction of intervals < avg/3 (posting bursts)
- **Vocab diversity**: inverse uniqueness for long texts — computed and
  returned (`vocab_score`) but **excluded from `value`**: above the 50-token
  floor it is mathematically identical to TTR (both are `1 - unique/total`),
  which silently double-weighted TTR until fixed 2026-08-26 (see
  `docs/signal_diagnosis_2026-07.md` and `docs/gaming_redesign_2026-08.md`)
- Score = mean of 3 sub-scores (repetition, TTR, burst) × 100

## Weight Matrix

| Source type | coherence | volatility | silence | gaming |
|---|---|---|---|---|
| `social` | 0.25 | **0.30** | 0.20 | 0.25 |
| `news` | **0.35** | 0.20 | 0.25 | 0.20 |
| default | 0.30 | 0.25 | 0.25 | 0.20 |

## Signal Polarity & Scoring (design decision)

The four signals **do not share a common polarity**:

| Signal | Direction | Higher value means |
|---|---|---|
| coherence | positive | more consistent → *more* reliable |
| volatility | **negative** | more tone swings → *less* reliable |
| silence | **negative** | more anomalous gaps → *less* reliable |
| gaming | **negative** | more manipulation signs → *less* reliable |

**Decision (v1.3.0): `aggregate_score` inverts the negative-polarity signals
(`100 − value` for volatility/silence/gaming) before the weighted mean.** Every
term enters the average as a *reliability contribution*, weights stay
non-negative and interpretable as importances, and `/explain` reports both the
raw `value` and the inverted `reliability_value` per signal
(`cats.scoring.engine.NEGATIVE_POLARITY` / `reliability_value`).

History of this decision:

- **≤ v1.2.x** the engine was a plain non-negative weighted mean that treated
  every signal as "higher = better" — a documented placeholder (WP 4.1). The
  July 2026 calibration runs on real data
  ([calibration_findings_2026-07.md](calibration_findings_2026-07.md)) showed
  the defect was not theoretical: silence — the one informative signal, and
  semantically "higher = worse" — entered the average backwards, so the
  calibrated weights ranked a documented disinformation source **highest** in
  the holdout (Spearman −0.42). The identical calibration with inverted
  negative signals reached holdout Spearman +0.32 and 90% band agreement
  within one band, motivating the change.
- The alternative (**signed weights**) was rejected: it makes the weight
  simplex unbounded, the GA search space larger, and the explanation surface
  ("negative importance") harder to read than an explicit polarity table.

Consequences: scores produced from v1.3.0 onwards are **not comparable** with
scores from earlier versions, and weights calibrated under the old engine are
invalid — recalibrate (see [calibration.md](calibration.md)). The static
matrix above remains an unvalidated starting point: **always calibrate before
relying on scores.**

### Domain-provenance penalty (ENGINE 1.4)

The four behavioural signals read a source's *messages* and are structurally
blind to infrastructure impersonation — clone domains (`spiegel.ltd`,
`bild.pics`) whose content is plausible but whose *domain* is the deception.
A source that publishes on a regular cadence defeats `silence`, the only
strongly informative behavioural signal ([signal_research_2026-07.md](signal_research_2026-07.md)).

**Decision (ENGINE 1.4): domain-provenance is applied as an *asymmetric
penalty*, not a fifth weighted signal.** After the behavioural weighted mean,
`apply_domain_penalty` subtracts `0.6 × domain_red_flag_score` (clamped at 0),
where the red-flag score (0–100) comes from general domain structure only
(rare/cheap TLDs, free-hosting subdomains, edit distance to a fixed brand list —
never the labelled disinfo set). It is computed only when the source URL is
supplied (`context["url"]` / `cats.lite.score(url=…)`), so it is backward
compatible.

Why a penalty and not a weighted signal: a symmetric weighted term would treat a
clean domain (red-flag 0) as maximally reliable and *raise* its score — but most
fake-news lives on ordinary domains scoring 0, so that would wrongly inflate the
low tail. The penalty only ever lowers scores, for impersonation/clone domains.
Coefficient `0.6` validated on the 06-Jul-2026 future holdout: pairwise
concordance **0.755 → 0.775** with every correction landing on a low-reliability
clone (reproduce via `research/validate_domain_penalty.py`). The four calibrated
behavioural weights are unchanged. Scores of sources evaluated with a
red-flagged URL are not comparable with ENGINE 1.3 scores (`/explain` flags the
mismatch). Re-run on the current (August 2026) calibrated weights after the
gaming/volatility/silence fixes: **0.750 → 0.762** — same mechanism, smaller
starting point (see the fix write-ups linked from the README).

**Popularity corroboration (August 2026).** A domain already flagged by one of
the structural rules above that is *also* absent from the [Tranco](https://tranco-list.eu)
top-1M popularity ranking gets a further +15 to its red-flag score —
corroboration only, never a standalone trigger: 24% of legitimate sources in
`data/Fonti_OSINT.csv` (government subdomains, regional open-data portals,
niche outlets) have no Tranco rank at all, so "unranked" alone would mislabel
real institutional sources. The popularity table (`data/tranco_top1m.csv`,
`make tranco-download`) is not committed and degrades cleanly when absent,
same pattern as the optional SBERT coherence backend. See
`cats/signals/domain_provenance.py` for the implementation and
`tests/unit/test_domain_provenance.py::TestPopularityCorroboration` for the
safety property that it cannot introduce a new false positive on a
previously-clean domain.

**List maintenance (September 2026).** A false-positive audit of the TLD/brand
lists against the full 5 275-source `data/Fonti_OSINT.csv` catalogue
(`docs/domain_provenance_maintenance_2026-09.md`) found and fixed two real
precision gaps: four `SUSPICIOUS_TLDS` entries (`co`, `in`, `me`, `ws`) are
genuine national ccTLDs (Colombia, India, Montenegro, Samoa) with substantial
legitimate use, moved to `AMBIGUOUS_CCTLDS` and gated behind the same
Tranco-unranked check as the corroboration bonus above rather than firing on
TLD alone; and the fixed edit-distance-2 typosquat window was tightened to
distance-1 for brands of 7 characters or fewer, since short brands (`ansa.it`)
have many more within-distance-2 neighbours by chance. `MAJOR_BRANDS` also
gained 7 real Doppelganger targets missed by the original extraction
(`nd-aktuell.de`, `rbc.ua`, `obozrevatel.com`, `delfi.lt/.lv/.ee`, `lsm.lv`).
The `DOMAIN_PENALTY_WEIGHT` coefficient (0.6) was swept 0.0–2.0 and found
sign-stable on a wide plateau (0.3–2.0 all give identical concordance) — no
change made. One tradeoff worth knowing: the ccTLD fix's contribution to
concordance (the `co`-family catch) now depends on the Tranco table being
present, whereas before it fired unconditionally — without
`data/tranco_top1m.csv` the future-holdout concordance for domain-provenance's
one remaining fired case is 0.750 (vs. 0.762 with it); `make tranco-download`
is a manual step, not run automatically anywhere in this repo today.

**List maintenance (December 2026).** An audit against a 7 466-source
catalogue exempted seven real organisations from the typosquat flag by exact
host (`KNOWN_LOOKALIKES`), and government zones and subdomains of ranked
outlets from the ambiguous-ccTLD flag. Clone recall and the future holdout
are unchanged (`docs/domain_provenance_maintenance_2026-12.md`).

### Response-time guardrails (risk register R3/R5)

Two blocks accompany every evaluation (`/evaluate` response and `cats.lite`
result), plus a degraded-signal check. All are **flags**: they never change the score or the band —
penalising the score itself would change scoring semantics and require the
recalibration cycle. Neither is persisted, so `/explain` does not report them.

- **`language`** (`cats/pipeline/language.py`) — Latin-script check plus an
  Italian function-word ratio (marker set curated against English/French/
  Spanish collisions; 205/205 correct on the July 2026 snapshot registries).
  `detected: "other"` means the Italian-optimised NLP stack is scoring foreign
  text and signal quality is degraded; explanations carry a `language_warning`.
- **`evidence`** (`engine.evidence_summary`) — message count vs
  `CATS_MIN_EVIDENCE_MESSAGES` (default 3). Below the minimum the
  negative-polarity signals cannot fire (0 inverts to a perfect reliability
  contribution), so a near-empty history can aggregate deceptively high;
  `sufficient: false` therefore forces `requires_review`.
- **Degraded signals** (`engine.degraded_signals`) — a signal that fell back to a
  placeholder instead of being measured (coherence with `metadata.reason:
  nlp_unavailable`, i.e. no spaCy model) forces `requires_review`. `cats.lite`
  lists it in `degraded_signals`; `/evaluate` shows it via the signal's
  `metadata.reason`.
- **Silence observability** (`signals.silence.silence_observable`) — presentation
  only: `cats.lite` explanations mark `silence` `observable: false` when the
  history spans <= 96 h or has < 2 messages, and add a `driver_note` when the
  primary driver (largest contribution) is unobserved or zero-confidence. The
  span is not persisted, so `/explain` does not report it.
- **Coherence backend** (`engine.coherence_backend_status`) —
  `coherence_backend: {configured, effective, fallback}` in `cats.lite`
  results, `compare_feeds` rows, the CLI (text warning and `--json`), the MCP
  tools and the `/evaluate` and `/batch` responses. `fallback` is `true` only
  when `COHERENCE_BACKEND=sbert` is configured but coherence was measured with
  NER (SBERT unavailable or failed at inference); `cats.lite` explanations
  then carry a `coherence_backend_warning`. Reporting only: it does not force
  `requires_review` and is not a degraded signal. Not persisted, so `/explain`
  does not report it. Known limit: when SBERT is configured but unavailable
  *and* coherence was not measured at all (fewer than 2 messages, or no spaCy
  model), the coherence result carries only `metadata.reason`, so `effective`
  is `null` and `fallback` is `false`; covering that case would require a
  change to `cats/signals/coherence.py`.

A third block, **`domain_popularity`** (`domain_provenance.popularity_table_status`),
reports whether the local Tranco popularity table (`data/tranco_top1m.csv`,
`settings.domain_popularity_path`) is loaded: `{loaded, entries, version}`, where
`version` holds `list_id` / `list_date` / `downloaded_at` read as free-form
strings from a hand-written file next to the table (same name, `.meta.json`
suffix, git-ignored) and is `null` when that file is missing or malformed or the
table is not loaded. It is a reporting flag only: it does not change the score,
the band or `requires_review`, it is not persisted on the `TrustScore` row, and
it is not a risk-register item. It is present on every `cats.lite` result and
`/evaluate` (and `/batch`) response, so the first call in a process loads the
table once even when no URL is scored. For what a missing table changes, see
the ccTLD tradeoff paragraph in *Domain-provenance penalty* above.

## Security Design

| Control | Implementation |
|---|---|
| API authentication | `Authorization: Bearer <key>` with dual-key rotation |
| Rate limiting | Redis sliding-window Lua script, 30 req/min per API key; failed auth attempts counted per client IP (429 over the limit; not a lockout, a correct key is still accepted) |
| Audit storage | AES-256-GCM encrypted JSONB in PostgreSQL |
| IP extraction | Safe `X-Forwarded-For` parsing (first IP only); the bundled nginx **overwrites** the header with the real client address, so clients cannot forge the audited IP. The header is honoured only when `TRUST_PROXY_HEADERS=true` (default off; enabled in `docker-compose.yml` behind the bundled nginx), otherwise the socket peer address is used |
| Data retention | Nightly APScheduler job; distributed lock via Redis |
| Container | Non-root user (`USER cats`); the filesystem is not mounted read-only (the app writes to `/tmp/cats-prometheus`) |

## Processes and sizing

The image runs `WEB_CONCURRENCY` uvicorn workers: 1 by default in the
`Dockerfile`, 2 in `docker-compose.yml`.

- Each worker loads the spaCy model, about 1.1 GB of RAM, and runs coherence on
  one NLP thread. More workers add throughput for concurrent clients, not
  speed for a single request ([`load_test_2026-09.md`](load_test_2026-09.md)).
- Shared state lives outside the workers. Rate limits are in Redis, and the
  nightly purge, scheduled in every worker, runs once under a Redis lock.
- `/metrics` sums every worker through prometheus_client's multiprocess mode
  (`PROMETHEUS_MULTIPROC_DIR`, emptied at container start).
- nginx waits up to 120 s for an answer (`proxy_read_timeout`), enough for one
  request at the 2 MB body cap.
