# Guida: aggiungere fonti inaffidabili (la "coda bassa")

*Per il maintainer. Serve a preparare il tentativo di primavera 2027.*

Questa guida spiega come aggiungere al registro di CATS nuove fonti
inaffidabili, cioè con rating MBFC **Low** o **Very Low**. Ti basta un file
compilato a mano e un comando. Il comando prima controlla e basta. Scrive solo
se glielo chiedi.

## Prima di cominciare

- **Aspetta la firma del protocollo.** In `docs/calibration.md`, voce *Low
  tail*, hai deciso il 23 dicembre: il lavoro comincia dopo la firma.
- **I termini d'uso di MBFC sono ancora una domanda per il legale**
  (`docs/calibration.md`, *Left to counsel*; `NOTICE.md`). Il protocollo non
  decide se puoi cominciare prima della risposta. La decisione è tua. Il
  protocollo chiede di registrarla insieme alla prima riga nuova. Dove
  scriverla (per esempio nel messaggio del commit) lo scegli tu.
- **Lo strumento non scarica nulla da MBFC.** Le pagine MBFC le leggi tu. Il
  comando usa solo quello che hai trascritto.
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
  (`LOW` va bene). Qualsiasi altro valore fa scartare la riga. Lo strumento
  non indovina e non corregge il rating.
- Il dominio di `site_url` deve essere lo stesso di `domain`.
- Se non conosci il feed, lascia vuoto `rss_url`. Lo strumento lo cerca nella
  homepage. Se non lo trova, la fonte viene saltata.
- Se usi Excel, salva come **"CSV UTF-8"**. Il separatore può essere la
  virgola o il punto e virgola.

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
| `GIÀ PRESENTE` | La fonte c'è già (stesso dominio, stesso nome o stesso feed) nei file del registro o nel registro di disinformazione, oppure ripete una riga precedente del tuo file |
| `SALTATA` | C'è un motivo, scritto sotto: riga incompleta, rating non ammesso, feed non scaricabile, feed non interpretabile |

Accanto alle righe aggiungibili vedi anche il numero di articoli nel feed. È
solo un'informazione: **non è un criterio** e non decide nulla.

Se una riga è saltata perché è incompleta o ha un errore, correggila nel file e
rilancia la prova.

## 3. Applica

Quando l'esito ti convince, rilancia lo stesso comando con `--apply`:

```bash
python -m cats.calibration.add_low_tail --candidates candidate_coda_bassa.csv --apply
```

Il comando ricontrolla tutto e poi:

- **aggiunge in fondo** le righe nuove a `data/ratings.csv`,
  `data/ratings_provenance.csv` e `data/labels.jsonl`. Le righe che c'erano
  restano identiche;
- scrive nel registro `data/low_tail_additions_log.csv` una riga per ogni
  candidata: data (UTC), dominio, esito, motivo. Il file nasce alla prima
  applicazione.

Puoi rilanciarlo sullo stesso file: le fonti già aggiunte risultano
`GIÀ PRESENTE` e non vengono ripetute. Il registro invece cresce a ogni
applicazione, perché registra ogni tentativo.

## 4. Cosa controllare dopo

1. **Le modifiche sono solo aggiunte.** Con `git diff data/` devi vedere solo
   righe nuove in fondo ai tre file, nessuna riga cambiata o tolta.
2. **Il registro.** Apri `data/low_tail_additions_log.csv` e controlla le
   righe di oggi: ogni candidata ha il suo esito e, se è saltata, il motivo.
3. **Salva nel repository.** Fai il commit dei tre file, del registro e, se
   vuoi, del tuo file delle candidate.
4. **Gennaio.** Le fonti aggiunte dopo il **30 settembre 2026** non entrano
   nel giudizio di gennaio. La data nel registro le riconosce: tutte quelle
   aggiunte con questo strumento sono successive.
5. **Il raccoglitore.** La raccolta giornaliera continua nel repository
   privato `cats-snapshots` (`data/README.md`). Come il raccoglitore legge le
   nuove righe di `data/labels.jsonl` da questo repository **non risulta**
   dal repository. Va controllato da te. Il controllo è uno solo: nello
   snapshot successivo guarda **solo il numero di fonti**. Deve essere
   cresciuto quanto le fonti aggiunte. Non guardare il contenuto.
   Attenzione: il blocco di firma dice che nessuno snapshot successivo al 30
   settembre 2026 viene esaminato prima della corsa di gennaio. Se contare le
   fonti valga come "esaminare" lo decidi tu. Nel dubbio, fai questo
   controllo dopo la corsa di gennaio.

## Cosa lo strumento non fa

- Non calcola né mostra punteggi, segnali, `silence` o quanto spesso una fonte
  pubblica. Non ordina le candidate.
- Non contatta MBFC. Non corregge e non completa i rating.
- Non usa `data/disinfo_sources.csv` per decidere nulla: lo legge solo per
  riconoscere un doppione.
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
