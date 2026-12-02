"""Baseline comparison: does the full CATS score beat "silence only" and timestamp-only rules?

Why. The roadmap's first risk is that discrimination rests on ``silence``. A
reader who can compute "how often does this feed go quiet" from item dates
alone will ask what the rest of CATS adds. This script measures that, on the
committed datasets, with paired bootstrap intervals. It is **measurement only**:
it adds no signal, changes no score, band or weight, and nothing here is used
by the scoring path. The rules below are comparators, never inputs.

What it compares (every score is on the reliability axis: higher = more reliable).

* ``CATS`` — the shipped weighted mean (``predict_scores``, no domain penalty)
  with the weights table passed as ``--weights``.
* Weight-table references, through the same scoring path: each signal alone,
  the table with one signal left out (renormalised), the static WP 4.1 weights.
* Timestamp-only references, computed from the item dates of the holdout
  snapshot and nothing else — no text, no NLP, no labels, no fitting:
  ``median_gap`` (minus the median gap between consecutive items, in hours),
  ``newest_age`` (minus the age of the newest item at the reference instant)
  and ``silence_then_cadence`` (order by the shipped silence value, break ties
  by median gap, then by newest-item age).

It also reports what limits the reading of those numbers:

* recall of the unreliable class in a review queue of fixed length (as many
  sources as have silence above 0), which does not depend on a band cutoff;
* CATS against the cadence rule on live feeds only (newest item at most
  ``--stale-after-days`` old, 14 by default as in ``research/feed_health_audit.py``);
* the split of label-discordant pairs into "silence tied" and "silence
  differs" (``pairwise_concordance`` gives a tie 0.5, so a reference with many
  ties is partly scored as a coin flip);
* the stratum where silence is 0, and how many of those zeros are forced by a
  window no longer than the silence threshold (``silence_observable``);
* how much of the holdout snapshot was already in the training snapshots
  (shared sources, identical messages).

Limits.

* The holdout is the committed 53-row file. Its sources are all in train, and
  its metrics were read while several thresholds were chosen, so every number
  printed here is **exploratory**, not a confirmation. See
  ``docs/baseline_comparison_2026-12.md``.
* The holdout rows carry no ``source_id``; they are matched to the snapshot by
  row order and checked on label, source type and the recomputed silence value.
  A mismatch stops the script. The check is necessary, not sufficient: two
  rows with the same label, type and silence value could be swapped unseen, so
  the snapshot must be the file the holdout was built from, in its order.
* The reference instant for ``newest_age`` defaults to the end of the day in
  the snapshot's file name (the snapshot records no fetch time).
* Labels are distant supervision (MBFC ratings and a disinformation registry);
  the figures are ordinal rank agreement with those labels, not probabilities.

Usage (replicates and level have no default, as in ``cats.calibration.evaluate``)::

    python research/baseline_comparison.py \\
        --holdout data/holdout_future.jsonl \\
        --weights data/calibrated_weights.json \\
        --holdout-snapshot data/snapshots/labelled_sources_2026-07-06.jsonl \\
        --train-snapshots data/snapshots/labelled_sources_2026-07-02.jsonl \\
                          data/snapshots/labelled_sources_2026-07-03.jsonl \\
                          data/snapshots/labelled_sources_2026-07-05.jsonl \\
        --bootstrap-replicates 10000 --bootstrap-level 0.95
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

# Inert placeholders so cats.core.config imports outside the API deployment.
os.environ.setdefault("CATS_API_KEY", "spike-unused")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@localhost:1/x")
os.environ.setdefault("REDIS_URL", "redis://localhost:1/0")
os.environ.setdefault("AUDIT_ENCRYPTION_KEY", "dGVzdGtleXRlc3RrZXl0ZXN0a2V5dGVzdGtleTAwMzI=")

from cats.calibration.dataset import SIGNAL_NAMES, LabeledSample, load_dataset  # noqa: E402
from cats.calibration.evaluate import (  # noqa: E402
    MetricDifference,
    WeightsByGroup,
    bootstrap_metrics,
    is_unreliable,
    load_weights_file,
    paired_prediction_comparison,
    static_weights_for,
)
from cats.calibration.objective import make_groups, pairwise_concordance, predict_scores  # noqa: E402
from cats.pipeline.normalizer import normalize_messages  # noqa: E402
from cats.signals.silence import compute_silence, silence_observable  # noqa: E402

SILENCE_TOLERANCE = 1e-3  # holdout rows store signal values rounded to 4 decimals


class AlignmentError(ValueError):
    """The holdout rows and the snapshot records do not describe the same sources."""


# --------------------------------------------------------------------------- weight tables


def only(signal: str, groups: Sequence[str]) -> WeightsByGroup:
    """Weights table that scores one signal alone."""
    return {g: {name: (1.0 if name == signal else 0.0) for name in SIGNAL_NAMES} for g in groups}


def drop(weights: WeightsByGroup, signal: str) -> WeightsByGroup:
    """``weights`` with one signal removed and the rest renormalised to sum to 1."""
    out: WeightsByGroup = {}
    for group, table in weights.items():
        kept = {name: (0.0 if name == signal else value) for name, value in table.items()}
        total = sum(kept.values())
        if total <= 0:
            raise ValueError(f"group {group!r} has no weight left after dropping {signal!r}")
        out[group] = {name: value / total for name, value in kept.items()}
    return out


# --------------------------------------------------------------------------- timestamps


def read_jsonl(path: Path) -> List[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def source_timestamps(source: dict) -> List[datetime]:
    """Sorted item datetimes of one snapshot record, after the pipeline's own normalisation."""
    return _sorted_datetimes(normalize_messages(source.get("messages", [])))


