"""Zero-infrastructure scoring: the CATS signal pipeline as a library call.

The full CATS deployment (FastAPI + PostgreSQL + Redis) exists for audited,
GDPR-compliant production use. For research, notebooks and quick evaluation
none of that is needed — the four signals and the aggregation are pure
computation. This module exposes them directly:

    from cats.lite import score

    result = score(
        [
            {"timestamp": "2026-01-01T08:00:00Z", "text": "Il governo annuncia un piano."},
            {"timestamp": "2026-01-01T09:00:00Z", "text": "I sindacati commentano il piano."},
            {"timestamp": "2026-01-02T10:00:00Z", "text": "Il parlamento discute il piano."},
        ],
        source_type="news",
    )
    print(result["trust_score"], result["band"])

No database, no Redis, no API keys. The runtime settings that normally come
from the environment (``COHERENCE_BACKEND``, ``CATS_WEIGHTS_FILE``, …) are
still honoured when set; the infrastructure-only settings (database, Redis,
audit encryption) are defaulted to inert placeholders because nothing in this
path touches them.

Same caveats as the API: scores are ordinal (WP 4.3), the default NLP is
Italian-optimised (WP 4.1) and, without ``init_nlp``/the spaCy model,
NER coherence degrades to a neutral zero-confidence value.

For a source you only have a URL for, ``score_feed(url)`` fetches its
RSS/Atom feed (with autodiscovery) and calls ``score`` for you.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from typing import Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

# The signal/scoring modules read ``cats.core.config.settings`` at import time,
# which fails fast when the deployment-only variables are missing — correct for
# the API, pointless for pure scoring. Default them (only if unset) to inert
# placeholders *before* those imports. Real values from the environment always
# win because setdefault never overrides.
_LITE_ENV_DEFAULTS = {
    "CATS_API_KEY": "lite-mode-unused",
    "DATABASE_URL": "postgresql+asyncpg://lite:lite@localhost:1/unused",
    "REDIS_URL": "redis://localhost:1/0",
    "AUDIT_ENCRYPTION_KEY": "bGl0ZS1tb2RlLXBsYWNlaG9sZGVyLW5vdC1hLWtleT0=",
}
for _k, _v in _LITE_ENV_DEFAULTS.items():
    os.environ.setdefault(_k, _v)

import httpx  # noqa: E402
import structlog  # noqa: E402

from cats.calibration.collect_rss import DEFAULT_USER_AGENT, fetch_feed, parse_feed  # noqa: E402

# UnsafeURLError is re-exported: score_feed raises it and callers catch it from here.
from cats.core.url_guard import UnsafeURLError  # noqa: E402,F401
from cats.pipeline.language import detect_language  # noqa: E402
from cats.pipeline.normalizer import normalize_messages  # noqa: E402
from cats.scoring.engine import (  # noqa: E402
    aggregate_score,
    apply_domain_penalty,
    coherence_backend_status,
    degraded_signals,
    determine_band,
    evidence_summary,
    requires_human_review,
)
from cats.scoring.explainer import generate_explanation  # noqa: E402
from cats.scoring.weights import DEFAULT_WEIGHTS, get_dynamic_weights  # noqa: E402
from cats.signals import coherence  # noqa: E402
from cats.signals.coherence import compute_coherence  # noqa: E402
from cats.signals.domain_provenance import compute_domain_provenance, popularity_table_status  # noqa: E402
from cats.signals.gaming import compute_gaming  # noqa: E402
from cats.signals.silence import compute_silence, silence_observable  # noqa: E402
from cats.signals.types import SignalResult  # noqa: E402
from cats.signals.volatility import compute_volatility  # noqa: E402

logger = structlog.get_logger()

_nlp_attempted = False

_DEGRADED_WARNING = (
    "Some signals were not measured and entered the score at a neutral value, so the score "
    "and band are not comparable with a full install. For coherence, install the Italian "
    "spaCy model: python -m spacy download it_core_news_lg"
)

_COHERENCE_BACKEND_WARNING = (
    "COHERENCE_BACKEND=sbert is configured but coherence was measured with NER (SBERT unavailable "
    "or failed), so the score is not comparable with an SBERT install. Fix: "
    "pip install -r requirements-sbert.txt"
)

_WELL_KNOWN_FEED_PATHS = ("/feed", "/rss", "/feed.xml", "/rss.xml", "/atom.xml", "/index.xml", "/rss/")

# A well-known path that answers with HTML is often a feed directory ("RSS"
# page listing every section feed, main feed first). Its <a href> links that
# look like feeds are tried in page order, at most this many per page.
_MAX_INDEX_LINKS = 5
_FEED_LINK_SUFFIXES = (".xml", ".rss", ".atom")
_FEED_LINK_SEGMENTS = ("rss", "feed", "atom")


class FeedNotFoundError(ValueError):
    """Raised by :func:`score_feed` when no RSS/Atom feed could be discovered for a URL."""


class FeedFetchError(ValueError):
    """Raised by :func:`score_feed` when the source (and every candidate feed path) was unreachable."""


class _FeedLinkParser(HTMLParser):
    """Collects ``<link rel="alternate" type="application/{rss,atom}+xml" href=...>`` targets,
    and every ``<a href=...>`` target (for feed index pages)."""

    def __init__(self) -> None:
        super().__init__()
        self.feed_links: List[str] = []
        self.anchor_links: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        tag = tag.lower()
        attrs_d = {k.lower(): (v or "") for k, v in attrs}
        if tag == "a":
            if attrs_d.get("href"):
                self.anchor_links.append(attrs_d["href"])
            return
        if tag != "link":
            return
        rel = attrs_d.get("rel", "").lower().split()
        type_ = attrs_d.get("type", "").lower()
        href = attrs_d.get("href", "")
        if "alternate" in rel and type_ in ("application/rss+xml", "application/atom+xml") and href:
            self.feed_links.append(href)


def _parse_links(html_text: str) -> _FeedLinkParser:
    parser = _FeedLinkParser()
    try:
        parser.feed(html_text)
    except Exception:  # malformed HTML must degrade, not crash discovery
        return _FeedLinkParser()
    return parser


def _discover_feed_links(html_text: str) -> List[str]:
    return _parse_links(html_text).feed_links


def _discover_index_links(html_text: str) -> List[str]:
    """Feed-looking ``<a href>`` targets of a feed index page, in page order, de-duplicated."""
    links = []
    for href in _parse_links(html_text).anchor_links:
        try:
            path = urlparse(href).path.lower().rstrip("/")
        except ValueError:  # e.g. an unclosed IPv6 bracket: skip this link only
            continue
        last_segment = path.rsplit("/", 1)[-1]
        if path.endswith(_FEED_LINK_SUFFIXES) or last_segment in _FEED_LINK_SEGMENTS:
            links.append(href)
    return list(dict.fromkeys(links))


def _newest_timestamp(messages: List[dict]) -> Optional[datetime]:
    newest = None
    for message in messages:
        try:
            ts = datetime.fromisoformat(str(message["timestamp"]).replace("Z", "+00:00"))
        except (KeyError, ValueError):
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        if newest is None or ts > newest:
            newest = ts
    return newest


def _is_stale(messages: List[dict], stale_after_days: Optional[float]) -> bool:
    """Whether the feed's newest item is older than ``stale_after_days`` (``None``/0 disables)."""
    if not stale_after_days:
        return False
    newest = _newest_timestamp(messages)
    if newest is None:
        return False
    return datetime.now(timezone.utc) - newest > timedelta(days=stale_after_days)


