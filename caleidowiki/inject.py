"""Injected falsehoods: how many does layer 1 find?

The golden set contains very few real contrasts, too few to measure recall.
Here the real lead of one language is taken, one sentence is altered with an
error whose answer is known (a date, a number, a place, a name, a negated
fact, a shift of perspective) and the comparison is run again. Every
injection touches a fact that other languages report: the "targets" are the
facts of the other languages that should now come out as contrasting.

Measures: recall (injection flagged as a contrast or a perspective against at
least one target), where it is lost (extraction/retrieval or judgment), and
new false alarms on untouched sentences. Articles are split into "dev" (may
be inspected to improve the prompts) and "test" (only the number is looked
at). The altered sentences must never end up in a prompt as an example.

The miss cause "non recuperata" (not retrieved) is stored in
injection_results_<tag>.json and kept as it is for compatibility; the text
summary translates it.
"""

from __future__ import annotations

import json
from pathlib import Path

from .wiki import Page

FLAG = {"contradiction", "perspective"}
NOT_RETRIEVED = "non recuperata"   # stored value: the pair never reached the judge
_CAUSE_LABELS = {NOT_RETRIEVED: "not retrieved"}


def load_pages(data_dir: Path, qid: str, client=None) -> dict[str, Page]:
    """The pages of the saved run, in the same order and at the same revisions
    as incipit.json (from the .wiki file if present, otherwise from the client
    cache: the lead revision may be newer than the fetched one)."""
    d = Path(data_dir) / qid
    saved = json.loads((d / "incipit.json").read_text(encoding="utf-8"))["languages"]
    pages = {}
    for lang, v in saved.items():
        f = d / f"{lang}.{v['revid']}.wiki"
        if f.exists():
            pages[lang] = Page(lang, v["title"], 0, v["revid"], "", f.read_text(encoding="utf-8"))
        elif client is not None:
            pages[lang] = client.page(lang, v["title"], v["revid"])
        else:
            raise FileNotFoundError(f"{f}: revision not saved and no client to download it")
    return pages


def apply(sentences: list[str], injections: list[dict]) -> list[str]:
    out = list(sentences)
    for inj in injections:
        i = inj["sent"] - 1
        if inj["old"] not in out[i]:
            raise ValueError(f"{inj['id']}: text to replace not found in sentence {inj['sent']}")
        out[i] = out[i].replace(inj["old"], inj["new"], 1)
    return out


def _flags(res: dict, lang: str) -> list[dict]:
    """Contrasts and perspectives involving `lang`, seen from its side:
    sentences of the `lang` fact, language and id of the fact on the other side."""
    sent = {f["id"]: f["sent"] for f in res["languages"][lang]["facts"]}
    out = []
    for r in res["relations"]:
        if r["relation"] not in FLAG:
            continue
        if r["a_lang"] == lang:
            out.append({"sent": sent[r["a_id"]], "id": r["a_id"], "other": (r["b_lang"], r["b_id"]), "r": r})
        elif r["b_lang"] == lang:
            out.append({"sent": sent[r["b_id"]], "id": r["b_id"], "other": (r["a_lang"], r["a_id"]), "r": r})
    return out


def _pair_state(res: dict, lang: str, fid: int, other: tuple[str, int]) -> str:
    """What happened to the pair (fact of lang, target fact): the relation
    given, "none" if it was judged unrelated, or NOT_RETRIEVED if it never
    reached the judge."""
    ol, oid = other
    for r in res["relations"]:
        if (r["a_lang"], r["a_id"], r["b_lang"], r["b_id"]) in ((lang, fid, ol, oid), (ol, oid, lang, fid)):
            return r["relation"]
    c = res["candidates"]
    if f"{lang}-{ol}" in c:
        return "none" if oid in c[f"{lang}-{ol}"].get(str(fid), []) else NOT_RETRIEVED
    return "none" if fid in c.get(f"{ol}-{lang}", {}).get(str(oid), []) else NOT_RETRIEVED


def score(base: dict, alt: dict, lang: str, injections: list[dict]) -> dict:
    facts = {l: {f["id"]: f for f in v["facts"]} for l, v in alt["languages"].items()}
    base_keys = {(tuple(f["sent"]), f["other"]) for f in _flags(base, lang)}
    flags = _flags(alt, lang)
    touched = {inj["sent"] for inj in injections}
    rows = []
    for inj in injections:
        targets = {(l, i) for l, i in inj["targets"]}
        here = [f for f in flags if inj["sent"] in f["sent"]]
        hit = [f for f in here if f["other"] in targets and (tuple(f["sent"]), f["other"]) not in base_keys]
        extra = [f for f in here if f["other"] not in targets and (tuple(f["sent"]), f["other"]) not in base_keys]
        # For missed targets: the best pair between the facts of the altered sentence and the target.
        missed = {}
        mine = [f for f in facts[lang].values() if inj["sent"] in f["sent"]]
        for t in sorted(targets - {f["other"] for f in hit}):
            states = [_pair_state(alt, lang, f["id"], t) for f in mine]
            judged = [s for s in states if s != NOT_RETRIEVED]
            missed[f"{t[0]}{t[1]}"] = (sorted(judged, key=lambda s: s == "none")[0] if judged else NOT_RETRIEVED)
        rows.append({"id": inj["id"], "kind": inj["kind"], "found": bool(hit),
                     "labels": sorted({f["r"]["relation"] for f in hit}),
                     "target_langs": len({l for l, _ in targets}), "hit_langs": len({f["other"][0] for f in hit}),
                     "missed": missed,
                     "facts": [f["fact"] for f in mine],
                     "extra": [{"mine": facts[lang][f["id"]]["fact"], "other": f"{f['other'][0]}: " + facts[f["other"][0]][f["other"][1]]["fact"],
                                "relation": f["r"]["relation"]} for f in extra]})
    false_alarms = [{"mine": facts[lang][f["id"]]["fact"], "other": f"{f['other'][0]}: " + facts[f["other"][0]][f["other"][1]]["fact"],
                     "relation": f["r"]["relation"]}
                    for f in flags if not (set(f["sent"]) & touched) and (tuple(f["sent"]), f["other"]) not in base_keys]
    return {"rows": rows, "false_alarms": false_alarms}


