"""The CaleidoWiki web page: a Wikipedia link, a button, the report.

A WSGI application with no dependencies beyond the standard library. Locally
it is served by `caleidowiki serve`; on a hosting service the module
`caleidowiki.wsgi` builds the same application from environment variables
(see `env_settings`) for any WSGI server.

Each analysis is a separate process running `caleidowiki run`: one at a time,
with a spending cap per run, per day and (optionally) per month, and it can be
stopped where stopping is allowed. When the daily or monthly budget is used up
the page becomes read-only: the reports stay available, the form is replaced by
a notice and new submissions are refused.

The page never receives free text to display: the article reference is
validated by `parse_ref` and passed to the process as one element of the
argument list, never to a shell. Nothing about visitors is stored, in memory or
on disk: no cookies, no IP addresses, no user agents. The spending ledger holds
only date, time, article, amount and final state of each analysis.

The interface language is the one the server was started with (`Runner.lang`);
the reports produced by the runs use the same language.
"""

from __future__ import annotations

import json
import math
import mimetypes
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from .i18n import default_lang, norm, t, table
from .report import e, index_page

DEFAULT_LANGS = "it,en,fr,de,es,ru,nl,pl,ja"
MAX_BODY = 4096
LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]")
KEEP_FINISHED = 20          # finished jobs kept in memory for the status list

_URL = re.compile(r"https?://([a-z][a-z-]{1,11})(?:\.m)?\.wikipedia\.org/wiki/([^?#\s]+)(?:[?#]\S*)?", re.I)
_PREFIXED = re.compile(r"([a-z][a-z-]{1,11}):(\S.*)")
_LANG = re.compile(r"[a-z][a-z-]{1,11}")
# Lines printed by `caleidowiki run` (see cli.cmd_run).
_STEP = re.compile(r"^  (\S.*?)\s+(ok|FAILED)\b(.*)$")
_COST = re.compile(r"([\d.]+) \$ (?:charged|estimated)")   # charged (OpenRouter) or estimated from prices (Anthropic)
_QID = re.compile(r"^== CaleidoWiki on (Q\d+)")

# Flash messages: the code travels in the redirect (?msg=...), the text comes from i18n.
MESSAGES = ("queued", "bad_ref", "bad_langs", "daily_cap", "monthly_cap", "queue_full", "duplicate",
            "rate_limited", "stopped", "stop_disabled", "bad_origin")

# Job states, as exposed in status.json; displayed through i18n ("state.<value>").
QUEUED, RUNNING, DONE, FAILED, STOPPED = "queued", "running", "done", "failed", "stopped"
ACTIVE = (QUEUED, RUNNING)

ROBOTS = "User-agent: *\nDisallow: /run\nDisallow: /stop\nDisallow: /status.json\n"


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
    if (not title or title.startswith("//") or any(c in title for c in "\r\n\t<>[]{}|")   # "//": an address outside Wikipedia
            or any(ord(c) < 32 or ord(c) == 127 for c in title)):
        raise ValueError("invalid title")
    return f"{lang}:{title}", lang


def parse_langs(text: str, first: str | None = None) -> str:
    langs = [x.strip().lower() for x in (text or DEFAULT_LANGS).split(",") if x.strip()]
    if first and first not in langs:
        langs.insert(0, first)
    if not langs or len(langs) > 12 or not all(_LANG.fullmatch(x) for x in langs):
        raise ValueError("invalid languages")
    return ",".join(dict.fromkeys(langs))


def ref_key(ref: str, langs: str) -> tuple[str, str]:
    """Identity of a submission, to refuse duplicates: Wikipedia ignores the case of
    the first letter of a title and treats runs of spaces as one."""
    if ":" in ref:
        lang, title = ref.split(":", 1)
        title = " ".join(title.split())
        ref = f"{lang.lower()}:{title[:1].upper()}{title[1:]}"
    return ref, ",".join(sorted(langs.split(",")))


# -- configuration from the environment ----------------------------------------

def _env_float(env, name: str, default: float | None) -> float | None:
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    value = float(raw)
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} must be a non-negative number")
    return value


