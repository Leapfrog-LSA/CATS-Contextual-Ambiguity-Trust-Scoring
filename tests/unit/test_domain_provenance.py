import pytest

import cats.signals.domain_provenance as dp
from cats.signals.domain_provenance import compute_domain_provenance, extract_host


def _mock_popularity_table(monkeypatch, table):
    """Deterministic stand-in for the (not committed, see .gitignore) real
    Tranco download — a domain absent from ``table`` behaves as unranked."""
    monkeypatch.setattr(dp, "_popularity_table", table)
    monkeypatch.setattr(dp, "_popularity_load_attempted", True)


class TestExtractHost:
    def test_strips_scheme_www_and_port(self):
        assert extract_host("https://www.repubblica.it:443/politica") == "repubblica.it"

    def test_bare_domain_without_scheme(self):
        assert extract_host("bild.pics") == "bild.pics"

    def test_empty_returns_blank(self):
        assert extract_host("") == ""
        assert extract_host("   ") == ""

    @pytest.mark.parametrize("url", ["bild.pics.", "bild.pics..", "https://www.bild.pics./x", "bild.pics.:443"])
    def test_strips_trailing_dot(self, url):
        assert extract_host(url) == "bild.pics"

    @pytest.mark.parametrize("url", [".", "...", "https://./", "www.", "www.."])
    def test_dots_only_yields_no_host(self, url):
        r = compute_domain_provenance(url)
        assert r.confidence == 0.0
        assert r.metadata == {"reason": "no_domain"}

    @pytest.mark.parametrize("host", ["bild.pics", "ansa.it", "thewire.in", "x.blogspot.com"])
    def test_trailing_dot_does_not_change_the_result(self, monkeypatch, host):
        _mock_popularity_table(monkeypatch, {"ansa.it": 1, "thewire.in": 2})
        assert compute_domain_provenance(f"https://{host}./") == compute_domain_provenance(f"https://{host}/")


class TestCloneDomains:
    def test_brand_on_suspicious_tld_flagged(self):
        # Doppelganger-style clone: legit brand on a cheap TLD.
        r = compute_domain_provenance("https://spiegel.ltd/artikel")
        assert r.name == "domain_provenance"
        assert r.value >= 40  # high-precision flag threshold used in the research
        assert r.suspicious_tld is True
        assert r.brand_on_bad_tld is True
        assert r.confidence == 1.0
        assert "suspicious_tld" in r.metadata["reasons"]

    def test_free_hosting_subdomain_flagged(self, monkeypatch):
        # e.g. "Il Corrispondente" — a blogspot disinformation site that
        # publishes on a regular cadence, so silence misses it but the domain
        # signal catches it. Confirmed unranked in the real Tranco top-1M
        # (verified 2026-08-28, not committed -- `make tranco-download`); a
        # deterministic empty table reproduces that here.
        _mock_popularity_table(monkeypatch, {})
        r = compute_domain_provenance("https://ilcorrispondente.blogspot.com")
        assert r.free_host is True
        assert r.low_popularity_corroboration is True
        assert r.value == 60.0  # 45.0 free_host + 15.0 corroboration
        assert r.metadata["reasons"] == ["free_host", "low_popularity_corroboration"]

    def test_typosquat_on_ordinary_tld(self, monkeypatch):
        # Also confirmed unranked in the real Tranco top-1M (2026-08-28).
        _mock_popularity_table(monkeypatch, {})
        r = compute_domain_provenance("https://repubblika.it")
        assert r.typosquat is True
        assert r.low_popularity_corroboration is True
        assert r.value == 65.0  # 50.0 typosquat + 15.0 corroboration


class TestLegitimateDomains:
    def test_major_brand_scores_zero(self):
        r = compute_domain_provenance("https://www.corriere.it/cronaca")
        assert r.value == 0.0
        assert r.confidence == 1.0
        assert (r.suspicious_tld, r.free_host, r.typosquat, r.brand_on_bad_tld) == (False, False, False, False)
        assert r.metadata["reasons"] == []

    def test_low_recall_fake_news_on_ordinary_domain(self):
        # Documented limitation: content fakery on an ordinary domain is
        # invisible to a structural domain signal.
        r = compute_domain_provenance("https://worldnewsdailyreport.com/story")
        assert r.value == 0.0


