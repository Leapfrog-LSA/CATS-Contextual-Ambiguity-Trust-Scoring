# Guida: aggiungere fonti inaffidabili (la "coda bassa")

*Per il maintainer. Serve a preparare il tentativo di primavera 2027.*

Questa guida spiega come aggiungere al registro di CATS nuove fonti
inaffidabili, cioè con rating MBFC **Low** o **Very Low**. Ti bastano un file
compilato a mano e un comando. Il comando prima controlla e basta. Scrive solo
se glielo chiedi.

## Prima di cominciare

- **Quando cominciare.** In `docs/calibration.md`, voce *Low tail*, il 23
  dicembre hai deciso che le fonti nuove servono per la primavera, non per
  gennaio. Il protocollo propone che il lavoro cominci dopo la firma: lo
  confermi firmando. Finché il blocco di firma non è compilato, il protocollo
  non è in vigore.
- **I termini d'uso di MBFC sono ancora una domanda per il legale**
  (`docs/calibration.md`, *Left to counsel*; `NOTICE.md`). Il protocollo non
  decide se puoi cominciare prima della risposta. La decisione è tua. Il
  protocollo chiede di registrarla insieme alla prima riga nuova. Dove
  scriverla (per esempio nel messaggio del commit) lo scegli tu.
- **Lo strumento non apre le pagine di MBFC.** Le pagine MBFC le leggi tu. Il
  comando usa solo quello che hai trascritto. Rifiuta anche un sito o un feed
  che sia un indirizzo di MBFC.
- **Scegli le fonti solo per rating.** Non scegliere una fonte perché pubblica
  molto, perché sembra attiva o perché pensi che CATS la riconoscerà. Il
  protocollo vuole fonti scelte "by rating alone, before any scoring".
  Altrimenti il confronto di primavera è falsato. Lo strumento non calcola e
  non mostra punteggi, segnali o frequenza di pubblicazione, e tiene le righe
  nell'ordine in cui le scrivi.

## 1. Compila il file delle candidate

Copia il modello `examples/low_tail_candidates_template.csv` e dagli un nome
tuo, per esempio `candidate_coda_bassa.csv`. Un esempio già compilato, con
fonti finte, è in `examples/low_tail_candidates_example.csv`.

Una riga per ogni fonte. Le colonne:

| Colonna | Cosa scrivere | Obbligatoria |
|---|---|---|
| `domain` | Il dominio del sito, per esempio `sitoesempio.it` (senza `www.`) | sì |
| `name` | Il nome della fonte. Se lo lasci vuoto si usa il dominio | no |
| `mbfc_rating` | Il *Factual Reporting* che leggi su MBFC: `Low` oppure `Very Low` | sì |
| `mbfc_url` | L'indirizzo della pagina MBFC che hai letto | sì |
| `retrieved` | Il giorno in cui hai letto la pagina, nella forma `AAAA-MM-GG` | sì |
| `site_url` | L'indirizzo della homepage del sito | sì |
| `rss_url` | L'indirizzo del feed RSS, se lo conosci | no |
| `source_type` | `news` (il solito), `social` o `default`. Vuoto vuol dire `news` | no |

Regole:

- Scrivi il rating **come lo leggi**. Maiuscole o minuscole non contano
  (`LOW` va bene). Qualsiasi altro valore rende la riga non valida. Lo
  strumento non indovina e non corregge il rating.
- Il dominio di `site_url` deve essere lo stesso di `domain`.
- La data va scritta proprio così: `2027-01-15` (anno, mese, giorno).
- Il nome (`name`) non deve essere già usato da un'altra fonte del registro e
  non può cominciare con `=`, `+`, `-` o `@` (Excel lo leggerebbe come una
  formula).
- Se non conosci il feed, lascia vuoto `rss_url`. Lo strumento lo cerca nella
  homepage. Se non lo trova, te lo dice: scrivi tu l'indirizzo e rilancia.
- Se usi Excel, scegli **Salva con nome → "CSV UTF-8 (delimitato da
  virgole)"**. Il separatore può essere la virgola o il punto e virgola. Se il
  file è salvato in un altro formato, il comando si ferma e te lo dice.

