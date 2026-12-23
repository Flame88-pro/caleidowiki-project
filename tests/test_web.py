import io
import json
import sys
import time

import pytest

from caleidowiki.web import Job, Runner, home, make_app, parse_langs, parse_ref, run_command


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
    with runner.lock:        # the ledger is written under this lock
        return job.state


def call(app, method, path, body="", host="127.0.0.1:8765", origin=None, referer=None):
    env = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": "", "HTTP_HOST": host,
           "CONTENT_LENGTH": str(len(body.encode())), "wsgi.input": io.BytesIO(body.encode())}
    if origin:
        env["HTTP_ORIGIN"] = origin
    if referer:
        env["HTTP_REFERER"] = referer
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


# -- budget, queue and hosting ----------------------------------------------

SLOW = [sys.executable, "-c", "import time; time.sleep(60)"]
ORIGIN = "http://127.0.0.1:8765"


def utc_today():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).date()


def ledger(path, *rows):
    path.mkdir(parents=True, exist_ok=True)
    with (path / "web_spend.jsonl").open("a", encoding="utf-8") as f:
        for day, usd in rows:
            f.write(json.dumps({"date": day, "time": "10:00", "qid": "Q1", "ref": "it:X", "usd": usd, "state": "done"}) + "\n")


def stop_all(r):
    for j in list(r.jobs):
        r.stop(j.id)
    for j in list(r.jobs):
        wait(r, j)


def test_monthly_cap_exhausted(tmp_path):
    ledger(tmp_path, (utc_today().isoformat(), 2.0), (utc_today().replace(day=1).isoformat(), 3.0))
    r = Runner(data=tmp_path, site=tmp_path / "site", daily_usd=100, monthly_usd=5.0, command=lambda job: SLOW)
    with pytest.raises(RuntimeError, match="monthly_cap"):
        r.submit("it:Y", "it,en", "it,en")
    snap = r.snapshot()
    assert snap["monthly_usd"] == 5.0 and snap["month_usd"] == 5.0
    assert snap["accepting"] is False and snap["refused"] == "monthly_cap"

    app = make_app(r)
    status, _, body = call(app, "GET", "/")
    assert status.startswith("200")
    assert 'class="run"' not in body and 'id="closed"' in body
    assert "month&#x27;s budget for new analyses is used up" in body and "remain readable" in body
    assert "spend_month" in body                     # the spending line shows month spent / monthly cap
    status, headers, _ = call(app, "POST", "/run", "ref=it%3AZ", origin=ORIGIN)
    assert headers["Location"].endswith("msg=monthly_cap") and not r.jobs

    it = make_app(Runner(data=tmp_path, site=tmp_path / "site", daily_usd=100, monthly_usd=5.0, lang="it"))
    assert "Il budget di questo mese per nuove analisi è esaurito" in call(it, "GET", "/")[2]


def test_daily_cap_closes_the_form(tmp_path):
    ledger(tmp_path, (utc_today().isoformat(), 3.0))
    r = Runner(data=tmp_path, site=tmp_path / "site", daily_usd=3.0)
    body = call(make_app(r), "GET", "/")[2]
    assert 'class="run"' not in body and "Today&#x27;s budget for new analyses is used up" in body


def test_previous_month_does_not_count(tmp_path):
    ledger(tmp_path, ("2000-01-15", 50.0))
    r = Runner(data=tmp_path, site=tmp_path / "site", monthly_usd=5.0, command=lambda job: [sys.executable, "-c", FAKE])
    assert r.snapshot()["accepting"]
    assert wait(r, r.submit("it:X", "it,en", "it,en")) == "done"


def test_cap_clamped_to_day_and_month(tmp_path):
    today = utc_today().isoformat()
    ledger(tmp_path, (today, 0.2))
    r = Runner(data=tmp_path, site=tmp_path / "site", max_usd=0.5, daily_usd=10, monthly_usd=0.33, command=lambda job: SLOW)
    try:
        assert r.submit("it:A", "it,en", "it,en").max_usd == 0.13              # month: 0.33 - 0.20
    finally:
        stop_all(r)
    r = Runner(data=tmp_path / "b", site=tmp_path / "site", max_usd=0.5, daily_usd=0.3, monthly_usd=None,
               command=lambda job: SLOW)
    ledger(tmp_path / "b", (today, 0.1))
    try:
        assert r.submit("it:A", "it,en", "it,en", max_usd=9).max_usd == 0.2    # day: 0.30 - 0.10
        assert r.submit("it:B", "it,en", "it,en", max_usd=0.05).max_usd == 0.05
        assert r.submit("it:C", "it,en", "it,en", max_usd=float("nan")).max_usd == 0.2
    finally:
        stop_all(r)


def test_queued_job_not_started_when_budget_is_gone(tmp_path):
    r = Runner(data=tmp_path, site=tmp_path / "site", monthly_usd=1.0, command=lambda job: SLOW)
    first = r.submit("it:A", "it,en", "it,en")
    second = r.submit("it:B", "it,en", "it,en")
    while first.proc is None:
        time.sleep(0.05)
    ledger(tmp_path, (utc_today().isoformat(), 1.0))     # spending recorded meanwhile
    r.stop(first.id)
    assert wait(r, second) == "failed" and second.steps[0]["name"] == "budget used up" and second.proc is None


