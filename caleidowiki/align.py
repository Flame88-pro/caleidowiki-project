"""Layer 0: alignment of level-2 sections between two languages, without an LLM.

Signals, in the order we trust them:
1. The Wikimedia "Section Alignment" dataset (2022-02): the probability that
   the target title translates the source title, learned over the whole wiki.
   It covers conventions ("Opere" <-> "Bibliography") that no string
   similarity can see.
2. Jaccard similarity of links mapped to Wikidata Q-ids: two sections about
   the same entities correspond even when their titles differ.
3. Relative position in the article.
4. Titles equal after normalization (proper names, dates).
5. Title similarity with LaBSE (caleidowiki/embed.py), optional: covers rare
   and third-level titles the dataset does not know.
6. Content similarity of the sections (see _content_scores), optional.

The final score is transparent: every pair carries its components. Sections
without a counterpart are the candidates for category 3, omission
(docs/DESIGN.md, "Categories of difference").

The values of Pair.source ("dataset", "link", "embedding", "titolo" = title,
"contenuto" = content) are stored in structure.json and kept as they are for
compatibility.
"""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from dataclasses import dataclass, asdict
from pathlib import Path

from .sections import Section

# "Service" sections (notes, bibliography, external links, ...): they are aligned
# with each other through the dataset, but never count as content omissions.
SERVICE_TITLES = {
    "it": {"note", "bibliografia", "voci correlate", "altri progetti", "collegamenti esterni", "riferimenti"},
    "en": {"notes", "references", "bibliography", "see also", "external links", "further reading", "sources", "footnotes", "citations"},
    "fr": {"notes et références", "notes", "références", "bibliographie", "voir aussi", "liens externes", "annexes", "articles connexes"},
    "de": {"einzelnachweise", "literatur", "weblinks", "siehe auch", "anmerkungen", "quellen", "fußnoten"},
    "es": {"referencias", "bibliografía", "véase también", "enlaces externos", "notas", "notas y referencias"},
    "ru": {"примечания", "литература", "ссылки", "см. также", "источники", "комментарии"},
    "nl": {"referenties", "literatuur", "externe links", "zie ook", "noten", "bronnen", "voetnoten", "bronnen, noten en/of referenties"},
    "pl": {"przypisy", "bibliografia", "linki zewnętrzne", "zobacz też", "uwagi"},
    "ja": {"脚注", "出典", "注釈", "参考文献", "関連項目", "外部リンク", "注"},
}


def norm_title(t: str) -> str:
    t = unicodedata.normalize("NFKC", t).casefold()
    t = re.sub(r"[\s\W_]+", " ", t).strip()
    return t


def strip_subject(section_title: str, page_title: str) -> str:
    """Remove the words of the article title (>= 4 characters) from a section title.

    "Bioetica e religioni" in the article "Bioetica" -> "e religioni"; if
    nothing substantial is left, the title is returned unchanged.
    """
    subj = {t for t in norm_title(page_title).split() if len(t) >= 4}
    if not subj:
        return section_title
    kept = [w for w in section_title.split() if norm_title(w) not in subj]
    if not any(len(norm_title(w)) >= 3 for w in kept):
        return section_title
    return " ".join(kept)


def is_service(lang: str, title: str) -> bool:
    return norm_title(title) in SERVICE_TITLES.get(lang, set())


class AlignmentDB:
    """Lookups in the Wikimedia dataset, reduced to the languages we need (see tools/)."""

    def __init__(self, path: Path | str):
        self.db = sqlite3.connect(str(path))
        self.db.execute("PRAGMA query_only=1")
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(aligned_sections)")}
        if not {"source", "target", "source_language", "target_language", "probability"} <= cols:
            raise ValueError(f"{path}: unexpected schema {cols}")

    def lookup(self, src_lang: str, title: str, dst_lang: str) -> dict[str, float]:
        """{normalized target title: probability} for a source title."""
        # In the dataset titles are lower-case, with inner spaces preserved.
        rows = self.db.execute(
            "SELECT target, probability FROM aligned_sections "
            "WHERE source_language=? AND target_language=? AND source=?",
            (f"{src_lang}wiki", f"{dst_lang}wiki", title.strip().lower()),
        ).fetchall()
        out: dict[str, float] = {}
        for tgt, p in rows:
            k = norm_title(tgt)
            out[k] = max(out.get(k, 0.0), float(p))
        return out


@dataclass
class Pair:
    a_index: int
    b_index: int
    a_title: str
    b_title: str
    score: float
    dataset: float | None      # dataset probability, if available in either direction
    jaccard: float             # links as Q-ids
    position: float            # 1 - |pos_a - pos_b|
    same_title: bool
    title_sim: float | None    # LaBSE cosine between the titles, if computed
    source: str                # which signal produced the score: "dataset", "link", "embedding", "titolo", "contenuto"
    content_sim: float | None = None   # centred content similarity (see _content_scores), if computed

    def to_dict(self) -> dict:
        return asdict(self)