def _sorted_datetimes(msgs: Sequence) -> List[datetime]:
    return sorted(datetime.fromisoformat(m.timestamp.replace("Z", "+00:00")) for m in msgs)


def gaps_hours(ts: Sequence[datetime]) -> List[float]:
    return [(ts[i] - ts[i - 1]).total_seconds() / 3600.0 for i in range(1, len(ts))]


def median_gap_hours(ts: Sequence[datetime]) -> Optional[float]:
    """Median gap between consecutive items, in hours; None with fewer than two items."""
    gaps = gaps_hours(ts)
    return statistics.median(gaps) if gaps else None


def newest_age_hours(ts: Sequence[datetime], reference: datetime) -> Optional[float]:
    """Hours from the newest item to ``reference``, floored at 0; None with no item."""
    if not ts:
        return None
    return max((reference - ts[-1]).total_seconds() / 3600.0, 0.0)


def span_hours(ts: Sequence[datetime]) -> Optional[float]:
    if len(ts) < 2:
        return None
    return (ts[-1] - ts[0]).total_seconds() / 3600.0


def reference_from_filename(path: Path) -> datetime:
    """End of the UTC day named in a ``..._YYYY-MM-DD.jsonl`` snapshot file name."""
    match = re.search(r"(\d{4})-(\d{2})-(\d{2})", path.name)
    if not match:
        raise ValueError(f"no YYYY-MM-DD date in {path.name!r}; pass --reference")
    year, month, day = (int(x) for x in match.groups())
    return datetime(year, month, day, tzinfo=timezone.utc) + timedelta(days=1)


def parse_reference(text: str) -> datetime:
    """An ISO date or instant; a value without an offset is read as UTC."""
    value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _negated(values: Sequence[Optional[float]]) -> List[float]:
    """Higher-is-worse quantities onto the reliability axis; a missing value ranks worst."""
    known = [v for v in values if v is not None]
    worst = (max(known) if known else 0.0) + 1.0
    return [-(v if v is not None else worst) for v in values]


def rank_score(keys: Sequence[tuple]) -> List[float]:
    """Reliability-axis score from lexicographic keys where a larger key is worse.

    Rows with equal keys get the same score, so ties stay ties.
    """
    order = {key: i for i, key in enumerate(sorted(set(keys)))}
    return [-float(order[key]) for key in keys]


# --------------------------------------------------------------------------- alignment


