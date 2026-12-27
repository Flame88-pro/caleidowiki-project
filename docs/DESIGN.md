*Italiano: [DESIGN.it.md](DESIGN.it.md)*

# CaleidoWiki — design

This document describes what CaleidoWiki does, how it does it, how well it works, and what it does not do. For installation and everyday use see the [README](../README.md). Sources cited here are listed in [REFERENCES.md](REFERENCES.md).

## Purpose

CaleidoWiki is a read-only tool that compares one Wikipedia article across its language versions and over time. It has three aims, in this order:

1. **Contradictions between language versions.** Where two versions give incompatible values for the same thing (a date, a number, a place, a name, whether something happened), the difference may point to false information in one of them, or in both.
2. **Rare or unique facts.** Facts found in only one or two languages. Such a fact may be wrong, or it may be the knowledge and perspective of one language community. The tool highlights these facts; it does not normalise the versions towards one another.
3. **Change over time.** On one language version, the reconstruction of how a piece of information changed, and possibly degraded, across revisions: when it entered, when it was removed or made vaguer, and in which group of edits.

**The motivating case.** On the Italian Wikipedia article "Conservazione (numismatica)" (coin grading, Wikidata [Q581730](https://www.wikidata.org/wiki/Q581730)), a series of unsourced edits on 27–29 April 2024 altered the table that maps the American Sheldon grading scale onto European grades, and replaced the percentage descriptions of several grades with vaguer wording. The change went unnoticed. CaleidoWiki finds both sides of the case without being told what to look for: the cells of the Italian table that disagree with the English, Spanish and French tables (aim 1), and the single intervention in the Italian history that introduced them (aim 3).

**Audience.** Scholars and Wikipedia editors: readers who can follow a source, read a diff and judge a claim. The tool does not simplify its output for a general audience, and it keeps the raw data one click away.

An error present in only one language is not invisible to the tool: it appears among the rare facts (aim 2). What the reader needs in that case are clues to evaluate it: whether the sentence has a source, when it entered the article, with which intervention, and what it replaced. Linking rare facts to their history is planned work (see *Infrastructure and roadmap*).

## Principles

1. **Read-only.** The tool never edits Wikipedia and never produces text meant to be pasted into an article. It diagnoses; it does not correct.
2. **Every claim carries its source sentence.** Each statement in the output comes with the original sentence, in the original language, and a link to the exact revision. A translated quotation does not count as a quotation.
3. **"Reported in N languages", never "true".** Many language versions are translations of one another. An error copied into six languages is still one error, not six confirmations.
4. **A difference is not an error.** The reader chooses the reference language; English is not the truth by default. When two versions disagree, it is possible that neither is right. The tool shows the disagreement and never says which side is correct.
5. **The judgment stays with the reader.** The tool is an index, not a judge. Its wording is descriptive ("en says / it says"), never evaluative ("wrong", "true").
6. **It shows interventions, not culprits.** In the history view, IP addresses are shown only as ranges (/16 for IPv4); registered account names appear only in the table of interventions, where they are needed to verify, never in a sentence that attributes an error.
7. **Respect for Wikimedia infrastructure.** An identifying User-Agent, few simultaneous requests, compliance with HTTP 429 responses, a cache keyed by revision, and links that send readers back to Wikipedia rather than replacing it.

## Categories of difference

The tool does not reduce a comparison to "same" or "different". It labels seven kinds of difference, and it labels without judging.

| # | Category | Example | Found by |
|---|---|---|---|
| 1 | Shared by N languages | Isaac Asimov born on 2 January 1920 (9 of 9 languages) | lead and body comparison |
| 2 | Rare: one or two languages | a section on the Restoration of state paganism present in the English article on Julian and absent in Italian | structure, lead, body |
| 3 | Omission: a topic has a section elsewhere but not here | the Italian Asimov article has no section on his popular history books, which other versions cover | structure (no model) |
| 4 | Verifiable contrast: two incompatible values in a checkable field | 90,000 letters (en, fr) versus 9,000 (es, pl) in the Asimov article | lead, body, tables, works |
| 5 | Divergence of perspective: same event, different voice, blame or judgment | "scholars agree it was man-made" versus "scholars have debated whether…" | lead, body |
| 6 | Stated uncertainty | "c. 1920", "331 or 332", an interval | lead extraction |
| 7 | Degradation over time: removed or made vaguer in a revision | "about 90% of the original detail is visible" replaced by "slightly better than the previous grade" | history |

Only categories 4 and 7 are cases in which the tool raises a question about content, and even then it does so by showing the sentences side by side.

**Contrast versus perspective.** A contrast (category 4) requires the same aspect (the same event or property) and incompatible values in a field that can be checked: date, number, place, name, attribution, participation, role, or occurrence (one version says something happened, the other that it did not). A perspective divergence (category 5) is the same aspect with no checkable value in conflict, but presented in clearly different lights: as fact versus as somebody's claim; with different intent, cause, blame or legitimacy; with loaded versus neutral wording. Two claims where one is more specific than the other ("Toronto" versus "a district of Toronto"), or where each adds compatible information, are neither.

## Architecture

The tool is organised in layers of increasing cost. Each layer answers some questions on its own, and the cheaper layers run without any language model.

| Layer | Command | Model | Output |
|---|---|---|---|
| Fetch | `fetch` | no | raw wikitext of one article in N languages, found through Wikidata sitelinks |
| 0. Structure | `structure` | no | section tree per language, sections aligned across languages, sections with no counterpart |
| Tables | `tables` | no | tables compared cell by cell across languages |
| Works | `works` | no | lists of works compared by title and year |
| 1. Lead | `incipit` | small model | facts of the lead sections compared across languages |
| 2. Body | `body` | small model | facts compared within aligned sections; lead of each language compared with the body of the pivot, and vice versa |
| 3. History | `history` | optional | revision history grouped into interventions, with what changed in each |
| 4. Report | `report` | no | one static HTML page per article |

Supporting commands:

- `run` executes the whole chain on one article with a single spending cap: structure, tables, works, lead, body, history (by default Italian and English, last two years) and the report. Without an API key, or with `--no-model`, it runs only the layers that need no model. A step that fails is reported and does not stop the others.
- `serve` starts a local web page (see *Infrastructure and roadmap*).
- `golden` holds the evaluation tooling: reference annotation, scoring, human-review sheets, the injected-falsification test, and precision sheets (see *Evaluation*).

An article can be given as a Wikidata id (`Q581730`), a Wikipedia URL, or `lang:Title`. The default language set is it, en, fr, de, es, ru, nl, pl, ja; any language with a Wikipedia can be requested. The default pivot (the language every other one is compared against in the body layer, and the language whose facts name the groups) is English.

**What each layer does.**

- *Structure.* From the raw wikitext: the section tree (lead plus headings of levels 2–6) with character counts, internal links resolved to Wikidata ids, tables, list items, references, images, external links and templates. Service sections (notes, bibliography, see also) are recognised per language and do not count as omissions. Sections are then aligned across all pairs of languages (see *Method notes*).
- *Lead.* The lead section of each language is cleaned into numbered sentences, facts are extracted, candidate matches are retrieved, pairs are judged, and facts are grouped into clusters across languages: a cluster in three or more languages is "shared", in one or two "rare". Contradictions are grouped by topic, so that the report shows, for each topic, the value given by each language with its sentence.
- *Body.* The same pipeline, but only inside pairs of sections aligned with the pivot. A section with no counterpart in the pivot is then compared with the most similar section of one other language, so that what the pivot does not cover is not lost; sections with no counterpart anywhere are read last, budget permitting, and take part only in the whole-article comparison. That comparison has two parts. First the facts of two versions, without the rows of tables, are read as whole lists (60 facts of one version against all those of the other), with one question only: what would a reader of both notice as a disagreement? Then each fact is judged against the most similar ones, as elsewhere. The first part exists because tracing the contrasts missed by the second showed two causes: pairs never proposed, since the sentences share few words ("took part in two Games" and "11th in Paris"), and pairs proposed but labelled "complementary" when the judge could choose among six relations. After the second check, the doubtful contrasts are ranked by comparing them with each other. Nothing is deleted. Two versions can match the same pivot section and still differ on something the pivot does not say, or say it under headings that do not correspond; so the facts of every pair of languages are finally compared over the whole article, except the pairs already judged. Extraction is not repeated: only the judgement is paid. The longest sections come first, and what has been compared when the cap is reached is kept. Tables inside a section are turned into text rows ("header: cell; …") so that their content can be extracted as facts. In addition, the lead of each language is compared with the whole body of the pivot and the pivot's lead with the body of each language, because a lead often summarises what another version says only in its body.
- *Tables.* Tables are compared as tables, without a model (see *Method notes*).
- *Works.* List items with an italic title and a year are collected across the whole article and matched across languages by normalised title. Years of awards and of adaptations are kept apart from publication years using the section heading.
- *History.* Revisions are read from the MediaWiki Action API and grouped into interventions. The heaviest interventions are examined in detail by comparing the revision before with the last revision of the intervention (see *Method notes*).
- *Report.* Static pages built from the JSON files of the other layers (see *The report*).

**Caching.** Wikitext is cached by revision; a past revision is immutable and is downloaded once. Every model answer is cached by model and prompt, so reruns are free and reproducible. Embedding vectors are cached too.

## Method notes

**Raw wikitext.** All layers work on the raw wikitext obtained through the Action API, never on plain-text extracts or rendered pages. Plain-text extracts drop tables, and in the motivating case the altered content is a table. Nothing is truncated silently, and every language that fails is declared in the output.

**Lead text.** Before extraction, references, files and categories are removed; the Italian `{{Bio}}` template is rendered as a sentence (otherwise the Italian lead loses name, dates and places); inline templates keep their positional value (dates, numbers, `{{lang}}`); infoboxes and notices are dropped. Sentence splitting knows abbreviations that do not end a sentence in several languages (initials, "a.C.", "J.-C.", German ordinals).

**Facts in English, quotes in the original.** A model extracts atomic facts from one language at a time. Each fact is written in English, which serves as a working (pivot) language so that the later comparison is monolingual, and carries a type (date, number, place, name, attribution, work, role, event, property) and a flag for uncertainty stated in the text. The model returns only the numbers of the sentences a fact comes from; the program then rebuilds the quotation from those sentences. The quotation is therefore never written by the model and can be checked against the linked revision. This also keeps model output short. The extraction instructions require the article subject to be named in each fact, numbers and names to be copied as written, and ambiguity in the text to be preserved rather than resolved. The article text is declared as data, not instructions.

**Retrieval, then pairwise judgment.** The model is never asked to align all facts of two articles at once; that approach does not scale and produces false groupings. Instead:

1. Each English fact is embedded with LaBSE, a multilingual sentence-embedding model run locally on CPU.
2. For each fact, the three most similar facts of the other language (cosine at least 0.35) become candidates. Similarity is corrected for *hubness*: facts that mention the article subject or very common entities tend to be near everything, so half of each candidate's mean similarity to all facts is subtracted before ranking.
3. A small model judges each (fact, candidate) pair separately, in batches. It sees only a handful of facts at a time.

**Relations.** The judge assigns one of seven relations, based on the scheme of CLAW-4L (see *Related work*) and extended:

| Relation | Meaning |
|---|---|
| `same` | same information, same specificity |
| `a_more_specific`, `b_more_specific` | same aspect, one is strictly more precise; compatible |
| `complementary` | same aspect, different compatible information |
| `contradiction` | same aspect, incompatible content; requires a field and the two values |
| `perspective` | same aspect, no checkable value in conflict, different voice, intent, blame or judgment; requires the words that carry the difference |
| `none` | no candidate is about the same aspect |

Rules enforced by code after the model answers: a contradiction without a field and two values is downgraded to `complementary`; a contradiction whose field is not one of date, number, place, name, attribution, participation, role or occurrence becomes `perspective`; a contradiction on a number or date whose two values contain the same numbers ("more than 500" / "almost 500") is downgraded to `complementary`. The judge is instructed not to flatten differences: before answering `same` it must look for a detail that one claim has and the other lacks. Approximate or alternative values that can both be true are not contradictions.

**Section alignment.** Sections are aligned for every pair of languages by combining signals: (1) the Wikimedia Section Alignment dataset, when available locally (a reduced copy covering the Italian and English sources); (2) Jaccard overlap of the sections' links expressed as Wikidata ids; (3) identical titles after normalisation, or a shared token of at least five characters; (4) LaBSE similarity of section titles, with the article subject's name removed from titles before embedding; (5) centred LaBSE similarity of the first sentences of each section, which aligns sections whose titles differ entirely. A "container" level-2 section with little text of its own is replaced by its level-3 subsections. Alignment is not one-to-one: each section keeps its best match above threshold in each direction, because one English section may cover what Italian splits into three.

**Tables as tables.** Turning table rows into facts does not work well: a row is a fact with two keys, and a model judging one candidate at a time can see a compatible row where the meaningful comparison is across a whole column. The `tables` command compares tables mechanically. Each cell becomes a set of codes (an abbreviation such as "SPL", codes with numbers such as "XF-40", expanded ranges such as "VF-20 to VF-35"); columns of two tables are matched by the overlap of the codes they contain, ignoring headers (which differ by language or are flags); rows are matched by the number of agreeing cells; the transposed table is also tried. Disagreeing cells are split into "different" and "spelling variants". This works for tables of codes and numbers, not for tables of free text.

**Works by title and year.** Lists of works are matched by normalised title; a contrast is reported when two languages share no year for the same title. The row is shown, so a translation year or a new edition can be recognised by the reader.

**History grouped into interventions.** Consecutive revisions less than 36 hours apart (configurable) form one intervention. For each intervention the tool reports dates, number of edits, authors, net size change and *movement* (the sum of absolute changes of each edit: an intervention that removes and re-adds has a small net change but large movement), and revert tags. IP addresses are shown as /16 ranges (IPv4) or the first three groups (IPv6); temporary accounts are shown as such. For the heaviest interventions the tool compares the revision before with the last one: sections removed, added and changed; references and images; tables cell by cell; sentences removed, added, moved (identical text elsewhere, not counted) and rewritten (a removed and an added sentence with LaBSE cosine at least 0.72), plus a link to the official diff. Optionally, the judge labels rewritten pairs: old more specific than new is "made vaguer", contradiction is "contradicts", same is "reworded".

**Spending cap.** Every command that calls a model has a cap in US dollars (`--max-usd`). The client stops before a call that would exceed it; answers already obtained stay in the cache. Near the cap, parallel requests wait for one another, so it can be exceeded by about one call. Every charged call is counted, including those of a step that fails. The cost is the amount actually charged, read from the provider's response.

**One card for one question.** The comparison works on pairs of languages, so with nine versions there are 36 of them and the same disagreement returns many times in other words. A last step reads the list of contrasts (label and values only, 50 at a time) and puts together those that one look-up would settle, with the question they ask. On the article with most contrasts, 45 sure and 127 doubtful cards became 36 and 37 questions. A question is doubtful only if all its contrasts are. The doubtful questions go to a page of their own, `<QID>-doubts.html`. A contrast the model does not place keeps its own card, and the grouping (`questions.json`) carries a fingerprint of the contrasts, so that it is ignored if they change. `caleidowiki group` runs this step alone.

**The problem in a sentence.** For each trusted question the model then reads the original sentences of every version and sums up who says what, in Italian and English. If it finds that no two versions are incompatible, the question joins the doubtful ones. Questions that turn out to have one cause (the mother and the father of a person, denied for the same reason) become one.

**One language against all, or all against all.** The analysis always compares every pair of languages, once. The reader chooses on the page where to look from. With one language, only the contradictions that language takes part in are shown, with their sentences, and the others wait under a box to tick; with "all against all" every contrast is listed, sentences closed. A comparison made from one language alone would be cheaper but blind to what that language does not say: on eleven articles, English alone takes part in about 6 contrasts out of 10. The choice changes nothing in the data and costs nothing; it is made with CSS, since the page has no scripts.

**Second check of contradictions.** Each contradiction is judged again with the two original sentences in view, asking what each value describes and whether both sentences can be true. The doubtful ones are not removed: the report keeps them apart, with the reason. For this tool a false alarm costs a reading, while a real contrast lost is a failure.

## Related work

CaleidoWiki builds on earlier tools and research. What follows states what each does, what CaleidoWiki reuses, and where it differs. Full references are in [REFERENCES.md](REFERENCES.md).

**Side-by-side comparison.**

- **Manypedia** (Massa & Scrinzi, WikiSym 2012; [paper](https://opensym.cs.fau.de/ws2012/p13wikisym2012.pdf)) showed two language versions side by side, the second machine-translated, with edit statistics and the most active editors, and introduced the notion of a *Linguistic Point of View*. It offered no fact-level highlighting and is no longer online: it depended on a free translation API and on third-party hosting, both gone. CaleidoWiki takes from it the idea of editor context and the lesson to avoid live translation and fragile external dependencies.
- **Omnipedia** (Bao, Hecht et al., [CHI 2012](https://brenthecht.com/papers/bhecht_CHI2012_omnipedia.pdf)) compared 25 languages through their outgoing links, showing shared and exclusive topics; its users sought out exclusive information. CaleidoWiki's use of links resolved to Wikidata ids for section alignment follows this idea.
- **Hecht & Gergle**, "The Tower of Babel Meets Web 2.0" ([CHI 2010](https://www.brenthecht.com/publications/bhecht_chi2010_towerofbabel.pdf)), found that most concepts exist in only one language edition and that shared articles describe concepts differently, refuting the assumption that English is a superset. This is the empirical basis for principles 3 and 4 and for treating rare facts as content to be shown, not gaps to be filled.

**Fact-level alignment across languages.**

- **InfoGap** (Samir et al., EMNLP 2024; [arXiv 2410.04282](https://arxiv.org/abs/2410.04282)) decomposes paragraphs into atomic facts, retrieves candidates with LaBSE inside adjacent paragraphs with a hubness correction, and asks a model a local yes/no question per fact. Its relation is binary (present or absent), and it was tested on biographies in two language pairs. **WikiGap** ([arXiv 2505.24195](https://arxiv.org/abs/2505.24195)) builds an interface on it, anchoring each foreign fact to the closest English sentence with a provenance card linking to the original. CaleidoWiki reuses the method (retrieval then local judgment, hubness correction, a three-way annotation protocol) in its own implementation, and the idea of linking each quotation to the exact sentence through a text fragment. It differs in judging contradictions and perspective, not only presence. One example in the WikiGap paper presents as enriching a "unique" fact that places a nineteenth-century person in the eighteenth century: rare does not mean true.
- **CLAW-4L** (Song et al., [EMNLP 2026](https://aclanthology.org/2026.emnlp-main.441.pdf)) extracts English claims from biographies, retrieves candidates with sentence embeddings, and classifies pairs into six relations: equal, more specific in either direction, complementary, contradiction, unrelated. An open 9B model performs close to a large proprietary model on its benchmark, whose contradictions are synthetic. CaleidoWiki adopts this relation scheme, adds `perspective`, and adds `occurrence` as a contradiction field for negated or reversed facts.
- **MultiWiki** (Gottschalk & Demidova, [arXiv 1905.08675](https://arxiv.org/abs/1905.08675), [arXiv 1702.00716](https://arxiv.org/abs/1702.00716)) aligned passages using translated terms, normalised temporal expressions and entities, and showed a timeline of similarity between two language versions. It is the only precedent that combines the language and time axes; its demo is no longer reachable.
- **Cross-lingual Section Alignment** (Wikimedia Research, [2022](https://meta.wikimedia.org/wiki/Research:Expanding_Wikipedia_articles_across_languages/Inter_language_approach/Section_Alignment_at_Large_Scale)) aligns level-2 section titles for 205 languages and publishes the alignments as a [downloadable dataset](https://analytics.wikimedia.org/published/datasets/one-off/section_alignment/). CaleidoWiki uses this dataset as its strongest alignment signal.
- **Chen**, "Convergence in Science, Divergence in Religion" ([arXiv 2608.21821](https://arxiv.org/abs/2608.21821)) measures framing divergence across 20 languages with article embeddings calibrated per language pair, and shows that baseline similarity varies widely between pairs. CaleidoWiki does not yet calibrate thresholds per language pair (see *Limitations and open questions*).
- **Wulczyn et al.**, "Growing Wikipedia Across Languages via Recommendation" ([WWW 2016](https://arxiv.org/abs/1604.03235)) works at the level of whole missing articles, a coarser granularity than CaleidoWiki's.

**History and attribution.**

- **WikiBlame** ([wikiblame.toolforge.org](https://wikiblame.toolforge.org/wikiblame.php)) finds the revision that added or removed a given string, by linear or binary search. It requires knowing the string in advance and has no notion of meaning.
- **XTools** ([API](https://xtools.wmcloud.org/api)) provides page statistics, top editors and authorship; **WikiWho** ([API](https://wikiwho-api.wmcloud.org/), Flöck & Acosta, WWW 2014) attributes every token of an article to the revision that introduced it and records the revisions that removed it. Neither recognises that a sentence was made vaguer: a rewording appears as tokens removed and added. CaleidoWiki's history layer currently works from revisions and its own parser; WikiWho, XTools and WikiBlame are candidate sources and "verify it yourself" links.
- **mwedittypes** ([Research:Wikipedia Edit Types](https://meta.wikimedia.org/wiki/Research:Wikipedia_Edit_Types)) produces a structured diff of wikitext by node type; **Wikidiff2** and the REST compare endpoint produce the diff editors know. CaleidoWiki links to the official diff as evidence.
- **Revert Risk** ([model card](https://meta.wikimedia.org/wiki/Machine_learning_models/Production/Language-agnostic_revert_risk); KDD 2023), the successor of ORES on Wikimedia's Lift Wing platform, estimates the probability that an edit will be reverted. It is trained on reverts, so subtle degradation that stays in the article, as in the motivating case, is outside its training distribution; its model card documents a bias against IP and new editors. If used, it is context, never a label.

**Where CaleidoWiki differs overall.** No existing tool recognises that information was made vaguer or attenuated between revisions; text diffs, structured diffs, token persistence and revert prediction exist, but not this. Applying the pairwise relation scheme across time instead of across languages (old claim more specific than new claim = made vaguer) is CaleidoWiki's specific contribution. It also distinguishes contradiction from perspective at the level of individual claims, which the literature treats either qualitatively or at the level of whole articles.

## Evaluation

All numbers in this section come from the files in `golden/` and are reproducible with `caleidowiki golden`. They describe a small development effort and should be read as such.

**Golden set.** Six articles in nine languages (it, en, fr, de, es, ru, nl, pl, ja): Conservazione (numismatica) / coin grading (Q581730), Isaac Asimov (Q34981), Agrippina the Elder (Q229413), Bioethics (Q194294), Julian the emperor (Q33941), Battle of Flondar (Q3636435, Italian and English only). Four of the six were chosen by people unaware of the project's hypotheses. The set covers a technical article, an ancient and a modern biography, a philosophical concept and a local military event.

The lead-layer facts were annotated by a strong model, Claude Opus 5.5 with medium reasoning, following the InfoGap protocol: for each fact of language A against language B, whether the information is in B's lead text, which extracted fact of B expresses it, and with which relation. Pairs en-it, en-de, en-ru and it-es in both directions (Flondar en-it only): 934 facts, 440 with a counterpart. Per article: `golden/<qid>/annotations.jsonl`, `review.tsv`, `scores.txt`.

Against these annotations, the current pipeline (Claude Haiku 5.5 as extractor and judge, pairwise judgment) finds the same counterpart for **83.2%** of facts and agrees on the relation for **76.0%** of matched pairs. It finds all **8 of 8** contradictions marked by the annotator. It declares 14 contradictions in the annotated directions: the 8 above plus 6 real divergences the annotator had not marked (Julian's reign dated from 355 or 360 against 361). Human review later rejected one of the contradictions marked by both the annotator and the pipeline (below). The judge tends to report more links than the annotator (spurious `complementary` pairs) and, less often, to call `same` what the annotator calls more specific.

These are **development scores**. The prompts were tuned on these six articles, and the extraction prompt still contains one example taken from one of them. They also measure agreement with a model, not with people.

**Human review.** A blind sample of 70 rows, limited to the languages the reviewer reads (it, en, es), deliberately over-weighted towards contradictions and towards rows where annotator and pipeline disagree (`golden/review_sample.json`, `golden/human_review.jsonl`). The sheet shows the two original sentences side by side and hides both model labels. 59 rows were labelled.

| Agreement with the human reviewer | Seven labels | Four groups |
|---|---|---|
| Annotator model | 37%, κ 0.19 | 47%, κ −0.05 |
| Pipeline | 32%, κ 0.14 | 47%, κ 0.10 |

Agreement is low, and grouping labels does not help: the disagreement lies on the boundary between "same fact" and "complementary". The reviewer treats two sentences reporting the same event with different detail as the same fact, more or less specific; the annotator model separates them. The annotator is therefore not a reliable reference on this boundary, and the golden-set scores above should be read with this in mind. Because of the over-weighting, these figures are a diagnosis, not an estimate for the whole set.

Two further findings from the review. First, of the contradictions in the sample, the reviewer confirmed one (Julian's place of death: Maranga versus the later battle at Samarra) and rejected one in both directions ("proclaimed by the soldiers in 360" versus "made emperor in 361" describe two different events): a false contradiction from both the annotator and the pipeline. Second, the reviewer searched the whole of article B, not only its lead, and often found there facts that the lead comparison reports as absent. A `none` in the lead layer means "not in B's lead", never "B does not mention it".

**Injected falsifications.** 44 alterations written by hand into the real English and Italian leads of the six articles: 6 dates, 5 numbers, 5 places, 5 names, 15 negated or reversed facts, 8 changes of perspective (an encyclopedic statement replacing "according to X", blame shifted, loaded words). Each touches a fact that other languages report; it counts as found if the altered sentence is flagged as contradiction or perspective against at least one of them. Articles are split into a development half (Julian, Flondar, Bioethics: 23 alterations) and a test half (Agrippina, Asimov, Coin grading: 21) that was not inspected while writing the prompt. Data: `golden/injections.json`, `golden/injection_results_*.json`.

| Judge | Found | Dev | Test | Perspective changes | New false alarms |
|---|---|---|---|---|---|
| Earlier prompt (no explicit `perspective` relation, no `occurrence` field) | 36/44 | 17/23 | 19/21 | 2/8 | 3 |
| Current prompt | **42/44** | 21/23 | 21/21 | 7/8 | 2 |

The two misses: "Constantius killed in battle" against "Constantius's death averted civil war", judged complementary; and a lead in which the extraction step dropped the loaded words, so that the judge never saw them. These alterations are cleaner than real errors, so the test measures an upper bound on recall for well-formed contradictions, not recall on real articles.

**Contested articles.** The lead layer was run on ten contested topics, five languages each, chosen among the communities involved: Katyn, Holodomor, Nanjing massacre, Foibe massacres, Srebrenica, bombing of Dresden, Molotov–Ribbentrop Pact, annexation of Crimea, Armenian genocide, comfort women. Cleaning worked without changes on the new languages (uk, zh, hr, sl, sr, bs, tr, ko). The tool flagged 80 contradictions and 116 perspective divergences, very unevenly (Crimea 1 and 37; Katyn 23 and 11). Examples that appear on target: whether scholars agree the Holodomor was man-made or debate it; "crime with elements of genocide" (sr) versus "genocide" (fr) for Srebrenica; "forced into sexual slavery" (en) versus wording that presents the women as licensed prostitutes (ja). Weak examples: "more than six weeks" versus "six weeks"; a reported official position compared with a different fact. A precision sheet with 37 flags (`golden/flags.xlsx`) asks a reviewer to mark each as true contradiction, true perspective, false alarm or unsure; it measures precision only.

**Articles outside the development set.** Italian lira (Q204992) and four more articles (Rossella Fiamingo, Antonio Stradivari, Battle of Caporetto, 2003 invasion of Iraq), plus a coin article used to test the local web page. Examples of findings: minting years of the 1 lira coin given as 1951–2001 in English and 1951–1959 in Italian and French (English apparently counts collector issues); dimensions of the 2,000 lire note differing by a few millimetres across three languages; the end date of the Battle of Caporetto ranging from 27 October to 1 December across languages; Stradivari's mother given as a fact in English and described as a wrong identification in Italian and Russian. None has been checked against sources.

**Examples of real findings on the development set.** Coin grading: the Italian correspondence table labels three consecutive rows with the next higher American grade than the English, Spanish and French tables; the Spanish table is a copy of the English one; the Dutch table has "SUB (Superbe)" where the others have "SUP", probably a typo. Asimov: 90,000 versus 9,000 letters; *The Dark Ages* dated 1968 in English and French, 1970 in Spanish; the English lead says the ASIMO robot is named after Asimov while the Japanese body reports that Honda's developers deny it. Bioethics: the term coined by Fritz Jahr in 1927 (es) or by V. R. Potter in 1969 (ru). The history layer isolates the motivating case as one intervention: 27–29 April 2024, 10 edits from two IP addresses in the range 31.157.x.x and one registered account, four cells of the American column changed, one table row removed, and the sentences giving percentages of visible detail replaced by vaguer wording.

**Examples of false alarms.** Initial versus later estimates of looting at the Baghdad museum presented as a contradiction; Stradivari's possible teacher Rugeri (en) against the architect Pescaroli in whose workshop he was apprenticed as a child (it): different people and roles; a topic heading that groups unrelated contrasts (a world-title count under "is an Italian fencer"); in Asimov, a year of award ceremony against the year of the award.

**What is not measured.**

- Recall on real articles: nobody has listed all true differences in an article, so how many the tool misses is unknown.
- The noise of `perspective` on real text: the current judge raises many low-weight perspective flags (for example "according to Mommsen…" against a plain statement); its precision awaits the contested-articles review.
- The body layer has no golden set; all measurements above concern the lead.
- Inter-annotator agreement between two people: there is one human reviewer.
- Languages other than the nine of the golden set are covered only by the contested-articles run.

## Models and costs

**Models as components.** Fact extraction and pairwise judgment are small, repetitive tasks and use an inexpensive model. Models are called through [OpenRouter](https://openrouter.ai), which allows switching model with one flag; the Anthropic API can be used directly instead (`--provider anthropic`). The API key is read from the environment (`OPENROUTER_API_KEY`), never from a file. The default model is **Claude Haiku 5.5** (`--model` or `CALEIDOWIKI_MODEL` to change it; `--judge-model` for a different judge only). Embeddings (LaBSE) run locally and cost nothing. The golden-set annotation uses Claude Opus 5.5.

**Alternatives measured as judge** (against the annotator, with an earlier single-candidate judging mode, extraction always by Haiku):

| Model | Same counterpart | Same relation | Annotator contradictions found | Notes |
|---|---|---|---|---|
| Claude Haiku 5.5 | 70.9% | 75.6% | 7/8 | reference; tends to call "same" what is more specific |
| Qwen3.8-27B | 69.8% | 71.0% | 7/8, no false ones | almost never flattens, but splits "same" and over-links; 6–8 times the cost through OpenRouter because of long reasoning |
| Gemma 4 26B | 67.0% | 60.7% | 0/8 | very cheap, misses the contradictions |
| GPT-5 nano | 57.7% | 61.8% | 3/8 | long reasoning, many spurious links |
| Qwen3.5-9B | — | — | — | not usable in this batched JSON format: generates until the output limit |

**Typical cost per article** (Haiku 5.5, nine languages unless noted, actual charges):

- Lead only: 1–9 US cents per article on the golden set.
- Full chain (structure, lead, body, history, report): 4 cents for a short coin article in seven languages; 9–33 cents for the four articles outside the development set; about 1 USD for a long, heavily developed article (Isaac Asimov in nine languages).
- The body costs roughly as much as the lead on a short article and about ten times as much on a long one. Pairwise judgment costs about twice the earlier single-candidate mode.
- Golden-set annotation with Opus 5.5: 2.67 USD for 934 facts, once.

**Cost at scale.** At these rates a first pass over a few thousand articles costs in the order of several hundred to a little over a thousand US dollars, and an open public instance was estimated at 150–250 USD a month. Options to reduce this:

- *Batch requests and provider-side prompt caching*, which roughly halve the price. Haiku's price holds only while each request stays below 100,000 tokens; the pipeline sends one language per request for this reason.
- *A free hosted open model.* Wikimedia's Lift Wing platform hosts Qwen 27B models with an OpenAI-compatible API, reachable from Toolforge at no cost. It is experimental, without service guarantees, with a 32k context, and sustained use has to be agreed with the Wikimedia Machine Learning team. Qwen3.8-27B matched Haiku on contradictions in the measurement above.
- *Distillation.* Using a strong model's labels to train a small model (for example a multilingual cross-encoder) that judges pairs on CPU. InfoGap reports F1 0.87–0.90 after distillation. This requires a validated reference set first, and errors may go unnoticed on less-tested languages.
- *Local GPUs and volunteer computing* were evaluated and are not practical for this workload.

## The report

The report is the reader's view of all layers. `caleidowiki report` writes one HTML file per article plus an index. Each page is a single file with no external resources and no scripts: it opens from disk, can be published anywhere (Toolforge included), prints, and reads on a phone, in light and dark themes.

**Sections of a page, in order:**

1. **In brief.** A few lines composed by code from the data below (not written by a model): number of contrasts, differing table cells, works with incompatible years, the heaviest intervention in the history.
2. **Structure.** Per language: size, sections, references, tables, images, revision date; sections without a counterpart relative to the pivot. No model involved.
3. **Verifiable contrasts.** Topics from lead and body with the value given by each language and its original sentence; tables compared cell by cell; works with incompatible years.
4. **Perspective divergences.** The two sentences side by side, without adjectives.
5. **Lead.** Facts reported in at least three languages (or in all, when there are fewer); rare facts with their original sentence; stated uncertainty.
6. **Body.** For each pair of aligned sections: facts extracted, linked, contrasts. Many linked facts and no contrasts often indicate a translation.
7. **Over time.** Interventions with dates, edits, net change, movement and authors (IP addresses as ranges); for detailed interventions, changed table cells, removed, added and rewritten sentences with their labels, and a link to the diff on Wikipedia.
8. **What the tool did not verify.** Always present: no claim was checked against sources; facts and relations come from a model and were not reviewed by a person unless stated; quotations are taken by the program from the wikitext of the linked revision, with some templates simplified; which model and judging mode produced each part; which language pairs were not compared; languages without the article.
9. **Data.** The JSON files from which the page is built, for reuse.

**Presentation rules.**

- Every quotation links to the exact revision (`oldid`) with a text fragment (`#:~:text=`) that scrolls to the sentence.
- Contrasts require a field and two values; perspective divergences are kept in a separate section.
- In contrast sentences, the numbers of the conflicting value are highlighted; in rewritten sentences in the history, the words that change are in bold in both versions. The tool marks what diverges, not what is wrong.
- Rare facts are presented as content, with a reminder that "rare" does not mean "true".
- The history is shown by intervention, not edit by edit.
- No evaluative verbs: "en says / it says".
- On contested topics, data take precedence over narrative.

The report pages, the local web page and the command-line messages are in English by default; the report and the web page are also available in Italian (`--lang it`, or `CALEIDOWIKI_LANG=it`). Quoted article text always stays in its original language. A narrative reading written by a strong model, interactive filters ("what does language X lack", "only contrasts"), and reader annotations are not implemented.

## Infrastructure and roadmap

**Hosting.** The planned host is Toolforge, Wikimedia's free hosting for community tools. It requires open-source code under an OSI-approved licence (CaleidoWiki is AGPL-3.0-or-later), collects no personal data from users, and keeps API keys in its environment-variable store rather than in the (public) home directory. Toolforge has no GPU; model calls go to an external API or to Lift Wing. The code is at https://github.com/Flame88-pro/caleidowiki-project; tests run on every push (Python 3.10 and 3.12).

**Local web page.** `caleidowiki serve` starts a page on the local machine: paste the URL of a Wikipedia article, start the analysis, read the report. The application uses only the Python standard library and is the same one intended for Toolforge. It runs one analysis at a time as a separate process, with a cap per analysis (default 0.50 USD), a daily cap (default 3 USD), a stop button, and the day's and month's spending shown on the page. The history is analysed in the language of the URL and in English. It listens on 127.0.0.1 only, validates the article reference and passes it as an argument (no shell), rejects cross-origin requests, and serves files only from the site folder.

**Spending on the public instance.** Each new analysis costs money; already analysed articles cost nothing to read. The public instance will have a fixed monthly spending cap: when it is exhausted, new analyses stop and only articles already analysed remain readable until the next month. A free model on Lift Wing, if it proves adequate, would remove most of this constraint.

**Stages.**

| Stage | Content | Done when | Status |
|---|---|---|---|
| A. Local page | browser page with URL input, run, report, spending shown and capped | a new article can be analysed from the page | done |
| B. Prerequisites | Toolforge account; public repository; neutral public documentation | repository public, tool account active | in progress |
| C. Ready for outside users | who may start new analyses and the monthly cap; queue; choice of model (Haiku or Qwen on Lift Wing, measured on the 44 injected falsifications); warnings in the report | an unseen article runs without unexpected cost | planned |
| D. Toolforge, closed beta | deployment; about twenty articles pre-analysed; trial with a few experienced Wikipedians | tool reachable on Toolforge | planned |
| E. Community | tool page on Meta-Wiki; discussion at the Italian Wikipedia village pump (*Bar*) with examples; possible application to the Wikimedia Rapid Fund | discussion open on-wiki | planned |
| F. Afterwards | fixes requested by the community; clues for rare facts (source, entry revision, what it replaced); clearer topic headings for contrasts; cost reduction (Lift Wing, distillation); other language communities | to be planned after community feedback | planned |

Stages C to E are expected over the following months; dates will follow from the Toolforge setup and community feedback.

## Limitations and open questions

**What cross-language comparison cannot see.**

- An error copied into every language is invisible to comparison. Agreement across languages is not evidence: many versions are translations of one another (principle 3).
- An error present in one language only, with no counterpart elsewhere, appears as a rare fact, not as a contrast. The reader currently gets no clue to evaluate it; linking rare facts to their source and history is planned.
- When two languages disagree, neither may be right. The tool never says which version is correct, and nothing in its output should be read as saying so.
- No claim is checked against external sources or against Wikidata.

**Method limits.**

- "Absent from the lead" is not "absent from the article". The lead layer compares leads; the body layer compares every pair of languages over the whole article, but can still miss a contrast.
- Retrieval sees three candidates per fact. A fact present in the other language but worded very differently can be reported as rare.
- Extraction neutralises loaded wording: rewriting a fact in neutral English can remove the words that carry a perspective, which then never reach the judge.
- The boundary between "same" and "complementary" is unstable, between models and between a model and a person. Counts of complementary and more-specific relations should not be over-interpreted; contradictions and perspective divergences are the outputs that matter.
- `perspective` produces many low-weight flags on real text; their precision is not yet measured.
- Contradictions are grouped by topic, and a topic heading can be misleading when it groups unrelated contrasts.
- Thresholds (retrieval cosine, section alignment) are fixed, not calibrated per language pair, although baseline similarity varies between pairs.
- Table comparison works for tables of codes and numbers, not free text; row and column spans are not handled. Work lists depend on italics and years in list items.
- The history layer uses a fixed 36-hour window to group edits: on very busy articles it can merge unrelated edits. Grouping by author or /24 range across longer periods is not implemented. A sentence emptied of its content (as in the motivating case) can fall below the similarity threshold for "rewritten" and appear as one removal and one addition, so the "made vaguer" label is not assigned; the reader sees it by reading the two lists. WikiWho, XTools and mwedittypes are not used yet.
- English is the working language for facts. The original sentence is always shown, but whether an English pivot flattens distinctions that matter in other languages is an open question.

**Evaluation limits.** Development scores only; one human reviewer; no golden set for the body; no recall measurement on real articles (see *Evaluation*).

**Open questions.**

- Can a free model on Lift Wing replace the paid default, possibly as a second judge on declared contradictions only?
- Should the judge's definition of "same" follow a substitution rule ("could B replace A without the reader losing or gaining information?") and be measured against human labels rather than model labels?
- How should rare facts be annotated with source, entry revision and replaced text, at reasonable cost?
- Should readers be able to annotate the report (verified, to be corrected, legitimate divergence), and could such annotations, aggregated anonymously, grow the evaluation set?
- Which unseen articles should form a clean test set for the lead and body layers?
