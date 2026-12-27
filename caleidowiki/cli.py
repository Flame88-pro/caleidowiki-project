"""CaleidoWiki command-line interface: compares one Wikipedia article across languages and over time."""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from datetime import datetime, timezone
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote

from .i18n import LANGS as UI_LANGS, default_lang
from .wiki import DEFAULT_CACHE, WikiClient, dump_json

DEFAULT_LANGS = "it,en,fr,de,es,ru,nl,pl,ja"


def resolve_qid(client: WikiClient, ref: str) -> str:
    """Accepts Q34981, it:Isaac_Asimov or https://it.wikipedia.org/wiki/Isaac_Asimov."""
    if re.fullmatch(r"Q\d+", ref):
        return ref
    m = re.fullmatch(r"https?://([a-z-]+)\.wikipedia\.org/wiki/(.+)", ref)
    if m:
        lang, title = m.group(1), unquote(m.group(2))
    elif ":" in ref:
        lang, title = ref.split(":", 1)
    else:
        raise SystemExit(f"unrecognised reference: {ref}")
    return client.qid_for(lang, title.replace("_", " "))


def cmd_fetch(args: argparse.Namespace) -> int:
    langs = [l.strip() for l in args.langs.split(",") if l.strip()]
    client = WikiClient(args.cache)
    qid = resolve_qid(client, args.ref)
    print(f"{args.ref} -> {qid}")
    pages, missing = client.fetch_all(qid, langs)
    if args.out:
        outdir = Path(args.out) / qid
        outdir.mkdir(parents=True, exist_ok=True)
        for lang, p in pages.items():
            (outdir / f"{lang}.{p.revid}.wiki").write_text(p.wikitext, encoding="utf-8")
        (outdir / "manifest.json").write_text(dump_json(pages, missing, qid), encoding="utf-8")
    for lang in langs:
        if lang in pages:
            p = pages[lang]
            print(f"{lang:3} {p.revid:>12} {p.timestamp} {len(p.wikitext):>8} chars  {p.title}")
        else:
            print(f"{lang:3} {'-':>12} {'':20} {'':>8}        (no article)")
    return 0


def cmd_structure(args: argparse.Namespace) -> int:
    from .align import AlignmentDB, Pair, align, is_service
    from .sections import parse_sections, subtree_chars

    langs = [l.strip() for l in args.langs.split(",") if l.strip()]
    client = WikiClient(args.cache)
    qid = resolve_qid(client, args.ref)
    pages, missing = client.fetch_all(qid, langs)
    db = AlignmentDB(args.alignment_db) if args.alignment_db and Path(args.alignment_db).exists() else None
    if args.alignment_db and db is None:
        print(f"(Section Alignment dataset not found at {args.alignment_db}: heuristics only)", file=sys.stderr)
    embedder = None
    if not args.no_embed:
        try:
            from .embed import TitleEmbedder
            embedder = TitleEmbedder(args.cache)
        except ImportError:
            print("(sentence-transformers not installed: no title similarity; pip install -e .[embed])", file=sys.stderr)

    structure: dict[str, dict] = {}
    secs: dict[str, list] = {}
    qids: dict[str, dict[str, str]] = {}
    for lang, p in pages.items():
        s = parse_sections(p.wikitext)
        secs[lang] = s
        links = [l for sec in s for l in sec.links]
        qids[lang] = client.qids_for_titles(lang, links)
        structure[lang] = {
            "title": p.title, "revid": p.revid, "timestamp": p.timestamp, "chars": len(p.wikitext),
            "sections": [dict(sec.to_dict(), subtree_chars=subtree_chars(s, sec),
                              qids=sorted({qids[lang][l] for l in sec.links if l in qids[lang]}))
                         for sec in s],
        }
        print(f"== {lang} {p.title} ({len(p.wikitext)} chars, {sum(1 for x in s if x.level == 2)} level-2 sections)")
        for sec in s:
            if sec.level <= args.depth:
                mark = "·" if is_service(lang, sec.title) else " "
                print(f"  {mark}{'  ' * (sec.level - 1)}{sec.title or '(incipit)':45.45} "
                      f"{subtree_chars(s, sec):7} chars {len(sec.links):4} links {sec.refs:4} refs"
                      + (f" {sec.tables} tables" if sec.tables else "") + (f" {sec.images} images" if sec.images else ""))

    pivot = args.pivot
    present = [l for l in langs if l in secs]
    if pivot not in present and present:
        print(f"(the article does not exist in {pivot}: pivot {present[0]})", file=sys.stderr)
        pivot = present[0]
    # Content signal: mean of the LaBSE vectors of the sentences of each section.
    cvecs: dict[str, dict] = {}
    if embedder is not None and not args.no_content:
        from .align import content_vectors
        for lang in present:
            cvecs[lang] = content_vectors(lang, pages[lang].wikitext, secs[lang], embedder)
    # All language pairs, not only those with the pivot: it is cheap and avoids
    # routing fr <-> de through the pivot. The pivot only matters for the printout.
    alignments: dict[str, dict] = {}
    for i, la in enumerate(present):
        for lb in present[i + 1:]:
            pairs, only_a, only_b = align(la, secs[la], qids[la], lb, secs[lb], qids[lb], db, args.threshold, embedder,
                                           pages[la].title, pages[lb].title, cvecs.get(la), cvecs.get(lb))
            alignments[f"{la}-{lb}"] = {
                "pairs": [p.to_dict() for p in pairs],
                "only_" + la: [s.title for s in only_a],
                "only_" + lb: [s.title for s in only_b],
            }
            if pivot not in (la, lb):
                continue
            # Always print with the pivot on the left.
            pa, pb, pp, oa, ob = la, lb, pairs, only_a, only_b
            if la != pivot:
                pa, pb, oa, ob = lb, la, only_b, only_a
                pp = [Pair(p.b_index, p.a_index, p.b_title, p.a_title, p.score, p.dataset, p.jaccard,
                           p.position, p.same_title, p.title_sim, p.source, p.content_sim) for p in pairs]
            print(f"\n== alignment {pa} <-> {pb}")
            for p in sorted(pp, key=lambda p: (p.a_index, p.b_index)):
                if is_service(pa, p.a_title):
                    continue
                sim = f" sim {p.title_sim:.2f}" if p.title_sim is not None else ""
                csim = f" cont {p.content_sim:.2f}" if p.content_sim is not None else ""
                print(f"  {p.a_title:38.38} <-> {p.b_title:38.38} {p.score:.2f} [{p.source}; jac {p.jaccard:.2f}{sim}{csim}]")
            for sec in oa:
                if not is_service(pa, sec.title):
                    print(f"  only {pa}: {sec.title} ({subtree_chars(secs[pa], sec)} chars)")
            for sec in ob:
                if not is_service(pb, sec.title):
                    print(f"  only {pb}: {sec.title} ({subtree_chars(secs[pb], sec)} chars)")
    if missing:
        print(f"\nlanguages without the article: {', '.join(missing)}")

    if args.out:
        outdir = Path(args.out) / qid
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / "structure.json").write_text(
            json.dumps({"qid": qid, "missing": missing, "pivot": pivot, "analysed": datetime.now(timezone.utc).date().isoformat(), "languages": structure,
                        "alignments": alignments}, ensure_ascii=False, indent=1),
            encoding="utf-8")
    return 0


