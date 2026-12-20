"""Read-only access to Wikidata and the Wikipedias, with an SQLite cache.

API etiquette (docs/DESIGN.md, "Method notes"): an identifying User-Agent, few
concurrent requests, 429 responses honoured, raw wikitext via the Action API.
A past revision is immutable: once downloaded it is never requested again.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

import requests

from . import __version__

CONTACT = os.environ.get("CALEIDOWIKI_CONTACT", "https://github.com/Flame88-pro/caleidowiki-project")
USER_AGENT = f"CaleidoWiki/{__version__} ({CONTACT})"
DEFAULT_CACHE = Path(os.environ.get("CALEIDOWIKI_CACHE", "cache/caleidowiki.sqlite"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS sitelinks (
    qid TEXT NOT NULL,
    lang TEXT NOT NULL,
    title TEXT NOT NULL,
    fetched_at REAL NOT NULL,
    PRIMARY KEY (qid, lang)
);
CREATE TABLE IF NOT EXISTS pages (
    lang TEXT NOT NULL,
    revid INTEGER NOT NULL,
    pageid INTEGER NOT NULL,
    title TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    wikitext TEXT NOT NULL,
    fetched_at REAL NOT NULL,
    PRIMARY KEY (lang, revid)
);
CREATE TABLE IF NOT EXISTS title_qid (
    lang TEXT NOT NULL,
    title TEXT NOT NULL,
    qid TEXT,
    fetched_at REAL NOT NULL,
    PRIMARY KEY (lang, title)
);
CREATE TABLE IF NOT EXISTS latest (
    lang TEXT NOT NULL,
    title TEXT NOT NULL,
    revid INTEGER NOT NULL,
    checked_at REAL NOT NULL,
    PRIMARY KEY (lang, title)
);
"""


@dataclass
class Page:
    lang: str
    title: str
    pageid: int
    revid: int
    timestamp: str
    wikitext: str

    @property
    def url(self) -> str:
        return f"https://{self.lang}.wikipedia.org/w/index.php?oldid={self.revid}"


