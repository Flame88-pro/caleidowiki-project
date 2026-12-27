"""Body layer: sections the pivot lacks, spending cap, second check; masking and quotations."""

import json
import re

import numpy as np
import pytest

from caleidowiki import body
from caleidowiki.facts import is_table_row, mark_doubts, verify_contrasts
from caleidowiki.history import mask_ips
from caleidowiki.incipit import contrast_topics
from caleidowiki.llm import BudgetReached, LLMError
from caleidowiki.questions import cards, fingerprint, group, merged, tell
from caleidowiki.report import build_page, build_pages, issue_link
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
        self.conflicts = lambda user: []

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
        elif "look for disagreements" in system:
            out = {"conflicts": self.conflicts(user)}
        elif "possible disagreements" in system:
            out = {"first": [1]}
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


def test_a_contrast_in_other_words_is_found_by_reading_the_lists():
    """Nothing in common between the two sentences: similarity never pairs them."""
    mk = lambda l, s: Page(l, "Subject", 1, 1, "2026-01-01T00:00:00Z", f"Lead sentence here.\n== {l} ==\n{s}\n")     # noqa: E731
    pages = {"en": mk("en", "She entered two Games altogether, those held during 2012 and during 2020, and never again afterwards."),
             "it": mk("it", "Undicesimo posto conquistato a Parigi nella finale olimpica del salto, dopo una notte passata in ospedale.")}
    m = Model()

    def conflicts(user):
        a, b = user.split("Claims of version B")
        i = [int(re.search(r"([AB])(\d+): [^\n]*(?:two Games|Undicesimo)", x).group(2)) for x in (a, b)]
        return [{"a_id": f"A{i[0]}", "b_id": i[1], "field": "number", "a_value": "two", "b_value": "a third, Paris"},
                {"a_id": 999, "b_id": 1, "field": "number", "a_value": "1", "b_value": "2"}, {"a_id": i[0], "b_id": i[1], "field": "mood"}, "?"]
    m.conflicts = conflicts
    r = body.run(pages, "en", m, Embedder(), lambda l, t: {}, workers=1, judge_mode="pairwise", threshold=2, verify=True)
    found = [x for x in r["contrasts"] if x.get("listed")]
    assert len(found) == 1 and found[0]["doubt"] and found[0]["rank"] == 1 and r["lists"]["contrasts"] == 1
    assert [t["rank"] for t in r["contrast_topics"] if "rank" in t] == [1]
    keys = [frozenset(((x["a_lang"], x["a_id"]), (x["b_lang"], x["b_id"]))) for x in r["relations"]]
    assert len(keys) == len(set(keys))


def test_table_rows_are_told_from_prose():
    assert is_table_row("Year: 2020; Place: Rome; Mark: 3.") and is_table_row("2012; London; 21st; 2.21 m.")
    assert not is_table_row("The castle was enlarged in the late 14th century; the loggia, which faces the town, came later; it is still there today.")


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
    aside = build_pages("Q1", tmp_path)[1]
    assert html.count("issues/new?") == 2 and "different things: a / b" not in html and "different things: a / b" in aside and stats["set_aside"] == 1 and "Expect false alarms" in html and stats["body_pairs"] is None
    assert "%3Cscript" in issue_link("en", "Q1", "<script>", {"it": 1}, "v", "date", ["it: 1"])


def _contrasts(tmp_path, n_firm, n_doubts):
    q = lambda n: [{"lang": "it", "values": [{"value": f"{n}1", "quote": "Una."}]}, {"lang": "en", "values": [{"value": f"{n}2", "quote": "One."}]}]     # noqa: E731
    topics = [{"field": "date", "label": f"fact {n}.", "languages": q(n), **({"doubts": [f"why {n}."]} if n > n_firm else {}), **({"rank": 1} if n == n_firm + n_doubts else {})}
              for n in range(1, n_firm + n_doubts + 1)]
    b = {"pivot": "en", "languages": {l: {"revid": 1, "title": "X", "sections": [], "facts": []} for l in ("en", "it")}, "aligned": {}, "relations": [],
         "contrasts": [], "contrast_topics": topics, "coverage": {}, "params": {}}
    (tmp_path / "body.json").write_text(json.dumps(b))
    return b


def test_the_doubts_have_a_page_of_their_own(tmp_path):
    _contrasts(tmp_path, 1, 13)
    page, aside, stats = build_pages("Q1", tmp_path)
    assert (stats["contrasts"], stats["set_aside"]) == (1, 13) and "Q1-doubts.html" in page
    assert aside.index("fact 14.") < aside.index("fact 2.")           # the most promising first
    assert all(f"why {n}." in aside and f"why {n}." not in page for n in range(2, 15))
    _contrasts(tmp_path, 1, 0)
    assert build_pages("Q1", tmp_path)[1] is None


