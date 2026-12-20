"""The CaleidoWiki web page: a Wikipedia link, a button, the report.

A WSGI application with no dependencies beyond the standard library. Locally
it is served by `caleidowiki serve`; on a hosting service the same `make_app`
can sit behind any WSGI server.

Each analysis is a separate process running `caleidowiki run`: one at a time,
with a spending cap per run and one per day, and it can be stopped. The page
never receives free text to display: the article reference is validated and
passed to the process as an argument, never to a shell.

The interface language is the one the server was started with (`Runner.lang`);
the reports produced by the runs use the same language.
"""

from __future__ import annotations

import json
import mimetypes
import os
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from urllib.parse import parse_qs, unquote

from .i18n import norm, t, table
from .report import e, index_page

DEFAULT_LANGS = "it,en,fr,de,es,ru,nl,pl,ja"
MAX_BODY = 4096

_URL = re.compile(r"https?://([a-z][a-z-]{1,11})(?:\.m)?\.wikipedia\.org/wiki/([^?#\s]+)(?:[?#]\S*)?", re.I)
_PREFIXED = re.compile(r"([a-z][a-z-]{1,11}):(\S.*)")
_LANG = re.compile(r"[a-z][a-z-]{1,11}")
# Lines printed by `caleidowiki run` (see cli.cmd_run).
_STEP = re.compile(r"^  (\S.*?)\s+(ok|FAILED)\b(.*)$")
_COST = re.compile(r"([\d.]+) \$ (?:charged|estimated)")   # charged (OpenRouter) or estimated from prices (Anthropic)
_QID = re.compile(r"^== CaleidoWiki on (Q\d+)")

# Flash messages: the code travels in the redirect (?msg=...), the text comes from i18n.
MESSAGES = ("queued", "bad_ref", "bad_langs", "daily_cap", "queue_full", "stopped", "bad_origin")

# Job states, as exposed in status.json; displayed through i18n ("state.<value>").
QUEUED, RUNNING, DONE, FAILED, STOPPED = "queued", "running", "done", "failed", "stopped"
ACTIVE = (QUEUED, RUNNING)


def parse_ref(text: str) -> tuple[str, str | None]:
    """From what the user pastes to (reference for `run`, language of the article).
    Accepts a Wikipedia address (mobile too), `it:Title` or a Wikidata id."""
    text = (text or "").strip()
    if not text or len(text) > 400:
        raise ValueError("empty or too long reference")
    if re.fullmatch(r"Q\d{1,12}", text):
        return text, None
    m = _URL.fullmatch(text)
    if m:
        lang, title = m.group(1).lower(), unquote(m.group(2))
    else:
        m = _PREFIXED.fullmatch(text)
        if not m:
            raise ValueError("unrecognised reference")
        lang, title = m.group(1), m.group(2)
    title = title.replace("_", " ").strip()
    if not title or title.startswith("//") or any(c in title for c in "\r\n\t<>[]{}|"):   # "//": an address outside Wikipedia
        raise ValueError("invalid title")
    return f"{lang}:{title}", lang


def parse_langs(text: str, first: str | None = None) -> str:
    langs = [x.strip().lower() for x in (text or DEFAULT_LANGS).split(",") if x.strip()]
    if first and first not in langs:
        langs.insert(0, first)
    if not langs or len(langs) > 12 or not all(_LANG.fullmatch(x) for x in langs):
        raise ValueError("invalid languages")
    return ",".join(dict.fromkeys(langs))


@dataclass
class Job:
    id: int
    ref: str
    langs: str
    history_langs: str
    max_usd: float
    state: str = QUEUED             # queued, running, done, failed, stopped
    qid: str | None = None
    steps: list = field(default_factory=list)
    usd: float = 0.0
    started: float | None = None
    ended: float | None = None
    proc: subprocess.Popen | None = None

    def public(self) -> dict:
        end = self.ended or time.time()
        return {"id": self.id, "ref": self.ref, "langs": self.langs, "max_usd": self.max_usd, "state": self.state,
                "qid": self.qid, "steps": self.steps, "usd": round(self.usd, 4),
                "seconds": int(end - self.started) if self.started else 0}


