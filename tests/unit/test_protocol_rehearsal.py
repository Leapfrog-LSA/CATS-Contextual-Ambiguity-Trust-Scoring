import json
import signal
import subprocess
from datetime import date

import pytest

from research import protocol_rehearsal as pr
from research.protocol_rehearsal import (
    Check,
    Rehearsal,
    Step,
    context_snapshot,
    dataset_problems,
    day_start,
    filter_sources,
    inside,
    main,
    order_snapshots,
    parse_build_counts,
    render,
    run_step,
    sbert_failures,
    sensitive_files,
    source_ids,
    workdir_problem,
    write_jsonl,
)


def _stop_handlers():
    """Current handlers of the stop signals this platform has (no SIGHUP on Windows)."""
    numbers = [getattr(signal, name) for name in ("SIGTERM", "SIGHUP") if hasattr(signal, name)]
    return {number: signal.getsignal(number) for number in numbers}


def _row(sid, n_messages=5, coherence=0.5):
    return {
        "source_type": "news",
        "signals": {"coherence": 50.0, "volatility": 10.0, "silence": 0.0, "gaming": 20.0},
        "label": 85.0,
        "diagnostics": {"source_id": sid, "n_messages": n_messages, "signal_confidence": {"coherence": coherence}},
    }


def test_filter_sources_keeps_listed_ids_and_names_the_rest():
    records = [{"source_id": "a"}, {"source_id": "b"}, {"source_id": "c"}, {"label": 1}]
    kept, removed = filter_sources(records, {"a", "c"})
    assert [r["source_id"] for r in kept] == ["a", "c"]
    assert removed == ["None", "b"]


def test_source_ids_reads_a_labelled_sources_file(tmp_path):
    path = tmp_path / "sources.jsonl"
    write_jsonl([{"source_id": "a"}, {"source_id": 7}, {"x": 1}], path)
    assert source_ids(path) == {"a", "7"}


def test_parse_build_counts():
    log = "noise\nWrote 95 sample(s) to /w/holdout_dataset.jsonl (2 skipped).\nCoherence backend: sbert\n"
    assert parse_build_counts(log) == (95, 2)
    assert parse_build_counts("No valid records produced; nothing written.") is None


def test_sbert_failures_finds_the_fallback_events():
    assert sbert_failures("2026 [info] sbert_loaded model=x") == []
    assert sbert_failures("[warning] sbert_unavailable error=... fallback=ner") == ["sbert_unavailable"]
    both = "sbert_unavailable ... sbert_inference_failed"
    assert sbert_failures(both) == ["sbert_unavailable", "sbert_inference_failed"]


def test_dataset_problems_reports_each_rule():
    clean = dataset_problems([_row("a"), _row("b")])
    assert all(not offenders for offenders in clean.values())

    rows = [_row("a"), _row("a"), _row("b", n_messages=2), _row("c", coherence=0.0), {"label": 1.0}]
    problems = dataset_problems(rows)
    assert problems["duplicate_source"] == ["a"]
    assert problems["few_messages"] == ["b"]
    assert problems["coherence_unmeasured"] == ["c"]
    assert problems["no_diagnostics"] == ["row 4"]


def test_dataset_problems_uses_the_given_minimum():
    assert dataset_problems([_row("a", n_messages=3)])["few_messages"] == []
    assert dataset_problems([_row("a", n_messages=3)], min_messages=10)["few_messages"] == ["a"]