def _reachable(exc: ValueError) -> bool:
    """Whether ``exc`` (from :func:`fetch_feed`) still means the host answered.

    An HTTP status error (404, 500, …) or an oversize-body rejection means we
    got a real response; only a transport-level failure (DNS, connect,
    timeout) or an invalid URL, never requested, means it did not answer.
    """
    cause = exc.__cause__
    if cause is None or isinstance(cause, httpx.HTTPStatusError):
        return True
    return not isinstance(cause, (httpx.HTTPError, httpx.InvalidURL))


def _resolve_feed(
    url: str,
    client: httpx.Client,
    allow_private: bool = False,
    stale_after_days: Optional[float] = None,
) -> Tuple[str, List[dict], str]:
    """Find a scorable feed for ``url``: direct fetch, then HTML autodiscovery, then well-known paths,
    then the feed-looking links of any well-known path that turned out to be a feed index page.

    A ``url`` that is itself a feed is returned as is, stale or not: the caller
    chose it. A *discovered* feed whose newest item is older than
    ``stale_after_days`` is kept only as a fallback while discovery goes on, so
    an abandoned feed a site still advertises does not win over a live one.

    An unsafe ``url`` (non-public host, or a redirect to one) raises
    :class:`UnsafeURLError`. An unsafe ``<link>`` found on the page is skipped,
    so a hostile page cannot steer the fetch inward.
    """
    saw_reachable = False
    html_body: Optional[str] = None
    index_pages: List[Tuple[str, str]] = []
    stale_fallback: Optional[Tuple[str, List[dict], str]] = None

    def _attempt(
        candidate: str, *, keep_html: bool = False, index_page: bool = False, strict: bool = False
    ) -> Optional[List[dict]]:
        nonlocal saw_reachable, html_body
        try:
            body = fetch_feed(candidate, client, allow_private=allow_private)
        except UnsafeURLError as exc:
            if strict:
                raise
            logger.warning("feed_candidate_refused", url=candidate, reason=str(exc))
            return None
        except ValueError as exc:
            if _reachable(exc):
                saw_reachable = True
            return None
        saw_reachable = True
        try:
            messages = parse_feed(body)
        except ValueError:
            if keep_html:
                html_body = body
            if index_page:
                index_pages.append((candidate, body))
            return None
        return messages or None

    def _fresh(candidate: str, messages: List[dict], discovery: str) -> bool:
        nonlocal stale_fallback
        if not _is_stale(messages, stale_after_days):
            return True
        logger.info("feed_candidate_stale", url=candidate, discovery=discovery)
        if stale_fallback is None:
            stale_fallback = (candidate, messages, discovery)
        return False

    messages = _attempt(url, keep_html=True, strict=True)
    if messages:
        return url, messages, "direct"

    if html_body:
        for link in _discover_feed_links(html_body):
            try:
                candidate = urljoin(url, link)
            except ValueError:  # malformed href: skip this link only
                continue
            messages = _attempt(candidate)
            if messages and _fresh(candidate, messages, "html_link"):
                return candidate, messages, "html_link"

    parsed = urlparse(url)
    root = f"{parsed.scheme}://{parsed.netloc}"
    for path in _WELL_KNOWN_FEED_PATHS:
        candidate = root + path
        messages = _attempt(candidate, index_page=True)
        if messages and _fresh(candidate, messages, "well_known_path"):
            return candidate, messages, "well_known_path"

    tried = set()
    for page_url, page_html in index_pages:
        for link in _discover_index_links(page_html)[:_MAX_INDEX_LINKS]:
            candidate = urljoin(page_url, link)
            if candidate in tried:
                continue
            tried.add(candidate)
            messages = _attempt(candidate)
            if messages and _fresh(candidate, messages, "feed_index"):
                return candidate, messages, "feed_index"

    if stale_fallback is not None:
        return stale_fallback
    if not saw_reachable:
        raise FeedFetchError(f"could not reach {url} or any candidate feed path")
    raise FeedNotFoundError(f"no RSS/Atom feed found for {url}")


