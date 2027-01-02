"""Tests for cats.calibration.add_low_tail — no network: every feed is a fake response."""

import ast
import csv
import json
import os
import re
import shutil
import signal
import subprocess
import sys
from datetime import date
from pathlib import Path

import httpx
import pytest

import cats.calibration.add_low_tail as mod
from cats.calibration.collect_rss import _read_jsonl

REPO_DATA = Path(__file__).resolve().parents[2] / "data"
TODAY = date(2027, 2, 1)
HEADER = "domain,name,mbfc_rating,mbfc_url,retrieved,site_url,rss_url,source_type"

RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Fake</title>
  <item><title>Uno</title><description>Primo.</description><pubDate>Mon, 04 Jan 2027 08:00:00 GMT</pubDate></item>
  <item><title>Due</title><description>Secondo.</description><pubDate>Tue, 05 Jan 2027 09:30:00 GMT</pubDate></item>
  <item><title>Tre</title><description>Terzo.</description><pubDate>Wed, 06 Jan 2027 10:15:00 GMT</pubDate></item>
</channel></rss>"""

HOMEPAGE_WITH_FEED = """<html><head>
<link rel="stylesheet" href="/s.css">
<link rel="alternate" type="application/rss+xml" title="Feed" href="/feed/">
</head><body>ciao</body></html>"""


# ── Helpers ────────────────────────────────────────────────────────────────
def _data_dir(tmp_path: Path) -> Path:
    d = tmp_path / "data"
    d.mkdir()
    # CRLF like the real rating CSVs, LF like the real labels.jsonl.
    (d / "ratings.csv").write_bytes(b"domain,rating\r\nknown.example,High\r\n")
    (d / "ratings_provenance.csv").write_bytes(
        b"domain,rating,mbfc_url,retrieved\r\n"
        b"known.example,High,https://mediabiasfactcheck.com/known/,2026-07-02\r\n"
    )
    (d / "labels.jsonl").write_bytes(
        (
            json.dumps(
                {
                    "source_id": "Known",
                    "source_type": "news",
                    "label": 85.0,
                    "url": "https://www.known.example",
                    "rss": "https://known.example/feed/",
                }
            )
            + "\n"
        ).encode()
    )
    (d / "disinfo_sources.csv").write_text("domain,impersonated_outlet\nclone.example,Known\n", encoding="utf-8")
    return d


def _vals(domain="nuova.example", **kw) -> list:
    vals = {
        "domain": domain,
        "name": "",
        "mbfc_rating": "Very Low",
        "mbfc_url": f"https://mediabiasfactcheck.com/{domain.split('.')[0]}/",
        "retrieved": "2027-01-15",
        "site_url": f"https://{domain}",
        "rss_url": f"https://{domain}/feed/",
        "source_type": "",
    }
    vals.update(kw)
    return [vals[c] for c in HEADER.split(",")]


def _row(domain="nuova.example", **kw) -> str:
    return ",".join(_vals(domain, **kw))


def _candidates(tmp_path: Path, *rows: str, header: str = HEADER) -> Path:
    p = tmp_path / "candidates.csv"
    p.write_text("\n".join((header,) + rows) + "\n", encoding="utf-8")
    return p


def _fetch(handler):
    """A fetch that goes through the tool's own guarded_fetch (real fetch_feed), on fake responses."""

    def fetch(url: str) -> str:
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            return mod.guarded_fetch(url, client)

    return fetch


def _ok_handler(request):
    return httpx.Response(200, text=RSS)


@pytest.fixture(autouse=True)
def _no_curl(monkeypatch):
    """fetch_feed retries a 403 through curl: keep that off the network in tests."""
    monkeypatch.setattr("cats.calibration.collect_rss.shutil.which", lambda name: None)


def _run(tmp_path, data, cand, handler=_ok_handler, apply=False, capsys=None):
    argv = ["--candidates", str(cand), "--data-dir", str(data)]
    if apply:
        argv.append("--apply")
    rc = mod.main(argv, fetch=_fetch(handler), today=TODAY)
    out = capsys.readouterr().out if capsys else ""
    return rc, out


def _snapshot(data: Path):
    return {p.name: p.read_bytes() for p in sorted(data.iterdir())}


def _log_rows(data: Path):
    with (data / mod.LOG_FILE).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


# ── Valid row ──────────────────────────────────────────────────────────────
def test_valid_row_dry_run_is_addable_and_writes_nothing(tmp_path, capsys):
    data = _data_dir(tmp_path)
    before = _snapshot(data)
    rc, out = _run(tmp_path, data, _candidates(tmp_path, _row()), capsys=capsys)
    assert rc == 0
    assert "AGGIUNGIBILE" in out and "nuova.example" in out
    assert "articoli nel feed: 3" in out
    assert "PROVA: nessun file è stato modificato" in out
    assert _snapshot(data) == before
    assert not (data / mod.LOG_FILE).exists()


def test_valid_row_apply_appends_to_all_three_files_and_logs(tmp_path, capsys):
    data = _data_dir(tmp_path)
    before = _snapshot(data)
    rc, out = _run(tmp_path, data, _candidates(tmp_path, _row(name="Nuova Fonte")), apply=True, capsys=capsys)
    assert rc == 0 and "AGGIUNTA" in out
    assert "non entrano nel giudizio di gennaio 2027" in out

    for name in ("ratings.csv", "ratings_provenance.csv", "labels.jsonl"):
        assert (data / name).read_bytes().startswith(before[name]), name  # existing bytes untouched
    assert (data / "ratings.csv").read_bytes()[len(before["ratings.csv"]) :] == b"nuova.example,Very Low\r\n"
    assert (data / "ratings_provenance.csv").read_bytes()[len(before["ratings_provenance.csv"]) :] == (
        b"nuova.example,Very Low,https://mediabiasfactcheck.com/nuova/,2027-01-15\r\n"
    )
    new_label = (data / "labels.jsonl").read_bytes()[len(before["labels.jsonl"]) :]
    assert new_label.endswith(b"\n") and not new_label.endswith(b"\r\n")
    assert json.loads(new_label) == {
        "source_id": "Nuova Fonte",
        "source_type": "news",
        "label": 10.0,
        "url": "https://nuova.example",
        "rss": "https://nuova.example/feed/",
    }
    log = _log_rows(data)
    assert log == [
        {
            "date": "2027-02-01",
            "domain": "nuova.example",
            "outcome": "aggiunta",
            "reason": "rating Very Low; feed https://nuova.example/feed/",
        }
    ]


def test_low_maps_to_30_and_rating_case_is_accepted(tmp_path, capsys):
    data = _data_dir(tmp_path)
    cand = _candidates(tmp_path, _row("a.example", mbfc_rating="LOW"), _row("b.example", mbfc_rating="very low"))
    _run(tmp_path, data, cand, apply=True, capsys=capsys)
    labels = [json.loads(line) for line in (data / "labels.jsonl").read_text().splitlines()][1:]
    assert [r["label"] for r in labels] == [30.0, 10.0]
    assert (data / "ratings.csv").read_text().splitlines()[-2:] == ["a.example,Low", "b.example,Very Low"]


# ── Duplicates ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize("domain", ["known.example", "WWW.Known.Example", "https://www.known.example/path"])
def test_duplicate_by_normalised_host(tmp_path, capsys, domain):
    data = _data_dir(tmp_path)
    row = _row(
        domain,
        mbfc_url="https://mediabiasfactcheck.com/known/",
        site_url="https://www.known.example",
        rss_url="https://other.example/feed/",  # so that only the host can match
    )
    rc, out = _run(tmp_path, data, _candidates(tmp_path, row), capsys=capsys)
    assert rc == 0
    assert "GIÀ PRESENTE" in out and "known.example" in out and "labels.jsonl" in out


def test_domain_only_in_disinfo_registry_is_not_a_duplicate(tmp_path, capsys):
    """disinfo_sources.csv is not read: being listed there is not a reason to skip (protocol: rating alone)."""
    data = _data_dir(tmp_path)
    _, out = _run(tmp_path, data, _candidates(tmp_path, _row("clone.example")), capsys=capsys)
    assert "AGGIUNGIBILE" in out and "disinfo" not in out


