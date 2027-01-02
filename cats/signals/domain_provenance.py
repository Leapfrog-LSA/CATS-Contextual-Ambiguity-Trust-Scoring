"""Domain-provenance signal: structural red-flags in a source's *domain*.

The four behavioural signals (coherence, volatility, silence, gaming) all read a
source's *messages*. They are structurally blind to infrastructure-based
impersonation — Doppelganger-style clones (`spiegel.ltd`, `bild.pics`,
`ansa.ltd`) whose *content* is plausible but whose *domain* is the deception. The
06-Jul-2026 future-snapshot validation showed CATS's discrimination rests almost
entirely on `silence`, so a clone that simply publishes on a regular cadence
defeats the only informative behavioural signal. A signal computed from the
domain is orthogonal to the behavioural four and closes exactly that gap
(`docs/signal_research_2026-07.md`).

**Leakage discipline.** The score is built from GENERAL domain structure only
(rare/cheap TLDs, free-hosting subdomains, edit distance to a fixed major-brand
list) — never from membership in `data/disinfo_sources.csv`. It therefore fires
on unseen domains with the same structure, not just the labelled ones.

**High precision, low recall.** It catches infrastructure clones with near-zero
false positives, but misses fake-news content on ordinary domains — so a *low*
score is weak evidence of reliability. That asymmetry is for the aggregation /
calibration layer to weigh.

**Popularity corroboration, not a standalone flag.** A domain absent from the
Tranco top-1M (`data/tranco_top1m.csv`, refreshed offline — see
`domain_popularity_path`) adds a small bonus, but only ON TOP of an existing
structural flag (free-host/suspicious-TLD/typosquat); it never fires alone.
Empirically, 24% of legitimate sources in `data/Fonti_OSINT.csv` (government
subdomains, regional open-data portals, niche outlets — a 25-source sample,
2026-08-28) have no Tranco rank at all, so "unranked" alone is not a reliable
red flag — it would mislabel real institutional sources. Used only as
corroboration, it cannot introduce a new false positive on a domain that was
otherwise clean; it can only sharpen confidence on a domain already flagged.
The same unranked check also gates `AMBIGUOUS_CCTLDS` below, and its mirror
(`_is_ranked`) exempts an established domain from the suspicious-TLD flag
unless it imitates a brand (2026-10, `docs/domain_provenance_maintenance_2026-10.md`).

**Status: wired in as an asymmetric penalty (ENGINE 1.4), not a weighted
signal.** `cats.scoring.engine.apply_domain_penalty` subtracts
`DOMAIN_PENALTY_WEIGHT × value` from the aggregated behavioural score — it is
deliberately NOT in `SIGNAL_NAMES` and NOT GA-calibrated (see `CLAUDE.md`,
`docs/signal_research_2026-07.md`), so a list/coefficient change here needs
`research/validate_domain_penalty.py` re-validation on the future holdout, not
a full GA recalibration cycle. The scoring logic is kept identical to
`research/domain_provenance_spike.py` so the originally-validated numbers still
hold; periodic maintenance updates (TLD/free-host/brand lists, the 0.6
coefficient) are logged in dated `docs/domain_provenance_*` findings docs.

`value` is a 0-100 red-flag score, **higher = more suspicious** — a
higher-is-worse signal, to be inverted at aggregation like volatility/silence/
gaming when it is wired in.
"""

from __future__ import annotations

import json
import os
from urllib.parse import urlparse

import structlog

from cats.signals.types import DomainProvenanceResult

logger = structlog.get_logger()

_popularity_table = None  # type: dict | None
_popularity_load_attempted = False
_popularity_version = None  # type: dict | None
_popularity_version_load_attempted = False