def test_duplicate_and_rate_limit(tmp_path):
    r = Runner(data=tmp_path, site=tmp_path / "site", command=lambda job: SLOW)
    try:
        r.submit("it:battaglia  di Caporetto", "it,en", "it,en")
        with pytest.raises(RuntimeError, match="duplicate"):
            r.submit("it:Battaglia di Caporetto", "en,it", "it,en")
        r.submit("it:Battaglia di Caporetto", "it,en,fr", "it,en")             # other languages: a different analysis
        app = make_app(r)
        status, headers, _ = call(app, "POST", "/run", "ref=it%3ABattaglia_di_Caporetto&langs=it,en", origin=ORIGIN)
        assert headers["Location"].endswith("msg=duplicate") and len(r.jobs) == 2
        assert "already queued or being analysed" in home(r, "duplicate")
    finally:
        stop_all(r)

    r = Runner(data=tmp_path, site=tmp_path / "site", min_interval=60, command=lambda job: SLOW)
    try:
        r.submit("it:A", "it,en", "it,en")
        with pytest.raises(RuntimeError, match="rate_limited"):
            r.submit("it:B", "it,en", "it,en")
    finally:
        stop_all(r)


def test_stop_disabled(tmp_path):
    r = Runner(data=tmp_path, site=tmp_path / "site", allow_stop=False, command=lambda job: SLOW)
    app = make_app(r)
    job = r.submit("it:A", "it,en", "it,en")
    try:
        status, headers, _ = call(app, "POST", "/stop", f"id={job.id}", origin=ORIGIN)
        assert headers["Location"].endswith("msg=stop_disabled") and job.state in ("queued", "running")
        snap = json.loads(call(app, "GET", "/status.json")[2])
        assert snap["allow_stop"] is False
    finally:
        stop_all(r)


def test_robots_healthz_and_headers(tmp_path):
    r = Runner(data=tmp_path, site=tmp_path / "site")
    app = make_app(r)
    status, headers, body = call(app, "GET", "/robots.txt")
    assert status.startswith("200") and "Disallow: /run" in body and "Disallow: /status.json" in body
    assert "Disallow: /stop" in body
    assert call(app, "GET", "/healthz", host="10.0.0.5:8000")[2] == "ok"      # probes use internal host names
    status, headers, body = call(app, "GET", "/")
    assert headers["X-Frame-Options"] == "DENY"
    csp = headers["Content-Security-Policy"]
    nonce = csp.split("'nonce-", 1)[1].split("'", 1)[0]
    assert f'<script nonce="{nonce}">' in body and "default-src 'none'" in csp and "frame-ancestors 'none'" in csp
    assert "unsafe-inline" not in csp.split("script-src", 1)[1].split(";", 1)[0]
    assert call(app, "GET", "/")[1]["Content-Security-Policy"] != csp           # a new nonce for every page
    assert 'href="https://github.com/Flame88-pro/caleidowiki-project">Source code</a></footer>' in body
    assert "stores nothing about visitors" in body
    assert "script-src 'none'" in call(app, "GET", "/robots.txt")[1]["Content-Security-Policy"]
    status, headers, body = call(app, "HEAD", "/")
    assert status.startswith("200") and body == "" and int(headers["Content-Length"]) > 0


def test_post_origin_policy(tmp_path):
    r = Runner(data=tmp_path, site=tmp_path / "site", command=lambda job: SLOW)
    strict = make_app(r, ("caleidowiki.example.org",), require_origin=True)
    host, site = "caleidowiki.example.org", "https://caleidowiki.example.org"

    def loc(**kw):
        return call(strict, "POST", "/run", "ref=nonsense", host=host, **kw)[1]["Location"]

    assert loc().endswith("msg=bad_origin")                                    # neither Origin nor Referer
    assert loc(origin="null").endswith("msg=bad_origin")
    assert loc(origin="https://evil.example").endswith("msg=bad_origin")
    assert loc(referer="https://evil.example/caleidowiki.example.org").endswith("msg=bad_origin")
    assert loc(origin=site).endswith("msg=bad_ref")                           # past the origin check
    assert loc(referer=site + "/?msg=queued").endswith("msg=bad_ref")
    lax = make_app(r)                                                          # local default: header-less POSTs pass
    assert call(lax, "POST", "/run", "ref=nonsense")[1]["Location"].endswith("msg=bad_ref")
    assert not r.jobs


def test_post_body_length_is_bounded(tmp_path):
    r = Runner(data=tmp_path, site=tmp_path / "site")
    env = {"REQUEST_METHOD": "POST", "PATH_INFO": "/run", "QUERY_STRING": "", "HTTP_HOST": "localhost",
           "CONTENT_LENGTH": "-1", "wsgi.input": io.BytesIO(b"ref=Q1")}
    out = {}
    make_app(r)(env, lambda status, headers: out.update(headers=dict(headers)))
    assert out["headers"]["Location"].endswith("msg=bad_ref") and not r.jobs