def score_feed(
    url: str,
    source_type: str = "default",
    *,
    max_messages: int = 200,
    timeout: float = 20.0,
    client: Optional[httpx.Client] = None,
    allow_private: bool = False,
    stale_after_days: Optional[float] = None,
    **score_kwargs,
) -> Dict:
    """Score a source straight from its RSS/Atom feed: fetch, discover, then :func:`score`.

    ``url`` may omit its scheme (``https://`` is assumed). If it is not itself
    a feed, autodiscovery tries the page's ``<link rel="alternate">`` tags,
    then well-known paths (``/feed``, ``/rss``, …), then the feed links listed
    on a well-known path that is an HTML feed index page. ``client`` is an
    injectable ``httpx.Client`` (e.g. with a ``MockTransport``) for tests;
    when omitted, a client is created and closed internally.

    Raises :class:`FeedNotFoundError` if the host answers but no feed is
    found, or :class:`FeedFetchError` if the host (and every candidate path)
    is unreachable. Raises :class:`UnsafeURLError` if ``url`` is not http(s)
    or it (or a redirect from it) resolves to a non-public address — loopback,
    private networks, link-local/cloud metadata (threat model T9);
    ``allow_private=True`` lifts the address check for deliberate local use.
    :func:`score` still raises ``ValueError`` if the feed yields zero usable
    messages after normalisation.

    A feed whose newest item is older than ``stale_after_days`` (default
    ``CATS_FEED_STALE_DAYS``; ``0`` disables the check) no longer describes the
    source's current behaviour — ``silence`` only sees gaps *between* items, so
    an abandoned feed does not look silent. Discovery prefers a live feed over
    it; if it is still the one scored, ``source.stale`` is true and the result
    requires human review. Score and band are unchanged.

    The result adds a ``source`` block (``url``, ``feed_url``, ``messages``,
    ``first_timestamp``, ``last_timestamp``, ``discovery``, ``stale``) to
    ``score()``'s normal output. The domain-provenance penalty is applied against the
    original ``url``, not the feed URL, so it scores the source rather than
    its feed host.
    """
    if "://" not in url:
        url = f"https://{url}"
    if stale_after_days is None:
        from cats.core.config import settings

        stale_after_days = settings.feed_stale_days

    owns_client = client is None
    active_client = client or httpx.Client(
        # fetch_feed follows redirects itself, checking each hop (T9)
        timeout=timeout,
        follow_redirects=False,
        headers={"User-Agent": DEFAULT_USER_AGENT},
    )
    try:
        feed_url, messages, discovery = _resolve_feed(
            url, active_client, allow_private=allow_private, stale_after_days=stale_after_days
        )
    finally:
        if owns_client:
            active_client.close()

    messages.sort(key=lambda m: m["timestamp"])
    messages = messages[-max_messages:]

    stale = _is_stale(messages, stale_after_days)
    result = score(messages, source_type=source_type, url=url, **score_kwargs)
    result["source"] = {
        "url": url,
        "feed_url": feed_url,
        "messages": len(messages),
        "first_timestamp": messages[0]["timestamp"],
        "last_timestamp": messages[-1]["timestamp"],
        "discovery": discovery,
        "stale": stale,
    }
    if stale:
        result["requires_human_review"] = True
        logger.warning("feed_stale", url=url, feed_url=feed_url, last_timestamp=messages[-1]["timestamp"])
    logger.info(
        "score_feed_completed",
        url=url,
        feed_url=feed_url,
        discovery=discovery,
        messages=len(messages),
        trust_score=result["trust_score"],
    )
    return result