def run_command(job: Job, data: str, site: str, cache: str | None, lang: str = "en") -> list[str]:
    """The process that runs the analysis. The arguments are a list: no shell."""
    code = "import sys; from caleidowiki.cli import main; sys.exit(main(sys.argv[1:]))"
    argv = [sys.executable, "-X", "utf8", "-u", "-c", code]
    if cache:
        argv += ["--cache", cache]
    return argv + ["run", job.ref, "--langs", job.langs, "--history-langs", job.history_langs,
                   "--max-usd", f"{job.max_usd:.2f}", "--out", data, "--site", site, "--lang", norm(lang)]


class Runner:
    """Queue of analyses: one at a time, in a child process."""

    def __init__(self, data="data", site="site", cache=None, max_usd=0.5, daily_usd=3.0, ledger=None,
                 command=None, max_queue=5, lang="en"):
        self.data, self.site, self.cache, self.lang = str(data), str(site), cache, norm(lang)
        self.max_usd, self.daily_usd, self.max_queue = max_usd, daily_usd, max_queue
        self.ledger = Path(ledger) if ledger else Path(self.data) / "web_spend.jsonl"
        # ledger written by earlier versions: still counted, never written
        self.legacy_ledger = None if ledger else Path(self.data) / "web_spese.jsonl"
        self.command = command or (lambda job: run_command(job, self.data, self.site, self.cache, self.lang))
        self.jobs: list[Job] = []
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self._next = 1
        threading.Thread(target=self._loop, daemon=True).start()

    # -- spending --------------------------------------------------------
    def _ledger_rows(self) -> list[dict]:
        rows = []
        for path in (self.legacy_ledger, self.ledger):
            if not path or not path.exists():
                continue
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
        return rows

    def spent(self, prefix: str) -> float:
        """Spending recorded on the days starting with `prefix` (YYYY-MM-DD or YYYY-MM), plus the runs in progress."""
        done = sum(float(r.get("usd", 0)) for r in self._ledger_rows() if str(r.get("date", "")).startswith(prefix))
        return done + sum(j.usd for j in self.jobs if j.state == RUNNING)

    def _record(self, job: Job) -> None:
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        row = {"date": date.today().isoformat(), "time": datetime.now().strftime("%H:%M"), "qid": job.qid,
               "ref": job.ref, "usd": round(job.usd, 4), "state": job.state}
        with self.ledger.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    # -- queue -----------------------------------------------------------
    def submit(self, ref: str, langs: str, history_langs: str, max_usd: float | None = None) -> Job:
        with self.lock:
            left = self.daily_usd - self.spent(date.today().isoformat())
            if left <= 0.005:
                raise RuntimeError("daily_cap")
            if sum(j.state in ACTIVE for j in self.jobs) >= self.max_queue:
                raise RuntimeError("queue_full")
            cap = max(0.01, min(max_usd or self.max_usd, self.max_usd, left))
            job = Job(self._next, ref, langs, history_langs, cap)
            self._next += 1
            self.jobs.append(job)
        self.wake.set()
        return job

    def stop(self, job_id: int) -> bool:
        with self.lock:
            job = next((j for j in self.jobs if j.id == job_id), None)
            if not job or job.state not in ACTIVE:
                return False
            was_running = job.state == RUNNING
            job.state = STOPPED
            if was_running and job.proc and job.proc.poll() is None:   # only the process we started
                job.proc.terminate()
            elif not was_running:
                job.ended = time.time()
        return True

    def snapshot(self) -> dict:
        with self.lock:
            today = date.today().isoformat()
            return {"jobs": [j.public() for j in self.jobs[-8:]][::-1],
                    "today_usd": round(self.spent(today), 4), "month_usd": round(self.spent(today[:7]), 4),
                    "daily_usd": self.daily_usd, "max_usd": self.max_usd,
                    "active": any(j.state in ACTIVE for j in self.jobs)}

    def _loop(self) -> None:
        while True:
            self.wake.wait(1.0)
            self.wake.clear()
            with self.lock:
                job = next((j for j in self.jobs if j.state == QUEUED), None)
                if job:
                    job.state, job.started = RUNNING, time.time()
            if job:
                self._run(job)

    def _run(self, job: Job) -> None:
        failed = False
        try:
            env = dict(os.environ, PYTHONIOENCODING="utf-8")
            job.proc = subprocess.Popen(self.command(job), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        text=True, encoding="utf-8", errors="replace", env=env)
            if job.state == STOPPED:          # stopped between the launch and the registration of the process
                job.proc.terminate()
            for line in job.proc.stdout:
                self._read_line(job, line.rstrip("\n"))
            failed = job.proc.wait() != 0
        except OSError as ex:
            failed = True
            job.steps.append({"name": f"launch failed ({type(ex).__name__})", "ok": False, "usd": 0.0})
        with self.lock:
            job.ended = time.time()
            if job.state != STOPPED:
                job.state = FAILED if failed else DONE
            self._record(job)

    @staticmethod
    def _read_line(job: Job, line: str) -> None:
        m = _QID.match(line)
        if m:
            job.qid = m.group(1)
            return
        m = _STEP.match(line)
        if m:
            usd = sum(float(x) for x in _COST.findall(m.group(3)))
            job.usd += usd
            job.steps.append({"name": m.group(1), "ok": m.group(2) == "ok", "usd": round(usd, 4)})


