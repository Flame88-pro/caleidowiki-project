"""Layer 2: the article body, by aligned sections.

Never everything against everything (docs/DESIGN.md, "Architecture"): the pairs
of sections that layer 0 aligned between the pivot language and each of the
others are compared; then every section with no match in the pivot is compared
with the most similar section of one other language, so what the pivot does not
cover is not lost ("extra" in the result). Longest sections come first: when the
spending cap is reached, what has been compared is kept and the rest is counted
in "incomplete". Last, the facts of every pair of languages are compared over the
whole article ("whole"), except the pairs already judged: once as whole lists, looking
only for what cannot stand together ("lists"), once by similarity. Each section is extracted once (facts in English with
a quotation rebuilt by the code, as in layer 1), with tables rendered as rows;
then, for each pair of sections, LaBSE candidates and the six-relation
judgment. Sections without a counterpart remain category 3 from layer 0 and
take part in that last comparison only.

The lead is stored as a section with index 0 and the title "(incipit)"; that
title is a stored value and is kept as it is for compatibility.
"""

from __future__ import annotations

import numpy as np

from functools import partial

from .align import align, candidate_sections, content_vectors, is_service, subtree
from . import __version__
from .facts import extract_facts, find_conflicts, is_table_row, judge_pairs, mark_doubts, rank_doubts, verify_contrasts
from .incipit import MERGE, _candidates, contrast_topics
from .llm import LLM, BudgetReached, LLMError, parallel
from .sections import parse_sections, subtree_chars
from .text import lead_text, section_text, split_sentences
from .wiki import Page

CHUNK = 45          # sentences per extraction request
MIN_CHARS = 80      # shorter sections are not extracted
EXTRACT_SHARE = 0.6  # of the spending cap: the rest is kept for the judgement
FINAL_SHARE = 0.9    # what the whole-article comparison may reach: the rest is for the second check
WHOLE_K, WHOLE_SIM = 2, 0.55    # nearest facts, and similarity, for that comparison
WHOLE_BATCH = 14    # facts per request of that comparison
LIST_CHUNK = 60     # facts of one version read against all those of the other
VERIFY_BATCH = 8    # contrasts per request of the second check
MAX_ERRORS = 5      # failed requests after which the model is considered unavailable


class _Tolerant:
    """Runs model requests that may fail one by one. Out of budget, or after
    MAX_ERRORS other errors, the remaining ones are skipped: what has been
    obtained is still worth comparing."""

    def __init__(self):
        self.errors = 0
        self.last: LLMError | None = None

    def __call__(self, fn, *args, **kw):
        if self.errors >= MAX_ERRORS:
            return None
        try:
            return fn(*args, **kw)
        except BudgetReached as ex:
            self.last = ex
        except LLMError as ex:
            self.last = ex
            self.errors += 1
        return None


def extra_pairs(langs: list[str], pivot: str, cand: dict[str, list], pairs: dict[tuple[str, str], list],
                needed: dict[str, set[int]]) -> list[tuple[str, str, object]]:
    """For each section not matched with the pivot, longest first, its best
    counterpart in the other languages: (lang_a, lang_b, Pair). A pair covers
    both its sections, so nothing is compared twice."""
    covered = {(l, i) for l in langs for i in needed[l]}
    links: dict[tuple[str, int], list] = {}
    for (la, lb), ps in pairs.items():
        for p in ps:
            links.setdefault((la, p.a_index), []).append((p.score, la, lb, p))
            links.setdefault((lb, p.b_index), []).append((p.score, la, lb, p))
    out = []
    todo = [(size, l, i) for l in langs if l != pivot for i, size in cand[l] if (l, i) not in covered]
    for size, l, i in sorted(todo, key=lambda x: (-x[0], x[1], x[2])):
        if (l, i) in covered or not links.get((l, i)):
            continue
        _, la, lb, p = max(links[(l, i)], key=lambda x: (x[0], x[1], x[2]))
        out.append((la, lb, p))
        covered |= {(la, p.a_index), (lb, p.b_index)}
    return out