def align(samples: Sequence[LabeledSample], snapshot: Sequence[dict]) -> List[List[datetime]]:
    """Check row-order alignment of the holdout with its snapshot; return timestamps per row.

    Raises :class:`AlignmentError` on a different length, label, source type or
    recomputed silence value. Rows that agree on all three cannot be told
    apart, so this catches a wrong file or a shifted order, not every swap.
    """
    if len(samples) != len(snapshot):
        raise AlignmentError(f"holdout has {len(samples)} rows, snapshot has {len(snapshot)} records")
    out: List[List[datetime]] = []
    for i, (sample, source) in enumerate(zip(samples, snapshot)):
        if float(source.get("label", float("nan"))) != float(sample.label):
            raise AlignmentError(f"row {i}: label {sample.label} != snapshot label {source.get('label')}")
        if source.get("source_type") != sample.source_type:
            raise AlignmentError(f"row {i}: source_type differs")
        msgs = normalize_messages(source.get("messages", []))
        recomputed = compute_silence(msgs, sample.source_type).value
        if abs(recomputed - sample.signals["silence"]) > SILENCE_TOLERANCE:
            raise AlignmentError(
                f"row {i}: silence {sample.signals['silence']} != {recomputed:.4f} recomputed from the snapshot"
            )
        out.append(_sorted_datetimes(msgs))
    return out


# --------------------------------------------------------------------------- measurements


def binary_labels(labels: Sequence[float]) -> List[float]:
    """0 for the unreliable low tail, 1 otherwise — the split ``evaluate`` uses for class metrics."""
    return [0.0 if is_unreliable(lbl) else 1.0 for lbl in labels]


def auc_unreliable(preds: Sequence[float], labels: Sequence[float]) -> Optional[float]:
    """Chance that a reliable source outranks an unreliable one (ties 0.5); None if one class is empty."""
    binary = binary_labels(labels)
    if len(set(binary)) < 2:
        return None
    return pairwise_concordance(preds, binary)


def pair_decomposition(preds: Sequence[float], silence: Sequence[float], labels: Sequence[float]) -> Dict[str, dict]:
    """Concordance of ``preds`` over label-discordant pairs, split by whether silence is tied."""
    cells = {"silence_tied": [0.0, 0], "silence_differs": [0.0, 0]}
    n = len(labels)
    for i in range(n):
        for j in range(i + 1, n):
            if labels[i] == labels[j]:
                continue
            hi, lo = (i, j) if labels[i] > labels[j] else (j, i)
            cell = cells["silence_tied" if silence[i] == silence[j] else "silence_differs"]
            cell[1] += 1
            if preds[hi] > preds[lo]:
                cell[0] += 1.0
            elif preds[hi] == preds[lo]:
                cell[0] += 0.5
    return {
        name: {"pairs": int(count), "concordance": round(num / count, 4) if count else None}
        for name, (num, count) in cells.items()
    }


def zero_silence_stratum(
    samples: Sequence[LabeledSample],
    preds: Sequence[float],
    spans: Optional[Sequence[Optional[float]]],
    *,
    replicates: int,
    level: float,
    seed: int,
) -> dict:
    """What CATS does where silence is 0, i.e. where a silence-only rule sees nothing."""
    idx = [i for i, s in enumerate(samples) if s.signals["silence"] == 0.0]
    labels = [samples[i].label for i in idx]
    sub_preds = [preds[i] for i in idx]
    unreliable = [i for i in idx if is_unreliable(samples[i].label)]
    flagged = [i for i in unreliable if is_unreliable(preds[i])]
    out: dict = {
        "rows": len(idx),
        "unreliable_rows": len(unreliable),
        "unreliable_flagged_by_cats": len(flagged),
        "auc_unreliable": _round(auc_unreliable(sub_preds, labels)),
        "cats_scores_of_unreliable": sorted(round(preds[i], 1) for i in unreliable),
    }
    if len(idx) >= 2 and len(set(labels)) >= 2:
        conc = paired_prediction_comparison(
            labels, sub_preds, [0.0] * len(idx), replicates=replicates, level=level, seed=seed
        ).metrics[0]
        # Against a constant the reference concordance is 0.5 in every replicate.
        out["concordance"] = conc.primary
        out["concordance_interval"] = [_shift(conc.lower, 0.5), _shift(conc.upper, 0.5)]
    if spans is not None:
        forced = [i for i in idx if not silence_observable(spans[i], samples[i].source_type)]
        out["zeros_forced_by_short_window"] = len(forced)
        out["zeros_with_observable_window"] = len(idx) - len(forced)
    return out


