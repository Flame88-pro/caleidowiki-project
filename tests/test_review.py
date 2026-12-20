"""Human-review sample: blind sheet, reading back, agreement."""

import csv
import json

import pytest

openpyxl = pytest.importorskip("openpyxl")

from caleidowiki import review  # noqa: E402

HEAD = ["a_lang", "b_lang", "a_id", "a_fact", "a_quote", "opus_in_b_text", "opus_b_id", "opus_b_fact",
        "opus_relation", "opus_values", "haiku_b_id", "haiku_relation", "human_relation", "human_b_id", "note"]
RELS = ["same", "complementary", "none", "contradiction", "a_more_specific"]


def _setup(tmp_path):
    g, d = tmp_path / "golden" / "Q1", tmp_path / "data" / "Q1"
    g.mkdir(parents=True)
    d.mkdir(parents=True)
    facts = [{"id": i, "fact": f"fact {i}", "quote": f"sentence {i}"} for i in range(1, 11)]
    res = {"languages": {l: {"facts": facts, "lead_text": f"lead {l}"} for l in ("en", "it", "de")}}
    (d / "incipit.json").write_text(json.dumps(res), encoding="utf-8")
    pages = {l: {"title": f"T {l}", "url": f"https://{l}.wikipedia.org/w/index.php?oldid=1"} for l in ("en", "it", "de")}
    (d / "manifest.json").write_text(json.dumps({"pages": pages}), encoding="utf-8")
    with open(g / "review.tsv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(HEAD)
        for a, b in (("en", "it"), ("it", "en"), ("en", "de")):
            for i in range(1, 11):
                rel = RELS[i % len(RELS)]
                bid = "" if rel == "none" else str(i)
                w.writerow([a, b, i, f"fact {i}", f"sentence {i}", "yes", bid, "", rel, "", bid,
                            rel if i % 3 else "complementary", "", "", ""])
    return tmp_path / "golden", tmp_path / "data"


def test_sample_is_blind_filtered_and_reads_back(tmp_path):
    gdir, ddir = _setup(tmp_path)
    picked = review.sample(review.load_rows(gdir), n=12, langs={"en", "it"}, n_disagree=4, n_none=2)
    assert len(picked) == 12
    assert all({r["a_lang"], r["b_lang"]} == {"en", "it"} for r in picked)          # no German
    assert sum(r["opus_relation"] == "contradiction" for r in picked) == 4            # every contrast
    assert len({review.fact_key(r) for r in picked}) == 12                             # each fact A once
    xlsx, key = gdir / "c.xlsx", gdir / "c.json"
    review.write_xlsx(xlsx, picked, ddir, key)

    wb = openpyxl.load_workbook(xlsx)
    ws = wb["Review"]
    cells = {str(c.value) for row in ws.iter_rows() for c in row if c.value is not None}
    assert not any(c in cells for c in ("contradiction", "complementary", "same"))      # blind sheet
    keyrows = json.loads(key.read_text(encoding="utf-8"))["rows"]
    for i, k in enumerate(keyrows):
        ws.cell(i + 2, 8).value = k["opus_relation"] if i else "WRONG"
    wb.save(xlsx)

    ag = review.agreement(review.read_xlsx(xlsx), keyrows)
    assert ag["filled"] == 12 and ag["valid"] == 11 and ag["invalid_labels"] == [(1, "wrong")]
    assert ag["agreement_opus_human"] == 1.0


def test_flags_sheet_reads_current_and_earlier_verdicts(tmp_path):
    from openpyxl import Workbook
    for sheet, rows in (("Flags", [("contradiction (date)", "true contradiction"), ("perspective", "false alarm"),
                                   ("perspective", "true contradiction"), ("contradiction", "don't know")]),
                        ("Segnalazioni", [("contraddizione (date)", "contraddizione vera"), ("prospettiva", "falso allarme"),
                                          ("prospettiva", "contraddizione vera"), ("contraddizione", "non so")])):
        wb = Workbook()
        ws = wb.active
        ws.title = sheet
        ws.append(review.FLAG_HEAD)
        for i, (says, verdict) in enumerate(rows, 1):
            ws.append([i, "T", "en / it", says, "", "", "", "", "", verdict, ""])
        path = tmp_path / f"{sheet}.xlsx"
        wb.save(path)
        ag = review.read_flags_xlsx(path)
        assert ag["judged"] == 4 and ag["all"] == {"judged": 3, "correct": 2, "precision": 0.667, "exact_type": 1}
        assert ag["perspective"]["correct"] == 1 and ag["perspective"]["exact_type"] == 0
