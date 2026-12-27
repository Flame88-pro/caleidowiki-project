# CaleidoWiki

*English: [README.md](README.md)*

CaleidoWiki è uno strumento aperto, in sola lettura, che confronta una voce di Wikipedia tra le sue versioni linguistiche e nel tempo. Mostra che cosa dicono tutte le versioni, che cosa dicono solo una o due, dove le versioni danno valori incompatibili, e quando una frase o una tabella è cambiata nella cronologia della pagina.

È pensato per studiosi ed editor di Wikipedia. Non modifica mai Wikipedia e non produce testo da incollare in una voce. Il nome viene dal caleidoscopio: lo strumento mostra le sfaccettature di una voce una accanto all'altra e non le fonde in una sola.

## Perché

Sulla voce di Wikipedia in italiano "Conservazione (numismatica)" (Wikidata [Q581730](https://www.wikidata.org/wiki/Q581730)), una serie di modifiche senza fonti fatte tra il 27 e il 29 aprile 2024 ha cambiato la tabella che fa corrispondere la scala americana di Sheldon ai gradi europei. Oggi la tabella italiana etichetta tre righe consecutive con un grado americano più alto di quello delle tabelle inglese, spagnola e francese, e un passo che indicava la quota di dettagli conservata a ciascun grado è stato sostituito da una formulazione più vaga.

CaleidoWiki lo trova senza che gli si dica dove guardare. Il confronto delle tabelle elenca le celle in disaccordo con la tabella inglese; lo strato della cronologia raggruppa le dieci modifiche in un unico intervento e mostra le celle di tabella e le frasi che ha cambiato, con il link al diff su Wikipedia.

Lo strumento ha tre scopi, in quest'ordine:

1. **Contraddizioni tra versioni linguistiche**: una data, un numero, un luogo, un nome o un'attribuzione dati con due valori incompatibili.
2. **Fatti rari**: informazioni presenti in una o due lingue soltanto. Un fatto raro può essere sbagliato, oppure può essere la prospettiva di una comunità linguistica; viene messo in evidenza, non uniformato.
3. **Cambiamenti nel tempo**: su una versione linguistica, la ricostruzione di come un'informazione è cambiata, e se è stata tolta, resa più vaga o contraddetta.

## Che cosa fa

L'analisi è divisa in strati di costo crescente. Ogni strato risponde da solo ad alcune domande.

| Strato | Comando | Modello | Risultato |
|---|---|---|---|
| Struttura | `structure` | no | albero delle sezioni di ogni versione; sezioni allineate tra lingue; sezioni senza corrispondenza |
| Tabelle | `tables` | no | tabelle confrontate cella per cella, anche quando righe e colonne sono scambiate |
| Elenchi di opere | `works` | no | titoli e anni negli elenchi di opere, confrontati tra lingue |
| Incipit | `incipit` | sì | fatti degli incipit confrontati tra lingue: condivisi, rari, contraddizioni, differenze di prospettiva, incertezza dichiarata |
| Corpo | `body` | sì | lo stesso, sezione per sezione, per le sezioni allineate con una lingua di riferimento; ogni incipit è confrontato anche con il corpo dell'altra versione |
| Cronologia | `history` | facoltativo | le revisioni di una versione linguistica raggruppate in interventi; per i più grandi, sezioni, note, celle di tabella e frasi tolte, aggiunte o riscritte |
| Report | `report` | no | una pagina HTML statica per voce, costruita dagli strati precedenti |

Ogni differenza è etichettata, mai giudicata: condiviso da N lingue; raro; omissione (una sezione esiste altrove ma non qui); contraddizione verificabile; differenza di prospettiva; incertezza dichiarata; degrado nel tempo. Le categorie e il metodo sono descritti nel [documento di progetto](docs/DESIGN.it.md).

## Principi

- **Sola lettura.** Lo strumento fa una diagnosi; non corregge.
- **Ogni affermazione porta la sua fonte.** Ogni affermazione del report cita la frase originale, nella lingua originale, con il link alla revisione esatta. Una citazione tradotta non vale come citazione.
- **"Riportato in N lingue", mai "vero".** Molte versioni sono traduzioni l'una dell'altra; un errore copiato in sei lingue resta un errore.
- **Una differenza non è un errore.** Nessuna lingua è il riferimento della verità. Quando due versioni non concordano, il report le mostra entrambe; non suggerisce quale sia giusta, e può darsi che non lo sia nessuna delle due.
- **Il giudizio resta al lettore.** Lo strumento è un indice, non un giudice. Mostra interventi, non persone: gli indirizzi IP compaiono solo come intervalli /16, e nessuna frase attribuisce un errore a un utente.
- **Rispetto per Wikimedia.** User-Agent identificativo, poche richieste simultanee, attesa in caso di HTTP 429, cache per revisione e link che rimandano a Wikipedia.

## Usarlo online

Un'istanza pubblica è in funzione su Wikimedia Toolforge: <https://caleidowiki.toolforge.org/>.

Lì basta incollare l'indirizzo di una voce di Wikipedia e attendere: dopo qualche minuto il report si apre nella stessa pagina. Non servono installazioni né account.

Ogni nuova analisi chiama un modello linguistico a pagamento per gli strati dell'incipit e del corpo, quindi l'istanza lavora entro un budget mensile; esaurito il budget, le nuove analisi sono rifiutate fino al mese successivo, mentre le voci già analizzate restano consultabili. Lo strumento non conserva nulla sui visitatori: sono conservate solo le analisi delle voci e i loro report.

La stessa pagina web si può anche eseguire sul proprio computer; vedi [Eseguirlo in proprio](#eseguirlo-in-proprio-per-sviluppatori).

## Quanto funziona

I risultati finora sono limitati e vanno letti con le loro avvertenze. I numeri qui sotto vengono da un insieme di sviluppo di sei voci in nove lingue (it, en, fr, de, es, ru, nl, pl, ja) e da un insieme di alterazioni fatte a mano; dettagli e dati sono in [golden/README.md](golden/README.md) e nel [documento di progetto](docs/DESIGN.it.md).

**Accordo con un modello più forte.** Su 934 fatti degli incipit, annotati da Claude Opus 5.5, la pipeline collega ogni fatto alla stessa controparte nell'83,2% dei casi e dà la stessa relazione nel 76,0%; trova tutte le 8 contraddizioni delle annotazioni di riferimento. Ne dichiara 14: quelle 8 e 6 divergenze reali che il riferimento non aveva segnato. Sono punteggi di sviluppo: i prompt sono stati messi a punto sulle stesse sei voci.

**Revisione umana.** Un revisore ha etichettato 59 righe di un campione volutamente sbilanciato verso contraddizioni e disaccordi. L'accordo con il revisore è risultato basso sia per il modello di riferimento (37%, κ di Cohen 0,19) sia per la pipeline (32%, κ 0,14), soprattutto sul confine tra "lo stesso fatto" e "un fatto complementare". Le annotazioni di riferimento quindi non sono un riferimento affidabile su quel confine, e i punteggi qui sopra misurano l'accordo con un modello, non la correttezza.

**Alterazioni inserite.** 44 alterazioni sono state scritte a mano negli incipit veri in inglese e in italiano delle sei voci: date, numeri, luoghi e nomi cambiati, fatti negati o rovesciati, e spostamenti di prospettiva (un'opinione data come fatto, la colpa spostata, parole cariche). Lo strumento ne segnala 42 su 44 (21 su 23 sulle voci usate per mettere a punto i prompt, 21 su 21 sulle voci tenute da parte), con 2 nuovi falsi allarmi su frasi non alterate. Le alterazioni fatte a mano sono più nette degli errori reali.

**Esempi di ciò che segnala**, tutti mostrati come differenze tra versioni, non come errori:

- Conservazione (numismatica): la tabella italiana spostata descritta sopra; la tabella spagnola è una copia esatta di quella inglese; la tabella olandese ha "SUB (Superbe)" dove le altre hanno "SUP".
- Isaac Asimov: 90.000 lettere e cartoline in inglese e francese, 9.000 in spagnolo e polacco; *The Dark Ages* datato 1968 in inglese e francese, 1970 in spagnolo; l'incipit inglese dice che il robot ASIMO prende il nome da Asimov, il corpo giapponese riporta che Honda nega qualsiasi legame.
- Bioetica: il termine coniato da Fritz Jahr nel 1927 (spagnolo) o da V. R. Potter nel 1969 (russo).
- Lira italiana: anni di coniazione della moneta da 1 lira indicati come 1951–2001 in inglese e 1951–1959 in italiano e francese.

**Un primo controllo dei contrasti pubblicati (22 dicembre 2026).** Tutte le 29 schede di contrasto di tre voci fuori dal set di sviluppo (Battaglia di Caporetto, Zecchino, Rossella Fiamingo) sono state confrontate con le revisioni citate: 15 erano contrasti veri, 4 dubbi, 10 falsi. Il controllo è stato fatto da un modello di IA (Claude Opus 5.6), non da una persona, sulla versione dello strumento precedente al secondo controllo delle contraddizioni. La maggior parte dei falsi abbinava due frasi su eventi o quantità diverse.

**Un secondo controllo, sulla versione 0.1 (23 dicembre 2026).** Cinque voci mai analizzate prima (Battaglia di Agnadello, Castello del Buonconsiglio, Gianmarco Tamberi, Fiorino, Caterina Sforza), in italiano, inglese, francese, tedesco e spagnolo. Per tre di esse i contrasti sono stati annotati leggendo le versioni prima di aprire il report. Le prime due hanno mostrato che le versioni diverse dal pivot non erano confrontate tra loro, e il programma è stato cambiato: sono quindi voci di sviluppo, e solo le altre tre sono una prova.

| | Schede mostrate come contrasti | Vere | Dubbie | False | Contrasti annotati prima | Trovati |
|---|---|---|---|---|---|---|
| Agnadello, Buonconsiglio (sviluppo) | 13 | 9 | 3 | 1 | 21 | 10 |
| Tamberi, Fiorino, Caterina Sforza (prova) | 47 | 25 | 12 | 10 | 7 (solo Tamberi) | 2 |

Altri 89 contrasti sono stati messi a parte come "da verificare": in gran parte sono falsi allarmi, soprattutto righe di risultati sportivi di anni diversi, ma almeno quattro sono veri, ed è il motivo per cui si mostrano. Lettura e giudizio sono di un modello di IA (Claude Opus 5.6), non di una persona. Da allora si leggono anche le sezioni senza corrispondenza nelle altre versioni; i numeri precedono questa modifica. Su Fiorino, le cui versioni non hanno quasi titoli in comune, la parte di testo confrontata è passata da 0-4% a 100% in tre delle quattro versioni, e le schede mostrate come contrasti da una a quattro.

**Un terzo controllo, dopo una modifica rivolta ai contrasti mancati (23 dicembre 2026).** Seguendo i contrasti mancati si è visto che quasi tutti i fatti erano stati estratti; il contrasto si perdeva perché i due fatti non erano mai messi a confronto, o perché il giudice li chiamava "complementari". Ora i fatti di ogni coppia di lingue si leggono anche come elenchi interi (`docs/DESIGN.it.md`, "Corpo"). Sulle tre voci annotate per il secondo controllo, usate per sviluppare la modifica, si trovano ora 25 contrasti su 28 (prima 12). La prova è una voce mai usata, Caterina Corner, con 28 differenze annotate leggendo le cinque versioni prima dell'analisi; 24 erano da trovare, 4 avevano una spiegazione evidente.

| Caterina Corner, cinque lingue | Versione precedente | Ora |
|---|---|---|
| Contrasti attesi trovati, su 24 | 13 | 18 |
| di cui solo tra i dubbi | 1 | 4 |
| Schede mostrate come contrasti | 14 | 16 |
| di cui vere | 12 | 15 |
| Contrasti dubbi, messi a parte | 12 | 32 (14 mostrati per primi) |

È una sola voce, giudicata da un modello di IA (Claude Opus 5.6) che ha anche scritto la modifica. Il prezzo è un elenco di dubbi più lungo e un costo maggiore (circa 0,02-0,03 USD in più per voci di questa lunghezza). Mancati: la causa di una morte, gli uccisori e lo scopo di una congiura, chi stava dietro un progetto di nozze, una data rispetto a un compleanno, una residenza che un'altra versione nega.

**Esempi di falsi allarmi:**

- Flavio Claudio Giuliano: "proclamato dai soldati nel 360" contro "imperatore dal 361" è stato segnalato come contraddizione; sono due eventi diversi.
- Antonio Stradivari: la voce inglese dice che potrebbe aver imparato il mestiere da Francesco Rugeri, quella italiana che da bambino fu apprendista presso Francesco Pescaroli; le due affermazioni riguardano persone e ruoli diversi e sono state abbinate per errore.
- Valori approssimati ("più di sei settimane" contro "sei settimane") e stime iniziali contro stime successive sono ancora segnalati, a volte.

**Non misurato:** il richiamo sugli errori reali (sono state misurate solo le alterazioni inserite); la precisione delle segnalazioni sulle voci contese (esiste un foglio di revisione, non ancora compilato); lo strato del corpo oltre ai tre controlli qui sopra: non ha annotazioni di riferimento fatte da una persona; le lingue diverse dalle nove sopra; la qualità dell'etichetta "resa più vaga" nello strato della cronologia.

## Limiti

- Un fatto indicato come assente nello strato dell'incipit vuol dire "non nell'incipit dell'altra versione", non "l'altra versione non ne parla".
- Molte versioni sono traduzioni l'una dell'altra; il loro accordo non è una conferma indipendente.
- Un errore copiato in tutte le lingue non si vede confrontando le lingue.
- Lo strato del corpo confronta le sezioni allineate, poi i fatti di ogni coppia di lingue su tutta la voce. Si leggono una volta come elenchi interi, cercando solo i contrasti, e una volta fatto per fatto con i più simili. Nell'ultimo controllo è sfuggito ancora circa un quarto dei contrasti annotati con una lettura attenta.
- Il secondo controllo delle contraddizioni è fatto dallo stesso modello. Non toglie mai un contrasto: quelli dubbi stanno a parte, con il motivo. Sono in una pagina separata, dove può esserci qualche contrasto vero. Nel rapporto chi legge sceglie una lingua contro tutte, o tutte contro tutte (più completo, ma con più rumore).
- Le citazioni sono prese dal programma nel wikitesto della revisione citata; alcuni template (conversioni, simboli, pronunce) sono semplificati o tolti, quindi qualche parola può differire dalla pagina.
- Le differenze di prospettiva nel lessico e nella connotazione sono coperte solo in parte, e il passo di estrazione può neutralizzare le parole cariche.
- Il confronto delle tabelle funziona per tabelle di sigle e numeri, non di testo libero, e non gestisce le celle unite.
- Lo strato della cronologia usa una finestra di tempo fissa per raggruppare le modifiche; sulle voci molto modificate può unire modifiche indipendenti.
- Il raggruppamento delle contraddizioni per argomento a volte mette contraddizioni diverse sotto un titolo fuorviante.

## Documentazione

- [docs/DESIGN.it.md](docs/DESIGN.it.md) — scopo, principi, categorie di differenza, architettura, metodo, lavori collegati, valutazione, modelli e costi, il report, infrastruttura e tabella di marcia, limiti e domande aperte ([English](docs/DESIGN.md)).
- [docs/REFERENCES.md](docs/REFERENCES.md) — strumenti e articoli collegati (in inglese).
- [docs/TOOLFORGE.md](docs/TOOLFORGE.md) — installazione e gestione dell'istanza pubblica su Wikimedia Toolforge (in inglese).
- [golden/README.md](golden/README.md) — dati di valutazione e come riprodurre i punteggi (in inglese).

## Eseguirlo in proprio (per sviluppatori)

Le sezioni che seguono riguardano l'esecuzione del codice sul proprio computer o server: da riga di comando, come pagina web locale o come istanza ospitata.

### Requisiti e installazione

Serve Python 3.10 o successivo.

```bash
git clone https://github.com/Flame88-pro/caleidowiki-project
cd caleidowiki-project
pip install -e .[embed,dev]
```

L'extra `embed` installa sentence-transformers per il modello multilingue LaBSE, che gira in locale sulla CPU. Gli strati con modello ne hanno bisogno; gli strati di struttura e di cronologia lo usano se c'è.

Questi comandi non richiedono né un modello né una chiave API:

```bash
caleidowiki structure Q581730 --out data
caleidowiki tables Q581730 --out data
caleidowiki history Q581730 --lang it --since 2024-04-01 --until 2024-05-31 --out data
caleidowiki report --out site
```

Aprire `site/index.html` in un browser.

Una voce si indica con l'id Wikidata (`Q581730`), con un URL di Wikipedia (`https://it.wikipedia.org/wiki/Bioetica`) o con `lingua:Titolo` (`it:Battaglia_di_Flondar`).

Per eseguire tutti gli strati in una volta e costruire il report:

```bash
export OPENROUTER_API_KEY=...        # facoltativa; senza, girano solo gli strati senza modello
caleidowiki run it:Lira_italiana --langs it,en,fr,de,es --max-usd 0.40
```

### La pagina web locale

```bash
caleidowiki serve --open
```

Avvia una pagina web raggiungibile solo da questo computer (`http://127.0.0.1:8765/`). Si incolla l'indirizzo di una voce di Wikipedia, si scelgono le lingue e un tetto di spesa e si preme il pulsante; dopo qualche minuto il report si apre dalla stessa pagina. La pagina esegue la stessa catena di `caleidowiki run`, un'analisi alla volta, in un processo separato che si può fermare. Mostra quanto si è speso oggi e nel mese.

| Opzione | Default | Significato |
|---|---|---|
| `--max-usd` | 0.50 | tetto di spesa per ogni analisi, in dollari USA |
| `--daily-usd` | 3.00 | tetto di spesa al giorno; raggiunto il tetto, le nuove analisi sono rifiutate fino al giorno dopo |
| `--monthly-usd` | nessuno | tetto di spesa al mese; raggiunto il tetto, le nuove analisi sono rifiutate fino al mese successivo |
| `--host`, `--port` | 127.0.0.1, 8765 | indirizzo di ascolto |
| `--data`, `--site` | `data`, `site` | cartelle per i risultati degli strati e per le pagine HTML |

La cronologia è analizzata nella lingua dell'indirizzo incollato e in inglese, sugli ultimi due anni. Le richieste da altre origini sono rifiutate e sono serviti solo i file dentro la cartella del sito. Senza chiave API la pagina esegue gli strati che non richiedono un modello.

La stessa pagina è disponibile come applicazione WSGI, `caleidowiki.wsgi:app`, per un'istanza ospitata; si configura con le variabili d'ambiente elencate più sotto. L'installazione su Toolforge è descritta in [docs/TOOLFORGE.md](docs/TOOLFORGE.md).

### Comandi

Ogni comando accetta `--help`. L'opzione globale `--cache PERCORSO` (prima del nome del comando) indica il file di cache SQLite; il default è `cache/caleidowiki.sqlite`. I comandi che accettano `--langs` hanno come default `it,en,fr,de,es,ru,nl,pl,ja`; `--pivot` (default `en`) è la lingua di riferimento per la stampa e per il confronto del corpo, ed è sostituita dalla prima lingua disponibile quando la voce non esiste in quella lingua. Con `--out CARTELLA` i risultati sono scritti in `CARTELLA/<id Wikidata>/` come JSON e testo semplice.

| Comando | Che cosa fa | Opzioni principali |
|---|---|---|
| `fetch RIF` | Scarica il wikitext corrente della voce in ogni lingua (via Wikidata e Action API) e lo mette in cache per revisione. | `--langs`, `--out` (un file `.wiki` per lingua e `manifest.json`) |
| `structure RIF` | Albero delle sezioni per lingua con dimensioni, link (risolti in id Wikidata), tabelle, liste, note e immagini; allinea le sezioni di contenuto di ogni coppia di lingue ed elenca le sezioni senza corrispondenza. | `--pivot`, `--depth` (livelli stampati, default 2), `--threshold` (default 0.4), `--alignment-db`, `--no-embed`, `--no-content` |
| `tables RIF` | Confronta le tabelle cella per cella, senza modello. Ogni cella diventa un insieme di sigle e numeri (intervalli espansi); le colonne si abbinano per le sigle che contengono, non per le intestazioni; le righe per le celle concordi. Celle discordi e varianti di scrittura sono elencate a parte. Funziona per tabelle di sigle e numeri, non di testo libero. | `--langs`, `--pivot` |
| `works RIF` | Confronta gli elenchi di opere per titolo e anno, senza modello. I titoli si abbinano quando coincidono; due lingue senza alcun anno in comune per lo stesso titolo sono una contraddizione. Gli anni di premi e adattamenti sono tenuti separati da quelli di pubblicazione. | `--langs`, `--pivot` |
| `incipit RIF` | Strato dell'incipit. Un modello estrae fatti atomici in inglese dall'incipit di ogni lingua indicando i numeri di frase; il codice ricostruisce la citazione dalle frasi indicate. Le coppie candidate si trovano con LaBSE, poi il modello giudica ogni coppia (uguale, più specifico, complementare, contraddizione, prospettiva, nessuna relazione) e ricontrolla le contraddizioni sulle frasi originali (`--no-verify` lo salta). | `--model`, `--provider`, `--judge-model`, `--judge-mode` (`pairwise` default, oppure `best`), `--k` (3), `--min-sim` (0.35), `--workers` (6), `--max-usd` (0.30) |
| `body RIF` | Strato del corpo: la stessa estrazione e lo stesso giudizio, limitati alle coppie di sezioni allineate tra il pivot e ogni altra lingua, più le sezioni che mancano nel pivot, confrontate tra due altre lingue; poi i fatti di ogni coppia di lingue su tutta la voce. Prima le sezioni più lunghe: raggiunto il tetto, ciò che è stato confrontato resta. Le tabelle sono lette come righe di testo "intestazione: cella". Ogni incipit è confrontato anche con tutto il corpo dell'altra versione. | `--model`, `--provider`, `--judge-mode`, `--threshold`, `--workers`, `--max-usd` (0.50) |
| `history RIF` | Elenca le revisioni di una versione linguistica e raggruppa in interventi le modifiche più vicine di una finestra di tempo: date, numero di modifiche, autori (IP per intervallo), variazione netta e movimento complessivo in byte, annullamenti. Per gli interventi più grandi confronta la revisione prima e quella dopo: sezioni, note, celle di tabella, frasi tolte, aggiunte, spostate e riscritte, con il link al diff. Con `--judge` un modello etichetta solo le coppie di frasi riscritte (resa più vaga, contraddice, riformulata). | `--lang` (default `it`), `--since`, `--until` (AAAA-MM-GG), `--window-hours` (36), `--top` (5), `--min-bytes` (200), `--judge`, `--max-usd` (0.20) |
| `report [RIF ...]` | Costruisce una pagina HTML statica per ogni voce presente nella cartella dei dati, più un indice. Ogni pagina è un unico file senza risorse esterne né script; i file JSON sono copiati in `site/data/`. Ogni pagina si chiude con una sezione che elenca che cosa lo strumento non ha verificato. | `--data` (default `data`), `--out` (default `site`) |
| `run RIF` | Tutta la catena su una voce: struttura, tabelle, opere, incipit e corpo (se c'è una chiave), cronologia, report. Un passo che fallisce è segnalato e non ferma gli altri. Il risultato sostituisce un'analisi già presente in `--out` solo se copre almeno altrettanto (`--replace` lo forza). | `--langs`, `--pivot`, `--max-usd` (0.50, tetto dell'intera analisi: incipit, corpo e cronologia), `--record-spend`, `--no-model`, `--history-langs` (default `it,en`), `--since` (default: due anni fa), `--workers`, `--out` (`data`), `--site` (`site`) |
| `serve` | La pagina web locale descritta sopra. | vedi sopra |
| `golden AZIONE` | Strumenti di valutazione: `annotate`, `score`, `sample`, `human`, `inject`, `flags`. Vedi [golden/README.md](golden/README.md). | |

L'allineamento delle sezioni migliora con il [dataset Section Alignment](https://analytics.wikimedia.org/published/datasets/one-off/section_alignment/) di Wikimedia (un file SQLite per wiki di partenza, alcuni GB). `tools/reduce_alignment.py` lo riduce alle lingue in uso; il risultato si legge da `data/section_alignment/alignment.sqlite` o da `--alignment-db`. Senza dataset, l'allineamento si basa su link in comune, titoli, posizione e similarità LaBSE di titoli e contenuto delle sezioni.

### Variabili d'ambiente

| Variabile | Uso |
|---|---|
| `OPENROUTER_API_KEY` | chiave per gli strati con modello via OpenRouter (provider di default) |
| `ANTHROPIC_API_KEY` | chiave per l'API Anthropic, con `--provider anthropic` e `pip install -e .[llm]` |
| `CALEIDOWIKI_MODEL`, `CALEIDOWIKI_PROVIDER` | modello e provider di default per gli strati con modello |
| `CALEIDOWIKI_GOLDEN_MODEL` | modello usato da `golden annotate` |
| `CALEIDOWIKI_CACHE` | percorso del file di cache |
| `CALEIDOWIKI_ALIGNMENT_DB` | percorso del dataset Section Alignment ridotto |
| `CALEIDOWIKI_CONTACT` | contatto nello User-Agent (default: l'indirizzo del repository) |
| `CALEIDOWIKI_LANG` | lingua del report e della pagina web: inglese di default, `it` per l'italiano (come `--lang it` su `report`, `run` e `serve`) |
| `CALEIDOWIKI_MONTHLY_USD` | applicazione web ospitata: tetto di spesa al mese, in dollari USA; se non è impostata, nessun tetto mensile |
| `CALEIDOWIKI_DAILY_USD` | applicazione web ospitata: tetto di spesa al giorno, in dollari USA |
| `CALEIDOWIKI_MAX_USD` | applicazione web ospitata: tetto di spesa per ogni analisi, in dollari USA |
| `CALEIDOWIKI_ALLOWED_HOSTS` | applicazione web ospitata: nomi host a cui l'applicazione risponde (intestazione `Host` della richiesta) |
| `CALEIDOWIKI_DATA` | applicazione web ospitata: cartella per i risultati degli strati |
| `CALEIDOWIKI_SITE` | applicazione web ospitata: cartella per le pagine HTML |
| `CALEIDOWIKI_MAX_QUEUE` | applicazione web ospitata: numero massimo di analisi in coda o in corso (predefinito 5) |
| `CALEIDOWIKI_MIN_INTERVAL` | applicazione web ospitata: secondi tra due richieste accettate, per tutti i visitatori insieme (predefinito 30) |
| `CALEIDOWIKI_ALLOW_STOP` | applicazione web ospitata: mostra il pulsante di arresto (spento per impostazione predefinita) |
| `CALEIDOWIKI_REQUIRE_ORIGIN` | applicazione web ospitata: rifiuta gli invii del modulo che non provengono dalla pagina stessa (acceso per impostazione predefinita) |
| `CALEIDOWIKI_TERMS_URL` | applicazione web ospitata: indirizzo delle condizioni d'uso del servizio di hosting, collegato dalla pagina iniziale |
| `HF_HOME` | cartella in cui viene scaricato il modello di embedding (cache di Hugging Face) |

Le variabili indicate come "applicazione web ospitata" sono lette da `caleidowiki.wsgi:app`. Le chiavi API si leggono solo dall'ambiente e non sono mai scritte in un file.

### Quanto costa

Gli strati di struttura, tabelle, opere, cronologia (senza `--judge`) e report non chiamano alcun modello e non costano nulla oltre alle richieste alle API di Wikimedia.

Gli strati dell'incipit e del corpo chiamano un modello linguistico tramite [OpenRouter](https://openrouter.ai/), con la propria chiave API; il default è Claude Haiku 5.5, e `--model` accetta altri id di modello di OpenRouter. Ogni risposta del modello è in cache per modello e prompt, e ogni pagina per revisione, quindi rianalizzare una voce che non è cambiata non costa nulla. La spesa è stampata alla fine di ogni corsa.

Costi osservati per un `run` completo, incipit e corpo compresi: circa 0,04 USD per una voce breve in sette lingue; da 0,09 a 0,33 USD ciascuna per quattro voci di lunghezza diversa (un'atleta, un liutaio, una battaglia, una guerra) in sette-nove lingue; tra 1 e 2 USD per una biografia lunga (Isaac Asimov) in nove lingue, quasi tutti per lo strato del corpo. Ogni comando si ferma prima della chiamata al modello che supererebbe il suo tetto `--max-usd`; con le richieste in parallelo il tetto può essere superato al massimo di una chiamata per thread. In `run`, `--max-usd` copre gli strati dell'incipit e del corpo; quando c'è una chiave, il giudizio della cronologia aggiunge fino a 0,10 USD per ogni lingua di cronologia.

### Test

```bash
pip install -e .[dev]
python -m pytest tests
```

I test coprono le parti che non richiedono né rete né modello: testo e divisione in frasi, tabelle, elenchi di opere, allineamento delle sezioni, validazione delle risposte del modello, raggruppamenti, cronologia, i fogli di revisione e la pagina web. Usano wikitext scritto per i test, non testi di Wikipedia. Girano su Python 3.10 e 3.12 a ogni push.

## Licenza

GNU Affero General Public License v3.0 o successiva (vedi [LICENSE](LICENSE)). Il testo citato nei report proviene da Wikipedia con licenza CC BY-SA 4.0 e rimanda alla sua revisione.

Il progetto è sviluppato con l'aiuto di assistenti di programmazione basati su IA.