def recall_at_budget(preds: Sequence[float], labels: Sequence[float], k: int) -> Optional[float]:
    """Share of unreliable rows among the ``k`` lowest scores; boundary ties count pro rata.

    A review queue of fixed length, so the result does not depend on where a
    band cutoff falls. None when no row is unreliable or ``k`` is not positive.
    """
    positives = sum(is_unreliable(lbl) for lbl in labels)
    if positives == 0 or k <= 0:
        return None
    k = min(k, len(preds))
    cutoff = sorted(preds)[k - 1]
    below = [i for i, p in enumerate(preds) if p < cutoff]
    tied = [i for i, p in enumerate(preds) if p == cutoff]
    share = (k - len(below)) / len(tied)
    hits = sum(is_unreliable(labels[i]) for i in below) + share * sum(is_unreliable(labels[i]) for i in tied)
    return hits / positives


def live_stratum(
    samples: Sequence[LabeledSample],
    cats: Sequence[float],
    ages: Sequence[Optional[float]],
    cadence: Sequence[float],
    *,
    stale_after_days: float,
    replicates: int,
    level: float,
    seed: int,
) -> dict:
    """CATS against the cadence rule on feeds whose newest item is recent.

    "Live" uses only what a reader of the feed can see: the newest item is at
    most ``stale_after_days`` old at the reference instant.
    """
    limit = stale_after_days * 24.0
    idx = [i for i, age in enumerate(ages) if age is not None and age <= limit]
    labels = [samples[i].label for i in idx]
    unreliable = sum(is_unreliable(lbl) for lbl in labels)
    out: dict = {
        "stale_after_days": stale_after_days,
        "rows": len(idx),
        "unreliable_rows": unreliable,
        "stale_rows": len(samples) - len(idx),
        "stale_unreliable_rows": sum(is_unreliable(s.label) for s in samples) - unreliable,
    }
    if len(idx) >= 2 and len(set(labels)) >= 2:
        sub_cats = [cats[i] for i in idx]
        sub_cadence = [cadence[i] for i in idx]
        diff = paired_prediction_comparison(
            labels, sub_cats, sub_cadence, replicates=replicates, level=level, seed=seed
        ).metrics[0]
        out["cats_concordance"] = diff.primary
        out["median_gap_concordance"] = diff.reference
        out["difference"] = diff.point_difference
        out["difference_interval"] = [diff.lower, diff.upper]
        out["cats_auc_unreliable"] = _round(auc_unreliable(sub_cats, labels))
        out["median_gap_auc_unreliable"] = _round(auc_unreliable(sub_cadence, labels))
        out["unreliable_flagged_by_cats"] = sum(is_unreliable(samples[i].label) and is_unreliable(cats[i]) for i in idx)
    return out


def overlap(holdout_snapshot: Sequence[dict], train_snapshots: Sequence[Sequence[dict]]) -> dict:
    """Share of holdout sources and messages already present in the training snapshots."""
    train_sources = set()
    train_messages = set()
    for snap in train_snapshots:
        for source in snap:
            sid = source.get("source_id")
            train_sources.add(sid)
            for m in source.get("messages", []):
                train_messages.add((sid, m.get("timestamp"), m.get("text")))
    shared_sources = 0
    total = dup = 0
    by_label: Dict[str, List[int]] = {}
    fully_duplicated = 0
    for source in holdout_snapshot:
        sid = source.get("source_id")
        shared_sources += sid in train_sources
        msgs = source.get("messages", [])
        d = sum((sid, m.get("timestamp"), m.get("text")) in train_messages for m in msgs)
        total += len(msgs)
        dup += d
        cell = by_label.setdefault(f"{float(source.get('label')):g}", [0, 0])
        cell[0] += d
        cell[1] += len(msgs)
        fully_duplicated += bool(msgs) and d == len(msgs)
    return {
        "holdout_sources": len(holdout_snapshot),
        "sources_also_in_train": int(shared_sources),
        "holdout_messages": total,
        "messages_identical_to_train": dup,
        "share_identical": round(dup / total, 4) if total else None,
        "sources_fully_duplicated": int(fully_duplicated),
        "share_identical_by_label": {
            label: round(d / t, 4) if t else None
            for label, (d, t) in sorted(by_label.items(), key=lambda kv: float(kv[0]))
        },
    }