def cmd_incipit(args: argparse.Namespace) -> int:
    from .incipit import report, run
    from .llm import LLM, LLMError

    langs = [l.strip() for l in args.langs.split(",") if l.strip()]
    client = WikiClient(args.cache)
    qid = resolve_qid(client, args.ref)
    pages, missing = client.fetch_all(qid, langs)
    pivot = args.pivot if args.pivot in pages else next(iter(pages))
    ordered = {l: pages[l] for l in [pivot] + [x for x in langs if x in pages and x != pivot]}
    try:
        from .embed import TitleEmbedder
        embedder = TitleEmbedder(args.cache)
    except ImportError:
        print("layer 1 requires sentence-transformers: pip install -e .[embed]", file=sys.stderr)
        return 2
    llm = LLM(args.cache, args.model, args.provider)
    llm.max_usd = args.max_usd
    judge = LLM(args.cache, args.judge_model, args.provider) if args.judge_model else None
    if judge:
        judge.max_usd = args.max_usd
    print(f"== layer 1, lead of {qid} in {', '.join(ordered)} with {llm.model}"
          + (f", judged by {judge.model}" if judge else ""))
    try:
        result = run(ordered, llm, embedder, k=args.k, min_sim=args.min_sim, judge_llm=judge,
                     judge_batch=args.judge_batch, judge_max_tokens=args.judge_max_tokens,
                     judge_mode=args.judge_mode, workers=args.workers, verify=not args.no_verify, log=print)
    except LLMError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    result["qid"] = qid
    result["missing"] = missing
    print()
    print(report(result, pivot))
    summary = llm.summary() + ("\n" + judge.summary() if judge else "")
    print(f"\n{summary}")
    if missing:
        print(f"languages without the article: {', '.join(missing)}")
    if args.out:
        outdir = Path(args.out) / qid
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / "incipit.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        (outdir / "incipit.txt").write_text(report(result, pivot, max_items=10_000) + "\n\n" + summary + "\n", encoding="utf-8")
    return 0


def cmd_body(args: argparse.Namespace) -> int:
    from .align import AlignmentDB
    from .body import report, run
    from .llm import LLM, LLMError

    langs = [l.strip() for l in args.langs.split(",") if l.strip()]
    client = WikiClient(args.cache)
    qid = resolve_qid(client, args.ref)
    pages, missing = client.fetch_all(qid, langs)
    pivot = args.pivot if args.pivot in pages else next(iter(pages))
    db = AlignmentDB(args.alignment_db) if args.alignment_db and Path(args.alignment_db).exists() else None
    try:
        from .embed import TitleEmbedder
        embedder = TitleEmbedder(args.cache)
    except ImportError:
        print("layer 2 requires sentence-transformers: pip install -e .[embed]", file=sys.stderr)
        return 2
    llm = LLM(args.cache, args.model, args.provider)
    llm.max_usd = args.max_usd
    print(f"== layer 2, body of {qid}: pivot {pivot}, languages {', '.join(l for l in langs if l in pages)}, "
          f"{llm.model}, cap {args.max_usd:.2f} $")
    try:
        result = run({l: pages[l] for l in langs if l in pages}, pivot, llm, embedder, client.qids_for_titles,
                     db=db, threshold=args.threshold, k=args.k, min_sim=args.min_sim, workers=args.workers,
                     judge_mode=args.judge_mode, verify=not args.no_verify, log=print)
    except LLMError as e:
        print(f"error: {e}\n{llm.summary()}", file=sys.stderr)
        return 1
    result["qid"] = qid
    result["missing"] = missing
    print()
    print(report(result))
    print(f"\n{llm.summary()}")
    if args.out:
        outdir = Path(args.out) / qid
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / "body.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        (outdir / "body.txt").write_text(report(result, max_items=10_000) + "\n\n" + llm.summary() + "\n", encoding="utf-8")
    return 0


