"""Plain text, sentences and tables: all on wikitext written for the tests."""

from caleidowiki.sections import parse_sections
from caleidowiki.text import clean_text, lead_text, split_sentences, tables_to_rows

WIKI = """{{Short description|A test page}}
{{Infobox thing
| name = Thing
}}
'''Thing''' ({{IPA|θɪŋ}}; born {{date|2|January|1920}}) is a [[test object]].<ref>{{Cite book|title=Book}}</ref> It weighs {{formatnum:10000}} grams.
[[File:Thing.jpg|thumb|A caption that must not appear]]

== History ==
Robert A. Heinlein met it in 14 a.C. – or so they say. It was sold. Dr. Who kept it.

== Grades ==
{| class="wikitable"
! {{USA}} !! {{ITA}}
|-
| MS 60 || SPL(Splendido)
|-
| style="x" | XF 45 || BB(Bellissimo)
|}

=== Sub ===
Text of the subsection.

== Notes ==
<references />
"""


def test_lead_keeps_dates_and_numbers_and_drops_noise():
    t = lead_text(WIKI, "en")
    assert "2 January 1920" in t
    assert "10000 grams" in t
    assert "Book" not in t and "caption" not in t and "Infobox" not in t and "test page" not in t
    assert t.startswith("Thing (")


def test_bio_template_is_rendered_in_italian():
    w = "{{Bio\n|Nome = Ada\n|Cognome = Rossi\n|Sesso = F\n|LuogoNascita = Roma\n|GiornoMeseNascita = 1 marzo\n|AnnoNascita = 1900\n|LuogoMorte = Pisa\n|GiornoMeseMorte = 2 aprile\n|AnnoMorte = 1980\n|Attività = pittrice\n|Nazionalità = italiana\n}}\nFu attiva a Roma.\n"
    t = lead_text(w, "it")
    assert "Ada Rossi (Roma, 1 marzo 1900 – Pisa, 2 aprile 1980) è stata una pittrice italiana." in t


def test_sentences_do_not_break_on_abbreviations():
    s = split_sentences("Robert A. Heinlein met it in 14 a.C. – or so they say. It was sold. Dr. Who kept it.")
    assert s == ["Robert A. Heinlein met it in 14 a.C. – or so they say.", "It was sold.", "Dr. Who kept it."]


def test_sentences_german_dates_polish_abbreviations_japanese():
    assert len(split_sentences("Er starb am 26. Juni 363 in Maranga. Danach kam Jovian.")) == 2
    assert len(split_sentences("Julian (ur. w 331, zm. 26 czerwca 363) – cesarz. Znany jako Apostata.")) == 2
    assert split_sentences("彼は作家である。その著作は多い。") == ["彼は作家である。", "その著作は多い。"]


def test_tables_become_rows_with_headers():
    secs = parse_sections(WIKI)
    grades = next(s for s in secs if s.title == "Grades")
    rows = split_sentences(clean_text(tables_to_rows(WIKI[grades.start:grades.end].split("\n", 1)[1]), "en"))
    assert "USA: MS 60; ITA: SPL(Splendido)." in rows
    assert "USA: XF 45; ITA: BB(Bellissimo)." in rows   # the cell's style attribute is removed


def test_sections_levels_paths_and_counts():
    secs = parse_sections(WIKI)
    assert [s.title for s in secs] == ["", "History", "Grades", "Sub", "Notes"]
    sub = secs[3]
    assert sub.level == 3 and sub.path == ["Grades", "Sub"]
    assert secs[2].tables == 1 and secs[0].refs == 1 and secs[0].images == 1


def test_section_title_keeps_template_parameter():
    secs = parse_sections("Lead.\n\n== Au {{s-|XIX}} ==\nTexte.\n")
    assert secs[1].title == "Au XIX"