class TestPopularityCorroboration:
    """The Tranco-rank corroboration bonus (2026-08-28): never a standalone
    trigger, only amplifies an already-fired structural flag.

    Design note (not re-derived by CI): a one-off check against a 25-source
    sample of `data/Fonti_OSINT.csv` on 2026-08-28 found 24% of legitimate
    catalogue sources (government subdomains, regional open-data portals,
    niche outlets) have no Tranco rank at all, so "unranked" alone would
    mislabel real institutional sources — hence corroboration-only.
    """

    def test_unranked_alone_never_fires_on_clean_domain(self, monkeypatch):
        # A domain with no structural flag must stay at 0.0 even when
        # genuinely unranked (empty table = everything is "unranked") — this
        # is the safety property the corroboration-only design guarantees.
        _mock_popularity_table(monkeypatch, {})
        r = compute_domain_provenance("https://an-ordinary-outlet.example")
        assert r.low_popularity_corroboration is False
        assert r.value == 0.0

    def test_ranked_clone_gets_no_corroboration_bonus(self, monkeypatch):
        # A structurally-flagged domain that DOES have a rank (an established,
        # high-traffic site despite the suspicious TLD) must not get the
        # extra penalty — corroboration only fires on genuine absence.
        _mock_popularity_table(monkeypatch, {"spiegel.ltd": 392949})
        r = compute_domain_provenance("https://spiegel.ltd")
        assert r.suspicious_tld is True  # structural flag still fires
        assert r.low_popularity_corroboration is False
        assert r.value == 65.0  # unchanged: 40.0 suspicious_tld + 25.0 brand_on_bad_tld

    def test_missing_popularity_table_degrades_to_no_corroboration(self, monkeypatch):
        # No `data/tranco_top1m.csv` present (not committed -- see
        # .gitignore / `make tranco-download`) must degrade cleanly, same
        # pattern as every other optional-dependency signal in this codebase.
        _mock_popularity_table(monkeypatch, None)
        r = compute_domain_provenance("https://ilcorrispondente.blogspot.com")
        assert r.free_host is True
        assert r.low_popularity_corroboration is False
        assert r.value == 45.0  # unchanged from the pre-corroboration behaviour

    def test_real_load_failure_is_graceful(self, monkeypatch):
        # End-to-end through _load_popularity_table (not pre-mocked): pointing
        # at a nonexistent path must not raise, and must resolve to "no
        # corroboration" rather than crash the whole signal computation.
        monkeypatch.setattr(dp, "_popularity_table", None)
        monkeypatch.setattr(dp, "_popularity_load_attempted", False)
        from cats.core.config import settings

        monkeypatch.setattr(settings, "domain_popularity_path", "data/does_not_exist.csv")
        r = compute_domain_provenance("https://ilcorrispondente.blogspot.com")
        assert r.low_popularity_corroboration is False
        assert r.value == 45.0


class TestAmbiguousCcTlds:
    """AMBIGUOUS_CCTLDS (2026-09 maintenance): real national ccTLDs (Colombia,
    India, Montenegro, Samoa) that Doppelganger has also used -- fire only
    when the domain is ALSO Tranco-unranked, never on TLD alone. See
    docs/domain_provenance_maintenance_2026-09.md.
    """

    def test_ranked_cctld_source_scores_zero(self, monkeypatch):
        # A real, established outlet on an ambiguous ccTLD, ranked in Tranco.
        _mock_popularity_table(monkeypatch, {"thewire.in": 15045})
        r = compute_domain_provenance("https://thewire.in")
        assert r.value == 0.0
        assert r.ambiguous_cctld_unranked is False

    def test_unranked_cctld_source_is_flagged(self, monkeypatch):
        _mock_popularity_table(monkeypatch, {})
        r = compute_domain_provenance("https://empiresports.co")
        assert r.ambiguous_cctld_unranked is True
        assert r.value == 40.0
        assert r.metadata["reasons"] == ["ambiguous_cctld_unranked"]

    def test_ambiguous_cctld_does_not_also_get_corroboration_bonus(self, monkeypatch):
        # Firing already required unranked-ness -- the separate +15
        # corroboration bonus must not double-count that same evidence.
        _mock_popularity_table(monkeypatch, {})
        r = compute_domain_provenance("https://empiresports.co")
        assert r.low_popularity_corroboration is False
        assert r.value == 40.0  # not 55.0

    @pytest.mark.parametrize("host", ["coal.gov.in", "indiacode.nic.in", "sbs.gov.ws", "colcert.gov.co"])
    def test_unranked_government_zone_is_not_flagged(self, monkeypatch, host):
        _mock_popularity_table(monkeypatch, {})
        assert compute_domain_provenance(f"https://www.{host}").value == 0.0

    @pytest.mark.parametrize("host", ["mygov.in", "gov.in.example.co", "spiegel-gov.co"])
    def test_government_lookalike_is_still_flagged(self, monkeypatch, host):
        _mock_popularity_table(monkeypatch, {})
        assert compute_domain_provenance(host).ambiguous_cctld_unranked is True

    def test_subdomain_of_a_ranked_outlet_is_not_flagged(self, monkeypatch):
        _mock_popularity_table(monkeypatch, {"tempo.co": 5000})
        assert compute_domain_provenance("https://en.tempo.co").value == 0.0
        assert compute_domain_provenance("https://a.b.tempo.co").value == 0.0

    @pytest.mark.parametrize("zone", ["co.in", "org.co", "co.me"])
    def test_ranked_open_zone_does_not_vouch_for_names_inside_it(self, monkeypatch, zone):
        _mock_popularity_table(monkeypatch, {zone: 10})
        assert compute_domain_provenance(f"clone.{zone}").ambiguous_cctld_unranked is True
        assert compute_domain_provenance(f"www2.clone.{zone}").ambiguous_cctld_unranked is True


