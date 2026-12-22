"""Layer 3: time. The edit history of an article, grouped into interventions.

Mechanics first, without a model (docs/DESIGN.md, "Method notes"): the list
of revisions with sizes and editors; edits close in time merged into one
intervention ("10 edits, 3 accounts, 27-29 Apr 2024, -2 references, -1 table",
not 10 lines); for the interventions that matter, a structural comparison of
the revision before and the revision after: sections, references, tables (cell
by cell), sentences removed, added and rewritten. The model is used, if
requested, only on old sentence / new sentence pairs, to say "made vaguer" or
"contradicts".

IP addresses are shown as ranges (/16 for IPv4), never in full: the point is
to see that two IPs belong to the same group, not to identify people.

Some values written to history.<lang>.json are Italian identifiers kept for
compatibility with existing data: the table-change kinds ("aggiunta" = added,
"modificata" = modified, "tolta o stravolta" = removed or heavily altered),
the rewrite labels in JUDGE_OLD_NEW, and the "(incipit)" key for the lead.
The plain-text report translates them for display.
"""

from __future__ import annotations

import ipaddress
import re
from collections import Counter
from datetime import datetime, timezone

from .llm import LLMError
from .sections import parse_sections
from .text import clean_text, split_sentences, tables_to_rows
from .wiki import WikiClient

REVERT_TAGS = {"mw-undo", "mw-rollback", "mw-manual-revert"}


def _ts(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def actor(rev: dict) -> str:
    """Editor key: the user name, or the IP range."""
    user = rev.get("user") or ""
    if not user:
        return "(hidden user)"
    try:
        ip = ipaddress.ip_address(user)
    except ValueError:
        return "(temporary account)" if user.startswith("~") else user
    if ip.version == 4:
        a, b, *_ = user.split(".")
        return f"IP {a}.{b}.x.x"
    return "IP " + ":".join(ip.exploded.split(":")[:3]) + ":…"


_IPV4 = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?!\w)")
_IPV6_RUN = re.compile(r"[0-9A-Fa-f:]*:[0-9A-Fa-f:]*:[0-9A-Fa-f:]*(?!\w)")
_TEMP_ACCOUNT = re.compile(r"~\d{4}-[\d-]*\d")


def _is_ip(s: str) -> bool:
    try:
        ipaddress.ip_address(s)
    except ValueError:
        return False
    return True


def mask_ips(text: str) -> str:
    """Edit summaries name the user being reverted: full IP addresses become
    ranges, as in the list of editors, and temporary accounts lose their number."""
    text = _TEMP_ACCOUNT.sub("(temporary account)", text or "")
    text = _IPV4.sub(lambda m: actor({"user": m[0]}) if _is_ip(m[0]) else m[0], text)

    def v6(m):
        # "User talk:2001:db8::1", "Usuaria:2001:db8::1": the run may begin with
        # the colon, or the last letters, of the word before the address.
        run = m[0]
        glued = m.start() > 0 and text[m.start() - 1].isalnum()
        for i in [0] * (not glued) + [j + 1 for j, c in enumerate(run) if c == ":"]:
            tail = run[i:].rstrip(":") if not run.endswith("::") else run[i:]
            if len(tail) > 4 and _is_ip(tail):
                return run[:i] + actor({"user": tail}) + run[i + len(tail):]
        return run
    return _IPV6_RUN.sub(v6, text)


def mask_history(res: dict) -> dict:
    """The same on a stored history.*.json, written before summaries were masked."""
    for x in res.get("interventions", []):
        if x.get("comments"):
            x["comments"] = [mask_ips(c) for c in x["comments"]]
    return res


def revisions(client: WikiClient, lang: str, title: str, since: str | None = None, until: str | None = None,
              limit: int = 3000) -> list[dict]:
    """Revisions from oldest to newest, within the requested interval."""
    params = {"action": "query", "prop": "revisions", "titles": title, "redirects": 1, "rvlimit": "500",
              "rvprop": "ids|timestamp|user|size|comment|tags|flags", "rvdir": "older"}
    if until:
        params["rvstart"] = until if "T" in until else until + "T23:59:59Z"
    if since:
        params["rvend"] = since if "T" in since else since + "T00:00:00Z"
    out: list[dict] = []
    cont: dict = {}
    while len(out) < limit:
        data = client._get(f"https://{lang}.wikipedia.org/w/api.php", {**params, **cont})
        page = data["query"]["pages"][0]
        out.extend(page.get("revisions", []))
        if "continue" not in data:
            break
        cont = {"rvcontinue": data["continue"]["rvcontinue"]}
    out.reverse()
    return out