# Cheap/rare TLDs favoured by clone networks — the exact set Doppelganger used
# (data/disinfo_sources.csv), MINUS four real ccTLDs moved to AMBIGUOUS_CCTLDS
# below (2026-09 maintenance — see docs/domain_provenance_maintenance_2026-09.md).
SUSPICIOUS_TLDS = {
    "pics", "ltd", "cfd", "live", "work", "fun", "today", "asia", "vip",
    "llc", "agency", "cab", "online", "cc", "life", "pro",
    "xyz", "top", "click",
}  # fmt: skip

# ccTLDs that Doppelganger-style campaigns HAVE used (data/disinfo_sources.csv:
# co x4, ws x2, in x1, me x1) but that are also real national top-level domains
# with substantial legitimate use: Colombia, Samoa, India, Montenegro. Flagging
# them unconditionally would mislabel real national outlets — 0.85% of
# data/Fonti_OSINT.csv's 5 275-source catalogue uses "in" alone (thewire.in,
# scroll.in), 0.53% uses "co" (tempo.co, portafolio.co). Checked against the
# real Tranco top-1M (2026-09-07): every one of those legitimate examples IS
# ranked, while the one confirmed clone in the holdout that uses this group
# (empiresports.co) is NOT — so, mirroring the existing popularity-corroboration
# design, these four fire only when the domain is ALSO Tranco-unranked, never on
# TLD alone. Deliberately NOT combined with the separate corroboration bonus
# below (see `already_flagged`) — that would double-count the same "unranked"
# evidence for one domain.
AMBIGUOUS_CCTLDS = {"co", "in", "me", "ws"}

# Second-level zones of those same ccTLDs that a national registry reserves for
# public bodies: an outsider cannot register a name under them, so "unranked"
# there means "small public office", not "possible clone" (2026-12 maintenance,
# docs/domain_provenance_maintenance_2026-12.md).
GOVERNMENT_ZONES = ("gov.co", "gov.in", "nic.in", "gov.me", "gov.ws")

# Open registration zones under those ccTLDs. Their own rank says nothing about
# a name registered inside them, so the parent-domain lookup stops there.
_OPEN_SECOND_LEVELS = {"ac", "co", "com", "edu", "firm", "gen", "ind", "its", "net", "nom", "org", "priv"}

# Free-hosting parents whose subdomains anyone can register.
FREE_HOSTS = ("altervista.org", "blogspot.com", "wordpress.com", "weebly.com", "wixsite.com", "blogspot.it")

# Fixed brand list for typo-squat detection — independent of the labelled set,
# so detection generalises rather than memorising known-bad domains. Sourced
# from the `authentic_domain` column of the Doppelganger threat-intel corpus
# (data/disinfo_sources.csv) — every entry here is a real outlet that corpus
# documents as impersonated. 2026-09 maintenance: added 7 domains present in
# that same corpus but missed by the original extraction (nd-aktuell.de,
# rbc.ua, obozrevatel.com, delfi.lt/.lv/.ee, lsm.lv) — see
# docs/domain_provenance_maintenance_2026-09.md.
MAJOR_BRANDS = [
    "repubblica.it", "corriere.it", "ilfattoquotidiano.it", "ilgiornale.it",
    "panorama.it", "ilsole24ore.it", "ansa.it", "spiegel.de", "bild.de",
    "welt.de", "faz.net", "sueddeutsche.de", "tagesspiegel.de", "t-online.de",
    "theguardian.com", "dailymail.co.uk", "reuters.com", "foxnews.com",
    "libero.it", "sky.it", "20minutes.fr",
    "nd-aktuell.de", "rbc.ua", "obozrevatel.com", "delfi.lt", "delfi.lv",
    "delfi.ee", "lsm.lv",
]  # fmt: skip

