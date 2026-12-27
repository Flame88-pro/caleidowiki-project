"""Translation layer for the user-facing text of the report and the web page.

Two languages: English (the default) and Italian. Every message has a key and
one text per language; `t(key, lang, **fmt)` returns the text with its
placeholders filled in. No external dependency.

Text quoted from Wikipedia is never translated: only the interface is. Values
stored in the data files (for example the kind of a table change or the label
of a rewritten sentence) stay as they are on disk and are translated here, at
display time, with `label()`.
"""

from __future__ import annotations

import os

LANGS = ("en", "it")
DEFAULT = "en"


def default_lang() -> str:
    """The interface language from CALEIDOWIKI_LANG, or English."""
    v = (os.environ.get("CALEIDOWIKI_LANG") or "").strip().lower()
    return v if v in LANGS else DEFAULT


def norm(lang: str | None) -> str:
    return lang if lang in LANGS else DEFAULT


# Names of the Wikipedia language editions, in each interface language.
LANG_NAMES = {
    "en": {"it": "Italian", "en": "English", "fr": "French", "de": "German", "es": "Spanish",
           "ru": "Russian", "nl": "Dutch", "pl": "Polish", "ja": "Japanese"},
    "it": {"it": "italiano", "en": "inglese", "fr": "francese", "de": "tedesco", "es": "spagnolo",
           "ru": "russo", "nl": "olandese", "pl": "polacco", "ja": "giapponese"},
}


def lang_name(code: str, lang: str = DEFAULT) -> str:
    return LANG_NAMES[norm(lang)].get(code, code)


def fmt_int(n, lang: str = DEFAULT) -> str:
    """An integer with the thousands separator of the interface language."""
    s = f"{int(n):,}"
    return s.replace(",", ".") if norm(lang) == "it" else s


# Stored values (data/<qid>/*.json) shown to the reader. Keys are the values
# found on disk; English equivalents are listed too, so that data written by a
# future version in English displays correctly in both languages.
_STORED = {
    # tables.json and history.*.json: kind of a table change
    "aggiunta": {"en": "added", "it": "aggiunta"},
    "added": {"en": "added", "it": "aggiunta"},
    "tolta o stravolta": {"en": "removed or heavily altered", "it": "tolta o stravolta"},
    "removed or heavily altered": {"en": "removed or heavily altered", "it": "tolta o stravolta"},
    # works.json: kind of list
    "opere": {"en": "works", "it": "opere"},
    "works": {"en": "works", "it": "opere"},
    "premi": {"en": "awards", "it": "premi"},
    "awards": {"en": "awards", "it": "premi"},
    "adattamenti": {"en": "adaptations", "it": "adattamenti"},
    "adaptations": {"en": "adaptations", "it": "adattamenti"},
    # history.*.json: label of a rewritten sentence (old -> new)
    "reso vago": {"en": "made vaguer", "it": "reso vago"},
    "made vaguer": {"en": "made vaguer", "it": "reso vago"},
    "reso più preciso": {"en": "made more precise", "it": "reso più preciso"},
    "made more precise": {"en": "made more precise", "it": "reso più preciso"},
    "contraddice": {"en": "contradicts", "it": "contraddice"},
    "contradicts": {"en": "contradicts", "it": "contraddice"},
    "riformulato": {"en": "reworded", "it": "riformulato"},
    "reworded": {"en": "reworded", "it": "riformulato"},
    "cambiato": {"en": "changed", "it": "cambiato"},
    "changed": {"en": "changed", "it": "cambiato"},
    "cambiato di tono": {"en": "changed in tone", "it": "cambiato di tono"},
    "changed in tone": {"en": "changed in tone", "it": "cambiato di tono"},
    "sostituito": {"en": "replaced", "it": "sostituito"},
    "replaced": {"en": "replaced", "it": "sostituito"},
    # history.*.json: actor labels
    "(utente nascosto)": {"en": "(hidden user)", "it": "(utente nascosto)"},
    "(hidden user)": {"en": "(hidden user)", "it": "(utente nascosto)"},
    "(account temporaneo)": {"en": "(temporary account)", "it": "(account temporaneo)"},
    "(temporary account)": {"en": "(temporary account)", "it": "(account temporaneo)"},
    # body.json and history.*.json: name given to the lead section
    "(incipit)": {"en": "(lead)", "it": "(incipit)"},
    "(lead)": {"en": "(lead)", "it": "(incipit)"},
    # incipit.json / body.json: field of a contrast (English identifiers)
    "date": {"en": "date", "it": "data"},
    "number": {"en": "number", "it": "numero"},
    "place": {"en": "place", "it": "luogo"},
    "name": {"en": "name", "it": "nome"},
    "attribution": {"en": "attribution", "it": "attribuzione"},
    "participation": {"en": "participation", "it": "partecipazione"},
    "role": {"en": "role", "it": "ruolo"},
    "occurrence": {"en": "occurrence", "it": "avvenimento"},
}


def label(value, lang: str = DEFAULT) -> str:
    """A stored value in the interface language; unknown values are returned unchanged."""
    v = "" if value is None else str(value)
    return _STORED.get(v, {}).get(norm(lang), v)


