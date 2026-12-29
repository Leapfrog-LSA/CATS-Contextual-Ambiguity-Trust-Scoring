# CATS — Roadmap semplice

*Aggiornata al 24 dicembre 2026. Riassume in parole semplici la
[roadmap completa](piano_sviluppo_roadmap_2026-09.md), che resta il
riferimento. Non prende decisioni: quelle indicate come "del maintainer" o
"del legale" sono ancora aperte.*

## In breve

**A CATS non mancano funzioni: mancano giudizi umani sulle fonti e una prova
che il punteggio serva.** Il lavoro dei prossimi mesi è raccogliere dati e
misurare, non aggiungere codice.

## Dove siamo

- Il programma funziona: test superati, versione 1.12.0 pubblicata.
- Ordina bene due fonti prese a caso circa 3 volte su 4 (0,750), misurato su
  53 fonti. Una regola di una riga, "quanto è vecchio l'ultimo articolo?",
  arriva allo stesso livello (0,754).
- Sui soli articoli nuovi, nelle due misure fatte finora, è andato molto
  peggio: 0,563 e 0,537, dove 0,5 equivale a tirare a caso.
- Delle 15 fonti inaffidabili usate per la verifica ne riconosce 5. Una fonte
  ostile che pubblica con regolarità gli sfugge.
- Le etichette date da persone sono zero.

**Oggi quindi serve come campanello d'allarme, non come voto di
affidabilità.**

## Le tappe

### 1. Entro il 12 gennaio 2027 — firmare le regole della verifica

Le regole con cui giudicare la prova di gennaio sono scritte, ma non firmate.
Vanno firmate prima di guardare i dati, altrimenti il risultato non vale.

| Che cosa fare | Chi |
|---|---|
| Leggere il [protocollo](calibration.md#validation-protocol-for-the-january-2027-recalibration) e correggere ciò che non convince | Maintainer |
| Controllare che la dichiarazione sui dati successivi al 30 settembre sia vera, tenendo conto anche delle prove del 9 novembre e del 24 dicembre | Maintainer |
| Firmare: dichiarazioni, commit, nome e data | Maintainer |

**Finita quando:** il blocco di firma è completo.

### 2. Dal 12 gennaio — la prova

Si ricalcolano solo i pesi e si misura se CATS migliora su articoli nuovi.

| Che cosa fare | Chi |
|---|---|
| Prima della misura, ripetere la prova generale sul computer che la farà | Sviluppo |
| Eseguire la misura seguendo il protocollo, senza cambiarlo | Sviluppo |
| Pubblicare il risultato, qualunque sia | Maintainer |

**Obiettivo:** concordanza di almeno 0,78 su almeno 100 fonti, e più fonti
inaffidabili riconosciute. **È probabile che non si raggiunga**: lo scrive il
protocollo stesso, che si aspetta 90–99 fonti valutabili e una concordanza
sotto 0,78. In quel caso i pesi restano quelli di
oggi e si riprova in primavera.

### 3. Gennaio–marzo — raccogliere i dati che mancano

È la tappa più importante. Senza, anche la prova di primavera dirà poco.

| Che cosa fare | Quanto | Chi |
|---|---|---|
| Far giudicare fonti a persone, senza mostrare loro il punteggio di CATS | almeno 20 | Analisti |
| Aggiungere fonti inaffidabili ancora attive ([guida](guida_coda_bassa.md)), dopo la firma | più possibile: oggi sono circa 8 | Maintainer |
| Aggiungere fonti italiane locali e istituzionali | per superare 100 in tutto | Maintainer |
| Decidere se si può iniziare prima della risposta del legale sui termini d'uso di MBFC | — | Maintainer |

**Finita quando:** ci sono almeno 20 giudizi umani e almeno 20 fonti
inaffidabili ancora attive. Sotto le 20 il confronto con la regola semplice può
dare solo "non conclusivo".

### 4. Primavera 2027 — seconda prova e versione 2.0

| Che cosa fare | Chi |
|---|---|
| Scrivere e firmare le nuove regole prima di guardare i dati | Maintainer |
| Provare le modifiche rimaste in attesa: soglie, silenzio, fonti con pochi articoli | Sviluppo |
| Confrontare CATS con i giudizi umani, a parte | Sviluppo |
| Pubblicare la 2.0 **solo se** l'obiettivo è raggiunto | Maintainer |

**Se CATS non batte la regola semplice nemmeno in primavera**, conviene
presentarlo per ciò che fa bene: trovare feed, segnalare domini sospetti e
fonti ferme.

## In parallelo, con il legale

- L'AI Act: CATS è "ad alto rischio"? Dipende anche da come viene usato.
- I testi degli articoli già raccolti possono restare pubblici?
- Termini d'uso di MBFC e della lista Tranco.
- Chi è il responsabile del rischio.

## Piccole cose, quando c'è tempo

- Decidere se pubblicare una nuova versione con le correzioni del 24 dicembre.
- Attivare gli avvisi di sicurezza Dependabot su GitHub.
- Togliere dal repo l'argomento `gdpr-compliant-ai`: la conformità non è stata
  verificata.
- Chiarire nei documenti chi si occupa della connessione cifrata (TLS).
- Demo pubblica e deposito del whitepaper su Zenodo.

## Che cosa non fare adesso

- **Nuovi segnali:** senza più dati non si può capire se servono.
- **Cambiare pesi o soglie fuori da una prova:** i risultati non varrebbero più.
- **Usare il punteggio da solo per giudicare una fonte o una persona.**