def test_disinfo_registry_is_never_opened(tmp_path, capsys, monkeypatch):
    data = _data_dir(tmp_path)
    opened = []
    real_open = Path.open

    def spy(self, *a, **kw):
        opened.append(self.name)
        return real_open(self, *a, **kw)

    monkeypatch.setattr(Path, "open", spy)
    real_read = Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **kw: opened.append(self.name) or real_read(self, *a, **kw))
    _run(tmp_path, data, _candidates(tmp_path, _row("clone.example")), apply=True, capsys=capsys)
    assert "disinfo_sources.csv" not in opened and "labels.jsonl" in opened


def test_duplicate_feed_and_name_and_within_the_same_file(tmp_path, capsys):
    data = _data_dir(tmp_path)
    cand = _candidates(
        tmp_path,
        _row("a.example", rss_url="https://known.example/feed"),  # same feed as Known
        _row("b.example", name="known"),  # same source_id as Known (case-insensitive): input conflict
        _row("c.example"),
        _row("www.c.example", site_url="https://c.example"),  # repeats row 4 by host
    )
    _, out = _run(tmp_path, data, cand, capsys=capsys)
    blocks = re.split(r"^riga ", out, flags=re.M)[1:]
    assert "GIÀ PRESENTE" in blocks[0] and "feed" in blocks[0]
    assert "NON VALIDA" in blocks[1] and "nome già usato da un'altra fonte" in blocks[1]
    assert "AGGIUNGIBILE" in blocks[2]
    assert "GIÀ PRESENTE" in blocks[3] and "ripete la riga 4 di questo file" in blocks[3]


# ── Rating not allowed / incomplete row ────────────────────────────────────
@pytest.mark.parametrize("rating", ["Mixed", "High", "Mostly Factual", "Very  Low", "10", "Bassa"])
def test_rating_not_allowed_is_rejected(tmp_path, capsys, rating):
    data = _data_dir(tmp_path)
    before = _snapshot(data)
    _, out = _run(tmp_path, data, _candidates(tmp_path, _row(mbfc_rating=rating)), apply=True, capsys=capsys)
    assert "NON VALIDA" in out and "rating non ammesso" in out
    assert {k: v for k, v in _snapshot(data).items() if k != mod.LOG_FILE} == before
    assert _log_rows(data)[0]["outcome"] == "non valida"


@pytest.mark.parametrize(
    "field,expected",
    [
        ("mbfc_rating", "manca il rating MBFC"),
        ("mbfc_url", "manca l'indirizzo della pagina MBFC"),
        ("retrieved", "manca la data di lettura"),
        ("site_url", "manca l'indirizzo del sito"),
    ],
)
def test_incomplete_row_is_rejected(tmp_path, capsys, field, expected):
    data = _data_dir(tmp_path)
    calls = []
    _, out = _run(
        tmp_path,
        data,
        _candidates(tmp_path, _row(**{field: ""})),
        handler=lambda r: calls.append(r) or httpx.Response(200, text=RSS),
        capsys=capsys,
    )
    assert "NON VALIDA" in out and "riga incompleta" in out and expected in out
    assert calls == []  # an incomplete row is never fetched


@pytest.mark.parametrize(
    "kw,expected",
    [
        ({"mbfc_url": "https://example.org/rating"}, "non è una pagina di mediabiasfactcheck.com"),
        ({"retrieved": "15/01/2027"}, "data di lettura non valida"),
        ({"retrieved": "20270115"}, "data di lettura non valida"),
        ({"retrieved": "2027-W02-5"}, "data di lettura non valida"),
        ({"retrieved": "2027-02-31"}, "data di lettura non valida"),
        ({"retrieved": "2027-02-03"}, "data di lettura nel futuro"),
        ({"site_url": "http://[bad"}, "site_url non è un indirizzo http(s)"),
        ({"rss_url": "http://[::1"}, "rss_url non è un indirizzo http(s)"),
        ({"mbfc_url": "https://[x"}, "non è una pagina di mediabiasfactcheck.com"),
        ({"domain": "=cmd|x", "site_url": "https://x.example"}, "non è un nome di sito valido"),
        ({"domain": "localhost", "site_url": "https://localhost"}, "non è un nome di sito valido"),
        ({"mbfc_url": "https://mediabiasfactcheck.com/x/\n,evil.example,High"}, "a capo"),
        ({"rss_url": "https://mediabiasfactcheck.com/mb/feed/"}, "rss_url è un indirizzo di MBFC"),
        (
            {"domain": "mediabiasfactcheck.com", "site_url": "https://mediabiasfactcheck.com"},
            "il dominio è quello di MBFC",
        ),
        ({"site_url": "https://other.example"}, "non coincidono"),
        ({"rss_url": "ftp://nuova.example/feed"}, "rss_url non è un indirizzo http(s)"),
        ({"source_type": "blog"}, "source_type non ammesso"),
        ({"name": "=HYPERLINK(1)"}, "il nome (name) non può cominciare"),
        ({"name": "@cmd"}, "il nome (name) non può cominciare"),
        ({"name": "A\u2028B"}, "carattere di controllo"),
        ({"rss_url": "https://mediabiasfactcheck.com%2f.nuova.example/feed"}, "rss_url non è un indirizzo"),
    ],
)
def test_invalid_fields_are_rejected(tmp_path, capsys, kw, expected):
    data = _data_dir(tmp_path)
    calls = []
    handler = lambda r: calls.append(r) or httpx.Response(200, text=RSS)  # noqa: E731
    p = tmp_path / "c.csv"
    with p.open("w", encoding="utf-8", newline="") as f:  # csv quoting keeps a line break inside one field
        w = csv.writer(f)
        w.writerow(HEADER.split(","))
        w.writerow(_vals(**kw))
    rc, out = _run(tmp_path, data, p, handler=handler, apply=True, capsys=capsys)
    assert rc == 0 and "NON VALIDA" in out and expected in out
    assert calls == []  # an invalid row is never fetched
    for name in ("ratings.csv", "ratings_provenance.csv", "labels.jsonl"):
        assert b"evil" not in (data / name).read_bytes() and b"cmd" not in (data / name).read_bytes()


def test_retrieved_today_local_time_after_utc_midnight_is_accepted(tmp_path, capsys):
    data = _data_dir(tmp_path)
    _, out = _run(tmp_path, data, _candidates(tmp_path, _row(retrieved="2027-02-02")), capsys=capsys)
    assert "AGGIUNGIBILE" in out


def _main_err(tmp_path, data, cand, capsys, apply=False):
    argv = ["--candidates", str(cand), "--data-dir", str(data)] + (["--apply"] if apply else [])
    rc = mod.main(argv, fetch=_fetch(_ok_handler), today=TODAY)
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


def test_missing_required_column_stops_with_an_italian_message(tmp_path, capsys):
    data = _data_dir(tmp_path)
    cand = _candidates(tmp_path, "nuova.example,Very Low", header="domain,mbfc_rating")
    rc, out, err = _main_err(tmp_path, data, cand, capsys)
    assert rc == 2 and out == ""
    assert err.startswith("ERRORE:") and "mancano le colonne" in err and "mbfc_url" in err
    assert "low_tail_candidates_template.csv" in err and "usage" not in err


@pytest.mark.parametrize(
    "content,expected",
    [
        ("domain,name\n".encode("cp1252") + "caffè.example,Caffè".encode("cp1252"), "non è in UTF-8"),
        (HEADER.encode("utf-16"), "non è in UTF-8"),
        (b"", "è vuoto"),
        (HEADER.replace(",", "\t").encode(), "mancano le colonne"),
    ],
)
def test_unreadable_candidates_file_gives_an_italian_message(tmp_path, capsys, content, expected):
    data = _data_dir(tmp_path)
    cand = tmp_path / "bad.csv"
    cand.write_bytes(content)
    rc, _, err = _main_err(tmp_path, data, cand, capsys)
    assert rc == 2 and expected in err and "Traceback" not in err and "usage" not in err


