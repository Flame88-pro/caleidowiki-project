"""Tables compared cell by cell: abbreviations, columns, rows, orientation."""

from caleidowiki.tables import codes, compare, page_tables, variant

EN = """== Table ==
{| class="wikitable"
! United States !! Italy !! France !! Germany !! Spain
|-
| Fine (F-12 or F-15) || MB (Molto Bello) || TB (Très Beau) || S (Schön) || BC+
|-
| Very Fine (VF-20 to VF-35) || BB (Bellissimo) || TTB (Très Très Beau) || SS (Sehr schön) || MBC
|-
| Extremely Fine (XF-40 or XF-45) || SPL (Splendido) || SUP (Superbe) || VZ (Vorzüglich) || EBC
|-
| Mint State (MS-65 to MS-70) || FDC (Fior di Conio) || FDC (Fleur de Coin) || STGL (Stempelglanz) || FDC
|}
"""

# Same rows, but the US column is shifted by one grade and the German abbreviation is spelled differently.
IT = """== Tabella ==
{| class="wikitable"
! {{USA}} !! {{ITA}} !! {{FRA}} !! {{DEU}} !! {{ESP}}
|-
| VF 25 || MB(Molto Bello) || TB(Très Beau) || S(Schön) || BC+
|-
| XF 45 || BB(Bellissimo) || TTB(Très Très Beau) || SS(Sehr Schön) || MBC
|-
| MS 60 || SPL(Splendido) || SUP(Superbe) || VZ(Vorzüglich) || EBC
|-
| MS 65 || FDC(Fior di Conio) || FDC(Fleur de Coin) || ST(Stempelglanz) || FDC
|}
"""

# Rows and columns swapped: countries as rows.
NL = """== Tabel ==
{| class="wikitable"
! Land !! Fr !! Zfr !! Pr !! FDC
|-
| Italië || MB (Molto Bello) || BB (Bellissimo) || SPL (Splendido) || FDC (Fior di Conio)
|-
| Frankrijk || TB (Très Beau) || TTB (Très Très Beau) || SUB (Superbe) || FDC
|-
| Duitsland || S (Schön) || SS (Sehr schön) || VZ (Vorzüglich) || STGL (Stempelglanz)
|-
| Spanje || BC+ || MBC || EBC || FDC
|}
"""


def test_codes_extracts_abbreviations_numbers_and_ranges():
    assert codes("SPL(Splendido)") == {"SPL"}
    assert codes("Extremely Fine (XF-40 or XF-45)") == {"XF40", "XF45"}
    assert "VF25" in codes("Very Fine (VF-20 to VF-35)")
    assert codes("EF/XF") == {"EF", "XF"}
    assert codes("100% + luster") == frozenset()      # free text
    assert codes("") == frozenset()


def test_variant_recognises_same_expansion_and_punctuation():
    assert variant("SUP (Superbe)", "SUB (Superbe)")
    assert variant("SC", "S/C (Sin Circular)")
    assert variant("STGL (Stempelglanz)", "ST(Stempelglanz)")
    assert not variant("SPL (Splendide)", "SUP (Superbe)")


def test_shifted_key_column_is_found():
    a, b = page_tables("en", EN)[0], page_tables("it", IT)[0]
    c = compare(a, b)
    assert c is not None and not c["b"]["transposed"]
    assert len(c["columns"]) == 5 and c["matched_rows"] == 4
    real = [(d["a_cell"], d["b_cell"]) for r in c["rows"] for d in r["differ"] if d["kind"] == "diverso"]
    assert ("Extremely Fine (XF-40 or XF-45)", "MS 60") in real
    assert ("Fine (F-12 or F-15)", "VF 25") in real
    assert ("Very Fine (VF-20 to VF-35)", "XF 45") in real
    assert c["differ_by_column"][0]["rows"] == 3            # the US column, three rows
    assert c["variant_cells"] == 1                           # STGL / ST


def test_transposed_table_is_matched():
    a, b = page_tables("en", EN)[0], page_tables("nl", NL)[0]
    c = compare(a, b)
    assert c is not None and c["b"]["transposed"]
    variants = [(d["a_cell"], d["b_cell"]) for r in c["rows"] for d in r["differ"] if d["kind"] == "variante"]
    assert ("SUP (Superbe)", "SUB (Superbe)") in variants


def test_unrelated_tables_do_not_match():
    other = "== T ==\n{| class=\"wikitable\"\n! Year !! Title\n|-\n| 1950 || Alpha\n|-\n| 1951 || Beta\n|-\n| 1952 || Gamma\n|}\n"
    assert compare(page_tables("en", EN)[0], page_tables("en", other)[0]) is None