def run_all(spec: dict, data_dir: Path, llm, embedder, log=print, split: str | None = None, client=None, **kw) -> dict:
    """For every (article, language) with injections: a base run (from the
    cache) and a run with the altered lead; a score for every injection."""
    from .incipit import run
    from .text import lead_text, split_sentences
    groups: dict[tuple[str, str], list[dict]] = {}
    for inj in spec["injections"]:
        if split and spec["split"].get(inj["qid"], "dev") != split:
            continue
        groups.setdefault((inj["qid"], inj["lang"]), []).append(inj)
    out = []
    bases: dict[str, dict] = {}
    for (qid, lang), injs in groups.items():
        pages = load_pages(data_dir, qid, client)
        if qid not in bases:
            bases[qid] = run(pages, llm, embedder, **kw)
        sents = apply(split_sentences(lead_text(pages[lang].wikitext, lang)), injs)
        alt = run(pages, llm, embedder, sentences={lang: sents}, **kw)
        sc = score(bases[qid], alt, lang, injs)
        split = spec["split"].get(qid, "dev")
        for r in sc["rows"]:
            r.update(qid=qid, lang=lang, split=split)
        out.append({"qid": qid, "lang": lang, "split": split, **sc})
        if log:
            log(f"  {qid} {lang}: {sum(r['found'] for r in sc['rows'])}/{len(injs)} found, "
                f"{len(sc['false_alarms'])} new false alarms   [{llm.cost_usd():.3f} $]")
    return {"groups": out, "bases": bases}


def summary(result: dict, detail_splits=("dev",)) -> str:
    rows = [r for g in result["groups"] for r in g["rows"]]
    lines = []
    for split in ("dev", "test", None):
        rs = [r for r in rows if split is None or r["split"] == split]
        if not rs:
            continue
        lines.append(f"== {split or 'all'}: {sum(r['found'] for r in rs)}/{len(rs)} injections flagged")
        for kind in sorted({r["kind"] for r in rs}):
            k = [r for r in rs if r["kind"] == kind]
            labels = [l for r in k for l in r["labels"]]
            lines.append(f"   {kind:9s} {sum(r['found'] for r in k)}/{len(k)}"
                         f"   (contradiction {labels.count('contradiction')}, perspective {labels.count('perspective')})")
        tl, hl = sum(r["target_langs"] for r in rs), sum(r["hit_langs"] for r in rs)
        lines.append(f"   per target language: {hl}/{tl}")
        missed = [_CAUSE_LABELS.get(s, s) for r in rs for s in r["missed"].values()]
        lines.append("   missed targets, by cause: " + ", ".join(f"{s} {missed.count(s)}" for s in sorted(set(missed), key=lambda s: (-missed.count(s), s))))
        fa = sum(len(g["false_alarms"]) for g in result["groups"] if split is None or g["split"] == split)
        ex = sum(len(r["extra"]) for r in rs)
        lines.append(f"   new false alarms on untouched sentences: {fa}; extra flags on the altered sentences: {ex}")
    for g in result["groups"]:
        if g["split"] not in detail_splits:
            continue
        lines.append(f"\n-- {g['qid']} {g['lang']}")
        for r in g["rows"]:
            lines.append(f"  [{'x' if r['found'] else ' '}] {r['id']} ({r['kind']}) {'/'.join(r['labels'])}  {r['hit_langs']}/{r['target_langs']} languages")
            if r["missed"]:
                lines.append("        missed: " + ", ".join(f"{k}={_CAUSE_LABELS.get(v, v)}" for k, v in r["missed"].items()))
            if not r["found"]:
                for f in r["facts"]:
                    lines.append(f"        extracted fact: {f}")
            for e in r["extra"]:
                lines.append(f"        extra [{e['relation']}]: {e['mine']}  ||  {e['other']}")
        for e in g["false_alarms"]:
            lines.append(f"  false alarm [{e['relation']}]: {e['mine']}  ||  {e['other']}")
    return "\n".join(lines)