def test_missing_candidates_file_names_the_template(tmp_path, capsys):
    rc, _, err = _main_err(tmp_path, _data_dir(tmp_path), tmp_path / "nope.csv", capsys)
    assert rc == 2 and "non trovo il file delle candidate" in err and "template" in err


def test_registry_csv_without_domain_column_stops(tmp_path, capsys):
    data = _data_dir(tmp_path)
    (data / "ratings.csv").write_text("domain;rating\nknown.example;High\n", encoding="utf-8")
    rc, _, err = _main_err(tmp_path, data, _candidates(tmp_path, _row()), capsys)
    assert rc == 2 and "non ha la colonna 'domain'" in err


def test_malformed_labels_jsonl_names_the_line(tmp_path, capsys):
    data = _data_dir(tmp_path)
    with (data / "labels.jsonl").open("a", encoding="utf-8") as f:
        f.write("{broken\n")
    rc, _, err = _main_err(tmp_path, data, _candidates(tmp_path, _row()), capsys)
    assert rc == 2 and "riga 2" in err and "non è una riga JSON valida" in err


def test_semicolon_csv_with_bom_and_blank_rows(tmp_path, capsys):
    data = _data_dir(tmp_path)
    p = tmp_path / "excel.csv"
    p.write_text(
        "\ufeff" + HEADER.replace(",", ";") + "\n" + _row().replace(",", ";") + "\n;;;;;;;\n", encoding="utf-8"
    )
    _, out = _run(tmp_path, data, p, capsys=capsys)
    assert "AGGIUNGIBILE" in out and "Righe esaminate: 1" in out


# ── Feed not fetchable / not parseable ─────────────────────────────────────
def test_feed_not_fetchable_http_error(tmp_path, capsys):
    data = _data_dir(tmp_path)
    _, out = _run(
        tmp_path, data, _candidates(tmp_path, _row()), handler=lambda r: httpx.Response(404), apply=True, capsys=capsys
    )
    assert "SALTATA" in out and "feed non scaricabile" in out and "HTTP 404" in out
    assert _log_rows(data)[0]["reason"].startswith("feed non scaricabile")


def test_feed_not_fetchable_connection_error(tmp_path, capsys):
    data = _data_dir(tmp_path)

    def handler(request):
        raise httpx.ConnectError("no route", request=request)

    _, out = _run(tmp_path, data, _candidates(tmp_path, _row()), handler=handler, capsys=capsys)
    assert "feed non scaricabile" in out and "connessione non riuscita" in out