COMPARE_NOTE = (
    "Ordinal ranking of publishing behaviour, not of truthfulness. Compare only sources scored "
    "together, with the same source_type and install. A high rank is not a verdict."
)

# Public GitHub issue form for reporting a score you disagree with. Shown by the
# CLI and MCP outputs only; never added to the dicts returned by this module.
FEEDBACK_URL = (
    "https://github.com/Leapfrog-LSA/CATS-Contextual-Ambiguity-Trust-Scoring/issues/new?template=score_feedback.yml"
)


def review_reason(result: Dict) -> Optional[str]:
    """Why ``result`` (from :func:`score`/:func:`score_feed`) requires human review, or ``None``."""
    if not result["requires_human_review"]:
        return None
    source = result.get("source") or {}
    if source.get("stale"):
        return f"stale feed (newest item {str(source['last_timestamp'])[:10]})"
    evidence = result["evidence"]
    if not evidence["sufficient"]:
        return f"insufficient evidence ({evidence['messages']} < {evidence['min_messages']} messages)"
    degraded = result.get("degraded_signals") or []
    if degraded:
        return f"signal(s) not measured: {', '.join(degraded)}"
    if result["band"] in ("low", "very_low"):
        return f"band {result['band']}"
    return "low-confidence signal(s)"


def _silence_observable_flag(explanation: Dict) -> Optional[bool]:
    """``observable`` of the explanation's silence entry: False, True if unflagged, None if unknown."""
    details = explanation.get("signals")
    if not details:
        return None
    silence = next((d for d in details if d.get("signal") == "silence"), None)
    if silence is None:
        return None
    return silence.get("observable") is not False


