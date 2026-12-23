"""Body layer: sections the pivot lacks, spending cap, second check; masking and quotations."""

import json
import re

import numpy as np
import pytest

from caleidowiki import body
from caleidowiki.facts import mark_doubts, verify_contrasts
from caleidowiki.history import mask_ips
from caleidowiki.incipit import contrast_topics
from caleidowiki.llm import BudgetReached, LLMError
from caleidowiki.report import build_page, issue_link
from caleidowiki.text import clean_text, split_sentences
from caleidowiki.wiki import Page


class Embedder:
    """Words hashed into a vector: equal texts are equal, shared words are close."""
    def _v(self, t):
        v = np.zeros(64)
        for w in re.findall(r"\w+", t.lower()):
            v[sum(map(ord, w)) % 64] += 1
        return v / (np.linalg.norm(v) or 1)

    def vectors(self, texts):
        return {t: self._v(t) for t in texts}

    def similarity(self, a, b):
        return {(x, y): float(self._v(x) @ self._v(y)) for x in a for y in b}


class Model:
    model, max_usd = "fake", None

    def __init__(self, fail_after=None, error=BudgetReached):
        self.n, self.fail_after, self.error, self.seen = 0, fail_after, error, {}

    def complete_json(self, system, user, max_tokens=0):
        if user in self.seen:
            return self.seen[user]
        self.n += 1
        if self.fail_after is not None and self.n > self.fail_after:
            raise self.error("no more")
        if "atomic factual" in system:
            out = {"facts": [{"sent": [int(n)], "fact": s, "type": "date"} for n, s in re.findall(r"^\[(\d+)\] (.+)$", user, re.M)]}
        elif "double-check" in system:
            out = {"checks": [{"n": 1, "a_about": "x", "b_about": "y", "same_thing": False, "both_can_be_true": True}]}
        else:
            out, a = {"judgments": []}, None
            for kind, i in re.findall(r"^\s*([AB])(\d+):", user, re.M):
                if kind == "A":
                    a = int(i)
                else:
                    out["judgments"].append({"a_id": a, "b_id": int(i), "relation": "contradiction", "field": "date", "a_value": "1", "b_value": "2"})
        self.seen[user] = out
        return out


def page(lang, *secs):
    text = "Lead sentence about the subject here.\n" + "".join(
        f"== {t} ==\n" + " ".join(f"The {t} office number {i} was opened in the year {1000 + i} by the town council." for i in range(4)) + "\n" for t in secs)
    return Page(lang, "Subject", 1, {"en": 1, "it": 2, "de": 3}[lang], "2026-01-01T00:00:00Z", text)


PAGES = {"en": page("en", "History"), "it": page("it", "History", "Functions", "Organisation"), "de": page("de", "History", "Functions", "Organisation")}


def run(model, **kw):
    return body.run(PAGES, "en", model, Embedder(), lambda l, t: {}, workers=1, judge_mode="pairwise", **kw)


def test_sections_missing_in_the_pivot_are_compared():
    r = run(Model())
    assert {(x["a_lang"], x["b_lang"], x["a_title"]) for x in r["extra"]} == {("it", "de", "Functions"), ("it", "de", "Organisation")}
    assert r["coverage"] == {"en": 1.0, "it": 1.0, "de": 1.0} and "incomplete" not in r
    assert any({x["lang"] for x in t["languages"]} >= {"it", "de"} for t in r["contrast_topics"])
    assert "between other languages: 2" in body.report(r)


def test_budget_reached_keeps_what_was_compared():
    r = run(Model(fail_after=12))       # 10 extractions, then 2 of the 4 judgements
    assert r["incomplete"]["pairs"] > 0 and r["relations"]
    with pytest.raises(BudgetReached):                     # nothing obtained: a failure, not an analysis
        run(Model(fail_after=0))
    down = Model(fail_after=0, error=LLMError)
    with pytest.raises(LLMError):
        run(down)
    assert down.n <= body.MAX_ERRORS


def test_versions_matched_with_the_same_pivot_section_are_compared_with_each_other():
    """The pivot says nothing of the handover: Italian and German must still meet."""
    pad = " ".join(f"Filler sentence number {i} about nothing in particular here." for i in range(3))
    mk = lambda l, s: Page(l, "Subject", 1, 1, "2026-01-01T00:00:00Z", f"Lead sentence here.\n== History ==\n{pad} {s}\n")     # noqa: E731
    pages = {"en": mk("en", ""), "it": mk("it", "The castle passed to the province in 1974."), "de": mk("de", "The castle passed to the province in 1973.")}
    r = body.run(pages, "en", Model(), Embedder(), lambda l, t: {}, workers=1, judge_mode="pairwise")
    fact = {l: {f["id"]: f["fact"] for f in d["facts"]} for l, d in r["languages"].items()}
    assert any("1974" in fact[x["a_lang"]][x["a_id"]] and "1973" in fact[x["b_lang"]][x["b_id"]] for x in r["contrasts"])
    seen = [(x["a_lang"], x["a_id"], x["b_lang"], x["b_id"]) for x in r["relations"]]
    assert len(seen) == len(set(seen)) and r["whole"]["requests"] > 0