def cmd_group(args: argparse.Namespace) -> int:
    from .llm import LLM, LLMError
    from .questions import cards, group, merged, tell

    qid = resolve_qid(WikiClient(args.cache), args.ref)
    d = Path(args.out) / qid
    inc, body = (json.loads((d / n).read_text(encoding="utf-8")) if (d / n).exists() else None for n in ("incipit.json", "body.json"))
    if not cards(inc, body):
        print("no contrasts to group")
        return 0
    llm = LLM(args.cache, args.model, args.provider)
    llm.max_usd = args.max_usd
    names = (body or inc)["languages"]
    title = next((v["title"] for v in names.values() if v.get("title")), qid)
    try:
        res = group(llm, title, inc, body)
        try:
            res = tell(llm, title, res, inc, body)
        except LLMError as e:       # the grouping is worth keeping without the summaries
            print(f"summaries not written: {e}")
    except LLMError as e:
        print(f"error: {e}\n{llm.summary()}")
        return 1
    (d / "questions.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    qs = merged(res, inc, body)
    print(f"{len(cards(inc, body))} contrasts, {len(qs)} questions, {sum(q['doubtful'] for q in qs)} of them doubtful; {res['left_out']} contrasts not placed")
    print(llm.summary())
    return 0


def cmd_tables(args: argparse.Namespace) -> int:
    from .tables import compare_pages, report

    langs = [l.strip() for l in args.langs.split(",") if l.strip()]
    client = WikiClient(args.cache)
    qid = resolve_qid(client, args.ref)
    pages, missing = client.fetch_all(qid, langs)
    pivot = args.pivot if args.pivot in pages else next(iter(pages))
    res = compare_pages(pivot, {l: pages[l].wikitext for l in langs if l in pages})
    res["qid"] = qid
    res["missing"] = missing
    print(report(res))
    if args.out:
        outdir = Path(args.out) / qid
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / "tables.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        (outdir / "tables.txt").write_text(report(res) + "\n", encoding="utf-8")
    return 0


def cmd_history(args: argparse.Namespace) -> int:
    from .history import report, run
    from .llm import LLM, LLMError

    client = WikiClient(args.cache)
    qid = resolve_qid(client, args.ref)
    titles = client.sitelinks(qid, [args.lang])
    if args.lang not in titles:
        print(f"the article {qid} does not exist in {args.lang}", file=sys.stderr)
        return 2
    embedder = None
    try:
        from .embed import TitleEmbedder
        embedder = TitleEmbedder(args.cache)
    except ImportError:
        print("(sentence-transformers not installed: no rewritten sentences, only removed and added ones)", file=sys.stderr)
    llm = None
    if args.judge:
        llm = LLM(args.cache, args.model, args.provider)
        llm.max_usd = args.max_usd
    print(f"== layer 3, edit history of {args.lang}:{titles[args.lang]} ({qid})"
          + (f", rewritten sentences judged by {llm.model}, cap {args.max_usd:.2f} $" if llm else ""))
    try:
        res = run(client, args.lang, titles[args.lang], args.since, args.until, args.window_hours, args.top,
                  args.min_bytes, embedder, llm, log=print)
    except LLMError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    res["qid"] = qid
    print()
    print(report(res))
    if llm:
        print(f"\n{llm.summary()}")
    if args.out:
        outdir = Path(args.out) / qid
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / f"history.{args.lang}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        (outdir / f"history.{args.lang}.txt").write_text(report(res, max_items=10_000) + "\n", encoding="utf-8")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    """The whole chain on one article: the layers without a model, then (if a
    key is available) lead, body and the judgement of the edit history within
    one spending cap, and the report.

    Output, read by the web page (web.py): a header line
    `== CaleidoWiki on <QID>: ...`, then one line per step,
    `  <step name> ok|FAILED  (<usage line of the model, if any>)`."""
    import contextlib
    import io
    from datetime import date, timedelta

    from . import publish
    from .llm import spent_total

    client = WikiClient(args.cache)
    qid = resolve_qid(client, args.ref)
    base = ["--cache", args.cache]
    data = Path(args.out)
    # A new analysis of an article already published covers at least the same languages.
    langs = list(dict.fromkeys([x.strip() for x in args.langs.split(",") if x.strip()]
                               + ([] if args.replace else publish.analysed_langs(data / qid))))
    args.langs = ",".join(langs)
    stage = str(publish.new_staging(data, qid))
    common = [qid, "--langs", args.langs, "--pivot", args.pivot, "--out", stage]
    since = args.since or (date.today() - timedelta(days=730)).isoformat()
    has_key = bool(os.environ.get("OPENROUTER_API_KEY") or os.environ.get("ANTHROPIC_API_KEY"))
    use_model = has_key and not args.no_model
    hist_langs = [x.strip() for x in args.history_langs.split(",") if x.strip()]
    # One cap for the whole analysis. The lead takes at most a quarter, each
    # edit history keeps a reserve for judging rewritten sentences, the body
    # gets what is left; what a step does not spend passes to the next ones.
    hist_reserve = min(0.10, args.max_usd / 10) if use_model else 0.0
    steps: list[tuple[str, list[str], str]] = [
        ("structure", ["structure", *common], ""),
        ("tables", ["tables", *common], ""),
        ("work lists", ["works", *common], ""),
    ]
    if use_model:
        steps.append(("lead", ["incipit", *common], "lead"))
        steps.append(("body", ["body", *common, "--workers", str(args.workers)], "body"))
        steps.append(("questions", ["group", qid, "--out", stage], "group"))
    for l in hist_langs:
        steps.append((f"history {l}", ["history", qid, "--lang", l, "--since", since, "--out", stage],
                      "history" if use_model else ""))
    print(f"== CaleidoWiki on {qid}: languages {args.langs}, pivot {args.pivot}"
          + (f", model within {args.max_usd:.2f} $" if use_model else ", no model (no key, or --no-model)"))
    group_reserve = min(0.04, args.max_usd / 10) if use_model else 0.0      # one card for one question, after the body
    cents = lambda x: math.floor(max(0.0, x) * 100 + 1e-6) / 100
    spent, hist_left, failed = 0.0, len(hist_langs), []
    for name, argv, kind in steps:
        left = args.max_usd - spent
        if kind == "lead":
            cap = cents(min(0.3, args.max_usd / 4, left - group_reserve - hist_reserve * hist_left))
        elif kind == "body":
            cap = cents(left - group_reserve - hist_reserve * hist_left)
        elif kind == "group":
            cap = cents(min(0.10, left - hist_reserve * hist_left))
        elif kind == "history":
            cap = cents(min(0.10, left / hist_left))
            hist_left -= 1
        if kind in ("lead", "body", "group") and cap < 0.01:
            print(f"  {name:18} FAILED")
            print("      spending cap of the analysis used up")
            failed.append(name)
            continue
        if kind == "history" and cap >= 0.01:
            argv = [*argv, "--judge"]
        if kind and cap >= 0.01:
            argv = [*argv, "--max-usd", f"{cap:.2f}"]
        buf = io.StringIO()
        paid_before = spent_total()
        with contextlib.redirect_stdout(buf):
            try:
                rc = main(base + argv)
            except Exception as ex:   # a failing step does not stop the others: it is reported
                rc = 1
                print(f"error: {type(ex).__name__}: {ex}")
        lines = [x for x in buf.getvalue().splitlines() if x.strip()]
        cost = next((x for x in reversed(lines) if " via " in x and "$" in x), "")
        m = re.search(r"([\d.]+) \$ (?:charged|estimated)", cost)
        # What was paid counts, whether or not the step got as far as saying so.
        paid = spent_total() - paid_before
        if paid > (float(m.group(1)) if m else 0.0) + 5e-5:
            cost, usd = f"model calls: {paid:.4f} $ charged", paid
        else:
            usd = float(m.group(1)) if m else 0.0
        spent += usd
        print(f"  {name:18} {'ok' if rc == 0 else 'FAILED'}" + (f"  ({cost.strip()})" if cost else ""))
        if rc != 0:
            failed.append(name)
            print("      " + (lines[-1][:200] if lines else ""))
    why = None if args.replace and publish.analysed_langs(data / publish.STAGING / qid) else publish.poorer(
        data / qid, data / publish.STAGING / qid)
    if why:
        print(f"  {'publish':18} FAILED")
        print(f"      not published, what was online stays: {why}")
        failed.append("publish")
    else:
        publish.install(data, qid)
        print(f"  {'publish':18} ok")
    rc = main(base + ["report", "--data", args.out, "--out", args.site, "--lang", args.lang])   # all articles: the index stays complete
    if use_model:
        print(f"model spending of the analysis: {spent:.4f} $ of {args.max_usd:.2f} $")
    if args.record_spend:   # runs outside the web page count towards its daily and monthly caps
        from .web import append_spend
        append_spend(Path(args.out) / "web_spend.jsonl", qid, args.ref, spent, "failed" if failed else "done")
    if failed:
        print("failed steps: " + ", ".join(failed))
    return 1 if failed else rc


def cmd_report(args: argparse.Namespace) -> int:
    from .report import build_site

    qids = None
    if args.ref:
        qids = [resolve_qid(WikiClient(args.cache), r) for r in args.ref]
    stats = build_site(Path(args.data), Path(args.out), qids, lang=args.lang)
    for s in stats:
        print(f"  {s['qid']} {s['title']}: {s['langs']} languages, {s['contrasts']} contrasts, "
              f"{s['perspectives']} perspectives, {s['interventions']} interventions")
    print(f"{len(stats)} pages in {args.out}/ (open {args.out}/index.html)")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    """The local web page: paste a link, get the report."""
    from .report import build_site
    from .web import Runner, env_settings, serve

    # Options left unset take the CALEIDOWIKI_* environment variables, with the
    # defaults of a local instance (see caleidowiki.wsgi for the hosted one).
    s = env_settings(hosted=False)
    pick = lambda name: s[name] if getattr(args, name) is None else getattr(args, name)   # noqa: E731
    data, site = Path(pick("data")), Path(pick("site"))
    max_usd, daily_usd, monthly_usd = pick("max_usd"), pick("daily_usd"), pick("monthly_usd")
    hosts = (tuple(h.strip().lower() for h in args.allowed_hosts.split(",") if h.strip())
             if args.allowed_hosts else s["allowed_hosts"])
    data.mkdir(parents=True, exist_ok=True)
    build_site(data, site, lang=args.lang)      # up-to-date index, no model needed
    runner = Runner(data=data, site=site, cache=args.cache, max_usd=max_usd, daily_usd=daily_usd,
                    monthly_usd=monthly_usd, max_queue=pick("max_queue"), lang=args.lang,
                    min_interval=pick("min_interval"), allow_stop=s["allow_stop"] and not args.no_stop)
    url = f"http://{args.host}:{args.port}/"
    has_key = bool(os.environ.get("OPENROUTER_API_KEY") or os.environ.get("ANTHROPIC_API_KEY"))
    print(f"CaleidoWiki listening on {url}  (Ctrl+C to stop)")
    monthly = f"monthly cap {monthly_usd:.2f} $" if monthly_usd is not None else "no monthly cap"
    print(f"cap per analysis {max_usd:.2f} $, daily cap {daily_usd:.2f} $, {monthly}, "
          + ("model key found" if has_key else "no key: only the layers without a model"))
    if args.open:
        import webbrowser
        webbrowser.open(url)
    try:
        serve(runner, args.host, args.port, allowed_hosts=hosts, require_origin=s["require_origin"])
    except KeyboardInterrupt:
        print("stopped")
    return 0


def cmd_works(args: argparse.Namespace) -> int:
    from .works import compare_pages, report

    langs = [l.strip() for l in args.langs.split(",") if l.strip()]
    client = WikiClient(args.cache)
    qid = resolve_qid(client, args.ref)
    pages, missing = client.fetch_all(qid, langs)
    pivot = args.pivot if args.pivot in pages else next(iter(pages))
    res = compare_pages(pivot, {l: pages[l].wikitext for l in langs if l in pages})
    res["qid"] = qid
    res["revids"] = {l: pages[l].revid for l in pages}
    print(report(res))
    if args.out:
        outdir = Path(args.out) / qid
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / "works.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        (outdir / "works.txt").write_text(report(res) + "\n", encoding="utf-8")
    return 0


def cmd_golden(args: argparse.Namespace) -> int:
    from . import golden
    from .llm import LLM, LLMError

    data, out = Path(args.data), Path(args.golden)
    if args.action == "sample":
        from . import review
        langs = set(args.sample_langs.split(",")) if args.sample_langs else None
        keep, prefill = [], {}
        if args.keep:   # a partly filled-in sheet: its rows are kept, with the labels already given
            for f in review.read_xlsx(Path(args.keep)):
                bid = f["human_b_id"]
                if bid and not all(t.strip().isdigit() for t in bid.replace(",", " ").split()):
                    f["note"] = (f["note"] + " | " if f["note"] else "") + bid   # text typed into the number column
                    f["human_b_id"] = ""
                if f["human_relation"] and f["human_relation"] not in review.LABELS:
                    f["note"] = f"[label given: {f['human_relation']}] " + f["note"]
                    f["human_relation"] = ""
                if f["human_relation"] or f["note"]:
                    keep.append(review.row_key(f))
                    prefill[review.row_key(f)] = f
        picked = review.sample(review.load_rows(out), n=args.sample_size, langs=langs, keep=keep)
        xlsx, key = out / "review_sample.xlsx", out / "review_sample.json"
        review.write_xlsx(xlsx, picked, data, key, prefill=prefill)
        print(f"{len(picked)} rows in {xlsx} (key in {key})")
        print("reference-model labels in the sample:", dict(Counter(r["opus_relation"] for r in picked)))
        return 0
    if args.action == "inject":
        from . import inject
        from .embed import TitleEmbedder
        spec = json.loads((out / "injections.json").read_text(encoding="utf-8"))
        llm = LLM(args.cache, args.pipeline_model, args.provider)
        llm.max_usd = args.max_usd
        print(f"== injected falsifications: {len(spec['injections'])} with {llm.model}")
        try:
            result = inject.run_all(spec, data, llm, TitleEmbedder(args.cache), split=args.split or None, client=WikiClient(args.cache), judge_mode="pairwise")
        except LLMError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        bases = result.pop("bases")
        if args.save_base:   # the base runs with the current judge, for `golden score --data <folder>`
            for qid, res in bases.items():
                d = Path(args.save_base) / qid
                d.mkdir(parents=True, exist_ok=True)
                (d / "incipit.json").write_text(json.dumps({**res, "qid": qid}, ensure_ascii=False, indent=1), encoding="utf-8")
        text = inject.summary(result) + f"\n\n{llm.summary()}"
        print()
        print(text)
        tag = f"_{args.tag}" if args.tag else ""
        (out / f"injection_results{tag}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        (out / f"injection_results{tag}.txt").write_text(text + "\n", encoding="utf-8")
        return 0
    if args.action == "flags":
        from . import review
        if args.ref:   # filled-in sheet: precision of the flags
            ag = review.read_flags_xlsx(Path(args.ref))
            print(json.dumps(ag, ensure_ascii=False, indent=1))
            (out / "flags_verdict.txt").write_text(json.dumps(ag, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            return 0
        picked = review.pick_flags(data, per_kind=args.per_kind)
        review.write_flags_xlsx(out / "flags.xlsx", picked, data)
        print(f"{len(picked)} flags in {out / 'flags.xlsx'}:", dict(Counter(r["relation"] for r in picked)))
        return 0
    if args.action == "human":
        from . import review
        path = Path(args.ref or out / "review_sample_filled.xlsx")
        key = json.loads((out / "review_sample.json").read_text(encoding="utf-8"))["rows"]
        filled = review.read_xlsx(path)
        ag = review.agreement(filled, key)
        print(json.dumps(ag, ensure_ascii=False, indent=1))
        golden.dump_jsonl(out / "human_review.jsonl", [f for f in filled if f["human_relation"]])
        (out / "human_review.txt").write_text(json.dumps(ag, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return 0
    if args.action == "annotate":
        client = WikiClient(args.cache)
        qid = resolve_qid(client, args.ref)
        src = data / qid / "incipit.json"
        if not src.exists():
            print(f"missing {src}: run `caleidowiki incipit {qid} --out {data}` first", file=sys.stderr)
            return 2
        res = json.loads(src.read_text(encoding="utf-8"))
        llm = LLM(args.cache, args.model, args.provider, reasoning=args.reasoning)
        pairs = [p for p in args.pairs.split(",") if p.strip()]
        annotations: list[dict] = []
        print(f"== annotation of {qid} with {llm.model}")
        try:
            for p in pairs:
                la, lb = p.split("-")
                if la not in res["languages"] or lb not in res["languages"]:
                    print(f"  {p}: language missing, skipped")
                    continue
                for a, b in ((la, lb), (lb, la)):
                    ann = golden.annotate_direction(llm, res, a, b)
                    annotations.extend(ann)
                    n_link = sum(1 for x in ann if x["b_id"] is not None)
                    n_con = sum(1 for x in ann if x["relation"] == "contradiction")
                    print(f"  {a}->{b}: {len(ann)} facts, {n_link} with a counterpart, {n_con} contrasts")
        except LLMError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        d = out / qid
        d.mkdir(parents=True, exist_ok=True)
        golden.dump_jsonl(d / "annotations.jsonl", annotations)
        golden.write_review(d / "review.tsv", res, annotations)
        sc = golden.score(res, annotations)
        (d / "scores.txt").write_text(golden.format_scores(sc) + "\n", encoding="utf-8")
        print()
        print(golden.format_scores(sc))
        print(f"\n{llm.summary()}")
        return 0
    if args.action == "score":
        allsc: dict[str, dict] = {}
        for d in sorted(out.iterdir()):
            src = data / d.name / "incipit.json"
            ann = d / "annotations.jsonl"
            if not (src.exists() and ann.exists()):
                continue
            res = json.loads(src.read_text(encoding="utf-8"))
            annotations = golden.load_jsonl(ann)
            sc = golden.score(res, annotations)
            print(f"== {d.name}")
            print(golden.format_scores(sc))
            # Scores follow the pipeline: they are rewritten at every measurement. The
            # review file is regenerated only as long as no row has been filled in by hand.
            rev = d / "review.tsv"
            rows = golden.read_human(rev) if rev.exists() else []
            if rows:
                print(f"  human review: {golden.human_agreement(rows)}")
            if Path(args.data) == out / "runs":   # the files in golden/ describe the published runs, not the experiments
                (d / "scores.txt").write_text(golden.format_scores(sc) + "\n", encoding="utf-8")
                if not rows:
                    golden.write_review(rev, res, annotations)
            print()
            for k, c in sc["per_direction"].items():
                if k != "TOTAL":
                    allsc.setdefault(k, {})
                    for kk, v in c.items():
                        allsc[k][kk] = allsc[k].get(kk, 0) + v
        tot: dict[str, int] = {}
        for c in allsc.values():
            for kk, v in c.items():
                tot[kk] = tot.get(kk, 0) + v
        allsc["TOTAL"] = tot
        print("== all articles")
        print(golden.format_scores({"per_direction": allsc, "confusion": {}}))
        return 0
    return 2


def main(argv: list[str] | None = None) -> int:
    # Windows console in cp1252: non-Latin titles must print anyway.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="caleidowiki", description=__doc__)
    parser.add_argument("--cache", default=str(DEFAULT_CACHE), help="SQLite cache file")
    sub = parser.add_subparsers(dest="cmd", required=True)
    lang_help = f"language of the report interface: {', '.join(UI_LANGS)} (default from CALEIDOWIKI_LANG, else en)"

    f = sub.add_parser("fetch", help="download the current wikitext of an article in several languages")
    f.add_argument("ref", help="Wikidata id (Q34981), language:title (it:Isaac_Asimov) or Wikipedia URL")
    f.add_argument("--langs", default=DEFAULT_LANGS, help=f"comma-separated languages (default {DEFAULT_LANGS})")
    f.add_argument("--out", help="folder for the .wiki files and the manifest (optional)")
    f.set_defaults(func=cmd_fetch)

    s = sub.add_parser("structure", help="layer 0: sections, sizes, links and alignment across languages")
    s.add_argument("ref", help="as for fetch")
    s.add_argument("--langs", default=DEFAULT_LANGS)
    s.add_argument("--pivot", default="en", help="language shown on the left in the printed alignments (default en); "
                   "the JSON contains all language pairs")
    s.add_argument("--depth", type=int, default=2, help="deepest section level printed (default 2)")
    s.add_argument("--threshold", type=float, default=0.4, help="minimum score for a pair")
    s.add_argument("--alignment-db", default=os.environ.get("CALEIDOWIKI_ALIGNMENT_DB", "data/section_alignment/alignment.sqlite"),
                   help="reduced Wikimedia Section Alignment dataset (see tools/)")
    s.add_argument("--no-embed", action="store_true", help="do not use LaBSE similarity of section titles")
    s.add_argument("--no-content", action="store_true", help="do not use LaBSE similarity of section contents")
    s.add_argument("--out", help="folder for structure.json")
    s.set_defaults(func=cmd_structure)

    i = sub.add_parser("incipit", help="layer 1: facts of the lead sections compared across languages (uses a model)")
    i.add_argument("ref", help="as for fetch")
    i.add_argument("--langs", default=DEFAULT_LANGS)
    i.add_argument("--pivot", default="en", help="language whose facts name the groups (default en)")
    i.add_argument("--model", default=os.environ.get("CALEIDOWIKI_MODEL", "claude-haiku-5-5"),
                   help="model (default claude-haiku-5-5; with OpenRouter also ids such as qwen/qwen3.5-9b)")
    i.add_argument("--judge-model", help="different model for the pair judgement only (extraction stays with --model)")
    i.add_argument("--judge-batch", type=int, default=40, help="facts per judgement request (default 40)")
    i.add_argument("--no-verify", action="store_true", help="skip the second check of the contradictions against the original sentences")
    i.add_argument("--judge-mode", choices=["best", "pairwise"], default="pairwise",
                   help="pairwise (default): the judge assesses every candidate; best: it picks one per fact")
    i.add_argument("--workers", type=int, default=6, help="parallel requests to the model (default 6)")
    i.add_argument("--judge-max-tokens", type=int, default=8000,
                   help="output limit of the judgement (default 8000; reasoning models need more)")
    i.add_argument("--provider", choices=["openrouter", "anthropic"], default=os.environ.get("CALEIDOWIKI_PROVIDER"),
                   help="default: openrouter if OPENROUTER_API_KEY is set, otherwise anthropic (ANTHROPIC_API_KEY)")
    i.add_argument("--k", type=int, default=3, help="candidates per fact in retrieval (default 3)")
    i.add_argument("--min-sim", type=float, default=0.35, help="minimum cosine similarity for a candidate (default 0.35)")
    i.add_argument("--max-usd", type=float, default=0.3, help="spending cap for the run, in US dollars (default 0.30)")
    i.add_argument("--out", help="folder for incipit.json and incipit.txt")
    i.set_defaults(func=cmd_incipit)

    b = sub.add_parser("body", help="layer 2: the article body, by sections aligned with the pivot (uses a model)")
    b.add_argument("ref", help="as for fetch")
    b.add_argument("--langs", default=DEFAULT_LANGS)
    b.add_argument("--pivot", default="en", help="language the others are compared with (default en)")
    b.add_argument("--model", default=os.environ.get("CALEIDOWIKI_MODEL", "claude-haiku-5-5"))
    b.add_argument("--provider", choices=["openrouter", "anthropic"], default=os.environ.get("CALEIDOWIKI_PROVIDER"))
    b.add_argument("--max-usd", type=float, default=0.5,
                   help="spending cap for the run, in US dollars (default 0.50); responses stay in the cache")
    b.add_argument("--threshold", type=float, default=0.4, help="minimum score for a pair of sections")
    b.add_argument("--k", type=int, default=3)
    b.add_argument("--min-sim", type=float, default=0.35)
    b.add_argument("--workers", type=int, default=6, help="parallel requests to the model (default 6)")
    b.add_argument("--no-verify", action="store_true", help="skip the second check of the contradictions against the original sentences")
    b.add_argument("--judge-mode", choices=["best", "pairwise"], default="pairwise",
                   help="pairwise (default): the judge assesses every candidate; best: it picks one per fact")
    b.add_argument("--alignment-db", default=os.environ.get("CALEIDOWIKI_ALIGNMENT_DB", "data/section_alignment/alignment.sqlite"))
    b.add_argument("--out", help="folder for body.json and body.txt")
    b.set_defaults(func=cmd_body)

    q = sub.add_parser("group", help="one question for each group of contrasts that ask the same thing (uses a model)")
    q.add_argument("ref", help="as for fetch")
    q.add_argument("--model", default=os.environ.get("CALEIDOWIKI_MODEL", "claude-haiku-5-5"))
    q.add_argument("--provider", choices=["openrouter", "anthropic"], default=os.environ.get("CALEIDOWIKI_PROVIDER"))
    q.add_argument("--max-usd", type=float, default=0.05, help="spending cap for the run, in US dollars (default 0.05)")
    q.add_argument("--out", default="data", help="folder of the analyses: reads incipit.json and body.json, writes questions.json (default data)")
    q.set_defaults(func=cmd_group)

    t = sub.add_parser("tables", help="tables compared cell by cell with the pivot (no model)")
    t.add_argument("ref", help="as for fetch")
    t.add_argument("--langs", default=DEFAULT_LANGS)
    t.add_argument("--pivot", default="en")
    t.add_argument("--out", help="folder for tables.json and tables.txt")
    t.set_defaults(func=cmd_tables)

    h = sub.add_parser("history", help="layer 3: edit history of an article in one language, grouped into interventions")
    h.add_argument("ref", help="as for fetch")
    h.add_argument("--lang", default="it", help="language of the article (default it)")
    h.add_argument("--since", help="start date, YYYY-MM-DD (default: from the beginning)")
    h.add_argument("--until", help="end date, YYYY-MM-DD (default: today)")
    h.add_argument("--window-hours", type=float, default=36.0,
                   help="edits closer than this form a single intervention (default 36)")
    h.add_argument("--top", type=int, default=5, help="how many interventions to analyse in detail (default 5)")
    h.add_argument("--min-bytes", type=int, default=200,
                   help="minimum net change or churn, in bytes, for the detailed analysis (default 200)")
    h.add_argument("--judge", action="store_true", help="label rewritten sentences with a model (made vaguer, contradicts…)")
    h.add_argument("--model", default=os.environ.get("CALEIDOWIKI_MODEL", "claude-haiku-5-5"))
    h.add_argument("--provider", choices=["openrouter", "anthropic"], default=os.environ.get("CALEIDOWIKI_PROVIDER"))
    h.add_argument("--max-usd", type=float, default=0.2, help="spending cap for the judgement (default 0.20)")
    h.add_argument("--out", help="folder for history.<language>.json and .txt")
    h.set_defaults(func=cmd_history)

    r = sub.add_parser("report", help="layer 4: static HTML pages from the data of the other layers")
    r.add_argument("ref", nargs="*", help="articles to include (default: all those in --data)")
    r.add_argument("--data", default="data", help="folder with the JSON files of the layers (default data)")
    r.add_argument("--out", default="site", help="site folder (default site)")
    r.add_argument("--lang", choices=UI_LANGS, default=default_lang(), help=lang_help)
    r.set_defaults(func=cmd_report)

    a = sub.add_parser("run", help="the whole chain on one article: structure, tables, works, lead, body, history, report")
    a.add_argument("ref", help="as for fetch")
    a.add_argument("--langs", default=DEFAULT_LANGS)
    a.add_argument("--pivot", default="en")
    a.add_argument("--max-usd", type=float, default=0.5, help="spending cap of the whole analysis: lead, body and edit history (default 0.50)")
    a.add_argument("--record-spend", action="store_true",
                   help="add the spending to the ledger of the web page (web_spend.jsonl in --out), "
                        "so that it counts towards its daily and monthly caps")
    a.add_argument("--no-model", action="store_true", help="only the layers without a model")
    a.add_argument("--replace", action="store_true",
                   help="replace the analysis already in --out even if the new one covers less (default: keep the richer one)")
    a.add_argument("--history-langs", default="it,en", help="languages whose edit history is analysed (default it,en)")
    a.add_argument("--since", help="start of the edit history, YYYY-MM-DD (default: two years ago)")
    a.add_argument("--workers", type=int, default=6)
    a.add_argument("--out", default="data")
    a.add_argument("--site", default="site")
    a.add_argument("--lang", choices=UI_LANGS, default=default_lang(), help=lang_help)
    a.set_defaults(func=cmd_run)

    v = sub.add_parser("serve", help="local web page: paste the link of an article and read the report")
    v.add_argument("--host", default="127.0.0.1", help="listening address (default 127.0.0.1: this computer only)")
    v.add_argument("--port", type=int, default=8765)
    # Unset options fall back to the CALEIDOWIKI_* environment variables (see cmd_serve).
    v.add_argument("--data", help="data folder (default data, or CALEIDOWIKI_DATA)")
    v.add_argument("--site", help="site folder (default site, or CALEIDOWIKI_SITE)")
    v.add_argument("--max-usd", type=float, help="spending cap for each analysis (default 0.50, or CALEIDOWIKI_MAX_USD)")
    v.add_argument("--daily-usd", type=float, help="spending cap per UTC day (default 3, or CALEIDOWIKI_DAILY_USD)")
    v.add_argument("--monthly-usd", type=float,
                   help="spending cap per UTC calendar month (default none, or CALEIDOWIKI_MONTHLY_USD); "
                        "once reached, the page is read-only until the 1st of the next month")
    v.add_argument("--max-queue", type=int, help="analyses queued or running at most (default 5, or CALEIDOWIKI_MAX_QUEUE)")
    v.add_argument("--min-interval", type=float,
                   help="minimum seconds between two accepted submissions (default 0, or CALEIDOWIKI_MIN_INTERVAL)")
    v.add_argument("--allowed-hosts",
                   help="comma-separated host names accepted in the Host header "
                        "(default localhost,127.0.0.1,[::1], or CALEIDOWIKI_ALLOWED_HOSTS)")
    v.add_argument("--no-stop", action="store_true",
                   help="hide the stop button and refuse requests to stop an analysis (or CALEIDOWIKI_ALLOW_STOP=0)")
    v.add_argument("--open", action="store_true", help="open the page in the browser")
    v.add_argument("--lang", choices=UI_LANGS, default=default_lang(), help=lang_help.replace("report", "page and report"))
    v.set_defaults(func=cmd_serve)

    w = sub.add_parser("works", help="lists of works compared by title and year (no model)")
    w.add_argument("ref", help="as for fetch")
    w.add_argument("--langs", default=DEFAULT_LANGS)
    w.add_argument("--pivot", default="en")
    w.add_argument("--out", help="folder for works.json and works.txt")
    w.set_defaults(func=cmd_works)

    g = sub.add_parser("golden", help="golden set: reference annotation (by a stronger model) and scores of layer 1")
    g.add_argument("action", choices=["annotate", "score", "sample", "human", "inject", "flags"])
    g.add_argument("ref", nargs="?", help="article to annotate (annotate) or filled-in file (human, flags)")
    g.add_argument("--sample-size", type=int, default=70, help="rows in the sample for human review (sample)")
    g.add_argument("--sample-langs", default="it,en,es", help="languages allowed in the sample ('' for all)")
    g.add_argument("--pipeline-model", default=os.environ.get("CALEIDOWIKI_MODEL", "claude-haiku-5-5"),
                   help="model of the pipeline under test (inject)")
    g.add_argument("--max-usd", type=float, default=1.0, help="spending cap in US dollars (inject, default 1)")
    g.add_argument("--per-kind", type=int, default=3, help="contradictions and perspectives per article in the sheet (flags)")
    g.add_argument("--split", default="", help="only the 'dev' or 'test' articles (inject)")
    g.add_argument("--save-base", help="folder where the base incipit.json files with the current judge are saved (inject)")
    g.add_argument("--tag", default="", help="suffix of the result files (inject), to compare versions")
    g.add_argument("--keep", help="partly filled-in sheet: keeps its rows and labels (sample)")
    g.add_argument("--pairs", default=",".join(__import__("caleidowiki.golden", fromlist=["DEFAULT_PAIRS"]).DEFAULT_PAIRS),
                   help="language pairs, both directions (default en-it,en-de,en-ru,it-es)")
    g.add_argument("--model", default=os.environ.get("CALEIDOWIKI_GOLDEN_MODEL", "claude-opus-5-5"))
    g.add_argument("--provider", choices=["openrouter", "anthropic"], default=os.environ.get("CALEIDOWIKI_PROVIDER"))
    g.add_argument("--reasoning", default="medium", help="reasoning effort via OpenRouter (low/medium/high, '' for none)")
    g.add_argument("--data", default="data", help="folder with incipit.json (default data)")
    g.add_argument("--golden", default="golden", help="annotations folder (default golden)")
    g.set_defaults(func=cmd_golden)

    args = parser.parse_args(argv)
    if getattr(args, "reasoning", None) == "":
        args.reasoning = None
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