def _round(x: Optional[float]) -> Optional[float]:
    return None if x is None else round(x, 4)


def _shift(x: Optional[float], by: float) -> Optional[float]:
    return None if x is None else round(x + by, 4)


def _diff_row(
    name: str,
    kind: str,
    metrics: Sequence[MetricDifference],
    auc_ref: Optional[float],
    budget_recall: Optional[float],
    auc_diff: Optional[MetricDifference] = None,
) -> dict:
    by = {m.metric: m for m in metrics}
    row: dict = {
        "reference": name,
        "kind": kind,
        "auc_unreliable": _round(auc_ref),
        "recall_at_budget": _round(budget_recall),
    }
    if auc_diff is not None:
        row["auc_unreliable_difference"] = {
            "difference": auc_diff.point_difference,
            "interval": [auc_diff.lower, auc_diff.upper],
            "excluded": auc_diff.excluded,
        }
    # The band recall reads a 0-100 score against the band cutoffs; a timestamp
    # rule is not on that scale, so only its rank metrics are reported.
    names = ("concordance", "spearman") if kind == "timestamps" else ("concordance", "spearman", "recall_unreliable")
    for metric in names:
        m = by[metric]
        row[metric] = {
            "reference": m.reference,
            "difference": m.point_difference,
            "interval": [m.lower, m.upper],
            "excluded": m.excluded,
        }
    return row


def compare(
    samples: Sequence[LabeledSample],
    weights: WeightsByGroup,
    *,
    replicates: int,
    level: float,
    seed: int,
    timestamps: Optional[Sequence[Sequence[datetime]]] = None,
    reference: Optional[datetime] = None,
    stale_after_days: float = 14.0,
) -> dict:
    """Full CATS against every reference, as paired differences ``CATS − reference``.

    ``recall_at_budget`` uses a review queue as long as the number of rows
    with silence above 0, i.e. as many sources as a silence-only rule flags.
    """
    groups = make_groups(samples)
    labels = [s.label for s in samples]
    cats = predict_scores(samples, weights)
    silence = [s.signals["silence"] for s in samples]

    references: List[Tuple[str, str, List[float]]] = []
    for signal in SIGNAL_NAMES:
        references.append((f"{signal} only", "weights", predict_scores(samples, only(signal, groups))))
    for signal in SIGNAL_NAMES:
        references.append((f"CATS without {signal}", "weights", predict_scores(samples, drop(weights, signal))))
    references.append(("static WP 4.1 weights", "weights", predict_scores(samples, static_weights_for(groups))))

    budget = sum(v > 0.0 for v in silence)
    spans: Optional[List[Optional[float]]] = None
    live: Optional[dict] = None
    if timestamps is not None:
        if reference is None:
            raise ValueError("a reference instant is required with timestamps")
        medians = [median_gap_hours(ts) for ts in timestamps]
        ages = [newest_age_hours(ts, reference) for ts in timestamps]
        spans = [span_hours(ts) for ts in timestamps]
        neg_median = _negated(medians)
        neg_age = _negated(ages)
        references.append(("median_gap (timestamps only)", "timestamps", neg_median))
        references.append(("newest_age (timestamps only)", "timestamps", neg_age))
        keys = [(silence[i], -neg_median[i], -neg_age[i]) for i in range(len(samples))]
        references.append(("silence_then_cadence (timestamps only)", "timestamps", rank_score(keys)))
        live = live_stratum(
            samples,
            cats,
            ages,
            neg_median,
            stale_after_days=stale_after_days,
            replicates=replicates,
            level=level,
            seed=seed,
        )

    rows = []
    binary = binary_labels(labels)
    two_classes = len(set(binary)) == 2
    for name, kind, preds in references:
        pc = paired_prediction_comparison(labels, cats, preds, replicates=replicates, level=level, seed=seed)
        # Concordance against the two-class labels is the AUC of unreliable against the rest.
        auc_diff = (
            paired_prediction_comparison(binary, cats, preds, replicates=replicates, level=level, seed=seed).metrics[0]
            if two_classes
            else None
        )
        rows.append(
            _diff_row(
                name,
                kind,
                pc.metrics,
                auc_unreliable(preds, labels),
                recall_at_budget(preds, labels, budget),
                auc_diff,
            )
        )

    report: dict = {
        "n": len(samples),
        "unreliable": sum(is_unreliable(lbl) for lbl in labels),
        "bootstrap": {"replicates": replicates, "level": level, "seed": seed, "resampling_unit": "dataset row"},
        "cats": {
            "metrics": [
                {"metric": m.metric, "point": m.point, "interval": [m.lower, m.upper]}
                for m in bootstrap_metrics(samples, weights, replicates=replicates, level=level, seed=seed)
            ],
            "auc_unreliable": _round(auc_unreliable(cats, labels)),
            "recall_at_budget": _round(recall_at_budget(cats, labels, budget)),
        },
        "review_budget": budget,
        "differences": rows,
        "silence_ties": {
            "rows_with_silence_zero": sum(v == 0.0 for v in silence),
            "cats": pair_decomposition(cats, silence, labels),
            "silence_only": pair_decomposition(predict_scores(samples, only("silence", groups)), silence, labels),
        },
        "zero_silence_stratum": zero_silence_stratum(
            samples, cats, spans, replicates=replicates, level=level, seed=seed
        ),
    }
    if live is not None:
        report["live_stratum"] = live
    return report


