"""Tests for cats.calibration.analyst_sheets. Every sheet and score here is invented (.example sites)."""

import sys
from datetime import date

import pytest

from cats.calibration import analyst_sheets as mod

openpyxl = pytest.importorskip("openpyxl")

HEADERS = ["N.", "Fonte", "Sito", "Data", "D1", "D2", "D3", "D4", "D5", "D6", "Fascia", "Sicurezza", "Motivo", "Noto"]


def _row(site, band="Media", **cells):
    """One compiled row; ``cells`` overrides single columns by letter, e.g. ``N="Sì"``."""
    row = {"B": "Fonte inventata", "C": site, "D": date(2027, 1, 11), "K": band}
    row.update({c: "In parte" for c in "EFGHIJ"})
    row.update({"L": "Abbastanza", "M": "Motivo inventato", "N": "No"})
    row.update(cells)
    return row


def _sheet(tmp_path, name, code, rows, consent="Sì", title="Scheda", first_row=7):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title
    ws["D2"], ws["D3"] = code, consent
    for column, header in enumerate(HEADERS, start=1):
        ws.cell(row=6, column=column, value=header)
    for offset, row in enumerate(rows):
        number = first_row + offset
        ws[f"A{number}"] = offset + 1
        ws[f"O{number}"] = "=1/0"  # the check formula: to be ignored
        for column, value in row.items():
            ws[f"{column}{number}"] = value
    path = tmp_path / name
    wb.save(path)
    wb.close()
    return path


def _scores(tmp_path, text, encoding="utf-8"):
    path = tmp_path / "punteggi.csv"
    path.write_bytes(text.encode(encoding))
    return path


def _example(tmp_path):
    return [
        _sheet(
            tmp_path,
            "scheda1.xlsx",
            "A1",
            [_row("a.example", "Alta"), _row("b.example", "Bassa"), _row("c.example", "Non valutabile")],
        ),
        _sheet(
            tmp_path,
            "scheda2.xlsx",
            "A2",
            [_row("a.example", "Medio-alta"), _row("b.example", "Bassa"), _row("c.example", "Media")],
        ),
    ]


EXAMPLE_SCORES = "site,cats_score\na.example,85\nb.example,55\nc.example,30\n"


def _run(tmp_path, capsys, sheets, scores=None):
    """Run the command. Returns (exit code, report or None, stderr)."""
    out = tmp_path / "rapporto.md"
    argv = [str(s) for s in sheets] + ["--output", str(out)]
    if scores is not None:
        argv += ["--scores", str(scores)]
    rc = mod.main(argv)
    err = capsys.readouterr().err
    return rc, out.read_text(encoding="utf-8") if out.exists() else None, err


def _blocked(tmp_path, capsys, sheets, scores=None):
    """Run a command that must stop: no report, and the message is returned."""
    rc, report, err = _run(tmp_path, capsys, sheets, scores)
    assert rc == 2 and report is None
    return err


# ── The worked example of the brief ─────────────────────────────────────────
def test_worked_example(tmp_path, capsys):
    rc, report, err = _run(tmp_path, capsys, _example(tmp_path), _scores(tmp_path, EXAMPLE_SCORES))
    assert rc == 0 and err == ""
    assert "Giudizi utilizzabili: 5 su 6" in report
    assert "| Stessa fascia | 1 su 5 giudizi (20%) |" in report
    assert "| Al massimo una fascia di distanza | 5 su 5 giudizi (100%) |" in report
    assert "| Ordine delle fonti (concordanza) | 0,667 su 3 fonti |" in report
    assert "| A1 e A2 | 1 su 2 fonti (50%) | 2 su 2 fonti (100%) |" in report


def test_without_scores_only_the_analysts_are_compared(tmp_path, capsys):
    rc, report, _ = _run(tmp_path, capsys, _example(tmp_path))
    assert rc == 0
    assert "| A1 e A2 | 1 su 2 fonti (50%) | 2 su 2 fonti (100%) |" in report
    assert "Accordo con CATS" not in report and "concordanza" not in report


