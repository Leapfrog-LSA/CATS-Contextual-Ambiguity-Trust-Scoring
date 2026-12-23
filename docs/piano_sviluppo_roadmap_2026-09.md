# CATS — Roadmap di sviluppo (aggiornamento settembre 2026)

> Aggiornamento della [roadmap di luglio](piano_sviluppo_roadmap_2026-07.md)
> allo stato della **v1.7.0 / ENGINE 1.4** (25 settembre 2026), **rivisto il
> 4 ottobre 2026 alla v1.9.0, il 6 ottobre alla v1.9.1, il 21 ottobre alla
> v1.10.0, il 12 novembre e il 15 novembre alla v1.11.0, il 2 dicembre e il
> 23 dicembre alla v1.12.0** (stesso ENGINE 1.4: nessun segnale, peso o banda cambiato). Le voci già chiuse a luglio non sono ripetute. I numeri vengono dai documenti citati
> accanto a ciascuno; i punteggi CATS restano **ordinali**, non probabilità
> calibrate (WP 4.1/4.3).

In sintesi: il collo di bottiglia non è il codice. La discriminazione poggia
soprattutto su `silence`, e sulla coda bassa CATS riconosce 5 fonti
inaffidabili su 15. Per migliorare servono **dati e utenti**, non nuovi
segnali.

## Stato attuale

- **Tre superfici sullo stesso codice dei segnali:**
  - la libreria (`cats.lite`, con `score_feed(url)`) e la CLI `cats score <url>`;
  - il server MCP ([`mcp.md`](mcp.md));
  - l'API FastAPI, con audit cifrato, `/explain`, `/contest`, multi-tenant e
    `/metrics` ([`api.md`](api.md)).
- **Validazione sull'holdout futuro** (53 fonti; lo snapshot non è usato in
  calibrazione, ma le fonti sì: vedi l'aggiornamento di dicembre;
  [`calibration.md`](calibration.md)):

  | Metrica | Valore |
  |---|---|
  | Concordanza a coppie | 0,750 (0,762 con la penalità di dominio) |
  | Spearman | +0,554 |
  | Entro una banda | 79,2% |
  | Macro-F1 | 0,692 |
  | Coda bassa: precisione / recall | 1,000 / 0,333 (5 su 15) |

- **Segnali sistemati ad agosto**, ciascuno con ricalibrazione e
  rivalidazione: `gaming` ridisegnato
  ([`gaming_redesign_2026-08.md`](gaming_redesign_2026-08.md)), `volatility` a
  0,3 ([`volatility_retune_2026-08.md`](volatility_retune_2026-08.md)),
  `silence` a 96 h ([`silence_retune_2026-08.md`](silence_retune_2026-08.md)).
  Scartati dopo lo spike: credibilità del contenuto e corroborazione tra fonti.
- **Protezioni attive:** avviso sulla lingua (rischio R3), soglia minima di
  evidenza (R5), suite di test avversariali.
