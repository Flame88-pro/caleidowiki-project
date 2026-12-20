import io
import json
import sys
import time

import pytest

from caleidowiki.web import Runner, make_app, parse_langs, parse_ref


def test_parse_ref():
    assert parse_ref("https://it.wikipedia.org/wiki/Battaglia_di_Caporetto") == ("it:Battaglia di Caporetto", "it")
    assert parse_ref(" https://it.m.wikipedia.org/wiki/Invasione_dell%27Iraq_del_2003?x=1#Storia ") == (
        "it:Invasione dell'Iraq del 2003", "it")
    assert parse_ref("Q581730") == ("Q581730", None)
    assert parse_ref("fr:Antonio Stradivari") == ("fr:Antonio Stradivari", "fr")
    for bad in ["", "--max-usd 99", "https://example.org/wiki/X", "it:", "it:a|b", "x" * 500]:
        with pytest.raises(ValueError):
            parse_ref(bad)


def test_parse_langs():
    assert parse_langs("it, en,EN") == "it,en"
    assert parse_langs("en,de", first="fr") == "fr,en,de"
    for bad in ["it;rm", "--x", ",".join(["it"] * 0) + " ,", "a" * 30]:
        with pytest.raises(ValueError):
            parse_langs(bad)


FAKE = ("print('== CaleidoWiki on Q42: languages it,en');"
        "print('  structure          ok');"
        "print('  lead               ok  (m via openrouter: 3 calls (0 cached), 100 tokens in, 20 out, 0.0200 $ charged)');"
        "print('  body               FAILED  (m via anthropic: 1 calls (0 cached), 50 tokens in, 10 out, 0.0100 $ estimated)')")


def wait(runner, job, seconds=20):
    end = time.time() + seconds
    while time.time() < end and job.state in ("queued", "running"):
        time.sleep(0.05)
    return job.state


def call(app, method, path, body="", host="127.0.0.1:8765", origin=None):
    env = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": "", "HTTP_HOST": host,
           "CONTENT_LENGTH": str(len(body.encode())), "wsgi.input": io.BytesIO(body.encode())}
    if origin:
        env["HTTP_ORIGIN"] = origin
    out = {}
    chunks = app(env, lambda status, headers: out.update(status=status, headers=dict(headers)))
    return out["status"], out["headers"], b"".join(chunks).decode("utf-8")


def test_runner_reads_steps_and_spend(tmp_path):
    r = Runner(data=tmp_path, site=tmp_path / "site", max_usd=0.5, daily_usd=0.03,
               command=lambda job: [sys.executable, "-c", FAKE])
    job = r.submit("it:X", "it,en", "it,en")
    assert wait(r, job) == "done"
    assert job.qid == "Q42" and [s["ok"] for s in job.steps] == [True, True, False]
    assert [s["name"] for s in job.steps] == ["structure", "lead", "body"]
    assert abs(job.usd - 0.03) < 1e-9
    row = json.loads((tmp_path / "web_spend.jsonl").read_text(encoding="utf-8"))
    assert row["qid"] == "Q42" and row["usd"] == 0.03
    with pytest.raises(RuntimeError, match="daily_cap"):      # the daily cap has been reached
        r.submit("it:Y", "it,en", "it,en")


def test_runner_stop(tmp_path):
    r = Runner(data=tmp_path, site=tmp_path / "site",
               command=lambda job: [sys.executable, "-c", "import time; time.sleep(60)"])
    job = r.submit("it:X", "it,en", "it,en")
    while job.proc is None:
        time.sleep(0.05)
    assert r.stop(job.id)
    assert wait(r, job) == "stopped"
    assert not r.stop(job.id)


def test_app(tmp_path):
    site = tmp_path / "site"
    (site / "data" / "Q1").mkdir(parents=True)
    (site / "Q1.html").write_text("<p>report</p>", encoding="utf-8")
    (site / "index.json").write_text(json.dumps([{"qid": "Q1", "title": "Article <b>", "langs": 2, "contrasts": 1,
                                                  "perspectives": 0, "interventions": 3}]), encoding="utf-8")
    (tmp_path / "segreto.html").write_text("no", encoding="utf-8")
    r = Runner(data=tmp_path, site=site, command=lambda job: [sys.executable, "-c", FAKE])
    app = make_app(r)

    status, _, body = call(app, "GET", "/")
    assert status.startswith("200") and "Analyse an article" in body and "Article &lt;b&gt;" in body
    assert '<html lang="en">' in body
    assert call(app, "GET", "/Q1.html")[2] == "<p>report</p>"
    assert call(app, "GET", "/../segreto.html")[0].startswith("404")
    assert call(app, "GET", "/data/Q1/..%2f..%2fsegreto.json")[0].startswith("404")
    assert call(app, "GET", "/", host="evil.example")[0].startswith("403")

    status, headers, _ = call(app, "POST", "/run", "ref=not+an+article")
    assert status.startswith("303") and headers["Location"].endswith("msg=bad_ref") and not r.jobs
    status, headers, _ = call(app, "POST", "/run", "ref=Q1", origin="http://evil.example")
    assert headers["Location"].endswith("msg=bad_origin") and not r.jobs

    body = "ref=https%3A%2F%2Ffr.wikipedia.org%2Fwiki%2FAntonio_Stradivari&langs=it%2Cen&max_usd=9"
    status, headers, _ = call(app, "POST", "/run", body, origin="http://127.0.0.1:8765")
    assert headers["Location"].endswith("msg=queued")
    job = r.jobs[0]
    assert (job.ref, job.langs, job.history_langs, job.max_usd) == ("fr:Antonio Stradivari", "fr,it,en", "fr,en", 0.5)
    assert wait(r, job) == "done"
    snap = json.loads(call(app, "GET", "/status.json")[2])
    assert snap["jobs"][0]["qid"] == "Q42" and snap["today_usd"] == 0.03 and not snap["active"]


def test_app_italian(tmp_path):
    r = Runner(data=tmp_path, site=tmp_path / "site", command=lambda job: [sys.executable, "-c", FAKE], lang="it")
    app = make_app(r)
    status, _, body = call(app, "GET", "/")
    assert status.startswith("200") and "Analizza una voce" in body and '<html lang="it">' in body
    assert '"running": "in corso"' in body and '"lead": "incipit"' in body


def test_run_command_passes_language(tmp_path):
    from caleidowiki.web import Job, run_command
    argv = run_command(Job(1, "it:X", "it,en", "it,en", 0.5), "data", "site", None, "it")
    assert argv[-2:] == ["--lang", "it"]
