# Baseline comparison: CATS against "silence only" and timestamp rules — 2026-12-02

The roadmap's first risk is that discrimination rests on `silence`. This note
measures what the full score adds over that one signal, and over rules a
reader could compute from item dates alone. It is **measurement only**: no
signal, score, band, weight or `ENGINE_VERSION` changes.

> **Status: exploratory, not a confirmation.** Every number below comes from
> the committed 53-source holdout, which shares all its sources and half its
> messages with the training data and was read while several thresholds were
> chosen (see [What the holdout can support](#what-the-holdout-can-support)).
> Labels are distant supervision (MBFC ratings and a disinformation
> registry), so the figures are ordinal rank agreement with those labels, not
> probabilities and not human judgements (WP 4.1/4.3).
>
> **On the roadmap constraint.** This was run on 2 December 2026, before the
> mid-December date of "no spike on new signals", and without a maintainer
> decision on whether that constraint covers research-only baselines. The
> timestamp rules below are comparators, not signals. If the maintainer reads
> the constraint as covering them, that part can be withdrawn.

## Summary

1. **CATS ranks better than its own silence signal on the six-level
   ordering.** Concordance +0.104, 95% interval [+0.017, +0.190]. On Spearman
   ([−0.114, +0.294]) and on separating unreliable sources from the rest (AUC
   +0.066, [−0.019, +0.169]) the difference is not distinguishable from zero.
2. **CATS is not demonstrably better than a one-line timestamp rule.**
   Ranking sources by the age of their newest item gives concordance 0.754
   against 0.750 for CATS (difference −0.003, [−0.159, +0.152]). Its AUC for
   the unreliable class is higher as a point value (0.884 against 0.814), but
   that difference is not distinguishable from zero either (−0.070,
   [−0.204, +0.044]). The intervals are wide: the data cannot tell the two
   apart, in either direction.
3. **On feeds a silence rule cannot see, CATS flags nothing.** Where silence
   is 0 (42 sources, 7 of them unreliable), CATS puts none of the 7 in a low
   band: their scores run from 63.8 to 69.9. All 5 unreliable sources CATS
   catches are silent ones.
4. **Two signals carry the score.** Without `volatility` or without `gaming`
   concordance is 0.751 against 0.750 with them: no measurable contribution.
   The gain over silence comes from `coherence`.
5. **Calibrated weights are not demonstrably better than the static ones**
   on this holdout: +0.017, [−0.056, +0.086].

None of this is a reason to change a weight or a threshold now. It is the
input for the January 2027 protocol
([`calibration.md`](calibration.md#validation-protocol-for-the-january-2027-recalibration)).

## How it was measured

```bash
python research/baseline_comparison.py \
    --holdout data/holdout_future.jsonl \
    --weights data/calibrated_weights.json \
    --holdout-snapshot data/snapshots/labelled_sources_2026-07-06.jsonl \
    --train-snapshots data/snapshots/labelled_sources_2026-07-02.jsonl \
                      data/snapshots/labelled_sources_2026-07-03.jsonl \
                      data/snapshots/labelled_sources_2026-07-05.jsonl \
    --bootstrap-replicates 10000 --bootstrap-level 0.95
```

- **CATS** is the shipped weighted mean (`predict_scores`) with
  `data/calibrated_weights.json`, without the domain-provenance penalty.
- **Weight-table references** go through the same scoring path: one signal
  alone, the calibrated table with one signal left out and renormalised, the
  static WP 4.1 weights.
- **Timestamp references** use the item dates of the holdout snapshot and
  nothing else: no text, no NLP, no labels, no fitting.
  - `median_gap`: minus the median gap between consecutive items.
  - `newest_age`: minus the age of the newest item at the end of the snapshot
    day (the snapshot records no fetch time).
  - `silence_then_cadence`: order by the shipped silence value, break ties by
    median gap, then by newest-item age.
- **Intervals** are the paired percentile bootstrap of
  `cats.calibration.evaluate` (10,000 replicates, level 0.95, seed 0, rows
  resampled). The same resampled rows are applied to both scores, so each
  interval is for the difference itself.
- **Row matching.** The holdout rows carry no `source_id`. The script matches
  them to the snapshot by row order and checks label, source type and the
  recomputed silence value for all 53; a mismatch stops the run. The check
  catches a wrong file or a shifted order. It cannot catch a swap between two
  rows that agree on all three, so the snapshot must be the file the holdout
  was built from, in its order.

The timestamp rules are comparators. They are not signals, are not in
`SIGNAL_NAMES`, and nothing in the scoring path reads them.

## Results

n = 53 sources, 15 unreliable (label below 40).

**Full CATS**

| Metric | Value | 95% interval |
|---|---:|---:|
| Concordance | 0.750 | [0.640, 0.845] |
| Spearman | +0.554 | [+0.317, +0.731] |
| Recall of unreliable (bands) | 0.333 | [0.091, 0.600] |
| AUC, unreliable against the rest | 0.814 | — |
| Recall in a review queue of 11 | 0.533 | — |

The review queue has as many places as a silence rule flags (11 sources have
silence above 0). It reads recall without depending on where the band cutoff
falls.

**CATS minus reference** (positive = CATS better)

| Reference | Concordance | Δ concordance [95%] | Δ Spearman [95%] | AUC unreliable | Queue recall |
|---|---:|---:|---:|---:|---:|
| `silence` only | 0.646 | +0.104 [+0.017, +0.190] | +0.080 [−0.114, +0.294] | 0.748 | 0.533 |
| `coherence` only | 0.528 | +0.222 [+0.089, +0.361] | +0.492 [+0.199, +0.789] | 0.458 | 0.133 |
| `volatility` only | 0.561 | +0.189 [+0.059, +0.322] | +0.403 [+0.120, +0.682] | 0.624 | 0.400 |
| `gaming` only | 0.482 | +0.268 [+0.087, +0.434] | +0.585 [+0.185, +0.942] | 0.493 | 0.267 |
| CATS without `silence` | 0.551 | +0.199 [+0.073, +0.334] | +0.437 [+0.159, +0.730] | 0.489 | 0.200 |
| CATS without `coherence` | 0.627 | +0.124 [+0.002, +0.254] | +0.239 [+0.001, +0.504] | 0.786 | 0.533 |
| CATS without `volatility` | 0.751 | −0.001 [−0.025, +0.026] | +0.008 [−0.038, +0.064] | 0.805 | 0.533 |
| CATS without `gaming` | 0.751 | −0.001 [−0.008, +0.004] | −0.003 [−0.018, +0.006] | 0.816 | 0.533 |
| Static WP 4.1 weights | 0.734 | +0.017 [−0.056, +0.086] | +0.043 [−0.107, +0.185] | 0.805 | 0.467 |
| `median_gap` (timestamps) | 0.675 | +0.076 [−0.051, +0.205] | +0.161 [−0.092, +0.425] | 0.782 | 0.600 |
| `newest_age` (timestamps) | 0.754 | −0.003 [−0.159, +0.152] | +0.004 [−0.294, +0.300] | 0.884 | 0.600 |
| `silence_then_cadence` (timestamps) | 0.677 | +0.074 [−0.036, +0.191] | +0.151 [−0.065, +0.388] | 0.805 | 0.533 |

CATS's own queue recall is 0.533 (8 of 15) and its AUC 0.814. The two rules
at 0.600 find one more source (9 of 15); that is a one-source difference.

AUC difference, CATS minus reference, for the comparisons that matter here:

| Reference | Δ AUC unreliable [95%] |
|---|---:|
| `silence` only | +0.066 [−0.019, +0.169] |
| Static WP 4.1 weights | +0.009 [−0.090, +0.105] |
| `median_gap` | +0.032 [−0.118, +0.194] |
| `newest_age` | −0.070 [−0.204, +0.044] |
| `silence_then_cadence` | +0.009 [−0.110, +0.141] |

Every interval contains zero. The script prints the same interval for every
row.

**Where the gain over silence comes from**

| Label-discordant pairs | Pairs | CATS | `silence` only |
|---|---:|---:|---:|
| Silence tied | 612 | 0.658 | 0.500 |
| Silence differs | 406 | 0.889 | 0.867 |

`pairwise_concordance` gives a tie 0.5. Silence is 0 for 42 of 53 sources, so
silence-only is scored as a coin flip on 612 of 1,018 pairs. Most of the
+0.104 is CATS ordering those pairs above chance; on the pairs silence can
order, the two are close.

**Where silence is 0** (42 sources, 7 unreliable)

- CATS concordance 0.658, 95% interval [0.526, 0.776]; AUC for the unreliable
  class 0.637.
- Unreliable sources in a low band for CATS: **0 of 7** (scores 63.8, 64.5,
  65.2, 65.3, 65.9, 65.9, 69.9).
- 34 of the 42 zeros are forced: the source's window is no longer than the
  96 h threshold, so silence could not have been anything but 0
  (`silence_observable`). Only 8 sources had an observable window and no long
  gap.

So CATS orders these sources a little better than chance, but the ordering
happens inside the reliable bands. For triage it changes nothing.

**Live feeds only** (newest item at most 14 days old: 43 sources, 6
unreliable; the 10 stale feeds hold 9 of the 15 unreliable sources)

- Concordance: CATS 0.623, `median_gap` 0.579; difference +0.044,
  [−0.127, +0.218].
- AUC for the unreliable class: CATS 0.613, `median_gap` 0.712.
- Unreliable live sources in a low band for CATS: 0 of 6.

Nine of the 15 unreliable sources sit on stale feeds. A stale-feed check alone
finds them, which is why `newest_age` does so well.

## What the holdout can support

Three facts limit every number above. The script reports the first; the
others are in the documents cited.

- **Same sources, half the same messages.** All 53 holdout sources are also in
  the three training snapshots. 881 of 1,753 holdout messages (50.3%) are
  identical to a training message (same source, timestamp and text), because
  feeds re-serve recent items. 12 sources are fully duplicated. The overlap is
  91.5% for label-10 sources, against 37.7% for label 85. "Future" means a
  later collection date; it tests drift on known sources, not sources never
  seen. Roadmap and retune documents that call these "sources never seen in
  calibration" are true of the snapshot, not of the sources.
- **Design decisions were read off it.** The 96 h silence threshold
  ([`silence_retune_2026-08.md`](silence_retune_2026-08.md)), the volatility
  threshold ([`volatility_retune_2026-08.md`](volatility_retune_2026-08.md)),
  the gaming redesign ([`gaming_redesign_2026-08.md`](gaming_redesign_2026-08.md))
  and the domain penalty all cite holdout metrics. It is not a clean
  confirmatory set. The January protocol already says that runs on it only
  exercise the tooling.
- **Labels partly encode feed liveness.** Most label-10 rows come from
  membership in a disinformation registry, and many of those sites stopped
  publishing years ago. A rule that detects dead feeds therefore predicts the
  label. That flatters `silence`, `newest_age` and CATS alike, and it is not
  evidence about sources that publish regularly.

Other limits: 53 sources and 15 positives give wide intervals; 45 of the 53
sources are not Italian by the pipeline's language detector
(`detect_language` on the snapshot), and `coherence` is weakest there; the
timestamp rules were run once and not tuned, so a tuned rule could do better.

## What it means

- **The claim the data supports:** on a reused holdout, CATS orders sources
  on the six-level scale better than its own silence signal, and it flags
  none of the unreliable sources that publish regularly.
- **The claim it does not support:** that CATS beats a rule a customer could
  write from item dates. On this data the two cannot be told apart.
- **For the January recalibration:** a concordance of 0.78 can be reached, or
  missed, without telling us anything about that question. The comparison has
  to be part of the protocol, on the holdout declared there. A proposal is in
  [`calibration.md`](calibration.md#proposed-addition-baselines-and-the-silence-only-question).
- **For the data work:** the deciding quantity is the number of unreliable
  sources that are still publishing, not the total number of sources. The
  last committed snapshot (2026-09-30) has 103 sources and 16 unreliable ones,
  of which 8 have an item in the last 14 days. That count is a proxy: the
  January holdout comes from later snapshots, which are unread. With about 8
  positives only a very large difference could be resolved, so unless the
  live low tail grows the January result on this question is likely to be
  "inconclusive", and that should be stated in advance.

## Not done here

- **Jul–Sep window.** Rebuilding the dataset on the committed snapshots after
  2026-07-06 needs the SBERT backend and was not run. It would remove the
  message overlap but not the shared sources, and the part of that pool up to
  21 August was already scored at the checkpoint of that date, so it would
  also be exploratory.
- **Snapshots after 2026-09-30.** Not fetched and not scored. They are the
  only material for the January holdout and must stay unread until the
  protocol is signed.
- **Label origin and language strata.** The comparison was not split by
  label origin (MBFC-rated or registry-derived) or by language. With 8
  Italian sources and 15 positives the strata would be too small to read.
- **Fitted baselines** (for example a regression on timestamp features) and
  external data such as domain age. Both were left out on purpose: the first
  would be fitted on the sources it is tested on, the second is a new signal
  in all but name.