## 2. Lancia la prova

Dalla cartella del repository:

```bash
python -m cats.calibration.add_low_tail --candidates candidate_coda_bassa.csv
```

La prova **non modifica nessun file**. Per ogni riga ti dice uno di questi
esiti:

| Esito | Cosa vuol dire |
|---|---|
| `AGGIUNGIBILE` | La riga è completa, il rating è ammesso, la fonte è nuova, il feed si scarica e si legge |
| `GIÀ PRESENTE` | La fonte c'è già in `data/labels.jsonl`, `data/ratings.csv` o `data/ratings_provenance.csv` (stesso dominio, oppure stesso feed di un'altra fonte), oppure ripete una riga precedente del tuo file |
| `SALTATA` | Il feed non va: **non scaricabile** (il sito non risponde o rifiuta), **non interpretabile** (non è un feed RSS/Atom valido, oppure non contiene nessun articolo con data e testo), oppure **non trovato** (`rss_url` vuoto e la homepage non ne indica uno) |
| `NON VALIDA` | Un errore nella riga, scritto sotto: manca un dato, il rating non è Low o Very Low, una data o un indirizzo scritti male, un nome già usato. Correggi la riga e rilancia |

`GIÀ PRESENTE` e `SALTATA` escludono la fonte: il protocollo ammette solo due
motivi di esclusione, cioè la fonte è già presente oppure il feed non si
scarica. `NON VALIDA` non è un'esclusione: è un errore da correggere.

Accanto alle righe aggiungibili vedi anche il numero di articoli nel feed. È
solo un'informazione: **non è un criterio** e non decide nulla. Come nel
raccoglitore, si contano solo gli articoli con una data e un testo; le date non
vengono mostrate né usate.

A volte compare una **nota** su una riga aggiungibile, per esempio quando il
dominio è un sottodominio di una fonte già presente. La nota non cambia
l'esito: controlla tu che non sia la stessa fonte.

Se il comando si ferma con un messaggio che comincia con `ERRORE:`, il
problema è nel file (formato, colonne) o nei file del registro: il messaggio
dice cosa fare.

## 3. Applica

Quando l'esito ti convince, rilancia lo stesso comando con `--apply`:

```bash
python -m cats.calibration.add_low_tail --candidates candidate_coda_bassa.csv --apply
```

Il comando ricontrolla tutto e poi scrive. Le righe che prima erano
`AGGIUNGIBILE` ora risultano `AGGIUNTA`. In particolare:

- **aggiunge in fondo** le righe nuove a `data/ratings.csv`,
  `data/ratings_provenance.csv` e `data/labels.jsonl`. Le righe che c'erano
  restano identiche;
- scrive nel registro `data/low_tail_additions_log.csv` una riga per ogni
  candidata: data (UTC), dominio, esito, motivo. Il file nasce alla prima
  applicazione.

Le scritture avvengono **tutte o nessuna**. Se qualcosa va storto (disco pieno,
un file aperto in Excel), il comando rimette i file come erano e te lo dice.
Se invece il computer si spegne a metà, o il comando non riesce a rimettere i
file come erano, resta un file di blocco,
`data/.add_low_tail.lock`. Finché c'è, il comando si ferma, non tocca nulla e
ti scrive i passi da fare: guardare che cosa è cambiato, togliere le righe
lasciate a metà, cancellare il file di blocco e rilanciare. Non cancellare il
file di blocco prima di aver guardato. Se hai un dubbio, chiedi a una sessione
di Claude Code. Per non rischiare, fai il commit dopo ogni applicazione.

Se interrompi il comando (Ctrl-C, o chiudendo il terminale), il messaggio ti
dice che cosa è successo: «Le righe nuove non sono state aggiunte» se i file
sono tornati come erano, oppure «Le righe nuove SONO state aggiunte» se
l'interruzione è arrivata a scrittura già finita. Nel secondo caso le righe
sono complete: controlla con `git status` e `git diff`.

