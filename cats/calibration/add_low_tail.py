"""Add hand-picked low-reliability sources (the "low tail") to the label registry.

The January 2027 protocol (``docs/calibration.md`` → *Validation protocol for
the January 2027 recalibration* → *Data* → *Low tail*) grows the live low tail
for the spring attempt with sources **chosen by rating alone, before any
scoring**. This command is the tool for that step. It reads a CSV of candidate
sources that the maintainer filled in by hand from MBFC pages they read
themselves, and says for each row whether it can be added, is already present,
or is skipped, and why.

What it does, and nothing else:

* **Reads the rating as written.** Only MBFC Factual Reporting ``Low`` and
  ``Very Low`` are accepted, mapped by
  :func:`cats.calibration.label_from_ratings.map_label` (30 and 10). A missing
  or other rating rejects the row; nothing is inferred, completed or corrected
  (only the letter case is normalised to the spelling the data files use).
* **Never contacts MBFC.** The MBFC terms of use are left to counsel
  (``docs/calibration.md`` → *Left to counsel*; ``NOTICE.md``). The MBFC page
  URL is only checked to be an MBFC address.
* **Skips a candidate only** if it is already present, or if its feed cannot
  be fetched or parsed — the two reasons the protocol allows — plus rows that
  are incomplete or carry a rating outside Low/Very Low. Every skip is reported
  with its reason and, with ``--apply``, logged.
* **Computes no score, signal, silence value or publishing frequency** of a
  candidate, and does not sort candidates: rows are handled in file order. The
  feed check fetches the feed with the collector's own guarded fetch
  (:func:`cats.calibration.collect_rss.fetch_feed`, which refuses non-public
  addresses at every redirect hop) and parses it with the collector's own
  parser (:func:`cats.calibration.collect_rss.parse_feed`). Only the number of
  items is reported, and it is not a criterion. No item date is read or shown.
* **Writes nothing without ``--apply``.** With it, rows are *appended* to
  ``ratings.csv``, ``ratings_provenance.csv`` and ``labels.jsonl`` (existing
  bytes are left as they are, each file keeps its own line ending), and one
  line per candidate is appended to ``low_tail_additions_log.csv`` with the
  UTC date, domain, outcome and reason. Re-running on the same file adds no
  duplicate: rows already added are reported as already present.

``data/disinfo_sources.csv`` is read only to recognise a duplicate; nothing is
decided or computed from it.

Sources added after 2026-09-30 are not scored in the January run; the log's
date column identifies them.

Usage::

    python -m cats.calibration.add_low_tail --candidates my_candidates.csv          # dry run
    python -m cats.calibration.add_low_tail --candidates my_candidates.csv --apply  # write
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple
from urllib.parse import urljoin, urlsplit

import httpx

from cats.calibration.collect_rss import DEFAULT_MAX_BYTES, fetch_feed, parse_feed
from cats.calibration.label_from_ratings import map_label, normalize_host
from cats.core.url_guard import UnsafeURLError

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
RATINGS_FILE = "ratings.csv"
PROVENANCE_FILE = "ratings_provenance.csv"
LABELS_FILE = "labels.jsonl"
DISINFO_FILE = "disinfo_sources.csv"
LOG_FILE = "low_tail_additions_log.csv"

#: Columns of the hand-filled candidates file. ``name``, ``rss_url`` and
#: ``source_type`` may be left empty; the others are required.
REQUIRED_COLUMNS = ("domain", "mbfc_rating", "mbfc_url", "retrieved", "site_url")
CANDIDATE_COLUMNS = ("domain", "name", "mbfc_rating", "mbfc_url", "retrieved", "site_url", "rss_url", "source_type")

LOG_COLUMNS = ("date", "domain", "outcome", "reason")

#: MBFC labels this tool accepts, keyed by the value ``map_label`` gives them,
#: with the spelling the data files already use.
ALLOWED_LABELS: Dict[float, str] = {30.0: "Low", 10.0: "Very Low"}
MBFC_HOST = "mediabiasfactcheck.com"
SOURCE_TYPES = ("news", "social", "default")
DEFAULT_SOURCE_TYPE = "news"  # every low-tail row in data/labels.jsonl today is "news"

#: The date after which an added source is not scored in the January 2027 run.
JANUARY_DATA_CUTOFF = date(2026, 9, 30)

DEFAULT_TIMEOUT = 20.0
DEFAULT_USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) CATS-calibration/1.0"

# Outcomes. The words are the ones the maintainer reads (in Italian).
ADDABLE = "aggiungibile"
ADDED = "aggiunta"
ALREADY_PRESENT = "già presente"
SKIPPED = "saltata"

_FEED_TYPES = ("application/rss+xml", "application/atom+xml", "application/rdf+xml")

Fetch = Callable[[str], str]


# ── Existing registry ───────────────────────────────────────────────────────
@dataclass
class Registry:
    """What is already in the data files, for duplicate checks only."""

    rating_hosts: Set[str] = field(default_factory=set)
    provenance_hosts: Set[str] = field(default_factory=set)
    label_hosts: Set[str] = field(default_factory=set)
    label_ids: Set[str] = field(default_factory=set)
    label_feeds: Set[str] = field(default_factory=set)
    disinfo_hosts: Set[str] = field(default_factory=set)
    # Rows accepted earlier in the same candidates file: key -> line number.
    pending_hosts: Dict[str, int] = field(default_factory=dict)
    pending_ids: Dict[str, int] = field(default_factory=dict)
    pending_feeds: Dict[str, int] = field(default_factory=dict)


def _read_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _feed_key(url: str) -> str:
    return (url or "").strip().rstrip("/").lower()


def load_registry(data_dir: Path) -> Registry:
    reg = Registry()
    reg.rating_hosts = {normalize_host(r.get("domain", "")) for r in _read_csv_rows(data_dir / RATINGS_FILE)}
    reg.provenance_hosts = {normalize_host(r.get("domain", "")) for r in _read_csv_rows(data_dir / PROVENANCE_FILE)}
    reg.disinfo_hosts = {normalize_host(r.get("domain", "")) for r in _read_csv_rows(data_dir / DISINFO_FILE)}
    labels = data_dir / LABELS_FILE
    if labels.exists():
        for line in labels.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            reg.label_hosts.add(normalize_host(str(rec.get("url") or "")))
            reg.label_ids.add(str(rec.get("source_id") or "").strip().lower())
            if rec.get("rss"):
                reg.label_feeds.add(_feed_key(str(rec["rss"])))
    for s in (reg.rating_hosts, reg.provenance_hosts, reg.disinfo_hosts, reg.label_hosts, reg.label_ids):
        s.discard("")
    return reg


# ── Candidates file ─────────────────────────────────────────────────────────
@dataclass
class Candidate:
    line: int  # line number in the candidates file (the header is line 1)
    raw: Dict[str, str]

    def get(self, column: str) -> str:
        return (self.raw.get(column) or "").strip()


def read_candidates(path: Path) -> List[Candidate]:
    """Read the hand-filled CSV. Accepts ``,`` or ``;`` (Excel, Italian locale) and a UTF-8 BOM.

    Raises ``ValueError`` if a required column is missing. Fully blank rows are ignored.
    """
    text = path.read_text(encoding="utf-8-sig")
    first = text.splitlines()[0] if text.strip() else ""
    delimiter = ";" if first.count(";") > first.count(",") else ","
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter)
    header = [(h or "").strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED_COLUMNS if c not in header]
    if missing:
        raise ValueError(
            f"the candidates file has no column(s) {', '.join(missing)}; " f"expected: {', '.join(CANDIDATE_COLUMNS)}"
        )
    reader.fieldnames = header
    out: List[Candidate] = []
    for row in reader:
        clean = {k: (v or "").strip() for k, v in row.items() if k}
        if not any(clean.values()):
            continue
        out.append(Candidate(line=reader.line_num, raw=clean))
    return out


# ── Checks ──────────────────────────────────────────────────────────────────
@dataclass
class Verdict:
    line: int
    domain: str
    outcome: str
    reason: str
    items: Optional[int] = None
    rating: Optional[str] = None
    label: Optional[float] = None
    labels_record: Optional[dict] = None
    provenance_row: Optional[Tuple[str, str, str, str]] = None


def _is_http_url(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme.lower() in ("http", "https") and bool(parts.hostname)


def check_fields(c: Candidate, today: date) -> Tuple[List[str], Optional[float]]:
    """Return (problems, label). An empty list means the row is complete and valid."""
    problems: List[str] = []
    label: Optional[float] = None

    domain = normalize_host(c.get("domain"))
    if not domain:
        problems.append("riga incompleta: manca il dominio (domain)")

    raw_rating = c.get("mbfc_rating")
    if not raw_rating:
        problems.append("riga incompleta: manca il rating MBFC (mbfc_rating)")
    else:
        mapped = map_label(raw_rating, "mbfc")
        if mapped not in ALLOWED_LABELS:
            problems.append(f"rating non ammesso: '{raw_rating}' (sono ammessi solo Low e Very Low)")
        else:
            label = mapped

    mbfc_url = c.get("mbfc_url")
    if not mbfc_url:
        problems.append("riga incompleta: manca l'indirizzo della pagina MBFC (mbfc_url)")
    elif not _is_http_url(mbfc_url) or normalize_host(mbfc_url) != MBFC_HOST:
        problems.append(f"mbfc_url non è una pagina di {MBFC_HOST}: '{mbfc_url}'")

    retrieved = c.get("retrieved")
    if not retrieved:
        problems.append("riga incompleta: manca la data di lettura della pagina MBFC (retrieved)")
    else:
        try:
            when = date.fromisoformat(retrieved)
        except ValueError:
            problems.append(f"data di lettura non valida: '{retrieved}' (scrivere AAAA-MM-GG)")
        else:
            if when > today:
                problems.append(f"data di lettura nel futuro: '{retrieved}'")

    site_url = c.get("site_url")
    if not site_url:
        problems.append("riga incompleta: manca l'indirizzo del sito (site_url)")
    elif not _is_http_url(site_url):
        problems.append(f"site_url non è un indirizzo http(s): '{site_url}'")
    elif domain and normalize_host(site_url) != domain:
        problems.append(f"site_url ('{normalize_host(site_url)}') e domain ('{domain}') non coincidono")

    rss_url = c.get("rss_url")
    if rss_url and not _is_http_url(rss_url):
        problems.append(f"rss_url non è un indirizzo http(s): '{rss_url}'")

    source_type = c.get("source_type").lower()
    if source_type and source_type not in SOURCE_TYPES:
        problems.append(f"source_type non ammesso: '{source_type}' (ammessi: {', '.join(SOURCE_TYPES)})")

    return problems, label


def _source_id(c: Candidate) -> str:
    return c.get("name") or normalize_host(c.get("domain"))


def find_duplicate(c: Candidate, reg: Registry, rss_url: str = "") -> Optional[str]:
    """Return why ``c`` is already present, or ``None``."""
    host = normalize_host(c.get("domain"))
    sid = _source_id(c).lower()
    feed = _feed_key(rss_url) if rss_url else ""
    for key, seen in ((host, reg.pending_hosts), (sid, reg.pending_ids), (feed, reg.pending_feeds)):
        if key and key in seen:
            return f"ripete la riga {seen[key]} di questo file"
    places = []
    if host in reg.label_hosts:
        places.append(LABELS_FILE)
    if host in reg.rating_hosts:
        places.append(RATINGS_FILE)
    if host in reg.provenance_hosts:
        places.append(PROVENANCE_FILE)
    if host in reg.disinfo_hosts:
        places.append(f"{DISINFO_FILE} (registro di disinformazione)")
    if places:
        return f"il dominio {host} è già in {', '.join(places)}"
    if sid in reg.label_ids:
        return f"il nome '{_source_id(c)}' è già usato in {LABELS_FILE}"
    if feed and feed in reg.label_feeds:
        return f"il feed {rss_url} è già usato da un'altra fonte in {LABELS_FILE}"
    return None


class _FeedLinkFinder(HTMLParser):
    """Collect ``<link rel="alternate" type="application/rss+xml" href=...>`` from a homepage."""

    def __init__(self) -> None:
        super().__init__()
        self.hrefs: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        if tag.lower() != "link":
            return
        a = {k.lower(): (v or "") for k, v in attrs}
        rel = a.get("rel", "").lower().split()
        if "alternate" in rel and a.get("type", "").lower() in _FEED_TYPES and a.get("href"):
            self.hrefs.append(a["href"].strip())


def discover_feed(site_url: str, fetch: Fetch) -> Tuple[Optional[str], str]:
    """Find a feed advertised on the homepage. Returns (feed_url or None, detail)."""
    try:
        html = fetch(site_url)
    except ValueError as exc:
        return None, _fetch_problem(exc, "homepage")
    finder = _FeedLinkFinder()
    try:
        finder.feed(html)
    except Exception:  # a broken page just means "no feed found"
        pass
    for href in finder.hrefs:
        url = urljoin(site_url, href)
        if _is_http_url(url):
            return url, ""
    return None, "la homepage non indica nessun feed"


def _fetch_problem(exc: ValueError, what: str = "feed") -> str:
    if isinstance(exc, UnsafeURLError):
        return f"{what} rifiutato: indirizzo non pubblico o non http(s)"
    cause = exc.__cause__
    if isinstance(cause, httpx.HTTPStatusError):
        return f"{what}: risposta HTTP {cause.response.status_code}"
    if isinstance(cause, httpx.TimeoutException):
        return f"{what}: tempo scaduto"
    if isinstance(cause, httpx.HTTPError):
        return f"{what}: connessione non riuscita ({type(cause).__name__})"
    return f"{what}: {exc}"


def check_feed(rss_url: str, fetch: Fetch) -> Tuple[Optional[int], Optional[str]]:
    """Fetch and parse one feed. Returns (item count, None) or (None, skip reason).

    Only the number of usable items is returned: no item date is read here.
    """
    try:
        body = fetch(rss_url)
    except ValueError as exc:
        return None, f"feed non scaricabile ({_fetch_problem(exc)})"
    try:
        messages = parse_feed(body)
    except ValueError as exc:
        return None, f"feed non interpretabile ({exc})"
    if not messages:
        return None, "feed non interpretabile (nessun articolo con data e testo)"
    return len(messages), None


def evaluate(candidates: Iterable[Candidate], reg: Registry, fetch: Fetch, today: date) -> List[Verdict]:
    """Decide each candidate, in file order. Accepted rows are remembered, so a later repeat is a duplicate."""
    verdicts: List[Verdict] = []
    for c in candidates:
        domain = normalize_host(c.get("domain")) or c.get("domain")
        problems, label = check_fields(c, today)
        if problems:
            verdicts.append(Verdict(c.line, domain, SKIPPED, "; ".join(problems)))
            continue
        assert label is not None
        dup = find_duplicate(c, reg, c.get("rss_url"))
        if dup:
            verdicts.append(Verdict(c.line, domain, ALREADY_PRESENT, dup))
            continue

        rss_url = c.get("rss_url")
        note = ""
        if not rss_url:
            found, detail = discover_feed(c.get("site_url"), fetch)
            if not found:
                verdicts.append(Verdict(c.line, domain, SKIPPED, f"feed non scaricabile (rss_url vuoto e {detail})"))
                continue
            rss_url = found
            note = f"feed trovato nella homepage: {rss_url}"
            dup = find_duplicate(c, reg, rss_url)
            if dup:
                verdicts.append(Verdict(c.line, domain, ALREADY_PRESENT, dup))
                continue

        items, problem = check_feed(rss_url, fetch)
        if problem:
            verdicts.append(Verdict(c.line, domain, SKIPPED, problem))
            continue

        rating = ALLOWED_LABELS[label]
        record = {
            "source_id": _source_id(c),
            "source_type": c.get("source_type").lower() or DEFAULT_SOURCE_TYPE,
            "label": label,
            "url": c.get("site_url"),
            "rss": rss_url,
        }
        verdicts.append(
            Verdict(
                c.line,
                domain,
                ADDABLE,
                note,
                items=items,
                rating=rating,
                label=label,
                labels_record=record,
                provenance_row=(domain, rating, c.get("mbfc_url"), c.get("retrieved")),
            )
        )
        # Later rows of the same file see this one as present.
        reg.pending_hosts[domain] = c.line
        reg.pending_ids[_source_id(c).lower()] = c.line
        reg.pending_feeds[_feed_key(rss_url)] = c.line
    return verdicts


# ── Append-only writing ─────────────────────────────────────────────────────
def _line_ending(path: Path, default: str = "\n") -> str:
    if not path.exists():
        return default
    data = path.read_bytes()
    first = data.find(b"\n")
    if first < 0:
        return default
    return "\r\n" if first > 0 and data[first - 1 : first] == b"\r" else "\n"


def _append_lines(path: Path, lines: List[str], header: Optional[str] = None) -> None:
    """Append ``lines`` to ``path`` without rewriting it.

    The file keeps its own line ending. If its last line has no line ending,
    one is added first so the new rows start on a line of their own; the
    existing rows are not otherwise touched.
    """
    if not lines:
        return
    eol = _line_ending(path)
    exists = path.exists() and path.stat().st_size > 0
    with path.open("ab") as f:
        if not exists and header is not None:
            f.write((header + eol).encode("utf-8"))
        elif exists:
            with path.open("rb") as r:
                r.seek(-1, 2)
                if r.read(1) != b"\n":
                    f.write(eol.encode("utf-8"))
        for line in lines:
            f.write((line + eol).encode("utf-8"))


def _csv_line(values: Iterable[str]) -> str:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="").writerow(list(values))
    return buf.getvalue()


def apply(verdicts: List[Verdict], data_dir: Path, log_path: Path, today: date) -> int:
    """Append accepted rows to the three data files and every verdict to the log. Returns rows added."""
    ratings: List[str] = []
    provenance: List[str] = []
    labels: List[str] = []
    log_lines: List[str] = []
    for v in verdicts:
        reason = v.reason
        if v.outcome == ADDABLE:
            assert v.provenance_row is not None and v.labels_record is not None
            ratings.append(_csv_line(v.provenance_row[:2]))
            provenance.append(_csv_line(v.provenance_row))
            labels.append(json.dumps(v.labels_record, ensure_ascii=False))
            reason = "; ".join(p for p in (f"rating {v.rating}", f"feed {v.labels_record['rss']}", v.reason) if p)
            v.outcome = ADDED
        log_lines.append(_csv_line((today.isoformat(), v.domain, v.outcome, reason)))
    _append_lines(data_dir / RATINGS_FILE, ratings)
    _append_lines(data_dir / PROVENANCE_FILE, provenance)
    _append_lines(data_dir / LABELS_FILE, labels)
    _append_lines(log_path, log_lines, header=",".join(LOG_COLUMNS))
    return len(labels)


# ── Report ──────────────────────────────────────────────────────────────────
def render(verdicts: List[Verdict], applied: bool) -> str:
    lines = []
    for v in verdicts:
        head = f"riga {v.line:<4} {v.domain:<32} {v.outcome.upper()}"
        if v.outcome in (ADDABLE, ADDED):
            detail = f"rating MBFC {v.rating} (etichetta {v.label:g}); articoli nel feed: {v.items}"
            if v.reason:
                detail += f"; {v.reason}"
        else:
            detail = v.reason
        lines.append(f"{head}\n         {detail}")
    counts: Dict[str, int] = {}
    for v in verdicts:
        counts[v.outcome] = counts.get(v.outcome, 0) + 1
    first = ADDED if applied else ADDABLE
    summary = ", ".join(f"{k}: {counts.get(k, 0)}" for k in (first, ALREADY_PRESENT, SKIPPED))
    lines.append("")
    lines.append(f"Righe esaminate: {len(verdicts)} — {summary}.")
    lines.append("Il numero di articoli del feed è solo informativo: non decide nulla.")
    return "\n".join(lines)


def _default_fetch(timeout: float, user_agent: str) -> Fetch:
    def fetch(url: str) -> str:
        with httpx.Client(timeout=timeout, headers={"User-Agent": user_agent}) as client:
            return fetch_feed(url, client, max_bytes=DEFAULT_MAX_BYTES)

    return fetch


def main(argv: Optional[List[str]] = None, fetch: Optional[Fetch] = None, today: Optional[date] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m cats.calibration.add_low_tail",
        description=(
            "Check (and with --apply, append) hand-picked Low / Very Low MBFC sources to the label registry. "
            "Chosen by rating alone: no score or signal is computed."
        ),
    )
    parser.add_argument("--candidates", required=True, type=Path, help="hand-filled candidates CSV")
    parser.add_argument("--apply", action="store_true", help="write the accepted rows (default: dry run, no writes)")
    parser.add_argument(
        "--data-dir", type=Path, default=DATA_DIR, help="folder with the registry files (default: data/)"
    )
    parser.add_argument("--log", type=Path, default=None, help=f"additions log (default: <data-dir>/{LOG_FILE})")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="seconds per feed request")
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    args = parser.parse_args(argv)

    if not args.candidates.exists():
        parser.error(f"file not found: {args.candidates}")
    for name in (RATINGS_FILE, PROVENANCE_FILE, LABELS_FILE):
        if not (args.data_dir / name).exists():
            parser.error(f"file not found: {args.data_dir / name}")
    try:
        candidates = read_candidates(args.candidates)
    except ValueError as exc:
        parser.error(str(exc))

    today = today or datetime.now(timezone.utc).date()
    reg = load_registry(args.data_dir)
    verdicts = evaluate(candidates, reg, fetch or _default_fetch(args.timeout, args.user_agent), today)

    if not args.apply:
        print(render(verdicts, applied=False))
        print("\nPROVA: nessun file è stato modificato. Per scrivere le righe aggiungibili, rilanciare con --apply.")
        return 0

    log_path = args.log or (args.data_dir / LOG_FILE)
    n = apply(verdicts, args.data_dir, log_path, today)
    print(render(verdicts, applied=True))
    print(f"\nAPPLICATO: {n} fonte/i aggiunta/e in {RATINGS_FILE}, {PROVENANCE_FILE} e {LABELS_FILE}.")
    print(f"Registro aggiornato: {log_path} (data {today.isoformat()}, una riga per candidata).")
    if today > JANUARY_DATA_CUTOFF:
        print(
            f"Le fonti aggiunte oggi sono successive al {JANUARY_DATA_CUTOFF.isoformat()}: "
            "non entrano nel giudizio di gennaio 2027."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
