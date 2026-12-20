"""WSGI entry point for a hosted CaleidoWiki instance: `caleidowiki.wsgi:app`.

The application is configured from environment variables (all optional):

    CALEIDOWIKI_DATA            folder of the analysis data (default: data)
    CALEIDOWIKI_SITE            folder of the generated pages (default: site)
    CALEIDOWIKI_CACHE           SQLite cache of Wikipedia and model responses
                                (default of the command line: cache/caleidowiki.sqlite)
    CALEIDOWIKI_LANG            interface and report language, en or it (default: en)
    CALEIDOWIKI_MAX_USD         spending cap of one analysis, US dollars (default: 0.5)
    CALEIDOWIKI_DAILY_USD       spending cap per UTC day (default: 3)
    CALEIDOWIKI_MONTHLY_USD     spending cap per UTC calendar month (default: none)
    CALEIDOWIKI_ALLOWED_HOSTS   comma-separated host names accepted in the Host
                                header (default: localhost,127.0.0.1,[::1])
    CALEIDOWIKI_MAX_QUEUE       analyses queued or running at most (default: 5)
    CALEIDOWIKI_MIN_INTERVAL    seconds between two accepted submissions, for all
                                visitors together (default: 30)
    CALEIDOWIKI_ALLOW_STOP      show the stop button and accept POST /stop (default: off)
    CALEIDOWIKI_REQUIRE_ORIGIN  refuse POSTs without Origin or Referer (default: on)

The model keys (OPENROUTER_API_KEY or ANTHROPIC_API_KEY) are read by the
analysis process from the same environment.

ONE WORKER PROCESS ONLY. The queue of analyses, the rate limit and the
accounting of runs in progress live in the memory of this process: with
several worker processes each would keep its own queue and the spending caps
could be exceeded. Run it with one process and several threads, for example

    gunicorn --workers 1 --threads 4 caleidowiki.wsgi:app

Threads are safe: the queue is protected by a lock and a single background
thread starts the analyses one at a time. That thread is started on the first
submission, in the process serving it, so a server that imports the module and
then forks (gunicorn --preload) still works.

On import the site index is rebuilt from the data folder (no model needed), so
the home page lists every article already analysed.
"""

from __future__ import annotations

from pathlib import Path

from .report import build_site
from .web import Runner, env_settings, make_app


def create_app(env=None, command=None):
    """The application built from `env` (default: the process environment).
    `command` replaces the analysis process (tests)."""
    s = env_settings(env, hosted=True)
    data, site = Path(s["data"]), Path(s["site"])
    data.mkdir(parents=True, exist_ok=True)
    build_site(data, site, lang=s["lang"])
    runner = Runner(data=data, site=site, cache=s["cache"], max_usd=s["max_usd"], daily_usd=s["daily_usd"],
                    monthly_usd=s["monthly_usd"], max_queue=s["max_queue"], lang=s["lang"],
                    min_interval=s["min_interval"], allow_stop=s["allow_stop"], command=command)
    return make_app(runner, s["allowed_hosts"], require_origin=s["require_origin"])


app = create_app()