def _positions(secs: list[Section]) -> dict[int, float]:
    n = max(len(secs) - 1, 1)
    return {s.index: i / n for i, s in enumerate(secs)}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 0.0
    return len(a & b) / len(a | b)


def _children(secs: list[Section], sec: Section) -> list[Section]:
    out = []
    for s in secs[sec.index + 1:]:
        if s.level <= sec.level:
            break
        if s.level == sec.level + 1:
            out.append(s)
    return out


def subtree(secs: list[Section], sec: Section) -> list[Section]:
    """The section and all its descendants."""
    out = [sec]
    for s in secs[sec.index + 1:]:
        if s.level <= sec.level:
            break
        out.append(s)
    return out


def candidate_sections(lang: str, secs: list[Section], container_ratio: float = 0.3) -> list[Section]:
    """Sections to align: the L2 sections, except that a "container" L2 (little
    text of its own, almost everything in subsections, e.g. "Biografia" holding
    the phases of a life) is replaced by its L3 sections. This way an it article
    with a single "Biografia" can be compared with an en article that has
    "Early life", "Marriage", "Downfall" as L2 sections.
    """
    from .sections import subtree_chars
    out: list[Section] = []
    for s in secs:
        if s.level != 2:
            continue
        kids = _children(secs, s)
        total = subtree_chars(secs, s)
        if kids and total and s.chars / total < container_ratio and not is_service(lang, s.title):
            out.extend(kids)
        else:
            out.append(s)
    return out


def align(
    lang_a: str, secs_a: list[Section], qids_a: dict[str, str],
    lang_b: str, secs_b: list[Section], qids_b: dict[str, str],
    db: AlignmentDB | None = None,
    threshold: float = 0.4,
    embedder=None,
    page_title_a: str = "",
    page_title_b: str = "",
    cvec_a: dict | None = None,
    cvec_b: dict | None = None,
) -> tuple[list[Pair], list[Section], list[Section]]:
    """Align the content sections of two languages (see candidate_sections).

    Returns (pairs, sections of A without a counterpart, sections of B without one).
    Each section keeps its best counterpart above the threshold, in both directions.
    A service section (notes, bibliography, ...) only pairs with another service section.
    """
    A = candidate_sections(lang_a, secs_a)
    B = candidate_sections(lang_b, secs_b)
    pos_a, pos_b = _positions(A), _positions(B)
    # A section's entities include those of its subsections.
    ents_a = {s.index: {qids_a[l] for x in subtree(secs_a, s) for l in x.links if l in qids_a} for s in A}
    ents_b = {s.index: {qids_b[l] for x in subtree(secs_b, s) for l in x.links if l in qids_b} for s in B}

    ds_ab: dict[int, dict[str, float]] = {}
    ds_ba: dict[int, dict[str, float]] = {}
    if db is not None:
        for s in A:
            ds_ab[s.index] = db.lookup(lang_a, s.title, lang_b)
        for s in B:
            ds_ba[s.index] = db.lookup(lang_b, s.title, lang_a)

    sims: dict[tuple[str, str], float] = {}
    if embedder is not None:
        from .embed import embedding_score
        # The article subject ("Bioetica", "Bioethics") appears in many section
        # titles and would pull unrelated sections together: strip it first.
        ea = {s.title: strip_subject(s.title, page_title_a) for s in A}
        eb = {s.title: strip_subject(s.title, page_title_b) for s in B}
        raw = embedder.similarity(list(set(ea.values())), list(set(eb.values())))
        sims = {(a.title, b.title): raw[(ea[a.title], eb[b.title])]
                for a in A for b in B if (ea[a.title], eb[b.title]) in raw}

    csims = _content_scores(A, B, cvec_a, cvec_b)

    candidates: list[Pair] = []
    for a in A:
        for b in B:
            if is_service(lang_a, a.title) != is_service(lang_b, b.title):
                continue
            na, nb = norm_title(a.title), norm_title(b.title)
            p_ab = ds_ab.get(a.index, {}).get(nb)
            p_ba = ds_ba.get(b.index, {}).get(na)
            dataset = max(x for x in (p_ab, p_ba) if x is not None) if (p_ab is not None or p_ba is not None) else None
            jac = _jaccard(ents_a[a.index], ents_b[b.index])
            position = 1.0 - abs(pos_a[a.index] - pos_b[b.index])
            same = na == nb and na != ""
            # A proper name or technical term shared by both titles (a token of at
            # least 5 characters: "Sheldon", "Germanicus") is worth almost as much as an equal title.
            shared = {t for t in na.split() if len(t) >= 5} & {t for t in nb.split() if len(t) >= 5}
            title_bonus = 0.5 if same else (0.45 if shared else 0.0)
            # Heuristic without the dataset: shared links count (Jaccard 0.4 = full);
            # position modulates but is not enough on its own; an equal title adds.
            link_term = min(1.0, jac * 2.5) * (0.8 + 0.2 * position)
            sim = sims.get((a.title, b.title))
            emb_term = embedding_score(sim) * (0.8 + 0.2 * position) if sim is not None else 0.0
            # Sixth signal: the content (see _content_scores).
            csim = csims.get((a.index, b.index))
            content_term = max(0.0, min(1.0, (csim - 0.12) / 0.2)) if csim is not None else 0.0
            heuristic = min(1.0, link_term + emb_term + title_bonus + content_term)
            score = max(dataset or 0.0, heuristic)
            if dataset is not None and dataset >= heuristic:
                source = "dataset"
            elif content_term > max(link_term, emb_term, title_bonus):
                source = "contenuto"
            elif emb_term > link_term and emb_term >= title_bonus:
                source = "embedding"
            elif title_bonus > link_term:
                source = "titolo"
            else:
                source = "link"
            candidates.append(Pair(a.index, b.index, a.title, b.title, round(score, 3),
                                   round(dataset, 3) if dataset is not None else None,
                                   round(jac, 3), round(position, 3), same,
                                   round(sim, 3) if sim is not None else None, source,
                                   round(csim, 3) if csim is not None else None))

    # Not one-to-one: a section may cover several sections of the other language
    # ("Early life and family" en ~ "Giovinezza" + "Agrippina e Germanico" it).
    # Each section keeps its best counterpart above the threshold, in both
    # directions; only a section with none is left "without a counterpart".
    best_a: dict[int, Pair] = {}
    best_b: dict[int, Pair] = {}
    for p in candidates:
        if p.score < threshold:
            continue
        if p.a_index not in best_a or p.score > best_a[p.a_index].score:
            best_a[p.a_index] = p
        if p.b_index not in best_b or p.score > best_b[p.b_index].score:
            best_b[p.b_index] = p
    chosen = {(p.a_index, p.b_index): p for p in [*best_a.values(), *best_b.values()]}
    pairs = sorted(chosen.values(), key=lambda p: (p.a_index, p.b_index))
    only_a = [s for s in A if s.index not in best_a]
    only_b = [s for s in B if s.index not in best_b]
    return pairs, only_a, only_b


