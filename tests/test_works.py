"""Lists of works: title and year, grouped by the kind of section."""

from caleidowiki.works import compare_pages, kind, norm, page_works

EN = """Lead.

== Bibliography ==
=== History ===
* ''The Old Kingdom'' (1968), Houghton<ref>A note with ''Other Title'' (1999).</ref>
* ''[[Words from Maps|Words from Maps]]'' (1961)
* ''Two Editions'' (1964), revised edition 1972

== Awards ==
* 1983 – Prize for ''The Old Kingdom''
"""

ES = """Entrada.

== Obras ==
* 1970: ''El reino antiguo'' (Título original: ''The Old Kingdom'')
* 1961: ''Palabras en el mapa'' (''Words from Maps'')
* 1972: ''Dos ediciones'' (''Two Editions'')
"""


def test_norm_and_kind():
    assert norm("The Old Kingdom") == "old kingdom" and norm("I, Robot") == "i robot"
    assert kind("Awards and recognition") == "premi" and kind("Premi e riconoscimenti") == "premi"
    assert kind("Film") == "adattamenti" and kind("Novels") == "opere"


def test_items_have_titles_years_and_ignore_references():
    w = page_works(EN)
    assert w["opere\told kingdom"]["years"] == {"1968"}
    assert "opere\tother title" not in w                      # it was inside a footnote
    assert w["opere\twords from maps"]["title"] == "Words from Maps"
    assert w["premi\told kingdom"]["years"] == {"1983"}       # the award year is kept separate


def test_incompatible_years_are_a_contrast_and_shared_years_are_not():
    res = compare_pages("en", {"en": EN, "es": ES})
    titles = {c["title"]: c for c in res["contrasts"]}
    assert set(titles) == {"The Old Kingdom"}                 # 1968 versus 1970
    c = titles["The Old Kingdom"]
    assert {l["lang"]: l["years"] for l in c["languages"]} == {"en": ["1968"], "es": ["1970"]}
    assert res["shared_titles"] == 3 and res["agreeing_titles"] == 2   # "Two Editions": 1964/1972 and 1972 agree