def compare_feeds(
    urls: List[str],
    source_type: str = "default",
    *,
    max_messages: int = 200,
    **score_kwargs,
) -> Dict:
    """Score several sources with :func:`score_feed` and rank them by trust score.

    ``urls`` are de-duplicated, keeping order. A source that fails (no feed,
    unreachable, :class:`UnsafeURLError`, no usable messages) goes to
    ``errors`` with its message instead of aborting the comparison.

    Returns ``{source_type, ranked, errors, note}``. Each ``ranked`` row is
    compact: ``rank``, ``url``, ``trust_score``, ``band``, ``primary_driver``
    (the signal with the largest contribution to the score, not a verdict),
    ``silence_observable`` (False when the observed window was too short for
    ``silence`` to fire, so its 0 is missing evidence; True when it was
    observable; None when the explanation does not say), raw ``signals``,
    ``messages``, ``evidence_sufficient`` (False: too few messages, do not read
    the score), ``requires_human_review``, ``review_reason``,
    ``degraded_signals``, ``domain_red_flag``, ``coherence_backend`` (see
    :func:`score`; ``None`` if absent). The scores are ordinal and comparable
    only within one call (see ``note``).
    """
    rows: List[Dict] = []
    errors: List[Dict] = []
    for url in dict.fromkeys(urls):
        try:
            result = score_feed(url, source_type=source_type, max_messages=max_messages, **score_kwargs)
        except ValueError as exc:  # FeedNotFound/FeedFetch/UnsafeURL errors and empty feeds
            errors.append({"url": url, "error": str(exc)})
            continue
        explanation = result.get("explanation") or {}
        rows.append(
            {
                "url": url,
                "trust_score": result["trust_score"],
                "band": result["band"],
                "primary_driver": explanation.get("primary_driver"),
                "silence_observable": _silence_observable_flag(explanation),
                "signals": result["signals"],
                "messages": result["source"]["messages"],
                "evidence_sufficient": (result.get("evidence") or {}).get("sufficient"),
                "requires_human_review": result["requires_human_review"],
                "review_reason": review_reason(result),
                "degraded_signals": result.get("degraded_signals") or [],
                "domain_red_flag": result["signals"].get("domain_provenance", 0) > 0,
                "coherence_backend": result.get("coherence_backend"),
            }
        )
    rows.sort(key=lambda r: r["trust_score"], reverse=True)
    return {
        "source_type": source_type,
        "ranked": [{"rank": i, **row} for i, row in enumerate(rows, 1)],
        "errors": errors,
        "note": COMPARE_NOTE,
    }


def init_nlp(model_name: Optional[str] = None) -> bool:
    """Load the spaCy NER model once (idempotent); returns True on success.

    Without it the NER coherence backend degrades to a neutral,
    zero-confidence value — exactly as the API does when the model is missing.
    """
    global _nlp_attempted
    if coherence.nlp is not None:
        return True
    if _nlp_attempted:
        return False
    _nlp_attempted = True
    try:
        from cats.core.config import settings

        coherence.init_nlp(model_name or settings.spacy_model)
        return True
    except Exception:  # model not downloaded — degrade, don't crash
        return False


def check_weight_keys(weights: object) -> None:
    """Raise ``ValueError`` unless ``weights`` maps exactly the four signal names."""
    if not isinstance(weights, Mapping) or set(weights) != set(DEFAULT_WEIGHTS):
        got = ", ".join(map(str, weights)) if isinstance(weights, Mapping) else type(weights).__name__
        raise ValueError(
            f"weights must be a mapping with exactly the keys {', '.join(DEFAULT_WEIGHTS)}; got: {got or 'no keys'}"
        )