def test_sensitive_files_are_the_metric_and_weights_files(tmp_path):
    for name in ("05_build.log", "a.metrics.txt", "b.metrics.json", "rehearsal.weights.json", "holdout_dataset.jsonl"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    assert [p.name for p in sensitive_files(tmp_path)] == ["a.metrics.txt", "b.metrics.json", "rehearsal.weights.json"]


def test_inside():
    assert inside(pr.ROOT / "data" / "x", pr.ROOT)
    assert not inside(pr.ROOT.parent / "elsewhere", pr.ROOT)


def test_snapshots_are_ordered_by_the_date_in_the_name_not_by_directory(tmp_path):
    older = tmp_path / "b" / "labelled_sources_2026-07-01.jsonl"
    newer = tmp_path / "a" / "labelled_sources_2026-09-30.jsonl"
    later = tmp_path / "a" / "labelled_sources_2026-10-05.jsonl"
    assert order_snapshots([newer, later, older]) == [older, newer, later]
    # The context snapshot is the newest one inside the window, not the last file given.
    assert context_snapshot([newer, later, older], date(2026, 9, 30)) == newer
    with pytest.raises(ValueError):
        context_snapshot([later], date(2026, 9, 30))
    with pytest.raises(ValueError):
        order_snapshots([tmp_path / "snapshot.jsonl"])


def test_day_start():
    assert day_start(date(2026, 9, 1)) == "2026-09-01T00:00:00Z"


def test_workdir_problem_refuses_a_foreign_non_empty_directory(tmp_path):
    assert workdir_problem(tmp_path / "new") is None
    empty = tmp_path / "empty"
    empty.mkdir()
    assert workdir_problem(empty) is None
    foreign = tmp_path / "foreign"
    foreign.mkdir()
    (foreign / "candidate.weights.json").write_text("{}", encoding="utf-8")
    assert "not empty" in workdir_problem(foreign)
    (foreign / pr.MARKER).write_text("x", encoding="utf-8")
    assert workdir_problem(foreign) is None
    a_file = tmp_path / "file"
    a_file.write_text("x", encoding="utf-8")
    assert "not a directory" in workdir_problem(a_file)


def test_run_step_keeps_output_off_the_screen(tmp_path, capfd):
    run = Rehearsal(tmp_path)
    code = "import sys; print('METRIC 0.99'); print('note', file=sys.stderr)"
    step = run_step(run, "s1", [pr.sys.executable, "-c", code], stdout=tmp_path / "s1.metrics.txt")
    captured = capfd.readouterr()
    assert captured.out == "" and captured.err == ""
    assert step.returncode == 0 and run.steps == [step]
    assert (tmp_path / "s1.metrics.txt").read_text(encoding="utf-8").strip() == "METRIC 0.99"
    command_line, _, body = step.log.read_text(encoding="utf-8").partition("\n")
    assert command_line.startswith("$ ") and "note" in body and "METRIC" not in body

    merged = run_step(run, "s2", [pr.sys.executable, "-c", code])
    assert "METRIC 0.99" in merged.log.read_text(encoding="utf-8")
    assert capfd.readouterr().out == ""


def test_run_step_sets_the_sbert_backend_for_the_child(tmp_path):
    run = Rehearsal(tmp_path)
    code = "import os; print(os.environ['COHERENCE_BACKEND'], os.environ['DATABASE_URL'].split(':')[0])"
    step = run_step(run, "env", [pr.sys.executable, "-c", code])
    assert "sbert postgresql+asyncpg" in step.log.read_text(encoding="utf-8")


def test_render_shows_counts_timings_and_checks(tmp_path):
    run = Rehearsal(tmp_path)
    run.counts["holdout sources after split"] = 95
    run.steps.append(Step("06_build_holdout", 12.34, 0, tmp_path / "06.log"))
    run.steps.append(Step("07_fit", 1.0, 2, tmp_path / "07.log"))
    run.checks.append(Check("06_build_holdout: 0 skipped records", True, "0 skipped"))
    run.checks.append(Check("07_fit: exit status 0", False, "see 07.log"))
    text = render(run, [tmp_path / "x.metrics.txt"], kept_outputs=False)
    assert "holdout sources after split" in text and "95" in text
    assert "12.3 s  ok" in text and "exit 2" in text
    assert "[ok] 06_build_holdout: 0 skipped records" in text and "[FAIL] 07_fit: exit status 0" in text
    assert "1 of 2 checks passed." in text
    assert "Deleted 1 file(s)" in text
    assert "do not open them" in render(run, [], kept_outputs=True)


def test_main_refuses_a_workdir_inside_the_repository():
    with pytest.raises(SystemExit):
        main(["--workdir", str(pr.ROOT / "rehearsal_out")])
    assert not (pr.ROOT / "rehearsal_out").exists()


def test_child_output_is_utf8_whatever_the_local_code_page(tmp_path, monkeypatch):
    # A redirected child on Windows uses the local code page, which lacks the delta the fit step prints.
    monkeypatch.setenv("PYTHONIOENCODING", "cp1252")
    run = Rehearsal(tmp_path)
    step = run_step(run, "s", [pr.sys.executable, "-c", "print(chr(0x394))"])
    assert step.returncode == 0
    assert step.log.read_text(encoding="utf-8").splitlines()[-1] == "\u0394"


def test_main_runs_where_sighup_does_not_exist(tmp_path, monkeypatch, capsys):
    previous = _stop_handlers()
    monkeypatch.delattr(signal, "SIGHUP", raising=False)  # as on Windows
    monkeypatch.setattr(pr.subprocess, "run", lambda argv, **kwargs: subprocess.CompletedProcess(argv, 1))
    snapshot = tmp_path / "labelled_sources_2026-09-30.jsonl"
    write_jsonl([{"source_id": "a"}], snapshot)
    try:
        code = main(["--workdir", str(tmp_path / "work"), "--snapshots", str(snapshot), "--source-list", str(snapshot)])
        assert signal.getsignal(signal.SIGTERM) is not previous[signal.SIGTERM]
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)
    assert code == 1
    assert "SBERT model could not be loaded" in capsys.readouterr().err


