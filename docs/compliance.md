# CATS Compliance Documentation

## GDPR (EU 2016/679)

| Article | Requirement | CATS Implementation |
|---|---|---|
| Art. 5(1)(e) | Storage limitation | 90-day audit retention; nightly APScheduler purge with distributed Redis lock |
| Art. 13–14 | Transparency | `/v1/cats/explain/{trace_id}` returns full signal breakdown + methodology disclaimer |
| Art. 22 | Right not to be subject to automated decision | `/v1/cats/contest/{trace_id}` endpoint; `requires_review` flag forces human oversight for scores < 40, evaluations below the evidence minimum, degraded (unmeasured) signals, or low-confidence signals with score < 50 (and stale feeds in `score_feed`) |
| Art. 25 | Data protection by design | AES-256-GCM encrypted audit logs; message text is not stored in `trust_scores`; `source_id` and the client-supplied `context` are stored in plaintext and may contain personal data |
| Art. 32 | Security of processing | TLS 1.3 template in `deploy/nginx.conf`, not enabled by default (whether the bundled nginx enables it or the deployer provides TLS is an open maintainer decision); encrypted audit trail; non-root container; rate limiting |

## EU AI Act (2024/1689)

> **Classification is a pending legal decision, not a settled fact.** Whether
> CATS is high-risk under Article 6 / Annex III depends on the deployment
> context (law-enforcement, migration and judicial uses can engage Annex III
> points 6–8) and must be assessed with legal counsel — see
> [eu_ai_act/classification.md](eu_ai_act/classification.md). Until that
> determination is recorded, this repo maintains the documentation below as
> good practice without asserting a risk class.

| Obligation | CATS Status |
|---|---|
| Transparency | Explainability endpoint; disclaimer on every explanation response |
| Human oversight | `requires_review` flag (low bands, insufficient evidence, degraded signals, low-confidence signals with score < 50, stale feeds in `score_feed`); contest/review endpoints |
| Accuracy documentation | WP 4.1 — NLP accuracy ~55–62%; signal weights calibrated and validated on a future snapshot (concordance 0.750 → 0.762 with the domain penalty, as of the Aug 2026 gaming/volatility/silence fixes); band thresholds still initial estimates |
| Ordinal scoring | WP 4.3 — scores are rankings, not absolute probabilities |

## Known Limitations (WP 4.1)

- **NLP accuracy ~55–62% (default backends)**: spaCy NER and TextBlob rule-based sentiment; optional BERT/Sentence-BERT backends available
- **Band thresholds unvalidated**: signal *weights* are calibrated and future-snapshot validated, and two operating thresholds were retuned in Aug 2026, each with its own recalibration + future-holdout revalidation — volatility spike 0.4 → **0.3** ([volatility_retune_2026-08.md](volatility_retune_2026-08.md)) and silence 72 h → **96 h**, the same for every source type ([silence_retune_2026-08.md](silence_retune_2026-08.md)). Still initial estimates, pending the full recalibration: the band cutoffs 80/60/40/20, and whether silence should differ by source type
- **Ordinal only**: trust scores represent relative reliability rankings and are **not** suitable as sole basis for autonomous decisions (WP 4.3)
- **Language**: optimised for Italian (`it_core_news_lg`); non-Italian input is detected and flagged in the response (`language` block, risk R3) but is still scored with the Italian-tuned stack

## Roadmap to Higher Accuracy

| Version | Target | Improvement |
|---|---|---|
| v1.1–v1.2 | ✅ NLP backends | BERT Italian sentiment · Sentence-BERT coherence · per-signal attribution |
| v1.4 | ✅ Validation | Calibrated weights validated on a future snapshot (concordance 0.755) |
| v1.5 | ✅ Hardening | Domain-provenance asymmetric penalty (ENGINE 1.4, 0.755 → 0.775) |
| v1.6 | ✅ Guardrails & audit fixes | Language flag (R3) · minimum-evidence flag (R5) · adversarial regression suite · audit-IP spoofing fix, degraded NLP startup, calibrated weights shipped in Docker |
| v1.7–v1.10 (Sep–Oct 2026) | ✅ Usability & honesty, no scoring change (ENGINE 1.4) | CLI (`cats score`, `cats compare`), MCP server; an unmeasured `coherence` (no spaCy model) is flagged in `degraded_signals` and forces human review; feed fetching refuses internal addresses; ranked domains on "suspicious" TLDs no longer penalised; stale feeds flagged and sent to review (v1.10) |
| v1.11 (Nov 2026) | ✅ Platform & data-rights drafts, no scoring change (ENGINE 1.4) | Python 3.15 image; 2 MiB large-file guard; `NOTICE.md` / `DATA_LICENSE` drafts, text inventory and TDM reservation check (technical signals, legal questions open); draft Art. 72 post-market monitoring plan |
| v1.12 (Dec 2026) | ✅ Output transparency & measurement, no scoring change (ENGINE 1.4) | Results say when `silence` was not observable, when `coherence` fell back from SBERT to NER, and whether the popularity table is loaded; bootstrap intervals and paired comparisons in the eval harness; exploratory baseline comparison (the score is not demonstrably better than a timestamp rule on the current holdout); draft validation protocol for the January 2027 recalibration |
| Aug 2026 | ✅ Signal fixes | Gaming/volatility/silence bugs fixed and recalibrated (concordance 0.755 → 0.750, 0.775 → 0.762 with domain penalty — no regression); content-credibility and cross-source corroboration signals spiked and rejected; Tranco popularity corroboration added to the domain penalty |
| v2.0 (2027) | Validation | Concordance/AUC ≥ 0.78 on a ≥ 100-source future holdout with multi-month per-source history; band-threshold validation; full EU AI Act **Annex IV** technical documentation |

> **Annex IV vs Annex IX.** The general "document the system" artefact under the
> AI Act is **Annex IV** technical documentation (Art. 11) — *not* Annex IX.
> Annex IX (Art. 60) covers only information to submit when **testing in
> real-world conditions** outside regulatory sandboxes, which CATS does not
> currently do. See [eu_ai_act/](eu_ai_act/) for the conformity scaffold and the
> high-risk classification prerequisite.

## Contact

GDPR queries about the CATS project: through GitHub. Use the repository's
**Security** tab → **Report a vulnerability** for anything that should not be
public. Deployers who run CATS on their own data are responsible for giving their
own data-protection contact.

> TODO (maintainer/legal): decide whether the project needs a dedicated private
> channel for data-protection requests now that no email address is published.