# Countable nouns: (singular, plural) in each language, used through `count()`.
NOUNS = {
    "edit": {"en": ("edit", "edits"), "it": ("modifica", "modifiche")},
    "editor": {"en": ("editor", "editors"), "it": ("autore", "autori")},
    "section": {"en": ("section", "sections"), "it": ("sezione", "sezioni")},
    "section_pair": {"en": ("pair of sections", "pairs of sections"), "it": ("coppia di sezioni", "coppie di sezioni")},
    "fact": {"en": ("fact", "facts"), "it": ("fatto", "fatti")},
    "revision": {"en": ("revision", "revisions"), "it": ("revisione", "revisioni")},
    "intervention": {"en": ("intervention", "interventions"), "it": ("intervento", "interventi")},
}


def count(n, noun: str, ui: str = DEFAULT) -> str:
    """`n` followed by `noun` in the singular or plural, e.g. "1 edit", "3 edits"."""
    one, many = NOUNS[noun][norm(ui)]
    return f"{fmt_int(n, ui)} {one if n == 1 else many}"


MESSAGES: dict[str, dict[str, str]] = {
    # -- shared -------------------------------------------------------------
    "quote": {"en": "“{s}”", "it": "«{s}»"},
    "n_langs": {"en": "{n} languages", "it": "{n} lingue"},
    "rev_cite": {"en": "{lang}.wikipedia, revision {revid}", "it": "{lang}.wikipedia, revisione {revid}"},
    "and": {"en": "{a} and {b}", "it": "{a} e {b}"},
    "kicker": {"en": "comparison across languages and over time", "it": "confronto tra lingue e nel tempo"},

    # -- article page: header ------------------------------------------------
    "page.meta": {"en": "Wikidata {qid} · {n} languages · versions read up to {date}",
                  "it": "Wikidata {qid} · {n} lingue · versioni lette fino al {date}"},
    "page.note": {
        "en": "Read-only. This page is a diagnosis, not a correction: it shows where the versions of Wikipedia "
              "say different things, and in which words. A difference is not an error, the tool never says which "
              "version is right, and the reader chooses which language to take as a reference.",
        "it": "Sola lettura. Questa pagina è una diagnosi, non una correzione: mostra dove le versioni di Wikipedia "
              "dicono cose diverse e con quali parole. Una differenza non è un errore, lo strumento non dice mai quale "
              "versione sia giusta, e la lingua di riferimento la sceglie chi legge."},
    "brief.title": {"en": "In brief", "it": "In breve"},
    "brief.note": {"en": "These lines are composed from the data below, not written by a model.",
                   "it": "Queste righe sono composte dai dati qui sotto, non scritte da un modello."},
    "brief.sizes": {
        "en": "The longest version is in {big_lang} ({big} characters), the shortest in {small_lang} ({small}): "
              "a ratio of {ratio} to 1.",
        "it": "La voce più lunga è in {big_lang} ({big} caratteri), la più breve in {small_lang} ({small}): "
              "un rapporto di {ratio} a 1."},
    "brief.contrasts": {
        "en": "{n} topics on which the languages give incompatible values; the most widespread: {items}.",
        "it": "{n} argomenti su cui le lingue danno valori incompatibili; i più estesi: {items}."},
    "brief.tables": {"en": "{n} differing cells in tables that correspond across languages.",
                     "it": "{n} celle diverse nelle tabelle che si corrispondono tra lingue."},
    "brief.works": {
        "en": "{n} works with incompatible years in the lists, out of {shared} titles shared by at least two languages.",
        "it": "{n} opere con anni incompatibili negli elenchi, su {shared} titoli comuni ad almeno due lingue."},
    "brief.history": {
        "en": "Edit history in {lang}: {n} since {first}; the largest is from {date} "
              "({edits}, {actors}, net {net} bytes).",
        "it": "Cronologia in {lang}: {n} dal {first}; il più pesante è del {date} "
              "({edits}, {actors}, netto {net} byte)."},
    "nav.structure": {"en": "Structure", "it": "Struttura"},
    "nav.contrasts": {"en": "Contrasts", "it": "Contrasti"},
    "nav.perspective": {"en": "Perspectives", "it": "Prospettive"},
    "nav.lead": {"en": "Lead", "it": "Incipit"},
    "nav.body": {"en": "Body", "it": "Corpo"},
    "nav.history": {"en": "Over time", "it": "Nel tempo"},
    "nav.limits": {"en": "Limits", "it": "Limiti"},
    "nav.data": {"en": "Data", "it": "Dati"},
    "page.footer": {
        "en": "CaleidoWiki, free software (AGPL-3.0). Quoted text is from Wikipedia, licensed CC BY-SA 4.0, "
              "and links to the revision it comes from.",
        "it": "CaleidoWiki, software libero (AGPL-3.0). I testi citati sono di Wikipedia, licenza CC BY-SA 4.0, "
              "e rimandano alla revisione da cui provengono."},

    # -- 1. structure --------------------------------------------------------
    "s1.title": {"en": "1. Structure", "it": "1. Struttura"},
    "s1.note": {"en": "Sizes and sections from the raw wikitext, without any model.",
                "it": "Dimensioni e sezioni dal wikitext grezzo, senza alcun modello."},
    "th.language": {"en": "Language", "it": "Lingua"},
    "th.chars": {"en": "Characters", "it": "Caratteri"},
    "th.sections": {"en": "Sections", "it": "Sezioni"},
    "th.refs": {"en": "References", "it": "Note"},
    "th.tables": {"en": "Tables", "it": "Tabelle"},
    "th.images": {"en": "Images", "it": "Immagini"},
    "th.revdate": {"en": "Revision date", "it": "Revisione del"},
    "s1.missing": {"en": "The article does not exist in: {langs}.", "it": "La voce non esiste in: {langs}."},
    "s1.align": {"en": "{a} and {b}: {pairs} matched, {only_a} only in {a}, {only_b} only in {b}",
                 "it": "{a} e {b}: {pairs} abbinate, {only_a} solo in {a}, {only_b} solo in {b}"},
    "s1.only_in": {"en": "Only in {lang}", "it": "Solo in {lang}"},
    "s1.unmatched": {"en": "Sections without a counterpart, compared with {lang}",
                     "it": "Sezioni senza corrispondenza rispetto a {lang}"},
    "s1.unmatched_note": {
        "en": "A section that exists in one language and not in the other is a possible omission, not an error: "
              "each community decides what to cover.",
        "it": "Una sezione che esiste in una lingua e non nell'altra è un'omissione possibile, non un errore: "
              "la scelta di cosa trattare spetta a ogni comunità."},

    # -- 2. contrasts --------------------------------------------------------
    "src.lead": {"en": "Lead", "it": "Incipit"},
    "src.body_full": {"en": "Article body", "it": "Corpo della voce"},
    "src.body": {"en": "Body", "it": "Corpo"},
    "s2.title": {"en": "2. Verifiable contrasts", "it": "2. Contrasti verificabili"},
    "s2.note": {
        "en": "Same aspect, incompatible values in a field that can be checked: a date, a number, a place, a name, "
              "an attribution. The tool shows the sentences; which one is right is for whoever checks the sources to decide.",
        "it": "Stesso aspetto, valori incompatibili in un campo che si può controllare: una data, un numero, un luogo, "
              "un nome, un'attribuzione. Lo strumento mostra le frasi; quale sia giusta lo decide chi verifica le fonti."},
    "s2.view": {"en": "Look at the contrasts from:", "it": "Guarda i contrasti partendo da:"},
    "s2.view_all": {"en": "all against all", "it": "tutte contro tutte"},
    "s2.view_one_note": {
        "en": "<b>One language against all:</b> the points where that Wikipedia disagrees with at least one other. "
              "Use it to look for contrasts and possible mistakes in one language version.",
        "it": "<b>Una lingua contro tutte:</b> i punti in cui quella Wikipedia è in disaccordo con almeno un'altra. "
              "Serve a cercare i contrasti e le possibili inesattezze di una singola versione nazionale."},
    "s2.view_all_note": {
        "en": "<b>All against all:</b> every contrast found between any two languages. It is the most complete view, "
              "and also the noisiest: it has more minor differences and more false alarms.",
        "it": "<b>Tutte contro tutte:</b> ogni contrasto trovato tra due lingue qualsiasi. È la vista più completa, "
              "ma anche quella con più rumore: contiene più differenze minori e più falsi allarmi."},
    "s2.rest": {"en": "Show the other {n} contrasts, between other languages", "it": "Mostra gli altri {n} contrasti, tra altre lingue"},
    "s2.doubt_rest": {"en": "Doubts set aside: {n} (probably false alarms; a few may be real)", "it": "Dubbi messi da parte: {n} (probabili falsi allarmi; qualcuno può essere vero)"},
    "s2.sentences": {"en": "Read the sentences", "it": "Leggi le frasi"},
    "s2.same_question": {"en": "Other sentences compared on the same question: {n}", "it": "Altre frasi confrontate sulla stessa domanda: {n}"},
    "s2.aside_title": {"en": "Doubts set aside", "it": "Dubbi messi da parte"},
    "s2.aside_note": {
        "en": "These contrasts are probably false alarms: the second check doubts them. "
              "They are listed so that nothing is lost. There is no need to go through them.",
        "it": "Questi contrasti sono probabilmente falsi allarmi: il secondo controllo ne dubita. "
              "Sono elencati perché niente vada perso. Non serve controllarli tutti."},
    "s2.back": {"en": "Back to the report", "it": "Torna al rapporto"},
    "s2.why": {"en": "Reason for the doubt:", "it": "Motivo del dubbio:"},
    "tab.meta": {"en": "{cols} columns and {rows} matched rows", "it": "{cols} colonne e {rows} righe abbinate"},
    "tab.transposed": {"en": " (rows and columns swapped)", "it": " (righe e colonne scambiate)"},
    "tab.cells": {"en": " · {agree} cells agree, {diff} differ, {var} spelling variants",
                  "it": " · {agree} celle concordi, {diff} diverse, {var} varianti di scrittura"},
    "tab.th_row": {"en": "Row (in {lang})", "it": "Riga (in {lang})"},
    "th.column": {"en": "Column", "it": "Colonna"},
    "tab.agree": {"en": "No differing cells: the two tables agree.",
                  "it": "Nessuna cella diversa: le due tabelle concordano."},
    "tab.variants": {"en": "{n} spelling variants of the same abbreviation",
                     "it": "{n} varianti di scrittura della stessa sigla"},
    "s2.tables": {"en": "Tables compared cell by cell", "it": "Tabelle confrontate cella per cella"},
    "s2.tables_note": {
        "en": "No model involved: columns are matched by the abbreviations they contain, rows by the cells that agree.",
        "it": "Senza modello: le colonne si abbinano per le sigle che contengono, le righe per le celle concordi."},
    "th.years": {"en": "Years", "it": "Anni"},
    "th.list_entry": {"en": "List entry", "it": "Riga dell'elenco"},
    "s2.works": {"en": "Lists of works: same title, different years", "it": "Elenchi di opere: stesso titolo, anni diversi"},
    "s2.works_note": {
        "en": "No model involved: {shared} titles appear in the lists of at least two languages, {agree} of them with "
              "the same years. A different year may be that of a translation or a new edition: the list entry shows it.",
        "it": "Senza modello: {shared} titoli compaiono negli elenchi di almeno due lingue, {agree} con gli stessi anni. "
              "Un anno diverso può essere quello di una traduzione o di una nuova edizione: la riga lo mostra."},

    # -- 3. perspective ------------------------------------------------------
    "s3.title": {"en": "3. Differences of perspective", "it": "3. Divergenze di prospettiva"},
    "s3.note": {
        "en": "The same aspect read in ways that do not fit together, without a verifiable field. "
              "Shown side by side, without adjectives.",
        "it": "Stesso aspetto letto in modi che non stanno insieme, senza un campo verificabile. "
              "Affiancate, senza aggettivi."},

    # -- 4. lead -------------------------------------------------------------
    "s4.title": {"en": "4. The lead: what all versions say, what only one says",
                 "it": "4. L'incipit: cosa dicono tutte, cosa dice una sola"},
    "s4.note": {
        "en": "Facts extracted from the lead sections and compared across languages. “Reported in N languages” "
              "does not mean true: many versions derive from one another.",
        "it": "Fatti estratti dagli incipit e confrontati tra lingue. «Riportato in N lingue» non vuol dire vero: "
              "molte versioni derivano l'una dall'altra."},
    "s4.shared": {"en": "Reported in at least {need} of {n} languages: {k}",
                  "it": "Riportato in almeno {need} lingue su {n}: {k}"},
    "th.languages": {"en": "Languages", "it": "Lingue"},
    "th.fact": {"en": "Fact (in English, the working language)", "it": "Fatto (in inglese, lingua di lavoro)"},
    "s4.rare": {"en": "Reported in only one or two languages: {k}, with the original sentence",
                "it": "Riportato in una o due lingue soltanto: {k}, con la frase originale"},
    "s4.hedged": {"en": "Uncertainty stated by the text (“about”, “perhaps”, a range): {k}",
                  "it": "Incertezza dichiarata dal testo («circa», «forse», un intervallo): {k}"},

    # -- 5. body -------------------------------------------------------------
    "s5.pairs": {"en": "{a} and {b}: {n} compared", "it": "{a} e {b}: {n} confrontate"},
    "th.facts": {"en": "Facts {lang}", "it": "Fatti {lang}"},
    "th.linked": {"en": "Linked", "it": "Collegati"},
    "th.contrasts": {"en": "Contrasts", "it": "Contrasti"},
    "s5.title": {"en": "5. The article body, by matched sections", "it": "5. Il corpo della voce, per sezioni abbinate"},
    "s5.note": {
        "en": "Sections that deal with the same topic are compared; then the facts of every pair of languages, over the whole article. A high number of linked facts with no "
              "contrasts often indicates a translation.",
        "it": "Si confrontano le sezioni che trattano lo stesso argomento; poi i fatti di ogni coppia di lingue, su tutta la voce. Un numero alto di fatti collegati "
              "senza contrasti indica spesso una traduzione."},

    "s5.coverage": {"en": "Share of the text of each version that lies in compared sections: {items}.",
                    "it": "Parte del testo di ogni versione che sta in sezioni confrontate: {items}."},
    "s5.extra": {"en": "Sections with no match in {pivot}, compared between other languages: {n}",
                 "it": "Sezioni senza corrispondenza in {pivot}, confrontate tra altre lingue: {n}"},
    "s5.incomplete": {"en": "Incomplete: the spending cap was reached before {n} section pairs could be compared. A new "
                            "analysis continues from here.",
                      "it": "Incompleto: il tetto di spesa è stato raggiunto prima di confrontare {n} coppie di sezioni. "
                            "Una nuova analisi riprende da qui."},
    "s5.whole_incomplete": {"en": "Incomplete: the spending cap was reached before all pairs of languages could be compared over the whole article "
                                  "({n} requests of {tot} not made). A new analysis continues from here.",
                            "it": "Incompleto: il tetto di spesa è stato raggiunto prima di confrontare tutte le coppie di lingue sull'intera voce "
                                  "({n} richieste su {tot} non fatte). Una nuova analisi riprende da qui."},
    "s5.none": {"en": "No section of the body was compared, because none matched. This does not mean that the versions agree.",
                "it": "Nessuna sezione del corpo è stata confrontata, perché nessuna corrispondeva. Non vuol dire che le "
                      "versioni concordino."},

    # -- 6. over time --------------------------------------------------------
    "th.when": {"en": "When", "it": "Quando"},
    "th.edits": {"en": "Edits", "it": "Modifiche"},
    "th.net": {"en": "Net, bytes", "it": "Netto, byte"},
    "th.churn": {"en": "Churn", "it": "Movimento"},
    "th.editors": {"en": "Editors", "it": "Autori"},
    "s6.list": {"en": "List of the {n} interventions", "it": "Elenco dei {n} interventi"},
    "s6.lang": {"en": "{lang}: {revs} from {first} to {last}, {n}",
                "it": "{lang}: {revs} dal {first} al {last}, {n}"},
    "s6.detail": {
        "en": "References {r0} → {r1} · tables {t0} → {t1} · characters {c0} → {c1} · <a href=\"{url}\">diff on Wikipedia</a>",
        "it": "Note {r0} → {r1} · tabelle {t0} → {t1} · caratteri {c0} → {c1} · <a href=\"{url}\">diff su Wikipedia</a>"},
    "s6.table_mod": {"en": "Table in {section}: rows {r0} → {r1}, {n} cells changed.",
                     "it": "Tabella in {section}: righe {r0} → {r1}, {n} celle cambiate."},
    "s6.table_other": {"en": "Table in {section}: {kind}.", "it": "Tabella in {section} {kind}."},
    "th.row": {"en": "Row", "it": "Riga"},
    "th.before": {"en": "Before", "it": "Prima"},
    "th.after": {"en": "After", "it": "Dopo"},
    "s6.removed": {"en": "Sentences removed: {n}", "it": "Frasi tolte: {n}"},
    "s6.added": {"en": "Sentences added: {n}", "it": "Frasi aggiunte: {n}"},
    "s6.rewritten": {"en": "Sentences rewritten: {n}", "it": "Frasi riscritte: {n}"},
    "s6.intervention": {"en": "Intervention of {span}: {edits}, {actors}",
                        "it": "Intervento del {span}: {edits}, {actors}"},
    "s6.title": {"en": "6. Over time", "it": "6. Nel tempo"},
    "s6.note": {
        "en": "Edits close in time are grouped into one intervention. IP addresses are shown as ranges. "
              "An intervention is not a judgement on whoever made it: it is the point in the history where to look.",
        "it": "Le modifiche vicine sono unite in un intervento. Gli indirizzi IP sono mostrati per intervallo. "
              "Un intervento non è un giudizio su chi l'ha fatto: è il punto della cronologia in cui guardare."},

    # -- 7. limits -----------------------------------------------------------
    "s7.title": {"en": "7. What the tool has not verified", "it": "7. Cosa lo strumento non ha verificato"},
    "lim.sources": {
        "en": "No claim has been checked against the sources: the tool compares the versions of Wikipedia with "
              "one another, not with the world.",
        "it": "Nessuna affermazione è stata controllata sulle fonti: lo strumento confronta le versioni di Wikipedia "
              "tra loro, non con il mondo."},
    "lim.model": {
        "en": "The facts and the relation judgements come from a language model and have not been reviewed by a "
              "person, except where stated. The quotations are not written by the model: the program takes them from "
              "the wikitext of the cited revision, without footnotes and markup. Some templates (conversions, symbols, "
              "pronunciations) are simplified or left out, so a few words may differ from the page: follow the link.",
        "it": "I fatti e i giudizi di relazione vengono da un modello linguistico e non sono stati rivisti da una "
              "persona, salvo dove indicato. Le citazioni non le scrive il modello: il programma le prende dal "
              "wikitesto della revisione indicata, senza note e marcatori. Alcuni template (conversioni, simboli, "
              "pronunce) sono semplificati o tolti, quindi qualche parola può differire dalla pagina: segui il link."},
    "mode.pairwise": {"en": "the judge assesses every candidate", "it": "il giudice valuta ogni candidato"},
    "mode.best": {"en": "the judge picks a single candidate per fact",
                  "it": "il giudice sceglie un solo candidato per fatto"},
    "mode.best_body": {
        "en": "the judge picks a single candidate per fact, so a contrast may stay hidden behind an agreeing candidate",
        "it": "il giudice sceglie un solo candidato per fatto, quindi un contrasto può restare nascosto dietro un "
              "candidato concorde"},
    "lim.lead": {
        "en": "Lead: model {model}, {mode}; each fact is compared with the {k} most similar facts of the other "
              "language, so a fact that is present but worded very differently may appear as “only in one language”.",
        "it": "Incipit: modello {model}, {mode}; ogni fatto è confrontato con i {k} più simili dell'altra lingua, "
              "quindi un fatto presente ma formulato in modo molto diverso può risultare «solo in una lingua»."},
    "lim.body": {
        "en": "Body: only the sections matched between {pivot} and each other language were compared; the other "
              "language pairs were not compared. Judgement: {mode}.",
        "it": "Corpo: confrontate solo le sezioni abbinate tra {pivot} e ciascuna altra lingua; le altre coppie di "
              "lingue non sono confrontate. Giudizio: {mode}."},
    "lim.body_whole": {
        "en": "Body: the matched sections were compared, then the facts of every pair of languages over the whole article. For each fact "
              "only the most similar ones of the other version are judged, so contrasts worded very differently can be missed. Judgement: {mode}.",
        "it": "Corpo: confrontate le sezioni abbinate, poi i fatti di ogni coppia di lingue su tutta la voce. Per ogni fatto si giudicano "
              "solo i più simili dell'altra versione, quindi contrasti espressi in modo molto diverso possono sfuggire. Giudizio: {mode}."},
    "lim.body_lists": {
        "en": "Body: the matched sections were compared, then the facts of every pair of languages over the whole article: once as whole "
              "lists, looking only for contrasts (rows of tables excluded), once fact by fact with the most similar ones. Contrasts can still be missed. Judgement: {mode}.",
        "it": "Corpo: confrontate le sezioni abbinate, poi i fatti di ogni coppia di lingue su tutta la voce: una volta come elenchi interi, "
              "cercando solo i contrasti (escluse le righe delle tabelle), una volta fatto per fatto con i più simili. Qualche contrasto può ancora sfuggire. Giudizio: {mode}."},
    "lim.body_all": {
        "en": "Body: the sections matched between {pivot} and each other language were compared; a section with no "
              "match in {pivot} was compared with the most similar section of one other language, not of all. Judgement: {mode}.",
        "it": "Corpo: confrontate le sezioni abbinate tra {pivot} e ciascuna altra lingua; una sezione senza "
              "corrispondenza in {pivot} è confrontata con la più simile di un'altra lingua, non di tutte. Giudizio: {mode}."},
    "lim.no_body": {"en": "The article body was not compared: this page covers structure and lead.",
                    "it": "Il corpo della voce non è stato confrontato: questa pagina copre struttura e incipit."},
    "lim.no_history": {"en": "The edit history was not analysed.", "it": "La cronologia non è stata analizzata."},
    "lim.history_only": {"en": "Edit history analysed only for: {langs}.",
                         "it": "Cronologia analizzata solo per: {langs}."},
    "lim.missing": {"en": "Languages without the article: {langs}.", "it": "Lingue senza la voce: {langs}."},

    # -- 8. data -------------------------------------------------------------
    "s8.title": {"en": "8. Data", "it": "8. Dati"},
    "s8.text": {"en": "Everything this page shows comes from these files, which can be reused: {files}.",
                "it": "Tutto ciò che questa pagina mostra viene da questi file, riutilizzabili: {files}."},

    # -- index page ----------------------------------------------------------
    "idx.kicker": {"en": "Comparison across languages and over time", "it": "Confronto tra lingue e nel tempo"},
    "idx.lede": {
        "en": "The same Wikipedia article, read in several languages and along its history. CaleidoWiki does not "
              "make the Wikipedias uniform: it shows what all of them say, what only one says, where they give "
              "different values and when a sentence changed.",
        "it": "La stessa voce di Wikipedia, letta in più lingue e lungo la sua storia. CaleidoWiki non uniforma le "
              "Wikipedie: mostra che cosa dicono tutte, che cosa dice una sola, dove danno valori diversi e quando "
              "una frase è cambiata."},
    "idx.note": {
        "en": "For scholars and editors. The tool does not edit Wikipedia and does not write text to paste into it. "
              "Every claim carries the original sentence and the link to the revision; the judgement stays with the reader.",
        "it": "Per studiosi ed editor. Lo strumento non modifica Wikipedia e non scrive testo da incollare. "
              "Ogni affermazione porta la frase originale e il link alla revisione; il giudizio resta a chi legge."},
    "precision": {
        "en": "<b>Expect false alarms, and missed contrasts.</b> In the last check (23 December 2026, one article never used before) 15 of 16 contrast "
              "cards were real, and the tool found 18 of 24 contrasts noted beforehand, 4 of them only among the doubtful ones. Analyses made "
              "with earlier versions miss more, and about a fifth to a third of their cards were false. The checks were made by an "
              "AI model, not by a person. Read the two sentences before relying on a card.",
        "it": "<b>Ci sono falsi allarmi, e contrasti che sfuggono.</b> Nell'ultimo controllo (23 dicembre 2026, una voce mai usata prima) 15 schede di "
              "contrasto su 16 erano vere, e lo strumento ha trovato 18 di 24 contrasti annotati prima, 4 dei quali solo tra i dubbi. Le analisi "
              "fatte con versioni precedenti ne perdono di più, e tra un quinto e un terzo delle loro schede era falso. I controlli sono stati "
              "fatti da un modello di IA, non da una persona. Leggi le due frasi prima di fidarti di una scheda."},
    "idx.no_body": {"en": "body not compared", "it": "corpo non confrontato"},
    "issue.report": {"en": "Report an error in this card", "it": "Segnala un errore in questa scheda"},
    "issue.report_missing": {"en": "Report a contrast that is missing, or another error on this page",
                             "it": "Segnala un contrasto che manca, o un altro errore in questa pagina"},
    "issue.missing": {"en": "missing contrast or other error", "it": "contrasto mancante o altro errore"},
    "issue.what_card": {
        "en": "What is wrong? Keep the lines that apply:\n- the two sentences do not contradict each other\n"
              "- they speak of different things\n- a fact was extracted wrongly\n- a quotation is wrong\n- other:",
        "it": "Che cosa non va? Tieni le righe giuste:\n- le due frasi non si contraddicono\n"
              "- parlano di cose diverse\n- un fatto è estratto male\n- una citazione è sbagliata\n- altro:"},
    "issue.what_missing": {"en": "What is missing or wrong? Languages, section and the two sentences, if you can:",
                           "it": "Che cosa manca o è sbagliato? Lingue, sezione e le due frasi, se puoi:"},
    "issue.where": {"en": "(This report is public and carries your GitHub name. Please leave the lines below.)",
                    "it": "(Questa segnalazione è pubblica e porta il tuo nome GitHub. Lascia le righe qui sotto.)"},
    "idx.articles": {"en": "Analysed articles", "it": "Voci analizzate"},
    "th.article": {"en": "Article", "it": "Voce"},
    "th.perspectives": {"en": "Perspectives", "it": "Prospettive"},
    "th.interventions": {"en": "Interventions over time", "it": "Interventi nel tempo"},
    "idx.howto": {"en": "How to read a page", "it": "Come leggere una pagina"},
    "idx.howto.structure": {
        "en": "<b>Structure</b>: how long the article is in each language and which sections exist only in some of them.",
        "it": "<b>Struttura</b>: quanto è lunga la voce in ogni lingua e quali sezioni esistono solo in alcune."},
    "idx.howto.contrasts": {
        "en": "<b>Verifiable contrasts</b>: same aspect, incompatible values in a date, a number, a place, a name. "
              "With the sentences side by side.",
        "it": "<b>Contrasti verificabili</b>: stesso aspetto, valori incompatibili in una data, un numero, un luogo, "
              "un nome. Con le frasi a confronto."},
    "idx.howto.perspective": {"en": "<b>Perspectives</b>: different readings that cannot be reduced to a single datum.",
                              "it": "<b>Prospettive</b>: letture diverse che non si riducono a un dato."},
    "idx.howto.history": {
        "en": "<b>Over time</b>: the interventions on the article, with what was removed, added or rewritten.",
        "it": "<b>Nel tempo</b>: gli interventi sulla voce, con ciò che è stato tolto, aggiunto o riscritto."},
    "idx.howto.limits": {"en": "<b>Limits</b>: what the tool has not verified. Every page has this section.",
                         "it": "<b>Limiti</b>: che cosa lo strumento non ha verificato. C'è in ogni pagina."},
    "idx.footer": {
        "en": "CaleidoWiki, free software (AGPL-3.0). Wikipedia texts licensed CC BY-SA 4.0. Generated on {date}.",
        "it": "CaleidoWiki, software libero (AGPL-3.0). Testi di Wikipedia in licenza CC BY-SA 4.0. Generato il {date}."},

    # -- web page ------------------------------------------------------------
    "web.msg.queued": {"en": "Analysis queued.", "it": "Analisi messa in coda."},
    "web.msg.bad_ref": {
        "en": "The article was not recognised. Paste the address of a Wikipedia page, for example "
              "https://en.wikipedia.org/wiki/Battle_of_Caporetto.",
        "it": "Non ho riconosciuto la voce. Incolla l'indirizzo di una pagina di Wikipedia, per esempio "
              "https://it.wikipedia.org/wiki/Battaglia_di_Caporetto."},
    "web.msg.bad_langs": {
        "en": "Invalid list of languages: use codes separated by commas, for example en,it,fr.",
        "it": "Elenco di lingue non valido: servono codici separati da virgola, per esempio it,en,fr."},
    "web.msg.daily_cap": {
        "en": "Today's budget for new analyses is used up. New analyses resume tomorrow (UTC).",
        "it": "Il budget di oggi per nuove analisi è esaurito. Le nuove analisi riprendono domani (UTC)."},
    "web.msg.monthly_cap": {
        "en": "This month's budget for new analyses is used up. New analyses resume on the 1st of next month (UTC).",
        "it": "Il budget di questo mese per nuove analisi è esaurito. Le nuove analisi riprendono il 1° del mese "
              "prossimo (UTC)."},
    "web.msg.queue_full": {"en": "Too many analyses are already queued. Try again when they have finished.",
                           "it": "Ci sono già troppe analisi in coda. Riprova quando saranno finite."},
    "web.msg.duplicate": {"en": "This article is already queued or being analysed with the same languages.",
                          "it": "Questa voce è già in coda o in analisi con le stesse lingue."},
    "web.msg.rate_limited": {"en": "An analysis was queued a moment ago. Try again in a few seconds.",
                             "it": "Un'analisi è stata messa in coda poco fa. Riprova tra qualche secondo."},
    "web.msg.stopped": {"en": "Analysis stopped.", "it": "Analisi fermata."},
    "web.msg.stop_disabled": {"en": "Stopping analyses is not available on this instance.",
                              "it": "Su questa istanza non è possibile fermare le analisi."},
    "web.msg.bad_origin": {"en": "Request refused: it does not come from this page.",
                           "it": "Richiesta rifiutata: non arriva da questa pagina."},
    "web.closed.title": {"en": "New analyses are paused.", "it": "Nuove analisi sospese."},
    "web.closed.monthly_cap": {
        "en": "This month's budget for new analyses is used up. The articles already analysed remain readable "
              "below; new analyses resume on the 1st of next month (UTC).",
        "it": "Il budget di questo mese per nuove analisi è esaurito. Le voci già analizzate restano consultabili "
              "qui sotto; le nuove analisi riprendono il 1° del mese prossimo (UTC)."},
    "web.closed.daily_cap": {
        "en": "Today's budget for new analyses is used up. The articles already analysed remain readable below; "
              "new analyses resume tomorrow (UTC).",
        "it": "Il budget di oggi per nuove analisi è esaurito. Le voci già analizzate restano consultabili qui "
              "sotto; le nuove analisi riprendono domani (UTC)."},
    "web.about.title": {"en": "About.", "it": "Informazioni."},
    "web.about.text": {
        "en": "An analysis reads one Wikipedia article in several languages and over its recent history, and "
              "publishes the comparison as a page on this site. The comparison of facts uses a paid language model, "
              "within a fixed daily and monthly budget. The tool stores nothing about visitors: no cookies, no IP "
              "addresses. Only public Wikipedia text is sent to the model. The results are a diagnosis for the reader "
              "to verify, not a verdict.",
        "it": "Un'analisi legge una voce di Wikipedia in più lingue e lungo la sua storia recente, e pubblica il "
              "confronto come pagina di questo sito. Il confronto dei fatti usa un modello linguistico a pagamento, "
              "entro un budget fisso giornaliero e mensile. Lo strumento non conserva nulla sui visitatori: niente "
              "cookie, niente indirizzi IP. Al modello viene inviato solo testo pubblico di Wikipedia. I risultati "
              "sono una diagnosi da verificare, non un verdetto."},
    "web.source": {"en": "Source code", "it": "Codice sorgente"},
    "web.terms": {"en": "Terms of use of the hosting service", "it": "Condizioni d'uso del servizio di hosting"},
    "web.form.title": {"en": "Analyse an article", "it": "Analizza una voce"},
    "web.form.ref": {"en": "Address of the Wikipedia article", "it": "Indirizzo della voce su Wikipedia"},
    "web.form.placeholder": {"en": "https://en.wikipedia.org/wiki/Battle_of_Caporetto",
                             "it": "https://it.wikipedia.org/wiki/Battaglia_di_Caporetto"},
    "web.form.langs": {"en": "Languages to compare", "it": "Lingue da confrontare"},
    "web.form.max_usd": {"en": "Spending cap for this analysis, in US dollars",
                         "it": "Tetto di spesa per questa analisi, in dollari"},
    "web.form.help": {
        "en": "The analysis takes a few minutes. It compares the article in the languages listed and reconstructs "
              "the last two years of edit history in the language of the address and in English. An article that "
              "has already been analysed costs little or nothing if it has not changed.",
        "it": "L'analisi dura qualche minuto. Confronta la voce nelle lingue indicate e ricostruisce gli ultimi due anni "
              "di cronologia nella lingua dell'indirizzo e in inglese. Una voce già analizzata costa poco o nulla se "
              "non è cambiata."},
    "web.form.submit": {"en": "Analyse", "it": "Analizza"},
    "web.no_key": {
        "en": "No model key in this session (environment variable OPENROUTER_API_KEY): the analysis stops at "
              "structure, tables, lists and edit history, with no comparison of facts and no spending.",
        "it": "Nessuna chiave per il modello in questa sessione (variabile OPENROUTER_API_KEY): l'analisi si ferma a "
              "struttura, tabelle, elenchi e cronologia, senza confronto dei fatti e senza spesa."},
    "web.host_refused": {"en": "host not allowed", "it": "host non ammesso"},
    "web.not_found": {"en": "not found", "it": "non trovato"},
    # strings used by the page script
    "js.spend": {"en": "Spent today: {today} of {daily}. This month: {month}.",
                 "it": "Spesa di oggi: {today} su {daily}. Questo mese: {month}."},
    "js.spend_month": {"en": "Spent today: {today} of {daily}. This month: {month} of {monthly}.",
                       "it": "Spesa di oggi: {today} su {daily}. Questo mese: {month} su {monthly}."},
    "js.for": {"en": " for {s} s", "it": " da {s} s"},
    "js.job": {"en": "Languages {langs} · cap {cap} · spent {usd}", "it": "Lingue {langs} · tetto {cap} · spesi {usd}"},
    "js.step_ok": {"en": "done", "it": "fatto"},
    "js.step_failed": {"en": "failed", "it": "non riuscito"},
    "js.open": {"en": "Open the report", "it": "Apri il report"},
    "js.stop": {"en": "Stop", "it": "Ferma"},
    "state.queued": {"en": "queued", "it": "in coda"},
    "state.running": {"en": "running", "it": "in corso"},
    "state.done": {"en": "done", "it": "finita"},
    "state.failed": {"en": "finished with errors", "it": "finita con errori"},
    "state.stopped": {"en": "stopped", "it": "fermata"},
    # names of the steps printed by `caleidowiki run`, shown on the web page
    "step.structure": {"en": "structure", "it": "struttura"},
    "step.tables": {"en": "tables", "it": "tabelle"},
    "step.work lists": {"en": "work lists", "it": "elenchi di opere"},
    "step.lead": {"en": "lead", "it": "incipit"},
    "step.body": {"en": "body", "it": "corpo"},
    "step.publish": {"en": "publication (a poorer result does not replace the one online)",
                     "it": "pubblicazione (un risultato più povero non sostituisce quello online)"},
    "step.history": {"en": "history", "it": "cronologia"},
    "step.launch failed": {"en": "launch failed", "it": "avvio non riuscito"},
    "step.budget used up": {"en": "not started: budget used up", "it": "non avviata: budget esaurito"},
}


def t(key: str, ui: str = DEFAULT, /, **fmt) -> str:
    """The message `key` in the interface language `ui` (English if missing), with `fmt` filled in."""
    m = MESSAGES[key]
    s = m.get(norm(ui)) or m[DEFAULT]
    return s.format(**fmt) if fmt else s


def table(prefix: str, lang: str = DEFAULT) -> dict[str, str]:
    """All the messages whose key starts with `prefix`, without the prefix (for the page script)."""
    return {k[len(prefix):]: t(k, lang) for k in MESSAGES if k.startswith(prefix)}
