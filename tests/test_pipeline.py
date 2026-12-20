"""Alignment, judgment, grouping, edit history: logic without network or model."""

import numpy as np

from caleidowiki import golden
from caleidowiki.align import align, candidate_sections, is_service, norm_title, strip_subject
from caleidowiki.facts import extract_facts, judge_pairs
from caleidowiki.history import actor, group
from caleidowiki.incipit import _candidates, contrast_topics
from caleidowiki.llm import parallel, parse_json
from caleidowiki.sections import parse_sections


class StubLLM:
    """Answers with prepared JSON: to test the validation, not the model."""
    def __init__(self, answer):
        self.answer = answer
        self.model = "stub"

    def complete_json(self, system, user, max_tokens=0):
        return self.answer


def test_titles_and_service_sections():
    assert norm_title("  Voci  correlate ") == "voci correlate"
    assert is_service("it", "Voci correlate") and is_service("en", "See also") and not is_service("en", "Career")
    assert strip_subject("Bioetica e religioni", "Bioetica") == "e religioni"
    assert strip_subject("Bioetica", "Bioetica") == "Bioetica"      # if nothing is left, the title is kept


def test_container_section_is_replaced_by_its_children():
    w = "Lead.\n\n== Biografia ==\n\n=== Giovinezza ===\n" + "Testo. " * 60 + "\n\n=== Morte ===\n" + "Testo. " * 60 + "\n\n== Note ==\n<references />\n"
    titles = [s.title for s in candidate_sections("it", parse_sections(w))]
    assert titles == ["Giovinezza", "Morte", "Note"]


def test_align_by_links_and_service_only_with_service():
    a = parse_sections("L.\n\n== Vita ==\n[[Roma]] [[Milano]] [[Pisa]] testo.\n\n== Note ==\nx\n")
    b = parse_sections("L.\n\n== Life ==\n[[Rome]] [[Milan]] [[Pisa]] text.\n\n== Works ==\n[[Book]] text.\n\n== Notes ==\nx\n")
    qa = {"Roma": "Q1", "Milano": "Q2", "Pisa": "Q3"}
    qb = {"Rome": "Q1", "Milan": "Q2", "Pisa": "Q3", "Book": "Q9"}
    pairs, only_a, only_b = align("it", a, qa, "en", b, qb)
    got = {(p.a_title, p.b_title) for p in pairs}
    assert ("Vita", "Life") in got and ("Vita", "Notes") not in got
    assert [s.title for s in only_b if not is_service("en", s.title)] == ["Works"]


def test_extract_facts_rebuilds_quotes_and_drops_bad_indices():
    llm = StubLLM({"facts": [{"id": 1, "sent": [2], "fact": "X was born in 1920.", "type": "date", "hedged": True},
                             {"id": 2, "sent": [9], "fact": "Out of range."},
                             {"id": 3, "sent": [1, 2], "fact": "X is a thing."}]})
    facts = extract_facts(llm, "en", "X", ["X is a thing.", "It was born about 1920."])
    assert [f["fact"] for f in facts] == ["X was born in 1920.", "X is a thing."]
    assert facts[0]["quote"] == "It was born about 1920." and facts[0]["hedged"]
    assert facts[1]["quote"] == "X is a thing. It was born about 1920."


def test_judge_downgrades_contradictions_without_a_verifiable_field():
    fa = [{"id": 1, "fact": "a"}, {"id": 2, "fact": "b"}, {"id": 3, "fact": "c"}, {"id": 4, "fact": "d"}]
    fb = [{"id": 1, "fact": "x"}, {"id": 2, "fact": "y"}]
    llm = StubLLM({"judgments": [
        {"a_id": 1, "b_id": 1, "relation": "contradiction", "field": "date", "a_value": "1920", "b_value": "1921"},
        {"a_id": 2, "b_id": 1, "relation": "contradiction"},                                   # no field
        {"a_id": 3, "b_id": 2, "relation": "contradiction", "field": "other", "a_value": "p", "b_value": "q"},
        {"a_id": 4, "b_id": 7, "relation": "same"}]})                                         # non-existent candidate
    js = {j["a_id"]: j for j in judge_pairs(llm, "en", fa, "it", fb, {1: [1], 2: [1], 3: [2], 4: [1]})}
    assert js[1]["relation"] == "contradiction" and js[1]["field"] == "date"
    assert js[2]["relation"] == "complementary"
    assert js[3]["relation"] == "perspective"
    assert js[4]["relation"] == "none" and js[4]["b_id"] is None