def test_feed_on_internal_address_is_refused(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr("cats.core.url_guard._resolve_host", lambda host: ["10.0.0.5"])
    data = _data_dir(tmp_path)
    calls = []
    _, out = _run(
        tmp_path,
        data,
        _candidates(tmp_path, _row()),
        handler=lambda r: calls.append(r) or httpx.Response(200, text=RSS),
        capsys=capsys,
    )
    assert "feed non scaricabile" in out and "indirizzo non pubblico" in out
    assert calls == []  # refused before any request


@pytest.mark.parametrize(
    "body,expected",
    [
        ("<html><body>Not a feed</body></html>", "feed non interpretabile"),
        ('<?xml version="1.0"?><!DOCTYPE rss><rss><channel><item/></channel></rss>', "contiene una DTD"),
        ('<?xml version="1.0"?><rss><channel><title>empty</title></channel></rss>', "nessun articolo (<item>"),
        ('<?xml version="1.0"?><rss><channel><item><title>no date</title></item></channel></rss>', "nessun articolo"),
    ],
)
def test_feed_not_parseable(tmp_path, capsys, body, expected):
    data = _data_dir(tmp_path)
    _, out = _run(
        tmp_path, data, _candidates(tmp_path, _row()), handler=lambda r: httpx.Response(200, text=body), capsys=capsys
    )
    assert "SALTATA" in out and "feed non interpretabile" in out and expected in out


def test_feed_discovered_from_homepage_when_rss_url_is_empty(tmp_path, capsys):
    data = _data_dir(tmp_path)

    def handler(request):
        if request.url.path == "/feed/":
            return httpx.Response(200, text=RSS)
        return httpx.Response(200, text=HOMEPAGE_WITH_FEED)

    _, out = _run(tmp_path, data, _candidates(tmp_path, _row(rss_url="")), handler=handler, apply=True, capsys=capsys)
    assert "AGGIUNTA" in out and "feed trovato nella homepage: https://nuova.example/feed/" in out
    assert json.loads((data / "labels.jsonl").read_text().splitlines()[-1])["rss"] == "https://nuova.example/feed/"


def test_no_feed_given_and_none_on_homepage_is_skipped(tmp_path, capsys):
    data = _data_dir(tmp_path)
    handler = lambda r: httpx.Response(200, text="<html><head></head></html>")  # noqa: E731
    _, out = _run(tmp_path, data, _candidates(tmp_path, _row(rss_url="")), handler=handler, capsys=capsys)
    assert "SALTATA" in out and "feed non trovato" in out and "scrivi tu l'indirizzo del feed in rss_url" in out


def test_default_fetch_uses_httpx_client(tmp_path, capsys, monkeypatch):
    """Without an injected fetch, main builds its own client (patched here to fake responses)."""
    real_client = httpx.Client

    def patched_client(**kwargs):
        kwargs.pop("timeout", None)
        return real_client(transport=httpx.MockTransport(_ok_handler), **kwargs)

    monkeypatch.setattr(mod.httpx, "Client", patched_client)
    data = _data_dir(tmp_path)
    assert mod.main(["--candidates", str(_candidates(tmp_path, _row())), "--data-dir", str(data)], today=TODAY) == 0
    assert "AGGIUNGIBILE" in capsys.readouterr().out


# ── Re-run ─────────────────────────────────────────────────────────────────
def test_rerun_adds_no_duplicate_and_changes_no_existing_row(tmp_path, capsys):
    data = _data_dir(tmp_path)
    cand = _candidates(tmp_path, _row("a.example"), _row("b.example", mbfc_rating="Mixed"), _row("c.example"))
    _run(tmp_path, data, cand, apply=True, capsys=capsys)
    after_first = _snapshot(data)

    _, out = _run(tmp_path, data, cand, apply=True, capsys=capsys)
    after_second = _snapshot(data)
    for name in ("ratings.csv", "ratings_provenance.csv", "labels.jsonl"):
        assert after_second[name] == after_first[name], name
    assert "APPLICATO: 0 fonte/i" in out
    # The log only grows: the first run's lines stay, the second run's are appended.
    assert after_second[mod.LOG_FILE].startswith(after_first[mod.LOG_FILE])
    second = _log_rows(data)[3:]
    assert [r["outcome"] for r in second] == ["già presente", "non valida", "già presente"]


def test_apply_on_copies_of_the_real_data_files_keeps_every_existing_byte(tmp_path, capsys):
    data = tmp_path / "data"
    data.mkdir()
    for name in ("ratings.csv", "ratings_provenance.csv", "labels.jsonl", "disinfo_sources.csv"):
        shutil.copy(REPO_DATA / name, data / name)
    before = _snapshot(data)
    _run(tmp_path, data, _candidates(tmp_path, _row("fonte-finta.example")), apply=True, capsys=capsys)
    for name in ("ratings.csv", "ratings_provenance.csv", "labels.jsonl"):
        new = (data / name).read_bytes()
        assert new.startswith(before[name]) and new.count(b"\n") == before[name].count(b"\n") + 1, name
    assert (data / "disinfo_sources.csv").read_bytes() == before["disinfo_sources.csv"]


def test_file_without_final_newline_gets_one_before_the_new_row(tmp_path, capsys):
    data = _data_dir(tmp_path)
    (data / "ratings.csv").write_bytes(b"domain,rating\r\nknown.example,High")
    _run(tmp_path, data, _candidates(tmp_path, _row()), apply=True, capsys=capsys)
    assert (data / "ratings.csv").read_bytes() == b"domain,rating\r\nknown.example,High\r\nnuova.example,Very Low\r\n"


# ── Rating alone: no score, signal or publishing frequency ─────────────────
def test_order_is_the_file_order(tmp_path, capsys):
    data = _data_dir(tmp_path)
    domains = ["zeta.example", "alfa.example", "mu.example"]
    _, out = _run(tmp_path, data, _candidates(tmp_path, *(_row(d) for d in domains)), capsys=capsys)
    assert re.findall(r"^riga \d+\s+(\S+)", out, flags=re.M) == domains


def test_no_cats_score_or_signal_is_computed_or_shown(tmp_path, capsys):
    data = _data_dir(tmp_path)
    cand = _candidates(tmp_path, _row("a.example"), _row("b.example", mbfc_rating="Mixed"), _row("known.example"))
    root = Path(mod.__file__).resolve().parents[1]
    forbidden_dirs = [str(root / p) for p in ("signals", "scoring", "pipeline", "api")] + [
        str(root / "lite.py"),
        str(root / "calibration" / "build_dataset.py"),
        str(root / "calibration" / "evaluate.py"),
    ]
    called = set()

    def profiler(frame, event, arg):
        if event == "call":
            fn = frame.f_code.co_filename
            if any(fn.startswith(d) for d in forbidden_dirs):
                called.add(f"{fn}:{frame.f_code.co_name}")

    sys.setprofile(profiler)
    try:
        _run(tmp_path, data, cand, apply=True, capsys=None)
    finally:
        sys.setprofile(None)
    out = capsys.readouterr().out
    assert called == set(), called

    low = out.replace(str(tmp_path), "<tmp>").lower()
    for word in ("score", "punteggio", "segnal", "signal", "silence", "silenzio", "volatil", "coherence", "gaming"):
        assert word not in low, word
    for word in ("frequen", "banda", "band"):
        assert word not in low, word
    # No item date or time from the feed is shown.
    for stamp in ("2027-01-04", "2027-01-05", "2027-01-06", "04 jan", "08:00", "09:30", "10:15"):
        assert stamp not in low, stamp
    log = (data / mod.LOG_FILE).read_text(encoding="utf-8").lower()
    assert "2027-01-0" not in log


def test_module_imports_no_scoring_or_signal_code():
    tree = ast.parse(Path(mod.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
        elif isinstance(node, ast.Import):
            imported.update(a.name for a in node.names)
    bad = {m for m in imported if m.startswith(("cats.signals", "cats.scoring", "cats.pipeline", "cats.lite"))}
    assert bad == set()
    assert "disinfo" not in " ".join(sorted(imported))


# ── Review round 1: robustness ─────────────────────────────────────────────
@pytest.mark.parametrize("fail_on", [2, 3, 4])
def test_apply_is_all_or_nothing(tmp_path, capsys, monkeypatch, fail_on):
    data = _data_dir(tmp_path)
    before = _snapshot(data)
    real = mod._append
    calls = {"n": 0}

    def flaky(path, text):
        calls["n"] += 1
        if calls["n"] == fail_on:
            real(path, text[:5])  # a partial write, then the failure
            raise OSError("disk full")
        return real(path, text)

    monkeypatch.setattr(mod, "_append", flaky)
    rc, out, err = _main_err(tmp_path, data, _candidates(tmp_path, _row()), capsys, apply=True)
    assert rc == 2 and "Le righe nuove non sono state aggiunte" in err
    assert _snapshot(data) == before  # byte-identical, no log, no lock

    monkeypatch.setattr(mod, "_append", real)
    rc, out, _ = _main_err(tmp_path, data, _candidates(tmp_path, _row()), capsys, apply=True)
    assert rc == 0 and "AGGIUNTA" in out  # the re-run adds it: no half-added source left behind


def _apply_main(tmp_path, data, domain="nuova.example"):
    argv = ["--candidates", str(_candidates(tmp_path, _row(domain))), "--data-dir", str(data), "--apply"]
    return mod.main(argv, fetch=_fetch(_ok_handler), today=TODAY)


def _killed_after(monkeypatch, tmp_path, data, n):
    """Leave data/ as a run killed outright after ``n`` appends would: lock present, nothing undone."""
    real, calls = mod._append, {"n": 0}

    def dying(path, text):
        if calls["n"] == n:
            raise KeyboardInterrupt
        calls["n"] += 1
        real(path, text)
        if n == 4 and calls["n"] == 4:
            raise KeyboardInterrupt

    def no_undo(writes):
        raise OSError("killed")

    with monkeypatch.context() as m:
        m.setattr(mod, "_append", dying)
        m.setattr(mod, "_undo_all", no_undo)
        assert _apply_main(tmp_path, data) == 2
    assert (data / mod.LOCK_FILE).exists()


@pytest.mark.parametrize("n", [0, 1, 2, 3, 4])
@pytest.mark.parametrize("domain", ["nuova.example", "altra.example"])
def test_after_a_kill_nothing_is_touched_until_the_maintainer_has_looked(tmp_path, capsys, monkeypatch, n, domain):
    data = _data_dir(tmp_path)
    _killed_after(monkeypatch, tmp_path, data, n)
    with (data / "labels.jsonl").open("ab") as f:  # and a legitimate edit made since
        f.write(b'{"source_id": "X", "url": "https://x.example"}\n')
    halfway = _snapshot(data)
    capsys.readouterr()
    for apply in (False, True):  # same or different candidates: same refusal, every byte left as it is
        rc, out, err = _main_err(tmp_path, data, _candidates(tmp_path, _row(domain)), capsys, apply=apply)
        assert rc == 2 and out == "" and "non ha toccato nessun file" in err
        assert "git restore" in err and "NON usare git restore" in err and "nuova.example" in err
        assert _snapshot(data) == halfway


@pytest.mark.parametrize("content", [b"", b"null", b"[1]", b'[{"path": "/etc/hosts", "size": 1}]', b"\xff\x00"])
def test_lock_content_is_never_trusted(tmp_path, capsys, content):
    data = _data_dir(tmp_path)
    (data / mod.LOCK_FILE).write_bytes(content)
    before = _snapshot(data)
    rc, _, _ = _main_err(tmp_path, data, _candidates(tmp_path, _row()), capsys, apply=True)
    assert rc == 2 and _snapshot(data) == before


def test_copied_data_dir_never_reaches_the_original(tmp_path, capsys, monkeypatch):
    data = _data_dir(tmp_path)
    _killed_after(monkeypatch, tmp_path, data, 2)
    before = _snapshot(data)
    copy = tmp_path / "copy"
    shutil.copytree(data, copy)
    assert _main_err(tmp_path, copy, _candidates(tmp_path, _row()), capsys, apply=True)[0] == 2
    assert _snapshot(data) == before and _snapshot(copy) == before


@pytest.mark.parametrize("during", ["check", "append"])
def test_a_second_apply_is_refused_while_the_first_runs(tmp_path, capsys, monkeypatch, during):
    data = _data_dir(tmp_path)
    second = []
    target = {"check": "load_registry", "append": "_append"}[during]
    real = getattr(mod, target)

    def interleaved(*a):
        if not second:
            second.append(None)
            second[0] = _apply_main(tmp_path, data)
        return real(*a)

    monkeypatch.setattr(mod, target, interleaved)
    assert _apply_main(tmp_path, data) == 0
    assert second == [2]
    for name in ("ratings.csv", "ratings_provenance.csv", "labels.jsonl"):
        assert (data / name).read_text(encoding="utf-8").count("\n") == (3 if name != "labels.jsonl" else 2), name
    assert len(_log_rows(data)) == 1 and not (data / mod.LOCK_FILE).exists()


@pytest.mark.parametrize("tamper", ["extra row", "shortened", "deleted"])
def test_undo_checks_every_file_before_cutting_any(tmp_path, capsys, monkeypatch, tamper):
    data = _data_dir(tmp_path)
    labels = data / "labels.jsonl"
    real, state = mod._append, {}

    def failing(path, text):
        if path.name == mod.LOG_FILE:  # three files written; another program changes the last one; then we fail
            if tamper == "extra row":
                labels.write_bytes(labels.read_bytes() + b"other\n")
            elif tamper == "shortened":
                labels.write_bytes(labels.read_bytes()[:10])
            else:
                labels.unlink()
            state.update(_snapshot(data))
            raise OSError("disk full")
        real(path, text)

    monkeypatch.setattr(mod, "_append", failing)
    rc, _, err = _main_err(tmp_path, data, _candidates(tmp_path, _row()), capsys, apply=True)
    assert rc == 2 and "NON sono tornati come prima" in err and "git diff" in err
    assert _snapshot(data) == state and mod.LOCK_FILE in state  # nothing cut, lock kept


def test_ctrl_c_is_undone_and_a_second_ctrl_c_keeps_the_lock(tmp_path, capsys, monkeypatch):
    data = _data_dir(tmp_path)
    before = _snapshot(data)
    real = mod._append

    def interrupted(path, text):
        real(path, text)
        if path.name == "labels.jsonl":
            raise KeyboardInterrupt

    monkeypatch.setattr(mod, "_append", interrupted)
    assert _apply_main(tmp_path, data) == 2
    assert _snapshot(data) == before
    monkeypatch.setattr(mod._Write, "undo", lambda self: (_ for _ in ()).throw(KeyboardInterrupt()))
    assert _apply_main(tmp_path, data) == 2
    assert (data / mod.LOCK_FILE).exists()


def test_input_error_during_apply_releases_the_lock(tmp_path, capsys):
    data = _data_dir(tmp_path)
    before = _snapshot(data)
    empty = tmp_path / "empty.csv"
    empty.write_bytes(b"")
    assert _main_err(tmp_path, data, empty, capsys, apply=True)[0] == 2
    assert _snapshot(data) == before


@pytest.mark.parametrize("host", ["mediabiasfactcheck.com", "www.mediabiasfactcheck.com", "MediaBiasFactCheck.com."])
@pytest.mark.parametrize("rss", ["https://nuova.example/feed/", ""])
def test_redirect_to_mbfc_is_refused_before_it_is_requested(tmp_path, capsys, host, rss):
    data = _data_dir(tmp_path)
    hosts = []

    def handler(request):
        hosts.append(request.url.host)
        return httpx.Response(302, headers={"location": f"https://{host}/feed/"})

    _, out = _run(tmp_path, data, _candidates(tmp_path, _row(rss_url=rss)), handler=handler, capsys=capsys)
    assert "SALTATA" in out and "rimanda a un indirizzo di MBFC" in out
    assert hosts == ["nuova.example"]


def test_curl_fallback_does_not_follow_a_redirect_to_mbfc(tmp_path, capsys, monkeypatch):
    requested = []

    def fake_curl(cmd, **kw):
        requested.append(cmd[-1])
        return subprocess.CompletedProcess(cmd, 0, b"", b"302 https://mediabiasfactcheck.com/feed/")

    monkeypatch.setattr("cats.calibration.collect_rss.shutil.which", lambda name: "/usr/bin/curl")
    monkeypatch.setattr("cats.calibration.collect_rss.subprocess.run", fake_curl)
    data = _data_dir(tmp_path)
    _, out = _run(tmp_path, data, _candidates(tmp_path, _row()), handler=lambda r: httpx.Response(403), capsys=capsys)
    assert "SALTATA" in out and requested == ["https://nuova.example/feed/"]


def test_raw_domain_of_an_invalid_row_never_reaches_report_or_log(tmp_path, capsys):
    data = _data_dir(tmp_path)
    cand = _candidates(tmp_path, _row("=cmd|x", site_url="https://x.example"), _row("a\x00b.example"))
    _run(tmp_path, data, cand, apply=True, capsys=capsys)
    assert [r["domain"] for r in _log_rows(data)] == ["(dominio non valido)"] * 2
    assert b"\x00" not in (data / mod.LOG_FILE).read_bytes()


def test_redirect_without_location_and_invalid_url_are_per_row_skips(tmp_path, capsys):
    data = _data_dir(tmp_path)

    def handler(request):
        if request.url.host == "a.example":
            return httpx.Response(302)  # no Location header
        raise httpx.InvalidURL("bad port")

    cand = _candidates(tmp_path, _row("a.example"), _row("b.example"), _row("c.example"))
    rc, out = _run(tmp_path, data, cand, handler=handler, capsys=capsys)
    assert rc == 0
    blocks = re.split(r"^riga ", out, flags=re.M)[1:]
    assert len(blocks) == 3
    assert "SALTATA" in blocks[0] and "reindirizzamento senza indirizzo" in blocks[0]
    assert all("feed non scaricabile" in b for b in blocks[1:])
    assert all("errore (InvalidURL)" in b for b in blocks[1:])


def test_unexpected_error_on_one_row_does_not_stop_the_others(tmp_path, capsys, monkeypatch):
    data = _data_dir(tmp_path)
    real = mod.check_fields

    def boom(c, today):
        if c.get("domain") == "a.example":
            raise RuntimeError("boom")
        return real(c, today)

    monkeypatch.setattr(mod, "check_fields", boom)
    _, out = _run(tmp_path, data, _candidates(tmp_path, _row("a.example"), _row("b.example")), capsys=capsys)
    assert "errore inatteso" in out and "AGGIUNGIBILE" in out


@pytest.mark.parametrize(
    "domain,site",
    [("known.example.", "https://known.example./"), ("WWW.KNOWN.EXAMPLE", "https://www.known.example")],
)
def test_trailing_dot_and_case_match_the_existing_host(tmp_path, capsys, domain, site):
    data = _data_dir(tmp_path)
    _, out = _run(tmp_path, data, _candidates(tmp_path, _row(domain, site_url=site)), capsys=capsys)
    assert "GIÀ PRESENTE" in out


def test_idn_and_punycode_are_the_same_host(tmp_path, capsys):
    data = _data_dir(tmp_path)
    cand = _candidates(
        tmp_path,
        _row("bücher.example", site_url="https://bücher.example", rss_url="https://bücher.example/feed/"),
        _row("xn--bcher-kva.example", site_url="https://xn--bcher-kva.example", rss_url="https://x.example/f"),
    )
    _, out = _run(tmp_path, data, cand, apply=True, capsys=capsys)
    blocks = re.split(r"^riga ", out, flags=re.M)[1:]
    assert "AGGIUNTA" in blocks[0] and "GIÀ PRESENTE" in blocks[1]
    assert (data / "ratings.csv").read_text().splitlines()[-1] == "xn--bcher-kva.example,Very Low"


def test_subdomain_of_a_present_host_is_addable_with_a_note(tmp_path, capsys):
    data = _data_dir(tmp_path)
    _, out = _run(tmp_path, data, _candidates(tmp_path, _row("m.known.example")), capsys=capsys)
    assert "AGGIUNGIBILE" in out and "dominio collegato (known.example)" in out


def test_same_feed_over_http_and_https_is_a_duplicate(tmp_path, capsys):
    data = _data_dir(tmp_path)
    _, out = _run(tmp_path, data, _candidates(tmp_path, _row(rss_url="http://www.known.example/feed")), capsys=capsys)
    assert "GIÀ PRESENTE" in out and "feed" in out


def test_feed_link_on_mbfc_found_on_a_homepage_is_ignored(tmp_path, capsys):
    data = _data_dir(tmp_path)
    page = '<link rel="alternate" type="application/rss+xml" href="https://mediabiasfactcheck.com/feed/">'
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, text=page)

    _, out = _run(tmp_path, data, _candidates(tmp_path, _row(rss_url="")), handler=handler, capsys=capsys)
    assert "feed non trovato" in out
    assert not any("mediabiasfactcheck" in u for u in calls)


# ── Review round 3: nothing the collector cannot read, whatever its origin ──
SEPARATORS = ["\u2028", "\u2029", "\u0085", "&#x2028;", "&#133;", "\x0b", "\x0c", "\x1c", "\x1e"]


@pytest.mark.parametrize("sep", SEPARATORS)
def test_discovered_feed_with_a_line_separator_is_ignored(tmp_path, capsys, sep):
    data = _data_dir(tmp_path)
    before = _snapshot(data)
    link = '<link rel="alternate" type="application/rss+xml" href="/{}">'
    pages = {"/": link.format(f"fe{sep}ed")}

    def handler(request):
        return httpx.Response(200, text=pages.get(request.url.path, RSS))

    _, out = _run(tmp_path, data, _candidates(tmp_path, _row(rss_url="")), handler=handler, apply=True, capsys=capsys)
    after = _snapshot(data)
    if "AGGIUNTA" not in out:
        assert "feed non trovato" in out and after["labels.jsonl"] == before["labels.jsonl"]
    assert len(_read_jsonl(data / "labels.jsonl")) == after["labels.jsonl"].count(b"\n")

    pages["/"] += link.format("good/")  # a clean link after the bad one is still used
    _, out = _run(tmp_path, data, _candidates(tmp_path, _row(rss_url="")), handler=handler, apply=True, capsys=capsys)
    assert len(_read_jsonl(data / "labels.jsonl")) == 2


@pytest.mark.parametrize("field", ["source_id", "url", "rss"])
@pytest.mark.parametrize("sep", ["\u2028", "\u0085"])
def test_apply_refuses_any_line_the_collector_could_not_read(tmp_path, capsys, monkeypatch, field, sep):
    """Even if a check upstream missed it: nothing is written and the lock is released."""
    data = _data_dir(tmp_path)
    before = _snapshot(data)
    real = mod.evaluate

    def poisoned(*a):
        verdicts = real(*a)
        verdicts[0].labels_record[field] += sep
        return verdicts

    monkeypatch.setattr(mod, "evaluate", poisoned)
    rc, _, err = _main_err(tmp_path, data, _candidates(tmp_path, _row()), capsys, apply=True)
    assert rc == 2 and "carattere non ammesso" in err
    assert _snapshot(data) == before


@pytest.mark.parametrize("name", ["SIGTERM", "SIGHUP"])
@pytest.mark.parametrize("during", ["evaluate", "_append"])
def test_termination_is_cleaned_up_like_ctrl_c(tmp_path, capsys, monkeypatch, name, during):
    if not hasattr(signal, name):
        pytest.skip(f"no {name} on this platform")
    data = _data_dir(tmp_path)
    before = _snapshot(data)
    handler_before = signal.getsignal(getattr(signal, name))
    real = getattr(mod, during)

    def stopped(*a):
        result = real(*a)
        assert signal.getsignal(getattr(signal, name)) != handler_before  # never signal pytest itself
        os.kill(os.getpid(), getattr(signal, name))
        return result

    monkeypatch.setattr(mod, during, stopped)
    assert _apply_main(tmp_path, data) == 2
    assert _snapshot(data) == before
    assert signal.getsignal(getattr(signal, name)) == handler_before


def test_an_ignored_hangup_stays_ignored(tmp_path, capsys):
    if not hasattr(signal, "SIGHUP"):
        pytest.skip("no SIGHUP on this platform")
    previous = signal.signal(signal.SIGHUP, signal.SIG_IGN)  # what nohup does
    term_before = signal.getsignal(signal.SIGTERM)
    try:
        with mod._termination_as_ctrl_c():
            assert signal.getsignal(signal.SIGHUP) is signal.SIG_IGN
            assert signal.getsignal(signal.SIGTERM) != term_before
        assert signal.getsignal(signal.SIGHUP) is signal.SIG_IGN
        assert signal.getsignal(signal.SIGTERM) == term_before
    finally:
        signal.signal(signal.SIGHUP, previous)


def test_dangling_symlink_lock_stops_the_dry_run_too(tmp_path, capsys):
    data = _data_dir(tmp_path)
    (data / mod.LOCK_FILE).symlink_to(tmp_path / "nowhere")
    for apply in (False, True):
        assert _main_err(tmp_path, data, _candidates(tmp_path, _row()), capsys, apply=apply)[0] == 2


def test_redirect_to_mbfc_does_not_even_resolve_its_name(tmp_path, capsys, monkeypatch):
    resolved = []
    monkeypatch.setattr("cats.core.url_guard._resolve_host", lambda h: resolved.append(h) or ["93.184.216.34"])
    handler = lambda r: httpx.Response(302, headers={"location": "https://mediabiasfactcheck.com/f"})  # noqa: E731
    _run(tmp_path, _data_dir(tmp_path), _candidates(tmp_path, _row()), handler=handler, capsys=capsys)
    assert resolved == ["nuova.example"]


# ── The message after an interruption matches what is on disk ───────────────
DATA_FILES = ("ratings.csv", "ratings_provenance.csv", "labels.jsonl", mod.LOG_FILE)


def _run_interrupted_at(k, tmp_path, data):
    """Run --apply and raise Ctrl-C at the k-th line executed while writing. Returns (rc, reached)."""
    seen = {"n": 0}

    def tracer(frame, event, arg):
        code = frame.f_code
        if code.co_filename != mod.__file__ or code.co_name not in ("apply", "_append", "_exclusive"):
            return None
        if event == "line":
            seen["n"] += 1
            if seen["n"] == k:
                raise KeyboardInterrupt
        return tracer

    old = sys.gettrace()
    sys.settrace(tracer)
    try:
        rc = _apply_main(tmp_path, data)
    finally:
        sys.settrace(old)
    return rc, seen["n"] >= k


def test_message_is_true_wherever_the_run_is_interrupted(tmp_path, capsys):
    outcomes = set()
    for k in range(1, 1000):
        root = tmp_path / str(k)
        root.mkdir()
        data = _data_dir(root)
        before = _snapshot(data)
        rc, reached = _run_interrupted_at(k, root, data)
        captured = capsys.readouterr()
        if not reached:
            break
        after = _snapshot(data)
        unchanged = all(after.get(name) == before.get(name) for name in DATA_FILES)
        if rc == 0:
            outcomes.add("written")
            assert "scritte per intero" in captured.out and captured.err == "", k
            assert all(after[n].count(b"\n") == before.get(n, b"\n").count(b"\n") + 1 for n in DATA_FILES), k
        else:
            outcomes.add("not written")
            assert rc == 2 and "non sono state aggiunte" in captured.err, k
            assert unchanged, k
    else:
        pytest.fail("the run never completed")
    assert outcomes == {"written", "not written"}


def test_error_releasing_the_lock_after_the_write_is_reported_as_written(tmp_path, capsys, monkeypatch):
    data = _data_dir(tmp_path)
    real = Path.unlink

    def locked(self, *a, **kw):
        if self.name == mod.LOCK_FILE:
            raise PermissionError("in use")
        return real(self, *a, **kw)

    monkeypatch.setattr(Path, "unlink", locked)
    rc, out, err = _main_err(tmp_path, data, _candidates(tmp_path, _row()), capsys, apply=True)
    assert rc == 0 and err == "" and "scritte per intero" in out
    assert mod.LOCK_FILE in out and "senza usare git restore" in out  # the lock stayed: say how to remove it
    assert len(_log_rows(data)) == 1 and "nuova.example" in (data / "labels.jsonl").read_text(encoding="utf-8")


def _keep_lock(monkeypatch):
    real = Path.unlink

    def locked(self, *a, **kw):
        if self.name == mod.LOCK_FILE:
            raise PermissionError("in use")
        return real(self, *a, **kw)

    monkeypatch.setattr(Path, "unlink", locked)


@pytest.mark.parametrize("how", ["lock not removable", "killed after the last append"])
def test_lock_left_after_a_complete_write_never_suggests_git_restore(tmp_path, capsys, monkeypatch, how):
    data = _data_dir(tmp_path)
    with monkeypatch.context() as m:
        _keep_lock(m)  # a killed run does not remove its lock either
        if how == "killed after the last append":
            m.setattr(mod, "_written_anyway", lambda *a: 0)  # nor does it print anything
        assert _apply_main(tmp_path, data) == 0
    capsys.readouterr()
    complete = _snapshot(data)
    for apply in (False, True):
        rc, out, err = _main_err(tmp_path, data, _candidates(tmp_path, _row("altra.example")), capsys, apply=apply)
        assert rc == 2 and out == "" and "scritte per intero" in err and "nuova.example" in err
        assert (
            "senza usare git restore" in err and "toglile" not in err and f"cancella solo {data / mod.LOCK_FILE}" in err
        )
        assert _snapshot(data) == complete
    (data / mod.LOCK_FILE).unlink()  # following the advice: the rows stay, and a re-run adds nothing
    rc, out, _ = _main_err(tmp_path, data, _candidates(tmp_path, _row()), capsys, apply=True)
    assert rc == 0 and "GIÀ PRESENTE" in out
    assert (data / "labels.jsonl").read_bytes() == complete["labels.jsonl"]


def test_lock_note_says_complete_only_after_the_last_append(tmp_path, capsys, monkeypatch):
    data = _data_dir(tmp_path)
    real, notes = mod._append, []

    def recording(path, text):
        real(path, text)
        notes.append((data / mod.LOCK_FILE).read_text(encoding="utf-8"))

    monkeypatch.setattr(mod, "_append", recording)
    assert _apply_main(tmp_path, data) == 0
    assert len(notes) == 4 and not any(mod.WRITTEN_NOTE in n for n in notes)


def test_failure_to_note_completion_does_not_undo_the_rows(tmp_path, capsys, monkeypatch):
    data = _data_dir(tmp_path)
    monkeypatch.setattr(mod, "_note_written", lambda lock: (_ for _ in ()).throw(KeyboardInterrupt()))
    rc, out, err = _main_err(tmp_path, data, _candidates(tmp_path, _row()), capsys, apply=True)
    assert rc == 0 and err == "" and "scritte per intero" in out
    assert "nuova.example" in (data / "labels.jsonl").read_text(encoding="utf-8")
    monkeypatch.undo()
    mod._note_written(tmp_path)  # a lock that cannot be written (here a folder) is not an error


def test_ctrl_c_while_the_report_is_printed_says_the_rows_are_written(tmp_path, capsys, monkeypatch):
    data = _data_dir(tmp_path)
    monkeypatch.setattr(mod, "render", lambda *a, **kw: (_ for _ in ()).throw(KeyboardInterrupt()))
    rc, out, err = _main_err(tmp_path, data, _candidates(tmp_path, _row()), capsys, apply=True)
    assert rc == 0 and err == "" and "scritte per intero" in out and mod.LOCK_FILE not in out


# ── Hardening after the last review of the lock note ─────────────────────────
def _leftover_lock(tmp_path, capsys, content: bytes):
    """The steps printed by the next run when a lock with ``content`` was left behind."""
    data = _data_dir(tmp_path)
    (data / mod.LOCK_FILE).write_bytes(content)
    before = _snapshot(data)
    rc, _, err = _main_err(tmp_path, data, _candidates(tmp_path, _row()), capsys, apply=True)
    assert rc == 2 and _snapshot(data) == before
    return err


_OWN_LOCK = f"{mod.LOCK_START}2026-12-23T10:00:00+00:00; fonti che stava aggiungendo: nuova.example"


def test_a_complete_lock_of_our_own_asks_only_to_delete_it(tmp_path, capsys):
    err = _leftover_lock(tmp_path, capsys, (_OWN_LOCK + mod.WRITTEN_NOTE).encode())
    assert "cancella solo" in err and "toglile" not in err


@pytest.mark.parametrize(
    "content",
    [
        (_OWN_LOCK + mod.WRITTEN_NOTE + "\n").encode(),  # the note is not the last thing
        (_OWN_LOCK + mod.WRITTEN_NOTE + " ").encode(),
        (_OWN_LOCK + mod.WRITTEN_NOTE + "; fonti che stava aggiungendo: altra.example").encode(),
        (_OWN_LOCK + mod.WRITTEN_NOTE[:-1]).encode(),  # cut short
        mod.WRITTEN_NOTE.encode(),  # not begun the way the command begins it
        b"\xef\xbb\xbf" + (_OWN_LOCK + mod.WRITTEN_NOTE).encode(),
        b"\xff\xfe" + mod.WRITTEN_NOTE.encode(),
        ("altro " + _OWN_LOCK + mod.WRITTEN_NOTE).encode(),
        (_OWN_LOCK + mod.WRITTEN_NOTE + mod.WRITTEN_NOTE).encode(),  # the note twice
        (mod.LOCK_START + mod.WRITTEN_NOTE).encode(),  # no timestamp, no sources
        (mod.LOCK_START + "2026-12-23T10:00:00+00:00" + mod.WRITTEN_NOTE).encode(),  # no sources
        _OWN_LOCK.encode() + b"\xff" + mod.WRITTEN_NOTE.encode(),  # not valid text, among the sources
    ],
)
def test_the_note_counts_only_at_the_end_of_a_lock_we_wrote(tmp_path, capsys, content):
    err = _leftover_lock(tmp_path, capsys, content)
    assert "toglile" in err and "cancella solo" not in err


def test_a_symlinked_lock_is_never_trusted(tmp_path, capsys):
    data = _data_dir(tmp_path)
    target = tmp_path / "elsewhere.lock"
    target.write_text(_OWN_LOCK + mod.WRITTEN_NOTE, encoding="utf-8")
    (data / mod.LOCK_FILE).symlink_to(target)
    rc, _, err = _main_err(tmp_path, data, _candidates(tmp_path, _row()), capsys, apply=True)
    assert rc == 2 and "toglile" in err and "cancella solo" not in err


def test_every_file_is_synced_before_the_lock_says_complete(tmp_path, capsys, monkeypatch):
    data = _data_dir(tmp_path)
    seen = []
    real = os.fsync

    def recording(fd):
        seen.append((data / mod.LOCK_FILE).read_text(encoding="utf-8"))
        real(fd)

    monkeypatch.setattr(mod.os, "fsync", recording)
    assert _apply_main(tmp_path, data) == 0
    assert len(seen) == 4  # the three data files and the log
    assert not any(mod.WRITTEN_NOTE in text for text in seen)


@pytest.mark.parametrize("name", ["EINVAL", "ENOTSUP", "ENOSYS"])
def test_a_file_that_cannot_be_synced_is_still_written(tmp_path, capsys, monkeypatch, name):
    import errno

    data = _data_dir(tmp_path)

    def unsupported(fd):
        raise OSError(getattr(errno, name), "sync not supported")

    monkeypatch.setattr(mod.os, "fsync", unsupported)
    assert _apply_main(tmp_path, data) == 0
    assert "nuova.example" in (data / "labels.jsonl").read_text(encoding="utf-8")
    assert not (data / mod.LOCK_FILE).exists()


def test_a_real_sync_error_still_undoes_everything(tmp_path, capsys, monkeypatch):
    import errno

    data = _data_dir(tmp_path)
    before = _snapshot(data)
    calls = {"n": 0}

    def failing(fd):
        calls["n"] += 1
        if calls["n"] == 3:
            raise OSError(errno.EIO, "I/O error")

    monkeypatch.setattr(mod.os, "fsync", failing)
    assert _apply_main(tmp_path, data) == 2
    assert _snapshot(data) == before


def test_a_lock_replaced_by_another_run_is_neither_written_nor_removed(tmp_path, capsys, monkeypatch):
    # Against the instructions, someone deletes the live lock and a second run creates its own.
    data = _data_dir(tmp_path)
    lock = data / mod.LOCK_FILE
    other = f"{mod.LOCK_START}altra applicazione"
    real, calls = mod._append, {"n": 0}

    def swapping(path, text):
        real(path, text)
        calls["n"] += 1
        if calls["n"] == 2:
            lock.unlink()
            lock.write_text(other, encoding="utf-8")

    monkeypatch.setattr(mod, "_append", swapping)
    rc, out = _run(tmp_path, data, _candidates(tmp_path, _row()), apply=True, capsys=capsys)
    assert rc == 0 and "AGGIUNTA" in out
    assert lock.read_text(encoding="utf-8") == other  # no note of ours in it, and still there
    assert "nuova.example" in (data / "labels.jsonl").read_text(encoding="utf-8")


def test_a_lock_deleted_before_the_writes_stops_the_run(tmp_path, capsys, monkeypatch):
    data = _data_dir(tmp_path)
    real = mod.evaluate

    def deleting(*a):
        (data / mod.LOCK_FILE).unlink()
        return real(*a)

    monkeypatch.setattr(mod, "evaluate", deleting)
    before = {k: v for k, v in _snapshot(data).items()}
    rc, _, err = _main_err(tmp_path, data, _candidates(tmp_path, _row()), capsys, apply=True)
    assert rc == 2 and "tolto o sostituito" in err and "non scrivo nulla" in err
    assert _snapshot(data) == before
    assert (data / mod.LOCK_FILE) not in mod._held  # the descriptor is closed and forgotten


def test_no_descriptor_is_left_open_after_a_run(tmp_path, capsys):
    data = _data_dir(tmp_path)
    lock = data / mod.LOCK_FILE
    assert _apply_main(tmp_path, data) == 0 and lock not in mod._held
    lock.write_text("x", encoding="utf-8")
    assert _apply_main(tmp_path, data, domain="altra.example") == 2 and lock not in mod._held


@pytest.mark.parametrize("unbuffered", [False, True])
def test_output_nobody_reads_does_not_turn_a_finished_write_into_a_failure(tmp_path, unbuffered):
    # `... --apply | head -0`: the report cannot be printed, but the rows are written.
    # Buffered output fails only when it is flushed, unbuffered output at the first print: both must end well.
    env = {k: v for k, v in os.environ.items() if k != "PYTHONUNBUFFERED"}
    if unbuffered:
        env["PYTHONUNBUFFERED"] = "1"
    data = _data_dir(tmp_path)
    cand = _candidates(tmp_path, _row())
    script = (
        "import sys, httpx\n"
        "import cats.calibration.add_low_tail as mod\n"
        "from datetime import date\n"
        f"RSS = {RSS!r}\n"
        "def fetch(url):\n"
        "    t = httpx.MockTransport(lambda r: httpx.Response(200, text=RSS))\n"
        "    with httpx.Client(transport=t) as c:\n"
        "        return mod.guarded_fetch(url, c)\n"
        "today = date.fromisoformat(sys.argv.pop())\n"
        "sys.exit(mod.main(sys.argv[1:], fetch=fetch, today=today))\n"
    )
    argv = [sys.executable, "-c", script, "--candidates", str(cand), "--data-dir", str(data), "--apply"]
    read_end, write_end = os.pipe()
    os.close(read_end)  # nobody will read
    try:
        done = subprocess.run(
            argv + [TODAY.isoformat()], stdout=write_end, stderr=subprocess.PIPE, timeout=120, env=env
        )
    finally:
        os.close(write_end)
    err = done.stderr.decode("utf-8", "replace")
    assert done.returncode == 0, err
    assert "Traceback" not in err and "scritte per intero" in err
    assert "nuova.example" in (data / "labels.jsonl").read_text(encoding="utf-8")
    assert not (data / mod.LOCK_FILE).exists()


def test_a_real_lock_left_by_a_finished_run_matches_what_is_trusted(tmp_path, capsys, monkeypatch):
    # The pattern that is trusted must be the text a real run writes, also with several sources.
    data = _data_dir(tmp_path)
    monkeypatch.setattr(mod, "_release", lambda lock: mod._close_held(lock))  # as if the lock could not be removed
    cand = _candidates(tmp_path, _row(), _row("altra.example", name="Altra", rss_url="https://altra.example/feed"))
    rc, out = _run(tmp_path, data, cand, apply=True, capsys=capsys)
    assert rc == 0 and out.count("AGGIUNTA") == 2
    monkeypatch.undo()
    assert mod._OWN_COMPLETE_LOCK.fullmatch((data / mod.LOCK_FILE).read_text(encoding="utf-8"))
    rc, _, err = _main_err(tmp_path, data, _candidates(tmp_path, _row("terza.example")), capsys, apply=True)
    assert rc == 2 and "cancella solo" in err and "toglile" not in err


@pytest.mark.parametrize("exc", [KeyboardInterrupt, OSError])
def test_a_stop_while_the_lock_is_being_created_does_not_leave_it(tmp_path, capsys, monkeypatch, exc):
    data = _data_dir(tmp_path)
    before = _snapshot(data)
    real = mod._add_to_lock

    def stopped(lock, text):
        real(lock, text[:3])
        raise exc("stop")

    monkeypatch.setattr(mod, "_add_to_lock", stopped)
    assert _apply_main(tmp_path, data) == 2
    assert _snapshot(data) == before  # no lock left behind: the next run is not refused
    assert (data / mod.LOCK_FILE) not in mod._held


def test_the_lock_descriptor_is_closed_even_when_the_lock_file_must_stay(tmp_path, capsys, monkeypatch):
    data = _data_dir(tmp_path)
    fds = []
    real_open = os.open

    def recording(path, *a, **kw):
        fd = real_open(path, *a, **kw)
        if str(path).endswith(mod.LOCK_FILE):
            fds.append(fd)
        return fd

    monkeypatch.setattr(mod.os, "open", recording)
    _killed_after(monkeypatch, tmp_path, data, 2)  # an undo that fails: the lock file is kept
    assert len(fds) == 1 and (data / mod.LOCK_FILE).exists()
    with pytest.raises(OSError):
        os.fstat(fds[0])


def test_stdout_of_a_calling_program_is_never_redirected(tmp_path, capsys, monkeypatch):
    data = _data_dir(tmp_path)
    theirs = tmp_path / "their_output.txt"
    fd = os.open(theirs, os.O_WRONLY | os.O_CREAT)

    class Broken:
        """A stream of the calling program, on a real descriptor, that cannot be written."""

        def write(self, text):
            raise BrokenPipeError(32, "Broken pipe")

        def flush(self):
            raise BrokenPipeError(32, "Broken pipe")

        def fileno(self):  # other code may ask (argparse does, for colours): it must still not be redirected
            return fd

        def isatty(self):
            return False

    try:
        monkeypatch.setattr(sys, "stdout", Broken())
        rc = _apply_main(tmp_path, data)
        monkeypatch.undo()
        assert rc == 0 and "scritte per intero" in capsys.readouterr().err
        assert os.path.samestat(os.fstat(fd), os.stat(theirs))  # still their file, not the null device
    finally:
        os.close(fd)
    assert "nuova.example" in (data / "labels.jsonl").read_text(encoding="utf-8")


def test_a_closed_stdout_is_not_an_error(tmp_path, capsys, monkeypatch):
    # `... --apply >&-`: Python sets sys.stdout to None and print() does nothing.
    data = _data_dir(tmp_path)
    monkeypatch.setattr(sys, "stdout", None)
    rc = _apply_main(tmp_path, data)
    monkeypatch.undo()
    assert rc == 0
    assert "nuova.example" in (data / "labels.jsonl").read_text(encoding="utf-8")
    assert not (data / mod.LOCK_FILE).exists()


def test_the_lock_descriptor_is_closed_exactly_once(tmp_path, capsys, monkeypatch):
    # A second close would hit whatever file had taken the same number in the meantime.
    data = _data_dir(tmp_path)
    opened, closed = [], []
    real_open, real_close = os.open, os.close

    def recording_open(path, *a, **kw):
        fd = real_open(path, *a, **kw)
        if str(path).endswith(mod.LOCK_FILE):
            opened.append(fd)
        return fd

    def recording_close(fd):
        closed.append(fd)
        real_close(fd)

    monkeypatch.setattr(mod.os, "open", recording_open)
    monkeypatch.setattr(mod.os, "close", recording_close)
    assert _apply_main(tmp_path, data) == 0
    assert len(opened) == 1 and closed.count(opened[0]) == 1


def test_a_stop_before_the_lock_is_recorded_still_closes_its_descriptor(tmp_path, capsys, monkeypatch):
    data = _data_dir(tmp_path)
    opened = []
    real_open = os.open

    def recording_open(path, *a, **kw):
        fd = real_open(path, *a, **kw)
        opened.append(fd)
        return fd

    class Refusing(dict):
        def __setitem__(self, key, value):
            raise KeyboardInterrupt

    monkeypatch.setattr(mod.os, "open", recording_open)
    monkeypatch.setattr(mod, "_held", Refusing())
    assert _apply_main(tmp_path, data) == 2
    assert len(opened) == 1
    with pytest.raises(OSError):
        os.fstat(opened[0])
