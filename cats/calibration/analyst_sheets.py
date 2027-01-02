"""Compare the analysts' Excel sheets with each other and with the CATS scores.

Each analyst judges the same sources on one Excel sheet, without knowing the
CATS score. This command reads those sheets and writes a report in plain
Italian for a non-technical reader. **Validation-only**, like
``cats.calibration.human_labels``: the judgements check CATS and never feed a
signal, a weight or a band. No score is computed here and no site is opened.

Sheet «Scheda» of each file: ``D2`` analyst code, ``D3`` consent to publish
(empty counts as No), row 6 headers, rows 7-32 one source per row. Columns:
``B`` source, ``C`` site, ``D`` date, ``E``-``J`` six answers, ``K`` band,
``L`` confidence, ``M`` reason, ``N`` "did you already know a score or a
report?". Column ``O`` is a check formula and is not read.

Scores file: columns ``site,cats_score``; ``,`` or ``;`` as separator, decimal
point or comma, with or without a BOM (Excel, Italian locale).

Two kinds of problem are kept apart:

* **Blocking** (bad value, repeated or missing analyst code, missing sheet,
  repeated or malformed site, bad score): all are listed together with file and
  row, and no report is written.
* **Not blocking**: an incomplete or unusable judgement is excluded and listed
  in the report with its reason; a site without a CATS score stays in the
  comparison between analysts only.

The report never contains file names or the analysts' free text, which may
hold people's names.

Usage::

    python -m cats.calibration.analyst_sheets scheda1.xlsx scheda2.xlsx \\
        --scores punteggi.csv --output rapporto.md

Needs the optional ``sheets`` extra (openpyxl).
"""

from __future__ import annotations

import argparse
import csv
import io
import re
import sys
import unicodedata
import warnings
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path
from statistics import median
from typing import Any, Dict, List, Optional, Sequence, Tuple

from cats.calibration.label_from_ratings import normalize_host
from cats.calibration.objective import pairwise_concordance
from cats.scoring.engine import determine_band

SHEET_NAME = "Scheda"
FIRST_ROW, LAST_ROW = 7, 32
COLUMNS = "ABCDEFGHIJKLMN"

NOT_RATABLE = "Non valutabile"
BAND_BY_LABEL = {
    "Alta": "high",
    "Medio-alta": "medium_high",
    "Media": "medium",
    "Bassa": "low",
    "Molto bassa": "very_low",
}
BAND_VALUE = {"high": 5, "medium_high": 4, "medium": 3, "low": 2, "very_low": 1}

YES_NO = ("Sì", "No")
CHOICES: Dict[str, Tuple[str, ...]] = {
    **{column: ("Sì", "In parte", "No", "Non trovato") for column in "EFGHIJ"},
    "K": (*BAND_BY_LABEL, NOT_RATABLE),
    "L": ("Molto", "Abbastanza", "Poco"),
    "N": YES_NO,
}
COLUMN_NAMES = {
    "D": "data del giudizio",
    **{column: "risposta" for column in "EFGHIJ"},
    "K": "fascia",
    "L": "sicurezza",
    "M": "motivo",
    "N": "conoscenza precedente",
}

#: A code such as A1: letters alone could be a name, and the code is printed in the report.
_ANALYST_CODE_RE = re.compile(r"[A-Z]{0,3}-?[0-9]{1,4}")

NOT_COMPUTABLE = "non calcolabile"


@dataclass
class Judgement:
    row: int
    site: str  # normalised host
    value: int = 0  # 1-5; meaningful only when ``exclusion`` is empty
    exclusion: str = ""  # why the judgement is not usable


@dataclass
class Sheet:
    path: Path
    analyst: str
    consent: bool
    judgements: List[Judgement] = field(default_factory=list)
    empty_rows: int = 0

    def usable(self) -> Dict[str, int]:
        return {j.site: j.value for j in self.judgements if not j.exclusion}


# ── Reading ─────────────────────────────────────────────────────────────────
def _text(value: Any) -> str:
    return "" if value is None else unicodedata.normalize("NFC", str(value)).strip()


