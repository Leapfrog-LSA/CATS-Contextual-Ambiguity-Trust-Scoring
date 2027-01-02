"""RSS/Atom collector: attach message histories to a distant-supervision label registry.

:mod:`cats.calibration.label_from_ratings` produces the *labels* half of a
calibration dataset — one ``{source_id, source_type, label, url, rss}`` record
per rated source. This module fills in the other half: it fetches each source's
``rss`` feed, extracts timestamped entries, and emits *labelled sources*
(``{..., "messages": [...]}``) ready for :mod:`cats.calibration.split` and
:mod:`cats.calibration.build_dataset`.

Feed handling
-------------
* RSS 2.0, RSS 1.0 (RDF) and Atom are supported; namespaces are matched by
  local name so ``dc:date`` etc. work without registration.
* Each entry becomes ``{"timestamp": <ISO-8601 UTC>, "text": title [+ summary]}``.
  HTML markup in titles/summaries is stripped; entries without a parseable
  date or any text are dropped (the pipeline normaliser would reject them).
* ``metadata`` records, when the feed provides them, fields that no signal
  reads today. They are kept so that a later, separately validated
  transparency check (see ``docs/newsguard_criteria_comparison_2026-11.md``)
  has a history to work on: a feed only exposes its recent window, so
  anything not stored now is lost.

  - ``link``: the entry URL.
  - ``title_len``: length of the title. The title is always the first
    ``title_len`` characters of ``text``, so it is not stored twice.
  - ``authors``: pseudonymous author IDs, never names (data minimisation).
    Each is the first 16 hex digits of SHA-256 over the normalised byline
    (:func:`author_id`). The hash is unsalted on purpose, so a later study can
    still recognise generic bylines ("Redazione", "Staff") by hashing them.
  - ``categories``: the entry's ``<category>`` labels (section or tag
    names), HTML stripped, deduplicated, capped.
* Defensive parsing: responses are capped at ``--max-bytes`` and documents
  carrying a DTD (``<!DOCTYPE``) are rejected outright.

Sources whose feed fails (missing ``rss``, HTTP error, unparseable XML, fewer
than ``--min-messages`` usable entries) are skipped with a diagnostic — the
output only contains sources that ``build_dataset`` can actually use.

A 403 falls back to ``curl`` before giving up. Some WAFs (found 2026-08-25 on
al-monitor.com, hrw.org, rnz.co.nz) block by TLS/HTTP client fingerprint, not
by IP or User-Agent string: httpx gets a 403 with the exact same headers curl
sends and gets a clean 200 with. The fallback is silently skipped if ``curl``
isn't on ``PATH``, and any curl failure re-raises the original httpx error
rather than inventing a new one.

Writing to an existing ``--out``
--------------------------------
A second run against a path that already holds a snapshot **merges** into it
(via :func:`cats.calibration.merge_snapshots.merge_records`) rather than
truncating it. Snapshots are usually written to a dated filename, so two runs
on the same day used to collide, and the second silently replaced the first —
losing every source the first run reached but the second could not. That is
irrecoverable: a feed exposes only its recent window, so what the earlier run
saw cannot be fetched again. It happened on 2026-08-01, costing one source.

Merging keeps both: messages are unioned and deduplicated on
``(timestamp, text)``, the fresh run supplies metadata, and sources present in
only one of the two are retained. Pass ``--overwrite`` to get the old
truncating behaviour deliberately.

Usage::

    python -m cats.calibration.collect_rss \\
        --labels labels.jsonl --out labelled_sources.jsonl

Then::

    python -m cats.calibration.split --input labelled_sources.jsonl --holdout-fraction 0.2
"""

from __future__ import annotations

import argparse
import codecs
import hashlib
import json
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple
from xml.etree import ElementTree

import httpx
import structlog

from cats.calibration.merge_snapshots import merge_records
from cats.core.url_guard import UnsafeURLError, check_url

logger = structlog.get_logger()

