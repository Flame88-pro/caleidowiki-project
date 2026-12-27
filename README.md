# CaleidoWiki

*Italiano: [README.it.md](README.it.md)*

CaleidoWiki is an open, read-only tool that compares one Wikipedia article across its language versions and over time. It shows what every version says, what only one or two versions say, where versions give incompatible values, and when a sentence or a table changed in the page history.

It is meant for scholars and Wikipedia editors. It never edits Wikipedia and never produces text to paste into an article. The name comes from the kaleidoscope: the tool shows the facets of an article side by side and does not merge them into one.

## Why

On the Italian Wikipedia article "Conservazione (numismatica)" (coin grading, Wikidata [Q581730](https://www.wikidata.org/wiki/Q581730)), a series of unsourced edits made between 27 and 29 April 2024 changed the table that maps the American Sheldon grading scale to the European grades. Today the Italian table labels three consecutive rows with a higher American grade than the English, Spanish and French tables do, and a passage giving the share of detail preserved at each grade was replaced by vaguer wording.

CaleidoWiki finds this without being told where to look. The table comparison lists the cells that disagree with the English table; the history layer groups the ten edits into a single intervention and shows the table cells and sentences it changed, with a link to the diff on Wikipedia.

The tool has three aims, in this order:

1. **Contradictions between language versions**: a date, number, place, name or attribution given with two incompatible values.
2. **Rare facts**: information found in one or two languages only. A rare fact may be wrong, or it may be the perspective of one language community; it is highlighted, not normalised.
3. **Change over time**: on one language version, a reconstruction of how a piece of information changed, and whether it was removed, made vaguer or contradicted.

## What it does

The analysis is split into layers of increasing cost. Each layer answers some questions on its own.

| Layer | Command | Model | Output |
|---|---|---|---|
| Structure | `structure` | no | section tree of each language version; sections aligned across languages; sections with no counterpart |
| Tables | `tables` | no | tables compared cell by cell, also when rows and columns are swapped |
| Lists of works | `works` | no | titles and years in lists of works, compared across languages |
| Lead | `incipit` | yes | facts in the lead sections compared across languages: shared, rare, contradictions, differences of perspective, stated uncertainty |
| Body | `body` | yes | the same, section by section, for sections aligned with a reference language; each lead is also compared with the body of the other version |
| History | `history` | optional | the revisions of one language version grouped into interventions; for the largest ones, sections, references, table cells and sentences removed, added or rewritten |
| Report | `report` | no | one static HTML page per article, built from the layers above |

Each difference is labelled, never judged: shared by N languages; rare; omission (a section exists elsewhere but not here); verifiable contradiction; difference of perspective; stated uncertainty; degradation over time. The categories and the method are described in the [design document](docs/DESIGN.md).

## Principles

- **Read-only.** The tool diagnoses; it does not correct.
- **Every claim carries its source.** Each statement in the report quotes the original sentence, in its original language, with a link to the exact revision. A translated quotation does not count as a quotation.
- **"Reported in N languages", never "true".** Many versions are translations of one another; an error copied into six languages is still an error.
- **A difference is not an error.** No language is the reference for truth. When two versions disagree, the report shows both; it does not suggest which one is right, and possibly neither is.
- **The judgement stays with the reader.** The tool is an index, not a judge. It shows interventions, not people: IP addresses appear only as /16 ranges, and no sentence attributes an error to an editor.
- **Respect for Wikimedia.** Identifying User-Agent, few simultaneous requests, backing off on HTTP 429, caching by revision, and links back to Wikipedia.

## Use it online

A public instance runs on Wikimedia Toolforge: <https://caleidowiki.toolforge.org/>.

There, it is enough to paste the address of a Wikipedia article and wait: after a few minutes the report opens in the same page. No installation and no account are needed.

Each new analysis calls a paid language model for the lead and body layers, so the instance works within a monthly budget; when the budget is spent, new analyses are refused until the next month, while the articles already analysed stay readable. The tool stores nothing about visitors: only the article analyses and their reports are kept.

The same web page can also be run on one's own computer; see [Run it yourself](#run-it-yourself-for-developers).

## How well it works

Results so far are limited and should be read with their caveats. The numbers below come from a development set of six articles in nine languages (it, en, fr, de, es, ru, nl, pl, ja) and from a set of hand-made alterations; details and data are in [golden/README.md](golden/README.md) and in the [design document](docs/DESIGN.md).

**Agreement with a stronger model.** On 934 facts from the lead sections, annotated by Claude Opus 5.5, the pipeline links each fact to the same counterpart 83.2% of the time and gives the same relation 76.0% of the time; it finds all 8 contradictions in the reference annotations. It declares 14: those 8 and 6 real divergences the reference had not marked. These are development scores: the prompts were tuned on the same six articles.

**Human review.** A reviewer labelled 59 rows of a sample deliberately weighted towards contradictions and disagreements. Agreement with the reviewer was low for both the reference model (37%, Cohen's κ 0.19) and the pipeline (32%, κ 0.14), mostly on where "the same fact" ends and "a complementary fact" begins. The reference annotations are therefore not a reliable gold standard on that boundary, and the scores above measure agreement with a model, not correctness.

**Inserted alterations.** 44 alterations were written by hand into the real English and Italian leads of the six articles: changed dates, numbers, places and names, negated or reversed facts, and shifts of perspective (an opinion stated as fact, blame moved, loaded words). The tool flags 42 of the 44 (21 of 23 on the articles used to tune the prompts, 21 of 21 on the articles held out), with 2 new false alarms on unaltered sentences. Hand-made alterations are cleaner than real errors.

**Examples of what it reports**, all shown as differences between versions, not as errors:

- Coin grading: the shifted Italian table described above; the Spanish table is an exact copy of the English one; the Dutch table has "SUB (Superbe)" where the others have "SUP".
- Isaac Asimov: 90,000 letters and postcards in English and French, 9,000 in Spanish and Polish; *The Dark Ages* dated 1968 in English and French, 1970 in Spanish; the English lead says the robot ASIMO is named after Asimov, the Japanese body reports that Honda denies any connection.
- Bioethics: the term coined by Fritz Jahr in 1927 (Spanish) or by V. R. Potter in 1969 (Russian).
- Italian lira: minting years of the 1 lira coin given as 1951–2001 in English and 1951–1959 in Italian and French.

**A first check of published contrasts (22 December 2026).** All 29 contrast cards of three articles outside the development set (Battle of Caporetto, Sequin, Rossella Fiamingo) were compared with the cited revisions: 15 were real contrasts, 4 doubtful, 10 false. The check was made by an AI model (Claude Opus 5.6), not by a person, on the version of the tool that preceded the second check of contradictions. Most false ones paired two sentences about different events or quantities.

**A second check, on version 0.1 (23 December 2026).** Five articles never analysed before (Battle of Agnadello, Buonconsiglio Castle, Gianmarco Tamberi, Florin, Caterina Sforza), in Italian, English, French, German and Spanish. For three of them the contrasts were noted by reading the versions before opening the report. The first two articles showed that versions other than the pivot were not being compared with each other, and the program was changed: they are therefore development articles, and only the other three are a test.

| | Cards shown as contrasts | Real | Doubtful | False | Contrasts noted beforehand | Found |
|---|---|---|---|---|---|---|
| Agnadello, Buonconsiglio (development) | 13 | 9 | 3 | 1 | 21 | 10 |
| Tamberi, Florin, Caterina Sforza (test) | 47 | 25 | 12 | 10 | 7 (Tamberi only) | 2 |

Another 89 contrasts were set apart as "to check": most are false alarms, above all rows of sports results of different years, but at least four are real, which is why they are shown. Reading and judging were done by an AI model (Claude Opus 5.6), not by a person. Sections without a counterpart in the other versions have been read since then; the figures precede that change. On Florin, whose versions share almost no headings, the share of text compared went from 0-4% to 100% in three of the four versions, and the cards shown as contrasts from one to four.

**A third check, after a change aimed at missed contrasts (23 December 2026).** Tracing the missed contrasts showed that most facts had been extracted; the contrast was lost because the two facts were never paired, or because the judge called them "complementary". The facts of every pair of languages are now also read as whole lists (`docs/DESIGN.md`, "Body"). On the three articles annotated for the second check, used to develop the change, 25 of the 28 contrasts are now found (12 before). The test is an article never used before, Catherine Cornaro, with 28 differences noted by reading the five versions before the analysis; 24 were expected to be found, 4 had an evident explanation.

| Catherine Cornaro, five languages | Previous version | Now |
|---|---|---|
| Expected contrasts found, of 24 | 13 | 18 |
| of which only among the doubtful ones | 1 | 4 |
| Cards shown as contrasts | 14 | 16 |
| of which real | 12 | 15 |
| Doubtful contrasts, set apart | 12 | 32 (14 shown first) |

It is one article, judged by an AI model (Claude Opus 5.6) that also wrote the change. The price is a longer list of doubtful contrasts (since then grouped by question and moved to a separate page) and a higher cost (about 0.02-0.03 USD more for articles of this size). Missed: the cause of a death, the killers and the aim of a conspiracy, the parties behind a marriage plan, a date relative to a birthday, a residence that another version denies.

**Examples of false alarms:**

- Julian (emperor): "proclaimed by the soldiers in 360" against "emperor from 361" was flagged as a contradiction; they are two different events.
- Antonio Stradivari: the English article says he may have learnt his craft from Francesco Rugeri, the Italian one that he was apprenticed as a child to Francesco Pescaroli; the two statements concern different people and roles and were wrongly paired.
- Approximate values ("more than six weeks" against "six weeks") and initial against later estimates are still sometimes flagged.

**Not measured:** recall on real errors (only inserted alterations were measured); precision of the flags on contested articles (a review sheet exists but is not yet filled); the body layer beyond the three checks above: it has no reference annotations made by a person; languages outside the nine above; the quality of the "made vaguer" label in the history layer.

## Limits

- A fact marked absent in the lead layer means "not in the lead of the other version", not "the other version does not mention it".
- Many versions are translations of one another; agreement between them is not independent confirmation.
- An error copied into every language cannot be seen by comparing languages.
- The body layer compares aligned sections, then the facts of every pair of languages over the whole article. They are read once as whole lists, looking only for contrasts, and once fact by fact with the most similar ones. About a quarter of the contrasts noted by a careful reading was still missed in the last check.
- The second check of contradictions is made by the same model. It never removes a contrast: the doubtful ones are kept apart, with the reason. They are on a separate page, where a few real contrasts may be. On the report the reader chooses one language against all, or all against all (more complete, and noisier).
- Quotations are taken by the program from the wikitext of the cited revision; some templates (conversions, symbols, pronunciations) are simplified or left out, so a few words may differ from the page.
- Differences of perspective in wording and connotation are only partly covered, and the extraction step can neutralise loaded wording.
- Table comparison works for tables of codes and numbers, not for free text, and does not handle merged cells.
- The history layer uses a fixed time window to group edits; on very busy articles this can merge unrelated edits.
- Grouping of contradictions by topic sometimes places different contradictions under a misleading heading.

## Documentation

- [docs/DESIGN.md](docs/DESIGN.md) — purpose, principles, categories of difference, architecture, method, related work, evaluation, models and costs, the report, infrastructure and roadmap, limitations and open questions ([Italiano](docs/DESIGN.it.md)).
- [docs/REFERENCES.md](docs/REFERENCES.md) — related tools and papers.
- [docs/TOOLFORGE.md](docs/TOOLFORGE.md) — deployment and operation of the public instance on Wikimedia Toolforge.
- [golden/README.md](golden/README.md) — evaluation data and how to reproduce the scores.

## Run it yourself (for developers)

The sections below are for running the code on one's own computer or server: from the command line, as a local web page, or as a hosted instance.

### Requirements and installation

Requires Python 3.10 or later.

```bash
git clone https://github.com/Flame88-pro/caleidowiki-project
cd caleidowiki-project
pip install -e .[embed,dev]
```

The `embed` extra installs sentence-transformers for the multilingual LaBSE model, which runs locally on the CPU. The model layers need it; the structure and history layers use it when present.

These commands need no model and no API key:

```bash
caleidowiki structure Q581730 --out data
caleidowiki tables Q581730 --out data
caleidowiki history Q581730 --lang it --since 2024-04-01 --until 2024-05-31 --out data
caleidowiki report --out site
```

Open `site/index.html` in a browser.

An article can be given as a Wikidata id (`Q581730`), a Wikipedia URL (`https://it.wikipedia.org/wiki/Bioetica`) or `lang:Title` (`it:Battaglia_di_Flondar`).

To run every layer at once and build the report:

```bash
export OPENROUTER_API_KEY=...        # optional; without it only the layers without a model run
caleidowiki run it:Lira_italiana --langs it,en,fr,de,es --max-usd 0.40
```

### The local web page

```bash
caleidowiki serve --open
```

This starts a web page on this computer only (`http://127.0.0.1:8765/`). Paste the address of a Wikipedia article, choose the languages and a spending cap, and press the button; after a few minutes the report opens from the same page. The page runs the same chain as `caleidowiki run`, one analysis at a time, in a separate process that can be stopped. It shows what has been spent today and this month.

| Option | Default | Meaning |
|---|---|---|
| `--max-usd` | 0.50 | spending cap for each analysis, in US dollars |
| `--daily-usd` | 3.00 | spending cap per day; when it is reached, new analyses are refused until the next day |
| `--monthly-usd` | none | spending cap per month; when it is reached, new analyses are refused until the next month |
| `--host`, `--port` | 127.0.0.1, 8765 | listening address |
| `--data`, `--site` | `data`, `site` | folders for the layer outputs and for the HTML pages |

The history is analysed in the language of the pasted address and in English, over the last two years. Requests from other origins are refused, and only files inside the site folder are served. Without an API key the page runs the layers that need no model.

The same page is available as a WSGI application, `caleidowiki.wsgi:app`, for a hosted instance; it is configured through the environment variables listed below. Deployment on Toolforge is described in [docs/TOOLFORGE.md](docs/TOOLFORGE.md).

### Commands

Every command accepts `--help`. The global option `--cache PATH` (before the command name) sets the SQLite cache file; the default is `cache/caleidowiki.sqlite`. Commands that take `--langs` default to `it,en,fr,de,es,ru,nl,pl,ja`; `--pivot` (default `en`) is the reference language for printing and for the body comparison, and is replaced by the first available language when the article does not exist in it. With `--out DIR`, results are written to `DIR/<Wikidata id>/` as JSON and plain text.

| Command | What it does | Main options |
|---|---|---|
| `fetch REF` | Downloads the current wikitext of the article in each language (via Wikidata and the Action API) and caches it by revision. | `--langs`, `--out` (one `.wiki` file per language and `manifest.json`) |
| `structure REF` | Section tree per language with sizes, links (resolved to Wikidata ids), tables, lists, references and images; aligns the content sections of every pair of languages and lists sections without a counterpart. | `--pivot`, `--depth` (printed levels, default 2), `--threshold` (default 0.4), `--alignment-db`, `--no-embed`, `--no-content` |
| `tables REF` | Compares tables cell by cell, without a model. Each cell becomes a set of codes and numbers (ranges expanded); columns are matched by the codes they contain, not by their headers; rows by agreeing cells. Disagreeing cells and spelling variants are listed separately. Works for tables of codes and numbers, not for free text. | `--langs`, `--pivot` |
| `works REF` | Compares lists of works by title and year, without a model. Titles are matched when they coincide; two languages with no year in common for the same title are a contradiction. Award and adaptation years are kept apart from publication years. | `--langs`, `--pivot` |
| `incipit REF` | Lead layer. A model extracts atomic facts in English from the lead of each language, citing sentence numbers; the code rebuilds the quotation from the cited sentences. Candidate pairs are retrieved with LaBSE, then the model judges each pair (same, more specific, complementary, contradiction, perspective, none) and checks the contradictions a second time against the original sentences (`--no-verify` skips this). | `--model`, `--provider`, `--judge-model`, `--judge-mode` (`pairwise` default, or `best`), `--k` (3), `--min-sim` (0.35), `--workers` (6), `--max-usd` (0.30) |
| `body REF` | Body layer: the same extraction and judgement, restricted to section pairs aligned between the pivot and each other language, plus the sections the pivot lacks, compared between two other languages; then the facts of every pair of languages over the whole article. Longest sections first: when the cap is reached, what has been compared is kept. Tables are read as rows of "header: cell" text. Each lead is also compared with the whole body of the other version. | `--model`, `--provider`, `--judge-mode`, `--threshold`, `--workers`, `--max-usd` (0.50) |
| `history REF` | Lists the revisions of one language version and groups edits closer than a time window into interventions: dates, number of edits, authors (IPs as ranges), net change and total movement in bytes, reverts. For the largest interventions, compares the revision before and after: sections, references, table cells, sentences removed, added, moved and rewritten, with a link to the diff. With `--judge`, a model labels only the rewritten sentence pairs (made vaguer, contradicts, reworded). | `--lang` (default `it`), `--since`, `--until` (YYYY-MM-DD), `--window-hours` (36), `--top` (5), `--min-bytes` (200), `--judge`, `--max-usd` (0.20) |
| `report [REF ...]` | Builds one static HTML page per article found in the data folder, plus an index. Each page is a single file without external resources or scripts; the JSON files are copied to `site/data/`. Every page ends with a section listing what the tool did not verify. | `--data` (default `data`), `--out` (default `site`) |
| `run REF` | The whole chain on one article: structure, tables, works, lead and body (when a key is present), history, report. A failing step is reported and does not stop the others. The result replaces an analysis already in `--out` only if it covers at least as much (`--replace` forces it). | `--langs`, `--pivot`, `--max-usd` (0.50, the cap of the whole analysis: lead, body and history), `--record-spend`, `--no-model`, `--history-langs` (default `it,en`), `--since` (default: two years ago), `--workers`, `--out` (`data`), `--site` (`site`) |
| `serve` | The local web page described above. | see above |
| `golden ACTION` | Evaluation tools: `annotate`, `score`, `sample`, `human`, `inject`, `flags`. See [golden/README.md](golden/README.md). | |

Section alignment is better with the Wikimedia [Section Alignment dataset](https://analytics.wikimedia.org/published/datasets/one-off/section_alignment/) (one SQLite file per source wiki, several GB). `tools/reduce_alignment.py` reduces it to the languages in use; the result is read from `data/section_alignment/alignment.sqlite` or from `--alignment-db`. Without it, alignment relies on shared links, titles, position and LaBSE similarity of titles and section content.

### Environment variables

| Variable | Use |
|---|---|
| `OPENROUTER_API_KEY` | key for the model layers through OpenRouter (default provider) |
| `ANTHROPIC_API_KEY` | key for the Anthropic API, with `--provider anthropic` and `pip install -e .[llm]` |
| `CALEIDOWIKI_MODEL`, `CALEIDOWIKI_PROVIDER` | default model and provider for the model layers |
| `CALEIDOWIKI_GOLDEN_MODEL` | model used by `golden annotate` |
| `CALEIDOWIKI_CACHE` | path of the cache file |
| `CALEIDOWIKI_ALIGNMENT_DB` | path of the reduced Section Alignment dataset |
| `CALEIDOWIKI_CONTACT` | contact string in the User-Agent (default: the repository URL) |
| `CALEIDOWIKI_LANG` | language of the report and of the web page: English by default, `it` for Italian (same as `--lang it` on `report`, `run` and `serve`) |
| `CALEIDOWIKI_MONTHLY_USD` | hosted web application: spending cap per month, in US dollars; unset means no monthly cap |
| `CALEIDOWIKI_DAILY_USD` | hosted web application: spending cap per day, in US dollars |
| `CALEIDOWIKI_MAX_USD` | hosted web application: spending cap for each analysis, in US dollars |
| `CALEIDOWIKI_ALLOWED_HOSTS` | hosted web application: host names the application answers to (the `Host` header of the request) |
| `CALEIDOWIKI_DATA` | hosted web application: folder for the layer outputs |
| `CALEIDOWIKI_SITE` | hosted web application: folder for the HTML pages |
| `CALEIDOWIKI_MAX_QUEUE` | hosted web application: analyses queued or running at most (default 5) |
| `CALEIDOWIKI_MIN_INTERVAL` | hosted web application: seconds between two accepted submissions, for all visitors together (default 30) |
| `CALEIDOWIKI_ALLOW_STOP` | hosted web application: show the stop button (off by default when hosted) |
| `CALEIDOWIKI_REQUIRE_ORIGIN` | hosted web application: refuse form submissions that do not come from the page itself (on by default when hosted) |
| `CALEIDOWIKI_TERMS_URL` | hosted web application: address of the hosting service's terms of use, linked from the home page |
| `HF_HOME` | folder where the embedding model is downloaded (Hugging Face cache) |

The variables marked "hosted web application" are read by `caleidowiki.wsgi:app`. API keys are read only from the environment and are never written to a file.

### What it costs

The structure, tables, works, history (without `--judge`) and report layers call no model and cost nothing beyond Wikimedia API requests.

The lead and body layers call a language model through [OpenRouter](https://openrouter.ai/), with one's own API key; the default is Claude Haiku 5.5, and `--model` accepts other OpenRouter model ids. Every model answer is cached by model and prompt, and every page by revision, so rerunning an unchanged article costs nothing. Spending is printed at the end of each run.

Observed costs for a full `run`, lead and body included: about 0.04 USD for a short article in seven languages; 0.09 to 0.33 USD each for four articles of varied length (an athlete, an instrument maker, a battle, a war) in seven to nine languages; between 1 and 2 USD for a long biography (Isaac Asimov) in nine languages, almost all of it for the body layer. Each command stops before the model call that would exceed its `--max-usd` cap; near the cap, parallel requests wait for one another, so it can be exceeded by about one call. In `run`, `--max-usd` covers the whole analysis: lead, body and history. Calls whose answer is unusable, or that belong to a step that fails, are paid for and are counted.

### Tests

```bash
pip install -e .[dev]
python -m pytest tests
```

The tests cover the parts that need neither network nor model: text and sentence splitting, tables, lists of works, section alignment, validation of model answers, grouping, history, the review sheets and the web page. They use wikitext written for the tests, not Wikipedia text. They run on Python 3.10 and 3.12 on every push.

## Licence

GNU Affero General Public License v3.0 or later (see [LICENSE](LICENSE)). Quoted text in the reports comes from Wikipedia under CC BY-SA 4.0 and links back to its revision.

The project is developed with the help of AI coding assistants.