def test_sections_without_a_counterpart_are_read_too():
    pages = {"en": page("en", "History"), "it": Page("it", "Subject", 1, 2, "2026-01-01T00:00:00Z", page("it", "Architecture").wikitext)}
    r = body.run(pages, "en", Model(), Embedder(), lambda l, t: {}, workers=1, judge_mode="pairwise", threshold=2)
    assert not r["aligned"]["it"]["pairs"] and r["coverage"] == {"en": 1.0, "it": 1.0}
    assert any(x["a_section"] and x["b_section"] for x in r["relations"])


def test_second_check_marks_doubts_and_loses_nothing():
    rel = [{"a_lang": "en", "a_id": 1, "b_lang": "it", "b_id": 1, "relation": "contradiction", "field": "date", "a_value": "1", "b_value": "2"}]
    facts = {l: {1: {"fact": "f", "quote": "q"}} for l in ("en", "it")}
    found = verify_contrasts(Model(), rel, facts)
    mark_doubts(found)
    assert rel[0]["relation"] == "contradiction" and rel[0]["doubt"].startswith("different things")
    fl = {l: [dict(f, id=i) for i, f in x.items()] for l, x in facts.items()}
    firm = dict(rel[0], a_id=1)
    del firm["doubt"]
    topics = contrast_topics(["en", "it"], fl, [firm, rel[0]])
    assert len(topics) == 2 and "doubts" not in topics[0] and topics[1]["doubts"] == [rel[0]["doubt"]]


def test_addresses_in_summaries_are_masked():
    assert mask_ips("Annullata la modifica di [[Special:Contributions/93.184.216.34|93.184.216.34]] alle 12:30:45") == (
        "Annullata la modifica di [[Special:Contributions/IP 93.184.x.x|IP 93.184.x.x]] alle 12:30:45")
    assert "7334" not in mask_ips("rv 2001:db8:85a3::8a2e:370:7334") and mask_ips("undo ~2026-12345-67.") == "undo (temporary account)."
    for before in ("User talk:", "Usuaria:", "Speciale:Contributi/", ""):
        assert mask_ips(f"[[{before}93.184.216.34|x]]") == f"[[{before}IP 93.184.x.x|x]]"
        assert mask_ips(f"[[{before}2001:db8:85a3::7334|x]]") == f"[[{before}IP 2001:0db8:85a3:…|x]]"
    assert mask_ips("(v2.0.9.5)") == "(v2.0.9.5)"          # a bot's version number
    assert mask_ips("version 1.2.3, 10:20") == "version 1.2.3, 10:20"


def test_quotations_keep_templates_the_reader_sees():
    assert clean_text("It was called ''{{lang|it|ducato de zecca}}''.", "en") == "It was called ducato de zecca."
    assert clean_text("They retreated {{convert|150|km|mi}} to the river.", "en") == "They retreated 150 km to the river."
    assert clean_text("De {{convert|5|to|10|km|mi|0}} et {{unité|20|mm}}, le {{date|2|mai|1920}}.", "fr") == "De 5 to 10 km et 20 mm, le 2 mai 1920."
    assert clean_text("By {{ill|Mario Rossi|it|Mario Rossi}} of X.", "en").startswith("By Mario Rossi")
    assert len(split_sentences("Битва (нем. Zwölfte Isonzoschlacht) была. Потом мир.")) == 2


def test_report_links_and_revision_of_the_lead(tmp_path):
    langs = {"it": {"title": "X", "revid": 999, "chars": 10, "timestamp": "2026-12-01T00:00:00Z", "sections": []}}
    (tmp_path / "structure.json").write_text(json.dumps({"languages": langs, "missing": [], "pivot": "it", "alignments": {}, "analysed": "2026-12-05"}))
    fact = {"id": 1, "fact": "f", "quote": "La frase.", "hedged": False}
    topic = {"field": "date", "label": "f", "languages": [{"lang": "it", "values": [{"value": "1284", "quote": "La frase."}, {"value": "997", "quote": "Altra."}]}]}
    doubt = dict(topic, doubts=["different things: a / b"])
    (tmp_path / "incipit.json").write_text(json.dumps({"languages": {"it": {"revid": 111, "facts": [fact]}}, "contrast_topics": [topic, doubt],
                                                       "relations": [], "clusters": [], "params": {}, "hedged": []}))
    html, stats = build_page("Q1", tmp_path)
    assert "oldid=111" in html and "2026-12-05" in html and "997" in html
    assert html.count("issues/new?") == 3 and "different things: a / b" in html and stats["to_check"] == 1 and "10 false" in html and stats["body_pairs"] is None
    assert "%3Cscript" in issue_link("en", "Q1", "<script>", {"it": 1}, "v", "date", ["it: 1"])