def test_main_stops_and_cleans_up_when_sbert_does_not_load(tmp_path, monkeypatch, capsys):
    # The preflight child exits 1; nothing else may run, and no metric file may be left behind.
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(list(argv))
        return subprocess.CompletedProcess(argv, 1)

    monkeypatch.setattr(pr.subprocess, "run", fake_run)
    snapshot = tmp_path / "labelled_sources_2026-09-30.jsonl"
    write_jsonl([{"source_id": "a", "label": 85.0, "source_type": "news", "messages": []}], snapshot)
    workdir = tmp_path / "work"
    workdir.mkdir()
    # Left over from an earlier, interrupted rehearsal in this same work directory.
    (workdir / pr.MARKER).write_text("x", encoding="utf-8")
    (workdir / "old.metrics.txt").write_text("left over", encoding="utf-8")
    code = main(["--workdir", str(workdir), "--snapshots", str(snapshot), "--source-list", str(snapshot)])
    assert code == 1
    assert len(calls) == 1
    out = capsys.readouterr()
    assert "[FAIL] SBERT model loads" in out.out
    assert "SBERT model could not be loaded" in out.err
    assert not (workdir / "old.metrics.txt").exists()


def test_main_refuses_a_non_empty_directory_it_did_not_create(tmp_path):
    snapshot = tmp_path / "labelled_sources_2026-09-30.jsonl"
    write_jsonl([{"source_id": "a"}], snapshot)
    workdir = tmp_path / "mine"
    workdir.mkdir()
    precious = workdir / "candidate.weights.json"
    precious.write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit):
        main(["--workdir", str(workdir), "--snapshots", str(snapshot), "--source-list", str(snapshot)])
    assert precious.exists()


def test_a_stop_signal_still_deletes_metric_files(tmp_path, monkeypatch):
    def fake_run(argv, cwd=None, env=None, stdout=None, stderr=None):
        # The preflight "succeeds", leaves a metric and weights file behind, then the run is stopped.
        (tmp_path / "work" / "08_x.metrics.txt").write_text("0.99", encoding="utf-8")
        (tmp_path / "work" / "rehearsal.weights.json").write_text("{}", encoding="utf-8")
        signal.raise_signal(signal.SIGTERM)  # os.kill would end the whole process on Windows
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(pr.subprocess, "run", fake_run)
    previous = _stop_handlers()
    snapshot = tmp_path / "labelled_sources_2026-09-30.jsonl"
    write_jsonl([{"source_id": "a"}], snapshot)
    try:
        with pytest.raises(SystemExit) as stopped:
            main(["--workdir", str(tmp_path / "work"), "--snapshots", str(snapshot), "--source-list", str(snapshot)])
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)
    assert stopped.value.code == 128 + signal.SIGTERM
    assert sensitive_files(tmp_path / "work") == []


