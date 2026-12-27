"""`caleidowiki run`: one spending cap for lead, body and edit history."""

import argparse
import json
from pathlib import Path

from caleidowiki import cli


def _structure(argv):
    """What the real `structure` step leaves behind: without it there is nothing to publish."""
    if argv[2] == "structure":
        d = Path(argv[argv.index("--out") + 1]) / "Q1"
        d.mkdir(parents=True)
        (d / "structure.json").write_text('{"languages": {"it": {}, "en": {}}, "missing": []}', encoding="utf-8")


def _run(monkeypatch, tmp_path, costs, max_usd=0.5, record=False, key=True):
    calls = []

    def fake_main(argv):
        step = argv[2]
        _structure(argv)
        cap = float(argv[argv.index("--max-usd") + 1]) if "--max-usd" in argv else None
        calls.append((step, cap, "--judge" in argv))
        usd = costs.get(step, 0.0)
        if cap is not None:
            print(f"model via provider: 3 calls (0 cached), 10 tokens in, 5 out, {usd:.4f} $ charged")
        return 0

    monkeypatch.setattr(cli, "main", fake_main)
    monkeypatch.setattr(cli, "WikiClient", lambda cache: None)
    monkeypatch.setattr(cli, "resolve_qid", lambda client, ref: "Q1")
    if key:
        monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    else:
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    args = argparse.Namespace(cache="c.sqlite", ref="it:X", langs="it,en", pivot="en", max_usd=max_usd, no_model=False,
                              history_langs="it,en", since="2025-01-01", workers=1, out=str(tmp_path), site=str(tmp_path / "s"),
                              lang="en", record_spend=record, replace=False)
    rc = cli.cmd_run(args)
    return rc, calls


def test_caps_of_all_model_steps_stay_within_the_cap(monkeypatch, tmp_path):
    # every step spends its whole cap: the sum must not exceed the cap of the analysis
    spent = {}

    def greedy(argv):
        step = argv[2]
        _structure(argv)
        if "--max-usd" in argv:
            cap = float(argv[argv.index("--max-usd") + 1])
            spent[step] = spent.get(step, 0) + cap
            print(f"m via p: 1 calls (0 cached), 1 tokens in, 1 out, {cap:.4f} $ charged")
        return 0

    monkeypatch.setattr(cli, "main", greedy)
    monkeypatch.setattr(cli, "WikiClient", lambda cache: None)
    monkeypatch.setattr(cli, "resolve_qid", lambda client, ref: "Q1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    args = argparse.Namespace(cache="c", ref="Q1", langs="it,en", pivot="en", max_usd=0.5, no_model=False,
                              history_langs="it,en", since=None, workers=1, out=str(tmp_path), site=str(tmp_path / "s"),
                              lang="en", record_spend=False, replace=False)
    cli.cmd_run(args)
    assert set(spent) == {"incipit", "body", "group", "history"}
    assert sum(spent.values()) <= 0.5 + 1e-9
    assert spent["history"] >= 0.09   # the reserve of the two histories


def test_unspent_budget_passes_on_and_history_is_judged(monkeypatch, tmp_path):
    rc, calls = _run(monkeypatch, tmp_path, {"incipit": 0.02, "body": 0.05})
    caps = {(s, i): c for i, (s, c, _) in enumerate(calls)}
    lead = next(c for s, c, _ in calls if s == "incipit")
    body = next(c for s, c, _ in calls if s == "body")
    hist = [(c, j) for s, c, j in calls if s == "history"]
    assert rc == 0 and lead == 0.12 and body == 0.34      # 0.5/4 less nothing; 0.5 - 0.02 - 0.04 - 2 x 0.05
    assert hist == [(0.10, True), (0.10, True)]           # the body left room: each history gets the full 0.10


def test_no_key_means_no_model_arguments(monkeypatch, tmp_path):
    rc, calls = _run(monkeypatch, tmp_path, {}, key=False)
    assert [s for s, _, _ in calls][:3] == ["structure", "tables", "works"]
    assert all(c is None and not j for s, c, j in calls)
    assert not any(s in ("incipit", "body") for s, _, _ in calls)


def test_record_spend_writes_one_ledger_row(monkeypatch, tmp_path):
    _run(monkeypatch, tmp_path, {"incipit": 0.02, "body": 0.05, "history": 0.01}, record=True)
    rows = [json.loads(x) for x in (tmp_path / "web_spend.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1 and set(rows[0]) == {"date", "time", "qid", "ref", "usd", "state"}
    assert rows[0]["qid"] == "Q1" and rows[0]["state"] == "done" and abs(rows[0]["usd"] - 0.09) < 1e-9
