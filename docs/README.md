# CATS documentation index

## Using CATS

| Document | What it covers |
|---|---|
| [api.md](api.md) | Full REST API reference (evaluate, batch, explain, contest, review, stats) |
| [architecture.md](architecture.md) | Signal algorithms, aggregation engine, polarity/penalty design decisions, security design |
| [mcp.md](mcp.md) | MCP server (`cats-mcp`): install, run, Claude Code config, tool reference |
| [cloud_setup.md](cloud_setup.md) | Running CATS in Claude Code on the web: setup script, test env vars, network access |

## Calibration & empirical validation

| Document | What it covers |
|---|---|
| [calibration.md](calibration.md) | Weight calibration toolkit (genetic search) and the validated production weights |
| [calibration_findings_2026-07.md](calibration_findings_2026-07.md) | First calibration on real data; the signal-polarity defect that motivated v1.3 |
| [calibration_findings_2026-07-24.md](calibration_findings_2026-07-24.md) | Recalibration attempt blocked by a two-label holdout; motivated the split-axis fix |
| [calibration_findings_2026-07-25.md](calibration_findings_2026-07-25.md) | Recalibration on the corrected temporal split; shipped weights re-validated (not re-shipped) |
| [calibration_findings_2026-07-28.md](calibration_findings_2026-07-28.md) | Future-snapshot validation (6 Jul 2026): concordance 0.755, the declared production result |
| [calibration_findings_2026-08-21.md](calibration_findings_2026-08-21.md) | Checkpoint on the grown snapshot pool (59→95 sources, ~3 to ~7 weeks): same-sign edge, smaller magnitude; no weight change |
| [signal_research_2026-07.md](signal_research_2026-07.md) | Domain-provenance investigation → the ENGINE 1.4 asymmetric penalty |
| [signal_diagnosis_2026-07.md](signal_diagnosis_2026-07.md) | Ablation/LOSO diagnosis: coherence is load-bearing (SBERT), volatility/gaming are the redesign targets |
| [gaming_redesign_2026-08.md](gaming_redesign_2026-08.md) | Gaming's vocab/ttr double-weight bug fixed (3-term mean); recalibrated + future-holdout revalidated, no regression |
| [volatility_retune_2026-08.md](volatility_retune_2026-08.md) | Volatility spike threshold retuned 0.4→0.3 (finer sweep confirms it's the best point in the grid); recalibrated + future-holdout revalidated, no regression |
| [silence_retune_2026-08.md](silence_retune_2026-08.md) | Silence anomaly threshold retuned 72h→96h (rho plateaus there); recalibrated + future-holdout revalidated, no regression |
| [content_credibility_spike_2026-08.md](content_credibility_spike_2026-08.md) | Content-credibility signal spike (claim density, sensationalism, citation): none of three lexicon-based sub-scores clears the bar — recommendation is not to integrate |
| [cross_source_corroboration_spike_2026-08.md](cross_source_corroboration_spike_2026-08.md) | Cross-source corroboration spike: initially-promising correlation traced to a single source-pair content-genre artifact (CNET/Mashable puzzle columns) — feasibility check failed, registry not built |
| [volatility_source_relative_spike_2026-08.md](volatility_source_relative_spike_2026-08.md) | Source-relative (z-score) volatility normalization spike: a numerically strong result flips sign across a narrow hyperparameter window — not shipped, flagged to revisit at a larger holdout |
| [english_stack_spike_2026-09.md](english_stack_spike_2026-09.md) | English NLP stack spike (`en_core_web_lg` + plain TextBlob) on the future holdout's English-marker subset (n=34/53): concordance/Spearman both improve (+0.033/+0.045) — not shipped, flagged to revisit at a larger holdout and with an actual English language-detection category |
| [domain_provenance_maintenance_2026-09.md](domain_provenance_maintenance_2026-09.md) | Domain-provenance list/coefficient maintenance: false-positive audit against the full 5 275-source catalogue found and fixed two precision gaps (ambiguous ccTLDs, short-brand typosquat over-triggering); 0.6 penalty coefficient re-checked, unchanged |
| [domain_provenance_maintenance_2026-10.md](domain_provenance_maintenance_2026-10.md) | Tranco-ranked domains exempt from the suspicious-TLD flag unless they imitate a brand: fixes the `open.online` false positive (catalogue false positives 26 → 23 of 5 053, clone recall and future holdout unchanged) |
| [domain_provenance_maintenance_2026-12.md](domain_provenance_maintenance_2026-12.md) | Seven real organisations exempt from the typosquat flag by name; government zones and subdomains of ranked outlets exempt from the ambiguous-ccTLD flag (catalogue false positives 37 → 13 of 7 466 with Tranco, 13 → 6 without; clone recall and future holdout unchanged) |
| [snapshot_history_audit_2026-09.md](snapshot_history_audit_2026-09.md) | First full merge of all 50 accumulated snapshots: raw numbers look like Fase B is met (109 sources), but a data-driven sanity filter for mis-dated feed content (a CNET item defaulting to 1970, sources serving stale archives) reveals only 99 genuinely usable sources — one short of the bar |
| [load_test_2026-09.md](load_test_2026-09.md) | API load test of `/evaluate` and `/batch`: cost per request (~25–40 µs per character of text, nearly all spaCy NER), a 7–10× throughput collapse under concurrent clients traced to spaCy running in parallel threads, nginx's 30 s timeout undercutting the 2 MB body cap, and memory/CPU footprint |
| [threat_model_2026-09.md](threat_model_2026-09.md) | Technical threat-model draft for risk R8 (for human review, not a pen-test): trust boundaries, assets, controls verified in code, and 11 rated threats with recommendations (NLP-queue DoS, Postgres/Redis published with default credentials, trusted `X-Forwarded-For` default, contest-reviewer separation, retention gaps, SSRF in feed fetching, supply chain, docs that claim JWT) |

## Data collection

| Document | What it covers |
|---|---|
| [feed_health_2026-07.md](feed_health_2026-07.md) | RSS feed-health audit + repair log (15 rounds: dead/stale/blocked feeds fixed, a curl fallback for client-fingerprint blocks, new sources registered); `research/feed_health_audit.py` |
| [watchlist_probe_2026-11.md](watchlist_probe_2026-11.md) | Coverage/robustness probe over the 1,088 RSS feeds of the OSINT watchlist catalogue (aggregates only, no source names, not an accuracy test): reachability, evidence, band spread by language, and the one-message `high` artefact |
| [baseline_comparison_2026-12.md](baseline_comparison_2026-12.md) | Exploratory comparison of the full score against `silence` alone, single signals, static weights and timestamp-only rules, with paired bootstrap intervals; what the 53-source holdout can and cannot support; `research/baseline_comparison.py` |
| [catalog_watchlist_diff_2026-11.md](catalog_watchlist_diff_2026-11.md) | Read-only diff of CATS's catalogue and label registry against a local copy of the watchlist catalogue, by normalised host and feed (counts only, no scores, no labels); the roadmap's figure of 55 is not reproducible on the copy used; `research/catalog_watchlist_diff.py` |
| [newsguard_criteria_comparison_2026-11.md](newsguard_criteria_comparison_2026-11.md) | NewsGuard's nine published criteria compared with CATS (no NewsGuard data, no scoring change): what is automatable, measured byline/category coverage on the registry feeds, phased plan, open questions for counsel |
| [dataset_expansion_runbook.md](dataset_expansion_runbook.md) | Verified runbook to grow/maintain the labelled registry (with the labels.jsonl safety warning) |
| [guida_coda_bassa.md](guida_coda_bassa.md) | Guida per il maintainer (in italiano): aggiungere fonti Low/Very Low scelte solo per rating con `cats.calibration.add_low_tail` |
| [analyst_sheets.py](../cats/calibration/analyst_sheets.py) | Comparing the analysts' Excel sheets with each other and with CATS scores (`pip install "cats-scoring[sheets]"`): sheet layout, scores file, what blocks the run and what is only excluded, in the module docstring; the report is in Italian |

## Observatory

| Document | What it covers |
|---|---|
| [observatory/](observatory/) | Aggregate-only source-pool snapshots (`research/observatory_aggregate.py`): counts, band distribution and median signals by source type/language/country — never source names, URLs or domains |

## Compliance

| Document | What it covers |
|---|---|
| [compliance.md](compliance.md) | GDPR + EU AI Act summary mapping |
| [eu_ai_act/](eu_ai_act/README.md) | Conformity scaffold: classification (pending, legal), Annex IV draft, Art. 9 risk register, Art. 10 data governance, Art. 72 post-market monitoring plan (draft), accuracy declaration |

## Planning

| Document | What it covers |
|---|---|
| [roadmap_semplice.md](roadmap_semplice.md) | One-page plain-language roadmap (24 December 2026, in Italian): where CATS stands, four stages to spring 2027, who does what; summarises the full roadmap below |
| [piano_sviluppo_roadmap_2026-07.md](piano_sviluppo_roadmap_2026-07.md) | Repo analysis, development plan and 15-point phased roadmap (July 2026, in Italian) |
| [piano_sviluppo_roadmap_2026-09.md](piano_sviluppo_roadmap_2026-09.md) | Roadmap update (September 2026, in Italian): current state at v1.12.0 (updated 23 December), three phases to the January 2027 recalibration and v2.0, main risks |
| [zenodo_deposit_checklist.md](zenodo_deposit_checklist.md) | Human checklist for converting the whitepaper to PDF and depositing it on Zenodo with a citable DOI |
| [related_work.md](related_work.md) | Related work and positioning (English rendering of whitepaper v1.1 §1.4) and a "What CATS does not see" box — draft, references pending human verification |

The technical whitepaper and the pipeline scheme (`cats_scheme.png`) also live
in this folder. **`CATS_WhitePaper_Tecnico_v1.1.docx`** (September 2026, in
Italian) is the current one and the source for the Zenodo deposit;
`CATS_WhitePaper_Tecnico_v1.0.docx` (March 2026) is kept as the historical
record and should not be deposited.
