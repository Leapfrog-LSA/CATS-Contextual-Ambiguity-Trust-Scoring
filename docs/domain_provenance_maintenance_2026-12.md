# Domain-provenance maintenance — December 2026

A run over the public catalogue
[`osint-sources-disinfo-watchlist`](https://github.com/Leapfrog-LSA/osint-sources-disinfo-watchlist)
(commit `f8002f9`, 7,466 sources) listed every catalogue domain that receives
a red flag. A large share were real institutions and outlets, for two reasons.

## The changes

1. **Named look-alikes.** Seven real organisations own a domain within
   typosquat distance of a `MAJOR_BRANDS` entry: `amsa.it`, `ania.it`,
   `kn-online.de`, `libera.it`, `liberta.it`, `rp-online.de`, `voanews.com`.
   They are now in `KNOWN_LOOKALIKES`, matched by exact host. This closes the
   `ania.it` limit left open in September. The October rule is untouched: no
   domain that imitates a brand is exempt because it is popular.
2. **Ambiguous ccTLDs (`co`, `in`, `me`, `ws`).** An unranked host is no
   longer flagged when:
   - it is under a government zone (`GOVERNMENT_ZONES`: `gov.co`, `gov.in`,
     `nic.in`, `gov.me`, `gov.ws`), or
   - a parent domain is ranked (`en.tempo.co` under `tempo.co`). Open
     registration zones (`co.in`, `org.co`, `co.me`) and free hosts never
     vouch for the names below them.

The 0.6 coefficient, the point values, the TLD lists and the brand list are
unchanged. `ENGINE_VERSION` stays 1.4, as in the September and October
maintenance.

## Evidence

Measured through `compute_domain_provenance`, before and after, with the
Tranco top-1M downloaded on 2026-12-24 and without any table (the default
install).

| Measure | No table | With Tranco |
|---|---|---|
| Catalogue sources flagged (of 7,466) | 13 → **6** | 37 → **13** |
| Clones flagged, `data/disinfo_sources.csv` (of 114) | 56 → 56 | 60 → 60 |
| Future holdout (n=53), concordance | 0.750 → 0.750 | 0.762 → 0.762 |
| Future holdout (n=53), Spearman | 0.554 → 0.554 | 0.578 → 0.578 |

Holdout figures: `research/validate_domain_penalty.py`. No holdout source is
touched by the change, so it can only show the absence of a regression. The
clone set is used to *measure* recall, never as a scoring input (leakage
discipline).

## Limits

- **The look-alike list does not generalise.** It fixes the seven cases the
  audit found. A new short brand or a larger catalogue needs a new audit.
- **Government zones are listed from general knowledge** of those registries,
  not checked against each registry's current policy.
- **Still flagged with Tranco:** 12 unranked catalogue sources on ambiguous
  ccTLDs (small outlets, fact-checkers, business registers) and one blog on a
  free host. Nothing in the domain separates them from an unranked clone.
- **Recall on unseen networks is close to nil.** Of 123 domains the watchlist
  attributes to PAPERWALL, 0 are flagged without Tranco and 2 with it. They
  are ordinary `.com` / `.org` names that imitate no brand.
