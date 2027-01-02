"""Rehearsal of the January 2027 validation protocol on committed snapshots.

Why. The protocol in ``docs/calibration.md`` (*Validation protocol for the
January 2027 recalibration*, *Order of operations*, step 1) asks for a
rehearsal of the whole command sequence with the SBERT backend before the
maintainer signs. This script runs that sequence with the real command-line
tools, so that what is rehearsed is what will be run.

What it does, in a work directory outside the repository:

1. merges the committed snapshots twice, with the training and the holdout
   date filters;
2. keeps only the sources in the declared list on the holdout side;
3. splits each merged file at the cutoff, with explicit output names;
4. builds both datasets with ``COHERENCE_BACKEND=sbert`` and checks them (the
   context build of step 8 is checked the same way);
5. fits a weights file on the training build;
6. evaluates the holdout with that file against production, and production on
   its own, with bootstrap intervals;
7. runs ``research/baseline_comparison.py`` for both tables with ``--json``;
8. builds and evaluates the context dataset from the newest single snapshot.

What it shows. **Row counts, timings and the outcome of each check, nothing
else.** Logs go to the work directory; metric output goes to separate files
there. The fitted weights and every file that holds a metric are deleted at
the end, also when the run fails or is stopped, unless ``--keep-outputs`` is
given. The protocol says of the rehearsal: "Any
weights file it produces is deleted and is not the candidate. Only row counts
and timings are read; the metric output is not opened and not committed."

The default window is the rehearsal's: train on messages up to 2026-08-31,
hold out 2026-09-01 to 2026-09-30, with the snapshot of the last training day
as the source list. With the default inputs nothing dated after 2026-09-30 is
read: the only inputs are the snapshot files given with ``--snapshots``.

Limits.

* It changes no score, band, weight or dataset in the repository, and the
  work directory must be outside it.
* It orders snapshot files by file name, which is by date for
  ``labelled_sources_YYYY-MM-DD.jsonl``; every file name must carry a date.
* The work directory must be new, empty, or one this script used before: at
  the end it deletes every metric and weights file it finds there.
* It is a rehearsal tool only. It cannot run the January protocol as it is: it
  reads one set of snapshot files for both sides, fits and scores in a single
  pass, deletes the weights, and keeps no run record (sha256, file lists,
  table of sources not scored). The January commands are run step by step, as
  the protocol's *Order of operations* says.

Usage (the SBERT extra must be installed: ``pip install -r requirements-sbert.txt``)::

    python research/protocol_rehearsal.py --workdir /path/outside/the/repo
"""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent

# Placeholders so cats.core.config imports outside the API deployment. They have
# the form the CI test job uses; no connection is ever opened.
PLACEHOLDER_ENV = {
    "CATS_API_KEY": "rehearsal-unused",
    "DATABASE_URL": "postgresql+asyncpg://x:x@localhost:1/x",
    "REDIS_URL": "redis://localhost:1/0",
    "AUDIT_ENCRYPTION_KEY": "dGVzdGtleXRlc3RrZXl0ZXN0a2V5dGVzdGtleTAwMzI=",
}

SBERT_FAILURE_EVENTS = ("sbert_unavailable", "sbert_inference_failed")
MIN_MESSAGES = 3

# Files that hold a metric or fitted weights; deleted unless --keep-outputs.
SENSITIVE_SUFFIXES = (".metrics.txt", ".metrics.json", ".weights.json")

# Written into a work directory this script uses, so that a later run may clean it.
MARKER = ".protocol_rehearsal"


@dataclass
class Step:
    name: str
    seconds: float
    returncode: int
    log: Path


@dataclass
class Check:
    name: str
    ok: bool
    detail: str


@dataclass
class Rehearsal:
    workdir: Path
    steps: List[Step] = field(default_factory=list)
    checks: List[Check] = field(default_factory=list)
    counts: Dict[str, int] = field(default_factory=dict)

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.checks.append(Check(name, ok, detail))
        return ok