class TestKnownLookalikes:
    """2026-12 maintenance: real organisations within typosquat distance of a brand."""

    @pytest.mark.parametrize("host", sorted(dp.KNOWN_LOOKALIKES))
    def test_known_organisation_is_not_a_typosquat(self, monkeypatch, host):
        _mock_popularity_table(monkeypatch, {})
        assert compute_domain_provenance(f"https://www.{host}/").value == 0.0

    @pytest.mark.parametrize("host", ["libera.co", "voanews.live", "amsa.ltd", "ansaa.it", "foxnevvs.com"])
    def test_exemption_is_exact_host_only(self, monkeypatch, host):
        _mock_popularity_table(monkeypatch, {})
        assert compute_domain_provenance(host).value > 0


class TestLengthTieredTyposquat:
    """A fixed distance<=2 window over-triggers on short brands (2026-09
    maintenance finding: "ansa.it" alone false-flagged 6 unrelated legitimate
    domains in data/Fonti_OSINT.csv). Brands of 7 chars or fewer now require
    distance==1; longer brands keep distance<=2.
    """

    def test_short_brand_distance_two_is_not_flagged(self):
        # "ansa.it" is 7 chars; "fnsi.it" is distance 2 away.
        r = compute_domain_provenance("https://fnsi.it")
        assert r.typosquat is False
        assert r.value == 0.0

    def test_short_brand_distance_one_is_still_flagged(self, monkeypatch):
        # Distance-1 near-misses on short brands are still caught. Ranked so
        # the corroboration bonus doesn't fire, deterministic either way.
        _mock_popularity_table(monkeypatch, {"ansb.it": 1})
        r = compute_domain_provenance("https://ansb.it")
        assert r.typosquat is True
        assert r.value == 50.0

    def test_long_brand_distance_two_is_still_flagged(self, monkeypatch):
        # "theguardian.com" is 15 chars; distance<=2 still applies.
        _mock_popularity_table(monkeypatch, {"theguordlan.com": 1})
        r = compute_domain_provenance("https://theguordlan.com")
        assert r.typosquat is True
        assert r.value == 50.0


class TestDegradation:
    def test_no_domain_is_neutral_zero_confidence(self):
        r = compute_domain_provenance("")
        assert r.value == 0.0
        assert r.confidence == 0.0
        assert r.metadata.get("reason") == "no_domain"

    def test_score_is_bounded(self):
        for url in [
            "",
            "bild.pics",
            "https://spiegel.ltd",
            "https://x.blogspot.com",
            "https://repubblica.it",
            "https://repubblika.cfd",
        ]:
            r = compute_domain_provenance(url)
            assert 0.0 <= r.value <= 100.0


