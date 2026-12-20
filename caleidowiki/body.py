"""Layer 2: the article body, by aligned sections.

Never everything against everything (docs/DESIGN.md, "Architecture"): only the
pairs of sections that layer 0 aligned between the pivot language and each of
the others are compared. Each section is extracted once (facts in English with
a quotation rebuilt by the code, as in layer 1), with tables rendered as rows;
then, for each pair of sections, LaBSE candidates and the six-relation
judgment. Sections without a counterpart remain category 3 from layer 0 and
cost nothing.

The lead is stored as a section with index 0 and the title "(incipit)"; that
title is a stored value and is kept as it is for compatibility.
"""

from __future__ import annotations

import numpy as np

from functools import partial

from .align import align, candidate_sections, content_vectors, is_service, subtree
from .facts import extract_facts, judge_pairs
from .incipit import MERGE, _candidates, contrast_topics
from .llm import LLM, parallel
from .sections import parse_sections
from .text import lead_text, section_text, split_sentences
from .wiki import Page

CHUNK = 45          # sentences per extraction request
MIN_CHARS = 80      # shorter sections are not extracted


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


def _section_facts(llm: LLM, lang: str, page: Page, secs: list, sec, next_id: int) -> tuple[dict, list[dict]]:
    """Facts of a section (including subsections), numbered from next_id."""
    text, sents, chunks = _chunks(lang, page, secs, sec)
    facts: list[dict] = []
    for i, chunk, where in chunks:
        for f in extract_facts(llm, lang, page.title, chunk, where=where):
            f = dict(f, id=next_id + len(facts), sent=[s + i for s in f["sent"]], section=sec.index)
            facts.append(f)
    info = {"index": sec.index, "title": sec.title, "path": sec.path, "chars": len(text),
            "sentences": sents, "fact_ids": [f["id"] for f in facts]}
    return info, facts