# -- pages ----------------------------------------------------------------

FORM_CSS = """
form.run{border:1px solid #d9d4c7;border-radius:8px;padding:16px 18px;margin:18px 0;background:#fffdf7}
form.run label{display:block;font-weight:600;margin:10px 0 4px}
form.run input[type=text],form.run input[type=url],form.run input[type=number]{width:100%;box-sizing:border-box;padding:8px 10px;
 font:inherit;border:1px solid #b9b2a0;border-radius:6px;background:#fff}
form.run .row{display:flex;gap:16px;flex-wrap:wrap}form.run .row>div{flex:1;min-width:180px}
button{font:inherit;font-weight:600;padding:8px 18px;border-radius:6px;border:1px solid #1f3a5f;background:#1f3a5f;color:#fff;cursor:pointer}
button.quiet{background:#fff;color:#1f3a5f;padding:3px 10px;font-weight:400}
.flash{border-left:4px solid #1f3a5f;background:#eef3f9;padding:8px 12px;margin:12px 0}
.job{border:1px solid #d9d4c7;border-radius:8px;padding:10px 14px;margin:10px 0}
.job h3{margin:0 0 4px;font-size:1em}.job ul{margin:6px 0 0;padding-left:20px}.bad{color:#9b1c1c}
"""

# The page script receives its strings as a JSON object (__T__): state names,
# step names and the short labels, all in the interface language.
SCRIPT = """
(function(){
  var box=document.getElementById('jobs'), spend=document.getElementById('spend'), wasActive=__ACTIVE__, T=__T__;
  function el(t,txt,cls){var x=document.createElement(t);if(txt!==undefined)x.textContent=txt;if(cls)x.className=cls;return x;}
  function fill(s,o){return s.replace(/\\{(\\w+)\\}/g,function(m,k){return k in o?o[k]:m;});}
  function usd(v){var s=v.toFixed(2);return T.comma?s.replace('.',',')+' $':'$'+s;}
  function state(v){return T.state[v]||v;}
  function step(n){var m=/^(.*?)( \\S+| \\(.*\\))?$/.exec(n);
    if(T.step[n])return T.step[n]; if(m&&T.step[m[1]])return T.step[m[1]]+(m[2]||''); return n;}
  function draw(s){
    spend.textContent=fill(T.js.spend,{today:usd(s.today_usd),daily:usd(s.daily_usd),month:usd(s.month_usd)});
    box.textContent='';
    s.jobs.forEach(function(j){
      var d=el('div',undefined,'job');
      d.appendChild(el('h3',j.ref+' — '+state(j.state)+(j.state==='running'?fill(T.js['for'],{s:j.seconds}):'')));
      d.appendChild(el('div',fill(T.js.job,{langs:j.langs,cap:usd(j.max_usd),usd:usd(j.usd)}),'small'));
      if(j.steps.length){var u=el('ul');j.steps.forEach(function(st){
        u.appendChild(el('li',step(st.name)+': '+(st.ok?T.js.step_ok:T.js.step_failed)+(st.usd?' ('+usd(st.usd)+')':''),st.ok?'':'bad'));});d.appendChild(u);}
      if(j.qid&&(j.state==='done'||j.state==='failed')){var p=el('p');var a=el('a',T.js.open);a.href=j.qid+'.html';p.appendChild(a);d.appendChild(p);}
      if(j.state==='queued'||j.state==='running'){var f=el('form');f.method='post';f.action='stop';
        var h=el('input');h.type='hidden';h.name='id';h.value=j.id;f.appendChild(h);f.appendChild(el('button',T.js.stop,'quiet'));d.appendChild(f);}
      box.appendChild(d);});
  }
  function tick(){fetch('status.json',{cache:'no-store'}).then(function(r){return r.json();}).then(function(s){
    draw(s); if(wasActive&&!s.active){location.replace(location.pathname);return;} wasActive=s.active; setTimeout(tick,s.active?3000:15000);
  }).catch(function(){setTimeout(tick,8000);});}
  tick();
})();
"""


