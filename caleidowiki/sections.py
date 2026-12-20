"""Layer 0: the structure of an article from raw wikitext, without an LLM.

Each article becomes a tree of sections (level 2-6 headings, plus the lead as
an untitled level-1 section). For each section we measure size, internal
links, tables, list items, references and images. Measurements are taken on
the wikitext, not on the rendered text: they are comparable across languages
but should not be read as word counts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict

import mwparserfromhell as mwp

# File namespace prefixes in the golden-set languages (plus the canonical
# aliases). A link to a file is not a topic of the section.
FILE_PREFIXES = {
    "file", "image", "media",
    "immagine",                       # it
    "fichier",                        # fr
    "datei", "bild",                  # de
    "archivo", "imagen",              # es
    "файл", "изображение",            # ru
    "bestand", "afbeelding",          # nl
    "plik", "grafika",                # pl
    "ファイル", "画像",                 # ja
}
# Other namespaces not counted as topics (categories, sister wikis, ...).
SKIP_PREFIXES = {
    "category", "categoria", "catégorie", "kategorie", "categoría", "категория",
    "categorie", "kategoria", "カテゴリ",
    "wikipedia", "wp", "help", "aiuto", "aide", "hilfe", "ayuda", "справка",
    "template", "modello", "modèle", "vorlage", "plantilla", "шаблон", "sjabloon",
    "szablon", "テンプレート", "special", "speciale", "spécial", "spezial", "especial",
    "служебная", "speciaal", "specjalna", "特別",
    "wikt", "wiktionary", "s", "q", "b", "commons", "c", "d", "m", "meta",
    "n", "v", "voy", "species",
}

HEADING_RE = re.compile(r"^(={2,6})[ \t]*(.+?)[ \t]*\1[ \t]*$", re.M)
LIST_RE = re.compile(r"^[ \t]*[*#;:]+", re.M)
TABLE_RE = re.compile(r"^[ \t]*\{\|", re.M)
REF_RE = re.compile(r"<ref[\s>/]", re.I)


@dataclass
class Section:
    index: int               # position in document order (0 = lead)
    level: int               # 1 = lead, 2-6 = headings
    title: str               # heading text without markup ("" for the lead)
    path: list[str]          # titles from the level-2 ancestor down to this section
    start: int               # character offset in the wikitext
    end: int
    chars: int               # wikitext characters of this section only (children excluded)
    text_chars: int          # characters after stripping markup (estimate)
    links: list[str] = field(default_factory=list)   # titles of linked articles, deduplicated
    tables: int = 0
    list_items: int = 0
    refs: int = 0
    images: int = 0
    external_links: int = 0
    templates: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


def _clean_title(raw: str) -> str:
    code = mwp.parse(raw)
    # strip_code drops templates: "Au {{s-|XIX}}" would become "Au". A template
    # with a short positional parameter ({{s-|XIX}}, {{lang|la|Misopogon}}) is
    # replaced by its last positional parameter.
    for tpl in code.filter_templates(recursive=False):
        params = [str(p.value).strip() for p in tpl.params if not p.showkey]
        if params and len(params[-1]) <= 40:
            code.replace(tpl, params[-1])
    return code.strip_code(normalize=True, collapse=True).strip()


def _link_target(title: str) -> str | None:
    """Normalized title of the linked article, or None if it is not an article."""
    t = title.split("#", 1)[0].strip()
    if not t:
        return None
    if ":" in t:
        prefix = t.split(":", 1)[0].strip().lower()
        if prefix in FILE_PREFIXES or prefix in SKIP_PREFIXES:
            return None
        if len(prefix) <= 3 and prefix.isalpha():   # interwiki prefixes such as en:, fr:
            return None
    t = t.replace("_", " ")
    return t[0].upper() + t[1:]


def _is_file_link(title: str) -> bool:
    if ":" not in title:
        return False
    return title.split(":", 1)[0].strip().lower() in FILE_PREFIXES


def _measure(chunk: str, sec: Section) -> None:
    code = mwp.parse(chunk)
    seen: set[str] = set()
    for wl in code.ifilter_wikilinks():
        raw = str(wl.title)
        if _is_file_link(raw):
            sec.images += 1
            continue
        t = _link_target(raw)
        if t and t not in seen:
            seen.add(t)
            sec.links.append(t)
    sec.external_links = sum(1 for _ in code.ifilter_external_links())
    sec.templates = sum(1 for _ in code.ifilter_templates())
    sec.tables = len(TABLE_RE.findall(chunk))
    sec.list_items = len(LIST_RE.findall(chunk))
    sec.refs = len(REF_RE.findall(chunk))
    sec.chars = len(chunk)
    sec.text_chars = len(code.strip_code(normalize=True, collapse=True))


def parse_sections(wikitext: str) -> list[Section]:
    """Flattened section tree in document order."""
    heads = list(HEADING_RE.finditer(wikitext))
    bounds = [(0, 1, "", heads[0].start() if heads else len(wikitext))]
    for i, h in enumerate(heads):
        nxt = heads[i + 1].start() if i + 1 < len(heads) else len(wikitext)
        bounds.append((h.start(), len(h.group(1)), _clean_title(h.group(2)), nxt))

    sections: list[Section] = []
    stack: list[tuple[int, str]] = []       # (level, title) of the ancestors
    for idx, (start, level, title, end) in enumerate(bounds):
        while stack and stack[-1][0] >= level:
            stack.pop()
        path = [t for _, t in stack] + ([title] if level > 1 else [])
        sec = Section(idx, level, title, path, start, end, 0, 0)
        body = wikitext[start:end]
        if level > 1:
            body = body.split("\n", 1)[1] if "\n" in body else ""
        _measure(body, sec)
        sections.append(sec)
        if level > 1:
            stack.append((level, title))
    return sections


def level2_sections(sections: list[Section]) -> list[Section]:
    return [s for s in sections if s.level == 2]


def subtree_chars(sections: list[Section], sec: Section) -> int:
    """Characters of a section including its subsections."""
    total = 0
    for s in sections[sec.index:]:
        if s.index != sec.index and s.level <= sec.level:
            break
        total += s.chars
    return total
