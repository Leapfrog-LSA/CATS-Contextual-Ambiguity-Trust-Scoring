# CATS — Technical Documentation (Annex IV / Art. 11)

> **Regulation (EU) 2024/1689, Annex IV** — technical documentation referred to
> in Article 11(1). Section headings below follow Annex IV points 1–9.
>
> ⚠️ **Not legal advice.** Pre-filled from the current CATS implementation;
> `TODO` markers flag content requiring provider decisions or empirical data.
> Applicable only if CATS is classified high-risk (see
> [`classification.md`](classification.md)).

| Field | Value |
|---|---|
| System name | CATS — Contextual Ambiguity & Trust Scoring |
| Version covered | 1.12.0 (see [`../../CHANGELOG.md`](../../CHANGELOG.md)) |
| Provider | TODO (legal entity, address, contact) |
| Document owner | TODO |
| Last updated | TODO |

---

## 1. General description of the AI system

**Intended purpose.** CATS produces an **ordinal reliability score (0–100) for
an OSINT *source*** based on the behavioural patterns of its messages over time.
It answers *"how reliable is this source, in this context, right now"* — it is
**not** a fact-checker and does not assess the truth of individual claims.

**What it is *not* / intended-use limits.**
- Scores are **ordinal rankings, not probabilities** (WP 4.3).
- **Not suitable as the sole basis for autonomous decisions** — human oversight
  is required. The `requires_review` flag marks results for review (§3); the
  software does not block their downstream use.
- Optimised for **Italian** (`it_core_news_lg`); other languages degrade.
  Non-Italian input is flagged, not rejected or rescored.

**Deployers / users.** TODO (must align with [`classification.md`](classification.md)).

**System form.** Software only, in two surfaces sharing the same signal code:

- a REST API (FastAPI), deployed behind nginx (TLS 1.3 template in
  `deploy/nginx.conf`, not enabled by default), with PostgreSQL 16 (results and
  audit) and Redis 7 (rate limiting); the container runs as non-root;
- the `cats.lite` Python library, also used by the `cats` command line and the
  `cats-mcp` MCP server. This path has no API-key authentication, rate limiting,
  database or audit log.

**Interface (high-level).**
- `POST /v1/cats/evaluate` — score one source from its messages
- `POST /v1/cats/batch` — up to 50 sources at once
- `GET  /v1/cats/explain/{trace_id}` — per-signal breakdown (transparency)
- `POST /v1/cats/contest/{trace_id}` — human contest of a result
- `POST /v1/cats/contest/{contest_id}/resolve` — close a contest as `upheld` or
  `rejected`, with a written response (the stored score is not changed)
- `POST /v1/cats/review/{trace_id}` — log a request for human review
- `GET  /v1/cats/stats`, `GET /health`, `GET /metrics`
- Library: `score`, `score_feed`, `compare_feeds` (`cats/lite.py`)
- CLI: `cats score`, `cats compare` (`cats/cli.py`)
- MCP tools (stdio): `score_source`, `score_messages`, `compare_sources` (at
  most 10 URLs), `explain_bands` (`cats/mcp_server.py`)

**Feed retrieval.** `score_feed` and the tools built on it fetch caller-supplied
URLs (the REST API does not fetch them). Only `http`/`https` is accepted; hosts
resolving to a non-public address are refused, and redirects are re-checked
(`cats/core/url_guard.py`, SSRF protection). Redirects are capped at 5 and the
response body at 5 MiB. A library caller can lift the address check
(`allow_private=True`). DNS rebinding between the check and the fetch is not
prevented.

See [`../api.md`](../api.md) for the full REST reference.

---

## 2. Detailed description of elements and development process

**Pipeline (9 phases, plus the domain penalty as 7b).** Ingest → normalise →
four signal extractors → weighted aggregation → domain-provenance penalty →
banding → explanation/audit (audit: REST API only). See
[`../architecture.md`](../architecture.md).

**The four signals.**

| Signal | Measures | Method | Code |
|---|---|---|---|
| Coherence | Entity/argument consistency across messages | spaCy NER + Jaccard, optional Sentence-BERT | `cats/signals/coherence.py` |
| Volatility | Abrupt tone changes | TextBlob, optional BERT sentiment, spike detection | `cats/signals/volatility.py`, `sentiment.py` |
| Silence | Anomalous publishing gaps | Gaps above a threshold, currently 96 h for every source type | `cats/signals/silence.py` |
| Gaming | Algorithmic-manipulation signs | Repetition + TTR + burst | `cats/signals/gaming.py` |

