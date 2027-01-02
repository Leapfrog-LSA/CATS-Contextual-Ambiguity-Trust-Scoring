import codecs
import json
import subprocess

import httpx
import pytest

from cats.calibration.collect_rss import (
    attach_messages,
    author_id,
    fetch_feed,
    main,
    parse_feed,
    parse_timestamp,
    strip_html,
)

RSS2 = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <title>Example News</title>
  <item>
    <title>Prima notizia</title>
    <description>&lt;p&gt;Dettagli   della &lt;b&gt;prima&lt;/b&gt; notizia.&lt;/p&gt;</description>
    <link>https://example.com/1</link>
    <pubDate>Mon, 01 Jun 2026 08:00:00 GMT</pubDate>
  </item>
  <item>
    <title>Seconda notizia</title>
    <pubDate>Tue, 02 Jun 2026 09:30:00 +0200</pubDate>
  </item>
  <item>
    <title>Senza data: scartata</title>
  </item>
</channel></rss>"""

ATOM = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Example Atom</title>
  <entry>
    <title>Post uno</title>
    <summary>Riassunto del post uno.</summary>
    <link href="https://example.com/a1"/>
    <published>2026-06-01T10:00:00Z</published>
  </entry>
  <entry>
    <title>Post due</title>
    <updated>2026-06-02T11:00:00+02:00</updated>
  </entry>
</feed>"""

RDF = """<?xml version="1.0"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns="http://purl.org/rss/1.0/"
         xmlns:dc="http://purl.org/dc/elements/1.1/">
  <item><title>Voce RDF</title><dc:date>2026-06-03T12:00:00Z</dc:date></item>
</rdf:RDF>"""


# ── Helpers ────────────────────────────────────────────────────────────────
def test_strip_html_unescapes_and_collapses_whitespace():
    assert strip_html("&lt;p&gt;ciao&lt;/p&gt;") == "ciao"
    assert strip_html("<p>a\n  <b>b</b></p>") == "a b"
    assert strip_html("") == ""


def test_parse_timestamp_rfc822_and_iso_normalise_to_utc():
    assert parse_timestamp("Mon, 01 Jun 2026 08:00:00 GMT") == "2026-06-01T08:00:00Z"
    assert parse_timestamp("2026-06-02T11:00:00+02:00") == "2026-06-02T09:00:00Z"
    assert parse_timestamp("2026-06-02T11:00:00Z") == "2026-06-02T11:00:00Z"
    assert parse_timestamp("not a date") is None
    assert parse_timestamp("") is None


@pytest.mark.parametrize("raw", ["0001-01-01T00:00:00+01:00", "9999-12-31T23:00:00-05:00"])
def test_parse_timestamp_out_of_range_in_utc_is_none(raw):
    assert parse_timestamp(raw) is None
    xml = ATOM.replace("2026-06-01T10:00:00Z", raw)
    assert [m["timestamp"] for m in parse_feed(xml)] == ["2026-06-02T09:00:00Z"]  # that entry is dropped


@pytest.mark.parametrize("url", ["http://a.example:abc/f", "http://a\x01b/"])
def test_fetch_feed_reports_an_invalid_url_as_value_error(url):
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404))) as client:
        with pytest.raises(ValueError, match="fetch failed"):
            fetch_feed(url, client, allow_private=True)


def test_parse_timestamp_naive_dates_assume_utc():
    assert parse_timestamp("2026-06-02T11:00:00") == "2026-06-02T11:00:00Z"


# ── Feed parsing ───────────────────────────────────────────────────────────
def test_parse_feed_rss2():
    msgs = parse_feed(RSS2)
    assert len(msgs) == 2  # the dateless item is dropped
    assert msgs[0]["timestamp"] == "2026-06-01T08:00:00Z"
    assert msgs[0]["text"] == "Prima notizia. Dettagli della prima notizia."
    assert msgs[0]["metadata"] == {"link": "https://example.com/1", "title_len": 13}
    assert msgs[1]["timestamp"] == "2026-06-02T07:30:00Z"
    assert msgs[1]["text"] == "Seconda notizia"