def group(revs: list[dict], window_hours: float = 36.0) -> list[dict]:
    """Interventions: consecutive revisions less than window_hours apart."""
    size_of = {r["revid"]: r.get("size", 0) for r in revs}
    out: list[dict] = []
    cur: list[dict] = []

    def close():
        if not cur:
            return
        first, last = cur[0], cur[-1]
        before = size_of.get(first.get("parentid"))
        if before is None:
            before = first.get("size", 0) if not out else out[-1]["size_after"]
        actors = Counter(actor(r) for r in cur)
        out.append({
            "first_revid": first["revid"], "last_revid": last["revid"], "before_revid": first.get("parentid") or None,
            "start": first["timestamp"], "end": last["timestamp"], "edits": len(cur),
            "actors": dict(actors.most_common()),
            "anonymous_edits": sum(1 for r in cur if r.get("anon") or actor(r).startswith(("IP ", "(temporary account"))),
            "size_before": before, "size_after": last.get("size", 0), "net": last.get("size", 0) - before,
            # Sum of the size changes of each edit: an intervention that removes
            # and restores text has a small net change but a large churn.
            "churn": sum(abs(r.get("size", 0) - size_of.get(r.get("parentid"), r.get("size", 0))) for r in cur),
            "reverted_edits": sum(1 for r in cur if "mw-reverted" in r.get("tags", [])),
            "revert_edits": sum(1 for r in cur if REVERT_TAGS & set(r.get("tags", []))),
            "comments": [c for c in dict.fromkeys(mask_ips(r.get("comment", "")) for r in cur) if c][:6],
        })

    for r in revs:
        if cur and (_ts(r["timestamp"]) - _ts(cur[-1]["timestamp"])).total_seconds() > window_hours * 3600:
            close()
            cur = []
        cur.append(r)
    close()
    return out


def _page_units(wikitext: str, lang: str) -> tuple[list, dict[str, list[str]]]:
    """Sections and, for each section, its sentences (tables rendered as rows)."""
    secs = parse_sections(wikitext)
    sents: dict[str, list[str]] = {}
    for s in secs:
        raw = wikitext[s.start:s.end]
        if s.level > 1:
            raw = raw.split("\n", 1)[1] if "\n" in raw else ""
        key = " > ".join(s.path) if s.path else "(incipit)"
        sents.setdefault(key, []).extend(split_sentences(clean_text(tables_to_rows(raw), lang)))
    return secs, sents


