"""Reduce a Wikimedia "Section Alignment" database to the target languages actually needed.

Usage:
    python tools/reduce_alignment.py itwiki_aligned_sections_2022-02.sqlite alignment.sqlite en,fr,de,es,ru,nl,pl,ja

The original file (for itwiki: 2.4 GB, 30.8 M rows towards 204 languages) can be downloaded from
https://analytics.wikimedia.org/published/datasets/one-off/section_alignment/
The output can be fed several times with databases for different source languages
(itwiki, enwiki, ...): rows accumulate in the same table.

Output schema (identical to the original, table `aligned_sections`):
source, target (titles already lower-case in the dataset), source_language, target_language
(e.g. "itwiki"), probability, rank.
"""

import sqlite3
import sys


def main(src: str, dst: str, langs: str) -> None:
    targets = [f"{l.strip()}wiki" for l in langs.split(",") if l.strip()]
    out = sqlite3.connect(dst)
    out.execute(
        "CREATE TABLE IF NOT EXISTS aligned_sections ("
        "source TEXT, target TEXT, source_language TEXT, target_language TEXT, "
        "probability REAL, rank INTEGER)"
    )
    out.execute("ATTACH DATABASE ? AS big", (src,))
    table = out.execute(
        "SELECT name FROM big.sqlite_master WHERE type='table'"
    ).fetchone()[0]
    src_langs = [r[0] for r in out.execute(f"SELECT DISTINCT source_language FROM big.{table}")]
    for sl in src_langs:
        out.execute("DELETE FROM aligned_sections WHERE source_language=?", (sl,))
    placeholders = ",".join("?" * len(targets))
    out.execute(
        f"INSERT INTO aligned_sections SELECT source, target, source_language, target_language, "
        f"probability, rank FROM big.{table} WHERE target_language IN ({placeholders})",
        targets,
    )
    out.commit()
    out.execute("DETACH DATABASE big")
    out.execute(
        "CREATE INDEX IF NOT EXISTS idx_src ON aligned_sections(source_language, target_language, source)"
    )
    out.commit()
    n = out.execute("SELECT count(*) FROM aligned_sections").fetchone()[0]
    print(f"{dst}: {n} rows, sources {src_langs}, targets {targets}")
    out.execute("VACUUM")
    out.close()


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