class WikiClient:
    def __init__(self, cache_path: Path | str = DEFAULT_CACHE, latest_ttl: float = 3600.0):
        self.cache_path = Path(cache_path)
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.cache_path)
        self.db.executescript(SCHEMA)
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT
        self.latest_ttl = latest_ttl

    # --- HTTP ---------------------------------------------------------------

    def _get(self, url: str, params: dict) -> dict:
        params = {**params, "format": "json", "formatversion": "2"}
        for attempt in range(5):
            r = self.session.get(url, params=params, timeout=60)
            if r.status_code == 429:
                wait = float(r.headers.get("Retry-After", 2 ** attempt))
                time.sleep(wait)
                continue
            r.raise_for_status()
            data = r.json()
            if "error" in data:
                raise RuntimeError(f"API error: {data['error']}")
            return data
        raise RuntimeError(f"Too many 429 responses from {url}")

    # --- Wikidata -------------------------------------------------------------

    def sitelinks(self, qid: str, langs: list[str]) -> dict[str, str]:
        """Article title for each language; languages without an article are omitted."""
        cached = dict(
            self.db.execute(
                "SELECT lang, title FROM sitelinks WHERE qid=? AND lang IN (%s)"
                % ",".join("?" * len(langs)),
                [qid, *langs],
            ).fetchall()
        )
        missing = [l for l in langs if l not in cached]
        if missing:
            data = self._get(
                "https://www.wikidata.org/w/api.php",
                {
                    "action": "wbgetentities",
                    "ids": qid,
                    "props": "sitelinks",
                    "sitefilter": "|".join(f"{l}wiki" for l in missing),
                },
            )
            links = data["entities"][qid].get("sitelinks", {})
            now = time.time()
            for l in missing:
                sl = links.get(f"{l}wiki")
                if sl:
                    cached[l] = sl["title"]
                    self.db.execute(
                        "INSERT OR REPLACE INTO sitelinks VALUES (?,?,?,?)",
                        (qid, l, sl["title"], now),
                    )
            self.db.commit()
        return {l: cached[l] for l in langs if l in cached}

    def qid_for(self, lang: str, title: str) -> str:
        """Wikidata Q-id of an article given its language and title (follows redirects)."""
        data = self._get(
            f"https://{lang}.wikipedia.org/w/api.php",
            {"action": "query", "prop": "pageprops", "ppprop": "wikibase_item",
             "titles": title, "redirects": 1},
        )
        page = data["query"]["pages"][0]
        if "missing" in page:
            raise LookupError(f"{lang}: article '{title}' does not exist")
        qid = page.get("pageprops", {}).get("wikibase_item")
        if not qid:
            raise LookupError(f"{lang}: '{title}' is not linked to Wikidata")
        return qid

    def qids_for_titles(self, lang: str, titles: list[str]) -> dict[str, str]:
        """Q-id for every linked title (redirects followed); titles with no article or no Q-id are omitted.

        50 titles per request; results are cached forever (a link only changes
        Q-id if the article is moved or split: rare, and harmless here).
        """
        titles = list(dict.fromkeys(titles))
        out: dict[str, str] = {}
        todo: list[str] = []
        for t in titles:
            row = self.db.execute(
                "SELECT qid FROM title_qid WHERE lang=? AND title=?", (lang, t)
            ).fetchone()
            if row is None:
                todo.append(t)
            elif row[0]:
                out[t] = row[0]
        for i in range(0, len(todo), 50):
            batch = todo[i:i + 50]
            data = self._get(
                f"https://{lang}.wikipedia.org/w/api.php",
                {"action": "query", "prop": "pageprops", "ppprop": "wikibase_item",
                 "titles": "|".join(batch), "redirects": 1},
            )
            q = data["query"]
            # requested title -> canonical title (normalizations and redirects)
            canon = {t: t for t in batch}
            for n in q.get("normalized", []):
                canon[n["from"]] = n["to"]
            redir = {r["from"]: r["to"] for r in q.get("redirects", [])}
            found = {p["title"]: p.get("pageprops", {}).get("wikibase_item")
                     for p in q.get("pages", [])}
            now = time.time()
            for t in batch:
                c = canon.get(t, t)
                c = redir.get(c, c)
                qid = found.get(c)
                self.db.execute(
                    "INSERT OR REPLACE INTO title_qid VALUES (?,?,?,?)", (lang, t, qid, now)
                )
                if qid:
                    out[t] = qid
            self.db.commit()
        return out

    # --- Wikipedia ------------------------------------------------------------

    def latest_revid(self, lang: str, title: str) -> tuple[int, str]:
        """(revid, canonical title) of the current revision, cached with a short TTL."""
        row = self.db.execute(
            "SELECT revid, checked_at FROM latest WHERE lang=? AND title=?", (lang, title)
        ).fetchone()
        if row and time.time() - row[1] < self.latest_ttl:
            return row[0], title
        data = self._get(
            f"https://{lang}.wikipedia.org/w/api.php",
            {
                "action": "query",
                "prop": "revisions",
                "titles": title,
                "rvprop": "ids",
                "redirects": 1,
            },
        )
        page = data["query"]["pages"][0]
        if "missing" in page:
            raise LookupError(f"{lang}: article '{title}' does not exist")
        revid = page["revisions"][0]["revid"]
        self.db.execute(
            "INSERT OR REPLACE INTO latest VALUES (?,?,?,?)",
            (lang, title, revid, time.time()),
        )
        self.db.commit()
        return revid, page["title"]

    def page(self, lang: str, title: str, revid: int | None = None) -> Page:
        """Raw wikitext of a revision (the current one if revid is None), from the cache when available."""
        if revid is None:
            revid, title = self.latest_revid(lang, title)
        row = self.db.execute(
            "SELECT pageid, title, timestamp, wikitext FROM pages WHERE lang=? AND revid=?",
            (lang, revid),
        ).fetchone()
        if row:
            return Page(lang, row[1], row[0], revid, row[2], row[3])
        data = self._get(
            f"https://{lang}.wikipedia.org/w/api.php",
            {
                "action": "query",
                "prop": "revisions",
                "revids": revid,
                "rvprop": "ids|timestamp|content",
                "rvslots": "main",
            },
        )
        p = data["query"]["pages"][0]
        rev = p["revisions"][0]
        text = rev["slots"]["main"]["content"]
        self.db.execute(
            "INSERT OR REPLACE INTO pages VALUES (?,?,?,?,?,?,?)",
            (lang, revid, p["pageid"], p["title"], rev["timestamp"], text, time.time()),
        )
        self.db.commit()
        return Page(lang, p["title"], p["pageid"], revid, rev["timestamp"], text)

    def fetch_all(self, qid: str, langs: list[str]) -> tuple[dict[str, Page], list[str]]:
        """All current language versions of an article. Returns (pages, missing languages)."""
        titles = self.sitelinks(qid, langs)
        pages: dict[str, Page] = {}
        for lang in langs:
            if lang in titles:
                pages[lang] = self.page(lang, titles[lang])
        missing = [l for l in langs if l not in titles]
        return pages, missing


def dump_json(pages: dict[str, Page], missing: list[str], qid: str) -> str:
    out = {
        "qid": qid,
        "missing": missing,
        "pages": {
            l: {
                "title": p.title,
                "pageid": p.pageid,
                "revid": p.revid,
                "timestamp": p.timestamp,
                "url": p.url,
                "chars": len(p.wikitext),
            }
            for l, p in pages.items()
        },
    }
    return json.dumps(out, ensure_ascii=False, indent=2)
