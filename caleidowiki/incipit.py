"""Layer 1: a facts × languages matrix over the leads.

For each language: lead as plain text -> numbered sentences -> facts in English
with a verbatim quotation (extraction, one language per request). For each
pair of languages: candidates by similarity (LaBSE on the English facts), then
a pairwise judgment with six relations. Facts related by "same" / "more
specific" are grouped into clusters: a cluster present in N languages is
category 1, in 1-2 languages category 2; a "contradiction" is category 4; a
"hedged" fact is category 6 (docs/DESIGN.md, "Categories of difference").
"""

from __future__ import annotations

import numpy as np

from .facts import extract_facts, judge_pairs, mark_doubts, verify_contrasts
from . import __version__
from .llm import LLM, parallel
from .text import lead_text, split_sentences
from .wiki import Page

MERGE = {"same", "a_more_specific", "b_more_specific"}


def _candidates(vec_a: dict[int, np.ndarray], vec_b: dict[int, np.ndarray], k: int, min_sim: float) -> dict[int, list[int]]:
    """For each fact of A, the k nearest facts of B, with a hubness
    correction: each candidate's mean similarity to all facts of A is
    subtracted, so facts that name the subject do not attract everything."""
    if not vec_a or not vec_b:
        return {a: [] for a in vec_a}
    ids_a, ids_b = list(vec_a), list(vec_b)
    A = np.stack([vec_a[i] for i in ids_a])
    B = np.stack([vec_b[i] for i in ids_b])
    S = A @ B.T
    hub = S.mean(axis=0, keepdims=True)
    adj = S - 0.5 * hub
    out: dict[int, list[int]] = {}
    for i, a in enumerate(ids_a):
        order = np.argsort(-adj[i])[:k]
        out[a] = [ids_b[j] for j in order if S[i, j] >= min_sim]
    return out


class _UF:
    def __init__(self):
        self.p: dict[tuple, tuple] = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


def run(pages: dict[str, Page], llm: LLM, embedder, k: int = 3, min_sim: float = 0.35, judge_llm: LLM | None = None,
        judge_batch: int = 40, judge_max_tokens: int = 8000, judge_mode: str = "best", workers: int = 6, log=None,
        sentences: dict[str, list[str]] | None = None, verify: bool = False) -> dict:
    """`verify`: second check of the contradictions with the original sentences
    (facts.verify_contrasts). `sentences` replaces the lead sentences of a language: it is used only by
    the injected-falsehood test (inject.py), never by the normal command."""
    langs = list(pages)
    out_langs: dict[str, dict] = {}
    facts: dict[str, list[dict]] = {}
    for lang in langs:
        p = pages[lang]
        text = lead_text(p.wikitext, lang)
        sents = (sentences or {}).get(lang) or split_sentences(text)
        fs = extract_facts(llm, lang, p.title, sents) if sents else []
        facts[lang] = fs
        out_langs[lang] = {"title": p.title, "revid": p.revid, "url": p.url, "lead_text": text,
                           "sentences": sents, "facts": fs}
        if log:
            log(f"  {lang}: {len(sents)} sentences, {len(fs)} facts")

    vecs: dict[str, dict[int, np.ndarray]] = {}
    for lang in langs:
        texts = [f["fact"] for f in facts[lang]]
        v = embedder.vectors(texts) if texts else {}
        vecs[lang] = {f["id"]: v[f["fact"]] for f in facts[lang] if f["fact"] in v}

    # First all judgments in parallel (they go into the cache), then assembly in order.
    def _judge(la, lb):
        return judge_pairs(judge_llm or llm, la, facts[la], lb, facts[lb], _candidates(vecs[la], vecs[lb], k, min_sim),
                           batch=judge_batch, max_tokens=judge_max_tokens, mode=judge_mode)

    parallel(lambda ab: _judge(*ab), [(la, lb) for i, la in enumerate(langs) for lb in langs[i + 1:]], workers)

    relations: list[dict] = []
    candidates: dict[str, dict[str, list[int]]] = {}   # "a-b" -> {a_id: [b_id…]}
    uf = _UF()
    for i, la in enumerate(langs):
        for lb in langs[i + 1:]:
            cands = _candidates(vecs[la], vecs[lb], k, min_sim)
            candidates[f"{la}-{lb}"] = {str(a): b for a, b in cands.items()}
            js = _judge(la, lb)
            for j in js:
                rel = j["relation"]
                if rel == "none":
                    continue
                relations.append({"a_lang": la, "b_lang": lb, **j})
                if rel in MERGE:
                    uf.union((la, j["a_id"]), (lb, j["b_id"]))
            if log:
                n = sum(1 for j in js if j["relation"] != "none")
                c = sum(1 for j in js if j["relation"] == "contradiction")
                log(f"  {la}-{lb}: {n} relations, {c} contrasts")

    if verify:
        found = verify_contrasts(judge_llm or llm, relations, {l: {f["id"]: f for f in fs} for l, fs in facts.items()})
        mark_doubts(found)
        if log:
            log(f"  second check: {len(found)} contrasts to check")

    # Clusters: every fact belongs to one; singletons are one-language clusters.
    groups: dict[tuple, dict[str, list[int]]] = {}
    for lang in langs:
        for f in facts[lang]:
            root = uf.find((lang, f["id"]))
            groups.setdefault(root, {}).setdefault(lang, []).append(f["id"])
    clusters = []
    for n, (root, members) in enumerate(sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))):
        # Label: the fact from the first language in request order (the pivot).
        first = next(l for l in langs if l in members)
        label = next(f["fact"] for f in facts[first] if f["id"] == members[first][0])
        clusters.append({"id": n + 1, "n_langs": len(members), "label": label, "members": members})

    contrasts = [r for r in relations if r["relation"] == "contradiction"]
    hedged = [{"lang": lang, "id": f["id"], "fact": f["fact"], "quote": f["quote"]}
              for lang in langs for f in facts[lang] if f["hedged"]]
    return {"languages": out_langs, "relations": relations, "candidates": candidates, "clusters": clusters,
            "contrasts": contrasts, "contrast_topics": contrast_topics(langs, facts, relations),
            "hedged": hedged, "params": {"k": k, "min_sim": min_sim, "model": llm.model, "judge_model": (judge_llm or llm).model, "judge_mode": judge_mode,
                                          "verified": verify, "version": __version__}}


