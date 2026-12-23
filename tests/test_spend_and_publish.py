"""Paid calls are always counted, and a poorer analysis never replaces a richer one."""

import argparse
import json
import sys
import time

import pytest

from caleidowiki import cli, llm as L, publish
from caleidowiki.web import Runner


def fake_llm(tmp_path, monkeypatch, answers, usd=0.01, cap=None):
    it = iter(answers)
    monkeypatch.setattr(L.LLM, "_openrouter",
                        lambda self, s, u, n: (*(lambda a: (a, {"input": 1, "output": 1, "cache_read": 0, "cache_write": 0}))(next(it)), usd, False))
    m = L.LLM(tmp_path / "c.sqlite", provider="openrouter")
    m.max_usd = cap
    return m


def test_unusable_answers_are_paid_but_not_cached(tmp_path, monkeypatch):
    m = fake_llm(tmp_path, monkeypatch, ["no", "nope", '{"a": 1}'])
    before = L.spent_total()
    with pytest.raises(L.LLMError):
        m.complete_json("s", "u")
    assert abs(L.spent_total() - before - 0.02) < 1e-9 and abs(m.cost_usd() - 0.02) < 1e-9
    assert m.complete_json("s", "u") == {"a": 1}          # asked again, not failed for ever


def test_parallel_calls_do_not_overshoot_the_cap(tmp_path, monkeypatch):
    def slow(self, s, u, n):
        time.sleep(0.02)
        return "{}", {"input": 1, "output": 1, "cache_read": 0, "cache_write": 0}, 0.003, False
    monkeypatch.setattr(L.LLM, "_openrouter", slow)
    m = L.LLM(tmp_path / "c.sqlite", provider="openrouter")
    m.max_usd = 0.02
    with pytest.raises(L.BudgetReached):
        L.parallel(lambda i: m.complete("s", str(i)), list(range(40)), 8)
    assert m.cost_usd() <= 0.02 + 0.003


def run_args(tmp_path, **kw):
    d = dict(cache="c", ref="Q1", langs="it,en", pivot="en", max_usd=0.5, no_model=False, history_langs="it", since=None,
             workers=1, out=str(tmp_path / "d"), site=str(tmp_path / "s"), lang="en", record_spend=True, replace=False)
    return argparse.Namespace(**{**d, **kw})


def test_cost_of_a_failed_step_is_counted(tmp_path, monkeypatch, capsys):
    def step(argv):
        if argv[2] in ("incipit", "body"):
            L._count_spend(0.03)
            raise RuntimeError("boom") if argv[2] == "body" else L.LLMError("no summary printed")
        return 0
    monkeypatch.setattr(cli, "main", step)
    monkeypatch.setattr(cli, "WikiClient", lambda c: None)
    monkeypatch.setattr(cli, "resolve_qid", lambda c, r: "Q1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    assert cli.cmd_run(run_args(tmp_path)) == 1
    out = capsys.readouterr().out
    assert out.count("0.0300 $ charged") == 2 and "spending of the analysis: 0.0600 $" in out
    assert json.loads((tmp_path / "d" / "web_spend.jsonl").read_text())["usd"] == 0.06


def test_spending_of_a_killed_run_is_recovered(tmp_path):
    code = ("import os; open(os.environ['CALEIDOWIKI_SPEND_JOURNAL'],'a').write('0.040000\\n0.020000\\n'); os._exit(9)")
    r = Runner(data=tmp_path, site=tmp_path / "s", command=lambda j: [sys.executable, "-c", code])
    job = r.submit("it:X", "it,en", "it")
    end = time.time() + 20
    while job.state in ("queued", "running") and time.time() < end:
        time.sleep(0.02)
    with r.lock:        # the ledger is written and the journal removed under this lock
        pass
    assert job.state == "failed" and abs(job.usd - 0.06) < 1e-9
    (tmp_path / "web_spend.running").write_text("it:Y\n0.050000\n0.01")     # the web process itself was restarted
    r2 = Runner(data=tmp_path, site=tmp_path / "s")
    assert abs(r2.spent("20") - 0.12) < 1e-9 and not (tmp_path / "web_spend.running").exists()


def analysis(d, langs, body=None, **files):
    d.mkdir(parents=True)
    (d / "structure.json").write_text(json.dumps({"languages": {l: {} for l in langs}, "missing": []}))
    if body is not None:
        (d / "body.json").write_text(json.dumps(body))
    for n, x in files.items():
        (d / f"{n}.json").write_text(json.dumps(x))


def test_poorer_results_are_refused(tmp_path):
    full = {"aligned": {"it": {"pairs": [1, 2, 3]}}}
    analysis(tmp_path / "old", ["en", "it", "de"], full, incipit={})
    cases = {"fewer": (["nl"], full, {"incipit": {}}), "nolead": (["en", "it", "de"], full, {}),
             "partial": (["en", "it", "de"], {"aligned": {"it": {"pairs": [1]}}, "incomplete": {"pairs": 2}}, {"incipit": {}}),
             "empty": ([], None, {})}
    for name, (langs, body, files) in cases.items():
        analysis(tmp_path / name, langs, body, **files)
        assert publish.poorer(tmp_path / "old", tmp_path / name), name
    analysis(tmp_path / "good", ["en", "it", "de", "fr"], full, incipit={})
    assert publish.poorer(tmp_path / "old", tmp_path / "good") is None
    assert publish.poorer(tmp_path / "nothing", tmp_path / "empty")        # an item without articles is never listed


def test_run_keeps_languages_and_previous_version(tmp_path, monkeypatch, capsys):
    data = tmp_path / "d"
    analysis(data / "Q1", ["en", "it", "de"])
    (data / "Q1" / "history.de.json").write_text("{}")
    seen = []

    def step(argv):
        if argv[2] == "structure":
            seen.append(argv[argv.index("--langs") + 1])
            analysis(__import__("pathlib").Path(argv[argv.index("--out") + 1]) / "Q1", ["nl", "en", "it", "de"])
        return 0
    monkeypatch.setattr(cli, "main", step)
    monkeypatch.setattr(cli, "WikiClient", lambda c: None)
    monkeypatch.setattr(cli, "resolve_qid", lambda c, r: "Q1")
    assert cli.cmd_run(run_args(tmp_path, langs="nl", no_model=True)) == 0
    assert seen == ["nl,en,it,de"] and "nl" in publish.analysed_langs(data / "Q1")
    assert (data / "Q1" / "history.de.json").exists() and (data / "_previous" / "Q1" / "structure.json").exists()


def test_a_different_value_is_never_dropped_as_a_repetition():
    from caleidowiki.report import _adds_nothing
    assert _adds_nothing("to 9 November 1917", "9 November 1917")
    assert not _adds_nothing("19 November 1917", "9 November 1917")
    assert not _adds_nothing("18000", "8000")
    assert not _adds_nothing("5 to 8 million", "5")
    assert not _adds_nothing("not Venetian", "Venetian")
