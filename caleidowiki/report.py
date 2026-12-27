"""Layer 4: the report on one article, as a static HTML page.

Three levels, from the same data (see docs/DESIGN.md, "The report"):
A. reading (structure, contrasts, perspectives, what only one language has,
change over time, what the tool has not verified); B. dossier (every fact with
the original quotation and the link to the revision); C. data (the JSON files
produced by the layers). This version composes level A from the data, with no
narrative written by a model: only "it says / en says", never verbs that judge
the merits.

The page is a single file with no external resources and no scripts: it opens
from disk, can be published anywhere, and prints. Every quotation links to the
exact Wikipedia revision, with the text fragment highlighted where the browser
supports it.

The interface text is in English or Italian (`lang`), through `i18n`; text
quoted from Wikipedia always stays in its original language.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
from datetime import date
from pathlib import Path
from urllib.parse import quote

from .history import mask_history
from .i18n import LANG_NAMES, count, fmt_int, label, lang_name, norm, t
from .publish import compared_pairs
from .questions import merged

__all__ = ["CSS", "LANG_NAMES", "build_page", "build_site", "e", "index_page", "lname", "rev_link"]

CSS = """
:root{--bg:#fbfaf7;--surface:#fff;--ink:#1c1b19;--muted:#6b665e;--line:#e2ddd3;--accent:#8a3b12;--accent-soft:#f6ebe2;
--ok:#2f6b3a;--warn:#9a6a00;--chip:#efeae0;--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
@media (prefers-color-scheme:dark){:root{--bg:#161513;--surface:#1f1e1b;--ink:#ece8df;--muted:#a39d91;--line:#35322c;
--accent:#e0a37a;--accent-soft:#2c231c;--ok:#8fca98;--warn:#e0bd6a;--chip:#2a2824}}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 Georgia,"Iowan Old Style","Times New Roman",serif}
main{max-width:980px;margin:0 auto;padding:24px 16px 80px}
h1{font-size:2rem;line-height:1.15;margin:.2em 0 .1em;text-wrap:balance}
h2{font-size:1.35rem;margin:2.2em 0 .4em;padding-top:.8em;border-top:1px solid var(--line)}
h3{font-size:1.05rem;margin:1.4em 0 .3em}
p{margin:.5em 0}
a{color:var(--accent)}
.kicker,.meta,nav,th,.chip,.num,.small,summary,.tag{font-family:system-ui,-apple-system,"Segoe UI",sans-serif}
.kicker{font-size:.78rem;letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
.meta{color:var(--muted);font-size:.9rem}
nav{display:flex;flex-wrap:wrap;gap:6px 14px;margin:14px 0 6px;font-size:.9rem}
.small{font-size:.86rem;color:var(--muted)}
.lede{font-size:1.08rem;max-width:68ch}
.wrap{overflow-x:auto;margin:.6em 0}
table{border-collapse:collapse;width:100%;font-size:.93rem}
th,td{text-align:left;padding:6px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:.78rem;letter-spacing:.04em;text-transform:uppercase;color:var(--muted);font-weight:600;white-space:nowrap}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.bar{display:inline-block;height:8px;background:var(--accent);border-radius:2px;vertical-align:middle;opacity:.75}
.chip{display:inline-block;background:var(--chip);border-radius:999px;padding:1px 8px;font-size:.76rem;margin:0 3px 3px 0;white-space:nowrap}
.tag{display:inline-block;font-size:.72rem;letter-spacing:.04em;text-transform:uppercase;color:var(--accent);
border:1px solid var(--accent);border-radius:3px;padding:0 5px;margin-right:6px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:6px;padding:12px 14px;margin:10px 0}
.card h3{margin:.1em 0 .4em}
.val{font-weight:700}
b.chg{font-weight:700}
.open,.rest{font-size:.92rem;color:var(--accent);cursor:pointer}
.rest{margin:14px 0 4px}
.more{border-top:1px solid var(--line);margin-top:10px;padding-top:4px}
blockquote{margin:.25em 0 .6em;padding:.1em 0 .1em .8em;border-left:3px solid var(--line);color:var(--ink);font-size:.95rem}
blockquote a{font-family:system-ui,sans-serif;font-size:.78rem;white-space:nowrap}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:10px}
details{margin:.4em 0}
summary{cursor:pointer;font-size:.92rem;color:var(--accent)}
ul{padding-left:1.2em;margin:.4em 0}
li{margin:.2em 0}
.note{background:var(--accent-soft);border-radius:6px;padding:10px 14px;margin:14px 0;font-size:.95rem}
code{font-family:var(--mono);font-size:.86em}
.old{color:var(--muted)} .arrow{color:var(--accent);font-family:system-ui,sans-serif}
footer{margin-top:48px;padding-top:14px;border-top:1px solid var(--line)}
@media print{body{background:#fff}nav,details>summary{display:none}details{display:block}}
"""


def e(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def lname(code: str, lang: str = "en") -> str:
    """Name of a Wikipedia language edition in the interface language `lang`."""
    return lang_name(code, lang)


def rev_link(lang: str, revid, text: str | None = None) -> str:
    """Link to the revision, with the text fragment highlighted where possible."""
    url = f"https://{lang}.wikipedia.org/w/index.php?oldid={revid}"
    if text:
        words = text.replace("\n", " ").split()
        frag = " ".join(words[:7])
        if len(frag) > 8:
            url += "#:~:text=" + quote(frag, safe="")
    return url


def _load(d: Path, name: str):
    p = d / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _diff_marks(old: str, new: str) -> tuple[str, str]:
    """The two sentences with the words that change from one to the other in
    bold: the reader sees at once what differs, without comparing by eye."""
    import difflib
    a, b = re.findall(r"\s+|[^\s]+", old), re.findall(r"\s+|[^\s]+", new)
    oa, ob = [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        ta, tb = "".join(a[i1:i2]), "".join(b[j1:j2])
        if op == "equal":
            oa.append(e(ta)); ob.append(e(tb))
        else:
            oa.append(f"<b class=\"chg\">{e(ta)}</b>" if ta.strip() else e(ta))
            ob.append(f"<b class=\"chg\">{e(tb)}</b>" if tb.strip() else e(tb))
    return "".join(oa), "".join(ob)


def _mark_numbers(text: str, value) -> str:
    """The sentence (already made HTML-safe) with the numbers of the
    contrasting value in bold: the sentence is in its original language, the
    numbers are not."""
    nums = sorted({n for n in re.findall(r"\d[\d.,\s]*\d|\d", str(value or "")) if n.strip()}, key=len, reverse=True)
    out = e(text)
    for n in nums:
        out = re.sub(rf"(?<![\w>])({re.escape(e(n.strip()))})(?![\w<])", r'<b class="chg">\1</b>', out, count=3)
    return out


def _quote(lang: str, revid, text: str, limit: int = 420, value=None, ui: str = "en") -> str:
    q = text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " …"
    return (f"<blockquote lang=\"{e(lang)}\">{_mark_numbers(q, value)} <a href=\"{e(rev_link(lang, revid, text))}\">"
            f"{t('rev_cite', ui, lang=e(lang), revid=e(revid))}</a></blockquote>")


def _lang_attr(value, lang: str, ui: str) -> str:
    """` lang="xx"` for a section name quoted from the article; nothing for a name the tool itself gave."""
    return "" if label(value, ui) != value or value in ("(lead)",) else f" lang=\"{e(lang)}\""


def _actors(actors: dict, ui: str, limit: int | None = None) -> str:
    items = list(actors.items())[:limit] if limit else list(actors.items())
    return ", ".join(f"{label(a, ui)} ({n})" for a, n in items)


ISSUES_URL = "https://github.com/Flame88-pro/caleidowiki-project/issues/new"
MAX_VALUES = 3      # distinct values shown for one language on a card


def issue_link(ui: str, qid: str, title: str, revids: dict, version: str, kind: str = "", lines: list[str] | None = None) -> str:
    """Link that opens a GitHub issue already filled in: nothing is stored on
    this site, and whoever reports uses their own account. `lines` identify the
    card; without them the report is about something missing from the page."""
    langs = list(revids) if lines is None else [l for l in revids if any(x.startswith(f"{l}:") for x in lines)]
    body = [t("issue.what_card" if lines is not None else "issue.what_missing", ui), "", t("issue.where", ui),
            "", "---", f"{qid} {title}", kind, *(lines or []),
            "revisions: " + ", ".join(f"{l} {revids[l]}" for l in langs), version]
    key = hashlib.sha256("|".join([kind, *(lines or [])]).encode("utf-8")).hexdigest()[:8]
    head = f"[{qid}] {title}: " + (f"{kind} {key}" if lines is not None else t("issue.missing", ui))
    url = ISSUES_URL + "?title=" + quote(head[:120], safe="") + "&body=" + quote("\n".join(x for x in body if x is not None)[:1500], safe="")
    label_key = "issue.report" if lines is not None else "issue.report_missing"
    return f"<p class=\"small report\"><a rel=\"nofollow\" href=\"{e(url)}\">{e(t(label_key, ui))}</a></p>"


def _version(res: dict | None) -> str:
    p = (res or {}).get("params", {})
    return (f"CaleidoWiki {p.get('version', '0.0.1')}, judge {p.get('judge_model', '?')} ({p.get('judge_mode', 'best')}"
            f"{', verified' if p.get('verified') else ''})")


def _adds_nothing(longer: str, shorter: str) -> bool:
    """"to 9 November" repeats "9 November"; "19 November" and "9 to 12 November" do not.
    A long value with no figures is repeated also by a sentence that contains it."""
    shorter = shorter.rstrip(". ")
    return (re.search(rf"(?<!\w){re.escape(shorter)}(?!\w)", longer) is not None
            and re.findall(r"\d+", longer) == re.findall(r"\d+", shorter) and (len(shorter) > 12 or re.search(r"\d", shorter) is not None))


def _values(tp: dict, lv: dict) -> dict[str, list[str]]:
    """Every distinct value a language gives, the shortest first, by the
    sentence it comes from: values of one sentence share its quotation."""
    by_quote: dict[str, list[str]] = {}
    kept: list[str] = []
    for v in sorted(lv["values"], key=lambda v: len(str(v["value"]))):
        val = str(v["value"])
        if len(kept) < MAX_VALUES and not any(_adds_nothing(val, k) for k in kept):
            kept.append(val)
            by_quote.setdefault(v["quote"], []).append(val)
    return by_quote


def _contrast(tp: dict, revids: dict[str, int], source: str, ui: str, report_card) -> str:
    """One contrast in full: the sentences of each language, the reason of the doubt, the link to report an error."""
    rows = [f"<div><span class=\"chip\">{e(lv['lang'])}</span> <span class=\"val\">{e(' / '.join(vs))}</span>"
            f"{_quote(lv['lang'], revids.get(lv['lang']), text, value=' '.join(vs), ui=ui)}</div>"
            for lv in tp["languages"] for text, vs in _values(tp, lv).items()]
    return (f"<p class=\"small\">{e(source)} · {e(tp['label'])}</p>{''.join(rows)}"
            + (f"<p class=\"small\">{t('s2.why', ui)} {e('; '.join(tp['doubts'][:2]))}</p>" if tp.get("doubts") else "")
            + report_card(tp["field"], [f"{lv['lang']}: {str(lv['values'][0]['value'])[:80]}" for lv in tp["languages"]]))


def _question_cards(qs: list[dict], ui: str, revids: dict[str, dict], reporters: dict) -> list[str]:
    """One card for each question: what the problem is, the sentences, then the
    other contrasts on the same question. The box "read the sentences" serves
    the views where the card is shown closed (see _view_css)."""
    src = {"lead": t("src.lead", ui), "body": t("src.body_full", ui)}
    out = []
    for n, q in enumerate(qs):
        name, tp = q["main"]
        head = q.get(ui) or q.get("en")
        full = lambda k, x: _contrast(x, revids[k], src[k], ui, reporters[k])       # noqa: E731
        more = "".join(f"<div class=\"more\">{full(k, x)}</div>" for k, x in q["more"])
        tells = "".join(f"<p>{e(x.get(ui) or x.get('en'))}</p>" for x in q["tells"])
        chips = "".join(f"<span class=\"chip\">{e(l)}</span>" for l in q["between"])
        out.append(f"<div class=\"card q {' '.join('l-' + e(l) for l in q['between'])}\"><h3>"
                   + (e(head) if head else f"<span class=\"tag\">{e(label(tp['field'], ui))}</span>{e(tp['label'])}") + f"</h3>{tells}<p>{chips}</p>"
                   f"<label class=\"open\"><input type=\"checkbox\"> {t('s2.sentences', ui)}</label><div class=\"full\">{full(name, tp)}"
                   + (f"<details><summary>{t('s2.same_question', ui, n=len(q['more']))}</summary>{more}</details>" if more else "")
                   + "</div></div>")
    return out


def _view_css(langs: list[str]) -> str:
    """The choice of a language works without scripts: a radio button for each
    view, and rules that follow the one selected. With a language, its cards
    come first and open; the others wait, closed, under a box to tick. A
    browser that does not know :has() shows every card."""
    on = lambda l: f".pick:has(#v-{l}:checked)"      # noqa: E731
    rules = [".cards{display:flex;flex-direction:column}.views label{display:inline-block;margin:0 14px 6px 0;white-space:nowrap}.open,.rest{display:none}",
             f"{on('all')} .open{{display:block}}{on('all')} .q:not(:has(.open input:checked)) .full{{display:none}}"]
    for l in langs:
        other = f"{on(l)} .q:not(.l-{l})"
        rules.append(f"{on(l)} .rest-{l}{{display:block;order:1}}{other}{{order:2}}{other} .open{{display:block}}{other}:not(:has(.open input:checked)) .full{{display:none}}"
                     f".pick:has(#v-{l}:checked):not(:has(.rest-{l} input:checked)) .q:not(.l-{l}){{display:none}}{on(l)} .only-all{{display:none}}")
    return "".join(rules)


def _choice(qs: list[dict], drawn: list[str], langs: list[str], ui: str, aside: str) -> str:
    """The contrasts with, on top, the language to look at them from."""
    n = {l: sum(l in q["between"] for q in qs) for l in langs}
    langs = [l for l in langs if n[l]]
    first = ui if ui in langs else "en" if "en" in langs else "all"
    radio = lambda v, text: f"<label><input type=\"radio\" name=\"view\" id=\"v-{v}\"{' checked' if v == first else ''}> {text}</label>"       # noqa: E731
    rest = "".join(f"<label class=\"rest rest-{e(l)}\"><input type=\"checkbox\"> {t('s2.rest', ui, n=len(qs) - n[l])}</label>" for l in langs if n[l] < len(qs))
    return (f"<style>{_view_css(langs)}</style><div class=\"pick\"><div class=\"note\"><b>{t('s2.view', ui)}</b><div class=\"views\">"
            + "".join(radio(e(l), f"{e(lname(l, ui))} ({n[l]})") for l in langs) + radio("all", f"<b>{t('s2.view_all', ui)}</b> ({len(qs)})")
            + f"</div><p class=\"small\">{t('s2.view_one_note', ui)}</p><p class=\"small\">{t('s2.view_all_note', ui)}</p></div>"
            f"<div class=\"cards\">{rest}{''.join(drawn)}</div>" + (f"<div class=\"only-all\">{aside}</div>" if aside else "") + "</div>")


SOURCE_URL = "https://github.com/Flame88-pro/caleidowiki-project"


def source_link(ui: str) -> str:
    """Link to the source of the program, shown in every footer next to the
    licence note (AGPL-3.0, section 13)."""
    return f" <a href=\"{e(SOURCE_URL)}\">{e(t('web.source', ui))}</a>"


def build_page(qid: str, d: Path, lang: str = "en") -> tuple[str, dict]:
    page, _, stats = build_pages(qid, d, lang)
    return page, stats


def build_pages(qid: str, d: Path, lang: str = "en") -> tuple[str, str | None, dict]:
    """The report, the list of the doubts it leaves out (None if there are none), the figures for the index."""
    ui = norm(lang)
    st, inc, body, tabs = _load(d, "structure.json"), _load(d, "incipit.json"), _load(d, "body.json"), _load(d, "tables.json")
    hist = {p.name.split(".")[1]: mask_history(json.loads(p.read_text(encoding="utf-8"))) for p in sorted(d.glob("history.*.json"))}
    pivot = (st or {}).get("pivot") or (body or {}).get("pivot") or "en"
    langs_info = (st or {}).get("languages") or (inc or {}).get("languages") or {}
    langs = list(langs_info)
    revids = {l: v.get("revid") for l, v in langs_info.items()}
    # Each layer quotes the revision it read, which may not be the latest one in structure.json.
    irev = {l: v.get("revid") for l, v in (inc or {}).get("languages", {}).items()}
    brev = {l: v.get("revid") for l, v in (body or {}).get("languages", {}).items()}
    title = (langs_info.get(pivot) or next(iter(langs_info.values()), {})).get("title", qid)
    titles = " · ".join(f"<a href=\"{e(rev_link(l, revids[l]))}\" lang=\"{e(l)}\">{e(l)}: {e(v.get('title', ''))}</a>"
                        for l, v in langs_info.items())

    def q(s) -> str:   # a quoted name (section, label) with the quotation marks of the interface language
        return t("quote", ui, s=s)

    S: list[str] = []
    stats = {"qid": qid, "title": title, "langs": len(langs), "contrasts": 0, "perspectives": 0, "interventions": 0,
             "body_pairs": compared_pairs(body) + (body.get("whole") or {}).get("relations", 0) if body else None}

    def reporter(res, rv):
        return lambda kind, lines: issue_link(ui, qid, title, rv, _version(res), kind, lines)

    brief: list[str] = []   # "In brief": sentences composed from the data, at the top of the page
    if st:
        sizes = sorted(((v["chars"], l) for l, v in st["languages"].items()), reverse=True)
        if len(sizes) > 1 and sizes[-1][0]:
            brief.append(t("brief.sizes", ui, big_lang=lname(sizes[0][1], ui), big=fmt_int(sizes[0][0], ui),
                           small_lang=lname(sizes[-1][1], ui), small=fmt_int(sizes[-1][0], ui),
                           ratio=f"{sizes[0][0] / sizes[-1][0]:.0f}"))

    # --- 1. Structure ------------------------------------------------------
    if st:
        mx = max((v["chars"] for v in st["languages"].values()), default=1)
        rows = []
        for l, v in st["languages"].items():
            secs = v["sections"]
            l2 = sum(1 for s in secs if s["level"] == 2)
            rows.append(f"<tr><td><span class=\"chip\">{e(l)}</span> <a href=\"{e(rev_link(l, v['revid']))}\" lang=\"{e(l)}\">{e(v['title'])}</a></td>"
                        f"<td class=\"num\">{fmt_int(v['chars'], ui)}</td><td><span class=\"bar\" style=\"width:{max(2, round(140 * v['chars'] / mx))}px\"></span></td>"
                        f"<td class=\"num\">{fmt_int(l2, ui)}</td><td class=\"num\">{fmt_int(sum(s['refs'] for s in secs), ui)}</td>"
                        f"<td class=\"num\">{fmt_int(sum(s['tables'] for s in secs), ui)}</td>"
                        f"<td class=\"num\">{fmt_int(sum(s['images'] for s in secs), ui)}</td>"
                        f"<td class=\"small\">{e(v['timestamp'][:10])}</td></tr>")
        S.append(f"<h2 id=\"structure\">{t('s1.title', ui)}</h2><p class=\"small\">{t('s1.note', ui)}</p>"
                 f"<div class=\"wrap\"><table><tr><th>{t('th.language', ui)}</th><th class=\"num\">{t('th.chars', ui)}</th><th></th>"
                 f"<th class=\"num\">{t('th.sections', ui)}</th><th class=\"num\">{t('th.refs', ui)}</th>"
                 f"<th class=\"num\">{t('th.tables', ui)}</th><th class=\"num\">{t('th.images', ui)}</th>"
                 f"<th>{t('th.revdate', ui)}</th></tr>" + "".join(rows) + "</table></div>")
        if st.get("missing"):
            S.append(f"<p class=\"small\">{e(t('s1.missing', ui, langs=', '.join(st['missing'])))}</p>")
        om = []
        for key, al in st["alignments"].items():
            a, b = key.split("-")
            if pivot not in (a, b):
                continue
            other = b if a == pivot else a
            only_p, only_o = al.get(f"only_{pivot}", []), al.get(f"only_{other}", [])
            from .align import is_service
            only_p = [x for x in only_p if not is_service(pivot, x)]
            only_o = [x for x in only_o if not is_service(other, x)]
            om.append(f"<details><summary>{t('s1.align', ui, a=e(pivot), b=e(other), pairs=count(len(al['pairs']), 'section', ui), only_a=len(only_p), only_b=len(only_o))}"
                      f"</summary><div class=\"cols\"><div><p class=\"small\">{t('s1.only_in', ui, lang=e(lname(pivot, ui)))}</p>"
                      f"<ul lang=\"{e(pivot)}\">" + "".join(f"<li>{e(x)}</li>" for x in only_p)
                      + f"</ul></div><div><p class=\"small\">{t('s1.only_in', ui, lang=e(lname(other, ui)))}</p><ul>"
                      + "".join(f"<li lang=\"{e(other)}\">{e(x)}</li>" for x in only_o) + "</ul></div></div></details>")
        if om:
            S.append(f"<h3>{t('s1.unmatched', ui, lang=e(lname(pivot, ui)))}</h3>"
                     f"<p class=\"small\">{t('s1.unmatched_note', ui)}</p>" + "".join(om))

    # --- 2. Contrasts ------------------------------------------------------
    cards = merged(_load(d, "questions.json"), inc, body)
    asked, rest = [q for q in cards if not q["doubtful"]], [q for q in cards if q["doubtful"]]
    draw = lambda qs: _question_cards(qs, ui, {"lead": irev, "body": brev}, {"lead": reporter(inc, irev), "body": reporter(body, brev)})     # noqa: E731
    stats["contrasts"], stats["set_aside"] = len(asked), len(rest)
    T: list[str] = []
    for c in (tabs or {}).get("comparisons", []):
        a, b = c["a"], c["b"]
        # stored kinds: "diverso" (different value), "variante" (spelling variant of the same value)
        diff = [(r, x) for r in c["rows"] for x in r["differ"] if x["kind"] in ("diverso", "different")]
        var = [(r, x) for r in c["rows"] for x in r["differ"] if x["kind"] in ("variante", "variant")]
        stats["contrasts"] += len(diff)
        sa = f"{e(lname(a['lang'], ui))} <span lang=\"{e(a['lang'])}\">{q(e(a['section']))}</span>"
        sb = f"{e(lname(b['lang'], ui))} <span lang=\"{e(b['lang'])}\">{q(e(b['section']))}</span>"
        head = (f"<h3>{t('and', ui, a=sa, b=sb)}</h3>"
                f"<p class=\"small\">{t('tab.meta', ui, cols=len(c['columns']), rows=c['matched_rows'])}"
                + (t("tab.transposed", ui) if b.get("transposed") else "")
                + t("tab.cells", ui, agree=c["agreeing_cells"], diff=c["differing_cells"], var=c.get("variant_cells", 0)) + "</p>")
        rows = "".join(f"<tr><td>{e(' | '.join(x for x in r['a_cells'][:3] if x))}</td><td>{e(x['a_label'])} / {e(x['b_label'])}</td>"
                       f"<td class=\"val\">{e(x['a_cell'])}</td><td class=\"val\">{e(x['b_cell'])}</td></tr>" for r, x in diff)
        vrows = "".join(f"<tr><td>{e(' | '.join(y for y in r['a_cells'][:3] if y))}</td><td>{e(x['a_label'])} / {e(x['b_label'])}</td>"
                        f"<td>{e(x['a_cell'])}</td><td>{e(x['b_cell'])}</td></tr>" for r, x in var)
        th = (f"<tr><th>{t('tab.th_row', ui, lang=e(a['lang']))}</th><th>{t('th.column', ui)}</th>"
              f"<th>{e(a['lang'])}</th><th>{e(b['lang'])}</th></tr>")
        T.append("<div class=\"card\">" + head
                 + (f"<div class=\"wrap\"><table>{th}{rows}</table></div>" if rows else f"<p>{t('tab.agree', ui)}</p>")
                 + (f"<details><summary>{t('tab.variants', ui, n=len(var))}</summary><div class=\"wrap\"><table>{th}{vrows}</table></div></details>" if vrows else "")
                 + "</div>")
    W: list[str] = []
    works = _load(d, "works.json")
    if works and works.get("contrasts"):
        wrev = works.get("revids", revids)
        for c in works["contrasts"]:
            stats["contrasts"] += 1
            rows = "".join(f"<tr><td><span class=\"chip\">{e(l['lang'])}</span></td><td class=\"val\">{e(', '.join(l['years']))}</td>"
                           f"<td lang=\"{e(l['lang'])}\">{e(l['line'])} <a class=\"small\" href=\"{e(rev_link(l['lang'], wrev.get(l['lang'])))}\">"
                           f"[{e(l['section'])}]</a></td></tr>" for l in c["languages"])
            W.append(f"<div class=\"card\"><h3><span class=\"tag\">{e(label(c.get('kind', 'opere'), ui))}</span>{e(c['title'])}</h3>"
                     f"<div class=\"wrap\"><table><tr><th>{t('th.language', ui)}</th><th>{t('th.years', ui)}</th>"
                     f"<th>{t('th.list_entry', ui)}</th></tr>{rows}</table></div></div>")
    if asked:
        wide = sorted(asked, key=lambda x: -len(x["languages"]))[:3]
        brief.append(t("brief.contrasts", ui, n=len(asked),
                       items="; ".join(f"{q((x.get(ui) or x.get('en') or x['main'][1]['label'])[:90])} ({t('n_langs', ui, n=len(x['languages']))})" for x in wide)))
    tdiff = sum(c["differing_cells"] for c in (tabs or {}).get("comparisons", []))
    if tdiff:
        brief.append(t("brief.tables", ui, n=tdiff))
    if works and works.get("contrasts"):
        brief.append(t("brief.works", ui, n=len(works["contrasts"]), shared=works["shared_titles"]))
    if cards or T or W:
        S.append(f"<h2 id=\"contrasts\">{t('s2.title', ui)}</h2><p class=\"small\">{t('s2.note', ui)}</p>"
                 f"<div class=\"note\">{t('precision', ui)}</div>")
        aside_link = f"<p><a href=\"{e(qid)}-doubts.html\">{t('s2.doubt_rest', ui, n=len(rest))}</a></p>" if rest else ""
        S.append(_choice(asked, draw(asked), langs or list((body or {}).get("languages", {})), ui, aside_link) if asked else aside_link)
        if T:
            S.append(f"<h3>{t('s2.tables', ui)}</h3><p class=\"small\">{t('s2.tables_note', ui)}</p>" + "".join(T))
        if W:
            S.append(f"<h3>{t('s2.works', ui)}</h3><p class=\"small\">"
                     f"{t('s2.works_note', ui, shared=works['shared_titles'], agree=works['agreeing_titles'])}</p>" + "".join(W))

    # --- 3. Perspective ----------------------------------------------------
    P: list[str] = []
    for src, res in ((t("src.lead", ui), inc), (t("src.body", ui), body)):
        if not res:
            continue
        facts = {l: {f["id"]: f for f in v["facts"]} for l, v in res["languages"].items()}
        rv = {l: v.get("revid") for l, v in res["languages"].items()}
        for r in res["relations"]:
            if r["relation"] != "perspective":
                continue
            fa, fb = facts[r["a_lang"]][r["a_id"]], facts[r["b_lang"]][r["b_id"]]
            P.append(f"<div class=\"card\"><p class=\"small\">{e(src)}</p><div class=\"cols\">"
                     f"<div><span class=\"chip\">{e(r['a_lang'])}</span> {e(fa['fact'])}{_quote(r['a_lang'], rv[r['a_lang']], fa['quote'], ui=ui)}</div>"
                     f"<div><span class=\"chip\">{e(r['b_lang'])}</span> {e(fb['fact'])}{_quote(r['b_lang'], rv[r['b_lang']], fb['quote'], ui=ui)}</div></div>"
                     + reporter(res, rv)("perspective", [f"{r['a_lang']}: {fa['fact'][:120]}", f"{r['b_lang']}: {fb['fact'][:120]}"]) + "</div>")
    stats["perspectives"] = len(P)
    if P:
        S.append(f"<h2 id=\"perspective\">{t('s3.title', ui)}</h2><p class=\"small\">{t('s3.note', ui)}</p>" + "".join(P))

    # --- 4. Shared and rare (lead) -----------------------------------------
    if inc:
        facts = {l: {f["id"]: f for f in v["facts"]} for l, v in inc["languages"].items()}
        n = len(inc["languages"])
        need = min(3, n)
        shared = [c for c in inc["clusters"] if c["n_langs"] >= need]
        rare = [c for c in inc["clusters"] if c["n_langs"] <= 2 and c["n_langs"] < n]
        sh = "".join(f"<tr><td class=\"num\">{c['n_langs']}/{n}</td><td>{e(c['label'])}</td><td>"
                     + "".join(f"<span class=\"chip\">{e(l)}</span>" for l in c["members"]) + "</td></tr>" for c in shared)
        ra = []
        for c in rare:
            l = next(iter(c["members"]))
            f = facts[l][c["members"][l][0]]
            ra.append(f"<li>{''.join(f'<span class=chip>{e(x)}</span>' for x in c['members'])} {e(c['label'])}"
                      f"{_quote(l, irev.get(l), f['quote'], 260, ui=ui)}</li>")
        S.append(f"<h2 id=\"lead\">{t('s4.title', ui)}</h2>"
                 f"<p class=\"small\">{t('s4.note', ui)}</p>"
                 f"<h3>{t('s4.shared', ui, need=need, n=n, k=count(len(shared), 'fact', ui))}</h3><div class=\"wrap\"><table><tr>"
                 f"<th class=\"num\">{t('th.languages', ui)}</th><th>{t('th.fact', ui)}</th><th></th></tr>{sh}</table></div>"
                 f"<details><summary>{t('s4.rare', ui, k=count(len(rare), 'fact', ui))}</summary><ul>{''.join(ra)}</ul></details>")
        if inc.get("hedged"):
            hd = "".join(f"<li><span class=\"chip\">{e(h['lang'])}</span> {e(h['fact'])}{_quote(h['lang'], irev.get(h['lang']), h['quote'], 220, ui=ui)}</li>"
                         for h in inc["hedged"])
            S.append(f"<details><summary>{t('s4.hedged', ui, k=count(len(inc['hedged']), 'fact', ui))}</summary><ul>{hd}</ul></details>")

    # --- 5. Body -----------------------------------------------------------
    if body:
        bl = []
        if body.get("coverage"):
            bl.append(f"<p>{t('s5.coverage', ui, items=', '.join(f'{e(l)} {round(100 * c)}%' for l, c in body['coverage'].items()))}</p>")
        inco = body.get("incomplete")
        if inco:
            bl.append(f"<div class=\"note\">{t('s5.incomplete', ui, n=inco['pairs'])}</div>")
        whole, lists = body.get("whole") or {}, body.get("lists") or {}
        left = whole.get("skipped", 0) + lists.get("skipped", 0)
        if left:
            bl.append(f"<div class=\"note\">{t('s5.whole_incomplete', ui, n=left, tot=whole.get('requests', 0) + lists.get('requests', 0))}</div>")
        if not stats["body_pairs"]:
            bl.append(f"<div class=\"note\">{t('s5.none', ui)}</div>")
        bp = body["pivot"]
        for lb, al in body["aligned"].items():
            rows = "".join(f"<tr><td lang=\"{e(bp)}\">{e(label(s['a_title'], ui))}</td><td lang=\"{e(lb)}\">{e(label(s['b_title'], ui))}</td><td class=\"num\">{s['a_facts']}</td>"
                           f"<td class=\"num\">{s['b_facts']}</td><td class=\"num\">{s['linked_a']}</td><td class=\"num\">{s['contrasts']}</td></tr>"
                           for s in al["pairs"])
            bl.append(f"<details><summary>{t('s5.pairs', ui, a=e(lname(bp, ui)), b=e(lname(lb, ui)), n=count(len(al['pairs']), 'section_pair', ui))}</summary>"
                      f"<div class=\"wrap\"><table><tr><th>{e(bp)}</th><th>{e(lb)}</th><th class=\"num\">{t('th.facts', ui, lang=e(bp))}</th>"
                      f"<th class=\"num\">{t('th.facts', ui, lang=e(lb))}</th><th class=\"num\">{t('th.linked', ui)}</th>"
                      f"<th class=\"num\">{t('th.contrasts', ui)}</th></tr>{rows}</table></div></details>")
        extra = body.get("extra") or []
        if extra:
            rows = "".join(f"<tr><td lang=\"{e(s['a_lang'])}\"><span class=\"chip\">{e(s['a_lang'])}</span> {e(label(s['a_title'], ui))}</td>"
                           f"<td lang=\"{e(s['b_lang'])}\"><span class=\"chip\">{e(s['b_lang'])}</span> {e(label(s['b_title'], ui))}</td>"
                           f"<td class=\"num\">{s['a_facts']}</td><td class=\"num\">{s['b_facts']}</td>"
                           f"<td class=\"num\">{s['linked_a']}</td><td class=\"num\">{s['contrasts']}</td></tr>" for s in extra)
            bl.append(f"<details><summary>{t('s5.extra', ui, pivot=e(lname(bp, ui)), n=count(len(extra), 'section_pair', ui))}</summary>"
                      f"<div class=\"wrap\"><table><tr><th>A</th><th>B</th><th class=\"num\">{t('th.facts', ui, lang='A')}</th>"
                      f"<th class=\"num\">{t('th.facts', ui, lang='B')}</th><th class=\"num\">{t('th.linked', ui)}</th>"
                      f"<th class=\"num\">{t('th.contrasts', ui)}</th></tr>{rows}</table></div></details>")
        S.append(f"<h2 id=\"body\">{t('s5.title', ui)}</h2><p class=\"small\">{t('s5.note', ui)}</p>" + "".join(bl))

    # --- 6. Over time ------------------------------------------------------
    H: list[str] = []
    for l, h in hist.items():
        stats["interventions"] += len(h["interventions"])
        rows = "".join(
            f"<tr><td>{e(x['start'][:10])}" + (f" – {e(x['end'][:10])}" if x['end'][:10] != x['start'][:10] else "") + "</td>"
            f"<td class=\"num\">{x['edits']}</td><td class=\"num\">{x['net']:+d}</td><td class=\"num\">{x.get('churn', 0)}</td>"
            f"<td>{e(_actors(x['actors'], ui, 4))}</td></tr>" for x in h["interventions"])
        table = (f"<div class=\"wrap\"><table><tr><th>{t('th.when', ui)}</th><th class=\"num\">{t('th.edits', ui)}</th>"
                 f"<th class=\"num\">{t('th.net', ui)}</th><th class=\"num\">{t('th.churn', ui)}</th>"
                 f"<th>{t('th.editors', ui)}</th></tr>{rows}</table></div>")
        if len(h["interventions"]) > 12:   # a long list opens on request
            table = f"<details><summary>{t('s6.list', ui, n=len(h['interventions']))}</summary>{table}</details>"
        H.append(f"<h3>{t('s6.lang', ui, lang=e(lname(l, ui)), revs=count(h['revisions'], 'revision', ui), first=e((h['first'] or '')[:10]), last=e((h['last'] or '')[:10]), n=count(len(h['interventions']), 'intervention', ui))}"
                 f"</h3>{table}")
        detailed = [x for x in h["interventions"] if x.get("detail")]
        if detailed:
            top = max(detailed, key=lambda x: max(abs(x["net"]), x.get("churn", 0)))
            brief.append(t("brief.history", ui, lang=lname(l, ui), n=count(len(h["interventions"]), "intervention", ui), first=(h["first"] or "")[:10],
                           date=top["start"][:10], edits=count(top["edits"], 'edit', ui), actors=count(len(top["actors"]), 'editor', ui), net=f"{top['net']:+d}"))
        for x in h["interventions"]:
            dd = x.get("detail")
            if not dd:
                continue
            parts = [f"<p class=\"small\">{t('s6.detail', ui, r0=dd['refs'][0], r1=dd['refs'][1], t0=dd['tables'][0], t1=dd['tables'][1], c0=dd['chars'][0], c1=dd['chars'][1], url=e(dd['diff_url']))}</p>"]
            for tc in dd["table_changes"]:
                sec = f"<span lang=\"{e(l)}\">{q(e(tc['section']))}</span>"
                if tc["kind"] in ("modificata", "modified") and tc.get("cells"):
                    tr = "".join(f"<tr><td>{e(c['row'])}</td><td>{e(c['column'])}</td><td class=\"old\">{e(c['old'])}</td>"
                                 f"<td class=\"val\">{e(c['new'])}</td></tr>" for c in tc["cells"])
                    parts.append(f"<p>{t('s6.table_mod', ui, section=sec, r0=tc['rows'][0], r1=tc['rows'][1], n=tc['differing_cells'])}</p>"
                                 f"<div class=\"wrap\"><table><tr><th>{t('th.row', ui)}</th><th>{t('th.column', ui)}</th>"
                                 f"<th>{t('th.before', ui)}</th><th>{t('th.after', ui)}</th></tr>{tr}</table></div>")
                elif tc["kind"] not in ("modificata", "modified"):
                    parts.append(f"<p>{t('s6.table_other', ui, section=sec, kind=e(label(tc['kind'], ui)))}</p>")
            for key, msg, sign in (("sentences_removed", "s6.removed", "−"), ("sentences_added", "s6.added", "+")):
                if dd.get(key):
                    parts.append(f"<details><summary>{t(msg, ui, n=len(dd[key]))}</summary><ul>"
                                 + "".join(f"<li>{sign} <span lang=\"{e(l)}\">{e(r['text'])}</span> "
                                           f"<span class=\"small\"{_lang_attr(r['section'], l, ui)}>[{e(label(r['section'], ui))}]</span></li>" for r in dd[key][:60])
                                 + "</ul></details>")
            if dd.get("sentences_rewritten"):
                parts.append(f"<details><summary>{t('s6.rewritten', ui, n=len(dd['sentences_rewritten']))}</summary><ul>"
                             + "".join("<li>" + (f"<span class=\"tag\">{e(label(r['label'], ui))}</span>" if r.get("label") else "")
                                       + f"<span lang=\"{e(l)}\">"
                                       + "<span class=\"old\">{}</span><br><span class=\"arrow\">→</span> {}".format(*_diff_marks(r["old"], r["new"]))
                                       + "</span></li>"
                                       for r in dd["sentences_rewritten"][:60]) + "</ul></details>")
            span = x["start"][:10] + (f" – {x['end'][:10]}" if x["end"][:10] != x["start"][:10] else "")
            H.append(f"<div class=\"card\"><h3>{t('s6.intervention', ui, span=e(span), edits=count(x['edits'], 'edit', ui), actors=e(_actors(x['actors'], ui)))}"
                     f"</h3>{''.join(parts)}</div>")
    if H:
        S.append(f"<h2 id=\"history\">{t('s6.title', ui)}</h2><p class=\"small\">{t('s6.note', ui)}</p>" + "".join(H))

    # --- 7. What the tool has not verified ---------------------------------
    lim = [t("lim.sources", ui), t("lim.model", ui)]
    if inc:
        mode = {"pairwise": t("mode.pairwise", ui), "best": t("mode.best", ui)}
        jm = inc["params"].get("judge_mode", "best")
        lim.append(t("lim.lead", ui, model=inc["params"].get("model"), mode=mode.get(jm, jm), k=inc["params"].get("k")))
    if body:
        bm = {"pairwise": t("mode.pairwise", ui), "best": t("mode.best_body", ui)}
        jm = body["params"].get("judge_mode", "best")
        lim.append(t("lim.body_lists" if "lists" in body else "lim.body_whole" if "whole" in body else "lim.body_all" if "extra" in body else "lim.body", ui, pivot=lname(body["pivot"], ui), mode=bm.get(jm, jm)))
    else:
        lim.append(t("lim.no_body", ui))
    if not hist:
        lim.append(t("lim.no_history", ui))
    else:
        lim.append(t("lim.history_only", ui, langs=", ".join(lname(l, ui) for l in hist)))
    if st and st.get("missing"):
        lim.append(t("lim.missing", ui, langs=", ".join(st["missing"])))
    S.append(f"<h2 id=\"limits\">{t('s7.title', ui)}</h2><ul>" + "".join(f"<li>{e(x)}</li>" for x in lim) + "</ul>"
             + issue_link(ui, qid, title, revids, _version(body or inc)))

    # --- 8. Data -----------------------------------------------------------
    files = [p.name for p in sorted(d.glob("*.json")) if p.name != "manifest.json"]
    S.append(f"<h2 id=\"data\">{t('s8.title', ui)}</h2><p>"
             + t("s8.text", ui, files=" · ".join(f"<a href=\"data/{e(qid)}/{e(f)}\">{e(f)}</a>" for f in files)) + "</p>")

    nav = ["structure", "contrasts", "perspective", "lead", "body", "history", "limits", "data"]
    joined = "".join(S)
    navh = "".join(f"<a href=\"#{k}\">{t('nav.' + k, ui)}</a>" for k in nav if f"id=\"{k}\"" in joined)
    wd = f"<a href=\"https://www.wikidata.org/wiki/{e(qid)}\">{e(qid)}</a>"
    page = (f"<!doctype html><html lang=\"{ui}\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>{e(title)} — CaleidoWiki</title><style>{CSS}</style></head><body><main>"
            f"<p class=\"kicker\"><a href=\"index.html\">CaleidoWiki</a> · {t('kicker', ui)}</p><h1>{e(title)}</h1>"
            f"<p class=\"meta\">{t('page.meta', ui, qid=wd, n=len(langs), date=e((st or {}).get('analysed') or max((v.get('timestamp', '')[:10] for v in langs_info.values()), default='')))}</p>"
            f"<p class=\"meta\">{titles}</p>"
            f"<div class=\"note\">{t('page.note', ui)}</div>"
            + (f"<h2 id=\"brief\">{t('brief.title', ui)}</h2><ul>{''.join(f'<li>{e(b)}</li>' for b in brief)}</ul>"
               f"<p class=\"small\">{t('brief.note', ui)}</p>" if brief else "")
            + f"<nav>{navh}</nav>{joined}"
            f"<footer class=\"small\">{t('page.footer', ui)}{source_link(ui)}</footer></main></body></html>")
    aside = None
    if rest:
        aside = (f"<!doctype html><html lang=\"{ui}\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
                 f"<title>{e(title)}: {t('s2.aside_title', ui)} — CaleidoWiki</title><style>{CSS}</style></head><body><main>"
                 f"<p class=\"kicker\"><a href=\"{e(qid)}.html#contrasts\">{t('s2.back', ui)}</a></p><h1>{e(title)}: {t('s2.aside_title', ui)}</h1>"
                 f"<div class=\"note\">{t('s2.aside_note', ui)}</div>{''.join(draw(rest))}"
                 f"<footer class=\"small\">{t('page.footer', ui)}{source_link(ui)}</footer></main></body></html>")
    return page, aside, stats


def index_page(stats: list[dict], top: str = "", lang: str = "en") -> str:
    """The home page; `top` is ready-made HTML placed before the list (used by the web page)."""
    ui = norm(lang)

    def no_body(s) -> str:      # "0 contrasts" must not be read as "compared, and they agree"
        return "" if s.get("body_pairs", 1) else f"<br><span class=\"small\">{t('idx.no_body', ui)}</span>"

    rows = "".join(f"<tr><td><a href=\"{e(s['qid'])}.html\">{e(s['title'])}</a></td><td class=\"num\">{s['langs']}</td>"
                   f"<td class=\"num\">{s['contrasts']}{no_body(s)}</td><td class=\"num\">{s['perspectives']}</td><td class=\"num\">{s['interventions']}</td></tr>"
                   for s in stats)
    howto = "".join(f"<li>{t('idx.howto.' + k, ui)}</li>" for k in ("structure", "contrasts", "perspective", "history", "limits"))
    return (f"<!doctype html><html lang=\"{ui}\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>CaleidoWiki</title><style>{CSS}</style></head><body><main><p class=\"kicker\">{t('idx.kicker', ui)}</p><h1>CaleidoWiki</h1>"
            f"<p class=\"lede\">{t('idx.lede', ui)}</p>"
            f"<div class=\"note\">{t('idx.note', ui)}</div>"
            f"<div class=\"note\">{t('precision', ui)}</div>"
            f"{top}<h2>{t('idx.articles', ui)}</h2><div class=\"wrap\"><table><tr><th>{t('th.article', ui)}</th>"
            f"<th class=\"num\">{t('th.languages', ui)}</th><th class=\"num\">{t('th.contrasts', ui)}</th>"
            f"<th class=\"num\">{t('th.perspectives', ui)}</th><th class=\"num\">{t('th.interventions', ui)}</th></tr>{rows}</table></div>"
            f"<h2>{t('idx.howto', ui)}</h2><ul>{howto}</ul>"
            f"<footer class=\"small\">{t('idx.footer', ui, date=date.today().isoformat())}{source_link(ui)}</footer>"
            f"</main></body></html>")


def build_site(data: Path, out: Path, qids: list[str] | None = None, lang: str = "en") -> list[dict]:
    out.mkdir(parents=True, exist_ok=True)
    stats = []
    for d in sorted(p for p in data.iterdir() if p.is_dir() and p.name.startswith("Q")):
        if qids and d.name not in qids:
            continue
        if not ((d / "structure.json").exists() or (d / "incipit.json").exists()):
            continue
        page, aside, st = build_pages(d.name, d, lang)
        (out / f"{d.name}.html").write_text(page, encoding="utf-8")
        if aside:
            (out / f"{d.name}-doubts.html").write_text(aside, encoding="utf-8")
        else:
            (out / f"{d.name}-doubts.html").unlink(missing_ok=True)
        dd = out / "data" / d.name
        dd.mkdir(parents=True, exist_ok=True)
        for p in d.glob("*.json"):
            if p.name.startswith("history."):
                (dd / p.name).write_text(json.dumps(mask_history(json.loads(p.read_text(encoding="utf-8"))), ensure_ascii=False, indent=1),
                                         encoding="utf-8")
            elif p.name != "manifest.json":
                shutil.copyfile(p, dd / p.name)
        stats.append(st)
    (out / "index.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    index = index_page(stats, lang=lang)
    (out / "index.html").write_text(index, encoding="utf-8")
    return stats