def test_report_says_few_judgements_are_only_an_indication_and_leaks_no_free_text(tmp_path, capsys):
    sheet = _sheet(tmp_path, "mario_rossi.xlsx", "A1", [_row("a.example", M="Me lo ha detto Mario Rossi", N="Sì")])
    _, report, _ = _run(tmp_path, capsys, [sheet])
    assert "pochi giudizi danno solo un'indicazione" in report.lower()
    assert "rossi" not in report.lower()


# ── Which judgements are usable ─────────────────────────────────────────────
@pytest.mark.parametrize(
    "cells, reason",
    [
        ({"K": "Non valutabile"}, "fascia «Non valutabile»"),
        ({"N": "Sì"}, "conosceva già un punteggio o una segnalazione"),
        ({"M": None}, "riga incompleta: manca motivo (M)"),
        ({"D": None, "G": "  "}, "riga incompleta: manca data del giudizio (D), risposta (G)"),
        ({c: None for c in "DEFGHIJKLMN"}, "riga non compilata"),
    ],
)
def test_excluded_judgement_is_listed_with_its_reason(tmp_path, capsys, cells, reason):
    sheet = _sheet(tmp_path, "s.xlsx", "A1", [_row("a.example"), _row("b.example", **cells)])
    rc, report, _ = _run(tmp_path, capsys, [sheet])
    assert rc == 0
    assert "Giudizi utilizzabili: 1 su 2" in report
    assert f"| A1 | 8 | b.example | {reason} |" in report


def test_sites_match_by_host_without_www_and_case(tmp_path, capsys):
    sheet = _sheet(tmp_path, "s.xlsx", "A1", [_row("https://www.A.example/pagina", "Alta")])
    _, report, _ = _run(tmp_path, capsys, [sheet], _scores(tmp_path, "site,cats_score\nWWW.a.example,85\n"))
    assert "| Stessa fascia | 1 su 1 giudizi (100%) |" in report


@pytest.mark.parametrize("bands", [["Alta"], ["Alta", "Alta"]])
def test_source_order_not_computable(tmp_path, capsys, bands):
    sites = ["a.example", "b.example"][: len(bands)]
    sheet = _sheet(tmp_path, "s.xlsx", "A1", [_row(s, b) for s, b in zip(sites, bands)])
    _, report, _ = _run(tmp_path, capsys, [sheet], _scores(tmp_path, EXAMPLE_SCORES))
    assert f"| Ordine delle fonti (concordanza) | non calcolabile su {len(bands)} fonti |" in report


def test_pair_without_common_sources_is_not_computable(tmp_path, capsys):
    sheets = [
        _sheet(tmp_path, "1.xlsx", "A1", [_row("a.example")]),
        _sheet(tmp_path, "2.xlsx", "A2", [_row("b.example")]),
    ]
    _, report, _ = _run(tmp_path, capsys, sheets)
    assert "| A1 e A2 | non calcolabile su 0 fonti | non calcolabile su 0 fonti |" in report


# ── Consent ─────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("consent", ["No", None])
def test_missing_or_refused_consent_marks_the_report_as_internal(tmp_path, capsys, consent):
    sheets = [
        _sheet(tmp_path, "1.xlsx", "A1", [_row("a.example")]),
        _sheet(tmp_path, "2.xlsx", "A2", [_row("a.example")], consent=consent),
    ]
    rc, report, _ = _run(tmp_path, capsys, sheets)
    assert rc == 0
    assert "Uso interno, non pubblicabile" in report.splitlines()[2]
    assert "consenso alla pubblicazione di: A2." in report
    assert "| A1 e A2 | 1 su 1 fonti (100%)" in report  # the judgements still count


def test_full_consent_has_no_internal_use_notice(tmp_path, capsys):
    _, report, _ = _run(tmp_path, capsys, _example(tmp_path))
    assert "non pubblicabile" not in report


# ── Blocking errors in the sheets ───────────────────────────────────────────
@pytest.mark.parametrize("column, value", [("E", "Forse"), ("K", "Altissima"), ("L", "Tanto"), ("N", "Boh")])
def test_value_outside_the_list(tmp_path, capsys, column, value):
    sheet = _sheet(tmp_path, "s.xlsx", "A1", [_row("a.example"), _row("b.example", **{column: value})])
    err = _blocked(tmp_path, capsys, [sheet])
    assert f"s.xlsx, riga 8, colonna {column}: valore non previsto «{value}»" in err