def test_main_runs_the_whole_sequence_in_order(tmp_path, monkeypatch, capsys):
    # Stand-in for the command-line tools: each fake child writes the files the next step reads.
    names = []

    def fake_run(argv, cwd=None, env=None, stdout=None, stderr=None):
        argv = [str(a) for a in argv]
        names.append(argv[2] if argv[1] == "-m" else argv[1])
        assert env["COHERENCE_BACKEND"] == "sbert"

        def arg(flag):
            return argv[argv.index(flag) + 1]

        if "cats.calibration.split" in argv:
            assert arg("--cutoff") == "2026-09-01T00:00:00Z" and arg("--min-messages") == "3"
        if "cats.calibration.merge_snapshots" in argv:
            write_jsonl([{"source_id": "a", "label": 85.0}, {"source_id": "zz", "label": 50.0}], pr.Path(arg("--out")))
        elif "cats.calibration.split" in argv:
            assert arg("--train-out") != arg("--holdout-out")
            records = pr.read_jsonl(pr.Path(arg("--input")))
            holdout_side = "holdout_merged_listed" in arg("--input")
            write_jsonl([] if holdout_side else records, pr.Path(arg("--train-out")))
            write_jsonl(records if holdout_side else [], pr.Path(arg("--holdout-out")))
        elif "cats.calibration.build_dataset" in argv:
            rows = [_row(r["source_id"]) for r in pr.read_jsonl(pr.Path(arg("--input")))]
            write_jsonl(rows, pr.Path(arg("--out")))
            stdout.write(f"sbert_loaded\nWrote {len(rows)} sample(s) to {arg('--out')} (0 skipped).\n")
        elif "cats.calibration" in argv:
            assert argv[argv.index("--seed") + 1] == "7"
            pr.Path(arg("--out")).write_text(json.dumps({"score": 0.987}), encoding="utf-8")
            stdout.write("  calibrated     : 0.987\n")
        elif "research/baseline_comparison.py" in argv:
            assert "--json" in argv and arg("--holdout-snapshot").endswith("holdout_sources.jsonl")
            assert arg("--reference") == "2026-10-01T00:00:00Z"
            stdout.write(json.dumps({"auc": 0.456}))
        elif "cats.calibration.evaluate" in argv:
            stdout.write("Concordance (AUC~) : 0.123\n")
        stdout.flush()
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(pr.subprocess, "run", fake_run)
    previous = _stop_handlers()
    snapshot = tmp_path / "labelled_sources_2026-09-30.jsonl"
    write_jsonl([{"source_id": "a", "label": 85.0}], snapshot)
    workdir = tmp_path / "work"
    try:
        code = main(["--workdir", str(workdir), "--snapshots", str(snapshot), "--source-list", str(snapshot)])
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)
    out = capsys.readouterr().out
    assert code == 0, out
    assert names == [
        "-c",
        "cats.calibration.merge_snapshots",
        "cats.calibration.merge_snapshots",
        "cats.calibration.split",
        "cats.calibration.split",
        "cats.calibration.build_dataset",
        "cats.calibration.build_dataset",
        "cats.calibration",
        "cats.calibration.evaluate",
        "cats.calibration.evaluate",
        "research/baseline_comparison.py",
        "research/baseline_comparison.py",
        "cats.calibration.build_dataset",
        "cats.calibration.evaluate",
        "cats.calibration.evaluate",
    ]
    # The listed source is scored; the unlisted one is removed from the holdout and named.
    assert (workdir / "holdout_removed_ids.txt").read_text(encoding="utf-8") == "zz\n"
    assert "holdout sources removed (not in the list)" in out
    # No metric reaches the screen, and no metric or weights file survives.
    assert "0.123" not in out and "Concordance" not in out
    assert sensitive_files(workdir) == []
    # Nor does a metric sit in any file that is kept (the logs): the routing itself is checked.
    for path in workdir.iterdir():
        text = path.read_text(encoding="utf-8")
        for secret in ("0.123", "0.987", "0.456", "Concordance"):
            assert secret not in text, (path.name, secret)
    assert "checks passed." in out and "FAIL" not in out