def test_same_numbers_is_not_a_contrast():
    fa, fb = [{"id": 1, "fact": "a"}, {"id": 2, "fact": "b"}], [{"id": 1, "fact": "x"}]
    llm = StubLLM({"judgments": [
        {"a_id": 1, "b_id": 1, "relation": "contradiction", "field": "number", "a_value": "more than 500", "b_value": "almost 500"},
        {"a_id": 2, "b_id": 1, "relation": "contradiction", "field": "number", "a_value": "9,000", "b_value": "90,000"}]})
    js = {j["a_id"]: j["relation"] for j in judge_pairs(llm, "en", fa, "it", fb, {1: [1], 2: [1]})}
    assert js == {1: "complementary", 2: "contradiction"}


def test_candidates_respect_k_and_threshold():
    e = np.eye(3, dtype=np.float32)
    c = _candidates({1: e[0], 2: e[1]}, {10: e[0], 11: e[1], 12: e[2]}, k=2, min_sim=0.5)
    assert c == {1: [10], 2: [11]}


def test_contrast_topics_group_the_same_disagreement():
    facts = {"en": [{"id": 1, "fact": "Reign from 361.", "quote": "from 361"}],
             "de": [{"id": 1, "fact": "Reign from 360.", "quote": "von 360"}],
             "it": [{"id": 1, "fact": "Reign from 361.", "quote": "dal 361"}]}
    rel = [{"a_lang": "en", "b_lang": "de", "a_id": 1, "b_id": 1, "relation": "contradiction", "field": "date", "a_value": "361", "b_value": "360"},
           {"a_lang": "en", "b_lang": "it", "a_id": 1, "b_id": 1, "relation": "same", "field": None, "a_value": None, "b_value": None},
           {"a_lang": "de", "b_lang": "it", "a_id": 1, "b_id": 1, "relation": "contradiction", "field": "date", "a_value": "360", "b_value": "361"}]
    topics = contrast_topics(["en", "de", "it"], facts, rel)
    assert len(topics) == 1 and topics[0]["field"] == "date" and topics[0]["n_pairs"] == 2
    assert {l["lang"]: l["values"][0]["value"] for l in topics[0]["languages"]} == {"en": "361", "de": "360", "it": "361"}


def test_history_groups_edits_and_masks_ips():
    assert actor({"user": "192.0.2.20"}) == "IP 192.0.x.x"
    assert actor({"user": "Mario"}) == "Mario" and actor({"user": "~2026-123"}) == "(temporary account)"
    assert actor({}) == "(hidden user)"
    revs = [{"revid": 2, "parentid": 1, "timestamp": "2024-04-27T10:00:00Z", "user": "192.0.2.1", "size": 900},
            {"revid": 3, "parentid": 2, "timestamp": "2024-04-28T09:00:00Z", "user": "Mario", "size": 1100},
            {"revid": 4, "parentid": 3, "timestamp": "2024-04-29T08:00:00Z", "user": "192.0.2.9", "size": 950},
            {"revid": 5, "parentid": 4, "timestamp": "2024-08-01T08:00:00Z", "user": "Anna", "size": 960}]
    g = group(revs, window_hours=36)
    assert len(g) == 2
    first = g[0]
    assert first["edits"] == 3 and first["actors"] == {"IP 192.0.x.x": 2, "Mario": 1}
    assert first["size_after"] == 950 and first["churn"] == 200 + 150   # the first edit has no parent in the list
    assert g[1]["net"] == 10 and g[1]["before_revid"] == 4


def test_kappa_and_json_parsing_and_parallel_order():
    assert golden.kappa([("a", "a"), ("b", "b"), ("a", "a"), ("b", "b")]) == 1.0
    assert abs(golden.kappa([("a", "a"), ("a", "b"), ("b", "a"), ("b", "b")])) < 1e-9
    assert parse_json('```json\n{"x": [1, 2]}\n```') == {"x": [1, 2]}
    assert parse_json('Here it is: {"x": 1} thanks') == {"x": 1}
    assert parallel(lambda n: n * n, [3, 1, 2], workers=3) == [9, 1, 4]


def test_llm_summary_format(tmp_path):
    import re
    from caleidowiki.llm import LLM
    llm = LLM(tmp_path / "c.sqlite", "claude-haiku-5-5", "openrouter")
    llm.calls, llm.cached, llm.billed_usd = 8, 33, 0.0285
    llm.usage.update(input=90000, cache_read=88, output=46356)
    s = llm.summary()
    assert s == ("anthropic/claude-haiku-5.5 via openrouter: 8 calls (33 cached), 90088 tokens in, 46356 out, "
                 "0.0285 $ charged")
    assert " via " in s and re.search(r"([\d.]+) \$ charged", s).group(1) == "0.0285"
