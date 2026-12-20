"""Lists of works compared as lists: title and year, without a model.

Bibliographies are compared mechanically as lists of (title, year) pairs
(docs/DESIGN.md, "Architecture"). An article about a writer, film-maker or
scientist has lists of works, and each language puts them under different
sections (by genre, by series, chronologically), so section alignment never
brings them together. Here every list item anywhere in the article that has an
italic title and a year is collected; titles are matched across languages when
they coincide (translated lists nearly always give the original title); if two
languages give the same title years with nothing in common, that is a
contrast that can be checked on the "date" field.

Conservative by construction: an item with several years (original edition
and translation) agrees with any language that gives one of them.
"""

from __future__ import annotations

import re
import unicodedata

from .sections import parse_sections

_ITEM = re.compile(r"^[*#:;]+[ \t]*(.+)$", re.M)
_REF = re.compile(r"<ref[^>/]*/>|<ref[^>]*>.*?</ref>", re.S | re.I)
_ITALIC = re.compile(r"'{2,5}(.+?)'{2,5}")
_YEAR = re.compile(r"(?<![\d-])(1[5-9]\d\d|20[0-4]\d)(?![\d])")
_LINK = re.compile(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]")
_TPL = re.compile(r"\{\{[^{}]*\}\}")


def norm(title: str) -> str:
    t = unicodedata.normalize("NFKD", title)
    t = "".join(c for c in t if not unicodedata.combining(c)).casefold()
    t = re.sub(r"[^a-z0-9а-яё一-龥ぁ-んァ-ン]+", " ", t).strip()
    return re.sub(r"^the ", "", t)


# A year next to a title may belong to the work, to an award or to an
# adaptation: only items of the same kind are compared, and the kind is decided
# by the title of the section they appear in. The kind values ("opere" = works,
# "premi" = awards, "adattamenti" = adaptations) are stored in works.json and
# kept as they are for compatibility with existing data.
_AWARD = re.compile(r"award|recognition|honou?r|prize|premi|riconosciment|auszeichnung|preis|ehrung|honores|galard|nagrod|"
                    r"prijzen|prijs|récompens|distinction|prix|наград|премии|受賞", re.I)
_ADAPT = re.compile(r"film|cinema|cinéma|televis|télévis|fernseh|adapta|adatta|verfilm|película|ekraniz|serie|"
                    r"video ?game|jeu vidéo|videogio|videojuego|radio|music|musik|экраниз|映画|テレビ", re.I)


KIND_LABELS = {"opere": "works", "premi": "awards", "adattamenti": "adaptations"}


def kind(section: str) -> str:
    if _AWARD.search(section):
        return "premi"
    if _ADAPT.search(section):
        return "adattamenti"
    return "opere"


def _plain(s: str) -> str:
    s = _LINK.sub(r"\1", s)
    s = _TPL.sub("", s)
    return re.sub(r"\s+", " ", s.replace("'''", "").replace("''", "")).strip()


def page_works(wikitext: str) -> dict[str, dict]:
    """normalized title -> {title, years, lines: [{section, text}]} for every list item."""
    secs = parse_sections(wikitext)
    out: dict[str, dict] = {}
    text = _REF.sub("", wikitext)
    # Offsets shift once footnotes are removed: look up the section on the cleaned text.
    heads = [(m.start(), m.group(2)) for m in re.finditer(r"^(={2,6})[ \t]*(.+?)[ \t]*\1[ \t]*$", text, re.M)]
    for m in _ITEM.finditer(text):
        line = m.group(1)
        titles = [_plain(t) for t in _ITALIC.findall(_LINK.sub(r"\1", line))]
        titles = [t for t in titles if 2 <= len(t) <= 120]
        years = set(_YEAR.findall(_TPL.sub("", line)))
        if not titles or not years:
            continue
        section = next((h for p, h in reversed(heads) if p <= m.start()), "")
        # The kind looks at every section title above the item, up to level 2.
        above = " / ".join(h for p, h in heads if p <= m.start())[-200:] if heads else ""
        kd = kind(_plain(section)) if kind(_plain(section)) != "opere" else kind(_plain(above.split(" / ")[-2]) if above.count(" / ") else "")
        for t in titles:
            k = norm(t)
            if len(k) < 3:
                continue
            k = f"{kd}\t{k}"
            e = out.setdefault(k, {"title": t, "kind": kd, "years": set(), "lines": []})
            e["years"] |= years
            if len(e["lines"]) < 3:
                e["lines"].append({"section": _plain(section), "text": _plain(line)[:300]})
    del secs
    return out


def compare_pages(pivot: str, pages: dict[str, str]) -> dict:
    """pages: language -> wikitext. Titles present in at least two languages with incompatible years."""
    works = {l: page_works(w) for l, w in pages.items()}
    langs = [pivot] + [l for l in pages if l != pivot] if pivot in pages else list(pages)
    keys: dict[str, list[str]] = {}
    for l in langs:
        for k in works[l]:
            keys.setdefault(k, []).append(l)
    shared = {k: ls for k, ls in keys.items() if len(ls) >= 2}
    contrasts = []
    for k, ls in shared.items():
        ys = {l: works[l][k]["years"] for l in ls}
        # Contrast: some pair of languages has no year in common.
        if not any(not (ys[a] & ys[b]) for i, a in enumerate(ls) for b in ls[i + 1:]):
            continue
        first = ls[0]
        contrasts.append({
            "title": works[first][k]["title"], "kind": works[first][k]["kind"],
            "languages": [{"lang": l, "years": sorted(ys[l]), "title": works[l][k]["title"],
                           "section": works[l][k]["lines"][0]["section"], "line": works[l][k]["lines"][0]["text"]} for l in ls],
        })
    contrasts.sort(key=lambda c: (-len(c["languages"]), c["title"]))
    return {"pivot": pivot, "items": {l: len(works[l]) for l in langs}, "shared_titles": len(shared),
            "agreeing_titles": len(shared) - len(contrasts), "contrasts": contrasts}


def report(res: dict) -> str:
    lines = ["== Works with title and year in lists, per language: " + ", ".join(f"{l} {n}" for l, n in res["items"].items()),
             f"== Titles present in at least two languages: {res['shared_titles']}; with the same years {res['agreeing_titles']}, "
             f"with incompatible years {len(res['contrasts'])}"]
    for c in res["contrasts"]:
        lines.append(f"\n  {c['title']}  ({KIND_LABELS.get(c['kind'], c['kind'])})")
        for l in c["languages"]:
            lines.append(f"      {l['lang']}: {', '.join(l['years'])}   [{l['section'][:30]}] {l['line'][:150]}")
    return "\n".join(lines)