def _env_bool(env, name: str, default: bool) -> bool:
    raw = (env.get(name) or "").strip().lower()
    if not raw:
        return default
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    raise ValueError(f"{name} must be true or false")


def env_settings(env=None, hosted: bool = True) -> dict:
    """Settings of the web application from environment variables.

    `hosted` selects the defaults of a public instance (stop button off, POSTs
    without Origin/Referer refused, 30 s between accepted submissions) rather
    than those of `caleidowiki serve` on this computer."""
    env = os.environ if env is None else env
    hosts = env.get("CALEIDOWIKI_ALLOWED_HOSTS")
    allowed = tuple(h.strip().lower() for h in hosts.split(",") if h.strip()) if hosts else LOCAL_HOSTS
    max_queue = int(env.get("CALEIDOWIKI_MAX_QUEUE") or 5)
    if max_queue < 1:
        raise ValueError("CALEIDOWIKI_MAX_QUEUE must be at least 1")
    lang = (env.get("CALEIDOWIKI_LANG") or "").strip().lower()
    return {
        "data": env.get("CALEIDOWIKI_DATA") or "data",
        "site": env.get("CALEIDOWIKI_SITE") or "site",
        "cache": env.get("CALEIDOWIKI_CACHE") or None,
        "max_usd": _env_float(env, "CALEIDOWIKI_MAX_USD", 0.5),
        "daily_usd": _env_float(env, "CALEIDOWIKI_DAILY_USD", 3.0),
        "monthly_usd": _env_float(env, "CALEIDOWIKI_MONTHLY_USD", None),
        "allowed_hosts": allowed,
        "lang": norm(lang) if lang else default_lang(),
        "max_queue": max_queue,
        "min_interval": _env_float(env, "CALEIDOWIKI_MIN_INTERVAL", 30.0 if hosted else 0.0),
        "allow_stop": _env_bool(env, "CALEIDOWIKI_ALLOW_STOP", not hosted),
        "require_origin": _env_bool(env, "CALEIDOWIKI_REQUIRE_ORIGIN", hosted),
    }


# -- jobs -------------------------------------------------------------------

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


def append_spend(ledger, qid: str | None, ref: str, usd: float, state: str, now: datetime | None = None) -> None:
    """Add one analysis to the spending ledger. Only the analysis itself is
    recorded (UTC date and time, article, amount, outcome): nothing about who
    asked for it."""
    ledger = Path(ledger)
    ledger.parent.mkdir(parents=True, exist_ok=True)
    now = now or datetime.now(timezone.utc)
    row = {"date": now.date().isoformat(), "time": now.strftime("%H:%M"), "qid": qid,
           "ref": ref, "usd": round(usd, 4), "state": state}
    with ledger.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


