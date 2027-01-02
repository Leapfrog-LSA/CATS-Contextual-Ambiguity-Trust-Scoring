"""Add hand-picked low-reliability sources (the "low tail") to the label registry.

The January 2027 protocol (``docs/calibration.md`` → *Validation protocol for
the January 2027 recalibration* → *Data* → *Low tail*) grows the live low tail
for the spring attempt with sources **chosen by rating alone, before any
scoring**. This command is the tool for that step. It reads a CSV of candidate
sources that the maintainer filled in by hand from MBFC pages they read
themselves, and gives each row one of four outcomes:

* ``aggiungibile`` (``aggiunta`` with ``--apply``) — complete, valid, new, and
  its feed can be fetched and parsed;
* ``già presente`` — its normalised host is already in ``labels.jsonl``,
  ``ratings.csv`` or ``ratings_provenance.csv``, its feed is already used by
  a row of ``labels.jsonl``, or it repeats an earlier row of the same file;
* ``saltata`` — its feed cannot be fetched, cannot be parsed, or was not given
  and is not advertised on the homepage;
* ``non valida`` — an input error to correct: incomplete row, malformed field,
  rating other than Low / Very Low, a name already used by another source.

``già presente`` and ``saltata`` exclude a source, following the protocol
("skipped only if it is already present or its feed cannot be fetched");
``non valida`` is not a selection decision, only a row to fix and re-run.

What it does, and nothing else:

* **Reads the rating as written.** Only MBFC Factual Reporting ``Low`` and
  ``Very Low`` are accepted, mapped by
  :func:`cats.calibration.label_from_ratings.map_label` (30 and 10). A missing
  or other rating makes the row invalid; nothing is inferred, completed or
  corrected (only the letter case is normalised to the files' spelling).
* **Never requests an MBFC address.** The MBFC terms of use are left to
  counsel (``docs/calibration.md`` → *Left to counsel*; ``NOTICE.md``).
  ``mbfc_url`` is only checked to be an MBFC address; a ``domain``,
  ``site_url`` or ``rss_url`` on MBFC is refused, a feed link on MBFC found on
  a homepage is ignored, and a redirect to MBFC is refused before it is
  requested.
* **Computes no score, signal, silence value or publishing frequency** of a
  candidate, and does not sort candidates: rows are handled in file order. The
  feed is fetched with the collector's own guarded fetch
  (:func:`cats.calibration.collect_rss.fetch_feed`, which refuses non-public
  addresses at every redirect hop) and parsed with the collector's own parser
  (:func:`cats.calibration.collect_rss.parse_feed`). As in the collector, an
  item counts only if it has a date and a text; no item date is shown, stored
  or compared. Only the item count is reported, and it is not a criterion.
* **Writes nothing without ``--apply``.** With it, rows are *appended* to
  ``ratings.csv``, ``ratings_provenance.csv`` and ``labels.jsonl`` (existing
  bytes are left as they are, each file keeps its own line ending), and one
  line per candidate is appended to ``low_tail_additions_log.csv`` with the
  UTC date, domain, outcome and reason. The four appends are all-or-nothing:
  on any error they are undone. A run killed outright leaves its lock file
  (``.add_low_tail.lock``); while that exists the command refuses to run and
  says what to check. It never cuts a file on the strength of a leftover file.
  Re-running on the same file adds no duplicate.

``data/disinfo_sources.csv`` is not read.

Sources added after 2026-09-30 are not scored in the January run; the log's
date column identifies them.

Usage::

    python -m cats.calibration.add_low_tail --candidates my_candidates.csv          # dry run
    python -m cats.calibration.add_low_tail --candidates my_candidates.csv --apply  # write
"""

from __future__ import annotations

import argparse
import csv
import errno
import io
import json
import os
import re
import signal
import sys
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Dict, Iterable, Iterator, List, Optional, Set, Tuple
from urllib.parse import urljoin, urlsplit

import httpx

from cats.calibration.collect_rss import DEFAULT_MAX_BYTES, fetch_feed, parse_feed
from cats.calibration.label_from_ratings import map_label, normalize_host
from cats.core.url_guard import UnsafeURLError

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
RATINGS_FILE = "ratings.csv"
PROVENANCE_FILE = "ratings_provenance.csv"
LABELS_FILE = "labels.jsonl"
LOG_FILE = "low_tail_additions_log.csv"
LOCK_FILE = ".add_low_tail.lock"  # exists only while --apply is running, or after it was killed
# Last words of a lock whose run finished writing.
WRITTEN_NOTE = "; scrittura completata: le righe sono state scritte per intero"
LOCK_START = "avviata "
TEMPLATE = "examples/low_tail_candidates_template.csv"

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
INVALID = "non valida"

_FEED_TYPES = ("application/rss+xml", "application/atom+xml", "application/rdf+xml")
_HOSTNAME_RE = re.compile(
    r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
)
_ISO_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
#: C0/C1 controls and the Unicode line separators, which some readers treat as line breaks.
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
_FORMULA_START = ("=", "+", "-", "@")  # a spreadsheet would read the cell as a formula