# --------------------------------------------------------------------------- pure helpers


def read_jsonl(path: Path) -> List[dict]:
    text = path.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def write_jsonl(records: Sequence[dict], path: Path) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")


def source_ids(path: Path) -> Set[str]:
    """The ``source_id`` values of a labelled-sources file."""
    return {str(r["source_id"]) for r in read_jsonl(path) if r.get("source_id") is not None}


def filter_sources(records: Sequence[dict], allowed: Set[str]) -> Tuple[List[dict], List[str]]:
    """Keep the records whose ``source_id`` is in ``allowed``; return them and the removed ids."""
    kept: List[dict] = []
    removed: List[str] = []
    for record in records:
        sid = record.get("source_id")
        if sid is not None and str(sid) in allowed:
            kept.append(record)
        else:
            removed.append(str(sid))
    return kept, sorted(removed)


def parse_build_counts(log_text: str) -> Optional[Tuple[int, int]]:
    """``(written, skipped)`` from the line ``build_dataset`` prints, or None if it is absent."""
    match = re.search(r"Wrote (\d+) sample\(s\) to .* \((\d+) skipped\)", log_text)
    return (int(match.group(1)), int(match.group(2))) if match else None


def sbert_failures(log_text: str) -> List[str]:
    """Names of the SBERT fallback events present in a build log."""
    return [event for event in SBERT_FAILURE_EVENTS if event in log_text]


def snapshot_date(path: Path) -> date:
    """The day in a ``..._YYYY-MM-DD.jsonl`` snapshot file name."""
    match = re.search(r"(\d{4})-(\d{2})-(\d{2})", path.name)
    if not match:
        raise ValueError(f"no YYYY-MM-DD date in the file name {path.name!r}")
    return date(*(int(x) for x in match.groups()))


def order_snapshots(paths: Sequence[Path]) -> List[Path]:
    """Snapshot files oldest first, by the date in the file name (then by path)."""
    return sorted(paths, key=lambda p: (snapshot_date(p), str(p)))


def context_snapshot(paths: Sequence[Path], not_after: date) -> Path:
    """The newest snapshot file dated on or before ``not_after``."""
    eligible = [p for p in order_snapshots(paths) if snapshot_date(p) <= not_after]
    if not eligible:
        raise ValueError(f"no snapshot file is dated on or before {not_after.isoformat()}")
    return eligible[-1]