class Runner:
    """Queue of analyses: one at a time, in a child process.

    Spending is counted in UTC calendar days and months. `monthly_usd=None`
    means no monthly cap; `min_interval` is the minimum number of seconds
    between two accepted submissions, for everyone together (no per-visitor
    state is kept). The worker thread starts on the first submission, in the
    process that receives it, so a server that forks after import still works.
    """

    def __init__(self, data="data", site="site", cache=None, max_usd=0.5, daily_usd=3.0, ledger=None,
                 command=None, max_queue=5, lang="en", monthly_usd=None, min_interval=0.0, allow_stop=True):
        self.data, self.site, self.cache, self.lang = str(data), str(site), cache, norm(lang)
        self.max_usd, self.daily_usd, self.monthly_usd = max_usd, daily_usd, monthly_usd
        self.max_queue, self.min_interval, self.allow_stop = max_queue, min_interval, allow_stop
        self.ledger = Path(ledger) if ledger else Path(self.data) / "web_spend.jsonl"
        # ledger written by earlier versions: still counted, never written
        self.legacy_ledger = None if ledger else Path(self.data) / "web_spese.jsonl"
        self.command = command or (lambda job: run_command(job, self.data, self.site, self.cache, self.lang))
        self.jobs: list[Job] = []
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self._next = 1
        self._last_accepted: float | None = None
        self._thread: threading.Thread | None = None
        self._pid = os.getpid()
        # Spending of the run in progress, written call by call by the child
        # process (llm.py): it survives a crash or a restart of either process.
        self.journal = self.ledger.with_name("web_spend.running")
        self._recover()

    def _journal_usd(self) -> float:
        try:
            lines = self.journal.read_text(encoding="utf-8").splitlines()[1:]
        except OSError:
            return 0.0
        total = 0.0
        for x in lines:
            try:
                total += float(x)
            except ValueError:
                continue
        return total

    def _recover(self) -> None:
        """Record the spending of a run cut short by a restart of this process."""
        if not self.journal.exists():
            return
        usd = self._journal_usd()
        ref = self.journal.read_text(encoding="utf-8").split("\n", 1)[0]
        if usd > 0:
            append_spend(self.ledger, None, ref, usd, "interrupted", self.now())
        self.journal.unlink()

    @staticmethod
    def now() -> datetime:
        """Current time in UTC (replaced in tests)."""
        return datetime.now(timezone.utc)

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

    def spent(self, prefix: str, rows: list[dict] | None = None) -> float:
        """Spending recorded on the days starting with `prefix` (YYYY-MM-DD or YYYY-MM), plus the runs in progress."""
        rows = self._ledger_rows() if rows is None else rows
        done = sum(float(r.get("usd", 0)) for r in rows if str(r.get("date", "")).startswith(prefix))
        return done + sum(j.usd for j in self.jobs if j.state == RUNNING)

    def _budget(self) -> dict:
        """What has been spent and what is left today and this month (UTC)."""
        today = self.now().date().isoformat()
        rows = self._ledger_rows()
        day, month = self.spent(today, rows), self.spent(today[:7], rows)
        day_left = self.daily_usd - day
        month_left = math.inf if self.monthly_usd is None else self.monthly_usd - month
        refused = "monthly_cap" if month_left <= 0.005 else "daily_cap" if day_left <= 0.005 else None
        return {"day": day, "month": month, "day_left": day_left, "month_left": month_left, "refused": refused}

    def refusal(self) -> str | None:
        """Why new analyses are refused now ("monthly_cap", "daily_cap"), or None if they are accepted."""
        with self.lock:
            return self._budget()["refused"]

    def _record(self, job: Job) -> None:
        append_spend(self.ledger, job.qid, job.ref, job.usd, job.state, self.now())

    # -- queue -----------------------------------------------------------
    def submit(self, ref: str, langs: str, history_langs: str, max_usd: float | None = None) -> Job:
        """Queue an analysis, or raise RuntimeError with the code of the refusal
        (monthly_cap, daily_cap, queue_full, duplicate, rate_limited)."""
        with self.lock:
            budget = self._budget()
            if budget["refused"]:
                raise RuntimeError(budget["refused"])
            active = [j for j in self.jobs if j.state in ACTIVE]
            key = ref_key(ref, langs)
            if any(ref_key(j.ref, j.langs) == key for j in active):
                raise RuntimeError("duplicate")
            if len(active) >= self.max_queue:
                raise RuntimeError("queue_full")
            clock = time.monotonic()
            if self.min_interval and self._last_accepted is not None and clock - self._last_accepted < self.min_interval:
                raise RuntimeError("rate_limited")
            if max_usd is not None and not (math.isfinite(max_usd) and max_usd > 0):
                max_usd = None
            job = Job(self._next, ref, langs, history_langs, self._clamp(max_usd or self.max_usd, budget))
            self._next += 1
            self._last_accepted = clock
            self.jobs.append(job)
            self._trim()
            self._ensure_worker()
        self.wake.set()
        return job

    def _clamp(self, wanted: float, budget: dict) -> float:
        """The cap of one analysis: what was asked, within the per-analysis cap and
        what is left of the day and of the month; rounded down to the cent."""
        cap = min(wanted, self.max_usd, budget["day_left"], budget["month_left"])
        return max(0.01, math.floor(cap * 100 + 1e-6) / 100)

    def _trim(self) -> None:
        """Keep the active jobs and only the last finished ones (the server may run for months)."""
        finished = [j for j in self.jobs if j.state not in ACTIVE]
        if len(finished) > KEEP_FINISHED:
            drop = {id(j) for j in finished[:-KEEP_FINISHED]}
            self.jobs = [j for j in self.jobs if id(j) not in drop]

    def _ensure_worker(self) -> None:
        if self._thread is None or not self._thread.is_alive() or self._pid != os.getpid():
            self._pid = os.getpid()
            self._thread = threading.Thread(target=self._loop, daemon=True, name="caleidowiki-runner")
            self._thread.start()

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
            budget = self._budget()
            return {"jobs": [j.public() for j in self.jobs[-8:]][::-1],
                    "today_usd": round(budget["day"], 4), "month_usd": round(budget["month"], 4),
                    "daily_usd": self.daily_usd, "monthly_usd": self.monthly_usd, "max_usd": self.max_usd,
                    "accepting": budget["refused"] is None, "refused": budget["refused"],
                    "allow_stop": self.allow_stop,
                    "active": any(j.state in ACTIVE for j in self.jobs)}

    def _loop(self) -> None:
        while True:
            self.wake.wait(1.0)
            self.wake.clear()
            skipped = False
            with self.lock:
                job = next((j for j in self.jobs if j.state == QUEUED), None)
                if job:
                    # Analyses run one at a time, so at this point nothing else is spending:
                    # the cap fixed at submission is narrowed to what is left now.
                    budget = self._budget()
                    job.started = time.time()
                    if budget["refused"]:
                        job.state, job.ended, skipped = FAILED, job.started, True
                        job.steps.append({"name": "budget used up", "ok": False, "usd": 0.0})
                        self._record(job)
                    else:
                        job.state, job.max_usd = RUNNING, min(job.max_usd, self._clamp(job.max_usd, budget))
            if skipped:
                self.wake.set()               # look at the next queued job straight away
            elif job:
                self._run(job)

    def _run(self, job: Job) -> None:
        failed = False
        try:
            env = dict(os.environ, PYTHONIOENCODING="utf-8")
            self.journal.parent.mkdir(parents=True, exist_ok=True)
            self.journal.write_text(job.ref + "\n", encoding="utf-8")
            env["CALEIDOWIKI_SPEND_JOURNAL"] = str(self.journal.resolve())
            if self.cache:
                env["CALEIDOWIKI_CACHE"] = str(self.cache)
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
            job.usd = max(job.usd, self._journal_usd())      # before the state: who sees it finished sees what it cost
            if job.state != STOPPED:
                job.state = FAILED if failed else DONE
            self._record(job)
            self.journal.unlink(missing_ok=True)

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
.closed{border:1px solid #d9d4c7;border-left:4px solid #9b1c1c;border-radius:8px;padding:12px 16px;margin:18px 0;background:#fffdf7}
.about{margin:12px 0}
.job{border:1px solid #d9d4c7;border-radius:8px;padding:10px 14px;margin:10px 0}
.job h3{margin:0 0 4px;font-size:1em}.job ul{margin:6px 0 0;padding-left:20px}.bad{color:#9b1c1c}
"""

# The page script receives its strings as a JSON object (__T__): state names,
# step names and the short labels, all in the interface language.
SCRIPT = """
(function(){
  var box=document.getElementById('jobs'), spend=document.getElementById('spend'), wasActive=__ACTIVE__, T=__T__;
  var wasAccepting=__ACCEPTING__;
  function el(t,txt,cls){var x=document.createElement(t);if(txt!==undefined)x.textContent=txt;if(cls)x.className=cls;return x;}
  function fill(s,o){return s.replace(/\\{(\\w+)\\}/g,function(m,k){return k in o?o[k]:m;});}
  function usd(v){var s=v.toFixed(2);return T.comma?s.replace('.',',')+' $':'$'+s;}
  function state(v){return T.state[v]||v;}
  function step(n){var m=/^(.*?)( \\S+| \\(.*\\))?$/.exec(n);
    if(T.step[n])return T.step[n]; if(m&&T.step[m[1]])return T.step[m[1]]+(m[2]||''); return n;}
  function draw(s){
    var o={today:usd(s.today_usd),daily:usd(s.daily_usd),month:usd(s.month_usd)};
    if(s.monthly_usd!==null&&s.monthly_usd!==undefined){o.monthly=usd(s.monthly_usd);spend.textContent=fill(T.js.spend_month,o);}
    else spend.textContent=fill(T.js.spend,o);
    box.textContent='';
    s.jobs.forEach(function(j){
      var d=el('div',undefined,'job');
      d.appendChild(el('h3',j.ref+' — '+state(j.state)+(j.state==='running'?fill(T.js['for'],{s:j.seconds}):'')));
      d.appendChild(el('div',fill(T.js.job,{langs:j.langs,cap:usd(j.max_usd),usd:usd(j.usd)}),'small'));
      if(j.steps.length){var u=el('ul');j.steps.forEach(function(st){
        u.appendChild(el('li',step(st.name)+': '+(st.ok?T.js.step_ok:T.js.step_failed)+(st.usd?' ('+usd(st.usd)+')':''),st.ok?'':'bad'));});d.appendChild(u);}
      if(j.qid&&/^Q\\d+$/.test(j.qid)&&(j.state==='done'||j.state==='failed')){var p=el('p');var a=el('a',T.js.open);a.href=j.qid+'.html';p.appendChild(a);d.appendChild(p);}
      if(s.allow_stop&&(j.state==='queued'||j.state==='running')){var f=el('form');f.method='post';f.action='stop';
        var h=el('input');h.type='hidden';h.name='id';h.value=String(j.id);f.appendChild(h);f.appendChild(el('button',T.js.stop,'quiet'));d.appendChild(f);}
      box.appendChild(d);});
  }
  function tick(){fetch('status.json',{cache:'no-store'}).then(function(r){return r.json();}).then(function(s){
    draw(s);
    if((wasActive&&!s.active)||(wasAccepting!==s.accepting)){location.replace(location.pathname);return;}
    wasActive=s.active; setTimeout(tick,s.active?3000:15000);
  }).catch(function(){setTimeout(tick,8000);});}
  tick();
})();
"""


def script_strings(lang: str) -> str:
    """The strings of the page script, as JSON safe to embed in a <script> element."""
    ui = norm(lang)
    strings = {"js": table("js.", ui), "state": table("state.", ui), "step": table("step.", ui), "comma": ui == "it"}
    return json.dumps(strings, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _form(ui: str, max_usd: float) -> str:
    return (f"<h2>{e(t('web.form.title', ui))}</h2><form class=\"run\" method=\"post\" action=\"run\">"
            f"<label for=\"ref\">{e(t('web.form.ref', ui))}</label>"
            "<input type=\"text\" id=\"ref\" name=\"ref\" required maxlength=\"400\" "
            f"placeholder=\"{e(t('web.form.placeholder', ui))}\">"
            f"<div class=\"row\"><div><label for=\"langs\">{e(t('web.form.langs', ui))}</label>"
            f"<input type=\"text\" id=\"langs\" name=\"langs\" value=\"{e(DEFAULT_LANGS)}\" maxlength=\"120\"></div>"
            f"<div><label for=\"max_usd\">{e(t('web.form.max_usd', ui))}</label>"
            f"<input type=\"number\" id=\"max_usd\" name=\"max_usd\" min=\"0.05\" max=\"{max_usd:.2f}\" step=\"0.05\" "
            f"value=\"{max_usd:.2f}\"></div></div>"
            f"<p class=\"small\">{e(t('web.form.help', ui))}</p>"
            f"<button type=\"submit\">{e(t('web.form.submit', ui))}</button></form>")


def home(runner: Runner, msg: str = "", nonce: str = "") -> str:
    """The home page: the list of analysed articles, with the form (or, when the
    budget is used up, a notice) and the queue. `nonce` marks the inline script
    for the Content-Security-Policy."""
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
    # A hosting service may require a link to its terms of use (CALEIDOWIKI_TERMS_URL).
    terms = (os.environ.get("CALEIDOWIKI_TERMS_URL") or "").strip()
    terms_link = (f" <a href=\"{e(terms)}\">{e(t('web.terms', ui))}</a>"
                  if terms.startswith(("https://", "http://")) else "")
    top = [f"<style>{FORM_CSS}</style>",
           f"<div class=\"about small\"><b>{e(t('web.about.title', ui))}</b> {e(t('web.about.text', ui))}"
           f"{terms_link}</div>"]
    if msg in MESSAGES and not (snap["refused"] and msg == snap["refused"]):   # the notice below already says it
        top.append(f"<div class=\"flash\">{e(t('web.msg.' + msg, ui))}</div>")
    if snap["refused"]:
        top.append(f"<div class=\"closed\" id=\"closed\"><b>{e(t('web.closed.title', ui))}</b> "
                   f"{e(t('web.closed.' + snap['refused'], ui))}</div>")
    else:
        top.append(_form(ui, snap["max_usd"]))
        if not has_key:
            top.append(f"<div class=\"note\">{e(t('web.no_key', ui))}</div>")
    top.append("<p class=\"small\" id=\"spend\"></p><div id=\"jobs\"></div>")
    script = (SCRIPT.replace("__ACTIVE__", "true" if snap["active"] else "false")
              .replace("__ACCEPTING__", "true" if snap["accepting"] else "false")
              .replace("__T__", script_strings(ui)))
    page = index_page(stats, "".join(top), ui)
    # The footer (report.py) carries the link to the source of the running program.
    nonce_attr = f" nonce=\"{e(nonce)}\"" if nonce else ""
    return page.replace("</main></body></html>", f"</main><script{nonce_attr}>{script}</script></body></html>")


def csp(nonce: str = "") -> str:
    """Content-Security-Policy: nothing from other origins. Inline styles are
    allowed (the pages carry their CSS inline and the report draws its bars with a
    style attribute); the only script is the home page's, identified by a nonce."""
    script = f"'nonce-{nonce}'" if nonce else "'none'"
    return ("default-src 'none'; "
            f"script-src {script}; style-src 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; "
            "form-action 'self'; base-uri 'none'; frame-ancestors 'none'")


def make_app(runner: Runner, allowed_hosts: tuple[str, ...] = LOCAL_HOSTS, require_origin: bool = False):
    """The WSGI application.

    `allowed_hosts`: host names accepted in the Host header (an empty tuple accepts
    any). `require_origin`: refuse POSTs that carry neither Origin nor Referer."""
    site = Path(runner.site).resolve()
    allowed = tuple(h.lower() for h in allowed_hosts)

    def respond(start, status, body, ctype="text/html; charset=utf-8", extra=(), nonce="", head=False):
        if isinstance(body, str):
            body = body.encode("utf-8")
        start(status, [("Content-Type", ctype), ("Content-Length", str(len(body))), ("X-Content-Type-Options", "nosniff"),
                       ("Referrer-Policy", "same-origin"), ("Cache-Control", "no-store"),
                       ("Content-Security-Policy", csp(nonce)), ("X-Frame-Options", "DENY"), *extra])
        return [] if head else [body]

    def redirect(start, msg=""):
        return respond(start, "303 See Other", "", extra=[("Location", "./" + (f"?msg={msg}" if msg in MESSAGES else ""))])

    def host_of(value: str) -> str:
        value = value.split("://", 1)[-1]
        return value.rsplit(":", 1)[0] if not value.endswith("]") else value

    def same_origin(environ) -> bool:
        """Whether a POST comes from a page of this site.

        Browsers send Origin with every form POST and with fetch; the Referer is
        the fallback for those that omit it (Referrer-Policy: same-origin keeps it
        for our own pages). A request with neither does not come from a browser
        page (curl, scripts): it cannot be a cross-site forgery, so it is accepted
        on this computer and refused on a public instance (`require_origin`),
        where every analysis costs money and the only legitimate client is the
        page itself."""
        host = environ.get("HTTP_HOST", "").lower()
        origin = environ.get("HTTP_ORIGIN")
        if origin is not None:
            if origin.strip().lower() == "null":       # sandboxed or privacy-stripped context: unknown origin
                return False
            return urlsplit(origin.strip()).netloc.lower() == host
        referer = environ.get("HTTP_REFERER")
        if referer:
            return urlsplit(referer.strip()).netloc.lower() == host
        return not require_origin

    def app(environ, start):
        method, path = environ.get("REQUEST_METHOD", "GET"), environ.get("PATH_INFO", "/")
        host = environ.get("HTTP_HOST", "")
        head = method == "HEAD"
        if path == "/healthz" and method in ("GET", "HEAD"):        # before the Host check: probes use internal names
            return respond(start, "200 OK", "ok", "text/plain; charset=utf-8", head=head)
        if allowed and host_of(host).lower() not in allowed:
            return respond(start, "403 Forbidden", t("web.host_refused", runner.lang), "text/plain; charset=utf-8")
        if method == "POST":
            if not same_origin(environ):                              # another page cannot start or stop analyses
                return redirect(start, "bad_origin")
            try:
                size = max(0, min(int(environ.get("CONTENT_LENGTH") or 0), MAX_BODY))
            except ValueError:
                size = 0
            raw = environ["wsgi.input"].read(size) if size else b""
            form = {k: v[0] for k, v in parse_qs(raw.decode("utf-8", "replace")).items()}
            if path == "/run":
                refused = runner.refusal()
                if refused:
                    return redirect(start, refused)
                try:
                    ref, lang = parse_ref(form.get("ref", ""))
                except ValueError:
                    return redirect(start, "bad_ref")
                try:
                    langs = parse_langs(form.get("langs", ""), lang)
                except ValueError:
                    return redirect(start, "bad_langs")
                try:
                    cap = float(form.get("max_usd") or 0)
                    cap = cap if math.isfinite(cap) and cap > 0 else None
                except ValueError:
                    cap = None
                history = ",".join(dict.fromkeys([lang or "it", "en"]))
                try:
                    runner.submit(ref, langs, history, cap)
                except RuntimeError as ex:
                    return redirect(start, str(ex))
                return redirect(start, "queued")
            if path == "/stop":
                if not runner.allow_stop:
                    return redirect(start, "stop_disabled")
                ok = form.get("id", "").isdigit() and runner.stop(int(form["id"]))
                return redirect(start, "stopped" if ok else "")
            return respond(start, "404 Not Found", t("web.not_found", runner.lang), "text/plain; charset=utf-8")
        if method not in ("GET", "HEAD"):
            return respond(start, "405 Method Not Allowed", "", "text/plain; charset=utf-8", extra=[("Allow", "GET, HEAD, POST")])
        if path in ("/", "/index.html"):
            msg = parse_qs(environ.get("QUERY_STRING", "")).get("msg", [""])[0]
            nonce = secrets.token_urlsafe(18)
            return respond(start, "200 OK", home(runner, msg, nonce), nonce=nonce, head=head)
        if path == "/status.json":
            return respond(start, "200 OK", json.dumps(runner.snapshot(), ensure_ascii=False),
                           "application/json; charset=utf-8", head=head)
        if path == "/robots.txt":
            return respond(start, "200 OK", ROBOTS, "text/plain; charset=utf-8", head=head)
        # everything else is a file of the static site: simple names only, inside the site folder
        if re.fullmatch(r"/(?:[A-Za-z0-9_-]+\.html|data/Q\d+/[A-Za-z0-9_.-]+\.json)", path):
            target = (site / path.lstrip("/")).resolve()
            if site in target.parents and target.is_file():
                ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
                if ctype.startswith("text/") or ctype == "application/json":
                    ctype += "; charset=utf-8"
                return respond(start, "200 OK", target.read_bytes(), ctype, head=head)
        return respond(start, "404 Not Found", t("web.not_found", runner.lang), "text/plain; charset=utf-8")

    app.runner = runner   # for the WSGI entry point and the tests
    return app


def serve(runner: Runner, host: str = "127.0.0.1", port: int = 8765,
          allowed_hosts: tuple[str, ...] = LOCAL_HOSTS, require_origin: bool = False) -> None:
    from socketserver import ThreadingMixIn
    from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

    class Server(ThreadingMixIn, WSGIServer):
        daemon_threads = True

    class Quiet(WSGIRequestHandler):
        def log_message(self, *args):   # no log line for every request (and so no client address on record)
            pass

    with make_server(host, port, make_app(runner, allowed_hosts, require_origin),
                     server_class=Server, handler_class=Quiet) as httpd:
        httpd.serve_forever()