def _choice(value: str, allowed: Sequence[str], where: str, errors: List[str]) -> str:
    """Return ``value`` in its official spelling; '' (and an error) if it is not in the list."""
    for option in allowed:
        if value.casefold() == option.casefold():
            return option
    errors.append(f"{where}: valore non previsto «{value}». Valori ammessi: {', '.join(allowed)}.")
    return ""


def _site(value: str, where: str, seen: Dict[str, int], row: int, errors: List[str]) -> str:
    """Normalised host; '' (and an error) if it is missing, malformed or already in ``seen``."""
    try:
        host = normalize_host(value)
    except ValueError:
        errors.append(f"{where}: indirizzo non valido «{value}».")
        return ""
    if not host:
        errors.append(f"{where}: manca il sito." if not value else f"{where}: indirizzo non valido «{value}».")
        return ""
    if host in seen:
        errors.append(f"{where}: il sito {host} è già alla riga {seen[host]}.")
        return ""
    seen[host] = row
    return host


def _read_judgement(
    path: Path, row: int, cells: Dict[str, str], seen: Dict[str, int], errors: List[str]
) -> Optional[Judgement]:
    """One compiled or partly compiled row; ``None`` if it holds a blocking error."""
    errors_before = len(errors)
    where = f"{path}, riga {row}"
    site = _site(cells["C"], where, seen, row, errors)
    chosen = {
        column: _choice(cells[column], allowed, f"{where}, colonna {column}", errors)
        for column, allowed in CHOICES.items()
        if cells[column]
    }
    if len(errors) > errors_before:
        return None

    missing = [column for column in COLUMN_NAMES if not cells[column]]
    if len(missing) == len(COLUMN_NAMES):
        return Judgement(row, site, exclusion="riga non compilata")
    reasons = []
    if missing:
        reasons.append("riga incompleta: manca " + ", ".join(f"{COLUMN_NAMES[c]} ({c})" for c in missing))
    if chosen.get("K") == NOT_RATABLE:
        reasons.append(f"fascia «{NOT_RATABLE}»")
    if chosen.get("N") == "Sì":
        reasons.append("conosceva già un punteggio o una segnalazione")
    if reasons:
        return Judgement(row, site, exclusion="; ".join(reasons))
    return Judgement(row, site, value=BAND_VALUE[BAND_BY_LABEL[chosen["K"]]])


def read_sheet(path: Path, errors: List[str]) -> Optional[Sheet]:
    """Read one analyst's file, appending every blocking problem to ``errors``."""
    import openpyxl

    try:
        # The file is opened here, not by openpyxl, so that it is closed on every path out.
        with path.open("rb") as f, warnings.catch_warnings():
            warnings.filterwarnings("ignore", module="openpyxl")  # drop-down lists it cannot write back
            workbook = openpyxl.load_workbook(f, data_only=True)
    except FileNotFoundError:
        errors.append(f"{path}: file non trovato.")
        return None
    except OSError as exc:
        errors.append(f"{path}: non riesco ad aprire il file ({exc.strerror}). Chiudilo in Excel e rilancia.")
        return None
    except Exception:  # openpyxl raises many different types on a damaged or non-Excel file
        errors.append(f"{path}: non è un file Excel leggibile (.xlsx).")
        return None
    if SHEET_NAME not in workbook.sheetnames:
        errors.append(f"{path}: manca il foglio «{SHEET_NAME}». Fogli presenti: {', '.join(workbook.sheetnames)}.")
        return None
    ws = workbook[SHEET_NAME]

    code = _text(ws["D2"].value).upper()
    if not code:
        errors.append(f"{path}, riga 2: manca il codice dell'analista (cella D2).")
    elif not _ANALYST_CODE_RE.fullmatch(code):
        errors.append(f"{path}, riga 2: codice dell'analista non valido «{code}». Usa un codice come A1, non un nome.")
    consent = _text(ws["D3"].value)
    if consent:
        consent = _choice(consent, YES_NO, f"{path}, riga 3, colonna D", errors)
    sheet = Sheet(path, code, consent == "Sì")

    seen: Dict[str, int] = {}
    last = max(LAST_ROW, ws.max_row)
    rows = ws.iter_rows(min_row=FIRST_ROW, max_row=last, max_col=len(COLUMNS), values_only=True)
    for row, values in enumerate(rows, start=FIRST_ROW):
        cells = dict(zip(COLUMNS, map(_text, values)))
        if row > LAST_ROW:
            # Notes may follow the table: only a site with a band is a judgement.
            if cells["C"] and cells["K"]:
                errors.append(f"{path}, riga {row}: giudizio fuori dalle righe previste ({FIRST_ROW}-{LAST_ROW}).")
        elif not any(cells[column] for column in COLUMNS[1:]):
            sheet.empty_rows += 1
        else:
            judgement = _read_judgement(path, row, cells, seen, errors)
            if judgement:
                sheet.judgements.append(judgement)
    return sheet


