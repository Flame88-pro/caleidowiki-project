"""Multilingual similarity of section titles with LaBSE, run locally on CPU.

LaBSE is the model used by the Wikimedia Section Alignment dataset: titles that
translate each other land close together in the same 768-dimensional space,
across 109 languages. Titles are short, so a vector takes milliseconds to
compute, and every vector is cached in SQLite so it is never computed twice.
Optional dependency (`pip install caleidowiki[embed]`); without it, alignment
relies on the other signals.
"""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

import numpy as np

MODEL = "sentence-transformers/LaBSE"
BATCH = 8       # sentences embedded together: memory grows with it, and a hosted instance has 4 GB

SCHEMA = """
CREATE TABLE IF NOT EXISTS title_vec (
    model TEXT NOT NULL,
    text TEXT NOT NULL,
    vec BLOB NOT NULL,
    computed_at REAL NOT NULL,
    PRIMARY KEY (model, text)
);
"""


class TitleEmbedder:
    def __init__(self, cache_path: Path | str, model: str = MODEL):
        self.model_name = model
        self.db = sqlite3.connect(str(cache_path))
        self.db.executescript(SCHEMA)
        self._model = None

    def _load(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(self.model_name, device="cpu")
        return self._model

    def vectors(self, texts: list[str]) -> dict[str, np.ndarray]:
        """Normalized vector for each text (from the cache or freshly computed)."""
        texts = [t for t in dict.fromkeys(texts) if t]
        out: dict[str, np.ndarray] = {}
        todo: list[str] = []
        for t in texts:
            row = self.db.execute(
                "SELECT vec FROM title_vec WHERE model=? AND text=?", (self.model_name, t)
            ).fetchone()
            if row:
                out[t] = np.frombuffer(row[0], dtype=np.float32)
            else:
                todo.append(t)
        if todo:
            vecs = self._load().encode(todo, normalize_embeddings=True, batch_size=BATCH)
            now = time.time()
            for t, v in zip(todo, vecs):
                v = np.asarray(v, dtype=np.float32)
                out[t] = v
                self.db.execute(
                    "INSERT OR REPLACE INTO title_vec VALUES (?,?,?,?)",
                    (self.model_name, t, v.tobytes(), now),
                )
            self.db.commit()
        return out

    def similarity(self, a: list[str], b: list[str]) -> dict[tuple[str, str], float]:
        """Cosine for every pair (title from a, title from b)."""
        vecs = self.vectors(a + b)
        out = {}
        for x in a:
            for y in b:
                if x in vecs and y in vecs:
                    out[(x, y)] = float(vecs[x] @ vecs[y])
        return out


def embedding_score(cosine: float) -> float:
    """Map a LaBSE cosine to a 0-1 score.

    Calibrated on the golden set: true translations >= 0.88 (Bibliografia/
    Bibliography 0.98, Premi e riconoscimenti/Awards and recognition 0.94),
    correct paraphrases 0.65-0.79 (Fantascienza/Science fiction 0.75, Le fonti
    storiografiche/Historiography 0.67), wrong pairs <= 0.55; the 0.6-0.7 band is
    ambiguous (Gli ultimi anni/Jonge jaren 0.67) and on its own does not pass the
    0.4 threshold.
    """
    return max(0.0, min(1.0, (cosine - 0.55) / 0.35))
