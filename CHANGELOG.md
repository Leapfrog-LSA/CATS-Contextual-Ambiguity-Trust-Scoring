# Changelog

All notable changes to CATS are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).
Versioning follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

### Added
- **Two rules in the January 2027 protocol** (`docs/calibration.md`, *Versions
  and code freeze*). The versions of the software and of the SBERT model are
  recorded before the candidate is fitted, and the scoring and measurement
  code does not change between the signature and the report. No threshold,
  criterion or verdict changes and the section stays unsigned. Documentation
  only.
- **Comparison of the analysts' Excel sheets**
  (`python -m cats.calibration.analyst_sheets`). It reads one sheet per
  analyst and writes a report in plain Italian: agreement between analysts
  and, with `--scores`, agreement with the CATS bands and source order
  (`pairwise_concordance` on the median judgement). Every measure states how
  many judgements or sources it rests on.
  - Invalid data (value outside the list, missing or repeated analyst code,
    missing sheet, repeated or malformed site, score outside 0-100) stops the
    command: all errors are listed with file and row, and no report is written.
  - Incomplete or unusable judgements are excluded and listed with the reason;
    sites without a CATS score are listed too.
  - Validation-only: no score, band or weight changes, and nothing is read
    from or written to `data/`. Needs the new optional extra `sheets`
    (openpyxl); without it the command says so and the rest is unaffected.
- **Disclosure note in the January 2027 protocol** (`docs/calibration.md`,
  *Sign-off*). It records the runs that scored live articles dated after
  2026-09-30: two on 24 December 2026, for about 78 of the 103 listed sources,
  and the coverage probe of 9 November 2026, whose catalogue held up to 86 of
  them. It also lists the feed-health rounds that read live feeds. No
  protocol value changes and the section stays unsigned. Documentation only.
- **One-page roadmap in plain Italian** (`docs/roadmap_semplice.md`). It
  summarises the full roadmap for non-technical readers and links to it. It
  takes no decision: open ones stay with the maintainer or counsel.
  Documentation only.
- **Low-tail intake command for the spring 2027 attempt**
  (`python -m cats.calibration.add_low_tail`). It reads a hand-filled CSV of
  candidate sources (domain, MBFC rating, MBFC page URL, date read, site URL,
  feed URL if known) and gives each row one of four outcomes: addable,
  already present, skipped (feed not fetchable, not parseable or not found),
  or invalid (an input error to correct).
  - **Chosen by rating alone.** Only MBFC `Low` / `Very Low`, mapped by the
    existing `map_label`; any other or missing rating makes the row invalid.
    No score, signal, silence value or publishing frequency is computed or
    shown, and rows keep the file order. No MBFC address is requested, not
    even through a redirect: `collect_rss.fetch_feed` gains an optional
    `on_hop` check, unused by its other callers.
  - **Exclusions** only for a source already present in
    `labels.jsonl`, `ratings.csv` or `ratings_provenance.csv` (normalised
    host, or the same feed), or a feed that cannot be fetched or parsed.
    `disinfo_sources.csv` is not read. Feeds go through the collector's own
    `fetch_feed` (non-public addresses refused) and `parse_feed`.
  - **Dry run by default.** `--apply` appends to `data/ratings.csv`,
    `data/ratings_provenance.csv` and `data/labels.jsonl` (existing bytes
    and line endings kept; all or nothing; one run at a time; re-runs add
    no duplicate) and logs every row to
    `data/low_tail_additions_log.csv` with date, domain, outcome and reason.
  - After an interruption the message matches the files: rows already written
    in full are reported as written, not as "not added", also by the next
    run if the lock file was left behind.
  - Errors in the input files are explained in Italian, without a traceback.
  - Maintainer guide in Italian: `docs/guida_coda_bassa.md`; runbook
    section in `docs/dataset_expansion_runbook.md`; template and fake
    example in `examples/`.
  - **No data or score changes:** no source is added by this change, and no
    score, band, weight, threshold or `ENGINE_VERSION` changes.
- **Rehearsal script for the January 2027 protocol**
  (`research/protocol_rehearsal.py`). It runs the protocol's command sequence
  with the real tools on committed snapshots (train on messages up to
  2026-08-31, hold out September): two filtered merges, the source list on
  the holdout side, two splits with explicit output names, the three SBERT
  builds (training, holdout, context) with their checks, a fit, the
  evaluations and the baseline comparison with `--json`.
  - **Shows counts, timings and checks only.** Logs go to a work directory
    outside the repository; metric output goes to separate files there,
    deleted at the end with the fitted weights, also when the run fails or is
    stopped.
  - **Stops first if SBERT does not load**, since a build would otherwise fall
    back to NER and still report the configured backend.
  - **A rehearsal tool only:** it keeps no run record and cannot run the
    January protocol itself.
  - **No score changes:** it changes no score, band, weight or dataset in the
    repository. With the default inputs it reads nothing dated after
    2026-09-30.
- **Italian summary line at the top of the README.** One sentence under the
  English tagline says what CATS is, and that it was designed with GDPR and
  the EU AI Act in mind while no legal compliance assessment has been
  completed. Documentation only: no score, band or weight changes.

### Changed
- **Now refused: input that was accepted before.** Check callers and
  configuration before upgrading.
  - **Blank or invisible text.** A message made only of whitespace, invisible
    format characters (e.g. U+200B, U+FEFF) or control characters is a `422` in
    the REST API. The library skips it, so it no longer counts as evidence, and
    an input made only of such messages raises `ValueError` instead of getting a
    score. Invisible characters inside visible text are kept.
  - **Timestamps out of range once converted to UTC** (next to year 1 or 9999):
    `422` in the API, where they gave a `500`; skipped by the library, which
    raised `OverflowError`, and by the feed collector.
  - **Malformed `context.source_type` and `context.url`.** An array or object as
    `source_type`, or a `url` that cannot be parsed, is a `422` (was a `500`).
  - **Weights without exactly the four signal names.** `score(weights=...)`
    raises `ValueError` and `cats score` / `cats compare --weights` exit with
    code 2. A `CATS_WEIGHTS_FILE` with such a group is ignored as a whole, with a
    `calibrated_weights_invalid` warning, and the static weights are used. Before,
    missing or misspelled names were accepted and a score was produced.
  - **Non-ASCII API keys in production.** With `ENVIRONMENT=production`, the
    default, the API does not start if a configured key has a non-ASCII
    character. Other environments log `api_key_non_ascii`.
- **January 2027 protocol: Part B recorded as adopted, rehearsal recorded**
  (`docs/calibration.md`, `docs/piano_sviluppo_roadmap_2026-09.md`). The
  sign-off block records the maintainer's decision of 23 December to adopt
  Part B (comparison with timestamp rules). The two statements, the commit,
  the name and the date stay empty for the maintainer: the section is not
  signed. The roadmap records the rehearsal of 23 December (42 of 42 checks,
  54 minutes on 4 CPUs without a GPU). Documentation only.