def read_sheets(paths: Sequence[Path], errors: List[str]) -> List[Sheet]:
    sheets: List[Sheet] = []
    used: Dict[str, Path] = {}
    for path in paths:
        sheet = read_sheet(path, errors)
        if sheet is None:
            continue
        if sheet.analyst in used:
            errors.append(f"{path}, riga 2: codice dell'analista «{sheet.analyst}» già usato in {used[sheet.analyst]}.")
        elif sheet.analyst:
            used[sheet.analyst] = path
        sheets.append(sheet)
    return sheets


def _score(raw: str) -> Optional[float]:
    """A number in [0, 100], with a decimal point or comma; ``None`` otherwise (also for NaN)."""
    try:
        score = float(raw.replace(",", "."))
    except ValueError:
        return None
    return score if "_" not in raw and 0.0 <= score <= 100.0 else None


def read_scores(path: Path, errors: List[str]) -> Dict[str, float]:
    """Read the scores file, appending every blocking problem to ``errors``."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        errors.append(f"{path}: file non trovato.")
        return {}
    except OSError as exc:
        errors.append(f"{path}: non riesco ad aprire il file ({exc.strerror}). Chiudilo in Excel e rilancia.")
        return {}
    except UnicodeDecodeError:
        errors.append(f"{path}: il file non è in UTF-8. In Excel salvalo come «CSV UTF-8» e rilancia.")
        return {}

    header = text.partition("\n")[0]
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=";" if ";" in header else ",")
    reader.fieldnames = [(name or "").strip().lower() for name in reader.fieldnames or []]
    if not {"site", "cats_score"} <= set(reader.fieldnames):
        errors.append(f"{path}, riga 1: servono le colonne site e cats_score.")
        return {}

    scores: Dict[str, float] = {}
    seen: Dict[str, int] = {}
    for record in reader:
        row = reader.line_num
        where = f"{path}, riga {row}"
        if None in record:
            errors.append(
                f"{where}: troppi valori. Se i decimali hanno la virgola, separa le colonne con «;» "
                "o metti il punteggio tra virgolette."
            )
            continue
        site_text, score_text = _text(record["site"]), _text(record["cats_score"])
        if not site_text and not score_text:
            continue
        site = _site(site_text, where, seen, row, errors)
        score = _score(score_text)
        if score is None:
            errors.append(f"{where}: punteggio non valido «{score_text}». Serve un numero tra 0 e 100.")
        elif site:
            scores[site] = score
    return scores


# ── Measures ────────────────────────────────────────────────────────────────
@dataclass
class Agreement:
    same: int
    near: int  # at most one band apart
    total: int


def agreement(pairs: Sequence[Tuple[int, int]]) -> Agreement:
    return Agreement(
        same=sum(a == b for a, b in pairs),
        near=sum(abs(a - b) <= 1 for a, b in pairs),
        total=len(pairs),
    )


def agreement_with_cats(sheets: Sequence[Sheet], scores: Dict[str, float]) -> Agreement:
    return agreement(
        [
            (value, BAND_VALUE[determine_band(scores[site])])
            for sheet in sheets
            for site, value in sheet.usable().items()
            if site in scores
        ]
    )


def source_order(sheets: Sequence[Sheet], scores: Dict[str, float]) -> Tuple[Optional[float], int]:
    """(concordance between CATS scores and median judgements, number of sources)."""
    values: Dict[str, List[int]] = {}
    for sheet in sheets:
        for site, value in sheet.usable().items():
            if site in scores:
                values.setdefault(site, []).append(value)
    medians = [median(v) for v in values.values()]
    # With no two different medians pairwise_concordance returns 0.0, which would read as total disagreement.
    if len(set(medians)) < 2:
        return None, len(medians)
    return pairwise_concordance([scores[site] for site in values], medians), len(medians)


def agreement_between(first: Sheet, second: Sheet) -> Agreement:
    a, b = first.usable(), second.usable()
    return agreement([(a[site], b[site]) for site in a if site in b])


# ── Report ──────────────────────────────────────────────────────────────────
def _share(part: int, total: int, unit: str) -> str:
    if not total:
        return f"{NOT_COMPUTABLE} su 0 {unit}"
    return f"{part} su {total} {unit} ({100 * part / total:.0f}%)"


def _cats_section(sheets: Sequence[Sheet], scores: Dict[str, float]) -> List[str]:
    bands = agreement_with_cats(sheets, scores)
    order, n_sources = source_order(sheets, scores)
    order_text = NOT_COMPUTABLE if order is None else f"{order:.3f}".replace(".", ",")
    lines = [
        "## Accordo con CATS",
        "",
        "| Misura | Risultato |",
        "|---|---|",
        f"| Stessa fascia | {_share(bands.same, bands.total, 'giudizi')} |",
        f"| Al massimo una fascia di distanza | {_share(bands.near, bands.total, 'giudizi')} |",
        f"| Ordine delle fonti (concordanza) | {order_text} su {n_sources} fonti |",
        "",
        "La concordanza dice se CATS e gli analisti mettono le fonti nello stesso ordine: 1 vuol dire sempre, "
        "0,5 come tirando a caso, 0 ordine opposto. Per ogni fonte si usa il valore centrale (mediana) dei giudizi.",
        "",
    ]
    judged = {j.site for sheet in sheets for j in sheet.judgements}
    unscored = sorted(judged - set(scores))
    if unscored:
        lines += [f"Senza punteggio CATS, quindi fuori da questo confronto: {', '.join(unscored)}.", ""]
    unjudged = sorted(set(scores) - judged)
    if unjudged:
        lines += [f"Con un punteggio CATS ma assenti dalle schede: {', '.join(unjudged)}.", ""]
    return lines


def _analysts_section(sheets: Sequence[Sheet]) -> List[str]:
    lines = ["## Accordo tra analisti", ""]
    if len(sheets) < 2:
        return lines + ["Non calcolabile: serve la scheda di almeno due analisti.", ""]
    lines += [
        "Si confrontano solo le fonti giudicate da entrambi.",
        "",
        "| Coppia | Stessa fascia | Al massimo una fascia di distanza |",
        "|---|---|---|",
    ]
    for first, second in combinations(sheets, 2):
        pair = agreement_between(first, second)
        same, near = _share(pair.same, pair.total, "fonti"), _share(pair.near, pair.total, "fonti")
        lines.append(f"| {first.analyst} e {second.analyst} | {same} | {near} |")
    return lines + [""]


def _excluded_section(sheets: Sequence[Sheet]) -> List[str]:
    lines = ["## Giudizi esclusi", ""]
    excluded = [(sheet.analyst, j) for sheet in sheets for j in sheet.judgements if j.exclusion]
    if excluded:
        lines += ["| Analista | Riga | Sito | Motivo |", "|---|---|---|---|"]
        lines += [f"| {analyst} | {j.row} | {j.site} | {j.exclusion} |" for analyst, j in excluded]
    else:
        lines.append("Nessuno.")
    empty = [f"{sheet.analyst}: {sheet.empty_rows}" for sheet in sheets if sheet.empty_rows]
    if empty:
        lines += ["", f"Righe della scheda senza alcuna fonte, non contate: {', '.join(empty)}."]
    return lines + [""]


def render(sheets: Sequence[Sheet], scores: Optional[Dict[str, float]] = None) -> str:
    """The report, in Markdown. Without ``scores`` only the analysts are compared."""
    lines = ["# Giudizi degli analisti" + (" e punteggi CATS" if scores is not None else ""), ""]
    no_consent = [sheet.analyst for sheet in sheets if not sheet.consent]
    if no_consent:
        lines += [
            f"**Uso interno, non pubblicabile.** Manca il consenso alla pubblicazione di: {', '.join(no_consent)}.",
            "",
        ]
    usable = sum(len(sheet.usable()) for sheet in sheets)
    total = sum(len(sheet.judgements) for sheet in sheets)
    lines += [
        f"- Analisti: {len(sheets)} ({', '.join(sheet.analyst for sheet in sheets)})",
        f"- Giudizi utilizzabili: {usable} su {total}",
        "",
        "**Attenzione:** pochi giudizi danno solo un'indicazione, non una prova. Accanto a ogni misura è scritto "
        "su quanti giudizi o fonti è calcolata: più il numero è basso, meno la misura è affidabile.",
        "",
    ]
    if scores is not None:
        lines += _cats_section(sheets, scores)
    lines += _analysts_section(sheets)
    lines += _excluded_section(sheets)
    lines += [
        "## Come leggere il rapporto",
        "",
        "- Le fasce sono cinque: Alta, Medio-alta, Media, Bassa, Molto bassa.",
        "- Un giudizio è utilizzabile se la riga è completa, la fascia è stata indicata e l'analista non conosceva "
        "già un punteggio o una segnalazione su quella fonte.",
        "- I giudizi servono a verificare CATS, non a modificarlo.",
    ]
    return "\n".join(lines) + "\n"


# ── Command line ────────────────────────────────────────────────────────────
def _fail(errors: Sequence[str]) -> int:
    print("ERRORE: il rapporto non è stato scritto.", file=sys.stderr)
    for error in errors:
        print(f"- {error}", file=sys.stderr)
    return 2


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m cats.calibration.analyst_sheets",
        description="Compare the analysts' Excel sheets with each other and with the CATS scores.",
    )
    parser.add_argument("sheets", nargs="+", type=Path, help="one .xlsx file per analyst")
    parser.add_argument("--scores", type=Path, default=None, help="CSV with columns site,cats_score")
    parser.add_argument("--output", required=True, type=Path, help="Markdown report to write")
    args = parser.parse_args(argv)

    try:
        import openpyxl  # noqa: F401
    except ImportError:
        return _fail(['per leggere i file Excel serve openpyxl. Installalo con: pip install "cats-scoring[sheets]"'])
    inputs = args.sheets + ([args.scores] if args.scores else [])
    if args.output.resolve() in [path.resolve() for path in inputs]:
        return _fail([f"{args.output} è uno dei file da leggere: scegli un altro nome per il rapporto."])

    errors: List[str] = []
    sheets = read_sheets(args.sheets, errors)
    scores = read_scores(args.scores, errors) if args.scores else None
    if errors:
        return _fail(errors)

    if scores is not None:
        for sheet in sheets:
            for j in sheet.judgements:
                if j.site not in scores:
                    print(
                        f"AVVISO: {sheet.path}, riga {j.row}: il sito {j.site} non ha un punteggio CATS.",
                        file=sys.stderr,
                    )
    try:
        args.output.write_text(render(sheets, scores), encoding="utf-8", newline="\n")
    except OSError as exc:
        return _fail([f"non riesco a scrivere {args.output} ({exc.strerror})."])
    print(f"Rapporto scritto in {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