def test_consent_outside_the_list(tmp_path, capsys):
    err = _blocked(tmp_path, capsys, [_sheet(tmp_path, "s.xlsx", "A1", [_row("a.example")], consent="Forse")])
    assert "s.xlsx, riga 3, colonna D: valore non previsto «Forse»" in err


def test_missing_analyst_code(tmp_path, capsys):
    err = _blocked(tmp_path, capsys, [_sheet(tmp_path, "s.xlsx", None, [_row("a.example")])])
    assert "s.xlsx, riga 2: manca il codice dell'analista" in err


def test_analyst_code_that_looks_like_a_name(tmp_path, capsys):
    err = _blocked(tmp_path, capsys, [_sheet(tmp_path, "s.xlsx", "Mario Rossi", [_row("a.example")])])
    assert "s.xlsx, riga 2: codice dell'analista non valido" in err


def test_repeated_analyst_code(tmp_path, capsys):
    sheets = [_sheet(tmp_path, f"{n}.xlsx", code, [_row("a.example")]) for n, code in ((1, "A1"), (2, " a1 "))]
    err = _blocked(tmp_path, capsys, sheets)
    assert "2.xlsx, riga 2: codice dell'analista «A1» già usato in" in err and "1.xlsx" in err


def test_missing_sheet(tmp_path, capsys):
    err = _blocked(tmp_path, capsys, [_sheet(tmp_path, "s.xlsx", "A1", [_row("a.example")], title="Foglio1")])
    assert "s.xlsx: manca il foglio «Scheda»" in err


def test_repeated_site_in_one_sheet(tmp_path, capsys):
    sheet = _sheet(tmp_path, "s.xlsx", "A1", [_row("a.example"), _row("https://www.a.example/")])
    err = _blocked(tmp_path, capsys, [sheet])
    assert "s.xlsx, riga 8: il sito a.example è già alla riga 7" in err


@pytest.mark.parametrize("site, message", [("http://[bad", "indirizzo non valido"), (None, "manca il sito")])
def test_malformed_or_missing_site_in_a_sheet(tmp_path, capsys, site, message):
    err = _blocked(tmp_path, capsys, [_sheet(tmp_path, "s.xlsx", "A1", [_row("a.example"), _row(site)])])
    assert f"s.xlsx, riga 8: {message}" in err


def test_judgements_below_the_last_row_are_not_dropped_silently(tmp_path, capsys):
    err = _blocked(tmp_path, capsys, [_sheet(tmp_path, "s.xlsx", "A1", [_row("a.example")], first_row=33)])
    assert "s.xlsx, riga 33: giudizio fuori dalle righe previste (7-32)" in err


def test_unreadable_or_absent_file(tmp_path, capsys):
    broken = tmp_path / "rotto.xlsx"
    broken.write_bytes(b"not a workbook")
    err = _blocked(tmp_path, capsys, [broken, tmp_path / "assente.xlsx"])
    assert "rotto.xlsx: non è un file Excel leggibile" in err
    assert "assente.xlsx: file non trovato" in err


def test_all_errors_are_listed_together(tmp_path, capsys):
    sheets = [
        _sheet(tmp_path, "1.xlsx", None, [_row("a.example", "Altissima")]),
        _sheet(tmp_path, "2.xlsx", "A2", [_row("http://[bad")]),
    ]
    err = _blocked(tmp_path, capsys, sheets, _scores(tmp_path, "site,cats_score\na.example,140\n"))
    assert "1.xlsx, riga 2" in err and "1.xlsx, riga 7" in err
    assert "2.xlsx, riga 7" in err and "punteggi.csv, riga 2" in err


# ── The scores file ─────────────────────────────────────────────────────────
@pytest.mark.parametrize("score", ["-5", "140", "nan", "inf", "alto", "8_5", ""])
def test_invalid_score(tmp_path, capsys, score):
    scores = _scores(tmp_path, f"site,cats_score\na.example,85\nb.example,{score}\n")
    err = _blocked(tmp_path, capsys, _example(tmp_path), scores)
    assert "punteggi.csv, riga 3: punteggio non valido" in err


def test_limits_of_the_scale_are_valid(tmp_path, capsys):
    scores = _scores(tmp_path, "site,cats_score\na.example,100\nb.example,0\nc.example,30\n")
    assert _run(tmp_path, capsys, _example(tmp_path), scores)[0] == 0


