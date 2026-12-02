import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from cats.calibration.dataset import SIGNAL_NAMES, LabeledSample
from cats.calibration.evaluate import paired_bootstrap_comparison, paired_prediction_comparison, static_weights_for
from cats.calibration.objective import predict_scores
from research.baseline_comparison import (
    AlignmentError,
    align,
    auc_unreliable,
    compare,
    drop,
    main,
    median_gap_hours,
    newest_age_hours,
    only,
    overlap,
    pair_decomposition,
    rank_score,
    recall_at_budget,
    reference_from_filename,
    render,
    source_timestamps,
)

T0 = datetime(2026, 7, 1, tzinfo=timezone.utc)


def _iso(hours: float) -> str:
    return (T0 + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _source(sid, label, hours, source_type="news"):
    return {
        "source_id": sid,
        "source_type": source_type,
        "label": label,
        "messages": [{"timestamp": _iso(h), "text": f"{sid} item {i} about something"} for i, h in enumerate(hours)],
    }


# Four reliable sources posting every few hours, two unreliable ones with long gaps.
SNAPSHOT = [
    _source("a", 85.0, [0, 6, 12, 18, 24]),
    _source("b", 85.0, [0, 12, 24, 36, 48]),
    _source("c", 70.0, [0, 24, 48, 72, 96]),
    _source("d", 70.0, [0, 8, 16, 24, 32]),
    _source("e", 10.0, [0, 200, 400, 410]),
    _source("f", 30.0, [0, 100, 110, 120]),
]
# Silence = share of gaps over 96 h: e has 2 of 3, f has 1 of 3, the rest 0.
SILENCE = [0.0, 0.0, 0.0, 0.0, 66.6667, 33.3333]


def _samples():
    rows = zip(SNAPSHOT, SILENCE, [20, 25, 30, 22, 40, 35])
    return [
        LabeledSample(
            source_type=src["source_type"],
            signals={"coherence": 50.0, "volatility": float(vol), "silence": sil, "gaming": 30.0},
            label=src["label"],
        )
        for src, sil, vol in rows
    ]


def test_only_and_drop_tables():
    table = only("silence", ["news"])["news"]
    assert table == {name: (1.0 if name == "silence" else 0.0) for name in SIGNAL_NAMES}
    static = static_weights_for(["news"])
    dropped = drop(static, "silence")["news"]
    assert dropped["silence"] == 0.0
    assert abs(sum(dropped.values()) - 1.0) < 1e-9
    with pytest.raises(ValueError):
        drop(only("silence", ["news"]), "silence")


def test_timestamp_helpers():
    ts = source_timestamps(SNAPSHOT[4])
    assert median_gap_hours(ts) == 200.0
    assert median_gap_hours(ts[:1]) is None
    assert newest_age_hours(ts, ts[-1] + timedelta(hours=5)) == 5.0
    assert newest_age_hours(ts, ts[-1] - timedelta(hours=5)) == 0.0
    assert newest_age_hours([], T0) is None
    assert reference_from_filename(Path("labelled_sources_2026-07-06.jsonl")) == datetime(
        2026, 7, 7, tzinfo=timezone.utc
    )
    with pytest.raises(ValueError):
        reference_from_filename(Path("snapshot.jsonl"))


def test_rank_score_keeps_ties_and_orders_worse_keys_lower():
    scores = rank_score([(0.0, 5.0), (0.0, 5.0), (0.0, 9.0), (50.0, 1.0)])
    assert scores[0] == scores[1]
    assert scores[0] > scores[2] > scores[3]


def test_recall_at_budget_counts_boundary_ties_pro_rata():
    labels = [10.0, 10.0, 85.0, 85.0]
    assert recall_at_budget([1.0, 2.0, 3.0, 4.0], labels, 2) == 1.0
    assert recall_at_budget([4.0, 3.0, 2.0, 1.0], labels, 2) == 0.0
    # All four tie: a queue of 2 holds each row with probability 1/2.
    assert recall_at_budget([5.0, 5.0, 5.0, 5.0], labels, 2) == 0.5
    assert recall_at_budget([1.0, 2.0], [85.0, 70.0], 1) is None
    assert recall_at_budget([1.0, 2.0], [10.0, 70.0], 0) is None


def test_auc_unreliable_is_none_with_one_class():
    assert auc_unreliable([1.0, 2.0], [85.0, 70.0]) is None
    assert auc_unreliable([1.0, 2.0], [10.0, 70.0]) == 1.0


def test_pair_decomposition_splits_every_discordant_pair_once():
    samples = _samples()
    labels = [s.label for s in samples]
    silence = [s.signals["silence"] for s in samples]
    cells = pair_decomposition([100.0 - v for v in silence], silence, labels)
    discordant = sum(labels[i] != labels[j] for i in range(len(labels)) for j in range(i + 1, len(labels)))
    assert cells["silence_tied"]["pairs"] + cells["silence_differs"]["pairs"] == discordant
    # A silence-only score is a coin flip exactly where silence is tied.
    assert cells["silence_tied"]["concordance"] == 0.5
    assert cells["silence_differs"]["concordance"] == 1.0


def test_align_accepts_matching_rows_and_rejects_mismatches():
    samples = _samples()
    timestamps = align(samples, SNAPSHOT)
    assert [len(ts) for ts in timestamps] == [len(s["messages"]) for s in SNAPSHOT]
    with pytest.raises(AlignmentError):
        align(samples[:-1], SNAPSHOT)
    with pytest.raises(AlignmentError):
        align(samples, [dict(SNAPSHOT[0], label=10.0)] + SNAPSHOT[1:])
    with pytest.raises(AlignmentError):
        align(samples, list(reversed(SNAPSHOT)))


def test_overlap_counts_shared_sources_and_identical_messages():
    train = [SNAPSHOT[0], _source("e", 10.0, [0, 200])]
    report = overlap(SNAPSHOT, [train])
    assert report["holdout_sources"] == 6
    assert report["sources_also_in_train"] == 2
    assert report["messages_identical_to_train"] == 5 + 2
    assert report["sources_fully_duplicated"] == 1
    assert report["share_identical_by_label"]["10"] == 0.5


def test_paired_prediction_comparison_matches_the_weights_version():
    samples = _samples()
    primary = static_weights_for(["news"])
    reference = only("silence", ["news"])
    by_weights = paired_bootstrap_comparison(samples, primary, reference, replicates=40, level=0.9, seed=3)
    by_scores = paired_prediction_comparison(
        [s.label for s in samples],
        predict_scores(samples, primary),
        predict_scores(samples, reference),
        replicates=40,
        level=0.9,
        seed=3,
    )
    assert by_scores.metrics == by_weights.metrics
    with pytest.raises(ValueError):
        paired_prediction_comparison([1.0, 2.0], [1.0], [1.0, 2.0], replicates=5, level=0.9, seed=0)


def test_compare_reports_weight_and_timestamp_references():
    samples = _samples()
    weights = static_weights_for(["news"])
    without = compare(samples, weights, replicates=30, level=0.9, seed=1)
    assert {row["kind"] for row in without["differences"]} == {"weights"}
    assert "live_stratum" not in without
    assert "zeros_forced_by_short_window" not in without["zero_silence_stratum"]

    reference = datetime(2026, 7, 19, tzinfo=timezone.utc)
    full = compare(
        samples, weights, replicates=30, level=0.9, seed=1, timestamps=align(samples, SNAPSHOT), reference=reference
    )
    names = [row["reference"] for row in full["differences"]]
    assert "silence only" in names and "CATS without silence" in names
    assert sum(row["kind"] == "timestamps" for row in full["differences"]) == 3
    by_name = {row["reference"]: row for row in full["differences"]}
    assert "recall_unreliable" not in by_name["median_gap (timestamps only)"]
    assert "recall_unreliable" in by_name["silence only"]
    assert full["review_budget"] == 2
    zero = full["zero_silence_stratum"]
    assert zero["rows"] == 4 and zero["unreliable_rows"] == 0
    # a (24 h) and d (32 h) span less than the 96 h threshold; b (48 h) too; c spans exactly 96 h.
    assert zero["zeros_forced_by_short_window"] == 4
    assert full["live_stratum"]["rows"] + full["live_stratum"]["stale_rows"] == len(samples)
    assert "EXPLORATORY" in render(full)
    with pytest.raises(ValueError):
        compare(samples, weights, replicates=30, level=0.9, seed=1, timestamps=align(samples, SNAPSHOT))


def test_main_emits_clean_json_and_writes_nothing(tmp_path, capsys):
    holdout = tmp_path / "holdout.jsonl"
    holdout.write_text(
        "".join(
            json.dumps({"source_type": s.source_type, "signals": s.signals, "label": s.label}) + "\n"
            for s in _samples()
        ),
        encoding="utf-8",
    )
    snapshot = tmp_path / "labelled_sources_2026-07-18.jsonl"
    snapshot.write_text("".join(json.dumps(src) + "\n" for src in SNAPSHOT), encoding="utf-8")
    weights = tmp_path / "weights.json"
    weights.write_text(json.dumps({"weights": static_weights_for(["news", "default"])}), encoding="utf-8")
    before = sorted(p.name for p in tmp_path.iterdir())
    code = main(
        [
            "--holdout",
            str(holdout),
            "--weights",
            str(weights),
            "--holdout-snapshot",
            str(snapshot),
            "--train-snapshots",
            str(snapshot),
            "--bootstrap-replicates",
            "20",
            "--bootstrap-level",
            "0.9",
            "--json",
        ]
    )
    assert code == 0
    report = json.loads(capsys.readouterr().out)
    assert report["n"] == 6
    assert report["overlap"]["share_identical"] == 1.0
    assert report["reference_instant"].startswith("2026-07-19")
    assert sorted(p.name for p in tmp_path.iterdir()) == before


def test_main_requires_bootstrap_settings(tmp_path):
    with pytest.raises(SystemExit):
        main(["--holdout", str(tmp_path / "x.jsonl"), "--weights", str(tmp_path / "w.json")])