- **January 2027 validation protocol prepared for signature**
  (`docs/calibration.md`). Every decision that belongs to the maintainer now
  has a chosen or recommended value; three matters are left to counsel, and
  the 2 December proposal on baselines becomes Part B, adopted only if the
  maintainer ticks it at sign-off.
  - **Chosen by the maintainer on 23 December:** the exit criterion is judged
    on new messages only (2026-10-01 to 2027-01-10); the candidate changes the
    weights only; low-tail sources are added for spring and not scored in
    January; the 100-source threshold stays.
  - **Recommended, confirmed by signature:** bootstrap settings (10,000
    replicates, level 0.95, seed 0, percentile), six-level concordance without
    the domain penalty for 0.78, recall judged as a paired difference against
    production, a 3-message minimum, the reading of each result, and what to
    record with the run.
  - **Expected outcome written in advance:** fewer than 100 scored sources,
    concordance below 0.78, and an inconclusive comparison with timestamp
    rules (the source list holds 16 unreliable sources, the floor is 20).
  - **Changed from the 2 December proposal:** below the floor the only
    verdict allowed is "inconclusive" (the proposal also allowed "not better
    by a useful amount"); the reading table gains a first-match rule and a
    "worse than the rule" row.
  - **Not filled in:** the sign-off, the statement that no later snapshot has
    been scored, and everything left to counsel. Documentation only: no score,
    band or weight changes.
- **Roadmap: the repository description is corrected.** The maintainer
  replaced "GDPR & EU AI Act compliant" in the GitHub description on
  23 December; the roadmap marks the item done, records that 1.12.0 is
  published, and notes that the `gdpr-compliant-ai` topic still repeats the
  old claim. Documentation only.
- **`CLAUDE.md`: test counts brought up to date.** With no env vars the suite
  now collects 826 tests and `tests/unit/` gives 804 passed, 5 skipped (four
  need `gradio`, one is a deliberate schema skip); the file still said 520
  and 499 passed, 4 skipped. Documentation only.

### Fixed
- **The protocol rehearsal starts on Windows** (`research/protocol_rehearsal.py`).
  It stopped before its first step, because it used a signal (`SIGHUP`) that
  Windows does not have. The fit step would then have failed too, on a
  character the Windows code page lacks; child output is now always UTF-8.
  No score, weight or protocol value changes.
- **Domain penalty: fewer false alarms on real sources**
  (`cats/signals/domain_provenance.py`). Seven real organisations with a
  domain close to a major brand (e.g. `voanews.com`, `libera.it`) are exempt
  from the typosquat flag, by exact host. On `.co`, `.in`, `.me` and `.ws`,
  government zones and subdomains of a Tranco-ranked outlet are no longer
  flagged as unranked.
  - Catalogue sources flagged: 37 → 13 of 7,466 with Tranco, 13 → 6 without.
    Clones flagged and future-holdout concordance are unchanged.
  - **Scores change only for the sources no longer flagged**, which stop
    losing 24 to 30 points. No weight, threshold, band or coefficient changes.
  - Details: `docs/domain_provenance_maintenance_2026-12.md`.
- **CLI: a score based on too few messages says so on the score line.**
  `cats score` adds `NOT USABLE` with the message count, and `cats compare`
  marks the score with `!` and a footnote. Rows from `compare_feeds` and the
  MCP `compare_sources` tool gain `evidence_sufficient`. The score and the
  band themselves are unchanged.
- **Feed fetch: a redirect with no target no longer crashes the run**
  (`cats/calibration/collect_rss.py`). A 3xx answer without a `Location`
  header raised `KeyError`, which escaped feed discovery and stopped
  `cats compare` on the first such site. It is now an ordinary fetch error,
  so discovery tries the next address.
  Found on 14 of 7,466 catalogue sources. No score changes.
- **CLI: the SBERT fallback warning covers a failed model download**, not only
  a missing package.
- **README: a high band is not proof of reliability**, with figures from a
  December 2026 run on a coordinated network.
- **Low-tail intake command: an ignored hangup stays ignored**
  (`cats/calibration/add_low_tail.py`). Under `nohup` the command is no longer
  stopped when the terminal closes. The feed-discovery docstring also says
  which characters are stripped before a link is checked. The command is not
  released yet; no score, band or weight changes, data files untouched.
- **Low-tail intake command: hardening of the lock file**
  (`cats/calibration/add_low_tail.py`), from the last review. None of these
  could be reached in normal use.
  - The command keeps its lock file open and writes its notes through it, and
    removes the lock only if it is still the file it created. A lock deleted
    by hand and created again by another run is never written to or removed;
    if the lock is gone before the writes start, the command stops without
    writing.
  - The "write complete" note is believed only in a lock that reads exactly
    as a finished run leaves it, in a plain file (not a symbolic link).
  - A file on a target that cannot be synced to disk is still written; any
    other sync error undoes everything, as before.
  - If nobody reads the output (`| head -0`, a full disk) once the rows are
    written, the command says so on the error stream and ends normally
    instead of with a traceback or exit code 120. The report is flushed
    before the command returns, so this also holds with buffered output,
    as long as the error stream can still be written.
  - A stop while the lock's first line is being written no longer leaves
    the lock behind.
  - Tests pin that the note counts only at the very end of the lock and that
    each file is synced before the note is written.
  - No score, band or weight changes; the data files are untouched.
- **API: an invalid request body answers `422`, not `500`.** An unparseable
  timestamp, or any other value refused by a custom check, crashed the
  validation error handler.
- **Settings: a `.env` with variables only `docker-compose` reads** (e.g.
  `POSTGRES_PASSWORD`) no longer stops the settings from loading.
- **Feeds: invalid URLs and malformed links no longer abort a run.** One bad URL
  in `compare_feeds` is reported in `errors` and the others are still scored; a
  malformed link on a page is skipped.
- **Feeds: the declared encoding is honoured** (HTTP charset, else byte-order
  mark, else XML declaration, else UTF-8), also on the `curl` fallback. Feeds
  that declared it only in the file, or were read through `curl`, could come out
  with damaged characters; their scores can now differ.
- **Domain penalty: a trailing dot no longer hides a clone.** `bild.pics.` is
  now assessed like `bild.pics`, so such a URL can score lower than before.
- **API: two simultaneous resolutions of one contest** can no longer both
  succeed; the row is locked and the second one gets `409`.
- **Documentation corrected against the code.** The README says the calibrated
  weights are not loaded by default; the command examples in
  `docs/calibration.md` can be copied as written; the compliance and EU AI Act
  pages no longer overstate TLS, human review or the protection of stored data
  (`source_id` and `context` are stored in plaintext). The failed-login limit is
  described as it works: it answers `429` but does not stop key guessing, so use
  long random keys. Its behaviour is unchanged.

### Security
- **Feed fetch: internal addresses reachable through look-alike host names**
  (`cats/core/url_guard.py`). The address check could resolve a different name
  from the one then requested (e.g. with `ß`), letting a URL through to a
  non-public address. The check now uses the name that is requested, and
  percent-encoded host names are refused with `UnsafeURLError`.
- **`curl` fallback:** `.curlrc` is ignored (it could turn on unchecked
  redirects), `{}` and `[]` in a URL are no longer expanded, and `curl` receives
  the same ASCII host name that was checked.
- **Non-ASCII API keys in requests.** A bearer token with a non-ASCII character
  caused a `500` and was not counted by the failed-login limit. It is now an
  ordinary failed attempt (`401`, or `429` over the limit).

## [1.12.0] — 2026-12-23

Output-transparency and measurement release.
- **Results say more about how they were measured:** whether `silence` was
  observable, whether `coherence` fell back from SBERT to NER, whether the
  popularity table is loaded, and where to send feedback on a score.
- **Measurement:** bootstrap intervals and paired comparisons in the eval
  harness, per-source diagnostics in calibration datasets, and an exploratory
  baseline comparison. On the current 53-source holdout the score beats
  `silence` alone on concordance but is not demonstrably better than a
  timestamp rule.
- **January 2027 recalibration:** a draft validation protocol, a proposed (not
  adopted) addition on baselines, and the list of candidate changes. All are
  awaiting the maintainer's decisions.
- **Documentation and data:** related-work draft, NewsGuard criteria
  comparison, catalogue diff against the watchlist, `blind_panel` provenance
  for human labels, snapshot download from the private data repository.

No change to signals, weights or bands (ENGINE 1.4). Scores stay ordinal,
not calibrated probabilities (WP 4.1/4.3).

**Upgrading a deployment:**
- **Responses gain fields, none is removed:** `/evaluate` and `/batch` add
  `coherence_backend` and `domain_popularity`. A client that rejects unknown
  fields must be updated.
- **The `/explain` disclaimer text changed.** Its opening sentence is the
  same; a client that matches the full string must be updated.
- **Dependencies:** the minimum versions rise to fastapi 0.165.0, sqlalchemy
  2.1.9, redis 8.2.0 and prometheus-client 0.26.0. Rebuild the image
  (`docker compose build`) or reinstall from `requirements.txt`.
- **Database:** no new migrations.

### Added
- **Baseline comparison** (`research/baseline_comparison.py`,
  `docs/baseline_comparison_2026-12.md`). An evaluation-only script that
  compares the full score with each signal alone, the calibrated table with
  one signal left out, the static weights, and three rules computed from item
  timestamps alone (`median_gap`, `newest_age`, `silence_then_cadence`). It
  reports paired bootstrap intervals (for concordance, Spearman and the AUC
  of unreliable against the rest), the split of pairs into "silence tied"
  and "silence differs", the stratum where silence is 0, live feeds, and how
  much of the holdout snapshot is already in the training snapshots.
  - **Result, exploratory:** on the 53-source holdout the score beats
    `silence` alone on concordance (+0.104, 95% interval [+0.017, +0.190]) but
    not demonstrably on the AUC of unreliable against the rest (+0.066,
    [−0.019, +0.169]). It is not demonstrably better than ranking by
    newest-item age (difference −0.003, [−0.159, +0.152]), and puts none of
    the 7 unreliable sources with silence 0 in a low band.
  - **Holdout overlap:** all 53 holdout sources are also in train, and 50.3%
    of the holdout messages are identical to a training message.
  - **No score changes:** the timestamp rules are comparators. They are not
    signals, are not in `SIGNAL_NAMES`, and the scoring path does not read
    them. Scores, bands, weights and `ENGINE_VERSION` are unchanged.
- **`paired_prediction_comparison`** (`cats/calibration/evaluate.py`): the
  paired bootstrap for two score vectors, so a reference that is not a weights
  table can be compared. `paired_bootstrap_comparison` now calls it and returns
  the same values as before.
- **Proposed addition to the January 2027 protocol** (`docs/calibration.md`):
  five requirements and seven open decisions on comparing the shipped table
  with `silence` alone and with timestamp rules. Marked *proposal, not
  adopted*; the maintainer decides before the sign-off.
- **Roadmap update of 2 December** (`docs/piano_sviluppo_roadmap_2026-09.md`):
  the baseline result, the correction that the holdout sources are not unseen
  sources, and the decisions this opens. Documentation only.
- **`human_labels` accepts `provenance: "blind_panel"`.** The validator in
  `cats/calibration/human_labels.py` now allows a fourth provenance value for
  bands given by a person who had not seen the CATS score; the CATS fields are
  filled in afterwards. All other rules are unchanged (every field still
  required, `cats_band` must match `determine_band(cats_score)`, `issue_url`
  only for `issue`). Schema documented in the module docstring and
  `data/README.md`. Validation-only: no records added, no score, band or
  weight changes.
- **Related-work draft** (`docs/related_work.md`), linked only from
  `docs/README.md` as a draft. An English rendering of whitepaper v1.1 §1.4:
  the four objects (source, claim, support, dependence), prior methods, the
  Admiralty Code A–F axis, why no LLM produces the score, and the gap CATS
  fills. Adds a "What CATS does not see" box that points to the README limits
  and adds two points: recall 0.333 on the 06-Jul-2026 future holdout, and
  fake news on ordinary domains. Every external reference is marked *to be
  verified on the primary source*; none is taken from outside the whitepaper
  or the repository. Documentation only: no score, band or weight changes.
- **Roadmap: candidates for the January 2027 recalibration**
  (`docs/piano_sviluppo_roadmap_2026-09.md`, Phase 3). A list titled
  "Candidate da valutare (non approvate)", each item a proposal awaiting the
  maintainer's decision, with its description checked against the code:
  coherence fallback value with fewer than 2 messages (100 today, proposed
  50), confidence in aggregation, silence with a reference instant, volatility
  with the existing BERT sentiment backend, weights per coherence backend, and
  the Admiralty A–F view mapped on band names. Every item would need
  recalibration, future-holdout re-validation and an `ENGINE_VERSION` bump;
  none has code. Documentation only: no score, band or weight changes.
  - **Open point:** `README.md` quotes concordance 0.750, while
    `docs/signal_diagnosis_2026-07.md` quotes 0.755. Neither number is
    changed; the maintainer decides how to reconcile them.
- **Uncertainty and paired comparison in the eval harness**
  (`cats/calibration/evaluate.py`). New optional flags
  `--bootstrap-replicates`, `--bootstrap-level`, `--bootstrap-seed` and
  `--compare-weights PATH|static`.
  - **Interval:** percentile bootstrap over dataset rows for concordance,
    Spearman and the `unreliable` recall. Undefined replicates are excluded and
    counted per metric, never scored as 0.
  - **Paired comparison:** the same resampled rows are applied to two weight
    tables. The output is the interval of their difference.
  - **No defaults:** replicates and level must both be passed. Without the new
    flags the text and `--json` output are byte-for-byte unchanged.
  - **No score changes:** scores, bands, weights and signals are all as before.
    This only measures.
- **January 2027 validation protocol** (`docs/calibration.md`). A draft
  section that fixes how the recalibration will be judged. It lists the open
  decisions, each marked *to be decided by the maintainer*. The maintainer
  completes and dates it before 12 January 2027.
- **Per-source diagnostics in calibration datasets, and a composition count.**
  `cats.calibration.build_dataset` now writes a top-level `diagnostics` block
  per record (`source_id`, `n_messages`, `span_hours`, per-signal
  `signal_confidence`, detected `language`: `italian` / `other` / `unknown`).
  `source_type`, `signals` and `label` are unchanged, and `load_dataset`,
  calibration and evaluation ignore the new key: no score, band or weight
  changes, and no committed dataset was regenerated.
  - **Script:** `research/holdout_composition.py --dataset <file>` prints the
    label x language counts, sources with a signal confidence below 1, and the
    min / median / max message count. Read-only, no network. Records without
    `diagnostics` (all committed datasets) count as `unknown`.
  - **Docs:** `docs/dataset_expansion_runbook.md` adds a composition table
    (minimum per cell left to the maintainer), a proposed note on `stale`
    feeds, and why the feed-health check concerns the whole pool under the
    `message` split axis. `docs/calibration.md` and `data/README.md` describe
    the `diagnostics` block and the language detector's limits.
- **Read-only diff of the CATS catalogue against the watchlist catalogue**
  (`research/catalog_watchlist_diff.py`, report
  `docs/catalog_watchlist_diff_2026-11.md`). The script compares
  `data/Fonti_OSINT.csv` and `data/labels.jsonl` with a local copy of the
  watchlist's `Fonti_OSINT.csv`, by normalised host and by normalised feed URL.
  - **Read-only:** it uses no network and writes nothing under `data/`. It
    computes no score, and it ignores the registry's `label` field.
  - **The roadmap's 55:** the script counts ten candidate definitions of a
    "diverging registry source". On watchlist commit `7a79ac0` none gives 55,
    so the report calls the figure not reproducible.
  - **Open for the maintainer:** the alignment rules and which watchlist commit
    to pin. The report lists them without a recommendation.
  - **Tests:** `tests/unit/test_catalog_watchlist_diff.py`.
- **Honest "Driver": the explanation says when `silence` was not observable.**
  Presentation only: trust score, band, `requires_human_review`, weights and
  signal values/confidences/metadata are unchanged.
  - **Why:** `silence` counts gaps over 96 h, so a window of 96 h or less (or
    fewer than 2 messages) scores 0 by construction, which inverts to a full
    contribution and often becomes the `primary_driver`.
  - **Library:** new pure helper `cats.signals.silence.silence_observable`
    (now also used by `silence_blind_sources`, same results);
    `generate_explanation` gains a keyword-only `silence_observable` hint.
    `cats.lite.score` passes it, so the `silence` entry carries
    `"observable": false` and a `driver_note` appears when the primary driver
    is unobserved or zero-confidence. Without the hint (GET `/explain`) the
    output is unchanged. `compare_feeds` rows gain `silence_observable`.
  - **CLI / MCP / demo:** `cats score` prints the driver as the largest
    contribution plus the note; `cats compare` marks such drivers with `*`
    and a legend; MCP tool docstrings and the Gradio demo follow.
  - **Proposed names, for maintainer review:** `observable`, `driver_note`,
    `silence_observable` (row field, helper and parameter), and the wording
    of the CLI lines. The README demo block still shows the old
    `Driver ... (share ...)` line and was deliberately left unchanged.
- **SBERT -> NER coherence fallback is now visible in the output.** Reporting
  only: no score, band, weight or review rule changes; ENGINE 1.4 unchanged.
  - **What:** new `coherence_backend: {configured, effective, fallback}`
    (`cats.scoring.engine.coherence_backend_status`). `fallback` is `true` when
    `COHERENCE_BACKEND=sbert` is configured but coherence was measured with
    NER (SBERT unavailable or failed); before, only a log warning said so.
  - **Where:** `cats.lite.score()` (plus `coherence_backend_warning` in the
    explanation), `compare_feeds` rows, the CLI (`Warning` line in `score` and
    `compare`, field in `--json`), the MCP tools, and the `/evaluate` and
    `/batch` responses (`EvaluateResponse.coherence_backend`, not persisted).
  - **Not changed:** the fallback does not force `requires_human_review` and
    is not a degraded signal. Known limit: with fewer than 2 messages or no
    spaCy model, `effective` is `null` and `fallback` is `false`.
- **Popularity-table status in every result.** `cats.lite.score` results and
  `/evaluate` / `/batch` responses carry a `domain_popularity` block:
  whether the local Tranco table (`data/tranco_top1m.csv`) is loaded, its row
  count, and its version read from a hand-written `data/tranco_top1m.meta.json`
  next to it (`list_id`, `list_date`, `downloaded_at`; git-ignored, never
  committed). New read-only `popularity_table_status()` in
  `cats/signals/domain_provenance.py`. The single-result CLI output adds one
  `Warning` line when the table is not loaded.
  - **No score change:** score, band, weights, the domain penalty and
    `requires_review` are unchanged; the block is not persisted on the
    `TrustScore` row (no migration).
  - **Side effect:** the first call in a process now loads the table once even
    when no URL is scored (and logs `domain_popularity_unavailable` once
    without it).
  - **Docs:** `docs/architecture.md`, `docs/api.md`, `data/README.md`.
- **Link to the "Score feedback" issue form in the outputs.** The form
  (`.github/ISSUE_TEMPLATE/score_feedback.yml`) was not shown anywhere.
  - **CLI:** the human-readable output of `cats score` and `cats compare`
    ends with a `Feedback` line. `--json` output is unchanged.
  - **MCP:** `score_source`, `score_messages` and `compare_sources` return a
    new `feedback_url` field; `explain_bands` is unchanged.
  - **Demo:** a plain link (no data from the scored source) under the
    results and next to "Human review recommended". It is built from the
    demo's own repo URL, so the Space still works with the released package.
  - **Library:** new constant `cats.lite.FEEDBACK_URL`; the dicts returned by
    `score`, `score_feed` and `compare_feeds` are unchanged.
  - Text and links only: scores, bands, weights and signals are unchanged.
    Reports are reviewed by a maintainer; with the reporter's consent a case
    may be recorded, for validation only.
- **`fetch_snapshots` works with the private data repository.**
  `Leapfrog-LSA/cats-snapshots` became private on 2026-11-15, so an anonymous
  `make snapshots-download` now gets 404.
  - **Token:** the command reads a GitHub token from `CATS_SNAPSHOTS_TOKEN`
    (or `GITHUB_TOKEN` / `GH_TOKEN`) and sends it only to
    `raw.githubusercontent.com`.
  - **Without a token:** the 404 names those variables.
  - **Docs:** `docs/calibration.md` explains the read-only token.
  - **Status notes:** `NOTICE.md` and `DATA_LICENSE` record that the data
    repository is private, and that the texts in this repository's own data
    files are still public.
- **NewsGuard criteria compared with CATS**
  (`docs/newsguard_criteria_comparison_2026-11.md`). A desk study of
  NewsGuard's nine published criteria: which ones CATS could measure
  automatically, a phased plan, and open questions for counsel. It uses no
  NewsGuard data and changes no score.
  - **Findings:** half of NewsGuard's points need human judgement. The
    transparency criteria (bylines, ownership, responsible editor) are the
    automatable part, as a one-sided penalty in a later, validated cycle.
  - **Licence:** NewsGuard's data is licensed, so its use is a legal
    question.
  - **Coverage measured on the registry feeds:** 72 of 99 parsed feeds sign
    at least some items, and 65 of 99 carry `<category>` labels.

### Changed
- **The `/explain` disclaimer matches the real calibration status.** It said
  "parameters not empirically calibrated (WP 4.1)", but aggregation weights
  are calibrated when a calibrated table is configured (`CATS_WEIGHTS_FILE`)
  and band thresholds are not. The new text keeps the opening "Scores are
  ordinal rankings of source reliability patterns" and the WP 4.1 / WP 4.3
  references, and says the weights are static initial estimates unless
  `CATS_WEIGHTS_FILE` is set and the band thresholds are not calibrated. The
  wording is a proposal pending maintainer review.
  - **One module for disclaimer strings:** `cats/scoring/disclaimers.py`. The
    CLI note and the MCP disclaimer are built from it; their text is
    unchanged character for character.
  - **No score, band or weight changes.**
- **The RSS collector keeps more feed fields in `metadata`.** No signal reads
  them yet; they are stored because a feed's history cannot be fetched later.
  - **`title_len`:** the title is the first `title_len` characters of `text`.
  - **`authors`:** pseudonymous author IDs (16 hex digits of SHA-256 over the
    normalised byline), never names.
  - **`categories`:** `<category>` labels.
  - **No scoring change:** `Message.text`, signals, weights and bands are
    unchanged (ENGINE 1.4). A test checks that scores are identical with and
    without the new metadata.
  - **Cost:** about +12% snapshot size.
  - **Personal data:** a question about the pseudonymous IDs is added to
    `DATA_LICENSE` §3 (e).
- **Dependency minimums raised** (Dependabot): fastapi `>=0.165.0`,
  sqlalchemy `>=2.1.9`, redis `>=8.2.0`, prometheus-client `>=0.26.0`
  (`requirements.txt`) and pytest-asyncio `>=1.5.0` (`requirements-dev.txt`).
  The upper bounds are unchanged. CI already installed versions at or above
  these minimums, so the tested code is the same.

### Fixed
- **The `SessionStart` hook skipped the install on a fresh cloud container.**
  `.claude/hooks/session-start.sh` decided whether to install the dev/test
  stack with `import pytest, cats`. `cats` imports from the repository root
  with no dependency installed and the cloud base image ships `pytest`, so on a
  cold container the check passed, `pip install -e . -r requirements-dev.txt`
  never ran, and the hook printed `environment ready` with `structlog` and the
  rest of `requirements.txt` missing (seen 2026-11-20: `from
  cats.calibration.evaluate import load_weights_file` raised
  `ModuleNotFoundError: No module named 'structlog'`). The check now requires
  the `cats-scoring` distribution, `structlog`, `httpx`, `pytest`, an import of
  `cats.scoring.weights` and the four linters; the closing line uses the same
  probe and names what is missing when it fails. The Setup script's post-install
  check in `docs/cloud_setup.md` had the same blind spot and is tightened too.
  Tooling only: no score, band or weight changes.

## [1.11.0] — 2026-11-15

Platform and data-rights release.
- **Platform:** the Docker image runs Python 3.15; CI tests on 3.11, 3.14 and
  3.15; a new `large-files` CI job and pre-commit hook refuse files over
  2 MiB.
- **Feeds:** feed-health round 15, Il Corriere della Sera collecting again,
  and a dead-feed cleanup of the catalogue (311 → 287 feeds; the label
  registry is unchanged).
- **Data rights (drafts, not legal determinations):** `NOTICE.md`,
  `DATA_LICENSE`, the text inventory and the TDM reservation check. Every
  open legal question stays a TODO for the maintainer and counsel.
- **Documentation:** the living docs brought up to date, the draft EU AI Act
  Art. 72 post-market monitoring plan, the watchlist coverage probe, and the
  contact email replaced by GitHub channels.

No change to signals, weights or bands (ENGINE 1.4). Scores stay ordinal,
not calibrated probabilities (WP 4.1/4.3).

**Upgrading a deployment:**
- **Python:** the image base moves from `python:3.14-slim` to
  `python:3.15-slim`. Rebuild the image (`docker compose build`); a pip
  install still needs Python 3.11 or later.
- **RAM (unchanged since 1.10.0, repeated for hosts upgrading from 1.9.x or
  earlier):** the bundled `docker-compose.yml` starts **2 workers**, each about
  1.1 GB for the spaCy model. On a host with less than about 3 GB free for the
  app, set `WEB_CONCURRENCY=1` in `.env`.
- **Database:** no new migrations.

### Added
- **TDM reservation check** (`research/tdm_reservation_check.py`). For each
  publisher in `data/labels.jsonl`, it collects the machine-readable signals
  that a publisher has reserved text and data mining (L. 633/1941
  art. 70-quater; Directive (EU) 2019/790 art. 4):
  - **TDMRep:** the `/.well-known/tdmrep.json` file, the HTTP headers and the
    HTML `<meta>`, combined with the precedence the W3C Community Group
    report gives;
  - **robots.txt:** for the generic agent, for CATS's collector and for
    known AI crawlers.

  It reports signals, not legal conclusions: reservations in terms of use are
  not read. All fetches go through the URL guard. 14 unit tests cover the
  pattern matching, precedence and robots rules.
- **Coverage probe on the OSINT watchlist catalogue**
  (`docs/watchlist_probe_2026-11.md`). CATS scored the 852 feeds that
  returned messages, out of the catalogue's 1,088, with no errors. The report
  gives aggregates only, names no source and stores no texts, and it is not
  an accuracy test.
  - **Findings:**
    - 83% of feeds land in `medium`, because one fetch has no history and
      coherence is near-inert outside Italian.
    - All 6 `high` results are one-message artefacts.
    - The domain penalty hits 6 legitimate outlets when the Tranco table is
      absent.
    - CATS's own catalogue has 63 dead or unparseable feed URLs.
- **Documented the one-message score artefact** in the README *Honest
  limits*, in `docs/api.md` (`evidence`) and in risk R5. With fewer than 2
  messages, `coherence` returns 100, which can lift a dead feed into `high`.
  It is flagged but not yet penalised; the fix waits for the next
  recalibration.
- **`NOTICE.md` covers `cats-snapshots` too.** The text inventory run over
  all 105 snapshots (2026-07-02 → 2026-11-07) found 243,350 distinct texts
  (about 143 million characters) from 101 publisher domains. 6,535 texts are
  over 5,000 characters, and the repository grows by about 2,400 texts
  (3.1 MB) a day. It holds every text in this repository's `data/` files
  but about 360.
- **Draft post-market monitoring plan (EU AI Act Art. 72)**,
  `docs/eu_ai_act/post_market_monitoring_art72.md`.
  - **Indicators:** it maps the indicators CATS can already measure onto
    Arts. 9–15 and marks each data source as existing or missing. The
    groups are holdout accuracy, score and input drift, feed health,
    contests and human labels, robustness and security, and interaction
    with other AI systems.
  - **Process:** it proposes review cadences, triggers and records, and
    lists the engineering gaps.
  - **Not decided:** every threshold, cadence, owner and legal point is a
    `TODO` for the maintainer or counsel.
  - **Legal frame,** as summarised in the draft and to be verified by
    counsel: Reg. (EU) 2026/1744 replaced the template implementing act with
    Commission guidance, including a (voluntary) template, due by
    2 September 2027. It also moved Chapter III Sections 1–3 to
    2 December 2027 for Annex III systems.
  - **Links:** the risk-management, Annex IV and folder README documents
    now link to it.
- **Text inventory** (`research/text_inventory.py`). It lists, per source,
  the third-party texts stored in the repository: publisher domain, unique
  texts, characters, length buckets, links back to the originals, and first
  and last timestamps. Totals also count each distinct text once across the
  repository. It writes CSV/JSON and prints a Markdown summary.
  - **Results on 2026-11-07:** 110 sources, 152,065 distinct texts, about
    89.6 million characters. 4,099 texts are over 5,000 characters, and
    `eldiario.es` alone is 38% of the characters. These figures inform the
    pending decision on whether raw texts stay public.
- **Large-file guard: files over 2 MiB are refused.**
  - **Where:** `scripts/check_large_files.py` runs in pre-commit (on staged
    files) and in the new CI job `large-files`.
  - **CI scope:** the job checks every blob that the commits of a PR or push
    add, including a file added in one commit and deleted in a later one.
    Existing large files that nobody touches are not flagged; changing one
    is.
  - **Pre-commit config:** the `cats|tests` path filter moves from the top
    level to each linter hook, so that the size check sees every file.
- **`NOTICE.md` and `DATA_LICENSE` (drafts).** `NOTICE.md` gives third-party
  attributions: publishers' texts, MBFC, CRED-1, the spaCy Italian model
  (CC BY-NC-SA 3.0) and Tranco. `DATA_LICENSE` sets out the status of each
  data file and grants no licence yet. The legal points are left as explicit
  TODOs for the maintainer and are not decided. `README.md` and
  `data/README.md` link to both files.

### Changed
- **No contact email in the documents.** The address was removed from
  `README.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, `docs/compliance.md`,
  `DATA_LICENSE` and the roadmap.
  - **Security reports:** through GitHub private vulnerability reporting
    (the *Security* tab), which the maintainer enables in the repository
    settings.
  - **Data-protection requests and the proposed takedown route:** through
    GitHub as well. Whether a dedicated private channel is needed is left as
    a TODO for the maintainer.
- **Roadmap: the maintainer's November decisions are recorded.** In
  `docs/piano_sviluppo_roadmap_2026-09.md`:
  - the constraint of no new signals until mid-December is confirmed;
  - the contact email is removed, and reports go through GitHub;
  - sources with an explicit TDM reservation are not suspended;
  - the code licence stays MIT for now and will be decided later with
    counsel;
  - the watchlist's catalogue becomes the source of truth, with the method
    still to be decided;
  - the legal items are deferred.
- **Living documentation brought up to date.** An audit compared every
  current-state document with the repository. It found 43 stale or wrong
  statements, each re-verified before it was fixed.
  - **Versions:** README now says v1.10; `SECURITY.md` supports 1.10.x; the
    CI matrix and the Python 3.15 image are described.
  - **Contributor setup:** the `cats_test` database that `make docker-up`
    does not create is now documented; so are the 2 MiB guard, all the files
    a new signal touches, and the `[mcp]` extra.
  - **API:** `/health` and `/metrics` are served at the app root;
    `/review/{trace_id}`, `context.url`, the `/explain` fields and every
    `requires_review` trigger are documented.
  - **Architecture and compliance** now state the current truth: TLS is a
    template that is not enabled by default; the container runs as non-root
    but is not read-only; the domain-penalty phase and the degraded-signal
    guardrail are described. Both TLS and the read-only filesystem remain
    open maintainer decisions.
  - **Status documents:** the September roadmap has a November section;
    the EU AI Act index now lists the accuracy declaration, and the measured
    holdout figures replace "not validated" in Annex IV; the Zenodo checklist
    names whitepaper v1.1; the pipeline-output section of `data/README.md`
    is corrected; `SUMMARY.md` lists the new documents; the PR template
    points at `data/labels.jsonl`.
  - **Test counts:** `CLAUDE.md` now says 520 collected and 499 unit tests
    passing.
- **Catalogue dead-feed cleanup (`data/Fonti_OSINT.csv`, its consolidated
  `.md`).** The watchlist probe found 57 non-registry catalogue feeds dead or
  unparseable. Re-checked with the collector's own code:
  - **8 replaced** with feeds found by CATS's discovery and verified `ok`.
  - **24 RSS cells emptied** where the site answers 404 and no replacement
    exists.
  - **25 kept:** 16 are working feeds that carry a DTD (which CATS refuses by
    design), and 9 were not condemned by the site.

  The catalogue now has 287 feeds, down from 311. The label registry rebuilt
  from it is byte-identical, so `labels.jsonl` and collection are
  unaffected. Details are in `docs/feed_health_2026-07.md`.
- **Docker image runs Python 3.15** (`python:3.15-slim`, was `3.14-slim`;
  Dependabot #224). Its CI tested the image on the current `main`: the
  `docker` job built it and rendered every migration, and the test suite
  passed on 3.11, 3.14 and 3.15. The CI matrix stays 3.11 / 3.14 / 3.15:
  3.15 is now the image interpreter, and 3.14 stays as a listed classifier.
  The comments in `ci.yml` and `CLAUDE.md` now say so.
- **Feed-health round 15 (2026-11-07).** Of 125 feeds after the fix below:
  96 ok, 8 stale, 10 blocked, 6 not-xml, 5 dead. The record is in
  `docs/feed_health_2026-07.md`.
  - **VoxEurop Italia (85) collects again.** Its cache plugin appended a
    `<script>` after `</rss>`, so the collector's parser rejected the feed.
    `data/labels.jsonl` and the catalogue now register
    `https://voxeurop.eu/it/feed/?x=1`. The query string bypasses the cache
    and serves the same items as a well-formed feed. This was a maintainer
    decision; `parse_feed` and its XXE guard are unchanged.
  - **WND:** the server's redirect loop leaves it with no working feed.
  - **News24:** a Cloudflare challenge on this egress; needs a check from
    another network.
- **CI also tests on Python 3.15.** The `test` matrix is now 3.11, 3.14 and
  3.15, so Dependabot's bump of the Docker image to `python:3.15-slim` (#224)
  is tested before it merges, as 3.14 was in 1.9.x. Locally, on CPython
  3.15.0b4 with Postgres and Redis, the full suite gives 480 passed and
  4 skipped, the same as on 3.13 in the same container. `pyproject.toml`
  lists 3.15 among its classifiers. 3.14 stayed in the matrix, and still
  does now that the image runs 3.15 (see the Docker entry above).
- **Il Corriere della Sera collects again.** Its registered feed
  (`xml2.corriereobjects.it/rss/cronaca.xml`) had been stale since
  2026-09-02.
  - **New feed:** `data/labels.jsonl` and `data/Fonti_OSINT.csv` now point at
    the live homepage feed, `xml2.corriereobjects.it/feed-hp/homepage-restyle-2025.xml`,
    which v1.10.0's feed discovery found.
  - **Checks:** it has no DTD, so the collector's XXE guard accepts it with no
    exception. `parse_feed` extracts 139 messages, the newest from the same
    day.
  - **Trade-off:** the source now covers the whole homepage, not just
    *cronaca*.
  - **Records:** the maintainer decision is in `docs/feed_health_2026-07.md`
    (round 14 follow-up).
- **1.10.0 notes completed.** Its CHANGELOG section now carries the upgrade
  note for `docker-compose.yml` deployments (2 workers at about 1.1 GB each;
  no `process_*` / `python_*` metrics) and the Dependabot bounds (#209–#213),
  which shipped in 1.10.0 but were not listed.
- **Status docs point at 1.10.0.** The September roadmap's October section
  covers v1.10.0, and its "Rafforzare l'API" item is ticked: all its
  sub-items were done. `docs/README.md` follows.
- **pre-commit hooks match `make lint`.** Before, they could disagree with CI:
  - black 26.10.1 and isort 9.0.2, instead of 24.3.0 and 5.13.2;
  - the hooks now run on `cats/` and `tests/` only, the paths CI lints;
  - the flake8 hook works again. Its unquoted `--extend-ignore=E203,W503`
    was split at the comma, so flake8 got `W503` as a file name and failed
    on every run.

## [1.10.0] — 2026-10-21

Feed discovery and deployment release.
- **Feed discovery:** `cats score corriere.it` (and other sites that list
  their feeds only on an HTML "RSS" page) now finds a live feed.
- **New setting `CATS_FEED_STALE_DAYS`** (default 30): a feed whose newest
  item is older is flagged `source.stale` and forces human review. Scores and
  bands are unchanged, so the calibrated weights still apply.
- **Deployment:** several API workers (`WEB_CONCURRENCY`), `/metrics` summed
  across workers, nginx read timeout 120 s.

No change to signals, weights or bands (ENGINE 1.4).

**Upgrading a deployment that uses the bundled `docker-compose.yml`:**
- **RAM:** it now starts **2 workers**, each about 1.1 GB for the spaCy model.
  On a host with less than about 3 GB free for the app, set
  `WEB_CONCURRENCY=1` in `.env`.
- **Metrics:** the default `process_*` and `python_*` metrics are no longer
  exported (Prometheus multiprocess mode).

### Fixed
- **Feed autodiscovery finds feeds listed on an HTML "RSS" page.**
  `cats score corriere.it` failed with `no RSS/Atom feed found`: the homepage
  has no `<link rel="alternate">`, and `/rss` redirects to an `http://` URL
  that answers 403. `score_feed` now also tries `/rss/` and, when a
  well-known path answers with an HTML feed directory, its feed-looking
  `<a href>` links in page order (`discovery: feed_index`). `corriere.it`
  now resolves to the live homepage feed.
- **Stale feeds are no longer scored as if they were current.** Corriere's
  old `rss/homepage.xml` still answers 200 but stopped in May 2024; scored
  directly it got a normal `medium` band with `silence` near 0, because
  `silence` only measures gaps between items. A feed whose newest item is
  older than `CATS_FEED_STALE_DAYS` (default 30, `0` disables) is now stale:
  discovery prefers a live feed over it, and if it is still scored,
  `source.stale` is `true` and `requires_human_review` is forced on (review
  reason `stale feed (newest item …)`). Scores and bands are unchanged.

### Changed
- **Dependency bounds** (Dependabot): uvicorn ≥0.54 (#213),
  cryptography ≥50.0.2 (#210); dev tools black 26 (#211), isort ≥9.0.2 (#209),
  pytest-asyncio 1.x (#212). CI passes on all of them, and black 26 leaves
  every file unchanged.
- **Several API workers** (load test, recommendation 2). The image reads its
  uvicorn worker count from `WEB_CONCURRENCY`: 1 by default in the
  `Dockerfile`, 2 in `docker-compose.yml`. Each worker costs about 1.1 GB of
  RAM for the spaCy model. With 4 concurrent clients, 2 workers doubled the
  throughput (0.79 → 1.57 req/s at 50 messages). Scores are unchanged.
- **`/metrics` sums every worker.** The image sets `PROMETHEUS_MULTIPROC_DIR`,
  and `cats/core/metrics.py` (`render_latest`) aggregates the per-worker files.
  Without it, each scrape would have seen one worker only. In this mode the
  default `process_*` and `python_*` metrics are not exported.
- **nginx `proxy_read_timeout` 30 s → 120 s** (load test, recommendation 3).
  A request at the 2 MB body cap needs up to 50–80 s. A 1.96 MB request now
  returns `200` after 32 s through the bundled config, where it got `504` at
  30 s. The text cap per request (threat model T1) is still open.
- **No JWT in the compliance docs** (threat model T11). The risk register's
  R8 row and Annex IV claimed JWT auth, which the code never had; both now say
  Bearer API-key auth. T11 status updated: JWT and the `SECURITY.md` version
  are fixed, the TLS claim and the contact address stay open.
- **Status docs point at 1.9.1.** The September roadmap's October section now
  covers v1.9.1 (T7, the MCP fixes, Python 3.14, dependency bumps). Before,
  it listed the Docker and sentence-transformers changes as part of 1.8/1.9,
  but they shipped in 1.9.1. `docs/README.md` and the `CLAUDE.md` test counts
  are updated: 478 collected, and 457 unit tests passed with 4 skipped.
- **Feed-health round 14** (`docs/feed_health_2026-07.md`). The audit of the
  label registry's feeds found 92 ok, 10 stale, 14 blocked, 6 not-xml and
  2 dead out of 124.
  - **NHK News Web Easy** follows NHK's move to `news.web.nhk`.
  - **Berlingske** (general news, previously feedless) gets its live feed.
  - Afterwards: 94 ok, 9 stale, out of 125.
  - **Il Corriere della Sera's** registered feed is stale again (newest item
    2026-09-02). Its live feed system carries a DTD that the collector rejects
    by design, so it is flagged for a maintainer decision rather than worked
    around.
  - ITV News, Le Parisien, Sixth Tone, The Hill Tech and Berlingske Business
    are flagged with reasons and not changed.
  - Maintainer decisions recorded in the round-14 section, so later rounds do
    not re-propose them: Corriere stays stale (no exception to the DTD
    guard), and The Hill Tech stays as is (no overlapping feed).

## [1.9.1] — 2026-10-06

Security and maintenance release.
- **Behaviour change for API deployments:** the API now refuses to start with
  a short API key (T7). Details in the note below.
- **MCP:** the server no longer writes logs into the protocol stream, and it
  works with mcp 2.x.
- **Platform and dependencies:** the Docker image runs Python 3.14, and the
  dependency bounds are raised. Each bump that CI does not exercise was checked
  by hand.

No change to signals, weights or bands (ENGINE 1.4): scores are identical to
1.9.0.

**Upgrading a deployment:** API keys must now be at least 32 characters. With
`ENVIRONMENT=production`, the default, the API refuses to start otherwise (see
*Security*). Check `CATS_API_KEY`, `CATS_API_KEY_PREV` and `CATS_API_KEYS`
before upgrading. Library, CLI and MCP users are not affected.

### Security
- **The API refuses to start with a short API key (threat model T7).**
  - **What is checked:** at startup, `check_api_key_strength` checks
    `CATS_API_KEY`, `CATS_API_KEY_PREV` and every `CATS_API_KEYS` entry against
    a 32-character minimum. Before, a short key left the per-IP failed-auth
    limiter as the only barrier.
  - **Production:** with `ENVIRONMENT=production`, the default, startup fails.
    The error names the variable or tenant, never the key, and says how to
    generate one.
  - **Other environments:** they log `api_key_weak` and start, so development
    and the test suites keep their short keys.
  - **`.env.example`:** its placeholder is deliberately too short.
  - **Rotation:** `docs/api.md` documents key rotation, both the
    two-slot `CATS_API_KEY_PREV` procedure and per-tenant keys.

### Fixed
- **The MCP server no longer writes logs into the protocol stream.**
  - **The bug:** structlog's default logger prints to stdout, and the stdio
    transport uses stdout for JSON-RPC. A log line such as
    `coherence_nlp_unavailable` (no spaCy model) or `score_feed_completed`
    (every `score_source` call) therefore landed in the middle of the MCP
    stream. The MCP spec forbids this, and a strict client can drop the
    connection. Reproduced with mcp 1.30 in a raw stdio session.
  - **The fix:** `cats-mcp` now sends structlog to stderr before it starts
    serving.
- **`cats-mcp` works with mcp 2.x.** mcp 2.0 renamed `FastMCP` to `MCPServer`
  (`mcp.server.mcpserver`). With mcp 2.x installed, the server failed at import
  and reported that `mcp` was missing. It now uses `MCPServer` when present and
  falls back to `FastMCP`. If an installed `mcp` has neither, the error names
  the version problem instead. The `mcp` extra now allows `<3.0` (was `<2.0`,
  superseding Dependabot #197).
- **CI now tests the MCP server.** `requirements-dev.txt` installs `mcp`, so
  the server test no longer skips. The test that read FastMCP's private tool
  registry is replaced by a real stdio session. It initializes, lists the four
  tools, calls `explain_bands` and `score_messages`, and requires every stdout
  line to be JSON-RPC. It passes on mcp 1.30 and 2.3, and it fails on the
  previous code with both: log lines on stdout with 1.x, a server that never
  starts with 2.x.
- **`alembic upgrade head` now works inside the Docker image.** The image
  copies `cats/` to `/app` without installing it, and the `alembic` command
  does not put the working directory on `sys.path`, so `alembic/env.py`
  failed with "No module named 'cats'" (only `python -m alembic` worked).
  `alembic.ini` now sets `prepend_sys_path = .`. Checked on a fresh database:
  the image applies migrations 001 → 003. The CI `docker` job now renders the
  migrations inside the built image (`alembic upgrade head --sql`, no
  database), so this cannot silently regress.

### Changed
- **Docker image runs Python 3.14** (`python:3.14-slim`, was `3.11-slim`).
  Checked before merging: the 103 sources of
  `data/snapshots/labelled_sources_2026-09-30.jsonl`, scored with the
  calibrated weights in a 3.11 and a 3.14 image, give identical scores, bands
  and per-signal values, and the 3.14 API reports `/health` healthy.
- **CI tests on Python 3.11 and 3.14.** The `test` job is a matrix: 3.11 is
  the `requires-python` floor, 3.14 is what the image runs. Before this, the
  image's Python was never tested. Coverage is still uploaded from 3.11 only.
  `pyproject.toml` lists 3.14 among its classifiers.
- **`sbert` extra allows `sentence-transformers` up to 6.x** (`<7.0`, was
  `<4.0`). The calibrated weights assume the SBERT coherence backend, which CI
  does not install, so it was checked by hand: on the same 103 sources,
  coherence under 3.4.1 (transformers 4.57) and 6.1.0 (transformers 5.18) is
  bit-identical.
- **Stale status docs refreshed to v1.9.0.** The September roadmap
  (`docs/piano_sviluppo_roadmap_2026-09.md`) gains a 4 October section on what
  1.8.0 and 1.9.0 shipped, current test and coverage numbers, and the open
  items found in a repo audit (alembic inside the image, T7, branch cleanup,
  threat-model items awaiting a decision). `CLAUDE.md` test counts (470
  collected, 449 unit passed) and the README roadmap line (it still said v1.6)
  are updated.
- **Docs alignment pass.**
  - README: shows how to use CATS from an LLM client through the MCP server,
    and lists `docs/mcp.md` in the documentation table.
  - Colab notebook: installs `cats-scoring` from PyPI instead of `main`, and
    its caveats quote the current future-holdout numbers (53 sources,
    concordance 0.750, or 0.762 with the domain penalty, measured with SBERT).
    It used to say "50 sources, concordance 0.78", from July. It also says that
    without the spaCy model `coherence` is flagged and forces human review.
  - `SUMMARY.md` (the GitBook table of contents) lists every document. It
    had stopped at July and missed 22 documents under `docs/`, including
    `docs/mcp.md` and the threat model.
  - `docs/compliance.md`: the accuracy roadmap gains a v1.7–v1.9 row (no
    scoring change).
  - `docs/english_stack_spike_2026-11.md` → `docs/english_stack_spike_2026-09.md`:
    the spike ran in September (#134), and the file was named and titled with
    the month it had been planned for. References are updated.
- **Dependency bounds raised** (Dependabot):
  - `redis>=8.1.0,<9.0` (was `<6.0`, #198). The integration tests use Redis
    for rate limiting and pass against 8.x.
  - `asyncpg>=0.31.0` (#199).
  - `pre-commit>=4.6.2,<5.0` (#201).
  - The `bert` extra allows `transformers` 5.x (`<6.0`, #200). CI does not
    install it, so it was checked by hand. With `SENTIMENT_BACKEND=bert`, the
    model really loads under 4.57.6 and 5.18.0, with no TextBlob fallback.
    Polarity on 2,518 snapshot texts and volatility on 103 sources are
    identical under both.

## [1.9.0] — 2026-10-02

Adds source comparison (`cats compare`, MCP `compare_sources`) and fixes the
domain-provenance false positive on established outlets with "suspicious" TLDs
(e.g. `open.online`) when the Tranco table is present. No change to signals,
weights or bands (ENGINE 1.4); deployments need no configuration change.

### Added
- **MCP tool `compare_sources`.** An LLM client can now rank 2 to 10 sources
  in one call instead of calling `score_source` repeatedly. It returns
  compact `ranked` rows, `errors` for sources that could not be scored, a
  `note` and the usual `disclaimer`. More than 10 URLs, or fewer than 2
  distinct ones, are refused, because each source costs a fetch plus NLP.
  The logic moved into the library as `cats.lite.compare_feeds`, together
  with `review_reason` and `COMPARE_NOTE`, so `cats compare` and the MCP tool
  share one implementation. `docs/mcp.md` documents the tool.
- **`cats compare`: rank several sources side by side.** Takes URLs as
  arguments and/or `--file` (one per line, `#` comments, duplicates dropped),
  scores each with `score_feed`, and prints a table sorted by score: band, main
  driver, the four raw signals, message count, and review/domain flags.
  - A source that fails (no feed, unreachable, unsafe URL, no usable messages)
    is listed under "Not scored" with its reason instead of aborting the run.
  - `--json` gives `{ranked, errors, note}`; `--source-type`, `--max-messages`,
    `--weights` and `--no-nlp` work as in `cats score`.
  - Exit code 0 if at least one source was scored, 3 if none, 2 on usage
    errors. A missing spaCy model is warned about once, under the table.
  - Every output carries the note that the ranking describes publishing
    behaviour, not truthfulness, and holds only within one run.

### Fixed
- **Established outlets on "suspicious" TLDs are no longer penalised.**
  `open.online`, a legitimate outlet labelled 85 in `data/labels.jsonl`, lost
  24 points because `.online` is in `SUSPICIOUS_TLDS`. A domain is now exempt
  from the `suspicious_tld` flag when the Tranco table is loaded and ranks it,
  unless it also imitates a brand (`typosquat`, `brand_on_bad_tld`).
  - Without the table, behaviour is unchanged, so a default install still
    flags Open. Shipping the table depends on the Tranco licence (open roadmap
    item).
  - Audit with the 2026-10-02 Tranco list:
    - 0 of the 35 suspicious-TLD clones in `data/disinfo_sources.csv` are ranked;
    - catalogue false positives fall from 26 to 23 of 5 053;
    - clone recall is unchanged (60 of 113);
    - the future holdout is identical (concordance 0.762).
  - Details: `docs/domain_provenance_maintenance_2026-10.md`. Scoring code
    path otherwise unchanged; `DOMAIN_PENALTY_WEIGHT` stays 0.6.
  - `tests/unit/test_adversarial.py`: one test assumed the Tranco file was
    absent; it now pins that state.

## [1.8.0] — 2026-10-02

**Upgrading a deployment:** three defaults changed (details under *Changed*).
`/docs`, `/redoc` and `/openapi.json` are off unless `CATS_API_DOCS=true`;
`trust_proxy_headers` defaults to `false`; nginx answers `403` on `/metrics`, so
Prometheus should scrape `app:8000` directly. Library and CLI users need no
change, but should install the Italian spaCy model
(`python -m spacy download it_core_news_lg`): without it results now list
`coherence` in `degraded_signals` and require human review. `score_feed`
and the MCP `score_source` now refuse URLs that resolve to non-public
addresses (`UnsafeURLError`, CLI exit 3; see *Security*). Scores are
unchanged: no signal, weight or band moved (ENGINE 1.4).

### Added
- **Dependency scanning (threat model T10).**
  - `.github/workflows/audit.yml` runs `pip-audit` on every PR, on push to
    `main` and weekly. A known vulnerability in `requirements.txt` fails the
    job. The development tools are reported only.
  - `.github/dependabot.yml` proposes updates for `pip` and GitHub Actions
    (weekly) and for the Docker base image (monthly).
  - `requirements.txt`: `cryptography>=50.0,<52.0` (was `>=42.0,<50.0`).
    49.0.0 is affected by GHSA-g6cj-pr64-35w5 in PKCS#7 decryption, which
    CATS does not use.
  - `nltk` GHSA-8mgp-746c-j5xp, which reaches CATS through TextBlob, has no
    fixed release. It is ignored in the workflow, with the reason written
    there.
- **Threat model, technical draft** (`docs/threat_model_2026-09.md`), the
  technical part of risk R8's "threat model — TODO". It is written from a read
  of the code, not a penetration test, and is for maintainer review. The R8 row
  and every `eu_ai_act/` file are left untouched.
  - **Covers:** scope, trust boundaries, assets, and the controls verified in
    code.
  - **11 rated threats with recommendations.** The medium ones:
    - one valid key can monopolise the single NLP thread with maximum-size
      requests;
    - `docker-compose.yml` publishes Postgres (`cats`/`cats`) and Redis (no
      password) on the host;
    - `trust_proxy_headers` defaults to on;
    - any tenant key can resolve that tenant's contests, and no reviewer
      identity is recorded;
    - the retention purge covers only `audit_logs`.
  - **Also:** SSRF and unbounded reads in feed fetching; no dependency or code
    scanning in CI; public OpenAPI docs; docs that claim JWT authentication,
    which the code does not have.

  Documentation only: no code or configuration change.
- **API load test** (`research/load_test_api.py`, results in
  `docs/load_test_2026-09.md`). The script measures latency percentiles,
  throughput and errors for `/evaluate` (10–500 messages, 1/4/16 concurrent
  clients) and `/batch`. It runs against a live app, uses real feed texts
  from a snapshot, and needs only `httpx`. Findings on a 4-vCPU container
  with one uvicorn worker:
  - **Cost per request:** about 25–40 µs per character of text, almost all of
    it spaCy NER in `coherence`. That is about 0.1 s for 10 messages and
    6–19 s for 500.
  - **Throughput collapse under concurrency:** at 10 messages it falls from
    9.3 to 1.3 req/s with 4 clients. The cause is reproduced in process:
    spaCy calls run in parallel threads are ~9× slower than sequential ones,
    and serialising them behind a lock restores the sequential speed.
    BLAS/OpenMP thread settings were ruled out.
  - **Proxy timeout:** a 1.68 MB body, under the 2 MB cap, took 36.9 s on
    the app and got `504` through nginx at 30 s.
  - **Resources:** about 1.1–1.35 GB RSS, and at most ~1.5 of 4 cores used.

  Recommendations are listed, not applied. Measurement only: no code, signal,
  weight or threshold change.
- **Timestamp sanity filter in `cats.calibration.merge_snapshots`.** New
  options `--not-before` / `--not-after YYYY-MM-DD` keep only messages dated
  within those whole UTC days, both inclusive. The same logic is available as
  `filter_by_timestamp()` for Python callers.
  - **Why:** the 13 Sep 2026 snapshot audit found feeds that mix old or
    mis-dated items into their "recent" window, such as `1970-01-01` parser
    defaults and 2022–2024 archive items. Those create multi-year fake gaps
    that distort `silence` and `volatility`. Until now the filter existed only
    in `research/snapshot_history_audit_2026-09.py`.
  - **Excluded sources:** a source the filter empties is left out, because
    the temporal split cannot place it. It is always named in the report.
  - **Flagged sources:** a source that loses more than half its messages is
    kept and flagged for a feed-health check.
  - **Defaults:** the filter is off by default. Without the flags, the merge
    output is byte-identical to before, so the shipped July calibration inputs
    stay reproducible.
  - **Verified:**
    - on the 62 committed snapshots with the audit's
      `[2026-06-01, 2026-09-13]` window, the output matches the research
      script's cleaned records exactly (102 sources, the same 8 emptied);
    - with `--not-after 2026-09-25` it yields 100 sources with ≥ 10 clean
      messages (99 on 13 Sep).
  - **Scope:** calibration dataset only. No signal, weight, threshold or
    `ENGINE_VERSION` change.
- **Roadmap update, September 2026** (`docs/piano_sviluppo_roadmap_2026-09.md`,
  in Italian). It covers the state at v1.7.0 (future-holdout figures, tests and
  coverage, data, open human TODOs), then three phases: closing open work, then
  data, first users and API hardening, then the January 2027 recalibration and
  v2.0. It ends with the main risks. Fase 1 items already done are ticked with
  their PRs. The launch plan stays out of the repository. The July roadmap
  stays as the July snapshot and now points to the update; README, `SUMMARY.md`
  and `docs/README.md` link the new file. Documentation only: no signal,
  weight, threshold or `ENGINE_VERSION` change.
- **Unit tests for the coherence backends and calibrated-weights loading.**
  `tests/unit/test_coherence_backends.py` drives both coherence backends with a
  fake spaCy pipeline and a fake `sentence_transformers` module — mean Jaccard of
  consecutive pairs, PER/ORG/GPE/LOC-only filtering, case normalisation,
  confidence cap, cosine clamping, inference-error fallback to NER, and SBERT
  model caching / no-retry after failure. `tests/unit/test_weights_loading.py`
  covers `CATS_WEIGHTS_FILE`: the shipped file shape and a bare table, per-group
  fallback to the static estimates, returned copies, and fallback on a missing,
  malformed-JSON or non-summing file. Unit coverage: `signals/coherence.py`
  52% → 100%, `scoring/weights.py` 64% → 98%. No production code changed.
  **Known gap pinned, not fixed:** a structurally wrong weights file (top level
  or a group that is not a mapping) raises `AttributeError` instead of falling
  back to the static weights as the loader's docstring promises, so every
  evaluation would fail; `cats/scoring/weights.py` is maintainer-gated, so the
  test pins the current behaviour until a deliberate fix.
- **Technical whitepaper v1.1** (`docs/CATS_WhitePaper_Tecnico_v1.1.docx`),
  the source for the Zenodo deposit. v1.0 (March 2026) is kept as the
  historical record. What changed: a new **§1.4** positioning CATS against the
  literature (the source/claim/support/dependence taxonomy, behavioural
  reliability as prior art, the relationship to the Admiralty Code, why no LLM
  produces the score); a new **§5.4** with the measured validation figures
  (concordance 0.750 / 0.762, Spearman +0.554, macro-F1 0.692, and recall
  0.333 with precision 1.000 on the unreliable class) and the caveats that go
  with them; the domain-provenance penalty in §2.2; the 96 h silence threshold
  in §4.3; calibrated-vs-static weights and the SBERT requirement in §5.2; the
  risk and roadmap tables realigned; the repository URL in Appendix D fixed
  (it pointed at a non-existent `github.com/cats-project/cats`) plus 12
  academic references added.
- **Most importantly**: v1.0 asserted in three places that CATS "is classified
  as a limited-risk AI system", citing Art. 6(2)/Annex III once and Art. 50
  once. That determination has never been made —
  `docs/eu_ai_act/classification.md` records it as **pending legal
  determination**, and the qualification is use-dependent. All three passages
  now state that the classification is not determined and point at the
  worksheet. No classification was chosen here: an invented legal claim was
  replaced with the actual state.
- v1.1 also passes OOXML schema validation, which v1.0 did not (misordered
  child elements in `styles.xml`, `numbering.xml`, `document.xml`, `app.xml`).
- **Four overclaims carried over from v1.0 removed from v1.1** before the PDF
  export: the disclaimer box said "i parametri non sono calibrati
  empiricamente", contradicting §5.4 (it now says the aggregation weights are
  calibrated and validated on the 53-source temporal holdout, the band
  thresholds are not); the Conclusions called the system "production-ready";
  the GDPR bullet of the regulatory section claimed the endpoints "garantiscono
  la piena conformità" (conformity is now left to each adopting organisation);
  and the Executive Summary called the API "GDPR-compliant" twice (text and
  key-figures table, now "documentati", matching the README badge). Text-only
  edits in `word/document.xml`; structure, formatting and schema validity
  unchanged.
- **`cats.calibration.fetch_snapshots` + `make snapshots-download`** (Task 25):
  downloads the RSS snapshots from the new data repository
  `Leapfrog-LSA/cats-snapshots` into `data/snapshots/`, verifying every file
  against the repository's `SHA256SUMS` manifest. Files already present with a
  matching hash are skipped; a local file that differs is never overwritten
  (the remote copy is saved as `<name>.remote` for a `merge_snapshots` union and
  the command exits non-zero); manifest entries are restricted to
  `snapshots/labelled_sources_<date>.jsonl`, so a manifest cannot write outside
  the destination. `--ref` pins a data-repo commit for reproducible runs.
- **Per-class F1 on the low tail in the eval harness**
  (`cats.calibration.evaluate`). Alongside Spearman, concordance and band
  agreement, the report now splits sources into `unreliable` (bands
  `low`/`very_low`) and `reliable` and reports precision, recall and F1 for
  each, plus their macro-F1. The split is derived from `determine_band`, so
  it follows the shipped band cutoffs and adds no second threshold; a class
  absent from the data reports `n/a`, never a misleading `0.0`. Rank metrics
  average over the whole range and can stay high while the low tail is
  missed — on the 06-Jul future holdout with the shipped calibrated weights,
  concordance 0.750 comes with **unreliable recall 0.333** (5 of 15 flagged;
  precision 1.000 on those 5, macro-F1 0.692). Measurement only: no signal,
  weight, threshold or score is touched, and `ENGINE_VERSION` is unchanged.
- **Zenodo deposit checklist for the whitepaper** (Task 21). New
  `docs/zenodo_deposit_checklist.md`: PDF-conversion checks, a Zenodo
  metadata field table sourced from `CITATION.cff`/`LICENSE`, the
  GitHub↔Zenodo auto-DOI-on-release decision, and the post-publish steps
  (DOI into `README.md`/`CITATION.cff`). The actual `.docx`→PDF conversion
  and Zenodo deposit remain a human step — no CATS code touched.
- **Observatory aggregate report — option (a) only** (Task 23,
  `research/observatory_aggregate.py`). Merges `data/snapshots/*.jsonl`
  (reusing `cats.calibration.merge_snapshots`), scores every source with
  the unchanged production pipeline (`cats.lite.score` — zero signal logic
  here), and writes `docs/observatory/<date>.md`: source count, band
  distribution and per-signal median grouped by `source_type`, detected
  language, and a best-effort ccTLD-derived country label. **Never a
  source name, URL or domain** — `_check_no_identifiers` asserts this
  before writing, independently exercised by
  `tests/unit/test_observatory_aggregate.py`. Per the maintainer's explicit
  decision, only this aggregate-only option is implemented; the two
  named-source options from the plan are not — pending legal review, not
  executed without separate written instruction.

### Changed
- **API docs and OpenAPI schema are opt-in (threat model T8).** `/docs`,
  `/redoc` and `/openapi.json` were served by default, and the public nginx
  proxied them, which mapped the whole API surface for any visitor.
  - They are now served only when `CATS_API_DOCS=true` (bare `API_DOCS` also
    accepted); otherwise the app returns `404`.
  - **Behaviour change:** set `CATS_API_DOCS=true` in local development to
    get them back. `.env.example` sets `false`.
  - `/health` is unchanged, including the version it reports.
  - New tests in `tests/unit/test_api_docs.py` cover:
    - off by default, and both setting spellings;
    - the app follows the setting;
    - `404` when disabled and `200` when enabled for all three paths;
    - the enabled schema lists the scoring routes.
- **Deployment defaults hardened (threat model T2 and T3).**
  - **`docker-compose.yml` binds Postgres (5432) and Redis (6379) to
    `127.0.0.1`.** Before, it published them on every interface, with
    Postgres `cats`/`cats` and Redis without a password: on a host without a
    firewall both were reachable from outside, bypassing nginx and the app.
    Local development and tests still reach them from the host.
  - **Passwords from `.env`.** `POSTGRES_PASSWORD` now comes from `.env`,
    with the development fallback `cats`. A new `REDIS_PASSWORD`, when set,
    makes Redis require it; the healthcheck authenticates too. Set both for a
    real deployment and repeat them in `DATABASE_URL` / `REDIS_URL`, as the
    new comments in `.env.example` explain.
  - **`trust_proxy_headers` now defaults to `false`** (was `true`).
    `docker-compose.yml` enables it for the app, next to the nginx that
    overwrites `X-Forwarded-For`. `.env.example` still sets it to `true`.
    **Behaviour change:** a deployment behind another proxy that relied on the
    old default must set `TRUST_PROXY_HEADERS=true`, and only if that proxy
    overwrites the header. Otherwise client IPs in the audit log and the
    failed-authentication limiter fall back to the proxy's address.
- **RSS snapshots moved out of this repository** (Task 25). New daily
  snapshots are collected in `Leapfrog-LSA/cats-snapshots`; the weekly
  `collect-rss.yml` workflow that committed them to `main` is removed here. The
  67 snapshots already committed (2026-07-02 → 2026-09-30) stay under
  `data/snapshots/` unchanged — calibration results and research scripts cite
  them by path — and are also in the data repository. `data/snapshots/*.jsonl`
  is now git-ignored, so downloaded snapshots cannot be committed back by
  accident (tracked files are unaffected).
- **nginx no longer serves `/metrics` (deployment behaviour change).** The
  app's `/metrics` is unauthenticated, and until now the bundled
  `deploy/nginx.conf` proxied it to anyone. The restriction existed only as a
  commented-out allow-list of private ranges. That allow-list would itself have
  been unsafe: behind Docker's userland proxy an external client can reach
  nginx from the bridge gateway (`172.x.0.1`), inside `172.16.0.0/12`.
  - The location is now `deny all`, so a request through the proxy gets `403`.
  - Prometheus should scrape `http://app:8000/metrics` on the internal compose
    network. **If you scraped through nginx, repoint the scraper**, or allow
    its IP explicitly as the config comment explains.
  - Checked against a live nginx and app: `/metrics`, `/metrics?x=1`,
    `//metrics`, `/%6Detrics`, `/./metrics` and `/v1/../metrics` all return
    `403`; `/metrics/` only redirects to `/metrics`; `/health` still returns
    `200`, and the app itself still serves `/metrics` directly.
- **`docs/api.md`: request limits, rate limits and status codes documented.**
  - A new *Limits and errors* section covers:
    - the 2 MB body cap (`413`, set in nginx only);
    - the schema limits: 500 messages per evaluation, 10 000 chars per
      message, 50 items per batch, and the contest text lengths (`422`,
      returned as an RFC 7807 problem document);
    - both rate-limit layers (`429`);
    - `401` / `404` / `409` / `500`.
  - The `/evaluate` response example still showed the pre-August thresholds
    (`volatility` 0.4, `silence` 72 h); it now shows 0.3 and 96 h, with the
    `source_type` the silence signal actually reports.
- **Cloud setup: integration-test database steps.** `docs/cloud_setup.md` §2
  and `CLAUDE.md` said to start Postgres and Redis and run `alembic upgrade head`.
  But a fresh container has neither the `cats` role nor the `cats_test`
  database, so every integration test failed with `InvalidPasswordError`, which
  reads like a wrong password. The docs now give two idempotent commands that
  create both, with the CI `test` job's values. They also note three more
  things:
  - `alembic upgrade head` needs all four test env vars exported;
  - the tests themselves do not depend on it, because their fixture runs
    `create_all`;
  - re-running the integration suite within 60 s hit the Redis-backed rate
    limiter (`429` instead of 404/422). The test fixture now clears it; see
    *Fixed* below.

  Verified from an empty Postgres by running the documented block verbatim,
  twice: 367 passed, 5 skipped. Documentation only.
- **`CITATION.cff` prepared for the Zenodo deposit** (Task 21). Adds `doi:` and
  `preferred-citation` as commented `TODO [umano]` blocks, with a note to use the
  **concept** DOI (which always resolves to the latest version) rather than a
  version-specific one, and a reminder that a paper citation wants real personal
  names rather than the organisational `name:` the software entry uses. Nothing is
  active yet: the file still parses to exactly the fields it had before, and the
  maintainer fills the placeholders in after depositing.
- **README now states the SBERT requirement** instead of implying the optional
  backends are merely nicer. `data/calibrated_weights.json` was calibrated with
  `COHERENCE_BACKEND=sbert`; on the default spaCy-NER backend `coherence` is
  close to inert (mean 1.7 / sd 5.3 against SBERT's 23.3 / 11.6), so a default
  install forfeits ~0.40 of the news weight and lands nearer ≈0.62 concordance
  than 0.750. New *The coherence backend matters* section with the install
  steps, a note that the backend falls back to NER **silently**, and a line
  under *Honest limits*. `.env.example` already carried this warning; the README
  did not. The *See it run* block is regenerated under `COHERENCE_BACKEND=sbert`
  — verified via `sbert_loaded` and `metadata["backend"] == "sbert"`, not
  assumed. No code, signal, weight or threshold changes.
- **CI and release workflows: GitHub Actions updated** (Dependabot,
  [#178](https://github.com/Leapfrog-LSA/CATS-Contextual-Ambiguity-Trust-Scoring/pull/178)).
  `actions/checkout` and `actions/setup-python` v7, `codecov/codecov-action` v7,
  `actions/upload-artifact` v7 and `actions/download-artifact` v8, and
  `star-history-action` 1.0.6. The artifact actions run only in `release.yml`,
  so this release is their first real run.
- **Codecov upload uses `files:`.** `codecov-action` v7 no longer has the
  `file:` input that `ci.yml` passed; it is now `files: coverage.xml`.
- **Dependency floors raised** (Dependabot,
  [#180](https://github.com/Leapfrog-LSA/CATS-Contextual-Ambiguity-Trust-Scoring/pull/180)–[#183](https://github.com/Leapfrog-LSA/CATS-Contextual-Ambiguity-Trust-Scoring/pull/183)).
  Runtime: `alembic>=1.20.0,<2.0`. Development only: `pytest-cov>=7.1.0,<8.0`,
  `mypy>=2.3.1,<3.0`, `isort>=9.0.1,<10.0`. Lint and the unit suite pass
  unchanged on the new tools.
- **`SECURITY.md`: 1.8.x is the supported version** (it still listed 1.6.x).
- **README "Try it in 30 seconds" installs the Italian spaCy model**
  (`python -m spacy download it_core_news_lg`). It also explains what happens
  without it, and that a feed URL can be passed directly when autodiscovery
  fails (e.g. repubblica.it).
- **The `high` band no longer reads "Usable for OSINT".** It now reads "Lower
  review priority; still cross-check key claims" in the README, `docs/api.md`
  and the MCP `explain_bands` tool. The README adds that a high band means
  consistent publishing behaviour, not truthful content. A source that
  publishes disinformation on a steady schedule can score high: the roadmap
  already records that 2 of 3 unreliable sources escape, and an Italian
  NewsGuard spot-check (15 sources, single feed snapshot) showed the same.

### Fixed
- **API throughput collapsed under concurrent requests.** `/evaluate` and
  `/batch` ran the `coherence` signal (spaCy NER, or SBERT) on the shared
  default thread pool. spaCy's `nlp()` slows down sharply when several threads
  call it at once, so concurrent requests made each other slower. At 10
  messages, 4 clients got 1.3 req/s instead of 9.3
  (`docs/load_test_2026-09.md`).
  - `coherence` now runs on one dedicated thread shared by all requests
    (`_NLP_EXECUTOR` in `cats/api/routes/evaluate.py`). The other signals stay
    parallel.
  - **Re-measured:**

    | Scenario | Before | After |
    |---|--:|--:|
    | 10 msgs, 4 clients | 1.26 req/s | 10.45 req/s |
    | 10 msgs, 16 clients | — | 10.28 req/s |
    | 50 msgs, 4 clients, median latency | 18.6 s | 1.9 s |
    | 50 msgs, 16 clients, median latency | 83.5 s | 3.7 s |

  - **Scores unchanged:** four fixed payloads gave byte-identical responses
    before and after.
  - **New tests** in `tests/unit/test_nlp_serialization.py`: coherence never
    overlaps across concurrent evaluations and runs on the dedicated thread,
    while the other signals still run in parallel.
  - Scheduling only: no signal, weight, threshold or `ENGINE_VERSION` change.
- **Integration tests failed on a quick re-run.** The API's rate limiter keeps
  its sliding windows in Redis (30 requests per 60 s), and they outlive a test
  run. The third run of `tests/integration/` inside a minute started with a full
  window, so 12 tests got `429 Too Many Requests` instead of the 404/422 they
  assert. The `client` fixture in `tests/integration/test_api.py` now deletes
  the `ratelimit:*` keys before every test. It deletes only those keys, not the
  whole Redis database, so a `REDIS_URL` pointing at a shared instance keeps its
  other data. `docs/cloud_setup.md` is updated to match. CI was never affected,
  because it starts from an empty Redis. Test code only; the rate limiter is
  unchanged.
- **Three unit-test modules could not be run on their own.**
  `tests/unit/test_signals.py`, `test_sentiment.py` and `test_build_dataset.py`
  reach `cats.core.config.Settings` at import time. They never set the four
  variables it requires, so run alone without them exported they failed at
  collection with a pydantic `ValidationError`. They only passed in a full run
  because an earlier module had already set the variables. The new
  `tests/unit/conftest.py` sets the same `setdefault` test values the other unit
  modules use, before any unit module is imported, so every module in
  `tests/unit/` now runs alone. Exported values (the CI `test` job's) still win,
  and the integration suite keeps its own database URL: the file sits in
  `tests/unit/`, not `tests/`. `CLAUDE.md` and `docs/cloud_setup.md` now
  describe this. No production code changed.
- **The offline weights loader crashed on a non-mapping `weights` table.**
  `cats.calibration.evaluate.load_weights_file` (used by `python -m
  cats.calibration.evaluate` and `cats.calibration.report --weights`) already
  fell back to the static WP 4.1 weights for a top-level list or a malformed
  group, but `{"weights": [...]}` or `{"weights": "..."}` raised `AttributeError`.
  It now treats such a file like one without the groups: every group gets the
  static estimates, the same as the live loader in `cats.scoring.weights`.
- **A structurally wrong calibrated-weights file failed every evaluation.**
  `cats.scoring.weights._calibrated_table` promises to fall back to the static
  WP 4.1 weights when `CATS_WEIGHTS_FILE` holds invalid contents, but it only
  caught `ValueError`/`KeyError`/`TypeError`: a file whose top level, `weights`
  table or a group was not a mapping (e.g. `{"weights": {"news": null}}`) raised
  `AttributeError` — and since `lru_cache` does not cache exceptions, every
  `get_dynamic_weights` call, i.e. every evaluation, raised again. It now falls
  back to the static weights and logs `calibrated_weights_invalid`, like every
  other invalid file. Error handling only: a valid weights file loads exactly as
  before, so scores and `ENGINE_VERSION` are unchanged. The four shapes that
  `tests/unit/test_weights_loading.py` pinned as a known gap now sit in its
  fallback test.
- **`docs/compliance.md` reported pre-August thresholds as current.** Its
  limitations section still gave volatility spike 0.4 and silence 72 h as the
  operating thresholds, with the retuned values listed as "candidates pending
  recalibration"; both were retuned in Aug 2026 (0.3 and 96 h), each with its own
  recalibration and future-holdout revalidation. It now states the current values,
  links the two retune findings, and names what is still uncalibrated: the band
  cutoffs 80/60/40/20 and any per-source-type silence threshold. The accuracy row
  no longer calls the silence threshold an initial estimate.
- **Two fallback tests failed whenever the optional NLP extras were installed.**
  `test_sbert_backend_falls_back_when_unavailable` and
  `test_falls_back_to_textblob_when_unavailable` asserted the SBERT→NER and
  BERT→TextBlob fallbacks by relying on `sentence-transformers` / `transformers`
  *not* being installed: with `requirements-sbert.txt` present the real models
  loaded and both failed (reproduced: 2 failed / 317 passed). They now force the
  absence with a `None` entry in `sys.modules`, so the import raises `ImportError`
  in any environment: 319 passed both with and without the extras.
- **`cats score --json` now emits parseable JSON.** structlog is unconfigured in
  the CLI and its default logger prints to *stdout*, so the spaCy-load and
  feed-discovery lines landed in front of the report — under `--json` that made
  the output unparseable (`cats score <url> --json | jq` failed on the first log
  line) and in human mode it interleaved log records with the result. The CLI now
  redirects stdout to stderr for the duration of the scoring call, so stdout
  carries the result and nothing else. No global logging state is mutated: the API
  keeps its own JSON logging config in `cats.api.main`. Stray `print()` output
  from any dependency is captured the same way.
- **A missing spaCy model no longer passes silently.** Without
  `it_core_news_lg`, `coherence` returns a neutral 50 at zero confidence, and
  that value still enters the weighted mean at full weight (~0.40 for news). On
  ansa.it the score moved from 58.0 to 75.5 and the band from `medium` to
  `medium_high`, and nothing said so: the review flag only looked at
  low-confidence signals below a score of 50. The README's 30-second install
  never mentioned the model, so this was the default first-run experience.
  - New `degraded_signals()` in `cats.scoring.engine` names signals whose
    fallback reason means "not measured" (`nlp_unavailable`; too little input
    stays with the evidence check).
  - `requires_human_review` is now `True` whenever a signal was not measured.
    This applies to the library, the CLI, the MCP server and the API's
    `requires_review`.
  - `cats.lite.score` / `score_feed` return `degraded_signals` (a list, empty
    when everything was measured) and add `explanation.degraded_warning` with
    the install command.
  - `cats score` prints `Review required: signal(s) not measured: coherence`
    and a warning line with the fix.
  - **Scores are unchanged**: the neutral value still counts, as before.
    Dropping it from the mean would change scoring semantics and need
    recalibration.

### Security
- **Feed fetching refuses internal addresses (threat model T9).** `score_feed`,
  the MCP tool `score_source` and the RSS collector fetched any URL they were
  given, followed redirects unchecked and read the whole body before checking
  its size. Through the MCP server the URL comes from an LLM, so a
  prompt-injected URL could reach loopback, private networks or a cloud
  metadata endpoint.
  - New `cats/core/url_guard.py` (standard library only). `check_url`
    accepts only http(s), resolves the host and refuses the URL unless every
    address is globally routable.
  - `fetch_feed` follows redirects itself (at most 5) and checks each hop
    before requesting it. The httpx clients in `cats.lite` and the collector
    no longer auto-follow.
  - The `curl` fallback for WAF 403s no longer uses `-L`. It follows
    redirects one checked hop at a time, adds `--proto =http,https` and
    `--max-filesize`, and reads status and redirect target from stderr.
  - The body is streamed and the read stops once it passes `max_bytes`.
  - `score_feed` raises `UnsafeURLError` (a `ValueError`, re-exported from
    `cats.lite`) for an unsafe URL or redirect, and `cats score` exits 3. An
    unsafe `<link rel="alternate">` on a page is skipped, not fetched.
    `score_feed(..., allow_private=True)` lifts the address check for
    deliberate local use.
  - Residual risk, documented in the threat model: DNS rebinding between the
    check and the fetch.
  - Checked against the live registry: a full collector run with old and new
    code gave the same sources, except one 429 rate limit that the old code
    also hit on retry. Human Rights Watch, which needs the curl fallback plus
    a redirect, still collects (20 messages).

## [1.7.0] — 2026-09-16

### Changed
- **README rewritten to one screen** (Task 18). Cuts `README.md` from ~270 to
  ~130 lines: leads with a real `cats score` output, a 30-second try-it (CLI +
  `score_feed` + Colab), a 5-line real-world use case, and a 5-line honest
  limits section, all linking out to `docs/` for the full detail (nothing
  removed — the 20-row documentation table, the full API JSON example, the
  architecture diagram and the versioned roadmap tables all already live in
  `docs/api.md`, `docs/architecture.md`, `docs/README.md` and
  `docs/piano_sviluppo_roadmap_2026-07.md`). Internal shorthand (WP 4.1/4.3,
  ENGINE 1.4, R3/R5) dropped from the top-level README; `.gitbook/`/
  `SUMMARY.md` untouched. Star-history markers preserved.

### Added
- **`cats.lite.score_feed(url)`** (Task 16). Scores a source directly from its
  RSS/Atom feed: fetches `url`, and if it is not itself a feed, discovers one
  via the page's `<link rel="alternate">` tags or well-known paths (`/feed`,
  `/rss`, `/feed.xml`, `/rss.xml`, `/atom.xml`, `/index.xml`), then calls
  `score()` on the extracted messages. Raises `FeedNotFoundError` (host
  answers, no feed found) or `FeedFetchError` (host unreachable); reuses
  `cats.calibration.collect_rss.fetch_feed`/`parse_feed` rather than
  duplicating feed handling. See `docs/api.md` → *Library: scoring from a
  feed*.
- **`cats score <url>` CLI** (Task 17, `cats/cli.py`). Thin `argparse` wrapper
  over `cats.lite.score`/`score_feed` — no signal logic outside `cats/signals`.
  `cats score <url-or-feed> [--source-type news|default] [--json]
  [--max-messages N] [--weights FILE] [--no-nlp]`, or `cats score --messages
  FILE.jsonl [...]` for already-structured input. Human-readable output by
  default (score, band, primary driver, per-signal breakdown, language and
  evidence flags, a `Review required:`/`Domain red flags:` line when
  applicable, and the WP 4.1/4.3 ordinal disclaimer); `--json` prints
  `score()`'s/`score_feed()`'s raw result. Exit codes: `0` ok, `2` bad
  arguments, `3` feed not found/unreachable, `4` no valid messages. `cats
  --version` prints `cats.__version__`. Installed via `[project.scripts]`
  (`pip install -e .` → `cats`); no new dependencies.
- **Snapshot history audit** (`research/snapshot_history_audit_2026-09.py`,
  `docs/snapshot_history_audit_2026-09.md`). First full merge of all 50
  snapshots accumulated since 2026-07-02 (previously only ever merged in
  same-day collision pairs), checking Fase B's "≥100 sources with
  multi-month history" exit bar. Raw numbers look like a pass (109 sources,
  median 72-day span), but a monthly histogram of all messages shows a
  sharp break: January-May 2026 combined contribute only 109 of 107 976
  deduplicated messages, and some feeds interleave clearly mis-dated content
  into their "recent" window (a CNET item defaulting to the 1970 epoch, a
  1994 LA Times item, a source — Il Corriere della Sera — where 97.7% of its
  collected messages turn out to date from 2022-2024, not 2026). A
  data-driven sanity filter (drop messages outside 2026-06-01 to today)
  removes 0.61% of messages overall but reduces 8 sources to zero usable
  messages entirely — all previously-known low-reliability/disinfo-labelled
  sources whose feeds are effectively dormant, not actively publishing.
  Net result: 99 genuinely usable sources, one short of the Fase B bar, not
  the 109 the raw count suggested. No production code or shipped dataset
  changed; the cleaned merge is a derived, gitignored artifact
  (`data/snapshots_merged_clean_2026-09.jsonl`, regenerate via the script)
  for a future Fase D recalibration attempt.
- **English NLP stack research spike — not shipped** (Task 27,
  `research/english_stack_spike.py`, `docs/english_stack_spike_2026-09.md`).
  Compares the shipped Italian-optimised stack (`it_core_news_lg` NER
  coherence, TextBlob + Italian negation correction for volatility) against
  `en_core_web_lg` + plain TextBlob on the future holdout's English-marker
  subset (34 of 53 sources — `cats.pipeline.language.detect_language` has no
  `"english"` category, so the spike adds its own local marker-word
  heuristic, not proposed for production). Result: concordance 0.691 → 0.724,
  Spearman 0.434 → 0.479 — a real, consistently-signed gain, but on n=34 with
  an unvalidated language heuristic and a spaCy-model-version confound
  (`en_core_web_lg` 3.8.0 vs. shipped `it_core_news_lg` 3.7.0). Flagged as
  the most promising of the recent NLP-adjacent spikes, revisit at a larger
  future holdout. **No changes to `cats/signals/*` or the calibrated
  weights** — the spike imports and reconfigures `cats.signals.coherence`'s
  model and reimplements volatility's polarity step locally.
- **`data/human_labels.jsonl` schema + ingest script** (Task 28,
  `cats/calibration/human_labels.py`). Empty registry file for human
  score-disagreement verdicts (from the score-feedback issue template, the
  demo, or an API-contest channel): `source_url`, `domain`, `cats_score`,
  `cats_band`, `engine_version`, `cats_version`, `human_band`, `reason`,
  `date`, `provenance` (`issue|demo|api_contest`), `issue_url` (required for
  `provenance: issue`). `validate(path)`/`append(record)`/`load(path)`
  enforce the schema — `cats_band` must match `determine_band(cats_score)`,
  bands must be one of the five valid ones, dates ISO-8601 — and `append`
  never partially writes an invalid record.
  **Validation-only by design: never fed into a signal or the weighted
  aggregation** (that would be leakage — the same disagreement would both
  grade and train CATS). `research/ingest_score_feedback.py` parses a saved
  GitHub issue body into a draft record (printed for review by default;
  `--append` only writes once it validates and consent was given). See the
  new `data/human_labels.jsonl` section in `data/README.md`.
- **Score-feedback issue template** (Task 26,
  `.github/ISSUE_TEMPLATE/score_feedback.yml`). A GitHub issue form for "this
  score doesn't look right": source URL, command/call and version used,
  score/band obtained vs. expected, reasoning, and an explicit opt-in consent
  checkbox to add the (anonymised) case to `data/human_labels.jsonl` for
  future calibration/validation — never as direct signal input.
  `.github/ISSUE_TEMPLATE/config.yml` (new) links to Discussions for
  open-ended questions; existing bug-report/feature-request templates
  unchanged. `CONTRIBUTING.md` gained a "Reporting a score disagreement"
  section pointing to the new template.
- **Public demo (Gradio, for Hugging Face Spaces)** (Task 19,
  `examples/demo/app.py`). URL field + `source_type` selector + button; shows
  score/band, primary driver, per-signal breakdown, methodology, and
  language/evidence/domain-provenance warnings, with the ordinal-score
  disclaimer always visible and a link back to the repo. Thin UI over
  `cats.lite.score_feed` — no signal logic here. In-memory per-session rate
  limit (~10 requests/minute); no user data collected or persisted —
  requests are scored and discarded. `load_nlp=True` degrades silently if
  the spaCy model isn't installed (same graceful-degradation behaviour as
  the rest of CATS). `examples/demo/README.md` has local-run and
  Hugging-Face-Space deploy instructions, including how to add
  `it_core_news_lg` to the Space build. Not part of the normal test surface;
  `tests/unit/test_demo_imports.py` skips via `pytest.importorskip("gradio")`
  when the (non-core) `gradio` dependency isn't installed.
- **MCP server** (Task 20, `cats/mcp_server.py`). Exposes CATS scoring as MCP
  tools for an LLM client: `score_source(url, source_type="default")` →
  `cats.lite.score_feed`, `score_messages(messages, source_type="default",
  url=None)` → `cats.lite.score`, and a static `explain_bands()` reference.
  Every response carries a `disclaimer: "Ordinal score, not a probability (WP
  4.3)"`. Thin wrapper — no signal logic outside `cats/signals`. Run via
  `cats-mcp` (stdio) after `pip install cats-scoring[mcp]`; the `mcp` package
  is an optional extra imported lazily inside `main()`, so importing the
  module (and running its tests) never requires it — a missing extra exits
  with a clear message instead of a raw `ImportError`. See
  [docs/mcp.md](docs/mcp.md) for the Claude Code configuration snippet and
  full tool reference.

### Fixed
- **Domain-provenance list/coefficient maintenance** (roadmap item 12,
  `docs/domain_provenance_maintenance_2026-09.md`). A false-positive audit
  against the full 5 275-source `data/Fonti_OSINT.csv` catalogue (not
  previously checked — every prior validation only measured effect on the
  53-source labelled holdout) found two real precision gaps: (1) four
  `SUSPICIOUS_TLDS` entries (`co`, `in`, `me`, `ws`) are real national
  ccTLDs with substantial legitimate use (0.85% of the catalogue for `in`
  alone) despite documented real clone use too — moved to a new
  `AMBIGUOUS_CCTLDS` set gated behind Tranco-unranked corroboration, same
  pattern as the existing popularity bonus; (2) the fixed edit-distance-≤2
  typosquat check over-triggered on short brands (`ansa.it` alone
  false-flagged 6 unrelated legitimate domains) — now length-tiered,
  requiring distance 1 for brands of 7 characters or fewer. Catalogue
  false-positive rate: 0.68% → 0.53% (36 → 28 of 5 275). `MAJOR_BRANDS`
  also gained 7 real Doppelganger targets missed by the original
  extraction. `DOMAIN_PENALTY_WEIGHT` (0.6) re-swept and confirmed
  sign-stable on a 0.3–2.0 plateau — unchanged. Future-holdout concordance
  unchanged (0.762) when the Tranco table is present; a documented tradeoff
  makes that specific gain conditional on `make tranco-download` having
  been run (not automated anywhere in this repo). Also fixed a latent test
  bug this audit surfaced: two tests relied on the ambient absence of
  `data/tranco_top1m.csv` rather than mocking it, the same fragility class
  as the pre-existing SBERT/BERT backend-availability tests.

### Added
- **Volatility source-relative (z-score) normalization research spike —
  result: not shipped, promising lead flagged for revisit**
  (`research/volatility_normalization_spike.py`,
  `docs/volatility_source_relative_spike_2026-08.md`). Raised in review:
  the current spike threshold is global (same cutoff for every source
  regardless of its natural tone variance); tested normalizing each
  sentiment delta against the source's own mean/std instead. At one point
  in the sweep (k=1.5) this beats production on both splits (train −0.326,
  holdout −0.210 vs. the shipped −0.141/−0.151) — but one step away in the
  same grid (k=2.0) the sign flips positive and gets stronger positive
  still at k=2.5, the same instability pattern that disqualified
  `claim_density` in the content-credibility spike. A hybrid
  (absolute-floor + z-score) design reaches an even stronger holdout ρ
  (−0.352) at the same k=1.5 but shows the identical flip at k=2.0 across
  every floor tried — the instability is a property of the z-score
  threshold itself, not the near-zero-variance edge case the floor was
  meant to guard against. Not shipped on this evidence; flagged as the
  most promising of the recent spikes (unlike the two rejected below) —
  the sign-flip's consistency across 5 independent floor settings suggests
  a real "grading a source on its own curve" mechanism worth re-testing
  once a larger future holdout can tell a genuine k-dependent effect apart
  from a sample artifact.
- **CRED-1 cross-check reference tools (`research/`), evaluated and not
  integrated into any pipeline.** `data/cred1_current.csv` is a snapshot of
  [CRED-1](https://github.com/aloth/cred-1) (© Alexander Loth, CC BY 4.0,
  aggregating OpenSources.co and the Iffy.news Index). Considered as a
  calibration/watchlist source and rejected for that purpose: its
  category/credibility_score taxonomy doesn't map onto `cats_flag`/
  `evidence_level`, there's no import pipeline, and coverage of domains CATS
  already tracks is thin. Kept only as a manual, read-only reference:
  `research/cred1_lookup.py` looks up one domain by hand;
  `research/compare_satire.py` and `research/compare_all_flags.py` compare
  its labels against `data/disinfo_sources.csv` domain-by-domain. Findings
  from that comparison (14/114 CATS domains covered, 5/14 — 36% — disagree,
  zero coverage of the 50 Doppelganger clone domains) are in
  `data/README.md`.
- **`domain_provenance` popularity corroboration.** A domain already flagged
  by an existing structural rule (free-host/suspicious-TLD/typosquat) that is
  also absent from the Tranco top-1M now gets a +15 corroboration bonus.
  Deliberately never a standalone trigger: a 25-source sample of
  `data/Fonti_OSINT.csv` found 24% of legitimate catalogue sources (government
  subdomains, regional open-data portals, niche outlets) have no Tranco rank
  at all, so "unranked" alone would mislabel real institutional sources.
  The popularity table itself is **not committed** (22 MB, 1M rows) — fetch it
  with the new `make tranco-download` before evaluating URLs, same pattern as
  `make nlp-download` for the spaCy model; without it the signal degrades
  cleanly to pre-corroboration behaviour (unit tests mock the table instead
  of depending on the download). Re-validated through the production path
  (`research/validate_domain_penalty.py` on the 06-Jul future holdout, n=53,
  with the table present): aggregate concordance/Spearman unchanged
  (0.762/0.578, identical with and without the corroboration bonus) — the
  three already-corrected sources get a sharper penalty, no pairwise
  ranking flips on this holdout. `cats/signals/domain_provenance.py`,
  `cats/signals/types.py`, `cats/core/config.py`, `Makefile`.

### Fixed
- **Silence's 72h anomaly threshold was short of its plateau** — a sweep
  (`research/gaming_volatility_diagnosis_spike.py`) found rho strengthens
  monotonically from 24h to 96h then plateaus (96/120/168h identical), so
  96h is the smallest threshold reaching the full available gain.
  `SOURCE_TYPE_THRESHOLDS` changes from 72.0 to 96.0 for every source type
  (`cats/signals/silence.py`, `docs/silence_retune_2026-08.md`).
  `cats/calibration/split.py`'s `silence_blind_sources` picks the new value
  up automatically (reads `threshold_for`), which does mean a split whose
  window was fine at 72h can now be flagged blind at 96h — the diagnostic
  working as intended, not a regression.
- **Volatility's 0.4 spike threshold was locally the worst choice in the
  swept grid** — a finer 9-point sweep (`research/gaming_volatility_diagnosis_spike.py`)
  found 0.4 was the only point where the train-side correlation flipped to
  the semantically wrong sign (+0.028), while 0.3 gives the strongest,
  consistent −0.14/−0.15 on train/holdout. `compute_volatility`'s default
  `spike_threshold` changes from 0.4 to 0.3
  (`cats/signals/volatility.py`, `docs/volatility_retune_2026-08.md`). Does
  not raise the signal's hard ceiling: 48.9% of Italian messages carry
  TextBlob polarity exactly 0.0, invisible to this signal at any threshold.
- **Gaming's `vocab_score` silently double-weighted `ttr_score`** — the two
  sub-scores are mathematically identical above the 50-token floor (both
  compute `1 - unique/total`), diagnosed in `docs/signal_diagnosis_2026-07.md`
  but left in place pending the recalibration cycle it required.
  `compute_gaming`'s `value` is now the mean of the three genuinely distinct
  sub-scores (repetition, ttr, burst); `vocab_score` is still computed and
  returned for introspection, just no longer folded into `value`
  (`cats/signals/gaming.py`, `docs/gaming_redesign_2026-08.md`).
- **Round 12's `Il Corriere della Sera` fix didn't actually work** — caught the
  next morning when the daily collection run logged `feed carries a DTD;
  refusing to parse` for it. The round-12 replacement feed
  (`corriere.it/dynamic-feed/rss/section/cronache.xml`) was verified with an
  HTTP client that confirmed 200 + valid-looking XML with a recent `pubDate`,
  but never checked against the collector's own parser, which deliberately
  rejects any document carrying a `<!DOCTYPE` as an XXE guard
  (`cats/calibration/collect_rss.py`) — every URL under that feed system emits
  one, so the "fix" was permanently unusable regardless of which section was
  picked. Re-registered to the legacy `xml2.corriereobjects.it/rss/cronaca.xml`
  (no DOCTYPE, freshest surviving section on that system, 80 days stale vs the
  830-day-stale `homepage` it replaces) and verified this time by calling
  `cats.calibration.collect_rss.parse_feed` directly, not just an HTTP client.
  **`research/feed_health_audit.py`'s `classify()` now calls `parse_feed`
  itself** instead of a separate XML-shape heuristic, so `ok`/`stale` mean
  "the collector can actually use this" by construction — re-running the full
  registry with the corrected check also caught 5 more feeds (Natural News,
  Sixth Tone, The Hill Tech, Berlingske Business, Le Parisien) the old
  heuristic had been silently over-crediting as `ok`. See
  `docs/feed_health_2026-07.md` → *Round 12 correction*.

### Changed
- **Weights recalibrated after the silence retune, future-holdout
  revalidated** (`data/calibrated_weights.json`, `data/train.jsonl`,
  `data/holdout_future.jsonl`, `docs/silence_retune_2026-08.md`). Same
  protocol, run on top of the volatility-retune baseline just below:
  concordance 0.750, Spearman +0.554 (was 0.750 / +0.556) — movement inside
  GA noise, still clears the 0.70 criterion. The `news`-group silence weight
  moves 0.502 → 0.543, consistent with the signal now carrying more
  information at the retuned threshold.
- **Weights recalibrated after the volatility retune, future-holdout
  revalidated** (`data/calibrated_weights.json`, `data/train.jsonl`,
  `data/holdout_future.jsonl`, `docs/volatility_retune_2026-08.md`). Same
  protocol, run on top of the gaming-fix baseline just below: concordance
  0.750, Spearman +0.556 (was 0.753 / +0.551) — movement inside GA noise,
  still clears the 0.70 criterion. The `news`-group volatility weight moves
  0.038 → 0.059, a small increase consistent with the signal now carrying
  slightly more, correctly-signed information.
- **Weights recalibrated after the gaming fix, future-holdout revalidated**
  (`data/calibrated_weights.json`, `data/train.jsonl`,
  `data/holdout_future.jsonl`, `docs/gaming_redesign_2026-08.md`). Same
  protocol as the declared 28-Jul validation (train = merged 02/03/05-Jul
  snapshots, holdout = the untouched 06-Jul snapshot, GA `--metric spearman
  --seed 7`), rebuilt with the fixed gaming signal: concordance 0.753,
  Spearman +0.551 (was 0.755 / +0.553) — no material regression, still clears
  the 0.70 production criterion. The `news`-group gaming weight drops from
  0.059 to 0.011: the calibrator now credits gaming close to its true
  near-zero marginal value instead of partially rewarding the duplicated ttr
  term.

### Added
- **Cross-source corroboration research spike (roadmap item 11) — result:
  feasibility check failed, registry not built**
  (`research/cross_source_corroboration_spike.py`,
  `docs/cross_source_corroboration_spike_2026-08.md`). A per-source
  corroboration rate (lexical overlap with another source's message within
  ±48h) initially looked like a real signal — ρ +0.328 train / +0.290
  holdout / +0.316 pooled, stable sign and magnitude, unlike the
  content-credibility spike below. Inspecting the matches found 88%
  (284/321) were **one source pair** (CNET↔Mashable) sharing a daily
  templated puzzle-hint column format, not genuine story corroboration;
  removing it drops the correlation 20-25% and what remains is spread
  across only ~14 of ~5,900 possible source pairs (20 of ~109 sources ever
  register a match). Recommendation: do not build the cross-source
  registry the roadmap flagged as a real data-design cost — the
  feasibility check this item asked for failed, closing the decision
  point. Not wired into scoring; no production code changed.
- **Content-credibility signal research spike (roadmap item 10) — result:
  do not integrate** (`research/content_credibility_spike.py`,
  `docs/content_credibility_spike_2026-08.md`). Tested three EN/IT
  lexicon-based sub-scores named in the roadmap (sensationalism, claim
  density, citation/attribution) against the same train/holdout split used
  for this week's threshold retunes. None clears the noise bar (|ρ| ≤ 0.18
  on the future holdout — the same magnitude as gaming's dead sub-scores);
  `claim_density`, the only one with real magnitude, flips sign between
  train (+0.056) and holdout (−0.179), the same instability pattern that
  flagged volatility's old 0.4 threshold. Lexicons were fixed before any
  correlation was computed (leakage discipline). Recommendation: a real
  content-credibility signal needs model-based features (claim extraction,
  hedging classification, or an LLM judge), not keyword lists — a
  materially bigger investment not justified by this spike alone. Not
  wired into scoring; no production code or calibrated weights changed.
- **10 catalogued-but-feedless registry rows given working feeds, passing the
  ≥100-source calibration target for the first time (round 13 addendum)**
  (`data/labels.jsonl`, `data/Fonti_OSINT.csv`, `docs/feed_health_2026-07.md`).
  49 registry rows carried a label and URL but no `rss`; checked known
  feed-path patterns (`feeds.bbci.co.uk`, RFI's `/rss` suffix, standard CMS
  paths) for the most valuable of them and verified each through
  `collect_rss.fetch_feed` + `parse_feed` directly before writing. **10
  filled in**: `BBC News`, `BBC News World`, `BBC Science & Environment`,
  `BBC Arabic`, `RFI English`, `RFI Français`, `Le Monde`, `France 24`,
  `The Independent`, `The Hill`. **2 candidates found but rejected**: the
  only working Al Jazeera and Foreign Policy feeds found are already
  registered under `Al Jazeera Africa` and `Foreign Policy Africa`
  respectively — assigning either to the bare `Al Jazeera English` /
  `Foreign Policy` rows would have reproduced the round-9 Ukrainska Pravda
  bug (two source_ids double-counting one feed), caught this time by
  checking every candidate against the registry before writing, not after.
  Combined with round 13's 3 curl-recovered sources: 13 net-new reachable
  sources, taking the registry past the roadmap's ≥100-source target for the
  first time — pending confirmation from an actual collection run, since the
  merged-snapshot count is what actually matters.
- **`collect_rss.fetch_feed` retries a 403 via `curl` before giving up,
  recovering 3 of 15 `blocked` feeds (round 13)**
  (`cats/calibration/collect_rss.py`, `research/feed_health_audit.py`,
  `docs/feed_health_2026-07.md`). Three feeds long classified `blocked`
  (`al-monitor.com`, `hrw.org`, `rnz.co.nz`) turned out to be blocking
  httpx's specific TLS/HTTP client fingerprint, not the IP or User-Agent
  string: `curl`, same network, same UA, gets a clean 200. The fallback
  lives in the collector itself, not just the audit script, so every future
  collection run benefits, not only this one; the other 12 `blocked` feeds
  stay 403 under curl too — confirmed IP/geo or JS-challenge blocks, a
  genuinely different class curl can't cross. `RNZ Pacific`'s registered
  `/rss` also turned out to resolve to the homepage, not a feed; corrected
  to `/rss/pacific.xml`, found once curl confirmed the domain wasn't blocked.
  A bug in the first version of this fix was caught before shipping: `curl`
  without `--fail` exits 0 on an HTTP 4xx and returns the WAF's challenge
  page as if it were the feed body, which `parse_feed` was then rejecting
  for the misleading reason "carries a DTD" (an HTML error page's own
  `<!DOCTYPE html>`) instead of correctly staying `blocked` — added `--fail`
  and re-verified all three recoveries plus a sample of the still-blocked 12
  individually before re-running the full audit. `research/feed_health_audit.py`
  inherits the fallback automatically, since it already calls
  `collect_rss.fetch_feed` (round-12-correction pattern). Net:
  `blocked` 15 → 12, `ok` 78 → 79, `stale` 12 → 13 — see
  `docs/feed_health_2026-07.md` → *Round 13*.
- **Feed-health audit gains a `stale` classification, and 4 stale feeds are
  fixed (round 12)** (`research/feed_health_audit.py`,
  `docs/feed_health_2026-07.md`). Follow-up to the same-day recalibration
  checkpoint's finding that 15 of 95 merged sources hadn't produced a new
  message in 30+ days despite being reachable and `ok`: `classify()` now
  compares each feed's own newest `<pubDate>`/`<updated>` against today
  (>14 days = `stale`, distinct from `ok`), since a feed can return HTTP 200 +
  valid XML forever while silently serving the same cached body — exactly
  what happened to `Il Corriere della Sera`'s registered feed, the source
  that motivated writing this script. Full-registry re-run found 11 `stale`
  feeds; **4 fixed, each verified live before updating the registry**: `Il
  Corriere della Sera` (its feed system moved to
  `dynamic-feed/rss/section/cronache.xml`, frozen since 2024-05-13 under the
  old URL), `The National UAE` (`.../category/uae/` emptied to 0 items,
  `.../category/news/uae/` still live), `Jerusalem Post`
  (`rssfeedsheadlines.aspx` frozen since 2025-06-16, `rssfeedsfrontpage.aspx`
  live), and `World Daily News Report` (feed URL now redirects to an
  unrelated site, `aidesociale.ca` — `rss` nulled rather than guessing a
  replacement, per the round-9 precedent). 7 low-value stale feeds and 2
  borderline cases (including `Crisis Group Alert`, label 95) investigated
  and flagged, not chased further — see `docs/feed_health_2026-07.md` →
  *Round 12*.
- **Recalibration checkpoint (2026-08-21): same-sign edge, smaller magnitude,
  plus two new data-quality findings** (`docs/calibration_findings_2026-08-21.md`).
  Re-ran the exact 07-25 message-axis pipeline on the pool grown from 59 to 95
  sources (~3 to ~7 weeks). The shipped weights still beat the static WP 4.1
  baseline (Spearman +0.078 vs +0.033, concordance 0.537 vs 0.515) — the 07-25
  finding replicates — but every margin shrank rather than grew (07-25:
  +0.127/0.563), and predicted-band diversity for the shipped weights
  collapsed (74/75 holdout sources called `medium_high`). Two contributing
  causes found: (1) two single-record timestamp bugs — a `1970-01-01` epoch
  sentinel (2 CNET messages, a missing-pubDate default, not a real date) and a
  future-dated CMS artifact (`La Repubblica`, stamped two weeks ahead via its
  own pre-scheduled URL) — that make `split.py`'s printed window diagnostic
  unreliable (it takes a plain pooled min/max) though the actual split point
  is essentially unaffected; (2) **15 of the 95 merged sources (16%) have not
  produced a new message in 30+ days**, several not in years, including
  `Il Corriere della Sera` (stale again, 830 days — the exact source that
  motivated writing `research/feed_health_audit.py` in the first place) and 8
  of the label-10 disinformation sources (already the scarcest class). These
  feeds are all audit-`ok` (HTTP 200, valid XML) — the round-11 audit checks
  reachability, not content freshness, so it cannot see this. `data/calibrated_weights.json`
  unchanged — this is a checkpoint, not a recalibration decision.

- **Feed-health audit round 11** (`docs/feed_health_2026-07.md`), prompted
  by the daily/weekly RSS collection sitting at 95 unique sources for weeks
  despite near-daily runs. Confirms the two are the same number: the
  registry's `ok` feed count *is* the calibration source ceiling, not a
  collection bug. No new recoverable feed found (unlike round 10's
  query-parameter fix) — two feeds newly reclassified `not-xml`
  (David Icke, News Examiner) are Cloudflare anti-bot interstitials
  returning 200/202, the same block class as the 15 already-`blocked`
  feeds and ITV News/L'Orient Today's persistent 404s, not a URL-drift case.
  Breaking the 95-source ceiling needs either a different network path for
  the 17 sandboxed feeds or registering genuinely new sources — not more
  collection runs against the current registry.

### Fixed
- **The weekly RSS collection workflow could silently clobber or lose a
  same-day snapshot** (`.github/workflows/collect-rss.yml`). It checks out
  `main` once at job start but can run well past its 06:00 UTC cron target
  if the runner queue is backed up; by commit time, another same-day
  snapshot (a manual or PR collection) may already be on `main`. The old
  script (`git add` + `git commit` + plain `git push`) had no way to notice:
  if its stale checkout still had the file, the eventual push either got
  rejected outright (losing that run's whole collection with nothing but a
  red Actions run to show for it) or, if it landed, replaced the file with
  this run's collection alone rather than the union both runs together
  should have produced — happened for real on 2026-08-10 (harmless only
  because that day's manual collection turned out to be a strict subset of
  the workflow's, verified after the fact with `merge_snapshots`, not by
  design). The commit step now re-syncs to `origin/main` immediately before
  each push attempt and, if a same-day file is already there, unions it with
  this run's collection through `cats.calibration.merge_snapshots` instead
  of overwriting it; a bounded retry (3 attempts) re-syncs and re-merges
  again if the push is rejected because `main` moved in the meantime.

### Added
- **The split now reports each side's observed window against the `silence`
  threshold**, so a holdout too short for that signal to vary is visible where
  it is produced instead of being diagnosed by hand afterwards. `silence` scores
  the share of inter-message gaps longer than 72 h, so a source whose whole
  history spans no more than 72 h scores a flat 0 because of the window it was
  given, not because of how it published. Each side now prints its window and a
  `silence-blind: K/N` count, warns when *no* source can register a gap (the
  signal is constant and any weight on it is unvalidated), and warns when at
  least a quarter of a side is blind (the distribution is compressed toward 0).
  On the seven merged snapshots to date both tiers fire: at the default
  fraction 0.2 the holdout window is 47 h and **64/64** sources are blind; at
  0.5 it is 360 h and 21/78 (27%) are. This is the calendar-time constraint
  from `docs/calibration_findings_2026-07-25.md` showing up as an inert signal.
- **Recalibration on the corrected split (2026-07-25): not shipped, but the
  production weights are now validated** (`docs/calibration_findings_2026-07-25.md`).
  With the message-axis holdout the 2026-07-24 blocker is gone, and the shipped
  weights beat the static WP 4.1 baseline on a holdout with real label spread at
  both split fractions tried (Spearman +0.127/+0.141 vs +0.043/+0.053;
  concordance 0.563/0.565 vs 0.515/0.527) — the evidence that was missing last
  time. The *candidate* weights were not shipped: they beat production at
  fraction 0.2 and tie at 0.5, with band agreement reversing between the two, so
  the sign of the difference depends on a split parameter and is noise at n≈46.
  `data/calibrated_weights.json` and the committed datasets are unchanged.
- **`build_dataset` now reports the active coherence backend** and warns when it
  is not `sbert`. The shipped weights assume SBERT; under the default `ner` the
  coherence signal is close to inert (mean 1.7 / sd 5.3 against 23.3 / 11.6 on
  the same sources) and its distribution collapses in the holdout, which
  silently inverts the conclusion of a weight comparison — every set scored at
  or below chance under `ner` and above it under `sbert`. `sentence-transformers`
  is an optional extra, so this degradation is the default state of a fresh
  environment and nothing previously surfaced it at runtime.

### Changed
- **The temporal calibration split now cuts message histories, not sources**
  (`cats/calibration/split.py`, new default `--axis message`). The previous
  axis ranked *sources* by their most recent message and held out the newest
  slice — degenerate on RSS data, because every live feed's newest message is
  hours old at collection time, so the ranking is really by publishing
  frequency, which is close to a proxy for the label:
  Spearman(recency, label) = **+0.539** on the 2026-07-20 snapshot. On the
  merged 59-source pool it produced a 12-source holdout of which 11 were
  labels 70/85, with the disinfo tail exiled to train because such sources
  publish irregularly — a holdout that cannot rank anything, and the reason
  the 2026-07-24 recalibration could not validate. The same pool on the
  message axis gives a 45-source holdout spanning five labels including four
  at label 10. The old behaviour is kept as `--axis source` (the right
  question once the pool's newest slice is label-diverse on its own), and both
  axes now print each side's label distribution and warn when a holdout has
  fewer than three distinct labels. **No weights were recalibrated here** —
  that is a separate change, gated on its own re-validation per `CLAUDE.md`.

### Fixed
- **The Citizen's registered RSS feed went dead** (`thecitizen.co.tz/rss.xml`,
  404). Found by a fresh feed-health re-audit (round 10,
  `docs/feed_health_2026-07.md`) run specifically to check whether the 15
  hosts flagged `blocked` in round 7 had quietly gone dead — they hadn't
  (still a clean HTTP 403, no ambiguity), but this previously-unflagged feed
  had. The site's own RSS autodiscovery link and the common `/feed/`, `/rss/`
  paths all dead-end or soft-404; the working endpoint takes the section as a
  query parameter instead of a path segment
  (`rss.xml?section=tanzania`). Verified live before updating
  `data/labels.jsonl` and `data/Fonti_OSINT.csv` (byte-exact, CRLF preserved
  on the CSV). Registry unchanged at 114 feeds — a URL correction, not a row
  added or removed.
- **`collect_rss` silently destroyed an existing snapshot at `--out`.** Snapshots
  are written to a dated filename, so two runs on the same day collided and the
  second truncated the first. That loses every source the earlier run reached
  and the later one could not, and the loss is irrecoverable: a feed exposes
  only its recent window. It cost a real source on 2026-08-01 — a manual
  collection at 08:49 UTC (90 sources / 3 341 messages) was replaced by a
  routine run at 09:11 (89 / 3 330) when **David Icke**'s feed happened to
  serve malformed XML on the second pass. Writing to an existing `--out` now
  **merges** into it through `merge_snapshots.merge_records`: messages unioned
  and deduplicated on `(timestamp, text)`, fresh metadata winning, and sources
  present in only one side retained. Replayed on that collision the merge keeps
  David Icke and yields 90 sources / 3 428 messages — 98 more than what landed.
  `--overwrite` restores the truncating behaviour deliberately, and an existing
  file that cannot be parsed is left untouched while the new run is written
  alongside as `.partial` rather than either one being lost.
- **The `SessionStart` hook reported success while installing nothing.**
  `.claude/hooks/session-start.sh` ran `pip install -e . -r requirements-dev.txt
  || true` and then printed `environment ready` unconditionally. On the current
  cloud base image that install aborts — the image ships a Debian-packaged
  `PyJWT` with no `RECORD` file, which pip cannot uninstall to satisfy the
  resolved version (`Cannot uninstall PyJWT 2.7.0, RECORD file not found`) — and
  `|| true` swallowed it, so sessions started with no `pytest`, no `httpx` and
  no `pydantic` while being told the environment was ready. The install now
  passes `--ignore-installed PyJWT`, prints the pip error when it still fails,
  and the closing line reports the *verified* state rather than the attempted
  one. The Setup script in `docs/cloud_setup.md` carried the same defect and
  gets the same flag plus an explicit post-install check.
- **Corrected the test-environment instructions in `CLAUDE.md` and
  `docs/cloud_setup.md`**, which told every session that `pytest` fails at
  collection without `CATS_API_KEY` / `DATABASE_URL` / `REDIS_URL` /
  `AUDIT_ENCRYPTION_KEY`. It does not: the test modules that import `Settings`
  supply their own via `os.environ.setdefault`, so with no env vars at all the
  full suite collects (225) and `tests/unit/` passes 208/208. The real hazard is
  the opposite one, and the docs said nothing about it — `setdefault` means an
  exported variable overrides the test's, so a `DATABASE_URL` without the
  `+asyncpg` driver makes SQLAlchemy demand `psycopg2` (not a dependency of this
  project) and collection fails with a `ModuleNotFoundError` that reads as a
  missing package rather than a malformed URL.
- **A source was counted twice in every calibration pass.**
  `Ukrainska Pravda` and `Ukrainska Pravda English` carried the same `rss`
  URL, so both collected the same Ukrainian feed: in the `2026-07-13` and
  `2026-07-20` snapshots the two rows hold byte-identical message payloads
  under two `source_id`s at the same label (70). `merge_snapshots`
  deduplicates messages *within* a `source_id`, which is the wrong axis to
  catch this, so nothing downstream noticed. The English row's `rss` is now
  blanked in `data/labels.jsonl` and `data/Fonti_OSINT.csv` — the source stays
  catalogued and labelled (feedless rows are kept by `label_from_ratings.py`
  and skipped by `collect_rss`), it simply stops collecting a duplicate.
  The real English-edition feed URL could not be verified — Cloudflare 403s
  every `pravda.com.ua` path from this network — so none was guessed.
  Registry: 115 → 114 feeds, no source or label removed.
  See `docs/feed_health_2026-07.md` → *Round 9*.

### Added
- **Shared-feed detection in the feed-health audit**
  (`research/feed_health_audit.py`): reports registry rows pointing at the
  same feed URL, offline and before any network call, normalising scheme /
  `www.` / trailing slash so the same feed written two ways still collapses.
  This is a dataset defect rather than a health one — the feed answers fine,
  it is the double-counting that hurts — and the previous audits had no way
  to surface it. Only one case existed (see *Fixed*).
- **Draft (non-binding) EU AI Act classification recommendation**
  (`docs/eu_ai_act/draft_recommendation_2026-07-24.md`): reasoned Annex III
  screening and a proposed conditional determination — not high-risk as
  currently distributed, with explicit re-assessment triggers for
  law-enforcement/migration/judicial deployers (Annex III points 6-8) and for
  any deployer treating a CATS score as determinative of a natural person's
  access to credit or essential services (point 5). Per CLAUDE.md this does
  **not** fill in `classification.md`'s Outcome table — that stays a TODO for
  a human/legal sign-off; the draft is linked from it as a starting point.
- **Recalibration re-attempted (2026-07-24): pipeline unblocked, not shipped.**
  The 2026-07-23 spaCy/`explosion-models` GitHub-scope block did not
  reproduce this session — `it_core_news_lg` downloads under the default
  *Trusted* network level with no `add_repo` grant needed. With full-fidelity
  NER available, the full merge → temporal-split → build → calibrate →
  validate pipeline ran end-to-end for the first time since 2026-07-06
  (folding in the two RSS snapshots collected post feed-repair that had never
  been merged), but the resulting candidate weights scored *worse* than both
  the static baseline and current production on the future holdout — traced
  to the 59-source pool's most-recent 20% clustering at label 70/85 with no
  mid-range spread, not a signal regression. Not shipped;
  `data/calibrated_weights.json` and the committed train/holdout files are
  unchanged. Findings and full numbers in
  `docs/calibration_findings_2026-07-24.md`; `docs/dataset_expansion_runbook.md`
  updated accordingly.
- **Feed-health audit tool** (`research/feed_health_audit.py`, findings in
  `docs/feed_health_2026-07.md`): checks every RSS feed in the label registry
  (read-only, the same GET the weekly collector issues) and classifies each
  ok / dead / not-xml / blocked. The first audit found only **64 of 126**
  registered feeds actually returned a feed — 35 dead (404/410), 10 HTML, so a
  third of the registry was silently producing nothing, biased toward the
  labels where the dead feeds clustered.
- **Two verified Italian high-reliability sources** — `repubblica.it` and
  `open.online`, both MBFC **High** read directly from the MBFC pages (feeds
  verified reachable): `data/ratings.csv`, `data/ratings_provenance.csv`,
  `data/labels.jsonl`. This is the scarce cell (Italian high tail).
- **Dataset-maintenance runbook** (`docs/dataset_expansion_runbook.md`): the
  verified pipeline sequence to add sources and keep the collection healthy,
  with a data-safety warning (see Fixed).
- **Community health files**: `CODE_OF_CONDUCT.md` (Contributor Covenant
  2.1), `.github/ISSUE_TEMPLATE/` (bug report, feature request), and
  `.github/pull_request_template.md` — `CONTRIBUTING.md` already referenced
  issue templates that didn't exist yet.

### Fixed
- **Closed the sibling-repo cross-check of the 11 nulled "no longer
  publishing RSS" sources** (round 8): compared `data/Fonti_OSINT.csv` and
  `data/disinfo_sources.csv` against `Leapfrog-LSA/osint-sources-disinfo-watchlist`
  (a public "v0.1" snapshot of the same underlying catalogue). No new sources
  either way — the disinfo watchlist is byte-identical (114/114), and the
  sibling's OSINT catalogue is a strict subset of this one. It did carry
  candidate RSS URLs for the 11 round-5-nulled sources; live-checked all 11
  and found nothing usable — 9 confirm dead, and the one that returned valid
  XML (TRT Africa's candidate) turned out to be TRT World's feed, a
  different outlet under the same broadcaster. No registry changes; this
  line of investigation is closed. Full findings in
  `docs/feed_health_2026-07.md` round 8.
- **Daily Maverick's dead feed fixed** (`https://www.dailymaverick.co.za/feed/`
  → `/rss/`): the round-7 flakiness between `403` and `404` across UA variants
  turned out to be two different signals colliding in one concurrent run, not
  one ambiguous host — a clean single-request recheck showed the homepage is
  reachable (unlike the 15 IP-blocked feeds) while the *registered* feed path
  is a genuine `404` (moved/renamed, confirmed by a real "not found" page, not
  a WAF challenge). Found the working replacement (`/rss/`, redirects to
  `/dmrss/`, verified with a same-day `pubDate` and live content across all
  four UA variants) and updated `data/labels.jsonl` + `data/Fonti_OSINT.csv`.
  Registry now **15 `blocked`** (all IP-level, none dead), **2 `dead`**
  (ITV News, L'Orient Today, environment-specific), **98 `ok`**.
- **Manually verified the 16 `blocked` feeds (round 7)**, each with four
  User-Agent variants (collector's own UA, Chrome desktop, a legitimate
  feed-reader/bot UA, no UA at all): 15 of 16 return an identical `403`
  regardless of UA, which is evidence of an IP/ASN-level block on this
  sandboxed session class (same conclusion already reached for ITV
  News/L'Orient Today), not a UA-string filter — left as-is, no registry
  changes, since nothing here distinguishes a genuinely dead feed from an
  IP block. Also fixed a **false positive found in the process**: Strafatti
  Quotidiani was flagged `blocked` on a transient WordPress.com `429` caused
  by the diagnostic script's own concurrent burst, not a real block —
  `research/feed_health_audit.py` now retries a `429` (with backoff) before
  classifying, which moved it back to `ok`. Also surfaced (not fixed — needs
  an editorial call, and the source is itself in the blocked set so can't be
  re-verified from here) a **registry duplicate**: Ukrainska Pravda and
  Ukrainska Pravda English share the identical `rss` URL, so the "English"
  row is not actually collecting English content. Full findings in
  `docs/feed_health_2026-07.md` round 7.
- **34 dead/mislabelled RSS feeds repaired across five verification rounds**
  (registry **35 dead / 64 ok → 2 dead / 97 ok**, ~84% of the 115 feeds still
  registered), each replacement checked for HTTP 200 + valid XML *and*
  correct outlet/language before applying — most notably **Il Corriere della
  Sera** (label 85, a scarce Italian high-reliability source) whose
  registered feed 404'd, so it had *never* been collected (the only
  "corriere" in the snapshots was the disinfo clone *Corriere del Corsaro*,
  label 10). Also Il Giornale (fixed twice — it regressed between rounds),
  Bild, Welt, Haaretz, Sky News UK, Jerusalem Post, Le Parisien, Al Jazeera
  Arabic, Business Day, B92, Iran International, Geo TV, SF Gate, and
  others. Byte-exact edits to `data/labels.jsonl` and `data/Fonti_OSINT.csv`
  (CRLF preserved); no label record lost.
- **11 outlets confirmed to have discontinued public RSS entirely**
  (TRT Africa, Mediazona, Jakarta Globe, AFP News, WNYC, DPA International,
  Jordan Times, Rudaw, Caixin China, USA Today, Taiwan News) had their `rss`
  field set to `null` rather than being deleted — the label record is kept
  so the weekly collector stops hitting a confirmed-dead URL without losing
  the ground truth. Two more (ITV News, L'Orient Today) block this
  environment's network on every path and were deliberately left as-is
  rather than nulled, since that looks environment-specific, not a genuinely
  dead feed. See `docs/feed_health_2026-07.md`.
- **Documented a data-destroying maintenance step.** `data/labels.jsonl` is a
  curated **merge** of MBFC ratings and the documented-disinfo registry, *not*
  reproducible from `ratings.csv` alone: regenerating it with
  `label_from_ratings --scale mbfc` drops 160→141 records, deleting the entire
  ground-truth low tail (Corriere del Corsaro label 10, etc.). The runbook now
  writes MBFC output to a separate file to merge, never overwriting the curated
  registry.
- **Documented the spaCy-model recalibration blocker precisely.** A
  *Full*-network session still can't fetch `it_core_news_lg`: the download
  hits `github.com/explosion/spacy-models`, and that repo isn't in the
  session's GitHub scope — a per-repo grant, not a network-level setting.
  `docs/dataset_expansion_runbook.md` now documents the exact failure, the
  `SessionStart` hook's silent `|| true` swallow of it, and the two mirrors
  checked and ruled out (Hugging Face needs auth, PyPI doesn't host spaCy
  pipelines), so recalibration isn't attempted from a degraded NER run by
  mistake.
- `CHANGELOG.md`'s `[1.0.0]` entry was out of Keep-a-Changelog order (listed
  before `[Unreleased]` instead of last); moved to the bottom.
- `SECURITY.md`'s supported-versions table still said `1.0.x`; updated to
  the current `1.6.x`.

### Planned
- Content-credibility signal for fake-news on ordinary domains (the low-tail
  class domain structure cannot catch).
- Full EU AI Act Annex IX documentation
- v2.0 (2027): recalibration with the diagnosis inputs, concordance/AUC ≥ 0.78
  on a ≥ 100-source future holdout

---

## [1.6.0] — 2026-07-12

### Added
- **Input-language flag (risk R3, roadmap item 8).** Evaluations now assess
  whether the message corpus is Italian (`cats/pipeline/language.py`: a
  dependency-free script check + Italian function-word ratio, 205/205 correct
  on the July snapshot registry, thresholds with a >4× margin). `cats.lite`
  results and `/evaluate` responses carry a `language` block
  (`italian`/`other`/`unknown` + confidence), and explanations warn when the
  Italian-optimised NLP stack is scoring non-Italian text. Flag-only: scores
  and bands never change. Not persisted — `/explain` does not report it.
- **Minimum-evidence guardrail (risk R5, roadmap item 9).** New
  `CATS_MIN_EVIDENCE_MESSAGES` setting (default 3): evaluations on fewer
  messages report `evidence.sufficient=false` and force
  `requires_review`/`requires_human_review` — previously a single message
  aggregated to a "high" band with zero confidence and *no* flag. The
  `evidence` block (message count, minimum, mean behavioural confidence) is
  returned by `cats.lite` and `/evaluate`. Flag-only: scores and bands never
  change (penalising them needs the recalibration cycle). The API schema
  floor stays 1 message for backwards compatibility.

- Repo analysis, development plan and numbered roadmap
  (`docs/piano_sviluppo_roadmap_2026-07.md`): state of the project at
  v1.5.0/ENGINE 1.4, strengths, open risks (single-signal discrimination,
  small validation set, unvalidated thresholds, pending legal TODOs, minor
  repo inconsistencies) and a 15-point phased roadmap.
- The `SessionStart` hook promised by `docs/cloud_setup.md` now actually ships
  (`.claude/hooks/session-start.sh` + `.claude/settings.json`): cloud-only,
  idempotent fallback for the environment setup script — installs the dev/test
  stack and the Italian NLP assets on a cold container, fast no-op on a warm one.
- Adversarial robustness regression suite (`tests/unit/test_adversarial.py`)
  turning the Art. 9 risk-register TODOs for R3/R4/R5 into executable tests:
  regular publishing cadence neutralises `silence` and is only caught via the
  domain penalty (R4); a single message currently aggregates to a "high" band
  at zero confidence, and the API schema floor is one message (R5); non-Italian
  input degrades silently with nothing flagging the language mismatch (R3).
  The tests pin current behaviour — weaknesses included — so signal-hardening
  work or accidental regressions must surface as deliberate test changes.
  Risk register §2/§7 updated to reference the suite.
- Signal ablation/LOSO diagnosis (`research/signal_ablation_spike.py`,
  findings in `docs/signal_diagnosis_2026-07.md`): on the future holdout,
  coherence — a near-chance solo ranker (0.528) — is the second-largest
  contributor to the calibrated aggregate (LOSO −0.139 concordance, it breaks
  the ties silence leaves), overturning the earlier "likely overfitting"
  reading; volatility (−0.013) and gaming (−0.005, solo at chance) are the
  real redesign candidates. Operational note: the calibrated weights assume
  the SBERT coherence backend — degraded/NER coherence forfeits that
  contribution.
- Message-level follow-up diagnosis
  (`research/gaming_volatility_diagnosis_spike.py`, findings appended to
  `docs/signal_diagnosis_2026-07.md`): gaming's `vocab` sub-score is
  arithmetically identical to `ttr` above the 50-token floor (TTR silently
  double-weighted; constraint note added in `signals/gaming.py`) and its
  heuristics correlate with newsroom practice, not manipulation — redesign
  candidate; volatility's 0.4 spike threshold is locally the worst setting
  tried (0.1–0.3 give ρ ≈ −0.12…−0.15 in the correct direction on both
  splits, ~3× current information, ceiling: 48.9% of messages have TextBlob
  polarity exactly 0); silence strengthens slightly and consistently at
  ≥ 96 h (ρ −0.47 vs −0.43, plateau from 96 h). All candidate changes are
  gated on the recalibrate → future-holdout revalidate cycle.

### Changed
- `requires_human_review` / `requires_review` is now `true` for evaluations
  below the evidence minimum, regardless of score or band (see the
  minimum-evidence guardrail above).

### Security
- The bundled nginx now **overwrites** `X-Forwarded-For` with `$remote_addr`
  instead of appending to it (`$proxy_add_x_forwarded_for`): the app takes the
  *first* entry of the header and records it in the GDPR audit log, so a
  client-supplied header could forge the audited IP even behind the proxy.
  Regression-tested (`tests/unit/test_security.py`).
- Failed API-key attempts are now rate-limited per client IP (429 beyond the
  sliding window). Previously the limiter only ran after successful
  verification, leaving key brute-forcing unthrottled at the app layer.
- `docker-compose.yml` no longer publishes the app's port 8000 on the host:
  the API is reachable only through nginx, so the proxy's rate limiting,
  security headers and `X-Forwarded-For` rewrite cannot be bypassed.

### Fixed
- The API now starts when the spaCy model is missing: `lifespan` crashed on a
  missing/broken `it_core_news_lg`; it now logs `spacy_model_unavailable` and
  serves in the documented degraded mode (neutral zero-confidence NER
  coherence, `/health` reports `nlp: "not_loaded"`).
- The Docker image now ships `data/calibrated_weights.json`. Pointing
  `CATS_WEIGHTS_FILE` at it inside the container hit the missing-file fallback
  and silently scored with the static, unvalidated weight estimates.
- `normalize_messages` sorts chronologically under mixed UTC offsets:
  timestamps are normalised to UTC before sort/dedup (the previous ISO-string
  sort mis-ordered mixed-timezone histories, skewing the temporal signals;
  naive timestamps are taken as UTC). Non-string `text`/`timestamp` entries
  and non-dict records are now counted and skipped instead of raising
  `AttributeError` from `cats.lite` on non-text input.
- `make split` no longer litters the repo root with `train.jsonl` /
  `holdout.jsonl`: outputs go to the gitignored `data/splits/`, and the CLI's
  default output names are gitignored at the root as a safety net. Missing
  `.PHONY` declarations (`docker-logs`, `db-downgrade`, `generate-key`) added.
- `docs/compliance.md` asserted CATS is a "Limited Risk AI System" under the
  EU AI Act — a legal determination that contradicts the *pending*
  classification decision tracked in `docs/eu_ai_act/classification.md`.
  Softened to "pending legal decision" with a pointer to the classification
  prerequisite; the same doc's stale accuracy rows (weights described as
  uncalibrated) and version roadmap were brought up to the v1.5.0 state.
- Documentation state sync: `docs/README.md` was an empty stub (now a full
  index), `CITATION.cff` still cited version 1.3.0 (now 1.5.0),
  `SUMMARY.md`/README lacked `docs/cloud_setup.md`, the README roadmap was
  frozen at v1.3.1, and `docs/architecture.md`/`docs/api.md` did not describe
  the response-time guardrail blocks.
- Alembic migrations now honour the `DATABASE_URL` environment variable
  (falling back to `alembic.ini`): `alembic upgrade head` / `make db-migrate`
  previously always targeted the hardcoded localhost `cats` database and
  failed in the CI/cloud test environments, which configure `cats_test`.
- `CONTRIBUTING.md` no longer directs pull requests at the non-existent
  `develop` branch (PRs target `main`); the inert `develop` push trigger was
  removed from CI.
- README license links pointed at `LICENSE/` (404 on GitHub); now `LICENSE`.
- The future-snapshot validation was misdated "28 July 2026" in the findings
  title and its citations — it ran on **6 July 2026** (commit `2b41982`).
  Living docs and code comments now carry the correct date; the findings
  filename and released changelog entries are kept for link stability.

---

## [1.5.0] — 2026-07-08

### Added
- **Domain-provenance penalty (ENGINE 1.4).** Signal-hardening so discriminative
  power no longer rests on `silence` alone: impersonation/clone domains
  (rare/cheap TLDs, free-hosting subdomains, brand typo-squats) now lower a
  source's score via an asymmetric post-aggregation penalty
  (`score − 0.6 × domain_red_flag`, clamped at 0), applied when a source URL is
  supplied (`context["url"]`, `cats.lite.score(url=…)`). Red-flags come from
  general domain structure only, never the labelled disinfo set. Validated on
  the 28 Jul 2026 future holdout: pairwise concordance **0.755 → 0.775**, every
  correction a low-reliability clone (reproduce via
  `research/validate_domain_penalty.py`). The four calibrated behavioural weights
  are unchanged; `/explain` reports the penalty separately. Not a weighted fifth
  signal — a symmetric term would reward clean domains and inflate the low tail
  (fake-news on ordinary domains). See `docs/architecture.md`,
  `docs/signal_research_2026-07.md`.

### Changed
- **`ENGINE_VERSION` 1.3 → 1.4.** Scores of sources evaluated with a red-flagged
  URL are not comparable with earlier engines; `/explain` flags rows scored
  under a previous engine. Sources evaluated without a URL are unaffected.

---

## [1.4.0] — 2026-07-07

### Added
- Validated calibrated weights shipped as the recommended production table in
  `data/calibrated_weights.json` — point `CATS_WEIGHTS_FILE` at it.
- Cloud setup guide for Claude Code on the web (`docs/cloud_setup.md`):
  environment setup script, CI-mirrored test env vars, and per-phase network
  access for running linters and the test suite in a fresh cloud session.

### Changed
- **Calibrated weights validated on a future snapshot (28 Jul 2026).**
  Calibrated on the merged 02/03/05-Jul snapshots, evaluated on the unseen
  06-Jul snapshot: pairwise concordance **0.755** (> 0.70 target), Spearman
  **+0.553**, 79.2% band agreement within one band, low tail discriminating
  correctly. Accuracy declaration and `docs/calibration_findings_2026-07-28.md`
  updated.

### Fixed
- Calibrated weight files whose independently-rounded entries summed to just off
  1.0 (e.g. 1.000001) were rejected by `_validate_weights`, silently falling
  back to the static table so the calibrated weights never loaded. The check now
  accepts a loose tolerance and renormalises, and rejects only genuinely
  malformed tables (sum ≤ 0 or off by > 1e-3).
- Audit purge reads the deleted-row count defensively (`getattr`) — the DELETE
  `CursorResult` exposes `rowcount`, but the base `Result` type does not, which
  broke the mypy CI check.

---

## [1.3.1] — 2026-07-05

### Fixed
- **`CATS_WEIGHTS_FILE` and `CATS_API_KEYS` were silently ignored** — the
  settings fields only matched the bare `WEIGHTS_FILE`/`API_KEYS` names, so
  calibrated weights and multi-tenant keys configured as documented never
  loaded. Both documented spellings are now accepted (validation aliases).
- Gaming: corpora under 50 tokens no longer receive a spurious maximum
  vocabulary-uniformity sub-score (+25 points); the sub-score is neutral (0).
- `/health` no longer returns raw exception strings (could leak DSNs/internal
  hostnames on an unauthenticated endpoint); details are logged instead.
  The payload now includes the running version.
- Audit purge uses a single `DELETE` statement instead of loading and deleting
  expired rows one by one.
- API version string was hardcoded at 1.2.0; now read from `cats.__version__`.

### Added
- `POST /v1/cats/contest/{contest_id}/resolve` — close a pending contest
  (`upheld`/`rejected` + response, tenant-scoped, audit-logged): the GDPR
  Art. 22 appeal flow now has its human-decision endpoint. Migration `003`
  adds `trust_scores.engine_version`.
- `/explain` flags rows scored under an older aggregation engine
  (`engine_mismatch`) instead of silently re-decomposing them with current
  semantics.
- `TRUST_PROXY_HEADERS` setting: `X-Forwarded-For` is honoured only when
  enabled (default true, matching the bundled nginx); rate limiting is now
  keyed per API key (hashed) instead of per client IP.
- Per-source-type silence thresholds table
  (`signals/silence.py:SOURCE_TYPE_THRESHOLDS`; all defaults remain 72 h —
  changing values requires recalibration).
- Docker image now downloads the TextBlob corpora (world-readable
  `NLTK_DATA`), so container sentiment matches `make nlp-download` installs.

### Removed
- Unused JWT machinery (`create_access_token`/`verify_token`/`init_jwt_keys`)
  and the `python-jose` dependency: no route ever consumed tokens — auth is
  API-key based. `cryptography` unpinned to `<50`.

---

## [1.3.0] — 2026-07-05

### Added
- **`cats.lite`** — zero-infrastructure scoring: `from cats.lite import score`
  runs the 4-signal pipeline + aggregation as a plain library call (no
  PostgreSQL, no Redis, no API keys). Same signals, same explainability,
  same caveats as `/evaluate`.
- `CITATION.cff` for academic citation.
- PyPI-ready packaging: the project builds as **`cats-scoring`** with the
  library-surface dependencies only (`pip install cats-scoring[sbert]` for the
  multilingual coherence backend); the API deployment stack stays in
  `requirements.txt`. Colab demo notebook in `examples/cats_lite_demo.ipynb`.

### Changed
- **Signal polarity fix in `aggregate_score`** — the higher-is-worse signals
  (volatility, silence, gaming) are now inverted (`100 − value`) before the
  weighted average, so every signal enters the score as a reliability
  contribution. On ≤ 1.2.x the one empirically informative signal (silence)
  entered the average backwards, making calibrated weights rank a documented
  disinformation source *highest* on the July 2026 holdout (Spearman −0.42 →
  +0.32 with the fix; band agreement 0% → 90% within one band). See
  `docs/calibration_findings_2026-07.md` and the updated design decision in
  `docs/architecture.md`.
- `/explain` signal details now include `polarity` and `reliability_value`
  (the inverted value actually aggregated); `contribution`/`score_share_pct`
  are computed on the reliability axis so they decompose the real score.

### Breaking
- Trust scores are **not comparable** with scores produced by ≤ 1.2.x.
- Weights calibrated under the pre-1.3 engine are invalid — recalibrate with
  `python -m cats.calibration` (recalibrated weights for the July 2026
  snapshots ship in `data/calibrated_weights.json`).

---

## [1.2.0] — 2026-06-29

### Added
- Optional Sentence-BERT coherence backend (`COHERENCE_BACKEND=sbert`, model via
  `COHERENCE_MODEL`): mean cosine similarity of consecutive message embeddings.
  `sentence-transformers` is optional (`requirements-sbert.txt`); falls back to
  the spaCy NER backend when unavailable, so the default stays light.
- Per-signal attribution in `/explain`: `score_share_pct` (each signal's share
  of the weighted score) and `primary_driver` — a dependency-free, SHAP-style
  breakdown of *why* a source got its score.

---

## [1.1.0] — 2026-06-29

### Added
- Optional BERT Italian sentiment backend for the volatility signal
  (`SENTIMENT_BACKEND=bert`, model configurable via `SENTIMENT_MODEL`).
  `transformers`/`torch` are optional (`requirements-bert.txt`); the backend
  falls back to TextBlob when they are unavailable, so the default stays light.
- Row-level multi-tenancy: a `tenant_id` (bound to the API key via the optional
  `CATS_API_KEYS` "key:tenant" map, never client-supplied) is stored on every
  `TrustScore` / `AuditLog` / `Contest`, and all reads (`/explain`, `/contest`,
  `/review`, `/stats`) are scoped to the caller's tenant. Backwards compatible:
  unlisted keys resolve to the `default` tenant. Migration `002`.
- `POST /v1/cats/batch` endpoint: evaluate multiple sources in one request
  (1–50 items), persisted atomically in a single transaction.
- Prometheus metrics at `GET /metrics` (`prometheus-client`): HTTP request
  count/latency (labelled by route template) plus `cats_evaluations_total`
  (by band) and a `cats_trust_score` histogram.
- nginx reverse-proxy config (`deploy/nginx.conf`) wired into `docker-compose`:
  per-IP rate limiting (30 req/min), security headers, correct
  `X-Forwarded-For`, and a documented TLS 1.3 server block.
- Weight calibration toolkit (`cats.calibration`): dependency-free genetic
  search that tunes per-source-type signal weights against a labelled dataset,
  optimising rank-agreement (Spearman / pairwise concordance). Calibrated
  weights are served via the `CATS_WEIGHTS_FILE` setting. See
  [docs/calibration.md](docs/calibration.md). GA design inspired by
  SantanderAI/genetic-algorithm (Apache-2.0).

### Fixed
- `compute_coherence` no longer crashes when the spaCy model is not loaded
  (`nlp is None`): it degrades gracefully to a neutral, zero-confidence signal,
  consistent with `/health` reporting `nlp: not_loaded`.
- CI is green again: applied black/isort across the codebase and fixed the
  remaining flake8/mypy errors plus structlog-config and test-isolation bugs
  that had been failing every run.

---

## [1.0.0] — 2026-03-06

### Added
- 4-signal scoring pipeline: coherence, volatility, silence, gaming
- FastAPI REST API with 9-phase evaluation pipeline
- GDPR Art. 13–22 endpoints: `/explain`, `/contest`, `/review`
- AES-256-GCM encrypted audit log (PostgreSQL)
- Redis sliding-window rate limiting (Lua, 30 req/min)
- JWT RS256 authentication with dual API-key rotation
- APScheduler nightly audit purge with distributed Redis lock
- Docker multi-stage build with non-root user
- GitHub Actions CI: lint, unit tests, integration tests, Docker build
- spaCy `it_core_news_lg` for Italian NER
- RFC 7807 Problem Details error responses
- Deep `/health` endpoint (API + Redis + PostgreSQL + NLP)
- WP 4.1/4.3 compliance disclaimer on all explanation responses
- Dynamic weight matrix by source type (social/news)

### Known Limitations
- NLP accuracy ~55–62% (rule-based; see WP 4.1)
- Parameters not empirically calibrated
- Italian-only NLP pipeline