def test_ledger_holds_no_visitor_data(tmp_path):
    r = Runner(data=tmp_path, site=tmp_path / "site", command=lambda job: [sys.executable, "-c", FAKE])
    app = make_app(r)
    call(app, "POST", "/run", "ref=it%3AX", origin=ORIGIN)
    assert wait(r, r.jobs[0]) == "done"
    row = json.loads((tmp_path / "web_spend.jsonl").read_text(encoding="utf-8"))
    assert set(row) == {"date", "time", "qid", "ref", "usd", "state"} and row["date"] == utc_today().isoformat()


def test_wsgi_app_from_environment(tmp_path, monkeypatch):
    import importlib

    data, site = tmp_path / "data", tmp_path / "site"
    for k in ("CALEIDOWIKI_ALLOW_STOP", "CALEIDOWIKI_REQUIRE_ORIGIN", "CALEIDOWIKI_MIN_INTERVAL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CALEIDOWIKI_DATA", str(data))
    monkeypatch.setenv("CALEIDOWIKI_SITE", str(site))
    monkeypatch.setenv("CALEIDOWIKI_CACHE", str(tmp_path / "cache.sqlite"))
    monkeypatch.setenv("CALEIDOWIKI_MAX_USD", "0.4")
    monkeypatch.setenv("CALEIDOWIKI_DAILY_USD", "2")
    monkeypatch.setenv("CALEIDOWIKI_MONTHLY_USD", "20")
    monkeypatch.setenv("CALEIDOWIKI_ALLOWED_HOSTS", "caleidowiki.example.org, localhost")
    monkeypatch.setenv("CALEIDOWIKI_LANG", "it")
    monkeypatch.setenv("CALEIDOWIKI_MAX_QUEUE", "2")
    sys.modules.pop("caleidowiki.wsgi", None)
    wsgi = importlib.import_module("caleidowiki.wsgi")
    try:
        app, r = wsgi.app, wsgi.app.runner
        assert (site / "index.html").exists() and data.is_dir()
        assert (r.max_usd, r.daily_usd, r.monthly_usd, r.max_queue, r.lang) == (0.4, 2.0, 20.0, 2, "it")
        assert r.cache == str(tmp_path / "cache.sqlite")
        assert "--cache" in run_command(Job(1, "it:X", "it,en", "it,en", 0.4), r.data, r.site, r.cache)
        assert (r.allow_stop, r.min_interval) == (False, 30.0)
        host = "caleidowiki.example.org"
        assert call(app, "GET", "/", host="127.0.0.1")[0].startswith("403")
        status, _, body = call(app, "GET", "/", host=host)
        assert status.startswith("200") and "Analizza una voce" in body and "Codice sorgente" in body
        assert call(app, "POST", "/run", "ref=it%3AX", host=host)[1]["Location"].endswith("msg=bad_origin")

        r.command = lambda job: [sys.executable, "-c", FAKE]
        loc = call(app, "POST", "/run", "ref=it%3AX", host=host, origin="https://" + host)[1]["Location"]
        assert loc.endswith("msg=queued") and wait(r, r.jobs[0]) == "done"
        loc = call(app, "POST", "/run", "ref=it%3AY", host=host, origin="https://" + host)[1]["Location"]
        assert loc.endswith("msg=rate_limited")                                 # 30 s between submissions
        loc = call(app, "POST", "/stop", "id=1", host=host, origin="https://" + host)[1]["Location"]
        assert loc.endswith("msg=stop_disabled")
    finally:
        sys.modules.pop("caleidowiki.wsgi", None)

    other = wsgi.create_app({"CALEIDOWIKI_DATA": str(data), "CALEIDOWIKI_SITE": str(site),
                             "CALEIDOWIKI_ALLOW_STOP": "1", "CALEIDOWIKI_MIN_INTERVAL": "0"})
    assert other.runner.allow_stop and other.runner.min_interval == 0 and other.runner.monthly_usd is None
    with pytest.raises(ValueError):
        wsgi.create_app({"CALEIDOWIKI_DATA": str(data), "CALEIDOWIKI_SITE": str(site), "CALEIDOWIKI_MONTHLY_USD": "lots"})


def test_terms_link_only_when_configured(tmp_path, monkeypatch):
    from caleidowiki.web import Runner, home
    r = Runner(data=tmp_path / "d", site=tmp_path / "s", command=lambda *a, **k: ["x"])
    monkeypatch.delenv("CALEIDOWIKI_TERMS_URL", raising=False)
    assert "Terms of use" not in home(r)
    monkeypatch.setenv("CALEIDOWIKI_TERMS_URL", "https://example.org/terms")
    assert '<a href="https://example.org/terms">Terms of use of the hosting service</a>' in home(r)
    monkeypatch.setenv("CALEIDOWIKI_TERMS_URL", "javascript:alert(1)")
    assert "javascript:" not in home(r)