def script_strings(lang: str) -> str:
    """The strings of the page script, as JSON safe to embed in a <script> element."""
    ui = norm(lang)
    strings = {"js": table("js.", ui), "state": table("state.", ui), "step": table("step.", ui), "comma": ui == "it"}
    return json.dumps(strings, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def home(runner: Runner, msg: str = "") -> str:
    ui = runner.lang
    snap = runner.snapshot()
    stats = []
    idx = Path(runner.site) / "index.json"
    if idx.exists():
        try:
            stats = json.loads(idx.read_text(encoding="utf-8"))
        except ValueError:
            stats = []
    has_key = bool(os.environ.get("OPENROUTER_API_KEY") or os.environ.get("ANTHROPIC_API_KEY"))
    top = [f"<style>{FORM_CSS}</style>"]
    if msg in MESSAGES:
        top.append(f"<div class=\"flash\">{e(t('web.msg.' + msg, ui))}</div>")
    top.append(
        f"<h2>{e(t('web.form.title', ui))}</h2><form class=\"run\" method=\"post\" action=\"run\">"
        f"<label for=\"ref\">{e(t('web.form.ref', ui))}</label>"
        "<input type=\"text\" id=\"ref\" name=\"ref\" required maxlength=\"400\" "
        f"placeholder=\"{e(t('web.form.placeholder', ui))}\">"
        f"<div class=\"row\"><div><label for=\"langs\">{e(t('web.form.langs', ui))}</label>"
        f"<input type=\"text\" id=\"langs\" name=\"langs\" value=\"{e(DEFAULT_LANGS)}\" maxlength=\"120\"></div>"
        f"<div><label for=\"max_usd\">{e(t('web.form.max_usd', ui))}</label>"
        f"<input type=\"number\" id=\"max_usd\" name=\"max_usd\" min=\"0.05\" max=\"{snap['max_usd']:.2f}\" step=\"0.05\" "
        f"value=\"{snap['max_usd']:.2f}\"></div></div>"
        f"<p class=\"small\">{e(t('web.form.help', ui))}</p>"
        f"<button type=\"submit\">{e(t('web.form.submit', ui))}</button></form>")
    if not has_key:
        top.append(f"<div class=\"note\">{e(t('web.no_key', ui))}</div>")
    top.append("<p class=\"small\" id=\"spend\"></p><div id=\"jobs\"></div>")
    script = SCRIPT.replace("__ACTIVE__", "true" if snap["active"] else "false").replace("__T__", script_strings(ui))
    return index_page(stats, "".join(top), ui).replace("</main></body></html>", f"</main><script>{script}</script></body></html>")


def make_app(runner: Runner, allowed_hosts: tuple[str, ...] = ("localhost", "127.0.0.1", "[::1]")):
    site = Path(runner.site).resolve()

    def respond(start, status, body, ctype="text/html; charset=utf-8", extra=()):
        if isinstance(body, str):
            body = body.encode("utf-8")
        start(status, [("Content-Type", ctype), ("Content-Length", str(len(body))), ("X-Content-Type-Options", "nosniff"),
                       ("Referrer-Policy", "same-origin"), ("Cache-Control", "no-store"), *extra])
        return [body]

    def redirect(start, msg=""):
        return respond(start, "303 See Other", "", extra=[("Location", "./" + (f"?msg={msg}" if msg else ""))])

    def host_of(value: str) -> str:
        value = value.split("://", 1)[-1]
        return value.rsplit(":", 1)[0] if not value.endswith("]") else value

    def app(environ, start):
        method, path = environ.get("REQUEST_METHOD", "GET"), environ.get("PATH_INFO", "/")
        host = environ.get("HTTP_HOST", "")
        if allowed_hosts and host_of(host).lower() not in allowed_hosts:
            return respond(start, "403 Forbidden", t("web.host_refused", runner.lang), "text/plain; charset=utf-8")
        if method == "POST":
            origin = environ.get("HTTP_ORIGIN")
            if origin and origin.split("://", 1)[-1].lower() != host.lower():   # another page cannot start analyses
                return redirect(start, "bad_origin")
            try:
                size = min(int(environ.get("CONTENT_LENGTH") or 0), MAX_BODY)
            except ValueError:
                size = 0
            form = {k: v[0] for k, v in parse_qs(environ["wsgi.input"].read(size).decode("utf-8", "replace")).items()}
            if path == "/run":
                try:
                    ref, lang = parse_ref(form.get("ref", ""))
                except ValueError:
                    return redirect(start, "bad_ref")
                try:
                    langs = parse_langs(form.get("langs", ""), lang)
                except ValueError:
                    return redirect(start, "bad_langs")
                try:
                    cap = float(form.get("max_usd") or 0) or None
                except ValueError:
                    cap = None
                history = ",".join(dict.fromkeys([lang or "it", "en"]))
                try:
                    runner.submit(ref, langs, history, cap)
                except RuntimeError as ex:
                    return redirect(start, str(ex))
                return redirect(start, "queued")
            if path == "/stop":
                ok = form.get("id", "").isdigit() and runner.stop(int(form["id"]))
                return redirect(start, "stopped" if ok else "")
            return respond(start, "404 Not Found", t("web.not_found", runner.lang), "text/plain; charset=utf-8")
        if method not in ("GET", "HEAD"):
            return respond(start, "405 Method Not Allowed", "", "text/plain; charset=utf-8")
        if path in ("/", "/index.html"):
            msg = parse_qs(environ.get("QUERY_STRING", "")).get("msg", [""])[0]
            return respond(start, "200 OK", home(runner, msg))
        if path == "/status.json":
            return respond(start, "200 OK", json.dumps(runner.snapshot(), ensure_ascii=False), "application/json; charset=utf-8")
        # everything else is a file of the static site: simple names only, inside the site folder
        if re.fullmatch(r"/(?:[A-Za-z0-9_-]+\.html|data/Q\d+/[A-Za-z0-9_.-]+\.json)", path):
            target = (site / path.lstrip("/")).resolve()
            if site in target.parents and target.is_file():
                ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
                if ctype.startswith("text/") or ctype == "application/json":
                    ctype += "; charset=utf-8"
                return respond(start, "200 OK", target.read_bytes(), ctype)
        return respond(start, "404 Not Found", t("web.not_found", runner.lang), "text/plain; charset=utf-8")

    return app


def serve(runner: Runner, host: str = "127.0.0.1", port: int = 8765) -> None:
    from socketserver import ThreadingMixIn
    from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

    class Server(ThreadingMixIn, WSGIServer):
        daemon_threads = True

    class Quiet(WSGIRequestHandler):
        def log_message(self, *args):   # no log line for every request
            pass

    with make_server(host, port, make_app(runner), server_class=Server, handler_class=Quiet) as httpd:
        httpd.serve_forever()
