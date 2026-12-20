"""Injected falsehoods: replacement in the sentences and scoring."""

import pytest

from caleidowiki import inject


def _res(relations):
    langs = {"en": {"facts": [{"id": 1, "sent": [1], "fact": "born 1900"}, {"id": 2, "sent": [2], "fact": "x"}]},
             "it": {"facts": [{"id": 1, "sent": [1], "fact": "born 1900"}]}}
    return {"languages": langs, "relations": relations, "candidates": {"en-it": {"1": [1], "2": []}}}


def test_apply_replaces_once_and_refuses_missing_text():
    inj = {"id": "a", "sent": 2, "old": "1900", "new": "1910"}
    assert inject.apply(["one", "born in 1900"], [inj]) == ["one", "born in 1910"]
    with pytest.raises(ValueError):
        inject.apply(["one", "two"], [inj])


def test_score_counts_hit_on_target_and_reports_miss_cause():
    inj = [{"id": "a", "sent": 1, "kind": "date", "targets": [["it", 1]]}]
    base = _res([{"a_lang": "en", "a_id": 1, "b_lang": "it", "b_id": 1, "relation": "same"}])
    hit = _res([{"a_lang": "en", "a_id": 1, "b_lang": "it", "b_id": 1, "relation": "contradiction"}])
    assert inject.score(base, hit, "en", inj)["rows"][0]["found"]
    row = inject.score(base, base, "en", inj)["rows"][0]
    assert not row["found"] and row["missed"] == {"it1": "same"}