**Aggregation & banding.** Weighted mean of the four signals on a common
reliability axis: `coherence` enters as is (higher = more reliable), while
`volatility`, `silence` and `gaming` are inverted (`100 − value`) because higher
means less reliable (`cats/scoring/engine.py`, weight matrix in
`cats/scoring/weights.py`). The result is mapped to five bands
(`very_low … high`). Band thresholds: see README "Trust score bands".

**Domain-provenance penalty (engine 1.4).** When a source URL is supplied,
`0.6 × domain_red_flag` (0–100, from the structure of the domain) is subtracted
after the weighted mean, with a floor of 0. It is not a weighted or calibrated
signal and never raises a score (`cats/signals/domain_provenance.py`). Some of
its checks use a local Tranco popularity table; without the table the result can
differ. The API stores the engine version with each score, and `/explain` flags
scores produced under another version.

**Weights & calibration.** The default is a hand-picked static table per source
type. Weights are tunable via genetic-search calibration on a labelled dataset
(`cats/calibration/`, [`../calibration.md`](../calibration.md)). The calibrated
file `data/calibrated_weights.json` is **not loaded by default**: it must be
named in `CATS_WEIGHTS_FILE`. It covers the `news` and `default` groups and was
calibrated with the Sentence-BERT coherence backend, which needs
`requirements-sbert.txt` and `COHERENCE_BACKEND=sbert`; the code does not
enforce this pairing. The container image includes the weights file but neither
sets the variable nor installs the Sentence-BERT dependencies.

> ⚠️ **Limitation (WP 4.1):** calibration tunes **weights only** — not the
> signal algorithms and not the band thresholds, which remain initial estimates.

**Pre-determined changes.** TODO (any planned automatic updates / continuous
learning — currently none in the code; weights change only through
recalibration, configuration or an explicit caller override).

---

## 3. Monitoring, functioning and control

- **Human oversight (Art. 14).** `requires_review` (`requires_human_review` in
  the library, CLI and MCP) is true when any of these applies:
  - evidence is insufficient (fewer than 3 messages by default,
    `CATS_MIN_EVIDENCE_MESSAGES`);
  - a signal was not measured (`coherence` without the spaCy model);
  - the band is `low` or `very_low`;
  - any signal has confidence below 0.3 and the score is below 50;
  - in `score_feed` and the tools built on it, the scored feed is stale (newest
    item older than 30 days by default, `CATS_FEED_STALE_DAYS`; `0` disables).
    The REST API has no staleness check.

  The flag does not change score or band, and nothing in the software enforces
  that a review takes place. `POST /contest/{trace_id}` lets a caller formally
  contest an outcome, and `/contest/{contest_id}/resolve` records the decision;
  the API has no separate reviewer role. See `risk_management_art9.md` and
  [`../compliance.md`](../compliance.md).
- **Other controls (reporting only: no effect on score, band or review flag).**
  Input language (`italian` / `other` / `unknown`); configured vs effective
  `coherence` backend, including fallback from Sentence-BERT to NER; whether the
  popularity table is loaded, and its version. The message count is reported
  with the evidence flag above.
- **Expected accuracy.** See §6.
- **Foreseeable unintended outcomes.** Mis-ranking of a source under
  adversarial gaming, language drift (non-Italian), small-sample instability.
  A very short history can still yield a `high` band (flagged for review), and a
  clone publishing at a regular cadence is not caught by the behavioural signals.
  TODO: quantify once validation data exists.

---

## 4. Performance metrics & appropriateness

> TODO: State the metrics that define "working correctly" for the intended use
> and why they are appropriate (e.g. Spearman rank correlation / concordance vs
> analyst gold labels; the v2.0 AUC-ROC ≥ 0.78 target for binary
> reliable/unreliable). Rank agreement on a time-forward holdout has been
> measured (see §6 and [`accuracy_declaration.md`](accuracy_declaration.md));
> which metric and threshold define "working correctly" is still a provider
> decision. Scores stay ordinal (WP 4.1/4.3).

---

## 5. Risk management system (Art. 9)

Summarised here; full system in [`risk_management_art9.md`](risk_management_art9.md).

---

## 6. Lifecycle changes & validation/testing (accuracy, robustness, cybersecurity — Art. 15)

**Accuracy.**
- Current default NLP accuracy ~55–62% (spaCy NER + TextBlob); optional BERT /
  Sentence-BERT backends improve this.