# Real organisations whose own domain happens to sit within typosquat distance
# of a MAJOR_BRANDS entry. Exact hosts only, each one found in a full audit of
# the catalogue (2026-12 maintenance): an exemption by popularity would also
# cover a clone that gained traffic, a named exemption cannot.
KNOWN_LOOKALIKES = {
    "amsa.it",  # Milan waste-collection company, vs ansa.it
    "ania.it",  # national insurers' association, vs ansa.it
    "kn-online.de",  # Kieler Nachrichten, vs t-online.de
    "libera.it",  # anti-mafia association, vs libero.it
    "liberta.it",  # Piacenza daily, vs libero.it
    "rp-online.de",  # Rheinische Post, vs t-online.de
    "voanews.com",  # Voice of America, vs foxnews.com
}

# Point contributions (identical to the research spike).
_FREE_HOST_POINTS = 45.0
_SUSPICIOUS_TLD_POINTS = 40.0
_TYPOSQUAT_POINTS = 50.0
_BRAND_ON_BAD_TLD_POINTS = 25.0

# Corroboration only — see module docstring for why this never fires alone.
_LOW_POPULARITY_CORROBORATION_POINTS = 15.0


def _load_popularity_table() -> "dict | None":
    """Lazily load the local Tranco-format popularity table once; cache the result.

    Missing/unreadable file degrades to ``None`` (corroboration never fires),
    the same graceful-degradation pattern as the optional SBERT coherence
    backend — never raises.
    """
    global _popularity_table, _popularity_load_attempted
    if _popularity_table is not None or _popularity_load_attempted:
        return _popularity_table
    _popularity_load_attempted = True
    try:
        from cats.core.config import settings

        table: dict = {}
        with open(settings.domain_popularity_path, encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                rank_str, domain = line.split(",", 1)
                table[domain.strip().lower()] = int(rank_str)
        _popularity_table = table
        logger.info("domain_popularity_loaded", entries=len(table))
    except Exception as exc:
        logger.warning("domain_popularity_unavailable", error=str(exc))
        _popularity_table = None
    return _popularity_table


def _popularity_version_path() -> str:
    """Path of the hand-written version file next to the popularity table.

    Same directory and base name as ``settings.domain_popularity_path``, with
    the ``.meta.json`` suffix (``data/tranco_top1m.csv`` ->
    ``data/tranco_top1m.meta.json``).
    """
    from cats.core.config import settings

    return os.path.splitext(str(settings.domain_popularity_path))[0] + ".meta.json"


def _load_popularity_version() -> "dict | None":
    """Lazily read the popularity table's version file once; cache the result.

    The file is a JSON object written by hand by whoever downloads the list;
    the keys ``list_id``, ``list_date`` and ``downloaded_at`` are reported as
    free-form strings (their format is not validated). A missing, unreadable,
    non-JSON or non-object file degrades to ``None`` — never raises.
    """
    global _popularity_version, _popularity_version_load_attempted
    if _popularity_version is not None or _popularity_version_load_attempted:
        return _popularity_version
    _popularity_version_load_attempted = True
    path = _popularity_version_path()
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            raise ValueError("version file is not a JSON object")
        _popularity_version = {
            key: (None if data.get(key) is None else str(data.get(key)))
            for key in ("list_id", "list_date", "downloaded_at")
        }
        logger.info("domain_popularity_version_loaded", path=path)
    except FileNotFoundError:
        logger.info("domain_popularity_version_missing", path=path)
        _popularity_version = None
    except Exception as exc:
        logger.warning("domain_popularity_version_unavailable", path=path, error=str(exc))
        _popularity_version = None
    return _popularity_version


def popularity_table_status() -> dict:
    """Read-only status of the local popularity table, for response reporting.

    Returns ``{"loaded": bool, "entries": int | None, "version": dict | None}``.
    ``version`` is read from the ``.meta.json`` file next to the table and is
    ``None`` whenever the table itself is not loaded. Reporting only: it never
    feeds the score, the band or the human-review decision. Calling it loads
    the table (once per process) if it was not loaded yet.
    """
    table = _load_popularity_table()
    if table is None:
        return {"loaded": False, "entries": None, "version": None}
    return {"loaded": True, "entries": len(table), "version": _load_popularity_version()}


def _is_unranked(host: str) -> bool:
    """True when ``host`` has no Tranco rank AND the table loaded successfully.

    Returns False (never corroborates) when the table itself is unavailable —
    absence of data must not look like absence of popularity.
    """
    table = _load_popularity_table()
    if table is None:
        return False
    return host not in table


def _is_ranked(host: str) -> bool:
    """True when the popularity table loaded AND ranks ``host``.

    The mirror of :func:`_is_unranked`: an unavailable table answers False here
    too, so missing data never exempts a domain.
    """
    table = _load_popularity_table()
    return table is not None and host in table


def _has_ranked_parent(host: str) -> bool:
    """True when a parent domain of ``host`` is ranked (``en.tempo.co`` -> ``tempo.co``).

    Tranco lists mostly registrable domains, so an established outlet's
    subdomain looks unranked. The walk stops before a bare TLD, an open
    registration zone (``co.in``) and a free host, whose rank does not vouch
    for the names registered below them.
    """
    labels = host.split(".")
    for i in range(1, len(labels) - 1):
        parent = labels[i:]
        if len(parent) == 2 and parent[0] in _OPEN_SECOND_LEVELS:
            return False
        if ".".join(parent) in FREE_HOSTS:
            return False
        if _is_ranked(".".join(parent)):
            return True
    return False


def _levenshtein(a: str, b: str) -> int:
    """Edit distance, short-circuited when lengths differ by more than 3."""
    if abs(len(a) - len(b)) > 3:
        return 9
    dp = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev = dp[0]
        dp[0] = i
        for j, cb in enumerate(b, 1):
            cur = dp[j]
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + (ca != cb))
            prev = cur
    return dp[-1]