def test_parse_feed_atom():
    msgs = parse_feed(ATOM)
    assert len(msgs) == 2
    assert msgs[0]["text"] == "Post uno. Riassunto del post uno."
    assert msgs[0]["metadata"] == {"link": "https://example.com/a1", "title_len": 8}
    assert msgs[1]["timestamp"] == "2026-06-02T09:00:00Z"


def test_parse_feed_rdf_dc_date():
    msgs = parse_feed(RDF)
    assert msgs == [{"timestamp": "2026-06-03T12:00:00Z", "text": "Voce RDF", "metadata": {"title_len": 8}}]


def test_parse_feed_description_repeating_title_is_not_duplicated():
    xml = RSS2.replace(
        "&lt;p&gt;Dettagli   della &lt;b&gt;prima&lt;/b&gt; notizia.&lt;/p&gt;",
        "Prima notizia con altri dettagli.",
    )
    assert parse_feed(xml)[0]["text"] == "Prima notizia con altri dettagli."


def test_parse_feed_title_is_always_the_text_prefix():
    repeated = RSS2.replace(
        "&lt;p&gt;Dettagli   della &lt;b&gt;prima&lt;/b&gt; notizia.&lt;/p&gt;",
        "Prima notizia con altri dettagli.",
    )
    for xml in (RSS2, ATOM, RDF, repeated):
        for msg in parse_feed(xml):
            n = msg["metadata"]["title_len"]
            assert n > 0 and len(msg["text"]) >= n


TRANSPARENCY = """<?xml version="1.0"?>
<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/"><channel>
  <item>
    <title>Editoriale del giorno</title>
    <pubDate>Mon, 01 Jun 2026 08:00:00 GMT</pubDate>
    <dc:creator><![CDATA[ Mario   Rossi ]]></dc:creator>
    <dc:creator>Anna Bianchi</dc:creator>
    <dc:creator>mario rossi</dc:creator>
    <category>Opinioni</category>
    <category><![CDATA[<b>Politica</b>]]></category>
    <category>Opinioni</category>
  </item>
  <item>
    <title>Notizia firmata via email</title>
    <pubDate>Tue, 02 Jun 2026 08:00:00 GMT</pubDate>
    <author>mario.rossi@example.com (Mario Rossi)</author>
  </item>
</channel></rss>"""


def test_parse_feed_keeps_pseudonymous_authors_and_categories():
    first, second = parse_feed(TRANSPARENCY)
    mario, anna = author_id("Mario Rossi"), author_id("Anna Bianchi")
    assert first["metadata"]["authors"] == [mario, anna]  # deduplicated, order kept
    assert first["metadata"]["categories"] == ["Opinioni", "Politica"]
    assert second["metadata"]["authors"] == [mario]  # "email (Name)" → same person
    assert "categories" not in second["metadata"]
    assert "Mario" not in json.dumps([first, second])  # no names stored
    assert first["text"] == "Editoriale del giorno"  # text is unchanged


def test_parse_feed_atom_author_name_and_category_term():
    xml = ATOM.replace(
        "<published>2026-06-01T10:00:00Z</published>",
        "<published>2026-06-01T10:00:00Z</published>"
        '<author><name>Redazione</name></author><category term="cronaca" label="Cronaca"/>',
    )
    meta = parse_feed(xml)[0]["metadata"]
    assert meta["authors"] == [author_id("redazione")]
    assert meta["categories"] == ["Cronaca"]


def test_author_id_normalises_and_rejects_empty():
    assert author_id("  <b>Mario</b>   ROSSI ") == author_id("mario rossi")
    assert len(author_id("Mario Rossi")) == 16
    assert author_id("only@example.com") is None
    assert author_id("   ") is None