def whole_candidates(vec_a: dict[int, np.ndarray], vec_b: dict[int, np.ndarray], judged: set[tuple[int, int]],
                     k: int = WHOLE_K, min_sim: float = WHOLE_SIM) -> dict[int, list[int]]:
    """Facts of two versions close to each other, wherever they are in the
    article and seen from either side, except the pairs already judged."""
    out: dict[int, list[int]] = {}
    pairs = {(a, b) for a, bs in _candidates(vec_a, vec_b, k, min_sim).items() for b in bs}
    pairs |= {(a, b) for b, as_ in _candidates(vec_b, vec_a, k, min_sim).items() for a in as_}
    for a, b in sorted(pairs - judged):
        out.setdefault(a, []).append(b)
    return out


def _chunks(lang: str, page: Page, secs: list, sec) -> tuple[str, list[str], list[tuple[int, list[str], str]]]:
    """Text, sentences and extraction chunks (offset, sentences, label) of a section."""
    end = subtree(secs, sec)[-1].end
    text = section_text(page.wikitext, sec.start, end, lang)
    sents = split_sentences(text) if len(text) >= MIN_CHARS else []
    out = []
    for i in range(0, len(sents), CHUNK):
        where = f'the section "{" > ".join(sec.path) or sec.title}"' + (f" (part {i // CHUNK + 1})" if len(sents) > CHUNK else "")
        out.append((i, sents[i:i + CHUNK], where))
    return text, sents, out


def _section_facts(ask: _Tolerant, llm: LLM, lang: str, page: Page, secs: list, sec, next_id: int) -> tuple[dict, list[dict]]:
    """Facts of a section (including subsections), numbered from next_id."""
    text, sents, chunks = _chunks(lang, page, secs, sec)
    facts: list[dict] = []
    for i, chunk, where in chunks:
        for f in ask(extract_facts, llm, lang, page.title, chunk, where=where) or []:
            f = dict(f, id=next_id + len(facts), sent=[s + i for s in f["sent"]], section=sec.index)
            facts.append(f)
    info = {"index": sec.index, "title": sec.title, "path": sec.path, "chars": len(text),
            "sentences": sents, "fact_ids": [f["id"] for f in facts]}
    return info, facts