DEFAULT_MIN_MESSAGES = 3
DEFAULT_MAX_MESSAGES = 200
DEFAULT_TIMEOUT = 15.0
DEFAULT_WORKERS = 8
DEFAULT_MAX_BYTES = 5 * 1024 * 1024
MAX_REDIRECTS = 5
DEFAULT_USER_AGENT = "CATS-calibration-collector/1.0 (+https://github.com/Leapfrog-LSA)"

HopCheck = Callable[[str], None]

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_EMAIL_RE = re.compile(r"\S+@\S+")
_PAREN_NAME_RE = re.compile(r"\(([^()]+)\)")
_XML_ENCODING_RE = re.compile(rb"<\?xml\s[^>]*?\bencoding\s*=\s*[\"']([A-Za-z][\w.-]*)[\"']")
# BOM -> codec; both codecs strip the BOM while decoding.
_BOMS = ((codecs.BOM_UTF8, "utf-8-sig"), (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16"))

MAX_AUTHORS = 10
MAX_CATEGORIES = 20
MAX_CATEGORY_CHARS = 100


# ── Entry extraction ────────────────────────────────────────────────────────
def strip_html(raw: str) -> str:
    """Drop markup and collapse whitespace: feed titles/summaries often carry HTML."""
    # unescape first: RSS descriptions usually carry HTML as &lt;p&gt;…&lt;/p&gt;
    return _WS_RE.sub(" ", _TAG_RE.sub(" ", unescape(raw or ""))).strip()


def parse_timestamp(raw: str) -> Optional[str]:
    """RFC 822 (RSS) or ISO-8601 (Atom/dc) date → ISO-8601 UTC string; ``None`` if neither."""
    raw = (raw or "").strip()
    if not raw:
        return None
    dt: Optional[datetime] = None
    try:
        dt = parsedate_to_datetime(raw)
    except (ValueError, TypeError):
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    try:
        dt = dt.astimezone(timezone.utc)
    except OverflowError:  # year 1 or 9999 pushed out of range by its offset
        return None
    return dt.isoformat().replace("+00:00", "Z")


def _localname(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def author_id(byline: str) -> Optional[str]:
    """Pseudonymous ID for a byline: 16 hex digits of SHA-256 of its normalised form.

    The byline is HTML-stripped, reduced to the name in an RSS
    ``"email (Name)"`` value, stripped of e-mail addresses, case-folded and
    whitespace-collapsed. Returns ``None`` when nothing is left.
    """
    text = strip_html(byline)
    paren = _PAREN_NAME_RE.search(text)
    if paren and _EMAIL_RE.search(text):
        text = paren.group(1)
    text = _WS_RE.sub(" ", _EMAIL_RE.sub(" ", text)).strip().casefold()
    if not text:
        return None
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _entry_authors(entry: ElementTree.Element) -> List[str]:
    """Author IDs from ``dc:creator``, RSS ``<author>`` and Atom ``<author><name>``, in order."""
    ids: List[str] = []
    for child in entry:
        if _localname(child.tag) not in ("creator", "author"):
            continue
        names = [g.text or "" for g in child if _localname(g.tag) == "name"]  # Atom
        for raw in names or [child.text or ""]:
            aid = author_id(raw)
            if aid and aid not in ids and len(ids) < MAX_AUTHORS:
                ids.append(aid)
    return ids


def _entry_categories(entry: ElementTree.Element) -> List[str]:
    """``<category>`` labels: RSS element text or Atom ``term``/``label`` attribute."""
    labels: List[str] = []
    for child in entry:
        if _localname(child.tag) != "category":
            continue
        raw = child.text or child.get("label") or child.get("term") or ""
        label = strip_html(raw)[:MAX_CATEGORY_CHARS]
        if label and label not in labels and len(labels) < MAX_CATEGORIES:
            labels.append(label)
    return labels


def _entry_fields(entry: ElementTree.Element) -> Dict[str, str]:
    """First non-empty text per child local name (namespace-agnostic), lowercased keys."""
    fields: Dict[str, str] = {}
    for child in entry:
        name = _localname(child.tag)
        text = (child.text or "").strip()
        if name == "link" and not text:  # Atom: <link href="..."/>
            text = (child.get("href") or "").strip()
        if text and name not in fields:
            fields[name] = text
    return fields


def parse_feed(xml_text: str) -> List[dict]:
    """Extract ``{"timestamp", "text", "metadata"}`` messages from an RSS/Atom document.

    Raises ``ValueError`` for documents that are not well-formed XML, carry a
    DTD, or contain no ``<item>``/``<entry>`` elements.
    """
    if "<!DOCTYPE" in xml_text[:4096].upper():
        raise ValueError("feed carries a DTD; refusing to parse")
    try:
        root = ElementTree.fromstring(xml_text)
    except ElementTree.ParseError as exc:
        raise ValueError(f"not well-formed XML: {exc}") from exc

    entries = [el for el in root.iter() if _localname(el.tag) in ("item", "entry")]
    if not entries:
        raise ValueError("no <item>/<entry> elements found")

    messages: List[dict] = []
    for entry in entries:
        f = _entry_fields(entry)
        # RSS: pubDate | dc:date; Atom: published | updated
        ts = None
        for key in ("pubdate", "published", "date", "updated"):
            if key in f:
                ts = parse_timestamp(f[key])
                if ts:
                    break
        title = strip_html(f.get("title", ""))
        title_len = len(title)
        summary = strip_html(f.get("description") or f.get("summary") or f.get("content") or "")
        if summary and title and summary.lower().startswith(title.lower()):
            title = ""  # some feeds repeat the title inside the description
        text = ". ".join(part for part in (title, summary) if part)
        if not ts or not text:
            continue
        msg: dict = {"timestamp": ts, "text": text}
        metadata: dict = {}
        link = f.get("link")
        if link:
            metadata["link"] = link
        if title_len:
            # The title is the first title_len characters of text either way:
            # "title. summary", the title alone, or a summary that starts with it.
            metadata["title_len"] = title_len
        authors = _entry_authors(entry)
        if authors:
            metadata["authors"] = authors
        categories = _entry_categories(entry)
        if categories:
            metadata["categories"] = categories
        if metadata:
            msg["metadata"] = metadata
        messages.append(msg)
    return messages


# ── Fetching ────────────────────────────────────────────────────────────────
def _decode_body(body: bytes, header_charset: Optional[str]) -> str:
    """Decode a feed: HTTP charset, else BOM, else XML prolog, else utf-8.

    A declared encoding Python cannot decode with is skipped, never an error.
    """
    bom = next((codec for mark, codec in _BOMS if body.startswith(mark)), None)
    match = _XML_ENCODING_RE.match(body)
    prolog = match.group(1).decode("ascii") if match else None
    # A prolog readable as ASCII bytes cannot really be UTF-16 or UTF-32.
    if prolog and prolog.lower().startswith(("utf-16", "utf_16", "utf16", "utf-32", "utf_32", "utf32")):
        prolog = None
    for encoding in (header_charset, bom, prolog):
        if encoding:
            try:
                return body.decode(encoding, errors="replace")
            except (LookupError, ValueError):  # unknown name, or not a text encoding
                continue
    return body.decode("utf-8", errors="replace")


def _fetch_via_curl(
    url: str, client: httpx.Client, max_bytes: int, allow_private: bool = False, on_hop: Optional[HopCheck] = None
) -> Optional[str]:
    """Retry a 403 via ``curl``, whose client fingerprint some WAFs let through.

    Redirects are followed one hop at a time, each target going through
    :func:`check_url` before curl requests it (threat model T9) — curl's own
    ``-L`` would follow them unchecked.

    Never raises: returns ``None`` on any failure (curl missing, non-zero exit,
    empty body, oversize, refused redirect, too many redirects) so the caller
    falls back to the original httpx error instead of a new, less informative
    one.
    """
    curl = shutil.which("curl")
    if curl is None:
        return None
    timeout_s = client.timeout.read or DEFAULT_TIMEOUT
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        try:
            # ASCII host, as httpx sends it: curl must not apply its own IDNA mapping.
            current = str(httpx.URL(current))
            if on_hop is not None:
                on_hop(current)
            check_url(current, allow_private=allow_private)
        except httpx.InvalidURL:
            return None
        except UnsafeURLError as exc:
            logger.warning("collect_rss_curl_redirect_refused", url=current, reason=str(exc))
            return None
        try:
            proc = subprocess.run(
                # --fail: without it, curl exits 0 on a 4xx/5xx and prints the
                # error page as if it were the body. --max-filesize stops a
                # declared-oversize body early; the length check below covers
                # one that does not declare its size. The status and redirect
                # target go to stderr so they never mix with the body.
                [
                    curl,
                    "-q",  # ignore .curlrc (it can turn on -L); only honoured as the first argument
                    "--globoff",  # no {} or [] expansion: request exactly the URL that was checked
                    "-s",
                    "--fail",
                    "--proto",
                    "=http,https",
                    "--max-filesize",
                    str(max_bytes),
                    "-A",
                    client.headers.get("user-agent", ""),
                    "--max-time",
                    str(int(timeout_s)),
                    "-w",
                    "%{stderr}%{http_code} %{redirect_url}\n%{content_type}",
                    current,
                ],
                capture_output=True,
                timeout=timeout_s + 5,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if proc.returncode != 0:
            return None
        written, _, content_type = proc.stderr.partition(b"\n")
        status, _, location = written.decode("utf-8", errors="replace").strip().partition(" ")
        if status.startswith("3") and location:
            current = location
            continue
        if not proc.stdout or len(proc.stdout) > max_bytes:
            return None
        # Let httpx parse the charset, as it does for its own responses.
        headers = {b"content-type": content_type.strip()}
        return _decode_body(proc.stdout, httpx.Response(200, headers=headers).charset_encoding)
    return None


def _get_capped(
    url: str, client: httpx.Client, max_bytes: int, allow_private: bool, on_hop: Optional[HopCheck] = None
) -> str:
    """GET ``url`` following redirects by hand, checking every hop, reading at most ``max_bytes``.

    Redirects are followed here rather than by the client so that each target
    goes through :func:`check_url` (threat model T9). The body is streamed and
    the read stops as soon as it passes ``max_bytes``, so an endless or huge
    response is never held in memory whole.
    """
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        if on_hop is not None:
            on_hop(current)
        check_url(current, allow_private=allow_private)
        with client.stream("GET", current, follow_redirects=False) as resp:
            # Without a Location header there is nowhere to go: raise_for_status
            # below reports the 3xx as an HTTP error.
            if resp.has_redirect_location:
                current = str(resp.url.join(resp.headers["location"]))
                continue
            resp.raise_for_status()
            chunks: List[bytes] = []
            total = 0
            for chunk in resp.iter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError(f"feed exceeds {max_bytes} bytes")
                chunks.append(chunk)
            return _decode_body(b"".join(chunks), resp.charset_encoding)
    raise ValueError(f"fetch failed: more than {MAX_REDIRECTS} redirects from {url}")


def fetch_feed(
    url: str,
    client: httpx.Client,
    max_bytes: int = DEFAULT_MAX_BYTES,
    allow_private: bool = False,
    on_hop: Optional[HopCheck] = None,
) -> str:
    """GET one feed and return its body.

    Raises :class:`~cats.core.url_guard.UnsafeURLError` (a ``ValueError``) if
    the URL or any redirect hop targets a non-public address, and
    ``ValueError`` on an invalid URL, an HTTP error, an oversize body or too many redirects.
    ``allow_private=True`` lifts the address check for deliberate local use.
    ``on_hop``, if given, is called with the URL and with each redirect target
    before its host is resolved or requested; it refuses one by raising ``UnsafeURLError``.
    """
    try:
        return _get_capped(url, client, max_bytes, allow_private, on_hop)
    except UnsafeURLError:
        raise
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 403:
            # The 403 came from the last hop, which check_url already passed.
            fallback = _fetch_via_curl(str(exc.request.url), client, max_bytes, allow_private, on_hop)
            if fallback is not None:
                logger.info("collect_rss_curl_fallback_used", url=url)
                return fallback
        raise ValueError(f"fetch failed: {exc}") from exc
    except (httpx.HTTPError, httpx.InvalidURL) as exc:  # InvalidURL is not an HTTPError
        raise ValueError(f"fetch failed: {exc}") from exc


# ── Attaching messages to the registry ──────────────────────────────────────
@dataclass
class CollectStats:
    total_sources: int = 0
    collected: int = 0
    no_feed: int = 0
    feed_error: int = 0  # fetch or parse failure
    too_few_messages: int = 0
    total_messages: int = 0
    by_source_type: Dict[str, int] = field(default_factory=dict)


def attach_messages(
    registry: List[dict],
    fetch: Callable[[str], List[dict]],
    min_messages: int = DEFAULT_MIN_MESSAGES,
    max_messages: int = DEFAULT_MAX_MESSAGES,
    since: Optional[str] = None,
    workers: int = DEFAULT_WORKERS,
) -> Tuple[List[dict], CollectStats]:
    """Fetch every registry entry's feed and emit labelled-source records.

    ``fetch`` maps a feed URL to a message list (fetch+parse), raising
    ``ValueError`` on failure — injected so tests and alternative collectors
    can bypass the network. Feeds are fetched concurrently but results keep
    the registry order, so runs are reproducible.
    """
    stats = CollectStats(total_sources=len(registry))
    with_feed = [(i, rec) for i, rec in enumerate(registry) if (rec.get("rss") or "").strip()]
    stats.no_feed = len(registry) - len(with_feed)

    def _one(rec: dict) -> List[dict]:
        return fetch(str(rec["rss"]).strip())

    results: List[Optional[List[dict]]] = [None] * len(with_feed)
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(_one, rec) for _, rec in with_feed]
        for slot, ((_, rec), fut) in enumerate(zip(with_feed, futures)):
            sid = rec.get("source_id", rec.get("rss"))
            try:
                results[slot] = fut.result()
            except ValueError as exc:
                logger.warning("collect_rss_feed_error", source=sid, error=str(exc))
                stats.feed_error += 1

    records: List[dict] = []
    for (_, rec), messages in zip(with_feed, results):
        if messages is None:
            continue
        if since:
            messages = [m for m in messages if m["timestamp"] >= since]
        messages.sort(key=lambda m: m["timestamp"])
        messages = messages[-max_messages:]
        if len(messages) < min_messages:
            sid = rec.get("source_id", rec.get("rss"))
            logger.warning("collect_rss_too_few_messages", source=sid, messages=len(messages))
            stats.too_few_messages += 1
            continue
        out = dict(rec)
        out["messages"] = messages
        records.append(out)
        stats.collected += 1
        stats.total_messages += len(messages)
        st = str(rec.get("source_type") or "default")
        stats.by_source_type[st] = stats.by_source_type.get(st, 0) + 1
    return records, stats


# ── CLI ─────────────────────────────────────────────────────────────────────
def _read_jsonl(path: Path) -> List[dict]:
    raw = path.read_text(encoding="utf-8").strip()
    return [json.loads(line) for line in raw.splitlines() if line.strip()] if raw else []


def _write_jsonl(records: List[dict], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m cats.calibration.collect_rss",
        description="Fetch each labelled source's RSS/Atom feed and attach its messages.",
    )
    parser.add_argument("--labels", required=True, type=Path, help="label registry (.jsonl from label_from_ratings)")
    parser.add_argument("--out", required=True, type=Path, help="output labelled sources (.jsonl)")
    parser.add_argument(
        "--min-messages",
        type=int,
        default=DEFAULT_MIN_MESSAGES,
        help=f"skip sources with fewer usable entries (default: {DEFAULT_MIN_MESSAGES})",
    )
    parser.add_argument(
        "--max-messages",
        type=int,
        default=DEFAULT_MAX_MESSAGES,
        help=f"keep at most the N most recent entries per source (default: {DEFAULT_MAX_MESSAGES})",
    )
    parser.add_argument("--since", default=None, help="drop entries older than this ISO-8601 UTC instant")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="per-feed HTTP timeout in seconds")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS, help="concurrent feed fetches")
    parser.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES, help="reject feeds larger than this")
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT, help="User-Agent header for feed requests")
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="replace an existing --out instead of merging into it (discards what this run could not re-fetch)",
    )
    args = parser.parse_args(argv)

    if not args.labels.exists():
        parser.error(f"labels file not found: {args.labels}")
    since = None
    if args.since:
        since = parse_timestamp(args.since)
        if since is None:
            parser.error(f"--since is not a parseable date: {args.since}")

    registry = _read_jsonl(args.labels)
    if not registry:
        parser.error(f"no records found in {args.labels}")

    with httpx.Client(
        timeout=args.timeout,
        follow_redirects=False,  # fetch_feed follows redirects itself, checking each hop (T9)
        headers={"User-Agent": args.user_agent},
    ) as client:

        def fetch(url: str) -> List[dict]:
            return parse_feed(fetch_feed(url, client, max_bytes=args.max_bytes))

        records, stats = attach_messages(
            registry,
            fetch,
            min_messages=args.min_messages,
            max_messages=args.max_messages,
            since=since,
            workers=args.workers,
        )

    if not records:
        print("No sources yielded enough messages; nothing written.")
        print(f"  registry: {stats.total_sources}, no feed: {stats.no_feed}, feed errors: {stats.feed_error}")
        return 1

    written = records
    merged: Optional[Tuple[int, int, List[str]]] = None
    if args.out.exists() and not args.overwrite:
        try:
            previous = _read_jsonl(args.out)
        except (OSError, json.JSONDecodeError) as exc:
            # Refuse to destroy a snapshot we cannot read, but do not throw away
            # this run either — its feed window is equally unrecoverable.
            salvage = args.out.with_suffix(args.out.suffix + ".partial")
            _write_jsonl(records, salvage)
            print(f"Existing {args.out} could not be read ({exc}); it was left untouched.")
            print(f"  This run was written to {salvage} instead — merge or discard it by hand.")
            print("  Re-run with --overwrite to replace the unreadable file deliberately.")
            return 1
        if previous:
            fetched_ids = {str(r.get("source_id") or "") for r in records}
            carried = sorted(
                sid for sid in (str(r.get("source_id") or "") for r in previous) if sid and sid not in fetched_ids
            )
            written, total_messages, duplicates = merge_records([previous, records])
            merged = (total_messages, duplicates, carried)

    _write_jsonl(written, args.out)
    print(f"Wrote {stats.collected} labelled source(s) with messages to {args.out}")
    if merged is not None:
        total_messages, duplicates, carried = merged
        print(
            f"  merged into the snapshot already at that path: {len(written)} source(s), "
            f"{total_messages} message(s) now on disk ({duplicates} duplicate(s) skipped)"
        )
        if carried:
            shown = ", ".join(carried[:5]) + (" …" if len(carried) > 5 else "")
            print(f"  kept {len(carried)} source(s) the earlier snapshot reached and this run did not: {shown}")
    print(
        f"  registry {stats.total_sources}: no feed {stats.no_feed}, feed errors {stats.feed_error}, "
        f"too few messages {stats.too_few_messages}"
    )
    print(f"  {stats.total_messages} message(s) total")
    print("  source_type distribution:")
    for st, n in sorted(stats.by_source_type.items()):
        print(f"    {st:12s} {n}")
    print(
        "\nNext: temporal split, then build the dataset:\n"
        f"  python -m cats.calibration.split --input {args.out} --holdout-fraction 0.2"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