def test_repeated_site_in_the_scores(tmp_path, capsys):
    scores = _scores(tmp_path, "site,cats_score\na.example,85\nwww.A.example,85\n")
    err = _blocked(tmp_path, capsys, _example(tmp_path), scores)
    assert "punteggi.csv, riga 3: il sito a.example è già alla riga 2" in err


@pytest.mark.parametrize("site, message", [("http://[bad", "indirizzo non valido"), ("", "manca il sito")])
def test_malformed_or_missing_site_in_the_scores(tmp_path, capsys, site, message):
    err = _blocked(tmp_path, capsys, _example(tmp_path), _scores(tmp_path, f"site,cats_score\n{site},85\n"))
    assert f"punteggi.csv, riga 2: {message}" in err


@pytest.mark.parametrize(
    "text",
    [
        "\ufeffsite;cats_score\r\na.example;85,0\r\nb.example;55,5\r\nc.example;30,25\r\n;\r\n",
        '\ufeffsite,cats_score\na.example,"85,0"\nb.example,55.5\nc.example,"30,25"\n',
    ],
)
def test_scores_saved_by_italian_excel(tmp_path, capsys, text):
    rc, report, err = _run(tmp_path, capsys, _example(tmp_path), _scores(tmp_path, text))
    assert rc == 0 and err == ""
    assert "0,667 su 3 fonti" in report


def test_unquoted_decimal_comma_is_not_read_as_a_whole_number(tmp_path, capsys):
    scores = _scores(tmp_path, "site,cats_score\na.example,85,5\n")
    err = _blocked(tmp_path, capsys, _example(tmp_path), scores)
    assert "punteggi.csv, riga 2: troppi valori" in err


def test_scores_without_the_expected_columns_or_encoding(tmp_path, capsys):
    err = _blocked(tmp_path, capsys, _example(tmp_path), _scores(tmp_path, "sito,punteggio\na.example,85\n"))
    assert "punteggi.csv, riga 1: servono le colonne site e cats_score" in err
    err = _blocked(tmp_path, capsys, _example(tmp_path), _scores(tmp_path, "site,cats_score\nà.example,1\n", "cp1252"))
    assert "punteggi.csv: il file non è in UTF-8" in err


def test_site_without_a_score_is_reported_but_does_not_block(tmp_path, capsys):
    scores = _scores(tmp_path, "site,cats_score\na.example,85\nb.example,55\nz.example,10\n")
    rc, report, err = _run(tmp_path, capsys, _example(tmp_path), scores)
    assert rc == 0
    assert "scheda2.xlsx, riga 9: il sito c.example non ha un punteggio CATS" in err
    assert "| Stessa fascia | 1 su 4 giudizi (25%) |" in report
    assert "Senza punteggio CATS, quindi fuori da questo confronto: c.example." in report
    assert "Con un punteggio CATS ma assenti dalle schede: z.example." in report


# ── Files and optional dependency ───────────────────────────────────────────
def test_excel_files_are_closed_after_reading(tmp_path, capsys):
    good = _example(tmp_path)
    wrong = _sheet(tmp_path, "s.xlsx", "A3", [_row("a.example")], title="Foglio1")
    broken = tmp_path / "rotto.xlsx"
    broken.write_bytes(b"not a workbook")
    _blocked(tmp_path, capsys, [*good, wrong, broken])
    for path in (*good, wrong, broken):
        path.rename(path.with_suffix(".spostato"))  # Windows refuses this while the file is open


def test_output_never_overwrites_an_input(tmp_path, capsys):
    sheet = _example(tmp_path)[0]
    before = sheet.read_bytes()
    assert mod.main([str(sheet), "--output", str(sheet)]) == 2
    assert "è uno dei file da leggere" in capsys.readouterr().err
    assert sheet.read_bytes() == before


def test_missing_openpyxl_is_explained(tmp_path, capsys, monkeypatch):
    sheets = _example(tmp_path)
    monkeypatch.setitem(sys.modules, "openpyxl", None)
    err = _blocked(tmp_path, capsys, sheets)
    assert "openpyxl" in err and 'pip install "cats-scoring[sheets]"' in err