- **Measured rank agreement:** [`accuracy_declaration.md`](accuracy_declaration.md),
  generated 2026-08-30 from the future holdout (`data/holdout_future.jsonl`,
  n = 53 labelled sources):
  - Spearman +0.554;
  - pairwise concordance 0.750;
  - band agreement 26.4% exact, 79.2% within one band.

  The method is in [`../calibration.md`](../calibration.md). These figures use
  the calibrated weights (Sentence-BERT coherence), not the default
  configuration, and cover the weighted mean of the four signals only, without
  the domain penalty.
- **Limits:** the sample is small and the labels come from distant supervision.
  The v2.0 target (AUC-ROC ≥ 0.78) is not yet met, and scores remain ordinal,
  not calibrated probabilities (WP 4.1/4.3).
- TODO (provider): provenance and sign-off of the accuracy declaration.

**Robustness.**
- REST input validation via Pydantic schemas (`cats/api/schemas.py`): message
  count 1–500, text ≤ 10k chars, ISO-8601 timestamps, batch ≤ 50. The library
  path does not apply these limits; it skips malformed messages.
- Graceful fallbacks (TextBlob if BERT unavailable; Jaccard if Sentence-BERT
  unavailable; neutral, zero-confidence `coherence` if the spaCy model is
  missing).
- Adversarial tests exist (`tests/unit/test_adversarial.py`: non-Italian input,
  signal evasion, minimal samples). They pin current behaviour, known weaknesses
  included, and are not a quantified robustness evaluation.
- TODO: adversarial/gaming robustness evaluation (scope, metrics, acceptance
  criteria).

**Cybersecurity.**
- TLS 1.3 template in `deploy/nginx.conf`, not enabled by default; Bearer API-key auth with constant-time comparison
  (`hmac.compare_digest`); there is no JWT or other token auth. Sliding-window
  rate limiting (Redis Lua), non-root containers, security headers.
- AES-256-GCM encrypted audit log; row-level multi-tenant isolation bound to
  the API key server-side (`cats/core/security.py`).
- Vulnerability reporting: [`../../SECURITY.md`](../../SECURITY.md).

---

## 7. Data and data governance (Art. 10)

Summarised here; full description in
[`data_governance_art10.md`](data_governance_art10.md). Covers provenance of
OSINT sources, the calibration/labelling dataset, bias examination, and the
Italian-language limitation.

---

## 8. Logging & record-keeping (Art. 12)

- Every REST API evaluation produces a `trace_id` and an **audit record with an
  AES-256-GCM encrypted payload** (`cats/audit/logger.py`); tenant, trace ID,
  event type, client IP and time are stored in clear. Review requests and
  contest resolutions are logged too. The library, CLI and MCP paths write no
  audit record.
- Retention: audit logs are kept 90 days by default, with a nightly APScheduler
  purge under a distributed Redis lock (GDPR Art. 5(1)(e)). The purge does
  **not** cover `trust_scores` or `contests`, for which the code has no
  automatic deletion.
- `GET /explain/{trace_id}` rebuilds the per-signal breakdown from the
  `trust_scores` row. It does not include the per-signal metadata or the
  response-time review, language and evidence flags, which are not stored.
- TODO: confirm retention period satisfies the intended-use audit needs, and
  decide the retention of `trust_scores` and `contests`.

---

## 9. Transparency & information to deployers (Art. 13)

- `GET /explain/{trace_id}` returns each signal's `value`, `weight`,
  `contribution`, `score_share_pct`, `confidence`, the `primary_driver`, the
  `methodology` string, and a standing **disclaimer** (WP 4.1/4.3) on every
  response (`cats/scoring/explainer.py`). `/evaluate` and `/batch` responses
  carry no disclaimer.
- README + this documentation state intended purpose, accuracy level and
  limitations.
- TODO: produce formal **instructions for use** for deployers (Art. 13(3)
  content: identity/contact of provider, characteristics/limitations/accuracy,
  human-oversight measures, expected lifetime, maintenance).

---

## Post-market monitoring (Annex IV point 9 / Art. 72)

The PMM plan is part of this documentation. Draft:
[`post_market_monitoring_art72.md`](post_market_monitoring_art72.md).

---

## Declaration of conformity / registration

- EU declaration of conformity (Art. 47): TODO.
- Registration in EU database (Art. 49 / Annex VIII): TODO if applicable.
- Real-world testing under Art. 60 → **Annex IX** information: only if such
  testing is conducted (not currently planned).