def test_metadata_does_not_change_scores():
    from cats.lite import score

    msgs = parse_feed(TRANSPARENCY) + parse_feed(RSS2) + parse_feed(ATOM)
    bare = [{"timestamp": m["timestamp"], "text": m["text"]} for m in msgs]
    with_meta, without = score(msgs, explain=False), score(bare, explain=False)
    assert with_meta == without


def test_parse_feed_rejects_dtd_bad_xml_and_empty_feeds():
    with pytest.raises(ValueError, match="DTD"):
        parse_feed('<?xml version="1.0"?><!DOCTYPE rss []><rss/>')
    with pytest.raises(ValueError, match="not well-formed"):
        parse_feed("<rss><channel>")
    with pytest.raises(ValueError, match="no <item>"):
        parse_feed("<rss><channel><title>vuoto</title></channel></rss>")


# ── attach_messages ────────────────────────────────────────────────────────
def _registry():
    return [
        {"source_id": "a", "source_type": "news", "label": 85.0, "rss": "https://a/feed"},
        {"source_id": "b", "source_type": "news", "label": 50.0, "rss": "https://b/feed"},
        {"source_id": "c", "source_type": "social", "label": 30.0, "rss": None},
    ]


def _msgs(n, day0=1):
    return [{"timestamp": f"2026-06-{day0 + i:02d}T08:00:00Z", "text": f"msg {i}"} for i in range(n)]


def test_attach_messages_keeps_labels_and_counts():
    def fetch(url):
        return _msgs(5) if url == "https://a/feed" else _msgs(1)

    records, stats = attach_messages(_registry(), fetch, min_messages=3)
    assert [r["source_id"] for r in records] == ["a"]
    assert records[0]["label"] == 85.0 and len(records[0]["messages"]) == 5
    assert stats.no_feed == 1  # c has no rss
    assert stats.too_few_messages == 1  # b
    assert stats.collected == 1 and stats.total_messages == 5
    assert stats.by_source_type == {"news": 1}


def test_attach_messages_feed_errors_are_skipped():
    def fetch(url):
        raise ValueError("boom")

    records, stats = attach_messages(_registry(), fetch, min_messages=1)
    assert records == []
    assert stats.feed_error == 2


def test_attach_messages_since_and_max_messages():
    def fetch(url):
        return list(reversed(_msgs(10)))  # unsorted input

    records, _ = attach_messages(
        [{"source_id": "a", "rss": "https://a/feed"}],
        fetch,
        min_messages=1,
        max_messages=3,
        since="2026-06-05T00:00:00Z",
    )
    ts = [m["timestamp"] for m in records[0]["messages"]]
    assert ts == sorted(ts)
    assert len(ts) == 3 and ts[0] >= "2026-06-05T00:00:00Z"
    assert ts[-1] == "2026-06-10T08:00:00Z"  # keeps the most recent


# ── CLI ────────────────────────────────────────────────────────────────────
def _mock_feeds(monkeypatch):
    """Point the collector at in-memory feeds: host 'a' serves RSS2, others Atom."""
    import httpx

    import cats.calibration.collect_rss as mod

    def handler(request):
        return httpx.Response(200, text=RSS2 if "a" in request.url.host else ATOM)

    real_client = httpx.Client

    def patched_client(**kwargs):
        kwargs.pop("timeout", None)
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(mod.httpx, "Client", patched_client)


def _labels_file(tmp_path):
    labels = tmp_path / "labels.jsonl"
    labels.write_text(
        "\n".join(
            json.dumps(r)
            for r in [
                {"source_id": "a", "source_type": "news", "label": 85.0, "rss": "https://a.example/feed"},
                {"source_id": "b", "source_type": "news", "label": 50.0, "rss": "https://b.example/feed"},
            ]
        ),
        encoding="utf-8",
    )
    return labels


def _records(path):
    return {json.loads(line)["source_id"]: json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()}