def _content_scores(A: list[Section], B: list[Section], cvec_a: dict | None, cvec_b: dict | None) -> dict[tuple[int, int], float]:
    """Centred content similarity for every pair of sections.

    The raw cosine between the mean LaBSE vectors of two sections of the same
    article has a high and variable baseline (0.53-0.57 on the golden set), and
    some sections are "hubs" close to everything. The row and column means are
    subtracted (as in CSLS): on the golden set true pairs fall at 0.17-0.37
    ("European grading system" / "Tabella di corrispondenza internazionale"
    0.25; "Mysteries" / "Narrativa gialla" 0.37), but some wrong pairs also
    reach 0.25. So this term passes the threshold on its own only from 0.20
    upwards, and below that it supports the other signals.
    """
    if not cvec_a or not cvec_b:
        return {}
    ia = [s.index for s in A if s.index in cvec_a]
    ib = [s.index for s in B if s.index in cvec_b]
    if not ia or not ib:
        return {}
    import numpy as np
    M = np.stack([cvec_a[i] for i in ia]) @ np.stack([cvec_b[j] for j in ib]).T
    C = M - 0.5 * (M.mean(axis=1, keepdims=True) + M.mean(axis=0, keepdims=True))
    return {(i, j): float(C[x, y]) for x, i in enumerate(ia) for y, j in enumerate(ib)}


def content_vectors(lang: str, wikitext: str, secs: list[Section], embedder, max_sentences: int = 60) -> dict:
    """For every candidate non-service section, the normalized mean of the
    LaBSE vectors of its first sentences (tables included, rendered as rows)."""
    import numpy as np
    from .text import section_text, split_sentences
    out = {}
    per_sec = {}
    for s in candidate_sections(lang, secs):
        if is_service(lang, s.title):
            continue
        text = section_text(wikitext, s.start, subtree(secs, s)[-1].end, lang)
        ss = [x[:300] for x in split_sentences(text) if len(x) > 15][:max_sentences]
        if ss:
            per_sec[s.index] = ss
    vecs = embedder.vectors([x for ss in per_sec.values() for x in ss]) if per_sec else {}
    for idx, ss in per_sec.items():
        m = np.mean([vecs[x] for x in ss if x in vecs], axis=0)
        n = float(np.linalg.norm(m))
        if n:
            out[idx] = m / n
    return out