Fetch = Callable[[str], str]


class InputError(Exception):
    """A problem with the input files, explained in Italian for the maintainer."""


class MbfcHopError(UnsafeURLError):
    """A request, or a redirect, would reach MBFC."""


# ── Hosts and feeds ─────────────────────────────────────────────────────────
def host_key(value: str) -> str:
    """Normalised host for matching: ``normalize_host``, no trailing dot, IDNA (punycode) form."""
    try:
        host = normalize_host(value).rstrip(".")
    except ValueError:  # e.g. an unbalanced "[" in a URL
        return ""
    if not host:
        return ""
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError:
        return host


def _feed_key(url: str) -> str:
    """Feed URL for matching: no scheme, host as in :func:`host_key`, no trailing slash, lowercase."""
    raw = (url or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw if "//" in raw else "//" + raw)
    except ValueError:
        return raw.lower()
    path = parts.path.rstrip("/")
    query = f"?{parts.query}" if parts.query else ""
    return f"{host_key(raw)}{path}{query}".lower()


def _is_mbfc(host: str) -> bool:
    return host == MBFC_HOST or host.endswith("." + MBFC_HOST)


def _is_http_url(url: str) -> bool:
    """http(s) with a plain hostname (no ``%2f`` or similar that a client could read differently)."""
    try:
        return urlsplit(url).scheme.lower() in ("http", "https") and bool(_HOSTNAME_RE.fullmatch(host_key(url)))
    except ValueError:
        return False


def _refuse_mbfc(url: str) -> None:
    if _is_mbfc(host_key(url)):
        raise MbfcHopError(f"refused {url!r}: MBFC is never requested")


# ── Existing registry ───────────────────────────────────────────────────────
@dataclass
class Registry:
    """What is already in the three data files, for duplicate checks only."""

    rating_hosts: Set[str] = field(default_factory=set)
    provenance_hosts: Set[str] = field(default_factory=set)
    label_hosts: Set[str] = field(default_factory=set)
    label_ids: Set[str] = field(default_factory=set)
    label_feeds: Set[str] = field(default_factory=set)
    # Rows accepted earlier in the same candidates file: key -> line number.
    pending_hosts: Dict[str, int] = field(default_factory=dict)
    pending_ids: Dict[str, int] = field(default_factory=dict)
    pending_feeds: Dict[str, int] = field(default_factory=dict)

    def all_hosts(self) -> Set[str]:
        return self.rating_hosts | self.provenance_hosts | self.label_hosts | set(self.pending_hosts)


def _registry_csv_hosts(path: Path) -> Set[str]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if "domain" not in (reader.fieldnames or []):
            raise InputError(
                f"{path} non ha la colonna 'domain' nella prima riga: il file è stato modificato o salvato con "
                "un separatore diverso dalla virgola. Ripristinalo (git checkout) prima di continuare."
            )
        return {host_key(r.get("domain") or "") for r in reader} - {""}