Puoi rilanciarlo sullo stesso file: le fonti già aggiunte risultano
`GIÀ PRESENTE` e non vengono ripetute. Il registro invece cresce a ogni
applicazione, perché registra ogni tentativo.

## 4. Cosa controllare dopo

1. **Le modifiche sono solo aggiunte.** Con `git diff data/` devi vedere solo
   righe nuove in fondo ai tre file, nessuna riga cambiata o tolta.
2. **Il registro.** Apri `data/low_tail_additions_log.csv` e controlla le
   righe di oggi: ogni candidata ha il suo esito e, se è saltata, il motivo.
3. **Salva nel repository.** Fai il commit dei tre file, del registro e, se
   vuoi, del tuo file delle candidate, su un ramo nuovo con una pull request
   verso `main`. Se non sai fare il commit, chiedi a una sessione di Claude
   Code di farlo su un ramo nuovo con una pull request.
4. **Gennaio.** Le fonti aggiunte dopo il **30 settembre 2026** non entrano
   nel giudizio di gennaio. La data nel registro permette di riconoscerle:
   tutte quelle aggiunte con questo strumento sono successive.
5. **Il raccoglitore.** Attenzione prima di tutto: nel blocco di firma
   dichiari che nessuno snapshot successivo al 30 settembre 2026 è stato
   valutato o esaminato. Se contare le fonti di uno snapshot valga come
   "esaminarlo" lo decidi tu. Nel dubbio, fai questo controllo dopo la corsa
   di gennaio.

   La raccolta giornaliera continua nel repository privato `cats-snapshots`
   (`data/README.md`). Come il raccoglitore legge le nuove righe di
   `data/labels.jsonl` da questo repository **non risulta** dal repository:
   va controllato da te. Se decidi di farlo prima di gennaio, nello snapshot
   successivo guarda **solo il numero di fonti**, non il contenuto. Il numero
   dovrebbe aumentare, ma non per forza di tante fonti quante ne hai
   aggiunte: uno snapshot contiene solo le fonti il cui feed è stato raccolto
   quel giorno (lo snapshot del 30 settembre 2026 ha 103 fonti, mentre
   `data/labels.jsonl` oggi ha 163 righe). Come ottenere il numero senza
   aprire lo snapshot non risulta da questo repository: chiedilo a chi
   gestisce il raccoglitore.

## Cosa lo strumento non fa

- Non calcola né mostra punteggi, segnali, `silence` o quanto spesso una fonte
  pubblica. Non ordina le candidate.
- Non apre indirizzi di MBFC, nemmeno se il sito o il feed di una fonte vi
  rimanda: in quel caso la fonte è `SALTATA`. Non corregge e non completa i
  rating.
- Non legge `data/disinfo_sources.csv`: una fonte che compare solo lì è
  trattata come nuova.
- Non riscrive i file del registro e non tocca il catalogo
  `data/Fonti_OSINT.csv`.
- Non tocca il protocollo, i pesi, le soglie o i segnali.

## Da decidere (maintainer)

- Come scegli quali pagine MBFC Low/Very Low leggere, in modo che la scelta
  resti "solo per rating" (per esempio: tutte quelle di un elenco, nell'ordine
  dell'elenco).
- Se ritentare una fonte saltata per un feed che non si scarica, e quante
  volte. Ogni tentativo resta nel registro.
- Dove registrare la decisione sul via libera del legale per MBFC.
- Se contare le fonti di uno snapshot successivo al 30 settembre prima della
  corsa di gennaio sia ammesso.
- Il protocollo parla solo di feed "che non si scarica". Decidi se valgono
  allo stesso modo anche un feed "non interpretabile" e un feed "non trovato",
  oppure se in quei casi vada cercato un altro feed a mano.
- Se escludere le fonti che compaiono nel registro di disinformazione
  (`data/disinfo_sources.csv`). Oggi lo strumento non le esclude, perché il
  protocollo ammette solo due motivi di esclusione; escluderle sarebbe una
  regola di scelta in più, da decidere e scrivere prima di cominciare.
