"""Tables compared as tables, cell by cell, without a model.

Tables are compared as tables (docs/DESIGN.md, "Architecture"). Two tables in
different languages that carry the same data (a grading correspondence scale,
a medal table, a timeline) have cells made of abbreviations and numbers, which
do not need translating. So:

1. each cell becomes a set of codes (abbreviations, numbers, expanded ranges);
2. the columns of the two tables are matched by the codes they contain,
   without reading the headers (which are in different languages, or flags);
3. rows are matched by the number of agreeing cells in the matched columns;
4. within a pair of rows, the disagreeing cells are the difference.

A matched row that agrees in four columns and disagrees in one shows which
column is "shifted": this is how the SPL case in the coin-grading article
(it: Conservazione) shows up, where the same row reads "MS 60" in one language
and "XF 40-45" in another. Both orientations are tried (one of the tables may
have rows and columns swapped). Free-text cells are not compared: across
languages the difference would only be one of translation.

The cell-difference kinds "diverso" (different) and "variante" (spelling
variant) are stored in tables.json and kept as they are for compatibility.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from .sections import parse_sections
from .text import clean_text, find_tables

_CODE_NUM = re.compile(r"\b([A-Z]{1,4})[\s-]?(\d{1,3})\b")
_RANGE = re.compile(r"\b([A-Z]{1,4})[\s-]?(\d{1,3})\s*(?:TO|A|AL|BIS|TOT|DO|–|-)\s*(?:\1)?[\s-]?(\d{1,3})\b")
MAX_CODE = 10   # a cell whose main code is longer than this is free text


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.upper()


def codes(cell: str) -> frozenset[str]:
    """Codes of a cell: the abbreviation before the bracket (split on "/"), plus
    abbreviation-number codes anywhere in the cell ("XF-40 or XF-45"), with
    ranges expanded ("VF-20 to VF-35" contains VF25). Empty = free text."""
    t = _norm(cell).strip()
    if not t:
        return frozenset()
    out: set[str] = set()
    main = t.split("(", 1)[0]
    for part in re.split(r"[/,]| OR | O | OU | ODER | OF ", main):
        part = part.strip()
        # Only a whole abbreviation: "SPL", "MBC+", "1-". Several words
        # ("Mint State", "100% + luster") are free text and yield no code.
        if not part or " " in part:
            continue
        c = re.sub(r"[^A-Z0-9+\-]", "", part).strip("-")
        if c and len(c) <= MAX_CODE:
            out.add(c.replace("-", ""))
    for pre, a, b in _RANGE.findall(t):
        lo, hi = sorted((int(a), int(b)))
        if hi - lo <= 40:
            out.update(f"{pre}{n}" for n in range(lo, hi + 1))
    for pre, n in _CODE_NUM.findall(t):
        out.add(f"{pre}{int(n)}")
    return frozenset(out)


def _expansion(cell: str) -> str:
    m = re.search(r"\(([^)]*)\)", _norm(cell))
    return re.sub(r"[^A-Z]", "", m.group(1)) if m else ""


def variant(a_cell: str, b_cell: str) -> bool:
    """Two disagreeing cells that are the same thing written two ways: the same
    wording in brackets with a different abbreviation ("SUP (Superbe)" /
    "SUB (Superbe)": often a typo), the same abbreviation with different
    punctuation ("SC" / "S/C"), or one abbreviation that is a prefix of the
    other ("ST" / "STGL")."""
    ea, eb = _expansion(a_cell), _expansion(b_cell)
    if ea and ea == eb:
        return True
    ma = re.sub(r"[^A-Z0-9]", "", _norm(a_cell).split("(", 1)[0])
    mb = re.sub(r"[^A-Z0-9]", "", _norm(b_cell).split("(", 1)[0])
    if not ma or not mb:
        return False
    if ma == mb:
        return True
    lo, hi = sorted((ma, mb), key=len)
    return len(lo) >= 2 and hi.startswith(lo)


@dataclass
class Table:
    lang: str
    section: str
    caption: str
    grid: list[list[str]]                     # row 0 = column labels; cleaned text
    codes: list[list[frozenset]] = field(default_factory=list)

    @property
    def n_rows(self) -> int:
        return len(self.grid) - 1

    @property
    def n_cols(self) -> int:
        return len(self.grid[0]) if self.grid else 0

    def transposed(self) -> "Table":
        g = [list(r) for r in zip(*self.grid)]
        return Table(self.lang, self.section, self.caption, g, [[codes(c) for c in r] for r in g])


def page_tables(lang: str, wikitext: str, min_rows: int = 3, min_cols: int = 2) -> list[Table]:
    secs = parse_sections(wikitext)
    out = []
    for pos, caption, headers, rows in find_tables(wikitext):
        width = max([len(headers)] + [len(r) for r in rows] or [0])
        if len(rows) < min_rows or width < min_cols:
            continue
        sec = next((s for s in reversed(secs) if s.start <= pos), None)
        raw_grid = [headers + [""] * (width - len(headers))] + [r + [""] * (width - len(r)) for r in rows]
        grid = [[clean_text(c, lang).replace("\n", " ").strip() if c else "" for c in r] for r in raw_grid]
        out.append(Table(lang, " > ".join(sec.path) if sec and sec.path else (sec.title if sec else ""),
                         clean_text(caption, lang) if caption else "", grid, [[codes(c) for c in r] for r in grid]))
    return out


def _col_codes(t: Table, j: int) -> set[str]:
    return set().union(*(t.codes[i][j] for i in range(1, len(t.grid))))


def _match_columns(a: Table, b: Table, min_sim: float = 0.3) -> list[tuple[int, int, float]]:
    ca = [_col_codes(a, j) for j in range(a.n_cols)]
    cb = [_col_codes(b, j) for j in range(b.n_cols)]
    cand = []
    for i, x in enumerate(ca):
        for j, y in enumerate(cb):
            if x and y:
                # Jaccard, or the share of the smaller column contained in the
                # other: an expanded range ("VF-20 to VF-35") inflates the union
                # and would hide a short column that fits inside it.
                s = max(len(x & y) / len(x | y), 0.8 * len(x & y) / min(len(x), len(y)))
                if s >= min_sim and len(x & y) >= 2:
                    cand.append((s, i, j))
    used_a, used_b, out = set(), set(), []
    for s, i, j in sorted(cand, reverse=True):
        if i not in used_a and j not in used_b:
            used_a.add(i)
            used_b.add(j)
            out.append((i, j, round(s, 2)))
    return sorted(out)


def _match_rows(a: Table, b: Table, cols: list[tuple[int, int, float]], min_agree: int = 2) -> list[dict]:
    cand = []
    for i in range(1, len(a.grid)):
        for k in range(1, len(b.grid)):
            agree, differ = [], []
            for ca, cb, _ in cols:
                x, y = a.codes[i][ca], b.codes[k][cb]
                if not x or not y:
                    continue
                (agree if x & y else differ).append((ca, cb))
            if len(agree) >= min_agree and len(agree) > len(differ):
                cand.append((len(agree) - len(differ), len(agree), i, k, agree, differ))
    used_a, used_b, out = set(), set(), []
    for _, n, i, k, agree, differ in sorted(cand, key=lambda c: (-c[0], -c[1], c[2], c[3])):
        if i not in used_a and k not in used_b:
            used_a.add(i)
            used_b.add(k)
            out.append({"a_row": i, "b_row": k, "agree": len(agree),
                        "differ": [{"a_col": ca, "b_col": cb, "a_label": a.grid[0][ca], "b_label": b.grid[0][cb],
                                    "a_cell": a.grid[i][ca], "b_cell": b.grid[k][cb],
                                    "kind": "variante" if variant(a.grid[i][ca], b.grid[k][cb]) else "diverso"}
                                   for ca, cb in differ]})
    return sorted(out, key=lambda r: r["a_row"])


def compare(a: Table, b: Table) -> dict | None:
    """Compare two tables in the orientation that matches the most columns.
    None if they do not look like the same table (fewer than 3 matched columns or rows)."""
    best = None
    for bt, flipped in ((b, False), (b.transposed(), True)):
        cols = _match_columns(a, bt)
        if len(cols) < 3:
            continue
        rows = _match_rows(a, bt, cols)
        if len(rows) < 3:
            continue
        score = sum(r["agree"] for r in rows)
        if best is None or score > best[0]:
            best = (score, bt, flipped, cols, rows)
    if best is None:
        return None
    _, bt, flipped, cols, rows = best
    by_col: dict[tuple[str, str], int] = {}
    for r in rows:
        for d in r["differ"]:
            if d["kind"] == "diverso":
                by_col[(d["a_label"], d["b_label"])] = by_col.get((d["a_label"], d["b_label"]), 0) + 1
    return {
        "a": {"lang": a.lang, "section": a.section, "caption": a.caption, "rows": a.n_rows, "cols": a.n_cols},
        "b": {"lang": b.lang, "section": b.section, "caption": b.caption, "rows": bt.n_rows, "cols": bt.n_cols,
              "transposed": flipped},
        "columns": [{"a_label": a.grid[0][i], "b_label": bt.grid[0][j], "similarity": s} for i, j, s in cols],
        "rows": [dict(r, a_cells=a.grid[r["a_row"]], b_cells=bt.grid[r["b_row"]]) for r in rows],
        "matched_rows": len(rows),
        "differing_cells": sum(1 for r in rows for d in r["differ"] if d["kind"] == "diverso"),
        "variant_cells": sum(1 for r in rows for d in r["differ"] if d["kind"] == "variante"),
        "agreeing_cells": sum(r["agree"] for r in rows),
        "differ_by_column": [{"a_label": k[0], "b_label": k[1], "rows": n}
                             for k, n in sorted(by_col.items(), key=lambda kv: -kv[1])],
    }


def compare_pages(pivot: str, pages: dict[str, str]) -> dict:
    """pages: language -> wikitext. Compare every pivot table with every table in the other languages."""
    tables = {l: page_tables(l, w) for l, w in pages.items()}
    out = {"pivot": pivot, "tables": {l: [{"section": t.section, "caption": t.caption, "rows": t.n_rows, "cols": t.n_cols}
                                          for t in ts] for l, ts in tables.items()}, "comparisons": []}
    for l, ts in tables.items():
        if l == pivot:
            continue
        for ta in tables.get(pivot, []):
            for tb in ts:
                c = compare(ta, tb)
                if c:
                    out["comparisons"].append(c)
    return out


def report(res: dict) -> str:
    lines = ["== Tables per language"]
    for l, ts in res["tables"].items():
        lines.append(f"  {l}: {len(ts)}" + ("  (" + "; ".join(f"{t['section'][:30]} {t['rows']}x{t['cols']}" for t in ts[:6]) + ")" if ts else ""))
    lines.append(f"\n== Tables matching the pivot {res['pivot']}: {len(res['comparisons'])}")
    for c in res["comparisons"]:
        a, b = c["a"], c["b"]
        lines.append(f"\n-- {a['lang']} «{a['section'][:40]}» <-> {b['lang']} «{b['section'][:40]}»"
                     + (" (rows and columns swapped)" if b["transposed"] else ""))
        lines.append(f"   matched columns {len(c['columns'])}: " + ", ".join(f"{x['a_label'][:14]}={x['b_label'][:14]}" for x in c["columns"]))
        lines.append(f"   matched rows {c['matched_rows']} (of {a['rows']} and {b['rows']}); agreeing cells {c['agreeing_cells']}, differing {c['differing_cells']}, spelling variants {c['variant_cells']}")
        for d in c["differ_by_column"]:
            lines.append(f"   column {d['a_label'][:20]} / {d['b_label'][:20]}: differs in {d['rows']} rows")
        for kind, title in (("diverso", "differing cells"), ("variante", "spelling variants (same wording or related abbreviation)")):
            shown = [(r, d) for r in c["rows"] for d in r["differ"] if d["kind"] == kind]
            if shown:
                lines.append(f"   {title}:")
            for r, d in shown:
                lines.append(f"     row [{' | '.join(x for x in r['a_cells'][:3] if x)[:60]}]")
                lines.append(f"        {a['lang']} {d['a_label'][:18]}: «{d['a_cell'][:60]}»   {b['lang']} {d['b_label'][:18]}: «{d['b_cell'][:60]}»")
    return "\n".join(lines)