def detail(client: WikiClient, lang: str, title: str, before_revid: int, after_revid: int, embedder=None,
           rewrite_sim: float = 0.72) -> dict:
    """What changed between two revisions: structure, tables, sentences."""
    from .tables import compare, page_tables

    pb, pa = client.page(lang, title, before_revid), client.page(lang, title, after_revid)
    sb, ub = _page_units(pb.wikitext, lang)
    sa, ua = _page_units(pa.wikitext, lang)
    tb = {(" > ".join(s.path) if s.path else "(incipit)"): s for s in sb}
    ta = {(" > ".join(s.path) if s.path else "(incipit)"): s for s in sa}
    out = {
        "before_revid": before_revid, "after_revid": after_revid,
        "diff_url": f"https://{lang}.wikipedia.org/w/index.php?diff={after_revid}&oldid={before_revid}",
        "chars": [len(pb.wikitext), len(pa.wikitext)],
        "refs": [sum(s.refs for s in sb), sum(s.refs for s in sa)],
        "tables": [sum(s.tables for s in sb), sum(s.tables for s in sa)],
        "images": [sum(s.images for s in sb), sum(s.images for s in sa)],
        "sections_removed": [k for k in tb if k not in ta],
        "sections_added": [k for k in ta if k not in tb],
        "sections_changed": sorted(
            ({"section": k, "chars": [tb[k].chars, ta[k].chars], "refs": [tb[k].refs, ta[k].refs]}
             for k in tb if k in ta and (abs(tb[k].chars - ta[k].chars) >= 150 or tb[k].refs != ta[k].refs)),
            key=lambda x: -abs(x["chars"][1] - x["chars"][0])),
    }

    # Sentences removed and added, per section (set comparison: moving a
    # sentence within the same section does not count).
    removed, added = [], []
    for k in dict.fromkeys([*ub, *ua]):
        b, a = ub.get(k, []), ua.get(k, [])
        sa_set, sb_set = set(a), set(b)
        removed += [{"section": k, "text": x} for x in b if x not in sa_set]
        added += [{"section": k, "text": x} for x in a if x not in sb_set]
    # An identical sentence removed from one section and appearing in another
    # has moved (or the section was renamed): it is neither removed nor added.
    all_b = {x for v in ub.values() for x in v}
    all_a = {x for v in ua.values() for x in v}
    out["sentences_moved"] = sum(1 for x in removed if x["text"] in all_a)
    removed = [x for x in removed if x["text"] not in all_a]
    added = [x for x in added if x["text"] not in all_b]

    # Rewritten sentences: a removed one and an added one that resemble each other.
    rewritten = []
    if embedder is not None and removed and added:
        import numpy as np
        vecs = embedder.vectors([x["text"][:400] for x in removed + added])
        R = [vecs.get(x["text"][:400]) for x in removed]
        A = [vecs.get(x["text"][:400]) for x in added]
        used: set[int] = set()
        cand = sorted(((float(r @ a), i, j) for i, r in enumerate(R) if r is not None
                       for j, a in enumerate(A) if a is not None), reverse=True)
        taken: set[int] = set()
        for sim, i, j in cand:
            if sim < rewrite_sim:
                break
            if i in taken or j in used:
                continue
            taken.add(i)
            used.add(j)
            rewritten.append({"section": removed[i]["section"], "old": removed[i]["text"], "new": added[j]["text"],
                              "similarity": round(sim, 2)})
        removed = [x for i, x in enumerate(removed) if i not in taken]
        added = [x for j, x in enumerate(added) if j not in used]
    out["sentences_removed"] = removed
    out["sentences_added"] = added
    out["sentences_rewritten"] = rewritten

    # Tables: those before compared with those after, cell by cell.
    tabs_b, tabs_a = page_tables(lang, pb.wikitext), page_tables(lang, pa.wikitext)
    tchanges = []
    matched_after: set[int] = set()
    for t in tabs_b:
        best = None
        for j, u in enumerate(tabs_a):
            c = compare(t, u)
            if c and (best is None or c["agreeing_cells"] > best[1]["agreeing_cells"]):
                best = (j, c)
        if best is None:
            tchanges.append({"kind": "tolta o stravolta", "section": t.section, "rows": t.n_rows, "cols": t.n_cols})
            continue
        matched_after.add(best[0])
        c = best[1]
        if c["differing_cells"] or c["variant_cells"] or tabs_a[best[0]].n_rows != t.n_rows:
            tchanges.append({"kind": "modificata", "section": t.section, "rows": [t.n_rows, tabs_a[best[0]].n_rows],
                             "matched_rows": c["matched_rows"], "differing_cells": c["differing_cells"],
                             "cells": [{"row": " | ".join(x for x in r["a_cells"][:3] if x)[:70], "column": d["a_label"],
                                        "old": d["a_cell"], "new": d["b_cell"], "kind": d["kind"]}
                                       for r in c["rows"] for d in r["differ"]]})
    for j, u in enumerate(tabs_a):
        if j not in matched_after:
            tchanges.append({"kind": "aggiunta", "section": u.section, "rows": u.n_rows, "cols": u.n_cols})
    out["table_changes"] = tchanges
    return out


