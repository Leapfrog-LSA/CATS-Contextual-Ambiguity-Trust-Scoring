# CATS — Contextual Ambiguity & Trust Scoring

> **Trust intelligence for OSINT sources — not fact-checking, but source reliability over time.**
>
> *In italiano:* punteggi di affidabilità per fonti OSINT — analisi comportamentale con punteggi ordinali e spiegabili e revisione umana. Progettato tenendo conto di GDPR e AI Act; nessuna valutazione legale di conformità è stata completata.

[![CI](https://github.com/Leapfrog-LSA/CATS-Contextual-Ambiguity-Trust-Scoring/actions/workflows/ci.yml/badge.svg)](https://github.com/Leapfrog-LSA/CATS-Contextual-Ambiguity-Trust-Scoring/actions) [![Coverage](https://codecov.io/gh/Leapfrog-LSA/CATS-Contextual-Ambiguity-Trust-Scoring/branch/main/graph/badge.svg)](https://codecov.io/gh/Leapfrog-LSA/CATS-Contextual-Ambiguity-Trust-Scoring) [![PyPI](https://img.shields.io/pypi/v/cats-scoring?color=blue)](https://pypi.org/project/cats-scoring/) [![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/) [![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE) [![GDPR](https://img.shields.io/badge/GDPR-Art.13--22%20documented-blue)](docs/compliance.md) [![EU AI Act](https://img.shields.io/badge/EU%20AI%20Act-documented-blue)](docs/compliance.md) [![Stars](https://img.shields.io/github/stars/Leapfrog-LSA/CATS-Contextual-Ambiguity-Trust-Scoring?style=social)](https://github.com/Leapfrog-LSA/CATS-Contextual-Ambiguity-Trust-Scoring/stargazers)

***

## What CATS measures

CATS scores how *reliable a source's behaviour has been over time* — narrative consistency, sentiment volatility, publishing gaps, signs of algorithmic manipulation — not whether any single piece of content is true. It does not fact-check, does not label sources as "disinformation", and does not replace human judgement: every score is an ordinal ranking with a full explanation attached, meant to prioritise where a human looks closer.

## See it run

```
$ COHERENCE_BACKEND=sbert cats score ansa.it --source-type news
Source     https://ansa.it   (feed: https://ansa.it/rss.xml, 28 messages, 2026-09-20 → 2026-09-21)
Score      62.87   band: medium_high
Driver     silence (largest contribution, 39.8% of score)
Signals    coherence 20.42 · volatility 7.41 · silence 0.0 · gaming 39.0 · domain_provenance 0.0
Language   italian (1.0)      Evidence  28 ≥ 3 ✓
Note       Ordinal score, not a probability. Cross-validate key claims. See docs/architecture.md.
Feedback   Score looks wrong? https://github.com/Leapfrog-LSA/CATS-Contextual-Ambiguity-Trust-Scoring/issues/new?template=score_feedback.yml
```

`COHERENCE_BACKEND=sbert` is not decoration: [why](#the-coherence-backend-matters).

<!-- TODO [umano]: sostituire con assets/cli_demo.png o una GIF dell'esecuzione reale -->

## Try it in 30 seconds

```bash
pip install cats-scoring
python -m spacy download it_core_news_lg   # Italian NLP model (large download), needed by `coherence`
cats score <url>                       # any source URL — feed autodiscovery included
```

Without the spaCy model `coherence` is not measured: it enters the score as a
neutral 50, which can move the score by up to ~20 points. `cats score` then prints
a warning and forces human review. If feed autodiscovery fails on a site
(`no RSS/Atom feed found`), pass the feed URL itself, e.g.
`cats score https://www.repubblica.it/rss/homepage/rss2.0.xml`.

To rank several sources side by side (failures are listed, not fatal):

```bash
cats compare ansa.it ilpost.it https://www.repubblica.it/rss/homepage/rss2.0.xml --source-type news
cats compare --file sources.txt --json      # one URL per line, '#' for comments
```

The table shows score, band, main driver, the four raw signals, message count
and review flags. Compare only sources scored together, with the same
`--source-type` and install: a high rank describes publishing behaviour, not
truthfulness.

### The coherence backend matters

`data/calibrated_weights.json` was calibrated with the **SBERT** coherence
backend. With these weights on the default spaCy-NER backend, `coherence` — ~0.40
of the weight for news sources — is close to inert (mean 1.7 / sd 5.3 against
SBERT's 23.3 / 11.6), so its contribution is forfeited and the ranking lands
nearer **≈0.62** concordance than the **0.750** the calibrated weights reach.

The calibrated weights are **not** loaded by default, and the pip package does
not include the file: without `CATS_WEIGHTS_FILE` the static estimates are used,
as in the example above. For the numbers quoted here, from the root of a clone of
the repository:

```bash
pip install -r requirements-sbert.txt   # pulls torch + transformers, ~2 GB
export COHERENCE_BACKEND=sbert
export CATS_WEIGHTS_FILE=data/calibrated_weights.json
```

It falls back to NER when the model is unavailable. The result says so:
`coherence_backend.fallback` is `true` in `cats.lite`, `cats compare` rows
and the `/evaluate` response, and the CLI prints a warning. The logs also show
`sbert_loaded` when SBERT took effect. The fallback never changes the score;
it means the score is not comparable with an SBERT install.
[Measurement](docs/signal_diagnosis_2026-07.md).

Or as a library:

```python
from cats.lite import score_feed

result = score_feed("https://example-news-outlet.it", source_type="news")
print(result["trust_score"], result["band"])
print(result["explanation"]["primary_driver"])
```

Or from an LLM client such as Claude, through the MCP server
(`score_source`, `score_messages`, `compare_sources`, `explain_bands`):

```bash
pip install "cats-scoring[mcp]"
claude mcp add cats -- cats-mcp
```

Setup and tool reference: [docs/mcp.md](docs/mcp.md).

Try it in the browser instead: [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Leapfrog-LSA/CATS-Contextual-Ambiguity-Trust-Scoring/blob/main/examples/cats_lite_demo.ipynb)

## A real use case

An OSINT analyst vetting a list of public source URLs before citing them in a report runs `cats score <url>` on each one and reads the **explanation** — which signal drove the score, and why — rather than treating `trust_score` as a verdict. A `medium` or `low` band means "look closer, cross-validate", not "discard": CATS surfaces behavioural patterns (irregular cadence, narrative drift, a clone domain) for a human to weigh alongside the actual content. It never outputs a "disinformation" label.

***

## Signals

| Signal         | What it measures                            | Method                                                     |
| -------------- | -------------------------------------------- | ---------------------------------------------------------- |
| **Coherence**  | Entity/argument consistency across messages | spaCy NER + Jaccard (or optional Sentence-BERT) similarity |
| **Volatility** | Abrupt narrative tone changes               | TextBlob (or optional BERT) sentiment spike detection      |
| **Silence**    | Anomalous temporal gaps in publishing       | Gap analysis vs. source-type thresholds                    |
| **Gaming**     | Signs of algorithmic manipulation           | Repetition + TTR + burst                                   |

On top of the four behavioural signals, an asymmetric **domain-provenance penalty** lowers the score of impersonation/clone domains (rare/cheap TLDs, free-hosting subdomains, brand typo-squats) when a source URL is supplied. It only ever *lowers* a score, never rewards a clean domain — see [architecture](docs/architecture.md).

## Trust score bands

| Score  | Band          | Recommended action            |
| ------ | ------------- | ------------------------------ |
| 80–100 | `high`        | Lower review priority; still cross-check key claims |
| 60–79  | `medium_high` | Cross-validate key claims      |
| 40–59  | `medium`      | Human review recommended       |
| 20–39  | `low`         | Human review required          |
| 0–19   | `very_low`    | Do not use without validation  |

> ⚠️ Scores are **ordinal rankings** of source reliability, not absolute probabilities.
> A high band means consistent publishing *behaviour*, not truthful content: a
> source that publishes disinformation on a steady schedule can still score high.

***

## Honest limits

* Default NLP accuracy is roughly 55–62% (spaCy NER + TextBlob); optional SBERT/BERT backends do better.
* **The default install does not reproduce the calibrated numbers**: the shipped weights are not loaded unless `CATS_WEIGHTS_FILE` points at them, and they assume `COHERENCE_BACKEND=sbert`; with them on the default NER backend `coherence` is close to inert (≈0.62 concordance instead of 0.750). See [the backend note](#the-coherence-backend-matters).
* Ranking still leans heavily on one signal (`silence`), with `coherence` as the main tie-breaker.
* The default stack is Italian-optimised — other languages are detected and flagged, not blocked, but accuracy degrades.
* Calibration is validated on a 56-source train / 53-source future-holdout split — informative, not large-scale.
* **Fewer than 3 messages: read `evidence`, not the score.** With a single message `coherence` has nothing to compare and returns 100 (at zero confidence), so a one-item or long-dead feed can show a `high` band. CATS flags these cases (`evidence.sufficient: false`, review forced) and the CLI marks the score as not usable, but the score itself is not lowered until the next recalibration cycle. In a [probe over 852 catalogue feeds](docs/watchlist_probe_2026-11.md), all 6 `high` results were one-message feeds.
* **A high band does not mean a source is reliable.** A coordinated network that publishes regularly looks like an ordinary outlet. In a December 2026 run (one fetch per feed, SBERT, calibrated weights) on 71 live feeds that a public watchlist attributes to the PAPERWALL network, 69 scored 60 or more and none was sent to human review. CATS scores each source on its own and does not look for the same articles on other sites.
* **A single fetch is not a history.** `silence` counts gaps longer than 96 h, so when the observed window spans 96 h or less (or holds fewer than 2 messages) it cannot fire and is 0 by construction — which inverts to a full-reliability contribution. The explanation then marks the `silence` entry `observable: false`, and adds a `driver_note` when the largest contribution comes from such an unobserved or zero-confidence signal. The Driver is the largest contribution to the score, not a judgement about the source; the score itself is unchanged.
* Scores are ordinal, not probabilities, and are not a substitute for human review.

Full detail, numbers and the validation history: [docs/architecture.md](docs/architecture.md) and the [calibration findings](docs/calibration_findings_2026-07-28.md).

***

## Full deployment

Beyond the zero-infrastructure library, CATS also ships a full multi-tenant FastAPI service — PostgreSQL-backed audit logging, Redis rate limiting, batch scoring, and a GDPR Art. 13–22 contest/appeal flow — behind the same four signals and the same guarantees. See [docs/api.md](docs/api.md) for the REST reference and [docs/architecture.md](docs/architecture.md) for the deployment topology and security design.

***

## Documentation

| Document                                     | Description                                       |
| --------------------------------------------- | --------------------------------------------------- |
| [docs/README.md](docs/README.md)             | Full documentation index, organised by topic       |
| [docs/architecture.md](docs/architecture.md) | Signal algorithms, weight matrix, security design  |
| [docs/api.md](docs/api.md)                   | Full REST API reference                            |
| [docs/mcp.md](docs/mcp.md)                   | MCP server for LLM clients: setup and tools        |
| [docs/calibration.md](docs/calibration.md)   | Empirical weight calibration (genetic search)      |
| [docs/compliance.md](docs/compliance.md)     | GDPR + EU AI Act compliance                        |

***

## Roadmap

CATS has shipped through v1.12 (calibrated weights, the domain-provenance penalty, the language/evidence guardrails, the CLI with `cats compare`, the MCP server and SSRF-safe feed fetching, then feed discovery on HTML "RSS" pages, the stale-feed flag and multi-worker deployment, then the Python 3.15 image and the data-rights drafts, then output transparency flags and the baseline comparison); active work is on adoption (a public demo, first users, human labels) before any further signal changes. Full plan: [docs/piano_sviluppo_roadmap_2026-09.md](docs/piano_sviluppo_roadmap_2026-09.md).

***

## Contributing

Issues and PRs are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) for the
dev setup, code standards, and the checklist for adding a new signal. Please
also read the [Code of Conduct](CODE_OF_CONDUCT.md).

If a score looks wrong for a source, use the
["Score feedback" issue form](https://github.com/Leapfrog-LSA/CATS-Contextual-Ambiguity-Trust-Scoring/issues/new?template=score_feedback.yml)
(the same link `cats score`, `cats compare`, the MCP server and the demo show).
A maintainer reviews it; it never changes a score automatically. See
[CONTRIBUTING.md](CONTRIBUTING.md#reporting-a-score-disagreement).

If CATS is useful to you, **consider starring the repo ⭐** — it helps others
doing OSINT/disinformation work find it.

<!-- star-history:start -->
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/star-history/star-history-dark.svg">
  <img alt="Star history" src="assets/star-history/star-history-light.svg">
</picture>
<!-- star-history:end -->

***

## License

Code: [MIT](LICENSE). Security reports: see [`SECURITY.md`](SECURITY.md).

Data: the MIT License does not cover the data files. The RSS texts in `data/`
belong to their publishers. See [`DATA_LICENSE`](DATA_LICENSE) (draft, pending
legal review) and [`NOTICE.md`](NOTICE.md) for third-party attributions.