def load_registry(data_dir: Path) -> Registry:
    reg = Registry()
    reg.rating_hosts = _registry_csv_hosts(data_dir / RATINGS_FILE)
    reg.provenance_hosts = _registry_csv_hosts(data_dir / PROVENANCE_FILE)
    labels = data_dir / LABELS_FILE
    for n, line in enumerate(labels.read_text(encoding="utf-8").split("\n"), start=1):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
            if not isinstance(rec, dict):
                raise ValueError("not an object")
        except ValueError:
            raise InputError(
                f"{labels}, riga {n}: non è una riga JSON valida. Ripristina il file (git checkout) e rilancia."
            ) from None
        reg.label_hosts.add(host_key(str(rec.get("url") or "")))
        reg.label_ids.add(str(rec.get("source_id") or "").strip().lower())
        if rec.get("rss"):
            reg.label_feeds.add(_feed_key(str(rec["rss"])))
    for s in (reg.label_hosts, reg.label_ids, reg.label_feeds):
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

    Raises :class:`InputError` (Italian message) for a file that is not UTF-8,
    is empty, or lacks a required column. Fully blank rows are ignored.
    """
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise InputError(
            f"il file {path} non è in UTF-8. In Excel scegli 'Salva con nome' e il formato 'CSV UTF-8 "
            "(delimitato da virgole)', poi rilancia."
        ) from None
    if not text.strip():
        raise InputError(f"il file {path} è vuoto. Parti dal modello {TEMPLATE}.")
    first = text.splitlines()[0]
    delimiter = ";" if first.count(";") > first.count(",") else ","
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter)
    header = [(h or "").strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED_COLUMNS if c not in header]
    if missing:
        raise InputError(
            f"nella prima riga di {path} mancano le colonne: {', '.join(missing)}. La prima riga deve essere "
            f"(separata da virgole o punti e virgola): {','.join(CANDIDATE_COLUMNS)}. Parti dal modello {TEMPLATE}."
        )
    reader.fieldnames = header
    out: List[Candidate] = []
    for row in reader:
        clean = {k: (v or "").strip() for k, v in row.items() if k}
        if any(clean.values()):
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


def check_fields(c: Candidate, today: date) -> Tuple[List[str], Optional[float]]:
    """Return (problems, label). An empty list means the row is complete and valid."""
    problems: List[str] = []
    label: Optional[float] = None

    for column, value in c.raw.items():
        if _CONTROL_RE.search(value):
            problems.append(f"la colonna {column} contiene un a capo o un carattere di controllo")
    if problems:
        return problems, None

    raw_domain = c.get("domain")
    domain = host_key(raw_domain)
    if not raw_domain:
        problems.append("riga incompleta: manca il dominio (domain)")
    elif not _HOSTNAME_RE.fullmatch(domain):
        problems.append(f"il dominio non è un nome di sito valido: '{raw_domain}'")
    elif _is_mbfc(domain):
        problems.append("il dominio è quello di MBFC, non della fonte")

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
    elif not _is_http_url(mbfc_url) or host_key(mbfc_url) != MBFC_HOST:
        problems.append(f"mbfc_url non è una pagina di {MBFC_HOST}: '{mbfc_url}'")

    retrieved = c.get("retrieved")
    if not retrieved:
        problems.append("riga incompleta: manca la data di lettura della pagina MBFC (retrieved)")
    else:
        when: Optional[date] = None
        if _ISO_DATE_RE.fullmatch(retrieved):
            try:
                when = date.fromisoformat(retrieved)
            except ValueError:
                when = None
        if when is None:
            problems.append(f"data di lettura non valida: '{retrieved}' (scrivere AAAA-MM-GG)")
        elif when > today + timedelta(days=1):  # one day of slack: "today" is the UTC date
            problems.append(f"data di lettura nel futuro: '{retrieved}'")

    site_url = c.get("site_url")
    if not site_url:
        problems.append("riga incompleta: manca l'indirizzo del sito (site_url)")
    elif not _is_http_url(site_url):
        problems.append(f"site_url non è un indirizzo http(s): '{site_url}'")
    elif _is_mbfc(host_key(site_url)):
        problems.append("site_url è un indirizzo di MBFC, non della fonte")
    elif domain and host_key(site_url) != domain:
        problems.append(f"site_url ('{host_key(site_url)}') e domain ('{domain}') non coincidono")

    rss_url = c.get("rss_url")
    if rss_url and not _is_http_url(rss_url):
        problems.append(f"rss_url non è un indirizzo http(s): '{rss_url}'")
    elif rss_url and _is_mbfc(host_key(rss_url)):
        problems.append("rss_url è un indirizzo di MBFC, non della fonte")

    if c.get("name").startswith(_FORMULA_START):
        problems.append("il nome (name) non può cominciare con =, +, - o @: Excel lo leggerebbe come una formula")

    source_type = c.get("source_type").lower()
    if source_type and source_type not in SOURCE_TYPES:
        problems.append(f"source_type non ammesso: '{source_type}' (ammessi: {', '.join(SOURCE_TYPES)})")

    return problems, label


def _source_id(c: Candidate) -> str:
    return c.get("name") or host_key(c.get("domain"))


def find_duplicate(c: Candidate, reg: Registry, rss_url: str = "") -> Optional[Tuple[str, str]]:
    """Return (outcome, reason) if ``c`` is already present or its name is taken, else ``None``."""
    host = host_key(c.get("domain"))
    sid = _source_id(c).lower()
    feed = _feed_key(rss_url) if rss_url else ""
    if host in reg.pending_hosts:
        return ALREADY_PRESENT, f"ripete la riga {reg.pending_hosts[host]} di questo file"
    places = [
        name
        for name, hosts in (
            (LABELS_FILE, reg.label_hosts),
            (RATINGS_FILE, reg.rating_hosts),
            (PROVENANCE_FILE, reg.provenance_hosts),
        )
        if host in hosts
    ]
    if places:
        return ALREADY_PRESENT, f"il dominio {host} è già in {', '.join(places)}"
    if feed and feed in reg.pending_feeds:
        return ALREADY_PRESENT, f"il feed {rss_url} è già quello della riga {reg.pending_feeds[feed]} di questo file"
    if feed and feed in reg.label_feeds:
        return ALREADY_PRESENT, f"il feed {rss_url} è già usato da un'altra fonte in {LABELS_FILE}"
    if sid in reg.pending_ids:
        return INVALID, f"nome già usato alla riga {reg.pending_ids[sid]} di questo file: scegline un altro (name)"
    if sid in reg.label_ids:
        return INVALID, f"nome già usato da un'altra fonte in {LABELS_FILE}: scegline un altro (name)"
    return None


def related_hosts(host: str, reg: Registry) -> List[str]:
    """Hosts already present that are a parent domain or a subdomain of ``host`` (a note, never a skip)."""
    return sorted(h for h in reg.all_hosts() if h != host and (host.endswith("." + h) or h.endswith("." + host)))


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


def _fetch_problem(exc: Exception, what: str = "feed") -> str:
    if isinstance(exc, MbfcHopError):
        return f"{what}: rimanda a un indirizzo di MBFC, che lo strumento non apre"
    if isinstance(exc, UnsafeURLError):
        return f"{what} rifiutato: indirizzo non pubblico o non http(s)"
    cause = exc.__cause__
    if isinstance(cause, httpx.HTTPStatusError):
        if cause.response.is_redirect:  # a redirect ends as an error only when it names no target
            return f"{what}: risposta di reindirizzamento senza indirizzo di destinazione"
        return f"{what}: risposta HTTP {cause.response.status_code}"
    if isinstance(cause, httpx.TimeoutException):
        return f"{what}: tempo scaduto"
    if isinstance(cause, httpx.HTTPError):
        return f"{what}: connessione non riuscita ({type(cause).__name__})"
    if isinstance(cause, httpx.InvalidURL):
        return f"{what}: errore (InvalidURL)"
    if isinstance(exc, ValueError) and str(exc).startswith("feed exceeds"):
        return f"{what}: risposta troppo grande"
    if isinstance(exc, ValueError) and "redirects" in str(exc):
        return f"{what}: troppi reindirizzamenti"
    return f"{what}: errore ({type(exc).__name__})"


def discover_feed(site_url: str, fetch: Fetch) -> Tuple[Optional[str], str]:
    """Find a feed advertised on the homepage. Returns (feed_url or None, why not).

    The "why not" starts with ``feed non trovato`` when the homepage was read
    but lists no usable feed, and with ``feed non scaricabile`` when the
    homepage itself could not be fetched.

    A link is ignored when its address still holds a control character or a
    line separator. Not every such character gets that far: ``urljoin`` strips
    a raw line feed, carriage return or tab, and the HTML parser drops or
    replaces some character references, so the cleaned address is the one
    checked and, if it is acceptable, used. What is written is always one
    readable line.
    """
    try:
        html = fetch(site_url)
    except Exception as exc:  # any fetch failure is a per-row outcome, never a crash
        return None, f"feed non scaricabile (rss_url vuoto e {_fetch_problem(exc, 'homepage')})"
    finder = _FeedLinkFinder()
    try:
        finder.feed(html)
    except Exception:  # a broken page just means "no feed found"
        pass
    for href in finder.hrefs:
        url = urljoin(site_url, href)
        # The href is written by the site: same character rule as the hand-filled columns.
        if _is_http_url(url) and not _is_mbfc(host_key(url)) and not _CONTROL_RE.search(url):
            return url, ""
    return None, (
        "feed non trovato (rss_url vuoto e la homepage non ne indica uno): "
        "scrivi tu l'indirizzo del feed in rss_url e rilancia"
    )


def _parse_problem(exc: ValueError) -> str:
    msg = str(exc)
    if "DTD" in msg:
        return "il documento contiene una DTD, che il raccoglitore rifiuta"
    if msg.startswith("not well-formed XML"):
        return "non è XML valido: probabilmente è una pagina web, non un feed"
    if msg.startswith("no <item>/<entry>"):
        return "non contiene nessun articolo (<item> o <entry>)"
    return "non è un feed RSS/Atom valido"


def check_feed(rss_url: str, fetch: Fetch) -> Tuple[Optional[int], Optional[str]]:
    """Fetch and parse one feed. Returns (item count, None) or (None, skip reason).

    As in the collector, an item counts only if it has a date and a text; only
    the count is returned, no item date is shown, stored or compared.
    """
    try:
        body = fetch(rss_url)
    except Exception as exc:  # any fetch failure is a per-row outcome, never a crash
        return None, f"feed non scaricabile ({_fetch_problem(exc)})"
    try:
        messages = parse_feed(body)
    except ValueError as exc:
        return None, f"feed non interpretabile ({_parse_problem(exc)})"
    if not messages:
        return None, "feed non interpretabile (nessun articolo con data e testo)"
    return len(messages), None


def _shown_domain(c: Candidate) -> str:
    """The domain for the report and the log: the raw cell is never copied there unless it is a hostname."""
    host = host_key(c.get("domain"))
    return host if _HOSTNAME_RE.fullmatch(host) else "(dominio non valido)"


def _evaluate_one(c: Candidate, reg: Registry, fetch: Fetch, today: date) -> Verdict:
    domain = _shown_domain(c)
    problems, label = check_fields(c, today)
    if problems:
        return Verdict(c.line, domain, INVALID, "; ".join(problems))
    assert label is not None
    dup = find_duplicate(c, reg, c.get("rss_url"))
    if dup:
        return Verdict(c.line, domain, dup[0], dup[1])

    rss_url = c.get("rss_url")
    notes: List[str] = []
    if not rss_url:
        found, why_not = discover_feed(c.get("site_url"), fetch)
        if not found:
            return Verdict(c.line, domain, SKIPPED, why_not)
        rss_url = found
        notes.append(f"feed trovato nella homepage: {rss_url}")
        dup = find_duplicate(c, reg, rss_url)
        if dup:
            return Verdict(c.line, domain, dup[0], dup[1])

    items, problem = check_feed(rss_url, fetch)
    if problem:
        return Verdict(c.line, domain, SKIPPED, problem)

    related = related_hosts(domain, reg)
    if related:
        notes.append(
            f"nota: già presente un dominio collegato ({', '.join(related)}): controlla che non sia la stessa fonte"
        )
    rating = ALLOWED_LABELS[label]
    record = {
        "source_id": _source_id(c),
        "source_type": c.get("source_type").lower() or DEFAULT_SOURCE_TYPE,
        "label": label,
        "url": c.get("site_url"),
        "rss": rss_url,
    }
    return Verdict(
        c.line,
        domain,
        ADDABLE,
        "; ".join(notes),
        items=items,
        rating=rating,
        label=label,
        labels_record=record,
        provenance_row=(domain, rating, c.get("mbfc_url"), c.get("retrieved")),
    )


def evaluate(candidates: Iterable[Candidate], reg: Registry, fetch: Fetch, today: date) -> List[Verdict]:
    """Decide each candidate, in file order. Accepted rows are remembered, so a later repeat is a duplicate."""
    verdicts: List[Verdict] = []
    for c in candidates:
        try:
            v = _evaluate_one(c, reg, fetch, today)
        except Exception as exc:  # one odd row must not stop the others
            v = Verdict(c.line, _shown_domain(c), INVALID, f"errore inatteso su questa riga ({type(exc).__name__})")
        verdicts.append(v)
        if v.outcome == ADDABLE:
            assert v.labels_record is not None
            reg.pending_hosts[v.domain] = c.line
            reg.pending_ids[v.labels_record["source_id"].lower()] = c.line
            reg.pending_feeds[_feed_key(v.labels_record["rss"])] = c.line
    return verdicts


# ── Append-only, all-or-nothing writing ─────────────────────────────────────
def _line_ending(path: Path, default: str = "\n") -> str:
    if not path.exists():
        return default
    data = path.read_bytes()
    first = data.find(b"\n")
    if first < 0:
        return default
    return "\r\n" if first > 0 and data[first - 1 : first] == b"\r" else "\n"


def _payload(path: Path, lines: List[str], header: Optional[str] = None) -> str:
    """The exact text to append to ``path`` for ``lines``.

    The file keeps its own line ending. If its last line has no line ending,
    one is added first so the new rows start on a line of their own; the
    existing rows are not otherwise touched.
    """
    if not lines:
        return ""
    eol = _line_ending(path)
    data = path.read_bytes() if path.exists() else b""
    lead = ""
    if not data and header is not None:
        lead = header + eol
    elif data and not data.endswith(b"\n"):
        lead = eol
    return lead + "".join(line + eol for line in lines)


def _append(path: Path, text: str) -> None:
    # Unbuffered: bytes left in a buffer by an interruption would reach the file after the undo.
    data = text.encode("utf-8")
    if data:
        with path.open("ab", buffering=0) as f:
            while data:
                data = data[f.write(data) :]
            try:
                os.fsync(f.fileno())  # on disk before the lock can say so, even if the power goes
            except OSError as exc:
                # Some targets cannot sync at all: the write itself succeeded, so go on. Any other error is real.
                if exc.errno not in _NO_SYNC:
                    raise


#: A lock exactly as a finished run leaves it: start, the sources it was adding, the note, nothing else.
_OWN_COMPLETE_LOCK = re.compile(
    re.escape(LOCK_START) + r"[0-9T:+.\-]+; fonti che stava aggiungendo: [^;\n]+" + re.escape(WRITTEN_NOTE)
)

#: errno values of a file that cannot be synced to disk (not a failed write).
_NO_SYNC = frozenset(getattr(errno, name) for name in ("EINVAL", "ENOTSUP", "ENOSYS") if hasattr(errno, name))

#: The lock files this process created, each with the descriptor it keeps open
#: on it: notes are written through the descriptor, so they can never land in a
#: lock that someone deleted and another run created again under the same name.
_held: Dict[Path, int] = {}


def _lock_is_ours(lock: Path) -> bool:
    """Whether the file now at ``lock`` is the one this run created (True for a lock the caller made itself)."""
    fd = _held.get(lock)
    if fd is None:
        return True
    try:
        mine, there = os.fstat(fd), os.lstat(lock)
    except OSError:
        return False
    return (mine.st_dev, mine.st_ino) == (there.st_dev, there.st_ino)


def _add_to_lock(lock: Path, text: str) -> None:
    fd = _held.get(lock)
    if fd is None:  # a lock the caller made itself
        with lock.open("a", encoding="utf-8") as f:
            f.write(text)
        return
    data = text.encode("utf-8")
    while data:
        data = data[os.write(fd, data) :]


def _release(lock: Path) -> None:
    """Remove the lock, but only if it is still the file this run created."""
    ours = _lock_is_ours(lock)
    _close_held(lock)  # first: Windows cannot remove a file that is open
    if ours:
        lock.unlink(missing_ok=True)


def _close_held(lock: Path) -> None:
    fd = _held.get(lock)
    if fd is not None:
        try:
            os.close(fd)
        finally:
            _held.pop(lock, None)


def _note_written(lock: Path) -> None:
    """Say in the lock, while it is still ours, that nothing is left halfway: it may outlive the run."""
    try:
        _add_to_lock(lock, WRITTEN_NOTE)
    except OSError:
        pass  # only a note: without it the usual, more cautious steps are shown


def _csv_line(values: Iterable[str]) -> str:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="").writerow(list(values))
    return buf.getvalue()


@dataclass
class _Write:
    """One planned append."""

    path: Path
    size: Optional[int]  # size before the append; None if the file did not exist
    text: str

    def check_undo(self) -> None:
        """Raise ``InputError`` unless everything after ``size`` is (a part of) our own text."""
        data = self.path.read_bytes() if self.path.exists() else None
        if data is None:
            if self.size is not None:
                raise InputError(f"{self.path} non c'è più")
            return
        size = self.size or 0
        if len(data) < size or not self.text.encode("utf-8").startswith(data[size:]):
            raise InputError(f"{self.path} è stato modificato da un altro programma")

    def undo(self) -> None:
        if self.size is None:
            self.path.unlink(missing_ok=True)
        elif self.path.stat().st_size > self.size:
            with self.path.open("r+b") as f:
                f.truncate(self.size)


def _undo_all(writes: List[_Write]) -> None:
    """Undo every append, or touch nothing: all files are checked before the first one is cut."""
    for w in writes:
        w.check_undo()
    for w in writes:
        w.undo()


class UndoFailed(Exception):
    """The appends failed and could not be undone: the files need a human look."""


def _repair_steps(lock: Path, log_path: Path) -> str:
    try:
        raw = lock.read_bytes()
    except OSError:
        raw = b""
    text = raw.decode("utf-8", errors="replace")
    note = _CONTROL_RE.sub(" ", text).strip()[:500]
    # The note counts only in a lock this command wrote from start to end: a plain file, valid text, begun the
    # usual way, with the sources it was adding and the note once, as the last thing.
    own = _OWN_COMPLETE_LOCK.fullmatch(text) is not None and "\ufffd" not in text
    own = own and lock.is_file() and not lock.is_symlink()
    if own:
        return (
            f"Appunto lasciato dall'applicazione precedente: {note}\n"
            "Quell'applicazione aveva finito: le sue righe sono valide e vanno tenute.\n"
            f"  1. cancella solo {lock}, senza usare git restore;\n"
            "  2. rilancia: le fonti già aggiunte non vengono ripetute."
        )
    d = lock.parent
    files = " ".join(str(d / n) for n in (RATINGS_FILE, PROVENANCE_FILE, LABELS_FILE))
    return (
        (f"Appunto lasciato dall'applicazione interrotta: {note}\n" if note else "")
        + f"  1. guarda che cosa è cambiato: git status {d}   e poi   git diff {d}\n"
        "  2. se non è cambiato nulla, vai al punto 5;\n"
        "  3. se le uniche modifiche sono le righe aggiunte dall'applicazione interrotta, toglile con:\n"
        f"       git restore {files}\n"
        f"     Poi il registro {log_path}: se git status lo segna come modificato, git restore anche su quello; se lo "
        "segna come nuovo (untracked), aprilo e cancellalo solo se contiene soltanto quell'applicazione;\n"
        "  4. se ci sono anche altre modifiche, NON usare git restore: le perderesti. Togli a mano solo le righe "
        "dell'applicazione interrotta, o chiedi aiuto a una sessione di Claude Code;\n"
        f"  5. cancella {lock} e rilancia."
    )


def _lock_message(lock: Path, log_path: Path) -> str:
    return (
        f"esiste il file {lock}: un'altra applicazione è in corso, oppure si è interrotta. Questo comando non "
        "ha toccato nessun file.\nSe è in corso, aspetta che finisca. Se si è interrotta:\n"
        + _repair_steps(lock, log_path)
    )


@contextmanager
def _termination_as_ctrl_c() -> Iterator[None]:
    """Treat a closed terminal or a polite kill like Ctrl-C, so that the appends are undone and the lock released."""

    def stop(signum: int, frame: object) -> None:
        raise KeyboardInterrupt

    previous = {}
    if threading.current_thread() is threading.main_thread():
        for name in ("SIGTERM", "SIGHUP"):  # SIGHUP does not exist on Windows
            number = getattr(signal, name, None)
            # A signal the caller chose to ignore (nohup) stays ignored.
            if number is not None and signal.getsignal(number) is not signal.SIG_IGN:
                previous[number] = signal.signal(number, stop)
    try:
        yield
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)


@contextmanager
def _exclusive(data_dir: Path, log_path: Path) -> Iterator[Path]:
    """Hold the lock file for a whole ``--apply``, from reading the registry to the last append.

    Created exclusively, so a second run is refused. It is left in place if
    the process is killed or if an undo failed: nothing reads it to decide
    what to cut.
    """
    lock = data_dir / LOCK_FILE
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_APPEND, 0o666)
    except FileExistsError:
        raise InputError(_lock_message(lock, log_path)) from None
    recorded = False
    try:
        _held[lock] = fd  # kept open for the whole run: see _held
        recorded = True
        try:
            _add_to_lock(lock, f"{LOCK_START}{datetime.now(timezone.utc).isoformat(timespec='seconds')}")
        except BaseException:
            _release(lock)  # disk full, or interrupted: created, but nothing else was touched
            raise
        try:
            yield lock
        except UndoFailed:
            raise
        except BaseException:
            _release(lock)
            raise
        _release(lock)
    finally:
        _close_held(lock)  # an undo that failed keeps the lock file, not the descriptor
        if not recorded:  # interrupted before it was recorded: nothing else will close it
            os.close(fd)


@dataclass
class Progress:
    """Whether every append is done and will not be undone: decides what to say after an interruption."""

    written: bool = False


def apply(
    verdicts: List[Verdict],
    data_dir: Path,
    log_path: Path,
    today: date,
    lock: Optional[Path] = None,
    progress: Optional[Progress] = None,
) -> int:
    """Append accepted rows to the three data files and every verdict to the log, all or nothing.

    Returns the number of rows added. On any error, also Ctrl-C, the appends
    are undone and the error is re-raised; :class:`UndoFailed` is raised if
    they cannot be (if a file fails the check, none is cut). The caller holds ``lock``.
    ``progress.written`` tells the caller, whatever it then catches, whether
    the rows are on disk.
    """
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
        log_lines.append(_csv_line((today.isoformat(), v.domain, ADDED if v.outcome == ADDABLE else v.outcome, reason)))

    # Last line of defence, whatever the origin of a value: the collector reads
    # labels.jsonl with splitlines(), so one stray separator would make it unreadable.
    for line in ratings + provenance + labels + log_lines:
        if _CONTROL_RE.search(line) or len(line.splitlines()) != 1:
            raise InputError(f"una riga contiene un carattere non ammesso, non scrivo nulla: {ascii(line)[:200]}")

    planned = (
        (data_dir / RATINGS_FILE, ratings, None),
        (data_dir / PROVENANCE_FILE, provenance, None),
        (data_dir / LABELS_FILE, labels, None),
        (log_path, log_lines, ",".join(LOG_COLUMNS)),
    )
    writes = [
        _Write(path.resolve(), path.stat().st_size if path.exists() else None, _payload(path, lines, header))
        for path, lines, header in planned
    ]
    if lock is not None:
        if not _lock_is_ours(lock):
            raise InputError(
                f"il file {lock} è stato tolto o sostituito mentre il comando lavorava: non scrivo nulla. "
                "Controlla che non sia in corso un'altra applicazione, poi rilancia."
            )
        domains = ", ".join(v.domain for v in verdicts if v.outcome == ADDABLE) or "nessuna"
        _add_to_lock(lock, f"; fonti che stava aggiungendo: {domains}")
    progress = progress or Progress()
    try:
        for w in writes:
            _append(w.path, w.text)
        progress.written = True  # last statement: an interruption up to here is undone, a later one is not
    except BaseException as exc:
        try:
            progress.written = False
            _undo_all(writes)
        except BaseException as undo_exc:  # also a second Ctrl-C: keep the lock
            raise UndoFailed(
                f"{type(exc).__name__}: {exc}; annullamento non riuscito: {type(undo_exc).__name__} {undo_exc}"
            ) from exc
        raise
    if lock is not None:
        _note_written(lock)
    for v in verdicts:
        if v.outcome == ADDABLE:
            v.outcome = ADDED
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
    summary = ", ".join(f"{k}: {counts.get(k, 0)}" for k in (first, ALREADY_PRESENT, SKIPPED, INVALID))
    lines.append("")
    lines.append(f"Righe esaminate: {len(verdicts)} — {summary}.")
    lines.append("Il numero di articoli del feed è solo informativo: non decide nulla.")
    if counts.get(INVALID):
        lines.append("Le righe NON VALIDE vanno corrette nel file; poi rilancia.")
    return "\n".join(lines)


def guarded_fetch(url: str, client: httpx.Client) -> str:
    """The collector's guarded fetch, also refusing MBFC at every hop."""
    return fetch_feed(url, client, max_bytes=DEFAULT_MAX_BYTES, on_hop=_refuse_mbfc)


