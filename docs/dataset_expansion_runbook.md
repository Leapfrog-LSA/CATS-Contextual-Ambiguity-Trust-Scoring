# Dataset expansion runbook — growing and maintaining the labelled registry

**Goal.** Grow the labelled source set toward the ≥100-source future-holdout
target (v2.0), prioritising the scarce cell — **Italian high-reliability
outlets** — and keeping the collection healthy. The Italian high tail is thin:
only a handful of Italian nationals are both labelled and collected today. Pair
this with the feed-health repair loop in
[feed_health_2026-07.md](feed_health_2026-07.md), so dead feeds are not silently
dropping sources from every collection.

**This needs a network session** (RSS + MBFC access) — the default *Trusted*
network level does not reach arbitrary feeds/MBFC, so run it under *Full* or a
*Custom* allowlist (see [cloud_setup.md](cloud_setup.md) §3). Everything below
is verified against the current CLIs and data model; nothing here fabricates
feeds or ratings.

## ✅ RESOLVED (2026-07-24): spaCy Italian model downloads fine under default *Trusted* network — the 2026-07-23 block does not reproduce

The 2026-07-23 note above (session-scoped GitHub grant needed for
`explosion/spacy-models`) does **not** reproduce in a fresh 2026-07-24 session
running under the *default* network level. `docs/cloud_setup.md` §3 already
documents that the default **Trusted** level includes `github.com` and its
release-asset hosts; `python -m spacy download it_core_news_lg` completed a
clean 567.9 MB download and `spacy.load('it_core_news_lg')` loads correctly —
no `add_repo` call, no GitHub-scope grant, no custom network level needed.
The most likely explanation is a session/environment-specific GitHub-proxy
restriction present on 2026-07-23 that isn't universal — treat that block as
environment-specific, not as a standing constraint of this repo. Always
re-verify with `python -c "import it_core_news_lg"` before trusting
NER-coherence fidelity in a calibration run; don't assume either the block or
the fix carries over session to session.

## ⚠️ NEW FINDING (2026-07-24): the current 59-source pool doesn't support a validating temporal holdout

With the spaCy blocker resolved, the full pipeline (merge all 6 committed
snapshots → temporal split → `build_dataset` with real NER → GA calibration →
`evaluate` on the future holdout) now runs end-to-end. It should **not** be
shipped yet: merging all snapshots through 2026-07-20 yields only 59 sources
total, and `split.py`'s temporal split (most-recent 20% by latest-message
time) puts 11 of the 12 holdout sources at label 70 or 85 (mostly outlets
repaired/added by the recent feed-health rounds, which skew mid/high) with a
single label-10 outlier and nothing else — no mid-range spread. Rank-agreement
metrics on that holdout are close to meaningless: the newly calibrated
candidate scored *worse* than both the static baseline and the still-shipped
Jul-6 production weights on it (concordance 0.359 vs 0.436 baseline vs 0.487
current-production; full numbers and the decision not to ship in
[calibration_findings_2026-07-24.md](calibration_findings_2026-07-24.md)).
`data/calibrated_weights.json` and the committed `data/train*.jsonl` /
`data/holdout*.jsonl` are **unchanged** — recalibrating on this pool would be
a regression, not an improvement. This reinforces the exit criterion below
(≥100 sources, spread across bands): grow the pool first, then recalibrate.

## ⚠️ SAFETY: `data/labels.jsonl` is curated — never regenerate it destructively