def test_main_end_to_end_with_mocked_transport(tmp_path, monkeypatch, capsys):
    import httpx

    import cats.calibration.collect_rss as mod

    def handler(request):
        return httpx.Response(200, text=RSS2 if "a" in request.url.host else ATOM)

    real_client = httpx.Client

    def patched_client(**kwargs):
        kwargs.pop("timeout", None)
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(mod.httpx, "Client", patched_client)

    labels = tmp_path / "labels.jsonl"
    labels.write_text(
        "\n".join(
            json.dumps(r)
            for r in [
                {"source_id": "a", "source_type": "news", "label": 85.0, "rss": "https://a.example/feed"},
                {"source_id": "b", "source_type": "news", "label": 50.0, "rss": "https://b.example/feed"},
            ]
        ),
        encoding="utf-8",
    )
    out = tmp_path / "labelled_sources.jsonl"
    assert main(["--labels", str(labels), "--out", str(out), "--min-messages", "2"]) == 0

    records = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert {r["source_id"] for r in records} == {"a", "b"}
    assert all("messages" in r and "label" in r for r in records)
    assert "Wrote 2 labelled source(s)" in capsys.readouterr().out


_ACCENTED = "La città è già pronta perché"


def _encoded_feed(codec, declared=None, bom=b""):
    prolog = f'<?xml version="1.0" encoding="{declared}"?>' if declared else ""
    item = f"<item><title>{_ACCENTED}</title><pubDate>Mon, 01 Sep 2026 08:00:00 GMT</pubDate></item>"
    return bom + f"{prolog}<rss><channel>{item}</channel></rss>".encode(codec)


_ENCODING_CASES = [
    # (body, Content-Type header)
    (_encoded_feed("latin-1", "ISO-8859-1"), "text/xml"),  # prolog only
    (_encoded_feed("latin-1", "utf-8"), "text/xml; charset=ISO-8859-1"),  # header beats prolog
    (_encoded_feed("utf-8", "ISO-8859-1", codecs.BOM_UTF8), "text/xml"),  # BOM beats prolog
    (_encoded_feed("utf-16-le", "UTF-16", codecs.BOM_UTF16_LE), "text/xml"),
    (_encoded_feed("utf-8", "no-such-codec"), "text/xml"),  # unknown names never fail the feed
    (_encoded_feed("utf-8", "base64"), "text/xml"),  # a codec, but not a text encoding
    (_encoded_feed("latin-1", "ISO-8859-1"), "text/xml; charset=no-such-codec"),
    (_encoded_feed("utf-8", "UTF-16"), "text/xml"),  # impossible claim: the prolog is ASCII bytes
    (_encoded_feed("utf-8"), "text/xml"),
]


@pytest.mark.parametrize("body,content_type", _ENCODING_CASES)
def test_fetch_feed_decodes_with_the_declared_encoding(body, content_type):
    def handler(request):
        return httpx.Response(200, content=body, headers={"content-type": content_type})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        text = fetch_feed("https://news.example/feed", client, allow_private=True)
    assert parse_feed(text)[0]["text"] == _ACCENTED


@pytest.mark.parametrize("body,content_type", _ENCODING_CASES)
def test_curl_fallback_decodes_with_the_declared_encoding(monkeypatch, body, content_type):
    def run(cmd, **kwargs):
        # what curl writes for the -w format: status and redirect target, then Content-Type
        assert cmd[cmd.index("-w") + 1] == "%{stderr}%{http_code} %{redirect_url}\n%{content_type}"
        return subprocess.CompletedProcess(cmd, 0, stdout=body, stderr=f"200 \r\n{content_type}".encode())

    monkeypatch.setattr("cats.calibration.collect_rss.shutil.which", lambda name: "/usr/bin/curl")
    monkeypatch.setattr("cats.calibration.collect_rss.subprocess.run", run)
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(403))) as client:
        text = fetch_feed("https://news.example/feed", client, allow_private=True)
    assert parse_feed(text)[0]["text"] == _ACCENTED