def day_start(day: date) -> str:
    """First instant of a UTC day, as the tools expect it."""
    return datetime(day.year, day.month, day.day, tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def workdir_problem(workdir: Path) -> Optional[str]:
    """Why ``workdir`` may not be used, or None. An existing directory must be empty or carry the marker."""
    if not workdir.exists():
        return None
    if not workdir.is_dir():
        return f"{workdir} is not a directory"
    if any(workdir.iterdir()) and not (workdir / MARKER).exists():
        return (
            f"{workdir} is not empty and was not created by this script; "
            "its metric and weights files would be deleted at the end"
        )
    return None


def dataset_problems(rows: Sequence[dict], min_messages: int = MIN_MESSAGES) -> Dict[str, List[str]]:
    """Rows of a built dataset that break a protocol rule, by rule.

    ``duplicate_source``: the file must hold one row per ``source_id``.
    ``few_messages``: ``diagnostics.n_messages`` below the minimum.
    ``coherence_unmeasured``: coherence confidence not above 0.
    ``no_diagnostics``: the row has no ``diagnostics`` block to check.
    """
    problems: Dict[str, List[str]] = {
        "duplicate_source": [],
        "few_messages": [],
        "coherence_unmeasured": [],
        "no_diagnostics": [],
    }
    seen: Set[str] = set()
    for index, row in enumerate(rows):
        diag = row.get("diagnostics")
        if not isinstance(diag, dict):
            problems["no_diagnostics"].append(f"row {index}")
            continue
        sid = str(diag.get("source_id"))
        if sid in seen:
            problems["duplicate_source"].append(sid)
        seen.add(sid)
        n_messages = diag.get("n_messages")
        if not isinstance(n_messages, int) or n_messages < min_messages:
            problems["few_messages"].append(sid)
        confidence = (diag.get("signal_confidence") or {}).get("coherence")
        if not isinstance(confidence, (int, float)) or confidence <= 0:
            problems["coherence_unmeasured"].append(sid)
    return problems


def sensitive_files(workdir: Path) -> List[Path]:
    """Files in the work directory that hold a metric or fitted weights."""
    return sorted(p for p in workdir.iterdir() if p.is_file() and p.name.endswith(SENSITIVE_SUFFIXES))


def inside(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


# --------------------------------------------------------------------------- running


def child_env() -> Dict[str, str]:
    env = dict(os.environ)
    for key, value in PLACEHOLDER_ENV.items():
        env.setdefault(key, value)
    env["COHERENCE_BACKEND"] = "sbert"
    # Output goes to files read back as UTF-8. On Windows a redirected child would
    # otherwise use the local code page, and the fit step prints a character it lacks.
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def run_step(run: Rehearsal, name: str, argv: Sequence[str], *, stdout: Optional[Path] = None) -> Step:
    """Run one command from the repository root; its output goes to files, never to the screen.

    Standard error always goes to ``<name>.log``. Standard output goes there
    too, unless ``stdout`` names a separate file for it (used when the output
    is a metric, so that the log stays free of metrics).
    """
    log = run.workdir / f"{name}.log"
    started = time.monotonic()
    with open(log, "w", encoding="utf-8") as log_file:
        log_file.write("$ " + " ".join(argv) + "\n")
        log_file.flush()
        if stdout is None:
            proc = subprocess.run(argv, cwd=ROOT, env=child_env(), stdout=log_file, stderr=subprocess.STDOUT)
        else:
            with open(stdout, "w", encoding="utf-8") as out_file:
                proc = subprocess.run(argv, cwd=ROOT, env=child_env(), stdout=out_file, stderr=log_file)
    step = Step(name, time.monotonic() - started, proc.returncode, log)
    run.steps.append(step)
    return step


def must(run: Rehearsal, step: Step) -> None:
    if not run.check(f"{step.name}: exit status 0", step.returncode == 0, f"see {step.log.name}"):
        raise RuntimeError(f"step {step.name!r} failed with exit status {step.returncode}; see {step.log}")


def sbert_preflight(run: Rehearsal) -> bool:
    """Load the SBERT model in a child process with the rehearsal's environment."""
    code = (
        "from cats.signals import coherence\n"
        "from cats.core.config import settings\n"
        "import sys\n"
        "ok = settings.coherence_backend == 'sbert' and coherence._get_sbert_model() is not None\n"
        "sys.exit(0 if ok else 1)\n"
    )
    step = run_step(run, "00_sbert_preflight", [sys.executable, "-c", code])
    return run.check(
        "SBERT model loads",
        step.returncode == 0,
        "ok" if step.returncode == 0 else "install requirements-sbert.txt and check the model can be downloaded",
    )


def build_and_check(run: Rehearsal, name: str, sources: Path, out: Path, *, skip_rules: Sequence[str] = ()) -> None:
    """Build one dataset with SBERT and record every protocol check on it.

    ``skip_rules`` names per-row rules that do not apply to this build.
    """
    step = run_step(
        run, name, [sys.executable, "-m", "cats.calibration.build_dataset", "--input", str(sources), "--out", str(out)]
    )
    must(run, step)
    log_text = step.log.read_text(encoding="utf-8", errors="replace")
    counts = parse_build_counts(log_text)
    written, skipped = counts if counts else (-1, -1)
    run.counts[f"{name} rows"] = written
    run.check(f"{name}: 0 skipped records", skipped == 0, f"{skipped} skipped")
    failures = sbert_failures(log_text)
    run.check(f"{name}: no SBERT fallback in the log", not failures, ", ".join(failures) or "none")
    run.check(f"{name}: SBERT model loaded", "sbert_loaded" in log_text, "log line sbert_loaded")
    problems = dataset_problems(read_jsonl(out))
    for rule, offenders in problems.items():
        if rule in skip_rules:
            continue
        run.check(
            f"{name}: {rule}", not offenders, f"{len(offenders)} row(s)" + (f": {offenders[:5]}" if offenders else "")
        )


def rehearse(args: argparse.Namespace, run: Rehearsal) -> None:
    """Run the sequence, recording steps, counts and checks on ``run``.

    Raises ``RuntimeError`` when a command fails; what was recorded up to that
    point stays on ``run``.
    """
    workdir = run.workdir
    py = sys.executable
    snapshots = order_snapshots(args.snapshots)
    allowed = source_ids(args.source_list)
    run.counts["snapshot files"] = len(snapshots)
    run.counts["sources in the declared list"] = len(allowed)

    if not sbert_preflight(run):
        raise RuntimeError("the SBERT model could not be loaded; nothing else was run")

    def merge(name: str, out: Path, not_before: str, not_after: str) -> None:
        argv = [py, "-m", "cats.calibration.merge_snapshots", "--inputs", *[str(p) for p in snapshots]]
        argv += ["--out", str(out), "--not-before", not_before, "--not-after", not_after]
        must(run, run_step(run, name, argv))

    def split(name: str, merged: Path, train_out: Path, holdout_out: Path) -> None:
        argv = [py, "-m", "cats.calibration.split", "--input", str(merged), "--axis", "message"]
        argv += ["--cutoff", args.cutoff, "--min-messages", str(MIN_MESSAGES)]
        argv += ["--train-out", str(train_out), "--holdout-out", str(holdout_out)]
        must(run, run_step(run, name, argv))

    def evaluate(name: str, dataset: Path, weights: Path, compare: Optional[Path]) -> None:
        argv = [py, "-m", "cats.calibration.evaluate", "--dataset", str(dataset), "--weights", str(weights)]
        argv += ["--bootstrap-replicates", str(args.bootstrap_replicates), "--bootstrap-level", "0.95"]
        argv += ["--bootstrap-seed", "0"]
        if compare is not None:
            argv += ["--compare-weights", str(compare)]
        must(run, run_step(run, name, argv, stdout=workdir / f"{name}.metrics.txt"))

    # 1. merges
    train_merged = workdir / "train_merged.jsonl"
    holdout_merged = workdir / "holdout_merged.jsonl"
    merge("01_merge_train", train_merged, args.train_not_before, args.train_not_after)
    merge("02_merge_holdout", holdout_merged, args.holdout_not_before, args.holdout_not_after)
    run.counts["training sources after merge"] = len(read_jsonl(train_merged))

    # 2. source list, holdout side only (the protocol does not filter the training side)
    kept, removed = filter_sources(read_jsonl(holdout_merged), allowed)
    holdout_listed = workdir / "holdout_merged_listed.jsonl"
    write_jsonl(kept, holdout_listed)
    (workdir / "holdout_removed_ids.txt").write_text("\n".join(removed) + ("\n" if removed else ""), encoding="utf-8")
    run.counts["holdout sources after merge"] = len(kept) + len(removed)
    run.counts["holdout sources removed (not in the list)"] = len(removed)

    # 3. splits, with four distinct output names
    train_sources = workdir / "train_sources.jsonl"
    holdout_sources = workdir / "holdout_sources.jsonl"
    split("03_split_train", train_merged, train_sources, workdir / "train_split_other_side.jsonl")
    split("04_split_holdout", holdout_listed, workdir / "holdout_split_other_side.jsonl", holdout_sources)
    run.counts["training sources after split"] = len(read_jsonl(train_sources))
    run.counts["holdout sources after split"] = len(read_jsonl(holdout_sources))
    for name, path in (
        ("training", workdir / "train_split_other_side.jsonl"),
        ("holdout", workdir / "holdout_split_other_side.jsonl"),
    ):
        other = len(read_jsonl(path)) if path.exists() else 0
        run.check(
            f"{name} split: the other side is empty", other == 0, f"{other} row(s) on the wrong side of the cutoff"
        )

    # 4. builds
    train_ds = workdir / "train_dataset.jsonl"
    holdout_ds = workdir / "holdout_dataset.jsonl"
    build_and_check(run, "05_build_train", train_sources, train_ds)
    build_and_check(run, "06_build_holdout", holdout_sources, holdout_ds)

    # 5. fit (the output is a weights file and a score line: both stay unread)
    candidate = workdir / "rehearsal.weights.json"
    argv = [py, "-m", "cats.calibration", "--dataset", str(train_ds), "--out", str(candidate)]
    argv += ["--metric", "spearman", "--generations", "80", "--pop-size", "60", "--seed", "7"]
    must(run, run_step(run, "07_fit", argv, stdout=workdir / "07_fit.metrics.txt"))
    run.check("fit: a weights file was written", candidate.exists(), candidate.name)

    # 6. Part A
    production = ROOT / "data" / "calibrated_weights.json"
    evaluate("08_evaluate_candidate_vs_production", holdout_ds, candidate, production)
    evaluate("09_evaluate_production", holdout_ds, production, None)

    # 7. Part B
    for name, weights in (("10_baselines_candidate", candidate), ("11_baselines_production", production)):
        argv = [py, "research/baseline_comparison.py", "--holdout", str(holdout_ds), "--weights", str(weights)]
        argv += ["--holdout-snapshot", str(holdout_sources), "--reference", args.reference]
        argv += ["--bootstrap-replicates", str(args.bootstrap_replicates), "--bootstrap-level", "0.95"]
        argv += ["--bootstrap-seed", "0", "--json"]
        out = workdir / f"{name}.metrics.json"
        must(run, run_step(run, name, argv, stdout=out))
        try:
            json.loads(out.read_text(encoding="utf-8"))
            run.check(f"{name}: the --json output parses", True, out.name)
        except ValueError as exc:
            run.check(f"{name}: the --json output parses", False, str(exc))

    # 8. context run: the newest single snapshot inside the window, limited to the list
    newest = context_snapshot(snapshots, date.fromisoformat(args.holdout_not_after))
    context_kept, context_removed = filter_sources(read_jsonl(newest), allowed)
    context_sources = workdir / "context_sources.jsonl"
    write_jsonl(context_kept, context_sources)
    run.counts["context sources (newest snapshot, in the list)"] = len(context_kept)
    run.counts["context sources removed (not in the list)"] = len(context_removed)
    context_ds = workdir / "context_dataset.jsonl"
    # Built "as it is": the 3-message minimum of the split does not apply to it.
    build_and_check(run, "12_build_context", context_sources, context_ds, skip_rules=("few_messages",))
    evaluate("13_evaluate_context_candidate_vs_production", context_ds, candidate, production)
    evaluate("14_evaluate_context_production", context_ds, production, None)


def render(run: Rehearsal, deleted: Sequence[Path], kept_outputs: bool) -> str:
    lines = ["Protocol rehearsal - counts, timings and checks only (no metric is shown)", ""]
    lines.append("Counts:")
    for name, value in run.counts.items():
        lines.append(f"  {name:<48} {value}")
    lines += ["", "Steps:"]
    for step in run.steps:
        status = "ok" if step.returncode == 0 else f"exit {step.returncode}"
        lines.append(f"  {step.name:<48} {step.seconds:>8.1f} s  {status}")
    lines.append(f"  {'total':<48} {sum(s.seconds for s in run.steps):>8.1f} s")
    lines += ["", "Checks:"]
    for check in run.checks:
        lines.append(
            f"  [{'ok' if check.ok else 'FAIL'}] {check.name}" + (f" - {check.detail}" if check.detail else "")
        )
    failed = [c for c in run.checks if not c.ok]
    lines += ["", f"{len(run.checks) - len(failed)} of {len(run.checks)} checks passed."]
    if kept_outputs:
        lines.append(f"Outputs kept in {run.workdir} (--keep-outputs): do not open them for a rehearsal.")
    else:
        lines.append(f"Deleted {len(deleted)} file(s) holding metrics or fitted weights; logs are in {run.workdir}.")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workdir", required=True, type=Path, help="work directory, outside the repository")
    parser.add_argument(
        "--snapshots",
        type=Path,
        nargs="+",
        default=sorted((ROOT / "data" / "snapshots").glob("labelled_sources_*.jsonl")),
        help="snapshot files (default: the committed data/snapshots/labelled_sources_*.jsonl)",
    )
    parser.add_argument(
        "--source-list",
        type=Path,
        default=ROOT / "data" / "snapshots" / "labelled_sources_2026-08-31.jsonl",
        help="file whose source_id values are the only sources scored on the holdout side "
        "(default: the snapshot of the last day of the rehearsal's training window)",
    )
    parser.add_argument("--train-not-before", default="2026-06-01")
    parser.add_argument("--train-not-after", default="2026-08-31")
    parser.add_argument("--holdout-not-before", default="2026-09-01")
    parser.add_argument("--holdout-not-after", default="2026-09-30")
    parser.add_argument("--cutoff", default=None, help="split cutoff (default: first instant of the first holdout day)")
    parser.add_argument(
        "--reference",
        default=None,
        help="reference instant for item age (default: first instant of the day after the last holdout day)",
    )
    parser.add_argument("--bootstrap-replicates", type=int, default=10000)
    parser.add_argument(
        "--keep-outputs",
        action="store_true",
        help="keep the fitted weights and the metric files (not for a rehearsal)",
    )
    args = parser.parse_args(argv)

    if inside(args.workdir, ROOT):
        parser.error("--workdir must be outside the repository, so that nothing it holds can be committed")
    problem = workdir_problem(args.workdir)
    if problem:
        parser.error(problem)
    for path in [*args.snapshots, args.source_list]:
        if not path.exists():
            parser.error(f"file not found: {path}")
    if not args.snapshots:
        parser.error("no snapshot file given")
    try:
        order_snapshots(args.snapshots)
        first_day = date.fromisoformat(args.holdout_not_before)
        last_day = date.fromisoformat(args.holdout_not_after)
    except ValueError as exc:
        parser.error(str(exc))
    expected_cutoff, expected_reference = day_start(first_day), day_start(last_day + timedelta(days=1))
    args.cutoff = args.cutoff or expected_cutoff
    args.reference = args.reference or expected_reference

    args.workdir.mkdir(parents=True, exist_ok=True)
    (args.workdir / MARKER).write_text("work directory of research/protocol_rehearsal.py\n", encoding="utf-8")
    run = Rehearsal(args.workdir)
    run.check("cutoff is the first instant of the holdout window", args.cutoff == expected_cutoff, args.cutoff)
    run.check("reference is the instant after the holdout window", args.reference == expected_reference, args.reference)

    # A stop request must still reach the cleanup below, and must stop the running command.
    def _stop(signum: int, _frame: object) -> None:
        raise SystemExit(128 + signum)

    for signal_name in ("SIGTERM", "SIGHUP"):  # SIGHUP does not exist on Windows
        number = getattr(signal, signal_name, None)
        if number is not None:
            signal.signal(number, _stop)

    failure: Optional[str] = None
    deleted: List[Path] = []
    try:
        rehearse(args, run)
    except (RuntimeError, OSError, ValueError) as exc:
        failure = str(exc)
    finally:
        if not args.keep_outputs:
            for path in sensitive_files(args.workdir):
                try:
                    path.unlink()
                    deleted.append(path)
                except OSError as exc:
                    run.check(f"cleanup: {path.name} deleted", False, str(exc))
    print(render(run, deleted, args.keep_outputs))
    if failure:
        print(f"\nRehearsal stopped: {failure}", file=sys.stderr)
    return 0 if not failure and all(c.ok for c in run.checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