def contrast_topics(langs: list[str], facts: dict[str, list[dict]], relations: list[dict]) -> list[dict]:
    """The same contrast ("reigned from 360" versus "from 361") repeats for every
    pair of languages: here it is grouped by topic. Facts joined by same /
    more_specific / contradiction form a topic; for every topic with at least
    one contrast, the value each language gives is listed with its sentence.
    Contrasts the second check doubts form topics of their own ("doubts"), one
    for each pair of topics they would join."""
    uf = _UF()
    for r in relations:
        if r["relation"] in MERGE | {"contradiction"} and not r.get("doubt"):
            uf.union((r["a_lang"], r["a_id"]), (r["b_lang"], r["b_id"]))
    by_topic: dict[tuple, list[dict]] = {}      # (root, doubtful) -> contradictions
    for r in relations:
        if r["relation"] == "contradiction":
            ends = frozenset(uf.find((r[f"{s}_lang"], r[f"{s}_id"])) for s in "ab")     # one only, unless doubtful
            by_topic.setdefault((ends, bool(r.get("doubt"))), []).append(r)
    out = []
    for (ends, doubtful), rs in by_topic.items():
        values: dict[str, dict[str, str]] = {}   # lang -> value -> quote
        for r in rs:
            for lang, fid, val in ((r["a_lang"], r["a_id"], r["a_value"]), (r["b_lang"], r["b_id"], r["b_value"])):
                q = next(f["quote"] for f in facts[lang] if f["id"] == fid)
                values.setdefault(lang, {}).setdefault(str(val), q)
        fields = sorted({r["field"] for r in rs}, key=lambda f: -sum(1 for r in rs if r["field"] == f))
        label = next(f["fact"] for lang in langs for f in facts[lang] if lang in values and (lang, f["id"]) in uf.p and uf.find((lang, f["id"])) in ends)
        out.append({"field": fields[0], "fields": fields, "label": label, "n_pairs": len(rs),
                    **({"doubts": list(dict.fromkeys(r["doubt"] for r in rs))} if doubtful else {}),
                    **({"rank": min(r["rank"] for r in rs if r.get("rank"))} if any(r.get("rank") for r in rs) else {}),
                    "languages": [{"lang": l, "values": [{"value": v, "quote": q} for v, q in values[l].items()]} for l in langs if l in values]})
    return sorted(out, key=lambda t: ("doubts" in t, t.get("rank", 999), -t["n_pairs"]))


