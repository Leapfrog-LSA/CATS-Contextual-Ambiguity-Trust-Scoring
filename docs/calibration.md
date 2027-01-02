# Weight Calibration

CATS ships with hand-picked signal weights (WP 4.1 initial estimates). The
`cats.calibration` package lets you replace them with **empirically calibrated**
weights learned from a labelled dataset, using a small, dependency-free genetic
algorithm.

Because CATS scores are *ordinal* rankings (WP 4.3), calibration optimises a
**rank-agreement** metric rather than absolute error.

> **Attribution.** The pluggable-fitness GA design is inspired by the public
> [SantanderAI/genetic-algorithm](https://github.com/SantanderAI/genetic-algorithm)
> project (Apache-2.0). `cats/calibration/ga.py` is an independent
> reimplementation — no third-party code is bundled and there are no runtime
> dependencies.

## 1. Build a labelled dataset

A dataset is a `.jsonl` (one object per line) or `.json` array. Each record
carries the four signal values for one evaluation plus a ground-truth `label`
expressing how reliable that source actually was (higher = more reliable).
Labels only need to be **ordinally** meaningful.

```json
{"source_type": "social",
 "signals": {"coherence": 82.0, "volatility": 30.0, "silence": 10.0, "gaming": 12.0},
 "label": 85.0}
```

`source_type` is mapped onto one of three scoring groups: `social`, `news`, or
`default` (anything else). A sample dataset lives at
[`examples/calibration_sample.jsonl`](../examples/calibration_sample.jsonl).

### Getting `label`s without hand-annotation: distant supervision

Hand-labelling every source is the bottleneck. `cats.calibration.label_from_ratings`
reuses **existing** reliability ratings (NewsGuard, Media Bias/Fact Check,
fact-checker verdicts, NATO Admiralty Code) as labels by joining a source
catalogue (the `Fonti_OSINT` CSV) with a ratings file you supply, on normalised
hostname:

```bash
# --ratings: CSV (domain,rating) or JSON {host: rating}
# --scale:   mbfc | admiralty | numeric | custom
python -m cats.calibration.label_from_ratings \
    --sources Fonti_OSINT.csv \
    --ratings mbfc.csv \
    --scale mbfc \
    --out labels.jsonl
```

Output is a **label registry** — one `{source_id, source_type, label, url, rss}`
per *matched* source (the *labels* half of a dataset). It then reports the match
rate and the label band/`source_type` distribution so you can judge coverage and
balance before investing in message collection.

> **It never invents a rating.** Every label comes from the ratings file; sources
> with no rating are dropped. The tool only joins and maps the scale onto CATS's
> 0–100 ordinal.
>
> ⚠️ **Distant-supervision caveats.** External ratings carry their own editorial
> and geographic bias; domain-level ratings apply to *every* path under that host;
> and ratings sourced from the same evidence the signals measure risk **leakage**.
> Treat distant-supervision validation as indicative, and prefer expert
> annotation for a true gold standard (see
> [eu_ai_act/data_governance_art10.md](eu_ai_act/data_governance_art10.md)).

**Next step:** attach message histories to each source, producing the
`{..., "messages": [...]}` shape below, then run `build_dataset`.

### Attaching message histories from the RSS feeds

The registry already carries each source's `rss` feed (from the catalogue).
`cats.calibration.collect_rss` fetches those feeds (RSS 2.0 / RSS 1.0 / Atom),
turns each entry into a timestamped message (title + summary, HTML stripped,
dates normalised to ISO-8601 UTC) and emits the labelled sources. Each
message's `metadata` also keeps `link`, `title_len`, pseudonymous `authors`
IDs and `categories` when the feed has them. No signal reads these fields
yet; see
[`newsguard_criteria_comparison_2026-11.md`](newsguard_criteria_comparison_2026-11.md).

```bash
python -m cats.calibration.collect_rss \
    --labels labels.jsonl \
    --out labelled_sources.jsonl
    # --min-messages 3      # skip sources with fewer usable entries
    # --max-messages 200    # keep only the N most recent entries per source
    # --since 2026-01-01T00:00:00Z   # drop older entries
    # --timeout 15 --workers 8       # HTTP timeout / concurrent fetches
```

Sources with no feed, an unreachable/unparseable feed, or fewer than
`--min-messages` usable entries are skipped with a diagnostic, so the output
only contains sources `build_dataset` can use. Defensive parsing: responses are
size-capped (`--max-bytes`) and documents carrying a DTD are rejected.

> **Snapshot caveat.** An RSS feed only exposes the *recent* window of a
> source's activity (typically 10–50 entries). That is enough for the signal
> pipeline, but re-run the collector periodically and merge snapshots if you
> want longer histories — silence/volatility estimates improve with span.
> A single snapshot also weakens the *temporal split*: fast-publishing outlets
> all share "now" as their last activity while sporadic (often low-quality)
> sources sort into the past, so the holdout ends up label-flat.

### Accumulating history across snapshots

Dated snapshots (one `labelled_sources_<YYYY-MM-DD>.jsonl` per collection
day) are collected by a scheduled workflow in the separate data repository
[`Leapfrog-LSA/cats-snapshots`](https://github.com/Leapfrog-LSA/cats-snapshots),
not in this one: at ~2–4 MB a day they had become most of this repository's
size and history. The 67 snapshots committed here before the move —
2026-07-02 through **2026-09-30** — stay under `data/snapshots/` unchanged, and
are byte-identical to the data repository's copies. They stay because the published
calibration and research results cite them by path (the 2026-07-02/03/05
training snapshots and the 2026-07-06 future holdout among them); nothing is
added there any more.

To work with the full history, download the data repository's snapshots into
the same directory. Every file is checked against the repository's
`SHA256SUMS` manifest; files already present with a matching hash are skipped,
and a local file that differs is **never overwritten** — the remote version is
saved next to it as `<name>.remote` and the command exits non-zero, so you can
union the two with `merge_snapshots`:

The data repository is **private** since 2026-11-15, so the download needs a
GitHub token that can read it. A fine-grained personal access token with
read-only *Contents* access to `Leapfrog-LSA/cats-snapshots` is enough.
Export it as `CATS_SNAPSHOTS_TOKEN` (`GITHUB_TOKEN` and `GH_TOKEN` also work).
Without it, the command stops with a 404 that names these variables.

```bash
export CATS_SNAPSHOTS_TOKEN=...   # read-only token for the data repository
make snapshots-download        # = python -m cats.calibration.fetch_snapshots
# pin a data-repo commit for a reproducible run:
python -m cats.calibration.fetch_snapshots --ref <commit-sha>
```

Downloaded files are git-ignored (`data/snapshots/*.jsonl`), so they cannot be
committed back here by accident; the files that were already tracked stay
tracked.

`cats.calibration.merge_snapshots` unions snapshots into cumulative per-source
histories (messages deduplicated on `(timestamp, text)`, newest metadata wins):

```bash
python -m cats.calibration.merge_snapshots \
    --inputs data/snapshots/*.jsonl --out labelled_sources.jsonl
```

**Timestamp sanity filter.** Some feeds mix old or mis-dated items into their
"recent" window: a literal `1970-01-01` parser default, a feed serving
2022–2024 archive items. Merged into a history, they create multi-year fake
gaps that distort `silence` and `volatility`
([snapshot history audit](snapshot_history_audit_2026-09.md)). Use the
filter for any new calibration dataset built from the accumulated snapshots:

```bash
python -m cats.calibration.merge_snapshots \
    --inputs data/snapshots/*.jsonl --out labelled_sources.jsonl \
    --not-before 2026-06-01 --not-after <date of the newest snapshot>
```

- **What it keeps:** only messages dated within those whole UTC days, both
  ends inclusive. Once a bound is set, messages with an unparseable
  timestamp are dropped too.
- **The floor:** `2026-06-01` is the audit's data-driven break, not a guess.
  January–May 2026 held only 109 messages across all sources, then June
  jumps to 458.
- **The ceiling:** pass it explicitly and never default to "today", so a
  build gives the same output whenever it is re-run.
- **The report:**
  - A source the filter empties is **excluded and named**, because the
    temporal split cannot place a source without a timestamp.
  - A source that loses more than half its messages is kept but **flagged
    for a feed-health check**.
- **Defaults and scope:** the filter is off by default. Without the flags,
  the output is byte-identical to before, so the shipped July calibration
  inputs stay reproducible. It only affects the calibration dataset, never
  live scoring.

The strongest validation this enables: calibrate on the merged history up to a
cutoff, then validate on a **later snapshot** the calibrator never saw
(`split --cutoff <date of the last calibration snapshot>`).

### Generating the `signals` automatically from labelled sources

Computing the four `signals` by hand is impractical — they come out of the same
pipeline `/evaluate` runs. `cats.calibration.build_dataset` does it for you:
given *labelled sources* (messages + a reliability `label`), it runs the
pipeline and emits the calibration `.jsonl`.

Input (`.json` array / `{"sources": [...]}` or `.jsonl`), one source per record:

```json
{"source_id": "twitter:acme",
 "source_type": "social",
 "label": 80.0,
 "messages": [
   {"timestamp": "2026-01-01T08:00:00Z", "text": "..."},
   {"timestamp": "2026-01-01T09:00:00Z", "text": "..."}
 ]}
```

```bash
python -m cats.calibration.build_dataset \
    --input examples/labelled_sources_sample.jsonl \
    --out train.jsonl
    # --source-type social   # fallback when a record omits source_type
    # --no-init-nlp          # skip spaCy load (coherence -> neutral/0-confidence)
```

Each output record carries `source_type`, `signals` and `label` exactly as
before, plus one extra top-level key, `diagnostics` (never inside `signals`):
`source_id` (from the input, `null` when absent), `n_messages` (after
normalisation), `span_hours` (first to last message, `null` with fewer than
two), `signal_confidence` (per-signal `SignalResult.confidence`) and
`language` (`italian` / `other` / `unknown`, from
`cats.pipeline.language.detect_language`). It is **diagnostics only**:
`load_dataset`, calibration and `cats.calibration.evaluate` ignore it, so it
never weights, filters or excludes a sample, and it holds no message text. The
language detector is a function-word heuristic that only separates Italian
from "other" or "uncertain" (`unknown`). `research/holdout_composition.py`
counts a dataset's label x language mix from it; records without
`diagnostics` (all datasets committed before it existed) count as `unknown`.

`source_id` is optional (diagnostics only); records missing a `label` or
`messages` are skipped with a warning. The spaCy NER model is loaded once up
front so coherence runs at full fidelity — run `make nlp-download` first, or
expect coherence to degrade to a neutral value (exactly as a request does when
the model is unavailable). A sample input lives at
[`examples/labelled_sources_sample.jsonl`](../examples/labelled_sources_sample.jsonl).

> **Avoid leakage:** the `label` must come from independent ground truth (expert
> annotation, external ratings, later-confirmed outcomes) — never derive it from
> the same signals being calibrated. Use a **temporal** train/holdout split.

### Temporal train/holdout split

Split labelled sources **by time** before building the dataset — calibrate on the
past, validate on the future. `cats.calibration.split` offers two axes:

```bash
# default: cut every source's message history at a shared boundary
python -m cats.calibration.split --input sources.jsonl --holdout-fraction 0.2
# or a fixed boundary (messages at/after the cutoff form the holdout):
python -m cats.calibration.split --input sources.jsonl --cutoff 2026-01-01T00:00:00Z
# legacy: hold out whole unseen sources, ranked by their most recent message
python -m cats.calibration.split --input sources.jsonl --axis source
```

**Use the default `message` axis unless you know why you want the other one.**
On RSS data the `source` axis is degenerate: every live feed's newest message is
hours old at collection time, so ranking sources by it ranks them by *publishing
frequency*, which is close to a proxy for the label. Measured on the 2026-07-20
snapshot, Spearman(recency, label) = **+0.539**; on the merged 59-source pool the
`source` axis yields a 12-source holdout of which 11 are labels 70/85, while the
`message` axis yields 45 sources spanning five labels including the disinfo tail.
That degenerate holdout is what stopped the 2026-07-24 recalibration
(`docs/calibration_findings_2026-07-24.md`).

The `message` axis puts a source on **both** sides — earlier behaviour trains,
later behaviour validates — so it measures drift rather than generalisation to
unseen sources. With four weights there is no capacity to memorise a source, so
the overlap is not leakage; if you specifically want the unseen-source question,
`--axis source` still asks it, and becomes trustworthy once the pool is large
enough for its newest slice to be label-diverse on its own.

A side is dropped when it holds fewer than `--min-messages` (default 3, the same
floor `collect_rss` applies) — below that the behavioural signals are not
estimable. Both axes print the label distribution of each side and warn when a
holdout carries fewer than three distinct labels, since such a holdout cannot
rank anything.

It writes `train.jsonl` / `holdout.jsonl` (labelled-sources shape), which you
then run through `build_dataset` separately. Run `split` **before** `build_dataset`
because the post-build records carry no timestamp.

### End-to-end pipeline

```
sources.csv + external ratings
        │  label_from_ratings        → label registry
        │  collect_rss               → + messages from the RSS feeds
        ▼
labelled sources ──split──▶ train/ holdout
        │ build_dataset                    │ build_dataset
        ▼                                  ▼
   train.jsonl ──calibrate──▶ weights.json │
                                  └──────▶ evaluate(holdout) / report → accuracy declaration
```

## 2. Run calibration

```bash
make calibrate
# or, with full control:
# --metric: spearman or concordance
# --seed:   for reproducible runs
python -m cats.calibration \
    --dataset examples/calibration_sample.jsonl \
    --out calibrated_weights.json \
    --metric spearman \
    --generations 80 \
    --pop-size 60 \
    --seed 7
```

The run reports the baseline metric (current weights) versus the calibrated
metric, and writes a weights file:

```json
{
  "metric": "spearman",
  "score": 0.83,
  "baseline_score": 0.61,
  "improvement": 0.22,
  "groups": ["default", "news", "social"],
  "weights": {
    "social":  {"coherence": 0.41, "volatility": 0.19, "silence": 0.12, "gaming": 0.28},
    "news":    {"coherence": 0.52, "volatility": 0.14, "silence": 0.21, "gaming": 0.13},
    "default": {"coherence": 0.44, "volatility": 0.20, "silence": 0.18, "gaming": 0.18}
  }
}
```

## 3. Serve the calibrated weights

Point the `CATS_WEIGHTS_FILE` setting at the output file:

```bash
# .env
CATS_WEIGHTS_FILE=/path/to/calibrated_weights.json   # e.g. data/calibrated_weights.json
```

`cats.scoring.weights.get_dynamic_weights` loads this table at runtime and uses
it per source-type group, falling back to the static estimates when the setting
is unset or the file is missing/invalid.

> **Validated for production, most recently 28 Aug 2026.** `data/calibrated_weights.json`
> was originally validated on a **future** snapshot the calibrator never saw
> (6 Jul 2026): pairwise concordance 0.755, Spearman +0.553, band agreement
> 79.2% within one band, low tail discriminating correctly (see
> [calibration_findings_2026-07-28.md](calibration_findings_2026-07-28.md)).
> Since then, three diagnosed signal bugs (gaming's duplicated sub-score, a
> mistuned volatility threshold, a short silence threshold) were fixed, each
> with its own recalibration + future-holdout revalidation cycle on the same
> 56/53-source split — see
> [gaming_redesign_2026-08.md](gaming_redesign_2026-08.md),
> [volatility_retune_2026-08.md](volatility_retune_2026-08.md) and
> [silence_retune_2026-08.md](silence_retune_2026-08.md). **Current numbers:
> concordance 0.750 (0.762 with the domain-provenance penalty), Spearman
> +0.554 (+0.578)** — no regression from the original result, small
> movement within GA/measurement noise. These are the recommended
> production weights. **Caveat:** the result still rests mostly on the
> *silence* signal; coherence is a load-bearing tie-breaker; volatility and
> gaming carry little rank information even after their bugs were fixed — a
> content-credibility signal and a cross-source corroboration signal were
> both investigated as replacements and rejected on real data (see
> [content_credibility_spike_2026-08.md](content_credibility_spike_2026-08.md),
> [cross_source_corroboration_spike_2026-08.md](cross_source_corroboration_spike_2026-08.md)) —
> so re-validate before relying on CATS against an adversary who can manage
> their publishing cadence.
>
> **Backend requirement:** these weights were calibrated with the **SBERT**
> coherence backend, and the ablation diagnosis
> ([signal_diagnosis_2026-07.md](signal_diagnosis_2026-07.md)) shows coherence
> is the second-largest contributor to the validated concordance (LOSO
> −0.139). Deploy them with `COHERENCE_BACKEND=sbert`; with the default NER
> backend (or a missing spaCy model) that contribution is forfeited.

## 4. Evaluate scoring quality (eval harness)

Calibration *tunes* weights; the eval harness *measures* how well a given weight
set ranks sources against ground-truth labels — i.e. **are the score bands
meaningful?** It reuses the same metrics calibration optimises, so the numbers
are directly comparable.

```bash
make eval                       # static (WP 4.1) weights on the sample dataset
# or, with full control:
# --weights: omit to use the static estimates
# --json:    machine-readable output
python -m cats.calibration.evaluate \
    --dataset examples/calibration_sample.jsonl \
    --weights calibrated_weights.json \
    --json
```

It reports Spearman, pairwise concordance, a per-(predicted-)band table
(count, mean predicted score, mean label), **band agreement** (how often the
predicted band matches the band the label falls into, exact and within one
band), **per-class precision/recall/F1** (see below), and a per-`source_type`
breakdown.

### Per-class F1 — reading the low tail

Rank metrics average over the whole score range. A source set can rank well
overall while the *low tail* — the sources an analyst most needs flagged — is
missed entirely, and no single averaged number shows it. The harness therefore
also reduces both prediction and label to a binary class via `determine_band`
(`unreliable` = bands `low`/`very_low`, i.e. below 40; `reliable` = the rest)
and reports precision, recall and F1 for each side, plus their macro-F1.

The split is *derived* from the band cutoffs rather than hard-coded, so
changing the band thresholds moves it automatically — there is no second
threshold to keep in sync. A class with no labelled members (or no
predictions) reports `n/a` rather than `0.0`: the data cannot define the
quantity, which is not the same as the scorer failing.

On the 06-Jul-2026 future holdout with the shipped calibrated weights:

```text
Concordance (AUC~) : 0.750
Macro-F1           : 0.692

Per class (unreliable = bands low/very_low):
  class         supp  pred  precis  recall      f1
  unreliable      15     5   1.000   0.333   0.500
  reliable        38    48   0.792   1.000   0.884
```

Read together: every source CATS calls unreliable on this holdout *is*
unreliable, but it calls only 5 of the 15 — recall 0.333. That is
[§3.1 of the roadmap](piano_sviluppo_roadmap_2026-07.md) ("discrimination
rests on one signal") stated as a number instead of a description, and it is
the figure the Phase D recalibration has to move. Both figures rest on 53
sources; the perfect precision in particular is measured over 5 predictions
and should be read as small-sample.

**Before vs after calibration** is a one-command comparison. On the sample
dataset (12 rows; the calibrated weights are fitted on those same rows, so this
is not a validation):

```text
# static WP 4.1 weights
Spearman           : +0.993
Band agreement     : 50.0% exact, 100.0% within 1 band

# calibrated weights (python -m cats.calibration ... --seed 7)
Spearman           : +1.000
Band agreement     : 58.3% exact, 100.0% within 1 band
```

> **Polarity note (changed in v1.3.0).** Since v1.3.0 `aggregate_score` inverts
> the higher-is-worse signals (volatility, silence, gaming: `100 − value`)
> before the weighted average, so all weights are non-negative importances on a
> common reliability axis. Weights calibrated under the pre-1.3 engine are
> **invalid** — recalibrate. On ≤ 1.2.x the sample numbers above could even
> come out anti-correlated for the static weights; the July 2026 findings
> ([calibration_findings_2026-07.md](calibration_findings_2026-07.md)) document
> the defect on real data and the motivation for the change — see
> [architecture.md → Signal Polarity & Scoring](architecture.md#signal-polarity--scoring-design-decision).


### Uncertainty and paired comparison (optional)

Every number above is a point estimate on a few dozen sources. The harness can
also report how much it would move under resampling, and whether a candidate
weight table beats another *on the same rows*:

```bash
# --bootstrap-replicates: required, no default
# --bootstrap-level:      required, no default; strictly between 0 and 1
# --bootstrap-seed:       optional, default 0
# --compare-weights:      a weights file or the literal `static`
python -m cats.calibration.evaluate \
    --dataset holdout.jsonl \
    --weights candidate_weights.json \
    --bootstrap-replicates N \
    --bootstrap-level L \
    --bootstrap-seed S \
    --compare-weights production_weights.json
```

- **Method:** percentile bootstrap — dataset rows are resampled with
  replacement (stdlib `random.Random(seed)`, like the GA), scores are computed
  once per weight table with `predict_scores` and resampled by index, and the
  interval ends are the `(1−L)/2` and `(1+L)/2` percentiles of the defined
  replicates (linear interpolation). The method name, replicates, seed and level
  are printed with the result.
- **Metrics:** pairwise concordance, Spearman and the `unreliable` recall.
- **Undefined replicates are excluded and counted, never scored as 0:**
  concordance when the replicate has a single distinct label, Spearman when its
  predictions or labels are constant, `unreliable` recall when it contains no
  label below 40. The `excluded` column reports the count per metric.
- **Paired comparison (`--compare-weights`):** the same resampled rows are
  applied to both tables and the interval is for the difference
  `--weights table − --compare-weights table`; the point estimate of each table
  and their difference are printed alongside. A table compared with itself gives
  a difference of exactly 0.
- **Resampled unit:** the dataset row. Records carry no source identifier, so
  on a `message`-axis split a row is a source *slice*, not a whole source.
- **Output:** a trailing `Uncertainty:` section in the text output, a separate
  `uncertainty` key in `--json`. `--bootstrap-replicates` and
  `--bootstrap-level` are both required as soon as any of these options is
  given. **Without these options the output is byte-for-byte what it was
  before.**

No replicate count or level is a default of the tool. The values for the
January 2027 recalibration are fixed in the protocol below.

## Validation protocol for the January 2027 recalibration

> **Status: prepared for signature on 23 December 2026. Not yet signed.** It
> fixes *how* the recalibration will be judged; it records no result. It takes
> effect when the maintainer completes the [sign-off](#sign-off) at the end,
> which must happen before any snapshot dated after 2026-09-30 is scored or
> inspected. Until then every value below is a proposal.
>
> - Values marked **[maintainer, 23 Dec]** were chosen by the maintainer on
>   that date between two written options. The mark covers the sentence it
>   follows; the rest of the paragraph is a recommendation.
> - Every other value is a recommendation prepared for the maintainer. Signing
>   confirms it; the maintainer may change any of them before signing, and none
>   afterwards.
> - Scores stay ordinal, not calibrated probabilities (WP 4.1/4.3). Labels are
>   distant supervision (MBFC ratings and a disinformation registry); there are
>   no human labels.
> - Runs on the committed 53-source holdout only exercise the tooling. They
>   say nothing about the exit criterion.

### What is being judged

- **The candidate is one weights file.** The January candidate changes the
  aggregation weights only. **[maintainer, 23 Dec]** Band cutoffs
  (80/60/40/20), the silence threshold (96 h) and the domain-penalty
  coefficient (0.6) stay at their shipped values and are deferred to the
  spring attempt: the tools can compare two weights tables on one dataset, and
  nothing else.
- **How the candidate is produced:** `python -m cats.calibration` on the
  training build, with `--metric spearman --generations 80 --pop-size 60
  --seed 7`. The shipped table was produced with `--metric spearman --seed 7`
  and no other flag (`docs/silence_retune_2026-08.md`); its file records 80
  generations. The population size of that run is not recorded; 60 is the
  tool's default today and is passed explicitly here. The candidate is
  therefore meant to differ from production by its training data alone, as far
  as the record shows. Without `--seed` the run is not reproducible, so it
  must be passed.
- **One candidate, frozen first.** The candidate's sha256 is written into the
  run record before the holdout files are downloaded. No second candidate is
  scored on the January holdout.
- **Reference:** the shipped table `data/calibrated_weights.json`
  (sha256 `9e75332f…83df74`), called *production* below.

### Data

- **Sources.** Only sources whose `source_id` is in
  `data/snapshots/labelled_sources_2026-09-30.jsonl` (103 ids, sha256
  `6890aadb…51f30f`) are scored. Almost all of them are also training
  sources: "future" means a later period, not sources never seen. Built as
  stated below, the training set has 101 sources: 95 from this list and 6
  that are in earlier snapshots only (labels 50 to 85). Eight listed sources
  have no training row: seven label-10 feeds with no message since 1 June and
  one source with 2 messages. The training side is not filtered by this list.
  No tool filters by
  source, so after each merge the records whose `source_id` is not in that
  file are removed with a few lines of Python kept in the run record, and the
  removed ids are listed. This applies to the holdout and to the context run.
- **Training side.** The 67 files in `data/snapshots/` of this repository
  (2026-07-02 to 2026-09-30) and nothing else, merged with
  `merge_snapshots --not-before 2026-06-01 --not-after 2026-09-30`.
- **Holdout side: new messages only.** Messages dated 2026-10-01 to
  2027-01-10, one row per source. **[maintainer, 23 Dec]** The files of the
  private `cats-snapshots` repository are fetched once into a directory of
  their own. The head of the default branch is first resolved to a full commit
  SHA and written down; the fetch then uses that SHA
  (`fetch_snapshots --ref <full SHA> --dest <separate directory>`, with
  `CATS_SNAPSHOTS_TOKEN` exported), never the branch name. Every snapshot
  file at that commit is an input, including files
  dated after 2027-01-10, and they are merged with
  `merge_snapshots --not-before 2026-10-01 --not-after 2027-01-10`. The date
  filter does the selection. The file names in range, and the days with no
  file, are recorded before any score is read.
- **Split:** each merged file goes through
  `split --axis message --cutoff 2026-10-01T00:00:00Z --min-messages 3
  --train-out <file> --holdout-out <file>`, with four distinct file names:
  without them the tool writes `train.jsonl` and `holdout.jsonl` in the
  current directory, and the second run would overwrite the first run's
  training file with an empty one. On a one-sided file the tool warns that the
  other side is empty and writes an empty file for it; that is expected.
  `--axis source` is not used.
- **Minimum evidence:** 3 messages dated inside the window, the tool default
  and the minimum the product itself applies (`min_evidence_messages`). Every
  holdout message is new by construction, so no separate "new evidence" check
  is needed. Sources below the minimum, or with no message in the window, are
  not scored. They are listed in a separate table by label, counted by hand
  against the 103 ids. The split counts raw messages and the product counts
  them after normalisation, so after the build `diagnostics.n_messages` must
  be at least 3 in every holdout row; a row below that is moved to the table
  of sources not scored.
- **Size.** The roadmap's threshold stays at 100. **[maintainer, 23 Dec]**
  N is the number of scored holdout rows, not the 103 sources in the list. If
  N is below 100 the exit criterion is *not met: holdout size*, whatever the
  concordance; the run is still made and reported in full.
- **Low tail.** New unreliable sources are added for the spring attempt, not
  for January. **[maintainer, 23 Dec]** Work starts after signature. The
  source is the MBFC Factual Reporting rating, read by the maintainer and
  recorded with URL and date in `data/ratings_provenance.csv`. A candidate
  source is chosen by rating alone, before any scoring; it is skipped only if
  it is already present or its feed cannot be fetched, and each skip is
  logged. Sources added after 2026-09-30 are not scored in January. Whether
  this work may start before counsel has answered on the MBFC terms (see
  *Left to counsel*) is not decided here; the maintainer records that decision
  with the first new row.
- **Context run, no verdict.** The single newest snapshot file dated on or
  before 2027-01-10, limited to the 103 ids and otherwise built as it is, is
  evaluated with production and with the candidate and reported next to the
  holdout as the continuation of the 0.750 series. Rows of feeds with no new
  item repeat training rows, so it carries no verdict.
- **Labels.** Taken as stored in the snapshots. Sources whose label differs
  from the 2026-09-30 snapshot are listed in the report.

### Settings

| Setting | Value |
|---|---|
| Coherence backend | `COHERENCE_BACKEND=sbert` for every build |
| Resampling unit | The source: each holdout file has one row per `source_id`, checked before the run |
| Bootstrap replicates | 10,000 |
| Interval level | 0.95, two-sided |
| Seed | 0; no run is repeated with another seed |
| Interval method | Percentile bootstrap as implemented in `cats.calibration.evaluate` |
| Reference instant for item age | `2027-01-11T00:00:00Z`, passed as `--reference` |
| Live feed | Newest item at most 14 days old at the reference instant |
| Unreliable class | Label below 40 |

- **SBERT must really have run.** With `sentence-transformers` missing the
  build falls back to NER and still reports the configured backend. The build
  log must contain no `sbert_unavailable` or `sbert_inference_failed` line,
  and `diagnostics.signal_confidence.coherence` must be above 0 in every row.
  Otherwise the build is not used.
- **No skipped rows.** `build_dataset` must report 0 skipped records. If it
  does not, the skipped sources are removed from the sources file, the build
  is repeated, and this is recorded.
- **What the intervals cover.** They reflect resampling of these sources with
  the candidate held fixed. They do not cover the calibration step or sources
  never collected.
- **Re-runs.** A run that fails for a technical reason may be repeated with
  identical settings, and the failure is logged. No setting changes after the
  first holdout metric is seen.

**In plain words**

- *Concordance:* take every pair of sources with different labels; it is the
  share of pairs where the score puts the better-labelled source higher. 0.5
  is a coin flip, 1.0 is perfect. Labels have six levels (10, 30, 50, 70, 85,
  95).
- *Two-class AUC:* the same share, counting only pairs made of one unreliable
  source (label below 40) and one other source.
- *Interval:* the measurement is repeated 10,000 times on source lists drawn
  at random, with repeats, from the scored sources. The interval is the range
  that holds the middle 95% of those results. It shows how much the number
  depends on which sources happen to be in the list.
- *Paired difference:* both tables, or the score and a rule, are measured on
  the same random lists each time, and the interval is for the gap between
  them. If the whole interval is above 0, the first is better on these
  sources.
- *Lower end, upper end:* the two limits of an interval.

### Part A — the exit criterion

Every point estimate is reported with its interval, with the paired
comparison candidate against production (`--compare-weights`), and with the
`Per predicted band` table.

**A1. Concordance.** The quantity is the harness's six-level pairwise
concordance (the line `Concordance (AUC~)` of `cats.calibration.evaluate`),
without the domain-provenance penalty, on the holdout defined above. The
threshold 0.78 applies to the point estimate, and the interval fixes the
wording. The table is read from the top; the first matching row wins.

| Result | Wording |
|---|---|
| N below 100 | Not met: holdout size |
| Point estimate and lower end both at or above 0.78 | Met and demonstrated |
| Point estimate at or above 0.78 | Met at the point estimate, not demonstrated |
| Anything else | Not met |

The number is never published without its interval and this wording.

**A2. Low-tail recall.** The quantity is the paired difference in recall of
the unreliable class, candidate minus production, on the same rows, from
`--compare-weights`. The band cutoffs are unchanged in January, so the two
recalls are measured on the same class.

- *Flagged* means the score, without the domain penalty, falls in band low
  or very_low (below 40).
- *Improving* means at least one more unreliable source flagged, net, with
  macro-F1 not lower than production's (read from a second run with
  `--weights data/calibrated_weights.json`).
- If the scored holdout has no unreliable source, A2 is "not improving: no
  unreliable source".
- *Demonstrated* is used only if the lower end of the paired interval is
  above 0.
- The result is reported as a count, "k of n", for each table: n is `supp`
  and k is `recall` × `supp` on the `unreliable` row of the `Per class`
  table, read from the candidate run and from the production run.

**A3. Outcome.** The criterion is met only if A1 reads "Met and
demonstrated" or "Met at the point estimate, not demonstrated", and A2 is
"improving". The outcome is always stated with both qualifiers, for example
"met at the point estimate; recall improving by 1 of 8, not demonstrated". If
it is met, the candidate becomes eligible to ship;
releasing it stays a separate maintainer decision. If it is not met,
production stays unchanged, the candidate is not released on the strength of
any secondary figure, and the spring attempt follows as the roadmap says.

**What Part A does not validate.** The verdict covers the weights. The band
cutoffs, the silence threshold and the penalty coefficient are not changed
and not validated by it.

### Part B — comparison with timestamp rules

> Proposed on 2 December 2026. It is part of the protocol only if "Part B
> adopted" is ticked in the sign-off when the maintainer signs; the maintainer
> chose to adopt it on 23 December. It adds measurements; it changes no score,
> band or weight. Background:
> [`baseline_comparison_2026-12.md`](baseline_comparison_2026-12.md).

**Why.** Concordance can reach 0.78, or miss it, without showing whether the
score finds unreliable sources better than a rule built from item dates. On
the current 53-source holdout it does not demonstrably do so.

**What is run.** `research/baseline_comparison.py`, unchanged from the commit
recorded at sign-off, on the holdout dataset, with `--holdout-snapshot` set to
the exact sources file given to `build_dataset --input`, with
`--reference 2027-01-11T00:00:00Z` and the settings above. Each run is made
with `--json` and that output is the raw record: the field names used below
(`auc_unreliable_difference`, `live_stratum.unreliable_rows`) and the count
of excluded replicates appear only there, not in the text output. It is run
once with the candidate and once with production as `--weights`. Its printed
header "EXPLORATORY, not a confirmation" is fixed text in the script; the
status of the January run is the one this protocol gives it.

**Which table the verdict is read on.** The candidate if Part A is met,
otherwise production. The other run is reported as context.

**Deciding quantity.** The paired difference in the two-class AUC of
unreliable against the rest (`auc_unreliable_difference`), score minus rule,
on the whole scored holdout. Part A uses six-level concordance and Part B
uses the two-class AUC on purpose: Part A continues the roadmap's series,
Part B asks only about unreliable sources.

**Comparators.** `median_gap` and `newest_age`, each read separately. The
less favourable of the two verdicts stands. `silence` alone, the table
without `silence`, the static weights and `silence_then_cadence` are reported
as context.

**Margin.** 0.05 on the AUC scale. It is a judgement, not a calculation: the
smallest advantage over a free one-line rule considered worth the complexity
of the score.

**Reading.** The table is read from the top, the first matching row wins,
once per comparator. From most to least favourable:

| Interval of the difference | Verdict |
|---|---|
| Lower end above 0.05 | Demonstrated |
| Lower end above 0 | Better, size unproven |
| Upper end at or above 0.05 | Inconclusive |
| Upper end at or above 0 | Not better by a useful amount |
| Anything else | Worse than the rule |

**Floor.** With fewer than 20 unreliable live sources in the scored holdout
(`live_stratum.unreliable_rows` in the script's `--json` output) the only
verdict allowed is "inconclusive". The run is still made and reported. An inconclusive result
is repeated unchanged at the spring attempt. This differs from the 2 December
proposal, which also allowed "not better by a useful amount" below the floor.
The change is a recommendation: with so few sources neither a favourable nor
an unfavourable verdict can be trusted. The floor of 20 is a judgement with no
data behind the value.

**Scope of the verdict.** It holds "among sources with at least 3 new
messages in the window". The table of excluded sources shows how many
unreliable sources a rule "no new item in the window" would have flagged. The
score cannot see the gap between a source's last item and the reference
instant; `newest_age` can. The verdict is not checked separately on
MBFC-rated labels or by language.

**Reported next to every headline number:** recall of the unreliable class on
live feeds, the count of unreliable live sources, and the pair split "silence
tied / silence differs".

**Not reported in January** (each would need new code before signature): the
figure with the domain penalty and its interval; the split by label origin
(MBFC-rated or registry-derived) and by language.

### Expected outcome, written before the run

These are expectations, signed in advance so that a result is not re-read
afterwards. They are not results.

- **N.** In the 2026-09-30 snapshot 93 of the 103 sources had an item in the
  last 14 days and 96 in the last 90: feeds that stopped publishing have no
  new message. Between 90 and 99 scored sources are expected, below the
  threshold. "Not met: holdout size" is the likely outcome of A1.
- **Concordance.** The two earlier measurements on holdouts made only of
  later messages are 0.563 (25 July, 45 rows) and 0.537 (21 August, 75 rows),
  both for production (`calibration_findings_2026-08-21.md`). On the 53-source
  snapshot holdout, where the headline is 0.750, the 42 sources with silence
  0 give 0.658 (`baseline_comparison_2026-12.md`). A point estimate at or
  above 0.78 is not expected.
- **Recall.** The source list holds 16 unreliable sources; 8 had an item in
  the last 14 days of September and 9 in the last 90. About 8 are expected in
  the scored holdout, so one source is about 12 points. Production flagged
  none of the unreliable sources that publish regularly on the old holdout; a
  production recall of 0 is expected.
- **Part B.** The source list holds 16 unreliable sources in all, and the
  floor is 20. The January verdict can therefore only be "inconclusive",
  unless labels change. Adopting Part B in January buys the measurements and a
  rehearsal, not a verdict.

The value of the January run is therefore a clean measurement on new
messages and a rehearsed procedure for spring, not a passed criterion.

### Versions and code freeze

> Added on 2 January 2027, before signing, at the maintainer's request. Two
> rules; they change no threshold, criterion or verdict.

**Rule 1 — one environment, written down.** Every step, from the training
build to Part B, runs on one computer in one Python environment. Nothing is
installed, upgraded or removed there between the first step and the last.
Written into the run record before the candidate is fitted:

- operating system, processor type, the device SBERT runs on (processor or
  graphics card, with its model) and the output of `python -VV`;
- the full output of `python -m pip freeze`, which also lists the installed
  spaCy models;
- the SBERT model: its name, the commit of its files in the local Hugging
  Face cache (`refs/main` in the model's folder) and the sha256 of its weights
  file. The name alone is not a version: the code loads the latest one
  published. After the download every step runs with `HF_HUB_OFFLINE=1`, so
  that the files cannot change between two builds;
- every setting of `cats/core/config.py` that differs from its default, from
  the environment or a `.env` file, without keys, tokens or passwords.

The rehearsal (step 1 below) uses the same computer and environment. Its
versions are recorded too, and any difference from the run is listed.

**Rule 2 — the computation does not change between signature and report.**

- **The run uses one commit:** the first commit on `main` that contains the
  completed sign-off, called *the signed commit*. The paths listed below must
  be identical in it and in the commit written in the sign-off. Every step
  runs from a new clone at that commit, whatever is merged into `main` later.
  Before the training merge, `data/snapshots/` must hold exactly the 67
  committed `.jsonl` files: Git does not report extra ones.
- **These paths also stay unchanged on `main`** until the report is
  committed: `cats/pipeline/`, `cats/signals/`, `cats/scoring/`,
  `cats/core/config.py`, `cats/core/url_guard.py`,
  `data/calibrated_weights.json`, `data/snapshots/`,
  `research/baseline_comparison.py` and, in `cats/calibration/`,
  `__init__.py`, `__main__.py`, `build_dataset.py`, `calibrate.py`,
  `collect_rss.py`, `dataset.py`, `evaluate.py`, `fetch_snapshots.py`, `ga.py`,
  `merge_snapshots.py`, `objective.py` and `split.py`. Just before the
  report is committed, run `git fetch origin` and then `git diff --stat
  <signed commit> origin/main -- <these paths>`. It must print nothing, apart
  from a security fix recorded as an exception; its output goes into the run
  record.
- **Everything else may go on,** including the low-tail work for spring. The
  sources it adds are not scored in January: if they appear in the downloaded
  snapshots, the filter on the 103 ids removes them.
- **Exceptions.** An urgent security fix to one of these paths may be merged;
  the run stays on the signed commit. If a step cannot run without a fix, the
  fix is made and only the steps it affects are repeated. Once the holdout
  files have been downloaded, the candidate is not fitted again. Once the
  first holdout metric has been seen, a fix may not touch the datasets or a
  metric already seen either. Each exception is recorded as a deviation, with
  its diff and its reason.

### Order of operations

1. Rehearse the commands with SBERT on the committed snapshots, on a
   different window: train on messages up to 2026-08-31, hold out 2026-09-01
   to 2026-09-30. Any weights file it produces is deleted and is not the
   candidate. Only row counts and timings are read; the metric output is not
   opened and not committed. `research/protocol_rehearsal.py --workdir <a
   directory outside the repository>` runs this sequence on that window with
   the real command-line tools. Nothing is shown on screen except counts,
   timings and checks; logs stay in the work directory, and the fitted weights
   and every metric file are deleted at the end. It keeps no run record (no
   sha256) and cannot run the January protocol itself. It stops at once if the
   SBERT model does not load.
2. Sign this section (below). From here on rule 2 applies.
3. Record the versions (rule 1). Build the training set on the full window,
   fit the candidate, record its sha256.
4. Only then fetch `cats-snapshots` at one commit; record the commit and the
   sha256 of every file used.
5. Build the holdout and the context dataset; check the SBERT and
   skipped-rows rules.
6. Run Part A, then Part B if adopted. Commit the raw output unchanged, then
   the report.

If the private collection has gaps, or ends before 2027-01-10, the run is
made on what exists inside the window and the missing days are listed. The
window bounds do not move.

### Left to counsel

Nothing here decides these, and no file under `docs/eu_ai_act/` is
regenerated from the January run until counsel has decided:

- the wording "AUC-ROC ≥ 0.78" in `cats/calibration/report.py` and in the
  accuracy declaration, where the roadmap says concordance;
- whether intervals appear in the accuracy declaration;
- the terms of use of MBFC ratings and of the Tranco list (`NOTICE.md`).

### To record with the run

- The versions listed in rule 1 and the `git diff` output of rule 2.
- This repository's full commit SHA, with a clean working tree; the sha256 of
  `research/baseline_comparison.py` and `cats/calibration/evaluate.py` at
  that commit.
- The sha256 of `data/calibrated_weights.json`, `data/labels.jsonl`,
  `data/ratings.csv`, `data/ratings_provenance.csv` and
  `data/snapshots/labelled_sources_2026-09-30.jsonl`.
- The `cats-snapshots` commit and the sha256 of every snapshot file used;
  then of each merged file, split output, built dataset and the candidate
  weights file.
- Every command line as run, the count of excluded bootstrap replicates with
  each interval, and any deviation from this section with its reason.

### Sign-off

*To be completed by the maintainer. The two statements, the changes, the
commit, the name and the date are the maintainer's own: nobody else fills them
in. The Part B line records a decision the maintainer gave on 23 December
2026; the maintainer may still untick it before signing.*

- [ ] I have read this section and confirm every value in it, including the
  four marked **[maintainer, 23 Dec]**.
- [ ] No snapshot dated after 2026-09-30 has been scored or inspected, by me
  or on my instruction.
- [x] Part B adopted. **[maintainer, 23 Dec]** *(Untick to run Part A only.)*
- **Disclosure, completed 29 December 2026 (before signing).** Three runs
  recorded in this repository or known from its test files scored live
  articles, including articles dated after 2026-09-30.

  *9 November 2026* ([`watchlist_probe_2026-11.md`](watchlist_probe_2026-11.md)).
  CATS scored 852 of the 1,088 feeds in the public catalogue, with the default
  NER backend. Up to 86 of the 103 listed sources were in that catalogue, 48
  of them with the same feed address; none of the 86 is unreliable (label
  below 40). The report gives aggregates only, so how many of the 86 received
  a score is not known.

  *24 December 2026*, two test runs of CATS 1.12.0 with SBERT:
  - Run 1, on the feeds listed in the public catalogue and on the domains of
    the disinformation watchlist: about 69 of the 103 listed sources received
    a score, 5 of them unreliable (label below 40). Scores of catalogue and
    watchlist sources were compared as groups.
  - Run 2, on all 7,466 catalogue sources: about 71 of the 103 received a
    score, none of them unreliable.

  Together the two December runs scored about 78 of the 103 sources. In all
  three runs, sources are matched by host or feed address, and the articles
  came from the live feeds, not from the `cats-snapshots` files. The December
  scores were not used to fit weights or to change any threshold or any value
  in this section. The weights file, the band cutoffs and the `silence`
  threshold have not changed since the November run. PR #277, merged on 24
  December, changed the domain-provenance check; its result is identical for
  all 103 sources, with and without the Tranco table.

  Live feeds of the listed sources were also read without a scoring run: the
  feed-health rounds of 9 October and 7 November 2026
  ([`feed_health_2026-07.md`](feed_health_2026-07.md)) checked their status and
  the date of the newest item. The same log cites the command
  `cats score corriere.it`, which also computes a score, on 21 October.
- Changes made before signing, if any: *TODO (maintainer) — write "none" if
  there are none*
- Commit of this repository at signature: *TODO (maintainer) — the full SHA
  of the commit on `main` that the signed section is committed on top of*
- Name and date: *TODO (maintainer) — before the candidate is fitted, and
  before 12 January 2027.*

The section is signed when both statements are ticked and the last three
lines are filled in. Until then it is not in force, whatever the Part B line
says.

## 5. Accuracy declaration (EU AI Act Art. 15)

`cats.calibration.report` runs the eval harness on a holdout dataset and renders
a Markdown **accuracy declaration** for the Annex IV §6 / Art. 15 section. The
measured metrics are filled in; provenance and sign-off stay `TODO` (they need
human/legal input — the generator never fabricates them).

```bash
# --weights: omit to use the static estimates
python -m cats.calibration.report \
    --dataset holdout.jsonl \
    --weights calibrated_weights.json \
    --out docs/eu_ai_act/accuracy_declaration.md
```

This is the last step of the chain: once a real labelled holdout exists, going
from data to a validated accuracy declaration is a single command.

## Metrics

| Metric | Meaning |
|---|---|
| `spearman` (default) | Spearman rank correlation between predicted scores and labels |
| `concordance` | Pairwise concordance (AUC-like); fraction of correctly ordered pairs, ties = 0.5 |

## Caveats

- Calibration is only as good as the labelled data: small or biased datasets
  produce overfit weights. Validate on a held-out split before deploying.
- Weights are normalised to sum to 1.0 per group on decode.
- This tunes the **aggregation weights** only; signal algorithms and band
  thresholds are out of scope (future work).