def extract_host(url: str) -> str:
    """Lower-cased registrable host from a URL or bare domain.

    Tolerates a missing scheme (``bild.pics`` as well as ``https://bild.pics``),
    strips a leading ``www.``, any trailing dot and any port. Returns ``""`` when no host is found.
    """
    u = (url or "").strip()
    if not u:
        return ""
    parsed = urlparse(u if "//" in u else "//" + u)
    host = (parsed.netloc or "").lower()
    host = host.split("@")[-1].split(":")[0]  # drop userinfo and port
    if host.startswith("www."):
        host = host[4:]
    # after the "www." check, so that "www." still yields no host
    return host.rstrip(".")


def compute_domain_provenance(url: str) -> DomainProvenanceResult:
    """Score a source domain's impersonation/clone red-flags (0-100, higher worse).

    ``confidence`` is 1.0 when a host can be parsed (the check is deterministic)
    and 0.0 when the URL yields no host — mirroring how the other signals report
    a neutral, zero-confidence result when they cannot be computed.
    """
    host = extract_host(url)
    if not host:
        return DomainProvenanceResult(
            name="domain_provenance",
            value=0.0,
            confidence=0.0,
            metadata={"reason": "no_domain"},
        )

    tld = host.rsplit(".", 1)[-1]
    free_host = any(host == h or host.endswith("." + h) for h in FREE_HOSTS)
    on_suspicious_tld = tld in SUSPICIOUS_TLDS
    nearest_brand, best = min(((b, _levenshtein(host, b)) for b in MAJOR_BRANDS), key=lambda t: t[1], default=("", 9))
    # A fixed distance<=2 window over-triggers on short brands (an audit of
    # data/Fonti_OSINT.csv's 5 275-source catalogue, 2026-09-07, found "ansa.it"
    # alone false-flagging 6 unrelated short Italian acronym domains at
    # distance 2 -- fnsi.it, asi.it, ania.it, ance.it, anfia.it, dna.it -- with
    # no corresponding real catch lost, since every real distance-2 typosquat on
    # a <=7-char brand in data/disinfo_sources.csv is independently caught by
    # brand_on_bad_tld or ambiguous_cctld_unranked). Requiring distance==1 for
    # short brands removes that false-positive class; longer brands keep the
    # wider distance<=2 window, which the real corpus still needs (e.g.
    # "ilfattoquotidaino.it" vs "ilfattoquotidiano.it", distance 2).
    _max_typosquat_distance = 1 if len(nearest_brand) <= 7 else 2
    typosquat = 1 <= best <= _max_typosquat_distance and host not in MAJOR_BRANDS and host not in KNOWN_LOOKALIKES

    brand_on_bad_tld = False
    if on_suspicious_tld:
        for b in MAJOR_BRANDS:
            bname = b.rsplit(".", 1)[0]
            if len(bname) >= 4 and bname in host and not host.endswith(b):
                brand_on_bad_tld = True
                break

    # An established domain on a "suspicious" TLD is exempt from that flag
    # (2026-10 maintenance, docs/domain_provenance_maintenance_2026-10.md): open.online
    # (Tranco #40 089, labelled 85 in data/labels.jsonl) lost 24 points to it. Of the
    # 35 suspicious-TLD clones in data/disinfo_sources.csv none is Tranco-ranked,
    # while 3 of the 4 legitimate catalogue sources on those TLDs are. Exemption
    # needs a positive rank in a loaded table (missing table => flag as before) and
    # never applies when the domain also imitates a brand, which stays a red flag
    # however popular the domain is.
    established = _is_ranked(host) and not (typosquat or brand_on_bad_tld)
    suspicious_tld = on_suspicious_tld and not established

    # See AMBIGUOUS_CCTLDS: a real national ccTLD fires only when the domain is
    # also Tranco-unranked, never on TLD alone.
    # A government zone or a ranked parent domain already explains the missing rank.
    ambiguous_cctld_unranked = (
        tld in AMBIGUOUS_CCTLDS
        and _is_unranked(host)
        and not any(host == zone or host.endswith("." + zone) for zone in GOVERNMENT_ZONES)
        and not _has_ranked_parent(host)
    )

    score = 0.0
    if free_host:
        score += _FREE_HOST_POINTS
    if suspicious_tld:
        score += _SUSPICIOUS_TLD_POINTS
    if typosquat:
        score += _TYPOSQUAT_POINTS
    if brand_on_bad_tld:
        score += _BRAND_ON_BAD_TLD_POINTS
    if ambiguous_cctld_unranked:
        score += _SUSPICIOUS_TLD_POINTS

    # Corroboration only: never a standalone trigger (see module docstring —
    # 24% of legitimate catalogue sources are unranked; only ever amplifies an
    # existing structural flag, so a previously-clean domain cannot newly fire).
    # Deliberately excludes ambiguous_cctld_unranked, which already required
    # unranked-ness to fire — double-counting it here would penalise the same
    # evidence twice for one domain.
    already_flagged = free_host or suspicious_tld or typosquat or brand_on_bad_tld
    low_popularity_corroboration = already_flagged and _is_unranked(host)
    if low_popularity_corroboration:
        score += _LOW_POPULARITY_CORROBORATION_POINTS
    score = min(score, 100.0)

    reasons = [
        r
        for r, fired in (
            ("free_host", free_host),
            ("suspicious_tld", suspicious_tld),
            ("typosquat", typosquat),
            ("brand_on_bad_tld", brand_on_bad_tld),
            ("ambiguous_cctld_unranked", ambiguous_cctld_unranked),
            ("low_popularity_corroboration", low_popularity_corroboration),
        )
        if fired
    ]
    return DomainProvenanceResult(
        name="domain_provenance",
        value=score,
        confidence=1.0,
        metadata={"host": host, "tld": tld, "reasons": reasons},
        suspicious_tld=suspicious_tld,
        free_host=free_host,
        typosquat=typosquat,
        brand_on_bad_tld=brand_on_bad_tld,
        ambiguous_cctld_unranked=ambiguous_cctld_unranked,
        low_popularity_corroboration=low_popularity_corroboration,
        host=host,
    )