`data/labels.jsonl` is **not** reproducible from `Fonti_OSINT.csv` + `ratings.csv`
alone. Verified (18 Jul 2026): `label_from_ratings --ratings data/ratings.csv
--scale mbfc --out data/labels.jsonl` produces **141** records vs the committed
**160**, silently **dropping the entire low tail** (e.g. *Corriere del Corsaro*
label 10, *Activist Post*/*Before It's News* label 30). Those low-reliability
labels come from the **documented-disinformation registry**
(`data/disinfo_sources.csv`), which is merged in separately — MBFC's
`ratings.csv` has no Low/Very Low entries. **Regenerating the file straight to
`data/labels.jsonl` deletes the ground-truth low tail — the core of the
validation.** Always write MBFC output to a *separate* file and merge, or append
new rows to the curated `labels.jsonl` (as the worked example below does).

## The real state of the registry (verified, network-free — corrects an earlier premise)

An earlier draft said the catalogue held "only 3 Italian RSS feeds". That was an
artefact of filtering on `Lingua=IT`; the column is mostly blank and the
catalogue has **duplicate rows per outlet**. In reality the major Italian
nationals are **already present** — `ansa.it`, `ilfattoquotidiano.it`,
`ilgiornale.it` are labelled *and* collected; `corriere.it` and
`ilsole24ore.com` are labelled (85 / 70) but **not collected**, because the
duplicate catalogue row that wins the join has an empty `RSS Feed`. So the real
work is smaller and different than "add ~30":

1. **A few genuinely-missing outlets** — done in this session: `repubblica.it`
   and `open.online` added (MBFC **High**, read from source; feeds verified 200).
2. **Catalogue data-quality** — deduplicate the rows so the feed-bearing row
   wins, or set the RSS on the winning row, so already-labelled outlets
   (`corriere.it`, `ilsole24ore.com`) actually get collected.
3. **Low tail** — MBFC has no Low/Very Low; Italian low-reliability sources come
   from the disinfo registry. Growing the Italian *high* tail is the scarce
   need, but the pool of Italian high-reliability nationals is itself limited.

## Data model (what a new source needs)

1. **Catalogue row** in `data/Fonti_OSINT.csv` — columns:
   `Macro-categoria, Sottosezione, Fonte, URL, RSS Feed, Lingua, Paese / Area, Accesso, Note`.
   Set `Lingua=IT`, a working `RSS Feed` URL, and the homepage in `URL`.
2. **Rating row** in `data/ratings.csv` — `domain,rating` on the MBFC *Factual
   Reporting* scale (`Very High | High | Mostly Factual | Mixed | Low | Very Low`).
   `domain` must match the catalogue `URL`'s host (no `www.`).

The joiner drops any catalogue source with no matching rating, so both rows are
required.

## Candidates to VERIFY (do not assume ratings or feeds)

Well-known Italian national outlets to consider adding. **Each row's RSS URL and
MBFC Factual-Reporting rating must be looked up and verified** before it is
committed. Status as of 2026-08-30 (was all blank/unverified before):

| Outlet | Homepage | RSS (verified) | MBFC rating |
|---|---|---|---|
| Corriere della Sera | corriere.it | `xml2.corriereobjects.it/feed-hp/homepage-restyle-2025.xml` (since 2026-10-21; was `rss/cronaca.xml`, stale since 2026-09-02) — in catalogue, labelled, collected | High |
| La Repubblica | repubblica.it | `repubblica.it/rss/homepage/rss2.0.xml` — labelled, collected | High |
| Il Sole 24 Ore | ilsole24ore.com | `ilsole24ore.com/rss/italia.xml` — labelled, collected | Mostly Factual |
| ANSA | ansa.it | `ansa.it/sito/ansait_rss.xml` — labelled, collected | High |
| La Stampa | lastampa.it | `lastampa.it/rss/copertina.xml` — **added 2026-08-30** (found via homepage RSS autodiscovery; catalogue cell was empty) | **High**, added 2026-08-30 (mediabiasfactcheck.com/la-stampa/) |
| Il Post | ilpost.it | `ilpost.it/feed/` — labelled, but currently **blocked** (403 to this egress on both httpx and curl; `research/feed_health_audit.py` flags it, not a catalogue bug — IP-reputation pattern per `feed_health_2026-07.md`) | High |
| Rai News | rainews.it | **not found** — the catalogue's `rainews.it/rss` cell 200s but is an HTML "Archivio RSS" directory page, not a feed; no per-section feed URL surfaced via homepage autodiscovery or by reading that page. Left blank rather than guess a subpage | **not covered by MBFC** (checked 2026-08-30, two targeted searches) |
| Il Fatto Quotidiano | ilfattoquotidiano.it | `ilfattoquotidiano.it/feed/` — labelled, collected | High |
| Open | open.online | `open.online/feed/` — labelled, collected | High |
| Wired Italia | wired.it | `wired.it/feed/rss` — **fixed 2026-08-30** (old catalogue value `wired.it/feed/` now 400s; new URL confirmed live via autodiscovery + real `<item>`s) | **not covered by MBFC** for the IT edition — only the US/global *Wired Magazine* has a page, a different editorial operation; applying its rating to `wired.it` would misattribute, so left unrated |

Net: only **La Stampa** was a genuine gap (added). The other placeholders had
already been resolved in earlier sessions but the table was never updated to
say so — verify against the table above before re-researching an outlet from
scratch. Rai News and Wired Italia remain open, blocked on the reasons above
rather than on missing verification effort; re-check periodically in case
MBFC adds either or RaiNews starts advertising a real feed.

For the low tail, add a few documented Italian low-reliability feeds (e.g. from
the disinformation registry in `data/disinfo_sources.csv` that expose RSS) —
same two-row procedure, rating `Low`/`Very Low`.

> Leakage discipline (CLAUDE.md): ratings come from MBFC (or the documented
> disinfo registry), never invented; the labelled set is never used as a
> scoring feature. Re-verify each MBFC page — ratings change over time.

## Low tail for the spring 2027 attempt: `cats.calibration.add_low_tail`

The January 2027 protocol (`docs/calibration.md` → *Data* → *Low tail*) grows
the live low tail for the spring attempt with MBFC **Low** / **Very Low**
sources *chosen by rating alone, before any scoring*, read by the maintainer
and recorded with URL and date. Use this command for it, not the two-row
procedure above. Maintainer guide, in Italian:
[guida_coda_bassa.md](guida_coda_bassa.md).

```bash
# Dry run: writes nothing, prints one outcome per row.
python -m cats.calibration.add_low_tail --candidates my_candidates.csv
# Apply: appends to the three files below and logs every row.
python -m cats.calibration.add_low_tail --candidates my_candidates.csv --apply
```

- **Input:** a hand-filled CSV with columns
  `domain,name,mbfc_rating,mbfc_url,retrieved,site_url,rss_url,source_type`
  (template `examples/low_tail_candidates_template.csv`, fake example
  `examples/low_tail_candidates_example.csv`). `name`, `rss_url` and
  `source_type` may be empty; an empty `rss_url` is looked up in the
  homepage's `<link rel="alternate">`. A file that is not UTF-8, is empty or
  lacks a required column stops the run with an Italian message.
- **Rating:** only `Low` / `Very Low`, mapped by `label_from_ratings.map_label`
  (30 / 10). A missing or other rating makes the row invalid; nothing is
  inferred or corrected (letter case is normalised to the files' spelling).
- **MBFC:** never requested. `mbfc_url` is only checked to be an MBFC address;
  a `domain`, `site_url` or `rss_url` on MBFC is refused and a feed link on
  MBFC found on a homepage is ignored. A redirect to MBFC is refused before
  it is requested (`on_hop` in `collect_rss.fetch_feed`). The MBFC terms are
  left to counsel.
- **Four outcomes**, each reported and, with `--apply`, logged:
  - `aggiungibile` / `aggiunta`;
  - `già presente` — normalised host (lowercase, no `www.`, no trailing dot,
    IDNA) in `labels.jsonl`, `ratings.csv` or `ratings_provenance.csv`; the
    same feed (scheme ignored) as a row of `labels.jsonl`; or a repeat of an
    earlier row of the same file;
  - `saltata` — feed not fetchable, not parseable, or not given and not found
    on the homepage;
  - `non valida` — an input error to correct (incomplete row, malformed
    domain, URL or date, a control character or line break in a field, a
    rating other than Low / Very Low, a `name` already used by another
    source).

  Only `già presente` and `saltata` are exclusions in the protocol's sense.
  `data/disinfo_sources.csv` is not read: a domain listed only there is
  treated as new. A subdomain or parent domain of a present host is added
  with a note, not skipped.
- **Rating alone:** no score, signal, silence value or publishing frequency is
  computed or shown, and rows keep the file order. The feed is fetched with
  `collect_rss.fetch_feed` (refuses non-public addresses at every hop) and
  parsed with `collect_rss.parse_feed`; as in the collector, an item counts
  only if it has a date and a text, and no item date is shown, stored or
  compared. Only the item count is printed, as information. Unlike
  `research/feed_health_audit.py`, there is no `stale` outcome.
- **Append-only, all or nothing:** `data/ratings.csv`,
  `data/ratings_provenance.csv` (both CRLF, kept) and `data/labels.jsonl`
  only get new lines at the end. The four appends (with the log) are undone
  on any error (a target that cannot be synced to disk is not an error),
  after checking all four files. `--apply` holds a lock,
  `data/.add_low_tail.lock` (git-ignored), so two runs cannot overlap. A run
  killed outright leaves it behind; the command then refuses to run, touches
  nothing and prints the `git diff` / `git restore` steps to follow by hand.
  If the lock notes that every row was written, it says to delete only the lock.
  A re-run on the same file adds nothing new. `data/Fonti_OSINT.csv` is not
  touched, so — like the curated low tail above — these rows are not
  reproduced by `label_from_ratings`.
- **Log:** `data/low_tail_additions_log.csv` (`date,domain,outcome,reason`,
  date in UTC), created on the first `--apply` and versioned. Sources dated
  after 2026-09-30 are not scored in the January run.
- **Open, for the maintainer:** when to start relative to counsel's answer on
  the MBFC terms; how the private collector in `cats-snapshots` picks up new
  `labels.jsonl` rows (not documented here). The guide suggests checking only
  the source count of a later snapshot; whether that check is allowed before
  the January run under the sign-off statement is left to the maintainer.
  Also open: whether a feed "not parseable" or "not found" counts as the
  protocol's "feed cannot be fetched", and
  whether sources listed in the disinformation registry should be excluded
  (a selection rule the protocol does not have).

Note: when the SAFETY section above was written, `ratings.csv` held no Low /
Very Low rows (the eight MBFC-rated low-tail outlets are only in
`ratings_provenance.csv`). Rows added with `add_low_tail` are written to both.

## Pipeline (verified CLI sequence)

Run from the repo root after editing the two CSVs:

```bash
# 1. Join catalogue + ratings into the MBFC registry — to a SEPARATE file, then
#    merge with the disinfo-registry low tail. NEVER --out data/labels.jsonl
#    directly (it drops the curated low tail — see the SAFETY section above).
python -m cats.calibration.label_from_ratings \
  --sources data/Fonti_OSINT.csv --ratings data/ratings.csv \
  --scale mbfc --out data/labels_mbfc.jsonl
# then merge data/labels_mbfc.jsonl with the disinfo-registry labels into
# data/labels.jsonl (union by source; keep the existing low tail).

# 2. Collect a dated snapshot of each feed's recent messages (NETWORK).
mkdir -p data/snapshots
python -m cats.calibration.collect_rss \
  --labels data/labels.jsonl \
  --out "data/snapshots/labelled_sources_$(date -u +%F).jsonl" \
  --workers 8 --timeout 20 \
  --user-agent "Mozilla/5.0 (X11; Linux x86_64) CATS-calibration/1.0"

# 3. Confirm the new feeds are healthy BEFORE calibrating (network).
python research/feed_health_audit.py   # the new sources should be 'ok', not dead/not-xml/stale

# 4. Merge all snapshots into cumulative histories.
python -m cats.calibration.merge_snapshots \
  --inputs data/snapshots/labelled_sources_*.jsonl \
  --out data/labelled_sources.jsonl

# 5. Temporal split (calibrate on past, validate on the future snapshot).
python -m cats.calibration.split --input data/labelled_sources.jsonl \
  --holdout-fraction 0.2 --train-out data/train_sources.jsonl \
  --holdout-out data/holdout_sources.jsonl

# 6. Build the signal datasets (needs the spaCy model for full-fidelity
#    coherence — see the BLOCKED note above if `it_core_news_lg` isn't
#    installed; verify with `python -c "import it_core_news_lg"` first).
python -m cats.calibration.build_dataset --input data/train_sources.jsonl   --out data/train.jsonl
python -m cats.calibration.build_dataset --input data/holdout_sources.jsonl --out data/holdout_future.jsonl
```

## Exit criteria

- Italian sources present across the label bands (not clustered only in the low
  tail), and no dead feeds among the new sources (`research/feed_health_audit.py`).
- ≥ 100 sources with collected text.

### Composition by label x language (descriptive, not an exit criterion)

`research/holdout_composition.py --dataset <file>.jsonl` counts a dataset's
records per label x detected language (`italian` / `other` / `unknown`), how
many sources have at least one signal confidence below 1, and the min / median
/ max of `n_messages`. It reads the `diagnostics` block that
`cats.calibration.build_dataset` now writes; it changes no score, band, weight
or dataset. The language detector (`cats.pipeline.language.detect_language`)
only tells Italian from *other* or *uncertain*.

The committed datasets (`data/train.jsonl`, `data/holdout_future.jsonl`,
`data/holdout.jsonl`) predate `diagnostics`, so the script counts every record
in them as language `unknown`: the language split of the current pool is **not
known** from these files and is not estimated here. Only the per-label totals
below come from running the script (`data/holdout_future.jsonl`, 53 records,
all without diagnostics; `data/train.jsonl`, 56 records, all without
diagnostics).

| Label | Language | Current count `holdout_future.jsonl` | Current count `train.jsonl` | Minimum | Missing |
|---:|---|---:|---:|---|---|
| 10 | not known (all `unknown`) | 12 | 13 | da decidere (maintainer) | da decidere (maintainer) |
| 30 | not known (all `unknown`) | 3 | 3 | da decidere (maintainer) | da decidere (maintainer) |
| 50 | not known (all `unknown`) | 3 | 4 | da decidere (maintainer) | da decidere (maintainer) |
| 70 | not known (all `unknown`) | 13 | 13 | da decidere (maintainer) | da decidere (maintainer) |
| 85 | not known (all `unknown`) | 21 | 22 | da decidere (maintainer) | da decidere (maintainer) |
| 95 | not known (all `unknown`) | 1 | 1 | da decidere (maintainer) | da decidere (maintainer) |

The per-cell minimum, and whether it becomes a binding exit criterion, is a
maintainer decision; the exit criteria above are unchanged. A per-language
count needs datasets rebuilt with `build_dataset` (which requires the source
input of the August 2026 run and a check that the four signals match the
committed ones — not done).

### Stale feeds (proposta, da confermare dal maintainer)

*Proposal, to be confirmed by the maintainer — not a binding criterion.*
`research/feed_health_audit.py` already classifies a feed as `stale` when it
answers and parses correctly but its own newest item is older than
`STALE_AFTER_DAYS`. The checkpoint of 2026-08-21
([`docs/calibration_findings_2026-08-21.md`](calibration_findings_2026-08-21.md))
found 15 of the 95 merged sources stale, 8 of them label-10, and recommended
"fix or replace" them. Whether a `stale` new source should be kept out of the
labelled pool, and what to do with the stale sources already in it (repair,
replace, keep), is for the maintainer to decide; how many of those 15 have
since been fixed is not verified. No source is removed by this runbook.

### The feed-health check concerns the whole pool

With the `message` axis (the default of `cats.calibration.split`) every
source's history is cut at a shared cutoff, so a source appears on **both**
sides — earlier messages in train, later ones in the holdout. A dead or stale
feed therefore affects calibration and validation alike: the feed-health check
of step 3 applies to the pool, not only to the holdout.

Only then is it sound to recalibrate (with the diagnosis inputs — volatility
threshold, silence 96 h, gaming redesign) and re-validate on the new future
holdout, each per the CLAUDE.md discipline.
