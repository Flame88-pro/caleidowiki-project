# Evaluation data

This folder holds the data used to measure CaleidoWiki: reference annotations of the lead layer on a development set, a human review of a sample of them, a set of hand-written alterations used to test contradiction detection, and a review sheet for flags raised on contested articles. The method and its caveats are discussed in the [design document](../docs/DESIGN.md) (section "Evaluation"); a summary of the results is in the [README](../README.md#how-well-it-works).

Quoted sentences come from the leads of Wikipedia articles (CC BY-SA 4.0).

## Development set

Six articles, compared in up to nine languages (it, en, fr, de, es, ru, nl, pl, ja). Four of them were proposed by people not involved in developing the tool.

| Wikidata id | Article (English title) | Languages | Split for the alteration test |
|---|---|---|---|
| [Q581730](https://www.wikidata.org/wiki/Q581730) | Coin grading | 8 (no ja) | test |
| [Q34981](https://www.wikidata.org/wiki/Q34981) | Isaac Asimov | 9 | test |
| [Q229413](https://www.wikidata.org/wiki/Q229413) | Agrippina the Elder | 9 | test |
| [Q194294](https://www.wikidata.org/wiki/Q194294) | Bioethics | 9 | dev |
| [Q33941](https://www.wikidata.org/wiki/Q33941) | Julian (emperor) | 9 | dev |
| [Q3636435](https://www.wikidata.org/wiki/Q3636435) | Battle of Flondar | 2 (it, en) | dev |

The prompts were tuned on all six articles, so scores on this set are development scores. In the alteration test, the "dev" articles could be inspected while changing the prompts; the "test" articles were not.

## Files

### Per article: `Q…/`

- `annotations.jsonl` — one line per fact of language A checked against language B, produced by Claude Opus 5.5 (`caleidowiki golden annotate`). Language pairs en-it, en-de, en-ru and it-es, in both directions (Battle of Flondar: en-it only); 934 facts in total. Fields: `a_lang`, `b_lang`, `a_id` (fact id in A); `in_b_text` (`yes`, `no`, `unclear`: whether the information is in the text of B's lead, in any wording); `b_id` (the extracted fact of B about the same aspect, or `null`); `relation` (`same`, `a_more_specific`, `b_more_specific`, `complementary`, `contradiction`, `perspective`, `none`); for contradictions, `field`, `a_value` and `b_value`.
- `review.tsv` — the same rows prepared for human review: fact A with its original sentence, the fact of B chosen by the reference model and by the pipeline, their relations, and empty columns `human_relation`, `human_b_id` and `note`.
- `scores.txt` — the pipeline against the reference annotations, per direction and in total. Columns: facts; facts linked in the reference; share where the pipeline links the same fact of B; share of those with the same relation; misses by cause (fact not extracted in B, right fact not among the retrieved candidates, pair judged "none"); spurious links (the pipeline links a fact the reference leaves unlinked); reference contradictions found; contradictions declared by the pipeline that are in the reference. A confusion table of relations follows.

Fact ids refer to the facts extracted by the pipeline from specific revisions of each article (see "Reproducing the scores" below).

### Human review

- `review_sample.xlsx` (not in the repository; `caleidowiki golden sample` regenerates it from `review_sample.json`) — a blind review sheet of 70 rows drawn from the language pairs among it, en and es. It shows fact A with its original sentence and the candidate facts of B with theirs, without saying which model proposed which, and asks for one of the relations. The sample deliberately over-represents contradictions, perspective differences and rows where the reference model and the pipeline disagree.
- `review_sample.json` — the key that maps each row of the sheet back to the facts and to the labels of the reference model and of the pipeline.
- `human_review.jsonl` — the 59 rows labelled by a reviewer.
- `human_review.txt` — agreement between the reviewer and the reference model (37%, Cohen's κ 0.19) and between the reviewer and the pipeline (32%, κ 0.14), with confusion counts. Because of how the sample was drawn, these numbers diagnose where the labels disagree; they are not an estimate of overall accuracy. Most disagreements concern the boundary between `same` (or more specific) and `complementary`.

### Inserted alterations

- `injections.json` — 44 alterations written by hand into the real English (26) and Italian (18) leads of the six articles: 6 dates, 5 numbers, 5 places, 5 names, 15 negated or reversed facts, 8 shifts of perspective. Each entry gives the article (`qid`), language, sentence number, kind, the original text (`old`) and its replacement (`new`), and `targets`: the facts of other languages, by language and fact id, that the altered sentence contradicts. `split` assigns each article to `dev` or `test`. An alteration counts as found when the altered sentence is flagged as a contradiction or a difference of perspective against at least one of its targets. These sentences must never be used as examples in a prompt.
- `injection_results_v2_dev.json`, `.txt` and `injection_results_v2_test.json`, `.txt` — results of the current pair-judgement prompt: 21 of 23 found on dev, 21 of 21 on test, with 2 new false alarms on unaltered sentences. The text files break the results down by kind and list the missed targets with their cause.
- `injection_results_base.json`, `.txt` — results of an earlier version of the pair-judgement prompt (36 of 44 found, 2 of 8 shifts of perspective), kept for comparison.

### Contested articles

- `flags.xlsx` (not in the repository; `caleidowiki golden flags` generates it) — 37 flags (up to two contradictions and two differences of perspective per article) raised by the lead layer on ten articles about contested historical events, each in five languages chosen among the communities involved: Katyn massacre, Holodomor, Nanjing Massacre, Foibe massacres, Srebrenica massacre, bombing of Dresden, Molotov–Ribbentrop Pact, annexation of Crimea, Armenian genocide, comfort women. For each flag the reviewer chooses: true contradiction, true difference of perspective, false alarm, or don't know. The sheet measures precision, not recall. It has not been filled yet.

## Reproducing the scores

All commands below read the pipeline output for each article from `data/<qid>/incipit.json`. These files, and the wikitext of the revisions they were computed on, are not part of this repository: the `data/` folder is excluded. Running `caleidowiki incipit` today fetches the current revisions and produces new fact ids, which will not line up with the annotations. Exact reproduction therefore needs the original `incipit.json` files; the annotation protocol itself can be rerun on any new run.

**Scores against the reference annotations** (no model calls, no cost):

```bash
caleidowiki golden score
```

This prints the scores per article and in total. With the default `--data data` it also rewrites `golden/<qid>/scores.txt`, and regenerates `review.tsv` for articles where no row has been labelled by hand. To measure another configuration without touching these files, write its outputs to another folder and point to it:

```bash
caleidowiki incipit Q581730 --judge-model <model id> --out runs/other
caleidowiki golden score --data runs/other
```

**New reference annotations** (calls Claude Opus 5.5; about 2.70 USD for the six articles):

```bash
caleidowiki golden annotate Q581730            # pairs from --pairs, default en-it,en-de,en-ru,it-es
```

**Human review sheet**:

```bash
caleidowiki golden sample                      # 70 rows, languages it,en,es; --keep <sheet> keeps rows already labelled
caleidowiki golden human <filled sheet.xlsx>   # agreement and human_review.*
```

**Alteration test** (calls the pipeline model; about 0.20 USD per split with Claude Haiku 5.5, nothing when cached):

```bash
caleidowiki golden inject --split test --tag v2_test
caleidowiki golden inject --split dev --tag v2_dev
```

The altered leads are rebuilt from the exact revisions recorded in `incipit.json`, fetched from Wikipedia if they are not cached.

**Flags on contested articles**:

```bash
caleidowiki golden flags --data <folder with the runs> --per-kind 2   # writes the sheet
caleidowiki golden flags <filled sheet.xlsx>                           # precision
```

Every command accepts `--golden <folder>` (default `golden`) and `--data <folder>` (default `data`).