def run(pages: dict[str, Page], pivot: str, llm: LLM, embedder, qids_for, db=None, threshold: float = 0.4,
        k: int = 3, min_sim: float = 0.35, judge_llm: LLM | None = None, workers: int = 6,
        cross_min_sim: float = 0.5, judge_mode: str = "best", log=None) -> dict:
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

    # 2. Extraction: every aligned section, once per language. First all
    # requests in parallel (responses go into the cache), then assembly in
    # order, reading them back from the cache: the same ids on every run.
    jobs = [(l, pages[l].title, chunk, where)
            for l in langs for s in candidate_sections(l, secs[l]) if s.index in needed[l]
            for _, chunk, where in _chunks(l, pages[l], secs[l], s)[2]]
    if log:
        log(f"  {len(jobs)} chunks to extract, {workers} requests at a time")
    parallel(lambda j: extract_facts(llm, j[0], j[1], j[2], where=j[3]), jobs, workers)
    facts: dict[str, list[dict]] = {l: [] for l in langs}
    sections: dict[str, dict[int, dict]] = {l: {} for l in langs}
    for l in langs:
        for s in candidate_sections(l, secs[l]):
            if s.index not in needed[l]:
                continue
            info, fs = _section_facts(llm, l, pages[l], secs[l], s, len(facts[l]) + 1)
            sections[l][s.index] = info
            facts[l].extend(fs)
        if log:
            log(f"  {l}: {len(sections[l])} sections, {sum(len(x['sentences']) for x in sections[l].values())} sentences, {len(facts[l])} facts")

    # 2b. The leads, appended last (the ids of body facts do not change). A
    # lead summarizes the body: a sentence in the French lead may contradict an
    # English section, and a lead-to-lead comparison would never see it.
    leads: dict[str, list[str]] = {l: split_sentences(lead_text(pages[l].wikitext, l)) for l in langs}
    parallel(lambda l: extract_facts(llm, l, pages[l].title, leads[l]) if leads[l] else [], langs, workers)
    for l in langs:
        lf = extract_facts(llm, l, pages[l].title, leads[l]) if leads[l] else []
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

    # 3. Judgment, only within aligned pairs of sections. Here too, first in
    # parallel, then in order from the cache.
    def _pair_inputs(lb, p):
        sa, sb = sections[pivot].get(p.a_index), sections[lb].get(p.b_index)
        if not sa or not sb:
            return None
        fa = [by_id[pivot][i] for i in sa["fact_ids"]]
        fb = [by_id[lb][i] for i in sb["fact_ids"]]
        if not fa or not fb:
            return None
        cands = _candidates({f["id"]: vecs[pivot][f["id"]] for f in fa if f["id"] in vecs[pivot]},
                            {f["id"]: vecs[lb][f["id"]] for f in fb if f["id"] in vecs[lb]}, k, min_sim)
        return lb, fa, fb, cands

    jjobs = [x for lb in langs[1:] for p in aligned[lb]["pairs"] if (x := _pair_inputs(lb, p))]
    if log:
        log(f"  {len(jjobs)} pairs of sections to judge")
    parallel(lambda j: jp(judge_llm or llm, pivot, j[1], j[0], j[2], j[3]), jjobs, workers)

    relations: list[dict] = []
    pair_stats: dict[str, list[dict]] = {}
    for lb in langs[1:]:
        stats = []
        for p in aligned[lb]["pairs"]:
            sa, sb = sections[pivot].get(p.a_index), sections[lb].get(p.b_index)
            if not sa or not sb:
                continue
            fa = [by_id[pivot][i] for i in sa["fact_ids"]]
            fb = [by_id[lb][i] for i in sb["fact_ids"]]
            cands = _candidates({f["id"]: vecs[pivot][f["id"]] for f in fa if f["id"] in vecs[pivot]},
                                {f["id"]: vecs[lb][f["id"]] for f in fb if f["id"] in vecs[lb]}, k, min_sim)
            js = jp(judge_llm or llm, pivot, fa, lb, fb, cands) if fa and fb else []
            rel = [dict(a_lang=pivot, b_lang=lb, a_section=p.a_index, b_section=p.b_index, **j)
                   for j in js if j["relation"] != "none"]
            relations.extend(rel)
            stats.append({"a_section": p.a_index, "b_section": p.b_index, "a_title": p.a_title, "b_title": p.b_title,
                          "score": p.score, "a_facts": len(fa), "b_facts": len(fb),
                          "linked_a": len({r["a_id"] for r in rel}), "linked_b": len({r["b_id"] for r in rel}),
                          "contrasts": sum(1 for r in rel if r["relation"] == "contradiction")})
        pair_stats[lb] = stats
        if log:
            log(f"  {pivot}-{lb}: {len(stats)} pairs of sections, {sum(s['linked_a'] for s in stats)} linked facts, "
                f"{sum(s['contrasts'] for s in stats)} contrasts")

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
        return la, lb, fa, fb, cands

    cjobs = [x for lb in langs[1:] for x in (_cross(lb, pivot), _cross(pivot, lb)) if x]
    parallel(lambda j: jp(judge_llm or llm, j[0], j[2], j[1], j[3], j[4]), cjobs, workers)
    cross_n = cross_c = 0
    for la, lb, fa, fb, cands in cjobs:
        for j in jp(judge_llm or llm, la, fa, lb, fb, cands):
            if j["relation"] == "none":
                continue
            relations.append(dict(a_lang=la, b_lang=lb, a_section=0, b_section=by_id[lb][j["b_id"]]["section"], cross=True, **j))
            cross_n += 1
            cross_c += j["relation"] == "contradiction"
    if log:
        log(f"  lead versus body: {len(cjobs)} comparisons, {cross_n} relations, {cross_c} contrasts")

    return {
        "pivot": pivot,
        "languages": {l: {"title": pages[l].title, "revid": pages[l].revid, "url": pages[l].url,
                          "sections": list(sections[l].values()), "facts": facts[l]} for l in langs},
        "aligned": {lb: {"pairs": pair_stats[lb],
                         "only_pivot": [{"title": s.title, "chars": s.chars} for s in aligned[lb]["only_pivot"]],
                         "only_other": [{"title": s.title, "chars": s.chars} for s in aligned[lb]["only_other"]]}
                    for lb in langs[1:]},
        "relations": relations,
        "contrasts": [r for r in relations if r["relation"] == "contradiction"],
        "contrast_topics": contrast_topics(langs, facts, relations),
        "params": {"k": k, "min_sim": min_sim, "threshold": threshold, "model": llm.model,
                   "judge_model": (judge_llm or llm).model, "judge_mode": judge_mode},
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

    persp = [r for r in res["relations"] if r["relation"] == "perspective"]
    lines.append(f"\n== Difference of perspective (cat. 5): {len(persp)} pairs")
    for r in persp[:max_items * 3]:
        lines.append(f"  {r['a_lang']}: {facts[r['a_lang']][r['a_id']]['fact']}")
        lines.append(f"  {r['b_lang']}: {facts[r['b_lang']][r['b_id']]['fact']}")

    for lb in langs[1:]:
        al = res["aligned"][lb]
        lines.append(f"\n== {pivot} <-> {lb}: {len(al['pairs'])} pairs of sections")
        linked_a = {r["a_id"] for r in res["relations"] if r["b_lang"] == lb}
        linked_b = {r["b_id"] for r in res["relations"] if r["b_lang"] == lb}
        for s in al["pairs"]:
            lines.append(f"  {s['a_title'][:34]:34} <-> {s['b_title'][:34]:34} {pivot} {s['a_facts']:3} facts ({s['linked_a']} linked), "
                         f"{lb} {s['b_facts']:3} ({s['linked_b']} linked), contrasts {s['contrasts']}")
        spec = [r for r in res["relations"] if r["b_lang"] == lb and r["relation"] in ("a_more_specific", "b_more_specific")]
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
