*English: [DESIGN.md](DESIGN.md)*

# CaleidoWiki — progetto

Questo documento descrive che cosa fa CaleidoWiki, come lo fa, quanto funziona bene e che cosa non fa. Per l'installazione e l'uso quotidiano si veda il [README](../README.md). Le fonti citate sono elencate in [REFERENCES.md](REFERENCES.md).

## Scopo

CaleidoWiki è uno strumento in sola lettura che confronta una voce di Wikipedia tra le sue versioni linguistiche e nel tempo. Ha tre scopi, in quest'ordine:

1. **Contraddizioni tra versioni linguistiche.** Dove due versioni danno valori incompatibili per la stessa cosa (una data, un numero, un luogo, un nome, il fatto che qualcosa sia accaduto o no), la differenza può indicare un'informazione falsa in una delle due, o in entrambe.
2. **Fatti rari o unici.** Fatti presenti in una o due lingue soltanto. Un fatto del genere può essere sbagliato, oppure può essere la conoscenza e la prospettiva di una comunità linguistica. Lo strumento mette in evidenza questi fatti; non uniforma le versioni l'una sull'altra.
3. **Cambiamento nel tempo.** Su una versione linguistica, la ricostruzione di come un'informazione è cambiata, ed eventualmente si è deteriorata, attraverso le revisioni: quando è entrata, quando è stata tolta o resa più vaga, e in quale gruppo di modifiche.