- **Qualità:**
  - 503 test unitari (499 verdi, 4 saltati) e 17 di integrazione, 520 in
    tutto (al 12 novembre); copertura unitaria 88% (al 4 ottobre), con
    `signals/coherence.py` al 100% e `scoring/weights.py` al 98%;
  - la CI esegue `lint`, `large-files`, `test` (su Python 3.11, 3.14 e
    3.15), `docker` e `pip-audit` su ogni PR verso `main`; immagine Docker
    su Python 3.15 (#224); Dependabot apre le PR di
    aggiornamento ogni lunedì;
  - la pubblicazione su PyPI parte alla creazione di una GitHub Release.
- **Dati:**
  - circa 100 fonti etichettate (rating MBFC più registro delle fonti di
    disinformazione);
  - 67 snapshot in `data/snapshots/`, dal 2 luglio al 30 settembre; dal 30
    settembre la raccolta giornaliera continua nel repo dati `cats-snapshots`;
  - **99 fonti utilizzabili** dopo il filtro sui timestamp, una sotto la soglia
    di 100 ([`snapshot_history_audit_2026-09.md`](snapshot_history_audit_2026-09.md));
  - **0 etichette umane** in `data/human_labels.jsonl`.
- **Documentazione:** whitepaper v1.1 pronto e corretto dalle affermazioni
  eccessive; impalcatura EU AI Act completa, ma classificazione, responsabile
  del rischio e firme restano **TODO umani** ([`eu_ai_act/`](eu_ai_act/)).

Dalla roadmap di luglio sono chiusi la Fase A, i punti 6–9 e i punti 10–11
(scartati). Restano aperti il 5 (dataset ≥ 100 fonti), il 12 (manutenzione
della penalità di dominio, in parte), il 13–14 (ricalibrazione e v2.0) e il 15
(TODO legali).

## Aggiornamento di ottobre: cosa è uscito con v1.8.0, v1.9.0, v1.9.1 e v1.10.0

Tutto su PyPI (`cats-scoring` 1.10.0, 21 ottobre); dettagli in
[`CHANGELOG.md`](../CHANGELOG.md).

- **Nuove funzioni:** `cats compare` (classifica più fonti in una tabella) e
  lo strumento MCP `compare_sources` (da 2 a 10 fonti per chiamata).
- **Onestà del risultato:** se manca il modello spaCy, `coherence` non viene
  più conteggiata in silenzio: compare in `degraded_signals` e il risultato
  richiede revisione umana.
- **Sicurezza (threat model):** chiusi T2 e T3 (default di deployment), T8
  (documentazione API disattivata di default), T9 (il fetch dei feed rifiuta
  indirizzi interni, anche dopo i redirect) e in parte T10 (`pip-audit` e
  Dependabot; mancano hash delle dipendenze e digest dell'immagine).
- **Penalità di dominio:** le testate affermate su TLD "sospetti" (es.
  `open.online`) non sono più penalizzate quando la tabella Tranco è presente
  ([`domain_provenance_maintenance_2026-10.md`](domain_provenance_maintenance_2026-10.md)).
- **v1.9.1 (6 ottobre), manutenzione e sicurezza, punteggi identici alla
  1.9.0:**
  - **T7:** in produzione l'API non parte con chiavi API sotto i 32 caratteri.
  - **MCP:** i log del server non finiscono più nel canale del protocollo, e
    il server funziona anche con mcp 2.x. La CI ora avvia davvero il server.
  - **Piattaforma:** immagine Docker su Python 3.14, CI su 3.11 e 3.14, e
    alembic funzionante dentro l'immagine.
  - **Dipendenze:** redis 8, transformers 5, sentence-transformers 6, mcp 2.
    Gli aggiornamenti che la CI non prova sono stati verificati a mano, con
    risultati identici.
- **v1.10.0 (21 ottobre), feed e deployment, stesso calcolo dei punteggi
  (ENGINE 1.4):**
  - **Feed:** `cats score corriere.it` trova il feed anche quando il sito lo
    elenca solo in una pagina HTML "RSS". Un feed fermo da più di
    `CATS_FEED_STALE_DAYS` giorni (30 di default) viene segnalato e richiede
    revisione umana.
  - **Più worker:** l'immagine legge il numero di worker da
    `WEB_CONCURRENCY` (2 in `docker-compose.yml`, circa 1,1 GB di RAM
    ciascuno) e `/metrics` li somma tutti. Con 4 client il throughput
    raddoppia.
  - **Timeout di nginx** da 30 s a 120 s: una richiesta vicina al limite di
    2 MB ora riceve la risposta invece di un 504.
  - **Documenti:** il registro dei rischi e l'Annex IV non dichiarano più
    un'autenticazione JWT che il codice non ha.
  - **Dipendenze:** uvicorn, cryptography, black 26, isort, pytest-asyncio 1.x.

## Aggiornamento di novembre (v1.11.0)

Lavoro su `main` dopo la v1.10.0, rilasciato come v1.11.0 (sezione
`[1.11.0]` del [`CHANGELOG.md`](../CHANGELOG.md)); stesso ENGINE 1.4, nessun segnale, peso o
banda cambiato.

- **Piattaforma:** immagine Docker su Python 3.15 (#224), CI su 3.11, 3.14 e
  3.15; nuovo job CI `large-files` (e hook pre-commit) che rifiuta file sopra
  i 2 MiB.
- **Feed:** giro di feed-health 15 (7 novembre); pulizia dei feed morti nel
  catalogo, che passa da 311 a 287 feed
  ([`feed_health_2026-07.md`](feed_health_2026-07.md)).
- **Diritti sui dati (bozze):** `NOTICE.md` e `DATA_LICENSE`, l'inventario
  dei testi (`research/text_inventory.py`) e il controllo delle riserve TDM
  (`research/tdm_reservation_check.py`). Riportano segnali, non conclusioni
  legali: la base giuridica resta una decisione umana (vedi *Rischi
  principali*).
- **Sonda sul catalogo della watchlist**
  ([`watchlist_probe_2026-11.md`](watchlist_probe_2026-11.md)): 852 feed
  valutati su 1.088, senza errori; non è un test di accuratezza. Seguiti
  aperti: l'83% dei feed finisce in `medium`; i 6 `high` sono artefatti da un
  solo messaggio (documentato, la correzione aspetta la prossima
  ricalibrazione); la penalità di dominio colpisce 6 testate legittime senza
  la tabella Tranco.
- **Conformità:** bozza tecnica del piano di monitoraggio post-market
  (Art. 72), con soglie, cadenze e responsabile lasciati come TODO umani.

### Decisioni del maintainer (13–15 novembre)

- **Confermato:** nessun nuovo segnale fino a metà dicembre (vincolo in
  Fase 2).
- **Contatti:** l'email non è più pubblicata. Le segnalazioni passano da
  GitHub; quelle di sicurezza dalle segnalazioni private (`SECURITY.md`).
- **Raccolta:** non si sospendono le fonti con una riserva TDM esplicita.
  La questione resta aperta per la consulenza legale.
- **Licenza del codice:** resta MIT per ora. La scelta tra MIT, Apache 2.0 e
  AGPL-3.0 si fa più avanti, con il legale.
- **Catalogo delle fonti:** l'originale sarà quello della watchlist. Il
  metodo di allineamento è ancora da decidere: le due copie divergono su 55
  fonti del registro etichettato.
- **Rimandati:** consulenza legale e decisione sui testi già raccolti.
- **Non si fa:** la correzione della descrizione del repository. *(Decisione
  rivista il 23 dicembre: la descrizione è stata corretta, vedi sotto.)*

## Aggiornamento di dicembre (2 dicembre): confronto con le baseline

Solo misura: nessun segnale, punteggio, peso o banda cambiato. Numeri e metodo
in [`baseline_comparison_2026-12.md`](baseline_comparison_2026-12.md); lo
script è `research/baseline_comparison.py`.

Questo lavoro è stato eseguito il 2 dicembre, prima di metà dicembre e senza
una decisione del maintainer sul vincolo "nessuno spike su nuovi segnali". Le
regole sui timestamp sono termini di confronto, non segnali; se il maintainer
ritiene che il vincolo le copra, quella parte si può ritirare.

- **Risultato, esplorativo.** Sull'holdout di 53 fonti:
  - CATS ordina meglio del solo `silence` sulla scala a sei livelli:
    concordanza +0,104, intervallo al 95% [+0,017, +0,190]. Sullo Spearman e
    sulla separazione tra fonti inaffidabili e resto (AUC +0,066,
    [−0,019, +0,169]) la differenza non si distingue da zero.
  - CATS **non è dimostrabilmente migliore** di una regola di una riga sui
    soli timestamp, l'età dell'ultimo articolo: concordanza 0,750 contro
    0,754, differenza −0,003, [−0,159, +0,152]. I dati non distinguono i due,
    in nessuna direzione.
  - Dove `silence` vale 0 (42 fonti, 7 inaffidabili) CATS non mette nessuna
    delle 7 in una fascia bassa.
  - Senza `volatility` o senza `gaming` la concordanza è 0,751 contro 0,750:
    nessun contributo misurabile. I
    pesi calibrati non sono dimostrabilmente migliori di quelli statici
    (+0,017, [−0,056, +0,086]).
- **Correzione di una frase ripetuta nei documenti.** Le 53 fonti dell'holdout
  sono tutte anche nel train, e il 50,3% dei loro messaggi è identico a un
  messaggio di train (91,5% per le fonti con etichetta 10). "Futuro" vuol dire
  raccolto dopo, non "fonti mai viste".
- **Il dato che decide è la coda bassa viva.** Nell'ultimo snapshot nel repo
  (30 settembre) ci sono 103 fonti e 16 inaffidabili; solo 8 hanno un articolo
  negli ultimi 14 giorni. Il conteggio è un'approssimazione: l'holdout di
  gennaio verrà da snapshot successivi, non ancora letti. Con circa 8 casi si
  distingue solo una differenza molto grande: se la coda bassa viva non
  cresce, su questa domanda l'esito di gennaio sarà probabilmente "non
  conclusivo", e va scritto prima.
- **Proposta, non adottata:** cinque requisiti in più per il protocollo di
  gennaio (confronto obbligatorio con le baseline, stessa finestra per i due
  bracci, solo fonti con messaggi nuovi, recall sui feed vivi accanto a ogni
  numero, nessuno snapshot successivo al 30 settembre valutato prima della
  firma). Erano in [`calibration.md`](calibration.md), sezione *Proposed
  addition*, con sette decisioni lasciate al maintainer; dal 23 dicembre sono
  la Parte B del protocollo (vedi sotto).
- **Decisioni del maintainer che questo aggiornamento apre:**
  - adottare o no i requisiti proposti, con margine e soglia minima di fonti
    inaffidabili vive;
  - se il vincolo di metà dicembre copre le baseline di sola ricerca (vedi la
    nota in apertura di questa sezione);
  - ampliare la coda bassa prima di gennaio: fonti scelte solo per rating,
    prima di qualunque punteggio. `data/ratings.csv` oggi non ha righe Low o
    Very Low, quindi servono nuove ricerche su MBFC;
  - correggere "fonti mai viste" nei documenti che lo dicono.

## Aggiornamento del 23 dicembre: v1.12.0

Tutto il lavoro su `main` dopo la v1.11.0 è raccolto nella sezione `[1.12.0]`
del [`CHANGELOG.md`](../CHANGELOG.md); stesso ENGINE 1.4, nessun segnale, peso
o banda cambiato. La pubblicazione su PyPI parte solo quando il maintainer
crea la GitHub Release.

- **Dentro la versione:** i blocchi di novembre (trasparenza degli output,
  intervalli bootstrap, bozza del protocollo di gennaio, `blind_panel`,
  lavori correlati), il confronto con le baseline del 2 dicembre, la
  correzione dello script di avvio delle sessioni cloud, e i minimi delle
  dipendenze alzati (fastapi, sqlalchemy, redis, prometheus-client,
  pytest-asyncio).
- **Repository:** nessuna PR aperta al 23 dicembre; la cancellazione
  automatica dei rami dopo il merge è attiva.
- **Pubblicata:** la v1.12.0 è su GitHub e su PyPI dal 23 dicembre.
- **Descrizione del repository corretta dal maintainer (23 dicembre).** Non
  dichiara più la conformità: dice "Designed with GDPR and EU AI Act in mind;
  no legal compliance assessment completed", in inglese e in italiano. Il
  README ha la stessa frase in italiano sotto il motto. Resta l'argomento
  (*topic*) `gdpr-compliant-ai`, che ripete la vecchia affermazione.
- **Protocollo di gennaio pronto per la firma (23 dicembre).** In
  [`calibration.md`](calibration.md) ogni decisione aperta ha ora un valore.
  Quattro le ha scelte il maintainer il 23 dicembre:
  - il criterio si giudica solo sui messaggi nuovi (dal 1° ottobre 2026 al
    10 gennaio 2027), non sullo snapshot intero;
  - il candidato cambia solo i pesi; soglie delle fasce, soglia di `silence`
    e coefficiente della penalità passano alla primavera;
  - la coda bassa si amplia per la primavera e non entra nel giudizio di
    gennaio;
  - la soglia delle 100 fonti resta.

  Gli altri valori sono raccomandazioni che la firma conferma. Il protocollo
  scrive in anticipo l'esito atteso: tra 90 e 99 fonti valutate, quindi
  probabilmente "non raggiunto: dimensione dell'holdout"; concordanza attesa
  sotto 0,78; confronto con le regole sui timestamp "non conclusivo", perché
  le fonti inaffidabili in elenco sono 16 e la soglia minima è 20.
- **Prova generale eseguita (23 dicembre).** `research/protocol_rehearsal.py`
  ha eseguito l'intera sequenza del protocollo con SBERT sugli snapshot nel
  repository (addestramento fino al 31 agosto, verifica su settembre): 42
  controlli su 42, 54 minuti su 4 processori senza scheda grafica. Sono stati
  letti solo conteggi e tempi; pesi e metriche di prova sono stati cancellati.
  La prova va ripetuta sulla macchina che eseguirà la misura di gennaio.
- **Parte B scelta dal maintainer (23 dicembre).** Il confronto con le regole
  sui timestamp è adottato; la casella è segnata nel blocco di firma. A
  gennaio può dare solo "non conclusivo" (16 fonti inaffidabili in elenco,
  soglia minima 20).
- **Ancora aperto prima del 12 gennaio:** la firma del protocollo da parte
  del maintainer (le due dichiarazioni, il commit, nome e data), da fare prima
  di calcolare il candidato, e 0 etichette umane.

## Fase 1 — breve termine (0–4 settimane): chiudere il lavoro aperto

Legenda: **S** / **M** / **L** = sforzo piccolo / medio / grande.

- [x] Allineare `docs/compliance.md` alle soglie del codice (volatility 0,3,
  silence 96 h) — **S** — [#153](https://github.com/Leapfrog-LSA/CATS-Contextual-Ambiguity-Trust-Scoring/pull/153).
- [x] Rendere robusti i due test di fallback SBERT/BERT, forzando l'assenza
  della dipendenza invece di presumerla — **S** — [#153](https://github.com/Leapfrog-LSA/CATS-Contextual-Ambiguity-Trust-Scoring/pull/153).
- [x] Alzare la copertura unitaria di `signals/coherence.py` (52% → 100%) e
  `scoring/weights.py` (64% → 98%) — **M** — [#154](https://github.com/Leapfrog-LSA/CATS-Contextual-Ambiguity-Trust-Scoring/pull/154).
- [x] Far ricadere sui pesi statici un file di pesi strutturalmente errato,
  invece di sollevare `AttributeError` a ogni valutazione — **S** — [#155](https://github.com/Leapfrog-LSA/CATS-Contextual-Ambiguity-Trust-Scoring/pull/155)
  (loader di produzione) e [#156](https://github.com/Leapfrog-LSA/CATS-Contextual-Ambiguity-Trust-Scoring/pull/156) (loader offline di `cats.calibration.evaluate`).
- [x] Spostare la raccolta degli snapshot nel repo dati `cats-snapshots` — **M**
  — [#151](https://github.com/Leapfrog-LSA/CATS-Contextual-Ambiguity-Trust-Scoring/pull/151), cutover del 30 settembre.
  - **Cosa resta qui:** in `data/snapshots/` ci sono 67 snapshot, dal
    2026-07-02 al 2026-09-30.
  - **Download verificato:** `make snapshots-download` scarica gli stessi 67
    file, identici byte per byte e senza conflitti.
  - **Routine:** la routine giornaliera che faceva il commit su `main` è
    disattivata.
- [ ] Allineare le dichiarazioni sul TLS — **S** — decisione del maintainer.
  `compliance.md` e il rischio R8 citano "TLS 1.3 (nginx)", ma in
  `deploy/nginx.conf` il blocco HTTPS è commentato. Due strade: attivarlo con i
  certificati, oppure dichiarare il TLS responsabilità di chi installa CATS.
- [ ] Automatizzare `make tranco-download` (workflow periodico o build Docker)
  — **S/M** — prima va verificata la licenza della lista Tranco. Senza la
  tabella, la componente "popolarità" della penalità di dominio non si attiva.
- [ ] Pubblicare la demo su Hugging Face Spaces e mettere l'URL nel README —
  **S** — umano.
- [ ] Esportare il PDF del whitepaper v1.1, depositarlo su Zenodo, poi inserire
  il concept DOI in `CITATION.cff` e il badge nel README — **S** — umano
  ([`zenodo_deposit_checklist.md`](zenodo_deposit_checklist.md)).
- [x] Correggere la descrizione del repo su GitHub, che diceva "GDPR & EU AI
  Act compliant" — **S** — fatto dal maintainer il 23 dicembre. Resta da
  togliere l'argomento `gdpr-compliant-ai`.
- [x] ~~Verificare che l'indirizzo email di contatto riceva davvero~~ — superato (novembre): l'indirizzo è stato tolto da tutti i documenti; le segnalazioni passano da GitHub (`SECURITY.md`).
- [x] Far funzionare `alembic upgrade head` dentro l'immagine Docker (falliva
  con "No module named 'cats'") — **S** — `prepend_sys_path` in `alembic.ini`,
  più un controllo nel job `docker` della CI.
- [x] Controllo della robustezza della chiave API all'avvio (threat model T7)
  — **S** — in produzione l'API non parte con chiavi sotto i 32 caratteri;
  procedura di rotazione in `docs/api.md`.
- [ ] Pulizia del repo — **S** — umano: cancellare i rami già uniti o
  abbandonati, attivare la cancellazione automatica dei rami dopo il merge e
  gli avvisi Dependabot; facoltativo, riallineare il tag `v1.9.0` a `main`.

## Fase 2 — medio termine (1–3 mesi, ottobre–dicembre 2026): dati, primi utenti, API più solida

- [ ] Portare l'holdout futuro oltre le 100 fonti con storia di più mesi —
  **L** — richiede la raccolta attiva e tempo di calendario. Aggiungere fonti
  italiane regionali e istituzionali con rating verificati, seguendo
  [`dataset_expansion_runbook.md`](dataset_expansion_runbook.md); `labels.jsonl`
  non si rigenera mai.
- [x] Spostare il filtro sui timestamp anomali dentro la pipeline di
  calibrazione — **M**. Prima viveva solo in
  `research/snapshot_history_audit_2026-09.py`, e le date del 1970 o del
  2022–2024 falsano `silence`. Ora è in `merge_snapshots`, con le opzioni
  `--not-before` / `--not-after` disattivate di default. Tocca solo il dataset,
  non lo scoring live. Con i dati al 25 settembre il filtro dà 100 fonti con
  almeno 10 messaggi puliti (erano 99 al 13 settembre).
- [x] Confronto con le baseline (segnali singoli, pesi statici, regole sui
  soli timestamp), con intervalli appaiati — **M** — 2 dicembre,
  [`baseline_comparison_2026-12.md`](baseline_comparison_2026-12.md).
  Esplorativo: l'holdout è già stato usato.
- [ ] Ampliare la coda bassa viva (fonti inaffidabili che pubblicano ancora)
  — **L** — umano. È la condizione per decidere il confronto con le regole
  sui timestamp; oggi sono 8.
- [ ] Raccogliere almeno 20 etichette umane in `data/human_labels.jsonl`
  (modulo di feedback sul punteggio, redazioni di fact-checking) — **M** —
  dipende dal lancio.
- [ ] Lancio pubblico e prime "good first issue" — **M** — umano; dopo demo e
  DOI. Il piano di lancio resta fuori da questo repo.
- [x] Rafforzare l'API — **M**:
  - [x] proteggere `/metrics`: il proxy nginx ora risponde `403`, e Prometheus
    legge le metriche direttamente da `app:8000` sulla rete interna;
  - [x] test di carico su `/evaluate` e `/batch`
    ([`load_test_2026-09.md`](load_test_2026-09.md)). Tre cose emerse, ognuna
    da correggere con una modifica separata:
    - con più client il throughput crolla di 7–10 volte, perché spaCy viene
      chiamato da più thread insieme. **Corretto:** ora `coherence` gira su un
      thread dedicato, e con 4 client a 10 messaggi l'API regge 10,5 richieste
      al secondo invece di 1,3, con punteggi identici;
    - il timeout di 30 s di nginx è più corto di quanto il limite di 2 MB
      permette di elaborare. **Corretto:** ora è 120 s; una richiesta da
      1,96 MB passa (200 in 32 s) invece di ricevere 504;
    - un solo worker usa al massimo 1,5 core. **Corretto:** il numero di
      worker si imposta con `WEB_CONCURRENCY` (2 in `docker-compose.yml`) e
      `/metrics` somma tutti i worker. Con 4 client, 2 worker raddoppiano il
      throughput.
  - [x] documentare i limiti di dimensione del payload, i rate limit e i codici
    di errore (`docs/api.md` → *Limits and errors*).
- [ ] Threat model e pen-test leggero (rischio R8) — **M** — il pen-test
  richiede un revisore esterno.
  - [x] Bozza tecnica del threat model:
    [`threat_model_2026-09.md`](threat_model_2026-09.md). Contiene 11 punti.
    Quelli di gravità media sono:
    - una sola chiave può monopolizzare il thread NLP;
    - Postgres e Redis sono esposti sull'host con credenziali di default;
    - l'header `X-Forwarded-For` è considerato affidabile di default;
    - non c'è separazione tra chi valuta e chi risolve i ricorsi;
    - la purga copre solo l'audit log.

    La bozza va rivista dal maintainer.
  - [x] Chiusi al 4 ottobre: T2, T3, T8, T9; T10 in parte (vedi sopra). T7
    chiuso il 6 ottobre.
  - [ ] Aperti, con una decisione del maintainer prima del codice: T1 (limiti
    di testo e concorrenza per chiave), T4 (ruolo di revisore per i ricorsi),
    T5 (conservazione dei dati per tutte le tabelle, IP in chiaro), T6
    (cifratura dell'audit legata alla riga, rotazione delle chiavi), T11
    (dichiarazioni sul TLS, vedi Fase 1; la dichiarazione sul JWT è corretta
    il 9 ottobre).
  - [ ] Pen-test esterno.
- [x] Bozza tecnica del piano di monitoraggio post-market (Art. 72) —
  [`eu_ai_act/post_market_monitoring_art72.md`](eu_ai_act/post_market_monitoring_art72.md),
  7 novembre; soglie, cadenze e responsabile restano TODO umani, i punti
  legali vanno verificati da un legale.
- [ ] **Vincolo:** nessuno spike su nuovi segnali fino a metà dicembre 2026. Si
  riapre solo con più dati **e** un utente che lo chieda. Confermato dal
  maintainer il 15 novembre.

## Fase 3 — lungo termine (3–6+ mesi, gennaio–giugno 2027): ricalibrazione v2.0, conformità, pubblicazione

- [ ] **Ricalibrazione completa, primo tentativo il 12 gennaio 2027** — **L** —
  dipende dai dati della Fase 2.
  - Cosa: a gennaio solo i pesi (scelta del maintainer, 23 dicembre); bande
    80/60/40/20, `silence` per tipo di fonte e coefficiente della penalità di
    dominio al tentativo di primavera.
  - Criterio di uscita: concordanza ≥ 0,78 su un holdout futuro ≥ 100 fonti e
    recall della coda bassa in miglioramento. Se non è soddisfatto, nuovo
    tentativo in primavera.
  - Nota del 2 dicembre: il criterio può essere soddisfatto senza che CATS
    batta una regola sui timestamp. La proposta di aggiungere quel confronto
    al protocollo aspetta la decisione del maintainer (vedi l'aggiornamento di
    dicembre).
  - Nota del 23 dicembre: quel confronto è ora la Parte B del protocollo;
    entra solo se il maintainer la spunta alla firma.
  - **Candidate da valutare (non approvate).** Annotate il 15 novembre 2026,
    con la descrizione controllata sul codice di `main`. Ogni voce è una
    **proposta in attesa di decisione del maintainer**; nessuna ha codice.
    Tutte cambiano i punteggi, quindi ognuna richiede ricalibrazione,
    ri-validazione sull'holdout futuro e bump di `ENGINE_VERSION`.
    - **Coerenza con meno di 2 messaggi** — *proposta in attesa di decisione
      del maintainer.* Oggi entrambi i backend (`_ner_coherence` e
      `_sbert_coherence` in `cats/signals/coherence.py`) restituiscono
      `value=100.0` con `confidence=0.0` e `reason: "insufficient_messages"`.
      Proposta: portare quel valore di ripiego a 50, lasciando la confidenza
      a 0. È una mitigazione parziale del caso "feed quasi vuoto che risulta
      alto", non la sua chiusura: con meno di 2 messaggi anche `silence` e
      `volatility` (sotto 3 messaggi) restituiscono 0, e `gaming` restituisce
      0 sotto 10 token (`nlp_gaming_min_tokens`, `cats/core/config.py`);
      sotto 5 messaggi è nulla solo la sottocomponente burst. Un valore 0,
      invertito, vale 100 sull'asse di affidabilità. Il ramo
      `nlp_unavailable` del backend NER restituisce già 50.
    - **Confidenza nell'aggregazione** — *proposta in attesa di decisione del
      maintainer.* Oggi `aggregate_score` (`cats/scoring/engine.py`) fa la
      media pesata dei valori sull'asse di affidabilità e non usa la
      confidenza (la usa solo `apply_domain_penalty`, per saltare un dominio
      non valutato). Confrontare l'aggregazione attuale con due varianti:
      peso effettivo = peso × confidenza, rinormalizzato; oppure valore
      avvicinato a un neutro in proporzione a 1 − confidenza. Dipende dalla
      registrazione della confidenza nei dataset (blocco 2 del piano di
      novembre): su `main` le righe di `data/train.jsonl` e
      `data/holdout_future.jsonl` hanno solo `source_type`, `signals` e
      `label`, senza confidenza.
    - **Silenzio con istante di riferimento** — *proposta in attesa di
      decisione del maintainer.* Oggi `compute_silence`
      (`cats/signals/silence.py`) conta solo gli intervalli tra messaggi
      consecutivi oltre la soglia (96 h per tutti i tipi di fonte); il tempo
      trascorso dall'ultimo messaggio non entra. Variante: un istante di
      riferimento esplicito e opzionale, che aggiunge l'intervallo
      dall'ultimo messaggio a quell'istante, con la stessa soglia di 96 h.
      Resta aperto da dove prendere l'istante di riferimento nei dataset.
    - **Volatilità con backend BERT** — *proposta in attesa di decisione del
      maintainer.* Il backend esiste già: `compute_volatility` usa
      `sentiment_polarity` (`cats/signals/sentiment.py`), che con
      `SENTIMENT_BACKEND=bert` usa un modello transformers italiano e, se
      mancano dipendenze o modello, ripiega su TextBlob (il default). Proposta:
      misurarlo contro le etichette a parità di backend di coerenza. Va
      chiarito con il maintainer se il vincolo di metà dicembre sui nuovi
      segnali copre anche questa misura.
    - **Pesi distinti per backend di coerenza (SBERT e NER)** — *proposta in
      attesa di decisione del maintainer.* Oggi `data/calibrated_weights.json`
      ha una sola tabella per gruppo di tipo di fonte (`default`, `news`),
      calibrata con il backend SBERT; `cats/scoring/weights.py` non distingue
      il backend. La regola di arresto va dichiarata prima della misura.
    - **Vista Admiralty A–F** — *proposta in attesa di decisione del
      maintainer.* È già una voce di questa fase (più sotto). Nota: la
      mappatura va definita sui nomi delle fasce (`high`, `medium_high`,
      `medium`, `low`, `very_low`, da `determine_band`), non sulle soglie
      numeriche, che possono spostarsi con la ricalibrazione; è una
      convenzione di visualizzazione da approvare.
  - **Punto aperto per il maintainer — concordanza 0,750 o 0,755.** Il
    `README.md` (sezioni "The coherence backend matters" e "Honest limits") confronta
    il ≈0,62 del backend NER con una concordanza calibrata di **0,750**;
    `docs/signal_diagnosis_2026-07.md` riporta per l'aggregato calibrato
    **0,755** (Spearman +0,553) e confronta lo stesso ≈0,62 con 0,755.
    Secondo `docs/calibration.md`, 0,755 è la validazione originale del 6
    luglio e 0,750 il valore attuale dopo le correzioni di agosto, ma il
    documento di luglio non lo dice. Nessuno dei due numeri è stato
    modificato: decidere se annotare la data del dato nel documento di
    diagnosi o allineare il confronto.
- [ ] Release v2.0 — **M** — dipende dalla ricalibrazione; la GitHub Release
  (che pubblica su PyPI) richiede la conferma del maintainer.
  - `ENGINE_VERSION` 2.0 e changelog di rottura (punteggi non comparabili);
  - `/explain` segnala le valutazioni fatte con un motore precedente;
  - accuracy declaration aggiornata con i numeri misurati.
- [ ] Terza fetta di validazione sulle etichette umane, riportata separata da
  quella MBFC — **M** — servono almeno 20 etichette.
- [ ] Stack NLP per l'inglese dentro la stessa ricalibrazione — **M/L** —
  dipende da un holdout più ampio. Lo spike era promettente ma non spedito (34
  fonti inglesi su 53); serve prima una vera categoria "english" nel
  rilevatore di lingua.
- [ ] Classificazione EU AI Act con un legale, nomina del responsabile del
  rischio e firme — **L** — umano/legale. Se l'esito è "alto rischio": Annex IV
  completo, sistema di gestione della qualità, valutazione di conformità.
- [ ] Vista opzionale dell'output sulla griglia Admiralty (A–F), per la
  leggibilità da parte degli analisti, senza cambiare il punteggio — **M**.
- [ ] Preprint o paper dopo la v2.0, con nuova versione su Zenodo; valutare una
  validazione esterna con un gruppo di ricerca sulle testate italiane — **M**.
- [ ] Nuovi segnali OSINT (credibilità del contenuto basata su modello,
  corroborazione tra fonti) — **L** — solo con un set di validazione in grado
  di distinguerli dal rumore e un utente che li chieda.
- [ ] Scalabilità (coda di worker per `/batch`, cache degli embedding SBERT) —
  **L** — solo quando esiste un deployment esterno reale.

## Rischi principali

- **Calibrazione:** la discriminazione dipende da `silence`. Una fonte ostile
  che pubblica a ritmo regolare passa inosservata: oggi 2 fonti inaffidabili su
  3 sfuggono.
- **Valore aggiunto non dimostrato:** sull'holdout attuale CATS non è
  dimostrabilmente migliore di una regola sull'età dell'ultimo articolo, e non
  segnala nessuna fonte inaffidabile tra quelle che pubblicano con regolarità
  ([`baseline_comparison_2026-12.md`](baseline_comparison_2026-12.md)).
- **Dati:** campione piccolo (53 fonti nell'holdout, tutte presenti anche nel
  train) ed etichette MBFC sbilanciate verso l'inglese. I numeri sono indicativi, non un'accuratezza
  certificata.
- **Tecnico:** i pesi calibrati presuppongono il backend SBERT. Con
  l'installazione di base (NER) la concordanza scende verso 0,62: chi installa
  CATS senza extra ottiene un sistema peggiore di quello documentato.
- **Normativo:** la classificazione EU AI Act non è determinata. L'uso in
  ambito forze dell'ordine, migrazione o giustizia può farlo rientrare
  nell'alto rischio. Affermazioni di conformità non verificate (l'argomento
  `gdpr-compliant-ai` del repo, TLS) sono un rischio legale e reputazionale;
  la descrizione del repo è stata corretta il 23 dicembre.
- **Diritti sui dati:** gli snapshot pubblici ridistribuiscono testi di feed di
  terzi. La questione è ora documentata in bozza in `NOTICE.md` e
  `DATA_LICENSE` (con l'inventario dei testi e i segnali di riserva TDM), ma
  la base giuridica e la scelta se tenere pubblici i testi restano decisioni
  umane/legali.
- **Adozione:** 0 etichette umane e nessun utente esterno. Se la Fase 2 non
  porta dati, la ricalibrazione di gennaio avrà poco di nuovo su cui lavorare.
- **Operativo:** un solo maintainer, e automazioni che si possono disattivare
  senza che nessuno se ne accorga (la raccolta giornaliera degli snapshot).
