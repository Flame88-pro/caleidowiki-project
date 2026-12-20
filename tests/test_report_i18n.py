import json
import re

import pytest

from caleidowiki.i18n import MESSAGES, count, fmt_int, label, t
from caleidowiki.report import build_page, build_site, index_page


def _structure():
    sec = lambda level: {"level": level, "refs": 2, "tables": 0, "images": 1}
    return {"qid": "Q1", "missing": ["ja"], "pivot": "en",
            "languages": {"en": {"title": "Example", "revid": 11, "timestamp": "2026-01-02T00:00:00Z", "chars": 12000,
                                 "sections": [sec(2), sec(2)]},
                          "it": {"title": "Esempio", "revid": 22, "timestamp": "2026-01-03T00:00:00Z", "chars": 3000,
                                 "sections": [sec(2)]}},
            "alignments": {"en-it": {"pairs": [{}], "only_en": ["Legacy"], "only_it": ["Eredità"]}}}


def _history(hidden="(utente nascosto)"):
    detail = {"refs": [3, 4], "tables": [1, 2], "chars": [100, 300], "diff_url": "https://it.wikipedia.org/w/index.php?diff=2",
              "table_changes": [{"kind": "aggiunta", "section": "Opere", "rows": 3, "cols": 2}],
              "sentences_added": [{"text": "Una frase nuova.", "section": "(incipit)"}],
              "sentences_rewritten": [{"label": "reso vago", "old": "Nato nel 1920.", "new": "Nato intorno al 1920."}]}
    return {"revisions": 5, "first": "2025-01-01T00:00:00Z", "last": "2026-01-01T00:00:00Z",
            "interventions": [{"start": "2025-06-01T00:00:00Z", "end": "2025-06-01T00:00:00Z", "edits": 1, "net": 200,
                               "churn": 250, "actors": {hidden: 1, "(account temporaneo)": 2}, "detail": detail}]}


@pytest.fixture()
def article(tmp_path):
    d = tmp_path / "data" / "Q1"
    d.mkdir(parents=True)
    (d / "structure.json").write_text(json.dumps(_structure()), encoding="utf-8")
    (d / "history.it.json").write_text(json.dumps(_history()), encoding="utf-8")
    return d


def _ui_text(page: str) -> str:
    """The page without styles and without text quoted from Wikipedia (elements with lang="it")."""
    page = re.sub(r"<style>.*?</style>", "", page, flags=re.S)
    page = re.sub(r"<blockquote.*?</blockquote>", "", page, flags=re.S)
    while True:
        new = re.sub(r"<(\w+)[^>]*\blang=\"it\"[^>]*>[^<]*(?:<(?!/?\1\b)[^<]*)*</\1>", "", page)
        if new == page:
            return page
        page = new


def test_messages_have_both_languages():
    for key, m in MESSAGES.items():
        assert set(m) == {"en", "it"}, key
        assert sorted(re.findall(r"{(\w+)}", m["en"])) == sorted(re.findall(r"{(\w+)}", m["it"])), key


def test_helpers():
    assert fmt_int(12345, "en") == "12,345" and fmt_int(12345, "it") == "12.345"
    assert count(1, "edit", "en") == "1 edit" and count(3, "edit", "it") == "3 modifiche"
    assert label("reso vago", "en") == "made vaguer" and label("reso vago", "it") == "reso vago"
    assert label("(hidden user)", "it") == "(utente nascosto)" and label("(utente nascosto)", "en") == "(hidden user)"
    assert label("unknown value", "en") == "unknown value"
    assert t("n_langs", "xx", n=2) == "2 languages"     # unknown language: English


def test_page_english(article):
    page, stats = build_page("Q1", article, "en")
    assert page.startswith('<!doctype html><html lang="en">')
    assert stats["interventions"] == 1
    for s in ("1. Structure", "In brief", "6. Over time", "7. What the tool has not verified", "made vaguer",
              "(hidden user)", "(temporary account)", "Table in", "added", "1 edit,", "(lead)", "12,000",
              "Read-only.", "never says which version is right"):
        assert s in page, s
    ui = _ui_text(page)
    for word in ("Struttura", "Cronologia", "interventi", "modifiche", "reso vago", "utente nascosto",
                 "account temporaneo", "aggiunta", "(incipit)", "revisione", "lingue", "italiano"):
        assert not re.search(rf"(?<!\w){re.escape(word)}(?!\w)", ui), word
    assert "Una frase nuova." in page and "intorno al" in page   # quoted text is never translated


def test_page_italian(article):
    page, _ = build_page("Q1", article, "it")
    assert page.startswith('<!doctype html><html lang="it">')
    for s in ("1. Struttura", "In breve", "6. Nel tempo", "reso vago", "(utente nascosto)", "(account temporaneo)",
              "aggiunta", "1 modifica,", "12.000", "Sola lettura."):
        assert s in page, s


def test_english_actor_labels_also_display(tmp_path):
    d = tmp_path / "Q1"
    d.mkdir()
    (d / "structure.json").write_text(json.dumps(_structure()), encoding="utf-8")
    (d / "history.it.json").write_text(json.dumps(_history("(hidden user)")), encoding="utf-8")
    assert "(utente nascosto)" in build_page("Q1", d, "it")[0]
    assert "(hidden user)" in build_page("Q1", d, "en")[0]


def test_site_and_index(article, tmp_path):
    out = tmp_path / "site"
    stats = build_site(article.parent, out, lang="en")
    assert [s["qid"] for s in stats] == ["Q1"]
    index = (out / "index.html").read_text(encoding="utf-8")
    assert '<html lang="en">' in index and "Analysed articles" in index and "How to read a page" in index
    assert "Voci analizzate" in index_page(stats, lang="it")