def run(pages: dict[str, Page], pivot: str, llm: LLM, embedder, qids_for, db=None, threshold: float = 0.4,
        k: int = 3, min_sim: float = 0.35, judge_llm: LLM | None = None, workers: int = 6,
        cross_min_sim: float = 0.5, judge_mode: str = "best", verify: bool = False, log=None) -> dict:
    """pages: language -> Page (the pivot must be present). qids_for(lang, titles) -> {title: Q-id}."""
    langs = [pivot] + [l for l in pages if l != pivot]
    jp = partial(judge_pairs, mode=judge_mode)
    secs = {l: parse_sections(pages[l].wikitext) for l in langs}
    qids = {l: qids_for(l, [x for s in secs[l] for x in s.links]) for l in langs}

    cvecs = {l: content_vectors(l, pages[l].wikitext, secs[l], embedder) for l in langs}

    # 1. Alignment pivot <-> every other language (layer 0, with the content signal).
    aligned: dict[str, dict] = {}
    needed: dict[str, set[int]] = {l: set() for l in langs}
    for lb in langs[1:]:
        pairs, only_a, only_b = align(pivot, secs[pivot], qids[pivot], lb, secs[lb], qids[lb], db, threshold, embedder,
                                      pages[pivot].title, pages[lb].title, cvecs[pivot], cvecs[lb])
        pairs = [p for p in pairs if not is_service(pivot, p.a_title)]
        aligned[lb] = {"pairs": pairs,
                       "only_pivot": [s for s in only_a if not is_service(pivot, s.title)],
                       "only_other": [s for s in only_b if not is_service(lb, s.title)]}
        for p in pairs:
            needed[pivot].add(p.a_index)
            needed[lb].add(p.b_index)

    # 1b. What the pivot leaves out: the same alignment between the other languages.
    cand = {l: [(s.index, subtree_chars(secs[l], s)) for s in candidate_sections(l, secs[l]) if not is_service(l, s.title)]
            for l in langs}
    others: dict[tuple[str, str], list] = {}
    for i, la in enumerate(langs[1:], 1):
        for lb in langs[i + 1:]:
            ps, _, _ = align(la, secs[la], qids[la], lb, secs[lb], qids[lb], db, threshold, embedder,
                             pages[la].title, pages[lb].title, cvecs[la], cvecs[lb])
            others[(la, lb)] = [p for p in ps if not is_service(la, p.a_title)]
    extra = extra_pairs(langs, pivot, cand, others, needed)
    for la, lb, p in extra:
        needed[la].add(p.a_index)
        needed[lb].add(p.b_index)
    size = {(l, i): n for l in langs for i, n in cand[l]}
    # Every comparison, the longest first whatever the languages.
    units = [(pivot, lb, p) for lb in langs[1:] for p in aligned[lb]["pairs"]] + extra
    units.sort(key=lambda u: -max(size.get((u[0], u[2].a_index), 0) if u[0] != pivot else 0, size.get((u[1], u[2].b_index), 0)))
    rank: dict[tuple[str, int], int] = {}
    for n, (la, lb, p) in enumerate(units):
        rank.setdefault((la, p.a_index), n)
        rank.setdefault((lb, p.b_index), n)
    # Sections matched with nothing are read last: their facts take part only in
    # the whole-article comparison (4b), which needs no matching headings.
    unmatched = sorted(((n, l, i) for l in langs for i, n in cand[l] if i not in needed[l]), key=lambda x: (-x[0], x[1], x[2]))
    for n, (_, l, i) in enumerate(unmatched, len(units)):
        needed[l].add(i)
        rank[(l, i)] = n
    ask = _Tolerant()

    # 2. Extraction: every aligned section, once per language. First all
    # requests in parallel (responses go into the cache), then assembly in
    # order, reading them back from the cache: the same ids on every run.
    todo = sorted(((rank[(l, s.index)], l, s) for l in langs for s in candidate_sections(l, secs[l]) if s.index in needed[l]),
                  key=lambda x: (x[0], x[1], x[2].index))
    jobs = [(l, pages[l].title, chunk, where) for _, l, s in todo for _, chunk, where in _chunks(l, pages[l], secs[l], s)[2]]
    cap = llm.max_usd
    if cap is not None:
        llm.max_usd = cap * EXTRACT_SHARE
    if log:
        log(f"  {len(jobs)} chunks to extract, {workers} requests at a time")
    parallel(lambda j: ask(extract_facts, llm, j[0], j[1], j[2], where=j[3]), jobs, workers)
    facts: dict[str, list[dict]] = {l: [] for l in langs}
    sections: dict[str, dict[int, dict]] = {l: {} for l in langs}
    for l in langs:
        for s in candidate_sections(l, secs[l]):
            if s.index not in needed[l]:
                continue
            info, fs = _section_facts(ask, llm, l, pages[l], secs[l], s, len(facts[l]) + 1)
            sections[l][s.index] = info
            facts[l].extend(fs)
        if log:
            log(f"  {l}: {len(sections[l])} sections, {sum(len(x['sentences']) for x in sections[l].values())} sentences, {len(facts[l])} facts")

    # 2b. The leads, appended last (the ids of body facts do not change). A
    # lead summarizes the body: a sentence in the French lead may contradict an
    # English section, and a lead-to-lead comparison would never see it.
    leads: dict[str, list[str]] = {l: split_sentences(lead_text(pages[l].wikitext, l)) for l in langs}
    parallel(lambda l: ask(extract_facts, llm, l, pages[l].title, leads[l]) if leads[l] else [], langs, workers)
    for l in langs:
        lf = (ask(extract_facts, llm, l, pages[l].title, leads[l]) or []) if leads[l] else []
        start = len(facts[l]) + 1
        lf = [dict(f, id=start + i, section=0) for i, f in enumerate(lf)]
        sections[l][0] = {"index": 0, "title": "(incipit)", "path": [], "chars": sum(len(s) for s in leads[l]),
                          "sentences": leads[l], "fact_ids": [f["id"] for f in lf]}
        facts[l].extend(lf)

    vecs: dict[str, dict[int, np.ndarray]] = {}
    for l in langs:
        texts = [f["fact"] for f in facts[l]]
        v = embedder.vectors(texts) if texts else {}
        vecs[l] = {f["id"]: v[f["fact"]] for f in facts[l] if f["fact"] in v}
    by_id = {l: {f["id"]: f for f in facts[l]} for l in langs}

    llm.max_usd = cap

    # 3. Judgment, only within aligned pairs of sections. Here too, first in
    # parallel, then in order from the cache.
    def _pair_inputs(la, lb, p):
        sa, sb = sections[la].get(p.a_index), sections[lb].get(p.b_index)
        if not sa or not sb:
            return None
        fa = [by_id[la][i] for i in sa["fact_ids"]]
        fb = [by_id[lb][i] for i in sb["fact_ids"]]
        if not fa or not fb:
            return None
        cands = _candidates({f["id"]: vecs[la][f["id"]] for f in fa if f["id"] in vecs[la]},
                            {f["id"]: vecs[lb][f["id"]] for f in fb if f["id"] in vecs[lb]}, k, min_sim)
        return la, fa, lb, fb, cands

    judge = judge_llm or llm
    jjobs = [x for u in units if (x := _pair_inputs(*u))]
    if log:
        log(f"  {len(jjobs)} pairs of sections to judge, {len(extra)} of them without {pivot}")
    parallel(lambda j: ask(jp, judge, *j), jjobs, workers)

    relations: list[dict] = []
    skipped = 0

    def _judged(la, lb, p) -> dict | None:
        """Relations and counts of one pair of sections; None if it could not be compared."""
        nonlocal skipped
        x = _pair_inputs(la, lb, p)
        js = ask(jp, judge, *x) if x else None
        if js is None:
            skipped += 1
            return None
        rel = [dict(a_lang=la, b_lang=lb, a_section=p.a_index, b_section=p.b_index, **j) for j in js if j["relation"] != "none"]
        relations.extend(rel)
        return {"a_section": p.a_index, "b_section": p.b_index, "a_title": p.a_title, "b_title": p.b_title,
                "score": p.score, "a_facts": len(x[1]), "b_facts": len(x[3]),
                "linked_a": len({r["a_id"] for r in rel}), "linked_b": len({r["b_id"] for r in rel}), "_rel": rel}

    pair_stats = {lb: [s for p in aligned[lb]["pairs"] if (s := _judged(pivot, lb, p))] for lb in langs[1:]}
    extra_stats = [dict(s, a_lang=la, b_lang=lb) for la, lb, p in extra if (s := _judged(la, lb, p))]

    # 4. Lead versus body, in both directions: the lead of every language
    # against the whole pivot body, and the pivot lead against the body of
    # every language. Retrieval spans the whole article, so the threshold is higher.
    def _cross(la, lb):
        fa = [by_id[la][i] for i in sections[la][0]["fact_ids"]]
        fb = [f for f in facts[lb] if f["section"] != 0]
        if not fa or not fb:
            return None
        cands = _candidates({f["id"]: vecs[la][f["id"]] for f in fa if f["id"] in vecs[la]},
                            {f["id"]: vecs[lb][f["id"]] for f in fb if f["id"] in vecs[lb]}, k, cross_min_sim)
        return la, fa, lb, fb, cands

    cjobs = [x for lb in langs[1:] for x in (_cross(lb, pivot), _cross(pivot, lb)) if x]
    parallel(lambda j: ask(jp, judge, *j), cjobs, workers)
    cross_n = cross_c = 0
    for la, fa, lb, fb, cands in cjobs:
        for j in ask(jp, judge, la, fa, lb, fb, cands) or []:
            if j["relation"] == "none":
                continue
            relations.append(dict(a_lang=la, b_lang=lb, a_section=0, b_section=by_id[lb][j["b_id"]]["section"], cross=True, **j))
            cross_n += 1
            cross_c += j["relation"] == "contradiction"
    if log:
        log(f"  lead versus body: {len(cjobs)} comparisons, {cross_n} relations, {cross_c} contrasts")

    judged: dict[tuple[str, str], set[tuple[int, int]]] = {}
    for la, _, lb, _, cands in jjobs + cjobs:
        for a, bs in cands.items():
            for b in bs:
                judged.setdefault((la, lb), set()).add((a, b))
                judged.setdefault((lb, la), set()).add((b, a))
    if cap is not None:
        judge.max_usd = cap * FINAL_SHARE

    # 4a. The facts of two versions read as lists, for every pair of languages.
    # Candidates chosen by similarity miss "took part in two Games" against "11th
    # in Paris", and a judge with six labels to choose from calls many real
    # disagreements "complementary". Table rows have a comparison of their own.
    prose = {l: [f for f in facts[l] if not is_table_row(f["quote"])] for l in langs}
    ljobs = []
    for i, x in enumerate(langs):
        for y in langs[i + 1:]:
            la, lb = (y, x) if len(prose[x]) > len(prose[y]) else (x, y)
            for n in range(0, len(prose[la]), LIST_CHUNK):
                if prose[lb]:
                    ljobs.append((n, pages[pivot].title, la, prose[la][n:n + LIST_CHUNK], lb, prose[lb]))
    ljobs = [j[1:] for j in sorted(ljobs, key=lambda j: j[0])]
    unread = list_n = 0
    known = {(r["a_lang"], r["a_id"], r["b_lang"], r["b_id"]): r for r in relations}
    for (_, la, _, lb, _), found in zip(ljobs, parallel(lambda j: ask(find_conflicts, judge, *j), ljobs, workers)):
        if found is None:
            unread += 1
            continue
        for c in found:
            old = known.get((la, c["a_id"], lb, c["b_id"]))
            swapped = known.get((lb, c["b_id"], la, c["a_id"]))
            if any(r and r["relation"] == "contradiction" for r in (old, swapped)):
                continue
            list_n += 1
            if old:
                old.update(c, was=old["relation"], listed=True)
            elif swapped:
                swapped.update(relation="contradiction", field=c["field"], a_value=c["b_value"], b_value=c["a_value"],
                               was=swapped["relation"], listed=True)
            else:
                r = dict(a_lang=la, b_lang=lb, a_section=by_id[la][c["a_id"]]["section"],
                         b_section=by_id[lb][c["b_id"]]["section"], cross=True, listed=True, **c)
                relations.append(r)
                known[(la, c["a_id"], lb, c["b_id"])] = r
                judged.setdefault((la, lb), set()).add((c["a_id"], c["b_id"]))
                judged.setdefault((lb, la), set()).add((c["b_id"], c["a_id"]))
    if log:
        log(f"  lists of facts, all pairs of languages: {len(ljobs)} requests ({unread} not made), {list_n} more contrasts")

    # 4b. Every pair of languages over the whole article. Two versions may match
    # the same pivot section and differ on something the pivot does not say, or
    # say it under headings that do not correspond. Facts are already extracted:
    # only the judgment is paid. One request per job, so the cap loses little.
    wjobs = []
    for i, la in enumerate(langs):
        for lb in langs[i + 1:]:
            cands = whole_candidates(vecs[la], vecs[lb], judged.get((la, lb), set()))
            ids = list(cands)
            for n in range(0, len(ids), WHOLE_BATCH):
                part = {a: cands[a] for a in ids[n:n + WHOLE_BATCH]}
                wjobs.append((n, la, [by_id[la][a] for a in part], lb, facts[lb], part))
    wjobs = [j[1:] for j in sorted(wjobs, key=lambda j: j[0])]      # every pair of languages gets its turn before the cap
    parallel(lambda j: ask(jp, judge, *j), wjobs, workers)
    whole_n = whole_c = unjudged = 0
    for la, fa, lb, fb, cands in wjobs:
        js = ask(jp, judge, la, fa, lb, fb, cands)
        if js is None:
            unjudged += 1
            continue
        for j in js:
            if j["relation"] == "none":
                continue
            relations.append(dict(a_lang=la, b_lang=lb, a_section=by_id[la][j["a_id"]]["section"],
                                  b_section=by_id[lb][j["b_id"]]["section"], cross=True, **j))
            whole_n += 1
            whole_c += j["relation"] == "contradiction"
    if cap is not None:
        judge.max_usd = cap
    if log:
        log(f"  whole article, all pairs of languages: {len(wjobs)} requests ({unjudged} not made), {whole_n} relations, {whole_c} contrasts")

    if not relations and ask.last is not None:      # nothing at all: a failure, not an analysis
        raise ask.last

    # 5. Second check of the contradictions, with the original sentences.
    ranked = False
    if verify:
        todo = [r for r in relations if r["relation"] == "contradiction"]
        parts = parallel(lambda p: ask(verify_contrasts, judge, p, by_id),
                         [todo[i:i + VERIFY_BATCH] for i in range(0, len(todo), VERIFY_BATCH)], workers)
        verify = None not in parts
        found = [x for p in parts if p for x in p]
        mark_doubts(found)
        # The doubts most worth a look come first, the others are listed after them.
        first = ask(rank_doubts, judge, sorted(todo, key=lambda r: not r.get("listed")), by_id)
        ranked = first is not None
        for n, r in enumerate(first or [], 1):
            r["rank"] = n
        if log:
            log(f"  second check{'' if verify else ' (not completed)'}: {len(found)} contrasts to check, {len(first or [])} of them first")
    for s in [*(x for v in pair_stats.values() for x in v), *extra_stats]:
        s["contrasts"] = sum(1 for r in s.pop("_rel") if r["relation"] == "contradiction" and not r.get("doubt"))
    if log:
        for lb in langs[1:]:
            log(f"  {pivot}-{lb}: {len(pair_stats[lb])} pairs of sections, {sum(s['linked_a'] for s in pair_stats[lb])} linked facts, "
                f"{sum(s['contrasts'] for s in pair_stats[lb])} contrasts")
        log(f"  without {pivot}: {len(extra_stats)} pairs of sections, {sum(s['contrasts'] for s in extra_stats)} contrasts")

    # Share of each version's text that lies in sections actually compared.
    done = {(la, s[k]) for lb in langs[1:] for s in pair_stats[lb] for la, k in ((pivot, "a_section"), (lb, "b_section"))}
    done |= {(s[k], s[i]) for s in extra_stats for k, i in (("a_lang", "a_section"), ("b_lang", "b_section"))}
    if wjobs and not unjudged:
        done |= {(l, i) for l in langs for i, s in sections[l].items() if s["fact_ids"]}
    coverage = {l: round(sum(n for i, n in cand[l] if (l, i) in done) / (sum(n for _, n in cand[l]) or 1), 3) for l in langs}

    return {
        "pivot": pivot,
        "languages": {l: {"title": pages[l].title, "revid": pages[l].revid, "url": pages[l].url,
                          "sections": list(sections[l].values()), "facts": facts[l]} for l in langs},
        "aligned": {lb: {"pairs": pair_stats[lb],
                         "only_pivot": [{"title": s.title, "chars": s.chars} for s in aligned[lb]["only_pivot"]],
                         "only_other": [{"title": s.title, "chars": s.chars} for s in aligned[lb]["only_other"]]}
                    for lb in langs[1:]},
        "extra": extra_stats,
        "coverage": coverage,
        "whole": {"requests": len(wjobs), "skipped": unjudged, "relations": whole_n},
        "lists": {"requests": len(ljobs), "skipped": unread, "contrasts": list_n, "ranked": ranked},
        **({"incomplete": {"pairs": skipped, "why": str(ask.last)[:200]}} if ask.last is not None and skipped else {}),
        "relations": relations,
        "contrasts": [r for r in relations if r["relation"] == "contradiction"],
        "contrast_topics": contrast_topics(langs, facts, relations),
        "params": {"k": k, "min_sim": min_sim, "threshold": threshold, "model": llm.model,
                   "judge_model": (judge_llm or llm).model, "judge_mode": judge_mode,
                   "verified": verify, "version": __version__},
    }