# Display names for the stored Italian identifiers (see the module docstring).
TABLE_CHANGE_LABELS = {"aggiunta": "added", "modificata": "modified", "tolta o stravolta": "removed or heavily altered"}
REWRITE_LABELS = {"reso vago": "made vaguer", "reso più preciso": "made more precise", "contraddice": "contradicts",
                  "riformulato": "reworded", "cambiato": "changed", "cambiato di tono": "changed in tone",
                  "sostituito": "replaced"}

# Actor labels written by earlier versions, shown in English.
_OLD_ACTORS = {"(utente nascosto)": "(hidden user)", "(account temporaneo)": "(temporary account)"}

JUDGE_OLD_NEW = {"a_more_specific": "reso vago", "b_more_specific": "reso più preciso", "contradiction": "contraddice",
                 "same": "riformulato", "complementary": "cambiato", "perspective": "cambiato di tono", "none": "sostituito"}


def judge_rewrites(llm, lang: str, rewritten: list[dict]) -> None:
    """Label each old sentence / new sentence pair with the six-relation judge:
    old more specific than new = "reso vago", made vaguer (category 7)."""
    from .facts import judge_pairs
    if not rewritten:
        return
    old = [{"id": i + 1, "fact": r["old"]} for i, r in enumerate(rewritten)]
    new = [{"id": i + 1, "fact": r["new"]} for i, r in enumerate(rewritten)]
    js = judge_pairs(llm, f"{lang} (old revision)", old, f"{lang} (new revision)", new,
                     {i + 1: [i + 1] for i in range(len(rewritten))}, batch=25)
    for j in js:
        r = rewritten[j["a_id"] - 1]
        r["relation"] = j["relation"]
        r["label"] = JUDGE_OLD_NEW.get(j["relation"], j["relation"])
        if j["relation"] == "contradiction":
            r["field"], r["old_value"], r["new_value"] = j["field"], j["a_value"], j["b_value"]


def run(client: WikiClient, lang: str, title: str, since: str | None = None, until: str | None = None,
        window_hours: float = 36.0, top: int = 5, min_bytes: int = 400, embedder=None, llm=None, log=None) -> dict:
    revs = revisions(client, lang, title, since, until)
    inter = group(revs, window_hours)
    if log:
        log(f"  {len(revs)} revisions, {len(inter)} interventions")
    # Interventions that matter: a large size change, largest first. An
    # intervention that cancels itself out (zero net, every edit is a revert or
    # was reverted) has a lot of churn and no effect: it stays in the list,
    # flagged, but gets no detailed comparison.
    for x in inter:
        x["self_reverted"] = x["net"] == 0 and x["edits"] > 1 and x["reverted_edits"] + x["revert_edits"] >= x["edits"]
    heavy = sorted((x for x in inter if max(abs(x["net"]), x["churn"]) >= min_bytes and x["before_revid"]
                    and not x["self_reverted"]),
                   key=lambda x: -max(abs(x["net"]), x["churn"]))[:top]
    for x in heavy:
        x["detail"] = detail(client, lang, title, x["before_revid"], x["last_revid"], embedder)
        if llm is not None:
            try:
                judge_rewrites(llm, lang, x["detail"]["sentences_rewritten"])
            except LLMError as ex:      # the history does not need a model: only the labels are lost
                if log:
                    log(f"  rewritten sentences left without a label from here on: {ex}")
                llm = None
        if log:
            d = x["detail"]
            log(f"  {x['start'][:10]} net {x['net']:+d}, churn {x['churn']}: -{len(d['sentences_removed'])} +{len(d['sentences_added'])} sentences, "
                f"{len(d['sentences_rewritten'])} rewritten, {len(d['table_changes'])} tables touched")
    return {"lang": lang, "title": title, "since": since, "until": until, "window_hours": window_hours,
            "revisions": len(revs), "first": revs[0]["timestamp"] if revs else None,
            "last": revs[-1]["timestamp"] if revs else None, "interventions": inter}