**Il caso da cui nasce.** Nella voce di Wikipedia in italiano "Conservazione (numismatica)" (Wikidata [Q581730](https://www.wikidata.org/wiki/Q581730)), una serie di modifiche senza fonte del 27–29 aprile 2024 ha alterato la tabella che fa corrispondere la scala americana di Sheldon ai gradi europei, e ha sostituito con formulazioni più vaghe le descrizioni in percentuale di diversi gradi. Il cambiamento è passato inosservato. CaleidoWiki trova entrambi i lati del caso senza che gli si dica che cosa cercare: le celle della tabella italiana in disaccordo con le tabelle inglese, spagnola e francese (scopo 1), e l'unico intervento nella cronologia italiana che le ha introdotte (scopo 3).

**Pubblico.** Studiosi ed editor di Wikipedia: lettori in grado di seguire una fonte, leggere un diff e valutare un'affermazione. Lo strumento non semplifica i risultati per un pubblico generico e tiene i dati grezzi a un clic di distanza.

Un errore presente in una sola lingua non è invisibile allo strumento: compare tra i fatti rari (scopo 2). Ciò di cui il lettore ha bisogno in quel caso sono indizi per valutarlo: se la frase ha una fonte, quando è entrata nella voce, con quale intervento, e che cosa ha sostituito. Collegare i fatti rari alla loro cronologia è lavoro previsto (si veda *Infrastruttura e tappe*).

## Principi

1. **Sola lettura.** Lo strumento non modifica mai Wikipedia e non produce mai testo da incollare in una voce. Fa una diagnosi; non corregge.
2. **Ogni affermazione porta la sua frase di origine.** Ogni dato in uscita è accompagnato dalla frase originale, nella lingua originale, e dal link alla revisione esatta. Una citazione tradotta non vale come citazione.
3. **"Riportato in N lingue", mai "vero".** Molte versioni linguistiche sono traduzioni l'una dell'altra. Un errore copiato in sei lingue resta un errore, non sei conferme.
4. **Una differenza non è un errore.** La lingua di riferimento la sceglie il lettore; l'inglese non è la verità per definizione. Quando due versioni divergono, può darsi che nessuna delle due sia esatta. Lo strumento mostra la divergenza e non dice mai quale parte abbia ragione.
5. **Il giudizio resta al lettore.** Lo strumento è un indice, non un giudice. Il suo linguaggio è descrittivo ("en dice / it dice"), mai valutativo ("sbagliato", "vero").
6. **Mostra interventi, non colpevoli.** Nella cronologia gli indirizzi IP compaiono solo per intervallo (/16 per IPv4); i nomi degli account registrati compaiono solo nella tabella degli interventi, dove servono per verificare, mai in una frase che attribuisce un errore.
7. **Rispetto per l'infrastruttura Wikimedia.** User-Agent identificativo, poche richieste simultanee, rispetto delle risposte HTTP 429, cache per revisione, e link che riportano il lettore su Wikipedia invece di sostituirla.

## Categorie di differenza

Lo strumento non riduce un confronto a "uguale" o "diverso". Etichetta sette tipi di differenza, ed etichetta senza giudicare.

| # | Categoria | Esempio | Chi la trova |
|---|---|---|---|
| 1 | Condiviso da N lingue | Isaac Asimov nato il 2 gennaio 1920 (9 lingue su 9) | confronto di incipit e corpo |
| 2 | Raro: una o due lingue | una sezione sulla restaurazione del paganesimo di Stato presente nella voce inglese su Giuliano e assente in italiano | struttura, incipit, corpo |
| 3 | Omissione: un tema ha una sezione altrove ma non qui | la voce italiana su Asimov non ha una sezione sui suoi libri di divulgazione storica, che altre versioni trattano | struttura (senza modello) |
| 4 | Contrasto verificabile: due valori incompatibili in un campo controllabile | 90.000 lettere (en, fr) contro 9.000 (es, pl) nella voce su Asimov | incipit, corpo, tabelle, opere |
| 5 | Divergenza di prospettiva: stesso evento, voce, colpa o giudizio diversi | "gli studiosi concordano che fu causato dall'uomo" contro "gli studiosi hanno discusso se…" | incipit, corpo |
| 6 | Incertezza dichiarata | "c. 1920", "331 o 332", un intervallo | estrazione dell'incipit |
| 7 | Degrado nel tempo: tolto o reso più vago in una revisione | "circa il 90% dei dettagli originali è apprezzabile" sostituito da "conservazione leggermente superiore alla precedente" | cronologia |

Solo le categorie 4 e 7 sono casi in cui lo strumento solleva una domanda sul contenuto, e anche allora lo fa mostrando le frasi affiancate.

**Contrasto e prospettiva.** Un contrasto (categoria 4) richiede lo stesso aspetto (lo stesso evento o la stessa proprietà) e valori incompatibili in un campo che si può controllare: data, numero, luogo, nome, attribuzione, partecipazione, ruolo, o accadimento (una versione dice che qualcosa è avvenuto, l'altra che non è avvenuto). Una divergenza di prospettiva (categoria 5) è lo stesso aspetto senza un valore controllabile in conflitto, ma presentato in luce chiaramente diversa: come fatto oppure come affermazione di qualcuno; con intenzione, causa, colpa o legittimità diverse; con parole cariche oppure neutre. Due affermazioni di cui una è più specifica dell'altra ("Toronto" e "un quartiere di Toronto"), o di cui ciascuna aggiunge un'informazione compatibile, non sono né l'uno né l'altro.

## Architettura

Lo strumento è organizzato in strati di costo crescente. Ogni strato risponde da solo ad alcune domande, e gli strati più economici funzionano senza alcun modello linguistico.

| Strato | Comando | Modello | Risultato |
|---|---|---|---|
| Download | `fetch` | no | wikitext grezzo di una voce in N lingue, trovate tramite i sitelink di Wikidata |
| 0. Struttura | `structure` | no | albero delle sezioni per lingua, sezioni allineate tra lingue, sezioni senza corrispondenza |
| Tabelle | `tables` | no | tabelle confrontate cella per cella tra lingue |
| Opere | `works` | no | elenchi di opere confrontati per titolo e anno |
| 1. Incipit | `incipit` | modello piccolo | fatti degli incipit confrontati tra lingue |
| 2. Corpo | `body` | modello piccolo | fatti confrontati dentro le sezioni allineate; incipit di ogni lingua confrontato con il corpo del pivot, e viceversa |
| 3. Cronologia | `history` | facoltativo | cronologia delle revisioni raggruppata in interventi, con che cosa è cambiato in ciascuno |
| 4. Report | `report` | no | una pagina HTML statica per voce |

Comandi di supporto:

- `run` esegue l'intera catena su una voce con un unico tetto di spesa: struttura, tabelle, opere, incipit, corpo, cronologia (per default italiano e inglese, ultimi due anni) e report. Senza chiave API, o con `--no-model`, esegue solo gli strati che non richiedono un modello. Un passo che fallisce viene dichiarato e non ferma gli altri.
- `serve` avvia una pagina web locale (si veda *Infrastruttura e tappe*).
- `golden` raccoglie gli strumenti di valutazione: annotazione di riferimento, punteggi, fogli per la revisione umana, il test delle falsificazioni inserite e i fogli di precisione (si veda *Valutazione*).

Una voce si può indicare con l'id Wikidata (`Q581730`), con un URL di Wikipedia o con `lingua:Titolo`. Le lingue predefinite sono it, en, fr, de, es, ru, nl, pl, ja; si può chiedere qualunque lingua che abbia una Wikipedia. Il pivot predefinito (la lingua con cui ogni altra è confrontata nello strato del corpo, e quella i cui fatti danno il nome ai gruppi) è l'inglese.

**Che cosa fa ogni strato.**

- *Struttura.* Dal wikitext grezzo: l'albero delle sezioni (incipit più intestazioni di livello 2–6) con il numero di caratteri, i link interni risolti in id Wikidata, tabelle, voci di elenco, note, immagini, link esterni e template. Le sezioni di servizio (note, bibliografia, voci correlate) sono riconosciute per lingua e non contano come omissioni. Le sezioni vengono poi allineate per tutte le coppie di lingue (si veda *Note di metodo*).
- *Incipit.* L'incipit di ogni lingua viene ripulito e diviso in frasi numerate; si estraggono i fatti, si recuperano i candidati, si giudicano le coppie e si raggruppano i fatti in gruppi tra lingue: un gruppo presente in tre o più lingue è "condiviso", in una o due "raro". Le contraddizioni sono raggruppate per argomento, così che il report mostri, per ogni argomento, il valore dato da ciascuna lingua con la sua frase.
- *Corpo.* La stessa catena, ma solo dentro le coppie di sezioni allineate con il pivot. Una sezione senza corrispondenza nel pivot è poi confrontata con la più simile di un'altra lingua, così ciò che il pivot non copre non va perso; le sezioni senza corrispondenza in nessuna lingua sono lette per ultime, se resta budget, e partecipano solo al confronto sull'intera voce. Questo confronto ha due parti. Prima i fatti di due versioni, senza le righe delle tabelle, si leggono come elenchi interi (60 fatti di una versione contro tutti quelli dell'altra), con una sola domanda: che cosa noterebbe come disaccordo chi leggesse entrambe? Poi ogni fatto è giudicato contro i più simili, come altrove. La prima parte esiste perché, seguendo i contrasti persi dalla seconda, sono emerse due cause: coppie mai proposte, perché le frasi hanno poche parole in comune ("ha partecipato a due Olimpiadi" e "undicesimo a Parigi"), e coppie proposte ma etichettate "complementari" quando il giudice poteva scegliere tra sei relazioni. Dopo il secondo controllo i contrasti dubbi sono ordinati confrontandoli tra loro. Nessuno viene tolto. Due versioni possono corrispondere alla stessa sezione del pivot e divergere su qualcosa che il pivot non dice, o dirlo sotto titoli che non corrispondono; perciò alla fine i fatti di ogni coppia di lingue sono confrontati su tutta la voce, tranne le coppie già giudicate. L'estrazione non si ripete: si paga solo il giudizio. Le più lunghe vengono prima, e ciò che è stato confrontato quando si raggiunge il tetto resta. Le tabelle dentro una sezione diventano righe di testo ("intestazione: cella; …") in modo che il loro contenuto si possa estrarre come fatti. Inoltre l'incipit di ogni lingua è confrontato con l'intero corpo del pivot e l'incipit del pivot con il corpo di ogni lingua, perché spesso un incipit riassume ciò che un'altra versione dice solo nel corpo.
- *Tabelle.* Le tabelle sono confrontate come tabelle, senza modello (si veda *Note di metodo*).
- *Opere.* Le voci di elenco con un titolo in corsivo e un anno sono raccolte in tutta la voce e abbinate tra lingue per titolo normalizzato. Gli anni di premi e adattamenti sono tenuti separati dagli anni di pubblicazione in base al titolo della sezione.
- *Cronologia.* Le revisioni si leggono dall'Action API di MediaWiki e si raggruppano in interventi. Gli interventi più pesanti sono esaminati in dettaglio confrontando la revisione precedente con l'ultima revisione dell'intervento (si veda *Note di metodo*).
- *Report.* Pagine statiche costruite dai file JSON degli altri strati (si veda *Il report*).

**Cache.** Il wikitext è in cache per revisione; una revisione passata è immutabile e si scarica una volta sola. Ogni risposta del modello è in cache per modello e prompt, quindi i rilanci sono gratuiti e riproducibili. Anche i vettori degli embedding sono in cache.

## Note di metodo

**Wikitext grezzo.** Tutti gli strati lavorano sul wikitext grezzo ottenuto dall'Action API, mai su estratti in testo semplice o su pagine rese. Gli estratti in testo semplice perdono le tabelle, e nel caso da cui nasce lo strumento il contenuto alterato è una tabella. Nulla viene troncato in silenzio, e ogni lingua che fallisce è dichiarata nel risultato.

**Testo dell'incipit.** Prima dell'estrazione si tolgono note, file e categorie; il template italiano `{{Bio}}` è reso come frase (altrimenti l'incipit italiano perde nome, date e luoghi); i template in linea conservano il loro valore posizionale (date, numeri, `{{lang}}`); infobox e avvisi sono tolti. La divisione in frasi conosce le abbreviazioni che non chiudono una frase in diverse lingue (iniziali, "a.C.", "J.-C.", ordinali tedeschi).

**Fatti in inglese, citazioni in originale.** Un modello estrae fatti atomici da una lingua per volta. Ogni fatto è scritto in inglese, che fa da lingua di lavoro (pivot) così che il confronto successivo sia monolingue, e porta un tipo (data, numero, luogo, nome, attribuzione, opera, ruolo, evento, proprietà) e un segnale per l'incertezza dichiarata dal testo. Il modello restituisce solo i numeri delle frasi da cui viene un fatto; il programma ricostruisce poi la citazione da quelle frasi. La citazione quindi non è mai scritta dal modello e si può controllare sulla revisione collegata. Questo tiene anche corta l'uscita del modello. Le istruzioni di estrazione chiedono di nominare il soggetto della voce in ogni fatto, di copiare numeri e nomi come scritti, e di conservare le ambiguità del testo invece di risolverle. Il testo della voce è dichiarato un dato, non un'istruzione.

**Prima il recupero, poi il giudizio di coppia.** Al modello non si chiede mai di allineare in un colpo tutti i fatti di due voci; quel metodo non scala e produce raggruppamenti falsi. Invece:

1. Ogni fatto in inglese è trasformato in vettore con LaBSE, un modello multilingue di embedding di frasi eseguito in locale su CPU.
2. Per ogni fatto, i tre fatti più simili dell'altra lingua (coseno almeno 0,35) diventano candidati. La similarità è corretta per l'*hubness*: i fatti che citano il soggetto della voce o entità molto comuni tendono a essere vicini a tutto, quindi prima dell'ordinamento si sottrae metà della similarità media di ogni candidato verso tutti i fatti.
3. Un modello piccolo giudica ogni coppia (fatto, candidato) separatamente, a lotti. Vede solo una manciata di fatti alla volta.

**Relazioni.** Il giudice assegna una di sette relazioni, basate sullo schema di CLAW-4L (si veda *Lavori collegati*) ed estese:

| Relazione | Significato |
|---|---|
| `same` | stessa informazione, stessa specificità |
| `a_more_specific`, `b_more_specific` | stesso aspetto, una è strettamente più precisa; compatibili |
| `complementary` | stesso aspetto, informazioni diverse e compatibili |
| `contradiction` | stesso aspetto, contenuto incompatibile; richiede un campo e i due valori |
| `perspective` | stesso aspetto, nessun valore controllabile in conflitto, voce, intenzione, colpa o giudizio diversi; richiede le parole che portano la differenza |
| `none` | nessun candidato riguarda lo stesso aspetto |

Regole applicate dal codice dopo la risposta del modello: una contraddizione senza campo e due valori è declassata a `complementary`; una contraddizione il cui campo non è uno tra data, numero, luogo, nome, attribuzione, partecipazione, ruolo o accadimento diventa `perspective`; una contraddizione su un numero o una data i cui due valori contengono gli stessi numeri ("more than 500" / "almost 500") è declassata a `complementary`. Il giudice ha l'istruzione di non appiattire le differenze: prima di rispondere `same` deve cercare un dettaglio che un'affermazione ha e l'altra no. Valori approssimati o alternativi che possono essere veri entrambi non sono contraddizioni.

**Allineamento delle sezioni.** Le sezioni sono allineate per ogni coppia di lingue combinando più segnali: (1) il dataset Wikimedia Section Alignment, quando è disponibile in locale (una copia ridotta che copre le sorgenti italiana e inglese); (2) la sovrapposizione di Jaccard dei link delle sezioni espressi come id Wikidata; (3) titoli identici dopo la normalizzazione, o un termine condiviso di almeno cinque caratteri; (4) la similarità LaBSE dei titoli di sezione, con il nome del soggetto della voce tolto dai titoli prima del calcolo; (5) la similarità LaBSE centrata delle prime frasi di ogni sezione, che allinea sezioni con titoli del tutto diversi. Una sezione di livello 2 "contenitore", con poco testo proprio, è sostituita dalle sue sottosezioni di livello 3. L'allineamento non è uno a uno: ogni sezione tiene il miglior corrispondente sopra soglia in ciascuna direzione, perché una sezione inglese può coprire ciò che l'italiano divide in tre.

**Tabelle come tabelle.** Trasformare le righe di una tabella in fatti non funziona bene: una riga è un fatto con due chiavi, e un modello che giudica un candidato alla volta può vedere una riga compatibile là dove il confronto significativo riguarda un'intera colonna. Il comando `tables` confronta le tabelle in modo meccanico. Ogni cella diventa un insieme di codici (una sigla come "SPL", codici con numero come "XF-40", intervalli espansi come "VF-20 to VF-35"); le colonne di due tabelle si abbinano per la sovrapposizione dei codici che contengono, ignorando le intestazioni (che cambiano con la lingua o sono bandiere); le righe si abbinano per numero di celle concordi; si prova anche la tabella trasposta. Le celle discordi si dividono in "diverse" e "varianti di scrittura". Funziona per tabelle di codici e numeri, non per tabelle di testo libero.

**Opere per titolo e anno.** Gli elenchi di opere si abbinano per titolo normalizzato; si segnala un contrasto quando due lingue non hanno alcun anno in comune per lo stesso titolo. La riga viene mostrata, così il lettore può riconoscere l'anno di una traduzione o di una nuova edizione.

**Cronologia raggruppata in interventi.** Revisioni consecutive a meno di 36 ore l'una dall'altra (valore modificabile) formano un intervento. Per ogni intervento lo strumento riporta date, numero di modifiche, autori, variazione netta di dimensione e *movimento* (la somma delle variazioni assolute di ogni modifica: un intervento che toglie e rimette ha netto piccolo ma movimento grande), e le etichette di annullamento. Gli indirizzi IP sono mostrati come intervalli /16 (IPv4) o con i primi tre gruppi (IPv6); gli account temporanei sono mostrati come tali. Per gli interventi più pesanti lo strumento confronta la revisione precedente con l'ultima: sezioni tolte, aggiunte e cambiate; note e immagini; tabelle cella per cella; frasi tolte, aggiunte, spostate (testo identico altrove, non conteggiato) e riscritte (una frase tolta e una aggiunta con coseno LaBSE almeno 0,72), più un link al diff ufficiale. Facoltativamente il giudice etichetta le coppie riscritte: vecchia più specifica della nuova è "reso vago", contraddizione è "contraddice", uguale è "riformulato".

**Tetto di spesa.** Ogni comando che chiama un modello ha un tetto in dollari USA (`--max-usd`). Il client si ferma prima di una chiamata che lo supererebbe; le risposte già ottenute restano in cache. Vicino al tetto le richieste in parallelo si aspettano, quindi può essere superato di circa una chiamata. Ogni chiamata pagata è contata, anche quelle di un passo che fallisce. Il costo è l'importo effettivamente addebitato, letto dalla risposta del fornitore.

**Una scheda per ogni domanda.** Il confronto lavora per coppie di lingue: con nove versioni le coppie sono 36, e lo stesso disaccordo torna molte volte con parole diverse. Un ultimo passo legge l'elenco dei contrasti (solo titolo e valori, 50 alla volta) e riunisce quelli che si risolvono con una sola ricerca, scrivendo la domanda a cui rispondono. Nella voce con più contrasti, 45 schede sicure e 127 dubbie sono diventate 36 e 37 domande. Una domanda è dubbia solo se lo sono tutti i suoi contrasti. Le domande dubbie vanno in una pagina a parte, `<QID>-doubts.html`. Un contrasto che il modello non colloca conserva la sua scheda, e il raggruppamento (`questions.json`) porta un'impronta dei contrasti, così viene ignorato se cambiano. `caleidowiki group` esegue solo questo passo.

**Il problema in una frase.** Per ogni domanda sicura il modello legge poi le frasi originali di tutte le versioni e riassume chi dice che cosa, in italiano e in inglese. Se trova che nessuna versione è incompatibile con un'altra, la domanda passa tra quelle dubbie. Le domande che hanno una sola causa (la madre e il padre di una persona, smentiti per lo stesso motivo) diventano una.

**Una lingua contro tutte, o tutte contro tutte.** L'analisi confronta sempre tutte le coppie di lingue, una volta sola. Chi legge sceglie nella pagina da dove guardare. Con una lingua si vedono solo le contraddizioni a cui quella lingua partecipa, con le frasi, e le altre restano sotto una casella da spuntare; con "tutte contro tutte" l'elenco è completo, con le frasi chiuse. Un confronto fatto da una lingua sola costerebbe meno, ma non vedrebbe ciò che quella lingua tace: su undici voci, l'inglese da solo partecipa a circa 6 contrasti su 10. La scelta non cambia i dati e non costa nulla; è fatta con i CSS, perché la pagina non ha script.

**Secondo controllo delle contraddizioni.** Ogni contraddizione è giudicata di nuovo con le due frasi originali davanti, chiedendo che cosa descrive ciascun valore e se le due frasi possono essere vere entrambe. Quelle dubbie non vengono tolte: il report le tiene a parte, con il motivo. Per questo strumento un falso allarme costa una lettura, un contrasto vero perso è un fallimento.

## Lavori collegati

CaleidoWiki si appoggia a strumenti e ricerche precedenti. Per ciascuno si indica che cosa fa, che cosa CaleidoWiki riprende e in che cosa si differenzia. I riferimenti completi sono in [REFERENCES.md](REFERENCES.md).

**Confronto affiancato.**

- **Manypedia** (Massa & Scrinzi, WikiSym 2012; [articolo](https://opensym.cs.fau.de/ws2012/p13wikisym2012.pdf)) mostrava due versioni linguistiche affiancate, la seconda tradotta automaticamente, con statistiche sulle modifiche e gli editor più attivi, e introduceva la nozione di *Linguistic Point of View*. Non evidenziava nulla a livello di fatto e non è più in linea: dipendeva da un'API di traduzione gratuita e da un hosting di terzi, entrambi scomparsi. CaleidoWiki ne riprende l'idea del contesto sugli editor e la lezione di evitare la traduzione in tempo reale e le dipendenze esterne fragili.
- **Omnipedia** (Bao, Hecht et al., [CHI 2012](https://brenthecht.com/papers/bhecht_CHI2012_omnipedia.pdf)) confrontava 25 lingue attraverso i loro link in uscita, mostrando argomenti condivisi ed esclusivi; i suoi utenti cercavano proprio le informazioni esclusive. L'uso in CaleidoWiki dei link risolti in id Wikidata per allineare le sezioni segue questa idea.
- **Hecht & Gergle**, "The Tower of Babel Meets Web 2.0" ([CHI 2010](https://www.brenthecht.com/publications/bhecht_chi2010_towerofbabel.pdf)), hanno mostrato che la maggior parte dei concetti esiste in una sola edizione linguistica e che le voci comuni descrivono i concetti in modo diverso, smentendo l'ipotesi che l'inglese contenga tutte le altre. È la base empirica dei principi 3 e 4 e del trattare i fatti rari come contenuto da mostrare, non come lacune da colmare.

**Allineamento dei fatti tra lingue.**

- **InfoGap** (Samir et al., EMNLP 2024; [arXiv 2410.04282](https://arxiv.org/abs/2410.04282)) scompone i paragrafi in fatti atomici, recupera i candidati con LaBSE dentro paragrafi adiacenti con una correzione per l'hubness, e pone a un modello una domanda locale sì/no per ogni fatto. La sua relazione è binaria (presente o assente), ed è stato provato su biografie in due coppie di lingue. **WikiGap** ([arXiv 2505.24195](https://arxiv.org/abs/2505.24195)) ci costruisce sopra un'interfaccia, che ancora ogni fatto straniero alla frase inglese più vicina con una scheda di provenienza collegata all'originale. CaleidoWiki riprende il metodo (prima il recupero poi il giudizio locale, correzione per l'hubness, protocollo di annotazione a tre risposte) in una propria implementazione, e l'idea di collegare ogni citazione alla frase esatta tramite un frammento di testo. Se ne differenzia perché giudica contraddizioni e prospettive, non solo la presenza. Un esempio nell'articolo di WikiGap presenta come arricchimento un fatto "unico" che colloca un personaggio dell'Ottocento nel Settecento: raro non vuol dire vero.
- **CLAW-4L** (Song et al., [EMNLP 2026](https://aclanthology.org/2026.emnlp-main.441.pdf)) estrae affermazioni in inglese da biografie, recupera i candidati con embedding di frasi e classifica le coppie in sei relazioni: uguale, più specifica nell'una o nell'altra direzione, complementare, contraddizione, non pertinente. Un modello aperto da 9B si avvicina a un grande modello proprietario sul suo benchmark, le cui contraddizioni sono sintetiche. CaleidoWiki adotta questo schema di relazioni, aggiunge `perspective` e aggiunge `occurrence` (accadimento) come campo di contraddizione per i fatti negati o rovesciati.
- **MultiWiki** (Gottschalk & Demidova, [arXiv 1905.08675](https://arxiv.org/abs/1905.08675), [arXiv 1702.00716](https://arxiv.org/abs/1702.00716)) allineava passaggi usando termini tradotti, espressioni temporali normalizzate ed entità, e mostrava una linea del tempo della similarità tra due versioni linguistiche. È l'unico precedente che unisce l'asse delle lingue e quello del tempo; la sua dimostrazione non è più raggiungibile.
- **Cross-lingual Section Alignment** (Wikimedia Research, [2022](https://meta.wikimedia.org/wiki/Research:Expanding_Wikipedia_articles_across_languages/Inter_language_approach/Section_Alignment_at_Large_Scale)) allinea i titoli di sezione di livello 2 per 205 lingue e pubblica gli allineamenti come [dataset scaricabile](https://analytics.wikimedia.org/published/datasets/one-off/section_alignment/). CaleidoWiki usa questo dataset come segnale di allineamento più forte.
- **Chen**, "Convergence in Science, Divergence in Religion" ([arXiv 2608.21821](https://arxiv.org/abs/2608.21821)) misura la divergenza di inquadramento tra 20 lingue con embedding delle voci calibrati per coppia di lingue, e mostra che la similarità di base varia molto tra coppie. CaleidoWiki non calibra ancora le soglie per coppia di lingue (si veda *Limiti e domande aperte*).
- **Wulczyn et al.**, "Growing Wikipedia Across Languages via Recommendation" ([WWW 2016](https://arxiv.org/abs/1604.03235)) lavora a livello di voci intere mancanti, una granularità più grossa di quella di CaleidoWiki.

**Cronologia e attribuzione.**

- **WikiBlame** ([wikiblame.toolforge.org](https://wikiblame.toolforge.org/wikiblame.php)) trova la revisione che ha aggiunto o tolto una certa stringa, con ricerca lineare o binaria. Bisogna conoscere la stringa in anticipo, e non ha nozione di significato.
- **XTools** ([API](https://xtools.wmcloud.org/api)) fornisce statistiche sulla pagina, principali editor e paternità del testo; **WikiWho** ([API](https://wikiwho-api.wmcloud.org/), Flöck & Acosta, WWW 2014) attribuisce ogni token di una voce alla revisione che l'ha introdotto e registra le revisioni che l'hanno tolto. Nessuno dei due riconosce che una frase è stata resa più vaga: una riformulazione appare come token tolti e aggiunti. Lo strato della cronologia di CaleidoWiki oggi lavora sulle revisioni e sul proprio parser; WikiWho, XTools e WikiBlame sono possibili fonti e link "verifica da te".
- **mwedittypes** ([Research:Wikipedia Edit Types](https://meta.wikimedia.org/wiki/Research:Wikipedia_Edit_Types)) produce un diff strutturato del wikitext per tipo di nodo; **Wikidiff2** e l'endpoint REST di confronto producono il diff che gli editor conoscono. CaleidoWiki collega il diff ufficiale come prova.
- **Revert Risk** ([scheda del modello](https://meta.wikimedia.org/wiki/Machine_learning_models/Production/Language-agnostic_revert_risk); KDD 2023), successore di ORES sulla piattaforma Lift Wing di Wikimedia, stima la probabilità che una modifica venga annullata. È addestrato sugli annullamenti, quindi il degrado sottile che resta nella voce, come nel caso da cui nasce lo strumento, è fuori dalla sua distribuzione di addestramento; la sua scheda documenta una distorsione a sfavore degli IP e dei nuovi utenti. Se usato, è contesto, mai un'etichetta.

**In che cosa CaleidoWiki si differenzia nel complesso.** Nessuno strumento esistente riconosce che un'informazione è stata resa più vaga o attenuata tra due revisioni; esistono il diff testuale, il diff strutturato, la persistenza dei token e la previsione degli annullamenti, ma non questo. Applicare lo schema di relazioni di coppia nel tempo invece che tra lingue (affermazione vecchia più specifica della nuova = resa più vaga) è il contributo specifico di CaleidoWiki. Distingue inoltre la contraddizione dalla prospettiva al livello delle singole affermazioni, che la letteratura tratta in modo qualitativo o al livello di voci intere.

## Valutazione

Tutti i numeri di questa sezione vengono dai file in `golden/` e sono riproducibili con `caleidowiki golden`. Descrivono un lavoro di sviluppo su piccola scala e vanno letti come tali.

**Golden set.** Sei voci in nove lingue (it, en, fr, de, es, ru, nl, pl, ja): Conservazione (numismatica) (Q581730), Isaac Asimov (Q34981), Agrippina maggiore (Q229413), Bioetica (Q194294), Flavio Claudio Giuliano (Q33941), Battaglia di Flondar (Q3636435, solo italiano e inglese). Quattro delle sei sono state scelte da persone che non conoscevano le ipotesi del progetto. L'insieme comprende una voce tecnica, una biografia antica e una moderna, un concetto filosofico e un evento militare locale.

I fatti dello strato dell'incipit sono stati annotati da un modello forte, Claude Opus 5.5 con ragionamento medio, secondo il protocollo di InfoGap: per ogni fatto della lingua A rispetto alla lingua B, se l'informazione sta nel testo dell'incipit di B, quale fatto estratto di B la esprime e con quale relazione. Coppie en-it, en-de, en-ru e it-es in entrambe le direzioni (Flondar solo en-it): 934 fatti, 440 con una controparte. Per ogni voce: `golden/<qid>/annotations.jsonl`, `review.tsv`, `scores.txt`.

Rispetto a queste annotazioni, la catena attuale (Claude Haiku 5.5 per estrazione e giudizio, giudizio per coppia) trova la stessa controparte per l'**83,2%** dei fatti e concorda sulla relazione per il **76,0%** delle coppie trovate. Trova tutte le **8 contraddizioni su 8** segnate dall'annotatore. Ne dichiara 14 nelle direzioni annotate: le 8 di cui sopra più 6 divergenze reali che l'annotatore non aveva segnato (inizio del regno di Giuliano al 355 o al 360 contro il 361). La revisione umana ha poi respinto una delle contraddizioni segnate sia dall'annotatore sia dalla catena (sotto). Il giudice tende a segnalare più collegamenti dell'annotatore (coppie `complementary` spurie) e, meno spesso, a chiamare `same` ciò che l'annotatore chiama più specifico.

Sono **punteggi di sviluppo**. I prompt sono stati messi a punto su queste sei voci, e il prompt di estrazione contiene ancora un esempio preso da una di esse. Inoltre misurano l'accordo con un modello, non con persone.

**Revisione umana.** Un campione cieco di 70 righe, limitato alle lingue lette dal revisore (it, en, es), volutamente sbilanciato verso le contraddizioni e verso le righe in cui annotatore e catena non concordano (`golden/review_sample.json`, `golden/human_review.jsonl`). Il foglio mostra le due frasi originali affiancate e nasconde le etichette di entrambi i modelli. Sono state etichettate 59 righe.

| Accordo con il revisore umano | Sette etichette | Quattro gruppi |
|---|---|---|
| Modello annotatore | 37%, κ 0,19 | 47%, κ −0,05 |
| Catena | 32%, κ 0,14 | 47%, κ 0,10 |

L'accordo è basso, e raggruppare le etichette non aiuta: il disaccordo sta sul confine tra "stesso fatto" e "complementare". Il revisore considera stesso fatto, più o meno specifico, due frasi che riportano lo stesso evento con dettagli diversi; il modello annotatore le separa. L'annotatore non è quindi un riferimento affidabile su questo confine, e i punteggi del golden set qui sopra vanno letti tenendone conto. Dato lo sbilanciamento del campione, questi numeri sono una diagnosi, non una stima per l'intero insieme.

Altri due risultati della revisione. Primo, delle contraddizioni presenti nel campione, il revisore ne ha confermata una (luogo di morte di Giuliano: Maranga contro la battaglia successiva di Samarra) e ne ha respinta una in entrambe le direzioni ("proclamato dai soldati nel 360" e "fatto imperatore nel 361" descrivono due eventi diversi): una falsa contraddizione sia dell'annotatore sia della catena. Secondo, il revisore ha cercato nell'intera voce B, non solo nell'incipit, e vi ha spesso trovato fatti che il confronto degli incipit dà per assenti. Un `none` nello strato dell'incipit significa "non nell'incipit di B", mai "B non ne parla".

**Falsificazioni inserite.** 44 alterazioni scritte a mano negli incipit veri, inglesi e italiani, delle sei voci: 6 date, 5 numeri, 5 luoghi, 5 nomi, 15 fatti negati o rovesciati, 8 cambi di prospettiva (un'affermazione enciclopedica al posto di "secondo X", colpa spostata, parole cariche). Ognuna tocca un fatto riportato da altre lingue; conta come trovata se la frase alterata è segnalata come contraddizione o prospettiva rispetto ad almeno uno di quei fatti. Le voci sono divise in una metà di sviluppo (Giuliano, Flondar, Bioetica: 23 alterazioni) e una di test (Agrippina, Asimov, Conservazione: 21) che non è stata guardata mentre si scriveva il prompt. Dati: `golden/injections.json`, `golden/injection_results_*.json`.

| Giudice | Trovate | Sviluppo | Test | Cambi di prospettiva | Nuovi falsi allarmi |
|---|---|---|---|---|---|
| Prompt precedente (senza relazione `perspective` esplicita, senza campo `occurrence`) | 36/44 | 17/23 | 19/21 | 2/8 | 3 |
| Prompt attuale | **42/44** | 21/23 | 21/21 | 7/8 | 2 |

Le due mancate: "Costanzo ucciso in battaglia" contro "la morte di Costanzo evitò la guerra civile", giudicate complementari; e un incipit in cui il passo di estrazione ha tolto le parole cariche, che quindi il giudice non ha mai visto. Queste alterazioni sono più nette degli errori reali, quindi il test misura un limite superiore del richiamo su contraddizioni ben formate, non il richiamo su voci reali.

**Voci contese.** Lo strato dell'incipit è stato eseguito su dieci temi contesi, cinque lingue ciascuno, scelte tra le comunità coinvolte: Katyn, Holodomor, massacro di Nanchino, massacri delle foibe, Srebrenica, bombardamento di Dresda, patto Molotov-Ribbentrop, annessione della Crimea, genocidio armeno, donne di conforto. La pulizia del testo ha funzionato senza modifiche sulle lingue nuove (uk, zh, hr, sl, sr, bs, tr, ko). Lo strumento ha segnalato 80 contraddizioni e 116 divergenze di prospettiva, in modo molto diseguale (Crimea 1 e 37; Katyn 23 e 11). Esempi che sembrano centrati: se gli studiosi concordino che l'Holodomor fu causato dall'uomo o ne discutano; "crimine con elementi di genocidio" (sr) contro "genocidio" (fr) per Srebrenica; "costrette alla schiavitù sessuale" (en) contro una formulazione che presenta le donne come prostitute autorizzate (ja). Esempi deboli: "più di sei settimane" contro "sei settimane"; una posizione ufficiale riferita messa a confronto con un fatto diverso. Un foglio di precisione con 37 segnalazioni (`golden/flags.xlsx`) chiede a un revisore di indicare per ciascuna contraddizione vera, prospettiva vera, falso allarme o non so; misura solo la precisione.

**Voci fuori dall'insieme di sviluppo.** Lira italiana (Q204992) e altre quattro voci (Rossella Fiamingo, Antonio Stradivari, Battaglia di Caporetto, Invasione dell'Iraq del 2003), più una voce numismatica usata per provare la pagina web locale. Esempi di risultati: anni di coniazione della moneta da 1 lira indicati come 1951–2001 in inglese e 1951–1959 in italiano e francese (l'inglese sembra contare anche le emissioni per collezionisti); dimensioni della banconota da 2.000 lire che differiscono di qualche millimetro tra tre lingue; data di fine della battaglia di Caporetto che va dal 27 ottobre al 1º dicembre secondo la lingua; la madre di Stradivari data come fatto in inglese e descritta come un'identificazione errata in italiano e in russo. Nessuno è stato controllato sulle fonti.

**Esempi di risultati reali sull'insieme di sviluppo.** Conservazione: la tabella di corrispondenza italiana etichetta tre righe consecutive con il grado americano superiore rispetto alle tabelle inglese, spagnola e francese; la tabella spagnola è una copia di quella inglese; quella olandese ha "SUB (Superbe)" dove le altre hanno "SUP", probabilmente un refuso. Asimov: 90.000 contro 9.000 lettere; *The Dark Ages* datato 1968 in inglese e francese, 1970 in spagnolo; l'incipit inglese dice che il robot ASIMO porta il nome di Asimov, mentre il corpo della voce giapponese riporta che gli sviluppatori di Honda lo negano. Bioetica: il termine coniato da Fritz Jahr nel 1927 (es) o da V. R. Potter nel 1969 (ru). Lo strato della cronologia isola il caso da cui nasce lo strumento come un unico intervento: 27–29 aprile 2024, 10 modifiche da due indirizzi IP nell'intervallo 31.157.x.x e da un account registrato, quattro celle della colonna americana cambiate, una riga della tabella tolta, e le frasi con le percentuali di dettaglio visibile sostituite da formulazioni più vaghe.

**Esempi di falsi allarmi.** Stime iniziali e stime successive del saccheggio del museo di Baghdad presentate come contraddizione; il possibile maestro di Stradivari, Rugeri (en), contro l'architetto Pescaroli presso la cui bottega fu apprendista da bambino (it): persone e ruoli diversi; un titolo di argomento che raggruppa contrasti estranei (un numero di titoli mondiali sotto "è una schermitrice italiana"); in Asimov, l'anno della cerimonia di un premio contro l'anno del premio.

**Che cosa non è misurato.**

- Il richiamo su voci reali: nessuno ha elencato tutte le vere differenze di una voce, quindi non si sa quante ne sfuggano allo strumento.
- Il rumore di `perspective` sul testo reale: il giudice attuale solleva molte segnalazioni di prospettiva di poco peso (per esempio "secondo Mommsen…" contro un'affermazione semplice); la loro precisione attende la revisione delle voci contese.
- Lo strato del corpo non ha un golden set; tutte le misure qui sopra riguardano l'incipit.
- L'accordo tra due annotatori umani: c'è un solo revisore.
- Le lingue diverse dalle nove del golden set sono coperte solo dalla corsa sulle voci contese.

## Modelli e costi

**I modelli come componenti.** L'estrazione dei fatti e il giudizio di coppia sono compiti piccoli e ripetitivi e usano un modello economico. I modelli si chiamano tramite [OpenRouter](https://openrouter.ai), che permette di cambiare modello con un'opzione; in alternativa si può usare direttamente l'API di Anthropic (`--provider anthropic`). La chiave API si legge dall'ambiente (`OPENROUTER_API_KEY`), mai da un file. Il modello predefinito è **Claude Haiku 5.5** (si cambia con `--model` o `CALEIDOWIKI_MODEL`; `--judge-model` per un giudice diverso). Gli embedding (LaBSE) girano in locale e non costano nulla. L'annotazione del golden set usa Claude Opus 5.5.

**Alternative misurate come giudice** (rispetto all'annotatore, con una precedente modalità di giudizio a candidato singolo, estrazione sempre di Haiku):

| Modello | Stessa controparte | Stessa relazione | Contraddizioni dell'annotatore trovate | Note |
|---|---|---|---|---|
| Claude Haiku 5.5 | 70,9% | 75,6% | 7/8 | riferimento; tende a chiamare "same" ciò che è più specifico |
| Qwen3.8-27B | 69,8% | 71,0% | 7/8, nessuna falsa | quasi non appiattisce mai, ma spezza i "same" e collega troppo; via OpenRouter costa 6–8 volte di più per il ragionamento lungo |
| Gemma 4 26B | 67,0% | 60,7% | 0/8 | molto economico, perde le contraddizioni |
| GPT-5 nano | 57,7% | 61,8% | 3/8 | ragionamento lungo, molti collegamenti spuri |
| Qwen3.5-9B | — | — | — | non utilizzabile in questo formato JSON a lotti: genera fino al limite di uscita |

**Costo tipico per voce** (Haiku 5.5, nove lingue salvo dove indicato, addebiti effettivi):

- Solo incipit: 1–9 centesimi di dollaro per voce sul golden set.
- Catena completa (struttura, incipit, corpo, cronologia, report): 4 centesimi per una breve voce numismatica in sette lingue; 9–33 centesimi per le quattro voci fuori dall'insieme di sviluppo; circa 1 dollaro per una voce lunga e molto sviluppata (Isaac Asimov in nove lingue).
- Il corpo costa più o meno quanto l'incipit su una voce breve e circa dieci volte tanto su una lunga. Il giudizio per coppia costa circa il doppio della precedente modalità a candidato singolo.
- Annotazione del golden set con Opus 5.5: 2,67 dollari per 934 fatti, una volta sola.

**Costo su larga scala.** A queste tariffe un primo passaggio su qualche migliaio di voci costa nell'ordine di diverse centinaia di dollari fino a poco più di mille, e un'istanza pubblica aperta è stata stimata in 150–250 dollari al mese. Opzioni per ridurre il costo:

- *Richieste in batch e cache dei prompt presso il fornitore*, che dimezzano circa il prezzo. Il prezzo di Haiku vale solo finché ogni richiesta resta sotto i 100.000 token; per questo la catena invia una lingua per richiesta.
- *Un modello aperto ospitato gratuitamente.* La piattaforma Lift Wing di Wikimedia ospita modelli Qwen 27B con un'API compatibile con OpenAI, raggiungibile da Toolforge senza costi. È sperimentale, senza garanzie di servizio, con un contesto di 32k, e un uso continuativo va concordato con il team Machine Learning di Wikimedia. Nella misura qui sopra Qwen3.8-27B vale Haiku sulle contraddizioni.
- *Distillazione.* Usare le etichette di un modello forte per addestrare un modello piccolo (per esempio un cross-encoder multilingue) che giudichi le coppie su CPU. InfoGap riporta F1 0,87–0,90 dopo la distillazione. Serve prima un insieme di riferimento validato, e gli errori possono passare inosservati sulle lingue meno provate.
- *GPU locali e calcolo volontario* sono stati valutati e non sono praticabili per questo carico di lavoro.

## Il report

Il report è la vista del lettore su tutti gli strati. `caleidowiki report` scrive un file HTML per voce più un indice. Ogni pagina è un unico file senza risorse esterne e senza script: si apre da disco, si può pubblicare ovunque (Toolforge compreso), si stampa e si legge sul telefono, con tema chiaro e scuro.

**Sezioni di una pagina, in ordine:**

1. **In breve.** Poche righe composte dal codice a partire dai dati sottostanti (non scritte da un modello): numero di contrasti, celle di tabella diverse, opere con anni incompatibili, l'intervento più pesante della cronologia.
2. **Struttura.** Per lingua: dimensione, sezioni, note, tabelle, immagini, data della revisione; sezioni senza corrispondenza rispetto al pivot. Nessun modello coinvolto.
3. **Contrasti verificabili.** Argomenti da incipit e corpo con il valore dato da ogni lingua e la sua frase originale; tabelle confrontate cella per cella; opere con anni incompatibili.
4. **Divergenze di prospettiva.** Le due frasi affiancate, senza aggettivi.
5. **Incipit.** Fatti riportati in almeno tre lingue (o in tutte, se sono meno); fatti rari con la loro frase originale; incertezza dichiarata.
6. **Corpo.** Per ogni coppia di sezioni allineate: fatti estratti, collegati, contrasti. Molti fatti collegati e nessun contrasto indicano spesso una traduzione.
7. **Nel tempo.** Interventi con date, modifiche, variazione netta, movimento e autori (IP per intervallo); per gli interventi esaminati in dettaglio, celle di tabella cambiate, frasi tolte, aggiunte e riscritte con la loro etichetta, e un link al diff su Wikipedia.
8. **Che cosa lo strumento non ha verificato.** Sempre presente: nessuna affermazione è stata controllata sulle fonti; fatti e relazioni vengono da un modello e non sono stati rivisti da una persona, salvo dove indicato; le citazioni sono prese dal programma nel wikitesto della revisione collegata, con alcuni template semplificati; quale modello e quale modalità di giudizio hanno prodotto ogni parte; quali coppie di lingue non sono state confrontate; lingue in cui la voce non esiste.
9. **Dati.** I file JSON da cui è costruita la pagina, per il riuso.

**Regole di presentazione.**

- Ogni citazione rimanda alla revisione esatta (`oldid`) con un frammento di testo (`#:~:text=`) che porta alla frase.
- I contrasti richiedono un campo e due valori; le divergenze di prospettiva stanno in una sezione separata.
- Nelle frasi dei contrasti sono evidenziati i numeri del valore in conflitto; nelle frasi riscritte della cronologia, le parole che cambiano sono in grassetto in entrambe le versioni. Lo strumento segna ciò che diverge, non ciò che è sbagliato.
- I fatti rari sono presentati come contenuto, ricordando che "raro" non vuol dire "vero".
- La cronologia è mostrata per interventi, non modifica per modifica.
- Nessun verbo valutativo: "en dice / it dice".
- Sui temi contesi i dati hanno la precedenza sulla narrazione.

Le pagine del report, la pagina web locale e i messaggi della riga di comando sono in inglese di default; il report e la pagina web sono disponibili anche in italiano (`--lang it`, oppure `CALEIDOWIKI_LANG=it`). Il testo citato dalle voci resta sempre nella lingua originale. Una lettura narrativa scritta da un modello forte, i filtri interattivi ("che cosa manca alla lingua X", "solo i contrasti") e le annotazioni del lettore non sono implementati.

## Infrastruttura e tappe

**Hosting.** La sede prevista è Toolforge, l'hosting gratuito di Wikimedia per gli strumenti della comunità. Richiede codice aperto con una licenza approvata dall'OSI (CaleidoWiki è AGPL-3.0-or-later), non raccoglie dati personali degli utenti e tiene le chiavi API nel suo archivio di variabili d'ambiente invece che nella cartella home (pubblica). Toolforge non ha GPU; le chiamate ai modelli vanno a un'API esterna o a Lift Wing. Il codice è su https://github.com/Flame88-pro/caleidowiki-project; i test girano a ogni push (Python 3.10 e 3.12).

**Pagina web locale.** `caleidowiki serve` avvia una pagina sulla macchina locale: si incolla l'URL di una voce di Wikipedia, si avvia l'analisi, si legge il report. L'applicazione usa solo la libreria standard di Python ed è la stessa destinata a Toolforge. Esegue un'analisi alla volta come processo separato, con un tetto per analisi (predefinito 0,50 dollari), un tetto giornaliero (predefinito 3 dollari), un pulsante per fermarla, e la spesa del giorno e del mese mostrata nella pagina. La cronologia è analizzata nella lingua dell'URL e in inglese. Ascolta solo su 127.0.0.1, valida il riferimento alla voce e lo passa come argomento (nessuna shell), rifiuta le richieste da altre origini e serve file solo dalla cartella del sito.

**Spesa dell'istanza pubblica.** Ogni nuova analisi costa; le voci già analizzate si leggono senza costi. L'istanza pubblica avrà un tetto di spesa mensile fisso: quando è esaurito, le nuove analisi si fermano e restano leggibili solo le voci già analizzate, fino al mese successivo. Un modello gratuito su Lift Wing, se si dimostrerà adeguato, toglierebbe gran parte di questo vincolo.

**Tappe.**

| Tappa | Contenuto | Conclusa quando | Stato |
|---|---|---|---|
| A. Pagina locale | pagina nel browser con inserimento dell'URL, avvio, report, spesa mostrata e limitata | una voce nuova si analizza dalla pagina | fatta |
| B. Prerequisiti | account Toolforge; repository pubblico; documentazione pubblica neutra | repository pubblico, account dello strumento attivo | in corso |
| C. Pronto per utenti esterni | chi può avviare nuove analisi e tetto mensile; coda; scelta del modello (Haiku o Qwen su Lift Wing, misurati sulle 44 falsificazioni inserite); avvertenze nel report | una voce mai vista gira senza costi inattesi | prevista |
| D. Toolforge, beta chiusa | messa in linea; una ventina di voci già analizzate; prova con alcuni wikipediani esperti | strumento raggiungibile su Toolforge | prevista |
| E. Comunità | pagina dello strumento su Meta-Wiki; discussione al Bar di Wikipedia in italiano con esempi; eventuale domanda al Rapid Fund di Wikimedia | discussione aperta on-wiki | prevista |
| F. Dopo | correzioni chieste dalla comunità; indizi per i fatti rari (fonte, revisione di ingresso, che cosa ha sostituito); titoli più chiari per gli argomenti dei contrasti; riduzione dei costi (Lift Wing, distillazione); altre comunità linguistiche | da pianificare dopo il riscontro della comunità | prevista |

Le tappe da C a E sono previste nei mesi successivi; le date dipenderanno dalla messa a punto su Toolforge e dal riscontro della comunità.

## Limiti e domande aperte

**Che cosa il confronto tra lingue non può vedere.**

- Un errore copiato in tutte le lingue è invisibile al confronto. L'accordo tra lingue non è una prova: molte versioni sono traduzioni l'una dell'altra (principio 3).
- Un errore presente in una sola lingua, senza controparte altrove, compare come fatto raro, non come contrasto. Il lettore oggi non riceve indizi per valutarlo; collegare i fatti rari alla loro fonte e alla loro cronologia è previsto.
- Quando due lingue divergono, può darsi che nessuna abbia ragione. Lo strumento non dice mai quale versione sia corretta, e nulla nei suoi risultati va letto in questo senso.
- Nessuna affermazione è controllata su fonti esterne o su Wikidata.

**Limiti del metodo.**

- "Assente dall'incipit" non è "assente dalla voce". Lo strato dell'incipit confronta incipit; lo strato del corpo confronta solo le sezioni allineate con il pivot, poi ogni coppia di lingue su tutta la voce, ma può ancora perdere un contrasto.
- Il recupero vede tre candidati per fatto. Un fatto presente nell'altra lingua ma formulato in modo molto diverso può risultare raro.
- L'estrazione neutralizza le parole cariche: riscrivere un fatto in inglese neutro può togliere le parole che portano una prospettiva, che così non arrivano mai al giudice.
- Il confine tra "same" e "complementary" è instabile, tra modelli e tra un modello e una persona. I conteggi delle relazioni complementari e più specifiche non vanno sovrainterpretati; le contraddizioni e le divergenze di prospettiva sono i risultati che contano.
- `perspective` produce sul testo reale molte segnalazioni di poco peso; la loro precisione non è ancora misurata.
- Le contraddizioni sono raggruppate per argomento, e il titolo di un argomento può essere fuorviante quando raggruppa contrasti estranei.
- Le soglie (coseno del recupero, allineamento delle sezioni) sono fisse, non calibrate per coppia di lingue, benché la similarità di base vari tra coppie.
- Il confronto delle tabelle funziona per tabelle di codici e numeri, non per testo libero; rowspan e colspan non sono gestiti. Gli elenchi di opere dipendono da corsivo e anni nelle voci di elenco.
- Lo strato della cronologia usa una finestra fissa di 36 ore per raggruppare le modifiche: su voci molto trafficate può unire modifiche indipendenti. Il raggruppamento per autore o per intervallo /24 su periodi più lunghi non è implementato. Una frase svuotata del suo contenuto (come nel caso da cui nasce lo strumento) può cadere sotto la soglia di similarità per "riscritta" e comparire come una frase tolta e una aggiunta, così l'etichetta "reso vago" non viene assegnata; il lettore lo vede leggendo le due liste. WikiWho, XTools e mwedittypes non sono ancora usati.
- L'inglese è la lingua di lavoro dei fatti. La frase originale è sempre mostrata, ma resta aperta la domanda se un pivot inglese appiattisca distinzioni che contano in altre lingue.

**Limiti della valutazione.** Solo punteggi di sviluppo; un solo revisore umano; nessun golden set per il corpo; nessuna misura del richiamo su voci reali (si veda *Valutazione*).

**Domande aperte.**

- Un modello gratuito su Lift Wing può sostituire quello predefinito a pagamento, magari come secondo giudice solo sulle contraddizioni dichiarate?
- La definizione di "same" del giudice dovrebbe seguire una regola di sostituzione ("B potrebbe sostituire A senza che il lettore perda o guadagni informazione?") ed essere misurata sulle etichette umane invece che su quelle di un modello?
- Come annotare i fatti rari con fonte, revisione di ingresso e testo sostituito, a un costo ragionevole?
- I lettori dovrebbero poter annotare il report (verificato, da correggere, divergenza legittima), e queste annotazioni, aggregate in forma anonima, potrebbero far crescere l'insieme di valutazione?
- Quali voci mai viste dovrebbero formare un insieme di test pulito per gli strati dell'incipit e del corpo?