def test_the_reader_chooses_the_language_to_look_from(tmp_path):
    langs = ("en", "it", "de")
    facts = {l: [{"id": n, "fact": "f", "quote": f"{l} {n}."} for n in (1, 2)] for l in langs}
    rel = lambda a, b, n: {"a_lang": a, "a_id": n, "b_lang": b, "b_id": n, "relation": "contradiction", "field": "date", "a_value": a, "b_value": b}     # noqa: E731
    relations = [rel("en", "de", 1), rel("it", "de", 2), {**rel("en", "de", 2), "relation": "same"}]     # on 2 English is quoted by nobody
    b = {"pivot": "en", "languages": {l: {"revid": 1, "title": "X", "sections": [], "facts": facts[l]} for l in langs}, "aligned": {}, "relations": relations,
         "contrasts": [], "contrast_topics": contrast_topics(list(langs), facts, relations), "coverage": {}, "params": {}}
    assert sorted(q["between"] for q in merged(None, None, b)) == [["de", "en"], ["de", "it"]]

    class Teller:
        model = "m"

        def complete_json(self, system, user, max_tokens):
            if "numbered list" in system:
                return {"same": [{"items": [1, 1, 9]}]}
            return {"answers": [{"n": 1, "real": True, "it": "Due date.", "en": "Two dates."}, {"n": 2, "real": False, "it": "Concordano."}, {"n": 9}, "?"]}
    empty = {"of": fingerprint(cards(None, b)), "questions": [{"en": f"Q{n}?", "it": f"D{n}?", "items": [["body", n]]} for n in (0, 1)]}
    (tmp_path / "body.json").write_text(json.dumps(b))
    (tmp_path / "questions.json").write_text(json.dumps(empty))
    page = build_pages("Q1", tmp_path, "it")[0]
    assert page.count('name="view"') == 4 and 'id="v-it" checked' in page and "Mostra gli altri 1" in page and "<script" not in page
    told = tell(Teller(), "X", empty, None, b)
    assert [(q["doubtful"], q["tells"][0]["it"]) for q in merged(told, None, b)] == [(False, "Due date."), (True, "Concordano.")]


def test_questions_with_one_cause_are_joined():
    b = {"contrast_topics": [{"field": "name", "label": "l", "languages": [{"lang": l, "values": [{"value": v, "quote": v}]} for l, v in (("it", f"a{n}"), ("en", f"b{n}"))]}
                             for n in range(3)], "languages": {}, "relations": []}

    class Teller:
        model = "m"

        def complete_json(self, system, user, max_tokens):
            if "numbered list" in system:
                return {"same": [{"items": [1, 3], "it": "Chi erano i genitori?", "en": "Who were the parents?"}]}
            return {"answers": [{"n": n, "real": True, "it": f"s{n}"} for n in (1, 2, 3)]}
    g = {"of": fingerprint(cards(None, b)), "questions": [{"en": f"Q{n}", "items": [["body", n]]} for n in range(3)]}
    qs = merged(tell(Teller(), "X", g, None, b), None, b)
    assert len(qs) == 2 and sorted(i for q in g["questions"] for _, i in q["items"]) == [0, 1, 2]
    one = next(q for q in qs if q["it"])
    assert one["it"] == "Chi erano i genitori?" and [x["it"] for x in one["tells"]] == ["s1", "s3"]


def test_one_card_for_one_question_and_no_contrast_lost(tmp_path):
    body_ = _contrasts(tmp_path, 2, 60)

    class Grouper:
        model, seen = "m", []

        def complete_json(self, system, user, max_tokens):
            self.seen.append(user)
            if len(self.seen) == 1:
                return {"questions": [{"en": "When?", "it": "Quando?", "items": [1, 2, 3, 3, 999, "x"]}, {"en": "Where?", "items": [3, 4]}, {"items": [5]}, "?"]}
            return {"questions": [{"q": "Q1", "items": [51, 4]}, {"q": 7, "items": [52]}]}
    g = group(Grouper(), "X", None, body_)
    assert len(Grouper.seen) == 2 and "Q1. When?" in Grouper.seen[1]
    placed = [tuple(x) for q in g["questions"] for x in q["items"]]
    assert sorted(placed) == [("body", n) for n in range(62)]                 # each contrast once
    assert [n for _, n in g["questions"][0]["items"]] == [0, 1, 2, 50] and [n for _, n in g["questions"][1]["items"]] == [3]
    qs = merged(g, None, body_)
    assert qs[0]["it"] == "Quando?" and not qs[0]["doubtful"] and len(qs[0]["more"]) == 3 and sum(not q["doubtful"] for q in qs) == 1
    (tmp_path / "questions.json").write_text(json.dumps(g))
    page, _, stats = build_pages("Q1", tmp_path, "it")
    assert "Quando?" in page and "why 3." in page and stats["contrasts"] == 1
    body_["contrast_topics"].pop()                                            # another analysis: the old grouping does not apply
    assert len(merged(g, None, body_)) == 61