# --------------------------------------------------------------------------- rendering


def _f(x: Optional[float], signed: bool = False) -> str:
    if x is None:
        return "n/a"
    return f"{x:+.3f}" if signed else f"{x:.3f}"


def render(report: dict) -> str:
    boot = report["bootstrap"]
    lines = [
        f"Baseline comparison — n={report['n']} ({report['unreliable']} unreliable). EXPLORATORY, not a confirmation.",
        f"Paired percentile bootstrap over rows: {boot['replicates']} replicates, level {boot['level']}, "
        f"seed {boot['seed']}.",
        "",
        "Full CATS:",
    ]
    for m in report["cats"]["metrics"]:
        lines.append(f"  {m['metric']:<18} {_f(m['point'])}  [{_f(m['interval'][0])}, {_f(m['interval'][1])}]")
    lines.append(f"  {'auc_unreliable':<18} {_f(report['cats']['auc_unreliable'])}")
    lines.append(
        f"  {'recall_at_budget':<18} {_f(report['cats']['recall_at_budget'])}  "
        f"(review queue of {report['review_budget']} sources = rows with silence above 0)"
    )
    lines += ["", "CATS minus reference (difference [interval]); reference value in brackets:"]
    for row in report["differences"]:
        c, s = row["concordance"], row["spearman"]
        lines.append(
            f"  {row['reference']:<40} conc ({_f(c['reference'])}) {_f(c['difference'], True)} "
            f"[{_f(c['interval'][0], True)}, {_f(c['interval'][1], True)}]   "
            f"spearman ({_f(s['reference'], True)}) {_f(s['difference'], True)} "
            f"[{_f(s['interval'][0], True)}, {_f(s['interval'][1], True)}]   "
            f"auc_unrel ({_f(row['auc_unreliable'])})"
            + (
                f" {_f(row['auc_unreliable_difference']['difference'], True)} "
                f"[{_f(row['auc_unreliable_difference']['interval'][0], True)}, "
                f"{_f(row['auc_unreliable_difference']['interval'][1], True)}]"
                if "auc_unreliable_difference" in row
                else ""
            )
            + f"   budget_recall ({_f(row['recall_at_budget'])})"
        )
    ties = report["silence_ties"]
    lines += ["", f"Label-discordant pairs by silence ({ties['rows_with_silence_zero']} rows have silence 0):"]
    for cell in ("silence_tied", "silence_differs"):
        lines.append(
            f"  {cell:<16} pairs {ties['cats'][cell]['pairs']:>5}   CATS {_f(ties['cats'][cell]['concordance'])}   "
            f"silence only {_f(ties['silence_only'][cell]['concordance'])}"
        )
    z = report["zero_silence_stratum"]
    lines += [
        "",
        f"Where silence is 0: {z['rows']} rows, {z['unreliable_rows']} unreliable, "
        f"{z['unreliable_flagged_by_cats']} of them in a low band for CATS.",
        f"  CATS scores of those unreliable rows: {z['cats_scores_of_unreliable']}",
    ]
    if "concordance" in z:
        lo, hi = z["concordance_interval"]
        lines.append(
            f"  CATS concordance {_f(z['concordance'])} [{_f(lo)}, {_f(hi)}]   "
            f"auc_unreliable {_f(z['auc_unreliable'])}"
        )
    if "zeros_forced_by_short_window" in z:
        lines.append(
            f"  zeros forced by a window no longer than the silence threshold: "
            f"{z['zeros_forced_by_short_window']}; with an observable window: {z['zeros_with_observable_window']}"
        )
    if "live_stratum" in report:
        v = report["live_stratum"]
        lines += [
            "",
            f"Live feeds (newest item at most {v['stale_after_days']:g} days old): {v['rows']} rows, "
            f"{v['unreliable_rows']} unreliable; stale: {v['stale_rows']} rows, "
            f"{v['stale_unreliable_rows']} unreliable.",
        ]
        if "difference" in v:
            lo, hi = v["difference_interval"]
            lines.append(
                f"  concordance CATS {_f(v['cats_concordance'])} vs median_gap {_f(v['median_gap_concordance'])}: "
                f"{_f(v['difference'], True)} [{_f(lo, True)}, {_f(hi, True)}]   "
                f"auc_unrel CATS {_f(v['cats_auc_unreliable'])} vs median_gap {_f(v['median_gap_auc_unreliable'])}   "
                f"unreliable in a low band for CATS: {v['unreliable_flagged_by_cats']}"
            )
    if "overlap" in report:
        o = report["overlap"]
        lines += [
            "",
            f"Overlap with the training snapshots: {o['sources_also_in_train']} of {o['holdout_sources']} sources; "
            f"{o['messages_identical_to_train']} of {o['holdout_messages']} messages identical "
            f"({_f(o['share_identical'])}); {o['sources_fully_duplicated']} sources fully duplicated.",
            f"  share identical by label: {o['share_identical_by_label']}",
        ]
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--holdout", required=True, type=Path, help="labelled dataset (.jsonl)")
    parser.add_argument("--weights", required=True, type=Path, help="weights table scored as full CATS")
    parser.add_argument("--holdout-snapshot", type=Path, default=None, help="snapshot the holdout was built from")
    parser.add_argument("--train-snapshots", type=Path, nargs="*", default=[], help="snapshots used for training")
    parser.add_argument(
        "--reference",
        default=None,
        help="ISO date or instant for newest_age, UTC if no offset (default: end of snapshot day)",
    )
    parser.add_argument("--stale-after-days", type=float, default=14.0, help="newest-item age that makes a feed stale")
    parser.add_argument("--bootstrap-replicates", required=True, type=int)
    parser.add_argument("--bootstrap-level", required=True, type=float)
    parser.add_argument("--bootstrap-seed", type=int, default=0)
    parser.add_argument("--json", action="store_true", help="emit the report as JSON")
    args = parser.parse_args(argv)

    for path in [args.holdout, args.weights, args.holdout_snapshot, *args.train_snapshots]:
        if path is not None and not path.exists():
            parser.error(f"file not found: {path}")
    if args.train_snapshots and args.holdout_snapshot is None:
        parser.error("--train-snapshots needs --holdout-snapshot")

    # Library log lines go to stderr, as in `cats score`, so stdout stays clean for --json.
    with contextlib.redirect_stdout(sys.stderr):
        samples = load_dataset(args.holdout)
        weights = load_weights_file(args.weights, make_groups(samples))
        timestamps = reference = snapshot = None
        if args.holdout_snapshot is not None:
            snapshot = read_jsonl(args.holdout_snapshot)
            timestamps = align(samples, snapshot)
            reference = (
                parse_reference(args.reference) if args.reference else reference_from_filename(args.holdout_snapshot)
            )
        report = compare(
            samples,
            weights,
            replicates=args.bootstrap_replicates,
            level=args.bootstrap_level,
            seed=args.bootstrap_seed,
            timestamps=timestamps,
            reference=reference,
            stale_after_days=args.stale_after_days,
        )
        if reference is not None:
            report["reference_instant"] = reference.isoformat()
        if snapshot is not None and args.train_snapshots:
            report["overlap"] = overlap(snapshot, [read_jsonl(p) for p in args.train_snapshots])
    print(json.dumps(report, indent=2) if args.json else render(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