def report(result: dict, pivot: str, max_items: int = 40) -> str:
    langs = list(result["languages"])
    facts = {l: {f["id"]: f for f in result["languages"][l]["facts"]} for l in langs}
    lines: list[str] = []
    n_all = len(langs)
    lines.append("== Facts per language")
    for l in langs:
        lines.append(f"  {l}: {len(facts[l])} facts from {len(result['languages'][l]['sentences'])} sentences")

    # "Shared" = in at least 3 languages, or in all of them if there are fewer than 3;
    # "rare" = in 1-2 languages but not in all.
    need = min(3, n_all)
    shared = [c for c in result["clusters"] if c["n_langs"] >= need]
    lines.append(f"\n== Shared (cat. 1): {len(shared)} facts in at least {need} of {n_all} languages")
    for c in shared[:max_items]:
        lines.append(f"  [{c['n_langs']}/{n_all}] {c['label']}  ({', '.join(c['members'])})")

    rare = [c for c in result["clusters"] if c["n_langs"] <= 2 and c["n_langs"] < n_all]
    lines.append(f"\n== Rare (cat. 2): {len(rare)} facts in 1-2 languages")
    for c in rare[:max_items]:
        l = next(iter(c["members"]))
        q = facts[l][c["members"][l][0]]["quote"]
        lines.append(f"  [{', '.join(c['members'])}] {c['label']}")
        lines.append(f"      «{q[:160]}»")

    topics = result.get("contrast_topics", [])
    lines.append(f"\n== Verifiable contrasts (cat. 4): {len(topics)} topics, {len(result['contrasts'])} language pairs")
    for t in topics:
        lines.append(f"  [{t['field']}] {t['label']}")
        for lv in t["languages"]:
            # The model sometimes quotes the whole fact as the value: show the shortest ones.
            vals = " / ".join(f"«{v['value']}»" for v in sorted(lv["values"], key=lambda v: len(v["value"]))[:2])
            lines.append(f"      {lv['lang']}: {vals}")
            lines.append(f"          {lv['values'][0]['quote'][:170]}")

    persp = [r for r in result["relations"] if r["relation"] == "perspective"]
    lines.append(f"\n== Difference of perspective (cat. 5): {len(persp)} pairs")
    for r in persp[:max_items]:
        fa, fb = facts[r["a_lang"]][r["a_id"]], facts[r["b_lang"]][r["b_id"]]
        lines.append(f"  {r['a_lang']}: {fa['fact']}")
        lines.append(f"  {r['b_lang']}: {fb['fact']}")

    spec = [r for r in result["relations"] if r["relation"] in ("a_more_specific", "b_more_specific")]
    lines.append(f"\n== More specific in one language: {len(spec)} pairs")
    for r in spec[:max_items]:
        more, less = (r["a_lang"], r["b_lang"]) if r["relation"] == "a_more_specific" else (r["b_lang"], r["a_lang"])
        fm = facts[more][r["a_id"] if more == r["a_lang"] else r["b_id"]]
        fl = facts[less][r["a_id"] if less == r["a_lang"] else r["b_id"]]
        lines.append(f"  {more} > {less}: {fm['fact']}  |  {fl['fact']}")

    comp = [r for r in result["relations"] if r["relation"] == "complementary"]
    lines.append(f"\n== Same aspect, different information (complementary): {len(comp)} pairs")
    for r in comp[:max_items]:
        fa, fb = facts[r["a_lang"]][r["a_id"]], facts[r["b_lang"]][r["b_id"]]
        lines.append(f"  {r['a_lang']}: {fa['fact']}")
        lines.append(f"  {r['b_lang']}: {fb['fact']}")

    lines.append(f"\n== Stated uncertainty (cat. 6): {len(result['hedged'])}")
    for h in result["hedged"][:max_items]:
        lines.append(f"  {h['lang']}: {h['fact']}  «{h['quote'][:120]}»")
    return "\n".join(lines)