def score(
    messages: List[dict],
    source_type: str = "default",
    weights: Optional[Dict[str, float]] = None,
    explain: bool = True,
    load_nlp: bool = True,
    url: Optional[str] = None,
) -> Dict:
    """Score one source's message history with the CATS signal pipeline.

    ``messages``: list of ``{"timestamp": ISO-8601, "text": str}`` dicts.
    ``weights``: optional signal-name -> weight override; defaults to the
    static/calibrated table for ``source_type`` (``CATS_WEIGHTS_FILE`` honoured).
    An override must have exactly the four signal names as keys, else
    ``ValueError``.
    ``url``: optional source URL/domain. When given, the domain-provenance
    penalty is applied (impersonation/clone red-flags only lower the score).

    Returns ``{trust_score, band, requires_human_review, signals,
    degraded_signals, coherence_backend, language, evidence, domain_popularity,
    explanation}``. ``language`` flags
    non-Italian input (the NLP stack is Italian-optimised — risk R3);
    ``evidence`` reports the message count vs ``CATS_MIN_EVIDENCE_MESSAGES``
    (risk R5) — an insufficient history forces ``requires_human_review`` but
    never changes the score. ``degraded_signals`` names signals that were not
    measured (e.g. ``coherence`` without the spaCy model): they enter the score
    at their neutral value, so a non-empty list also forces review.
    ``coherence_backend`` is ``{configured, effective, fallback}``: ``fallback``
    is true when ``COHERENCE_BACKEND=sbert`` is configured but coherence was
    measured with NER (SBERT unavailable or failed); the explanation then adds
    ``coherence_backend_warning``. Reporting only: it never changes the score,
    the band or ``requires_human_review``.
    ``domain_popularity`` reports whether the local Tranco popularity table is
    loaded (``loaded``, ``entries``) and its hand-written version file
    (``version``, ``None`` when absent) — reporting only: it never changes the
    score, the band or ``requires_human_review``.
    """
    if weights is not None:
        check_weight_keys(weights)
    if load_nlp:
        init_nlp()
    msgs = normalize_messages(messages)
    if not msgs:
        raise ValueError("no valid messages after normalisation (need timestamp + text)")

    behavioural: List[SignalResult] = [
        compute_coherence(msgs),
        compute_volatility(msgs),
        compute_silence(msgs, source_type),
        compute_gaming(msgs),
    ]
    w = weights or get_dynamic_weights({"source_type": source_type})
    value = aggregate_score(behavioural, w)

    domain = compute_domain_provenance(url or "")
    value = apply_domain_penalty(value, domain)
    signals: List[SignalResult] = behavioural + ([domain] if domain.confidence > 0 else [])
    band = determine_band(value)

    from cats.core.config import settings

    language = detect_language(msgs)
    evidence = evidence_summary(behavioural, len(msgs), settings.min_evidence_messages)
    backend_status = coherence_backend_status(signals, settings.coherence_backend)
    result = {
        "trust_score": round(value, 2),
        "band": band,
        "requires_human_review": requires_human_review(
            value, band, signals, sufficient_evidence=bool(evidence["sufficient"])
        ),
        "signals": {s.name: round(s.value, 2) for s in signals},
        "degraded_signals": degraded_signals(signals),
        "coherence_backend": backend_status,
        "language": language.as_dict(),
        "evidence": evidence,
        "domain_popularity": popularity_table_status(),
    }
    if explain:
        span_hours: Optional[float] = None
        if len(msgs) >= 2:
            first = datetime.fromisoformat(msgs[0].timestamp.replace("Z", "+00:00"))
            last = datetime.fromisoformat(msgs[-1].timestamp.replace("Z", "+00:00"))
            span_hours = (last - first).total_seconds() / 3600
        explanation = generate_explanation(
            value, band, signals, w, silence_observable=silence_observable(span_hours, source_type)
        )
        if language.detected == "other":
            explanation["language_warning"] = (
                "Input does not look Italian: the default NLP stack is "
                "Italian-optimised, so signal quality is degraded (WP 4.1 / risk R3)."
            )
        if result["degraded_signals"]:
            explanation["degraded_warning"] = _DEGRADED_WARNING
        if backend_status["fallback"]:
            explanation["coherence_backend_warning"] = _COHERENCE_BACKEND_WARNING
        result["explanation"] = explanation
    return result