class TestEstablishedDomainOnSuspiciousTld:
    """2026-10 maintenance: a Tranco-ranked domain is exempt from the
    suspicious-TLD flag unless it also imitates a brand."""

    def test_ranked_legitimate_outlet_scores_zero(self, monkeypatch):
        # open.online: real Italian outlet, Tranco #40 089, labelled 85.
        _mock_popularity_table(monkeypatch, {"open.online": 40089})
        r = compute_domain_provenance("https://www.open.online")
        assert r.suspicious_tld is False
        assert r.value == 0.0
        assert r.metadata["reasons"] == []

    def test_unranked_domain_on_suspicious_tld_is_still_flagged(self, monkeypatch):
        _mock_popularity_table(monkeypatch, {"open.online": 40089})
        r = compute_domain_provenance("https://notizie-vere.online")
        assert r.suspicious_tld is True
        assert r.value == 55.0  # 40 suspicious_tld + 15 low-popularity corroboration

    def test_ranked_brand_imitation_is_never_exempt(self, monkeypatch):
        # Popularity must not launder impersonation: a ranked clone keeps both flags.
        _mock_popularity_table(monkeypatch, {"spiegel.ltd": 392949})
        r = compute_domain_provenance("https://spiegel.ltd")
        assert r.suspicious_tld is True
        assert r.brand_on_bad_tld is True
        assert r.value == 65.0

    def test_missing_table_keeps_the_flag(self, monkeypatch):
        # No table => no evidence of popularity => behaviour unchanged.
        _mock_popularity_table(monkeypatch, None)
        r = compute_domain_provenance("https://www.open.online")
        assert r.suspicious_tld is True
        assert r.value == 40.0


def _reset_popularity_state(monkeypatch, csv_path):
    """Point the loaders at ``csv_path`` with both lazy caches cleared."""
    from cats.core.config import settings

    monkeypatch.setattr(dp, "_popularity_table", None)
    monkeypatch.setattr(dp, "_popularity_load_attempted", False)
    monkeypatch.setattr(dp, "_popularity_version", None)
    monkeypatch.setattr(dp, "_popularity_version_load_attempted", False)
    monkeypatch.setattr(settings, "domain_popularity_path", str(csv_path))


class TestPopularityTableStatus:
    """popularity_table_status(): reporting only, never raises."""

    def test_missing_table_is_not_loaded(self, monkeypatch, tmp_path):
        _reset_popularity_state(monkeypatch, tmp_path / "tranco_top1m.csv")
        # A version file without a table is ignored.
        (tmp_path / "tranco_top1m.meta.json").write_text('{"list_id": "X"}', encoding="utf-8")
        assert dp.popularity_table_status() == {"loaded": False, "entries": None, "version": None}

    def test_mocked_table_without_version_file(self, monkeypatch, tmp_path):
        _reset_popularity_state(monkeypatch, tmp_path / "tranco_top1m.csv")
        _mock_popularity_table(monkeypatch, {"corriere.it": 1, "ansa.it": 2})
        assert dp.popularity_table_status() == {"loaded": True, "entries": 2, "version": None}

    def test_table_and_version_file(self, monkeypatch, tmp_path):
        csv_path = tmp_path / "tranco_top1m.csv"
        csv_path.write_text("1,corriere.it\n2,ansa.it\n3,repubblica.it\n", encoding="utf-8")
        (tmp_path / "tranco_top1m.meta.json").write_text(
            '{"list_id": "TEST1", "list_date": "2026-11-01", "downloaded_at": "2026-11-02T10:00:00Z"}',
            encoding="utf-8",
        )
        _reset_popularity_state(monkeypatch, csv_path)
        status = dp.popularity_table_status()
        assert status["loaded"] is True
        assert status["entries"] == 3
        assert status["version"] == {
            "list_id": "TEST1",
            "list_date": "2026-11-01",
            "downloaded_at": "2026-11-02T10:00:00Z",
        }

    @pytest.mark.parametrize("content", ["not json {", "[1, 2, 3]", "", '"a string"'])
    def test_malformed_version_file_is_graceful(self, monkeypatch, tmp_path, content):
        csv_path = tmp_path / "tranco_top1m.csv"
        csv_path.write_text("1,corriere.it\n", encoding="utf-8")
        (tmp_path / "tranco_top1m.meta.json").write_text(content, encoding="utf-8")
        _reset_popularity_state(monkeypatch, csv_path)
        assert dp.popularity_table_status() == {"loaded": True, "entries": 1, "version": None}

    def test_version_file_does_not_change_domain_signal(self, monkeypatch, tmp_path):
        csv_path = tmp_path / "tranco_top1m.csv"
        csv_path.write_text("1,corriere.it\n", encoding="utf-8")
        _reset_popularity_state(monkeypatch, csv_path)
        before = compute_domain_provenance("https://ilcorrispondente.blogspot.com")
        (tmp_path / "tranco_top1m.meta.json").write_text('{"list_id": "TEST1"}', encoding="utf-8")
        _reset_popularity_state(monkeypatch, csv_path)
        after = compute_domain_provenance("https://ilcorrispondente.blogspot.com")
        assert (before.value, before.confidence) == (after.value, after.confidence) == (60.0, 1.0)
