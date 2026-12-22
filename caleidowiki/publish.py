"""Replacing a published analysis with a new one, never with a poorer one.

`caleidowiki run` writes its layers to a staging folder (`<data>/_staging/<QID>`)
and moves them to `<data>/<QID>` only if the result says at least as much as
what is already there. Otherwise anyone could, by asking for a single language
or by exhausting the budget, replace a nine-language comparison with a stub.
The analysis that is replaced is kept, one version back, in `<data>/_previous`.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

STAGING, PREVIOUS = "_staging", "_previous"      # not starting with Q: never listed as articles
LAYERS = ("structure.json", "tables.json", "works.json", "incipit.json", "body.json")


def _load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def analysed_langs(folder: Path) -> list[str]:
    """Languages of an analysis already on disk ([] if there is none)."""
    return list(_load(folder / "structure.json").get("languages") or {})


def compared_pairs(body: dict) -> int:
    return sum(len(x.get("pairs", [])) for x in (body.get("aligned") or {}).values()) + len(body.get("extra") or [])


def new_staging(data: Path, qid: str) -> Path:
    """An empty staging area; returns the folder to pass to the layers as --out."""
    root = data / STAGING
    if (root / qid).exists():
        shutil.rmtree(root / qid)
    root.mkdir(parents=True, exist_ok=True)
    return root


def poorer(old: Path, new: Path) -> str | None:
    """Why `new` must not replace `old`, or None if it may."""
    st = _load(new / "structure.json")
    if not st.get("languages"):
        return "no Wikipedia article was found or read"
    if not (old / "structure.json").exists():
        return None
    lost = set(analysed_langs(old)) - set(st["languages"]) - set(st.get("missing") or [])
    if lost:
        return "languages no longer covered: " + ", ".join(sorted(lost))
    gone = [n for n in LAYERS if (old / n).exists() and not (new / n).exists()]
    if gone:
        return "parts not completed: " + ", ".join(n.split(".")[0] for n in gone)
    body = _load(new / "body.json")
    if body.get("incomplete") and compared_pairs(body) < compared_pairs(_load(old / "body.json")):
        return "the comparison of the body stopped at the spending cap"
    return None


def install(data: Path, qid: str) -> None:
    """Move the staged analysis into place. Edit histories of other languages,
    which the new run did not ask for, are carried over."""
    new, old, prev = data / STAGING / qid, data / qid, data / PREVIOUS / qid
    if old.exists():
        for p in old.glob("history.*"):
            if not (new / p.name).exists():
                shutil.copy2(p, new / p.name)
        if prev.exists():
            shutil.rmtree(prev)
        prev.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(old), str(prev))
    shutil.move(str(new), str(old))