def _default_fetch(timeout: float, user_agent: str) -> Fetch:
    def fetch(url: str) -> str:
        with httpx.Client(timeout=timeout, headers={"User-Agent": user_agent}) as client:
            return guarded_fetch(url, client)

    return fetch


def _error(message: str) -> int:
    print(f"ERRORE: {message}", file=sys.stderr)
    return 2


def _written_anyway(lock: Path, exc: BaseException) -> int:
    """The run stopped after the last append: the rows are there, so do not say they are not."""
    why = "interrotto" if isinstance(exc, KeyboardInterrupt) else f"{type(exc).__name__}: {exc}"
    text = (
        f"Il comando si è fermato ({why}) quando aveva già finito di scrivere: le righe nuove e quelle del "
        "registro sono state scritte per intero. Non serve rilanciare; se lo fai, non si creano doppioni."
    )
    if os.path.lexists(lock):
        text += f"\nÈ rimasto il file {lock}: se nessun altro comando è in corso, cancellalo senza usare git restore."
    try:
        print(text)
        sys.stdout.flush()
    except OSError:
        # Nobody is reading the output (a closed pipe, a full disk): the rows are written all the same.
        _silence_stdout()
        try:
            print(text, file=sys.stderr)
        except OSError:
            pass
    return 0


def _silence_stdout() -> None:
    """Point stdout at nothing, so the interpreter does not fail again when it flushes it on exit."""
    if sys.stdout is not sys.__stdout__:
        return  # a stream the calling program put there: leave its file alone
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        os.close(devnull)
    except (OSError, ValueError, AttributeError):
        pass  # no real file behind stdout (a test, an embedding program): nothing to redirect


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

    if not args.candidates.is_file():
        return _error(f"non trovo il file delle candidate {args.candidates}. Parti dal modello {TEMPLATE}.")
    for name in (RATINGS_FILE, PROVENANCE_FILE, LABELS_FILE):
        if not (args.data_dir / name).is_file():
            return _error(f"non trovo {args.data_dir / name}: lancia il comando dalla cartella del repository.")
    today = today or datetime.now(timezone.utc).date()
    fetch = fetch or _default_fetch(args.timeout, args.user_agent)
    log_path = args.log or (args.data_dir / LOG_FILE)
    lock = args.data_dir / LOCK_FILE
    progress = Progress()

    def check() -> List[Verdict]:
        candidates = read_candidates(args.candidates)
        return evaluate(candidates, load_registry(args.data_dir), fetch, today)

    try:
        if not args.apply:
            if os.path.lexists(lock):  # also a dangling symlink, which --apply refuses too
                raise InputError(_lock_message(lock, log_path))
            print(render(check(), applied=False))
            print(
                "\nPROVA: nessun file è stato modificato. Per scrivere le righe aggiungibili, rilanciare con --apply."
            )
            return 0
        with _termination_as_ctrl_c(), _exclusive(args.data_dir, log_path) as held:
            verdicts = check()
            n = apply(verdicts, args.data_dir, log_path, today, held, progress)
        print(render(verdicts, applied=True))
        print(f"\nAPPLICATO: {n} fonte/i aggiunta/e in {RATINGS_FILE}, {PROVENANCE_FILE} e {LABELS_FILE}.")
        print(f"Registro aggiornato: {log_path} (data {today.isoformat()}, una riga per candidata).")
        if today > JANUARY_DATA_CUTOFF:
            print(
                f"Le fonti aggiunte oggi sono successive al {JANUARY_DATA_CUTOFF.isoformat()}: "
                "non entrano nel giudizio di gennaio 2027."
            )
        # Now, not when the interpreter exits: a report that cannot be delivered must be handled here.
        if sys.stdout is not None:  # None when the caller closed it (`>&-`): then there is nothing to deliver
            sys.stdout.flush()
        return 0
    except InputError as exc:
        return _error(str(exc))
    except UndoFailed as exc:
        return _error(
            f"scrittura non riuscita, e i file NON sono tornati come prima ({exc}). Che cosa fare:\n"
            + _repair_steps(lock, log_path)
        )
    except UnicodeDecodeError:
        return _error(f"un file in {args.data_dir} non è in UTF-8. Ripristinalo (git checkout) prima di continuare.")
    except OSError as exc:
        if progress.written:
            return _written_anyway(lock, exc)
        return _error(
            f"non riesco a leggere o scrivere un file ({type(exc).__name__}: {exc}). Le righe nuove non sono state "
            "aggiunte. Controlla che i file non siano aperti in Excel o in un altro programma, poi rilancia."
        )
    except KeyboardInterrupt as exc:
        if progress.written:
            return _written_anyway(lock, exc)
        return _error("interrotto. Le righe nuove non sono state aggiunte.")


if __name__ == "__main__":
    sys.exit(main())