def report(res: dict, max_items: int = 12) -> str:
    lang = res["lang"]
    lines = [f"== Edit history of {lang}:{res['title']}: {res['revisions']} revisions "
             f"({(res['first'] or '')[:10]} – {(res['last'] or '')[:10]}), {len(res['interventions'])} interventions "
             f"(edits less than {res['window_hours']:g} hours apart)"]
    for x in res["interventions"]:
        actors = ", ".join(f"{_OLD_ACTORS.get(a, a)} ({n})" for a, n in list(x["actors"].items())[:5])
        flags = []
        if x["revert_edits"]:
            flags.append(f"{x['revert_edits']} reverts")
        if x["reverted_edits"]:
            flags.append(f"{x['reverted_edits']} edits later reverted")
        if x.get("self_reverted"):
            flags.append("reverted within the intervention")
        mark = "*" if "detail" in x else " "
        span = x["start"][:10] if x["start"][:10] == x["end"][:10] else f"{x['start'][:10]} – {x['end'][:10]}"
        lines.append(f" {mark} {span:23} {x['edits']:3} edits  net {x['net']:+7d}  churn {x['churn']:6d} bytes  {actors}"
                     + (f"  [{'; '.join(flags)}]" if flags else ""))
    for x in res["interventions"]:
        d = x.get("detail")
        if not d:
            continue
        span = x["start"][:10] if x["start"][:10] == x["end"][:10] else f"{x['start'][:10]} – {x['end'][:10]}"
        lines.append(f"\n== Intervention {span}: {x['edits']} edits, {len(x['actors'])} editors, net {x['net']:+d} bytes, churn {x['churn']} bytes")
        lines.append("   editors: " + ", ".join(f"{_OLD_ACTORS.get(a, a)} ({n})" for a, n in x["actors"].items()))
        lines.append(f"   diff: {d['diff_url']}")
        if x["comments"]:
            lines.append("   edit summaries: " + " | ".join(c[:70] for c in x["comments"][:4]))
        lines.append(f"   references {d['refs'][0]} → {d['refs'][1]}, tables {d['tables'][0]} → {d['tables'][1]}, "
                     f"images {d['images'][0]} → {d['images'][1]}, characters {d['chars'][0]} → {d['chars'][1]}")
        if d["sections_removed"]:
            lines.append("   sections removed: " + "; ".join(d["sections_removed"][:8]))
        if d["sections_added"]:
            lines.append("   sections added: " + "; ".join(d["sections_added"][:8]))
        for s in d["sections_changed"][:6]:
            lines.append(f"   section «{s['section'][:50]}»: {s['chars'][0]} → {s['chars'][1]} characters, references {s['refs'][0]} → {s['refs'][1]}")
        for t in d["table_changes"]:
            if t["kind"] == "modificata":
                lines.append(f"   table in «{t['section'][:40]}» modified: rows {t['rows'][0]} → {t['rows'][1]}, "
                             f"differing cells {t['differing_cells']}")
                for c in t["cells"][:max_items]:
                    lines.append(f"      [{c['row']}] {c['column'][:16]}: «{c['old'][:40]}» → «{c['new'][:40]}»")
            else:
                lines.append(f"   table in «{t['section'][:40]}» {TABLE_CHANGE_LABELS.get(t['kind'], t['kind'])} "
                             f"({t['rows']} rows × {t['cols']} columns)")
        if d.get("sentences_moved"):
            lines.append(f"   sentences moved unchanged: {d['sentences_moved']}")
        if d["sentences_rewritten"]:
            lines.append(f"   sentences rewritten: {len(d['sentences_rewritten'])}")
            for r in d["sentences_rewritten"][:max_items]:
                lab = f" [{REWRITE_LABELS.get(r['label'], r['label'])}]" if r.get("label") else ""
                lines.append(f"     {lab} before: {r['old'][:230]}")
                lines.append(f"     {' ' * len(lab)} after:  {r['new'][:230]}")
        if d["sentences_removed"]:
            lines.append(f"   sentences removed: {len(d['sentences_removed'])}")
            for r in d["sentences_removed"][:max_items]:
                lines.append(f"      − [{r['section'][:26]}] {r['text'][:200]}")
        if d["sentences_added"]:
            lines.append(f"   sentences added: {len(d['sentences_added'])}")
            for r in d["sentences_added"][:max_items]:
                lines.append(f"      + [{r['section'][:26]}] {r['text'][:200]}")
    return "\n".join(lines)