def test_main_errors_on_missing_or_empty_labels(tmp_path):
    with pytest.raises(SystemExit):
        main(["--labels", str(tmp_path / "nope.jsonl"), "--out", str(tmp_path / "o.jsonl")])
    empty = tmp_path / "empty.jsonl"
    empty.write_text("", encoding="utf-8")
    with pytest.raises(SystemExit):
        main(["--labels", str(empty), "--out", str(tmp_path / "o.jsonl")])


def test_main_bad_since_errors(tmp_path):
    labels = tmp_path / "labels.jsonl"
    labels.write_text(json.dumps({"source_id": "a", "rss": "https://a/f"}), encoding="utf-8")
    with pytest.raises(SystemExit):
        main(["--labels", str(labels), "--out", str(tmp_path / "o.jsonl"), "--since", "garbage"])


# ── writing to an existing snapshot ────────────────────────────────────────
def _existing_snapshot(path):
    """A snapshot from an earlier run: source 'c' is unreachable this time."""
    path.write_text(
        "\n".join(
            json.dumps(r)
            for r in [
                {
                    "source_id": "a",
                    "source_type": "news",
                    "label": 85.0,
                    "messages": [
                        {"timestamp": "2026-05-30T07:00:00Z", "text": "Notizia solo del run precedente"},
                        {"timestamp": "2026-06-01T08:00:00Z", "text": "Prima notizia Dettagli della prima notizia."},
                    ],
                },
                {
                    "source_id": "c",
                    "source_type": "news",
                    "label": 10.0,
                    "messages": [{"timestamp": "2026-05-31T07:00:00Z", "text": "Feed morto stamattina"}],
                },
            ]
        ),
        encoding="utf-8",
    )


def test_main_merges_into_an_existing_snapshot(tmp_path, monkeypatch, capsys):
    """Regression pin for 2026-08-01: a same-day re-run used to drop a source."""
    _mock_feeds(monkeypatch)
    out = tmp_path / "labelled_sources.jsonl"
    _existing_snapshot(out)

    assert main(["--labels", str(_labels_file(tmp_path)), "--out", str(out), "--min-messages", "2"]) == 0

    records = _records(out)
    assert set(records) == {"a", "b", "c"}  # 'c' survives although this run never saw it
    texts = [m["text"] for m in records["a"]["messages"]]
    assert "Notizia solo del run precedente" in texts  # older message kept
    assert "Seconda notizia" in texts  # newly fetched one added
    assert texts.count("Prima notizia Dettagli della prima notizia.") == 1  # overlap deduplicated
    assert records["a"]["messages"] == sorted(records["a"]["messages"], key=lambda m: m["timestamp"])

    out_text = capsys.readouterr().out
    assert "merged into the snapshot already at that path: 3 source(s)" in out_text
    assert "kept 1 source(s) the earlier snapshot reached and this run did not: c" in out_text


def test_main_overwrite_flag_still_truncates(tmp_path, monkeypatch, capsys):
    _mock_feeds(monkeypatch)
    out = tmp_path / "labelled_sources.jsonl"
    _existing_snapshot(out)

    rc = main(["--labels", str(_labels_file(tmp_path)), "--out", str(out), "--min-messages", "2", "--overwrite"])

    assert rc == 0
    assert set(_records(out)) == {"a", "b"}  # 'c' deliberately discarded
    assert "merged into" not in capsys.readouterr().out


def test_main_refuses_to_destroy_an_unreadable_snapshot(tmp_path, monkeypatch, capsys):
    _mock_feeds(monkeypatch)
    out = tmp_path / "labelled_sources.jsonl"
    out.write_text("{not json at all\n", encoding="utf-8")

    rc = main(["--labels", str(_labels_file(tmp_path)), "--out", str(out), "--min-messages", "2"])

    assert rc == 1
    assert out.read_text(encoding="utf-8") == "{not json at all\n"  # left exactly as found
    salvage = tmp_path / "labelled_sources.jsonl.partial"
    assert set(_records(salvage)) == {"a", "b"}  # this run's window is not thrown away
    assert "could not be read" in capsys.readouterr().out