def report(res: dict, max_items: int = 8) -> str:
    pivot = res["pivot"]
    langs = list(res["languages"])
    facts = {l: {f["id"]: f for f in res["languages"][l]["facts"]} for l in langs}
    sec_title = {l: {s["index"]: s["title"] for s in res["languages"][l]["sections"]} for l in langs}
    lines = ["== Facts extracted from the aligned sections"]
    for l in langs:
        d = res["languages"][l]
        lines.append(f"  {l}: {len(d['sections'])} sections, {len(d['facts'])} facts")

    topics = res["contrast_topics"]
    lines.append(f"\n== Verifiable contrasts (cat. 4): {len(topics)} topics, {len(res['contrasts'])} pairs")
    for t in topics:
        lines.append(f"  [{t['field']}] {t['label']}")
        for lv in t["languages"]:
            vals = " / ".join(f"«{v['value']}»" for v in sorted(lv["values"], key=lambda v: len(str(v["value"])))[:2])
            lines.append(f"      {lv['lang']}: {vals}")
            lines.append(f"          {lv['values'][0]['quote'][:200]}")

    if res.get("extra"):
        lines.append(f"\n== Sections with no match in {pivot}, compared between other languages: {len(res['extra'])}")
        for s in res["extra"]:
            lines.append(f"  {s['a_lang']} {s['a_title'][:34]:34} <-> {s['b_lang']} {s['b_title'][:34]:34} "
                         f"{s['a_facts']:3} / {s['b_facts']:3} facts, {s['linked_a']} linked, contrasts {s['contrasts']}")
    if res.get("coverage"):
        lines.append("\n== Text in compared sections: " + ", ".join(f"{l} {100 * c:.0f}%" for l, c in res["coverage"].items()))

    persp = [r for r in res["relations"] if r["relation"] == "perspective"]
    lines.append(f"\n== Difference of perspective (cat. 5): {len(persp)} pairs")
    for r in persp[:max_items * 3]:
        lines.append(f"  {r['a_lang']}: {facts[r['a_lang']][r['a_id']]['fact']}")
        lines.append(f"  {r['b_lang']}: {facts[r['b_lang']][r['b_id']]['fact']}")

    for lb in langs[1:]:
        al = res["aligned"][lb]
        lines.append(f"\n== {pivot} <-> {lb}: {len(al['pairs'])} pairs of sections")
        linked_a = {r["a_id"] for r in res["relations"] if r["a_lang"] == pivot and r["b_lang"] == lb}
        linked_b = {r["b_id"] for r in res["relations"] if r["a_lang"] == pivot and r["b_lang"] == lb}
        for s in al["pairs"]:
            lines.append(f"  {s['a_title'][:34]:34} <-> {s['b_title'][:34]:34} {pivot} {s['a_facts']:3} facts ({s['linked_a']} linked), "
                         f"{lb} {s['b_facts']:3} ({s['linked_b']} linked), contrasts {s['contrasts']}")
        spec = [r for r in res["relations"] if r["a_lang"] == pivot and r["b_lang"] == lb and r["relation"] in ("a_more_specific", "b_more_specific")]
        if spec:
            lines.append(f"  -- more specific in one language: {len(spec)}")
            for r in spec[:max_items]:
                more, less = (pivot, lb) if r["relation"] == "a_more_specific" else (lb, pivot)
                fm = facts[more][r["a_id"] if more == pivot else r["b_id"]]
                fl = facts[less][r["a_id"] if less == pivot else r["b_id"]]
                lines.append(f"     {more} > {less}: {fm['fact']}  |  {fl['fact']}")
        # Facts with no counterpart in any aligned section of the other language.
        a_secs = {s["a_section"] for s in al["pairs"]}
        b_secs = {s["b_section"] for s in al["pairs"]}
        solo_a = [f for f in facts[pivot].values() if f["section"] in a_secs and f["id"] not in linked_a]
        solo_b = [f for f in facts[lb].values() if f["section"] in b_secs and f["id"] not in linked_b]
        for lang, solo in ((pivot, solo_a), (lb, solo_b)):
            lines.append(f"  -- only in {lang}, within aligned sections: {len(solo)} facts")
            for f in solo[:max_items]:
                lines.append(f"     [{sec_title[lang].get(f['section'], '?')[:28]}] {f['fact']}")
                lines.append(f"         «{f['quote'][:150]}»")
        for key, lang in (("only_pivot", pivot), ("only_other", lb)):
            if al[key]:
                lines.append(f"  -- sections only in {lang} (cat. 3): " + "; ".join(f"{s['title']} ({s['chars']} chars)" for s in al[key][:12]))
    return "\n".join(lines)
