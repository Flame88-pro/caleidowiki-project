"""Plain text of the lead and its numbered sentences.

Layer 1 sends the model numbered sentences and asks for the numbers back: the
code rebuilds the quotation, so it is verbatim by construction and the model
copies nothing (output is about 0.3x the input; docs/DESIGN.md, "Models and
costs").
"""

from __future__ import annotations

import re

import mwparserfromhell as mwp

from .sections import FILE_PREFIXES, SKIP_PREFIXES, parse_sections


def _render_bio(tpl) -> str:
    """The {{Bio}} template on it.wikipedia generates the first sentence of the
    article: rebuild it in the form the reader sees, otherwise the Italian lead
    loses the name, dates and places of birth and death. The output is Italian
    on purpose, because it reproduces Italian article text."""
    def g(k: str) -> str:
        if tpl.has(k):
            return mwp.parse(str(tpl.get(k).value)).strip_code(normalize=True, collapse=True).strip()
        return ""
    name = " ".join(x for x in (g("Nome"), g("Cognome"), g("PostCognome")) if x)
    if g("PostCognomeVirgola"):
        name += ", " + g("PostCognomeVirgola")
    birth = ", ".join(x for x in (g("LuogoNascita"), " ".join(y for y in (g("GiornoMeseNascita"), g("AnnoNascita")) if y)) if x)
    death = ", ".join(x for x in (g("LuogoMorte"), " ".join(y for y in (g("GiornoMeseMorte"), g("AnnoMorte")) if y)) if x)
    dates = ""
    if birth or death:
        dates = f" ({birth}{' – ' + death if death else ''})"
    female = g("Sesso").upper() == "F"
    verb = ("è stata" if death or g("AnnoMorte") else "è") if female else ("è stato" if death or g("AnnoMorte") else "è")
    acts = [g(k) for k in ("Attività", "Attività2", "Attività3") if g(k)]
    act = ""
    if acts:
        art = "una" if female else ("uno" if acts[0][:1] in "sz" and acts[0][1:2] not in "aeiou" else "un")
        act = f" {art} " + (", ".join(acts[:-1]) + " e " + acts[-1] if len(acts) > 1 else acts[0])
    nat = g("Nazionalità") or g("NazionalitàNaturalizzato")
    if nat and g("PostNazionalità"):
        nat += " " + g("PostNazionalità")
    return f"{name}{dates} {verb}{act}{(' ' + nat) if nat else ''}."


_NOISY_PREFIXES = ("ipa", "pron", "audio", "respell", "efn", "sfn", "harv", "cita", "cite", "ref", "nota",
                   "note", "fnote", "short description", "descrizione breve", "nota disambigua", "voir homonymes",
                   "homon", "другие значения", "значения", "otheruses", "about", "redirect", "hatnote",
                   "distinguish", "see also", "dablink", "начало", "coord", "mapa", "spoken")
_NOISY_NAMES = {"r", "o", "en", "fr", "de", "ru", "it", "es", "nl", "pl", "ja", "en icon", "lien", "for", "main"}


def lead_text(wikitext: str, lang: str) -> str:
    """The lead (everything before the first heading) as plain text."""
    secs = parse_sections(wikitext)
    raw = wikitext[secs[0].start:secs[0].end] if secs else wikitext
    return clean_text(raw, lang)


_CELL_ATTR = re.compile(r"^\s*(?:[a-zA-Z-]+\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s|]+)\s*)+\|(?!\|)")
_HEADING_LINE = re.compile(r"^={2,6}[^\n]*={2,6}[ \t]*$", re.M)


_BARE_TEMPLATE = re.compile(r"^\{\{\s*([^|{}]+?)\s*\}\}$")


def _cells(line: str, sep: str) -> list[str]:
    out = []
    for c in line.split(sep):
        c = _CELL_ATTR.sub("", c).strip()
        # A cell that is only a parameterless template ({{USA}}, {{ITA}}: flags in
        # headers) would vanish entirely: keep the template name instead.
        m = _BARE_TEMPLATE.match(c)
        out.append(m.group(1) if m else c)
    return out


_TABLE_BLOCK = re.compile(r"^[ \t]*\{\|.*?^[ \t]*\|\}", re.M | re.S)


def parse_table(block: str) -> tuple[str, list[str], list[list[str]]]:
    """A wiki table ({| ... |}) -> (caption, headers, rows of cells), with the
    cell markup still inside. rowspan/colspan are not handled."""
    headers: list[str] = []
    rows: list[list[str]] = []
    cur: list[str] = []
    caption = ""
    for line in block.split("\n")[1:-1]:
        s = line.strip()
        if s.startswith("|-"):
            if cur:
                rows.append(cur)
            cur = []
        elif s.startswith("|+"):
            caption = _CELL_ATTR.sub("", s[2:]).strip()
        elif s.startswith("!"):
            cells = _cells(s[1:], "!!")
            if not rows and not cur and not headers:
                headers = cells
            elif not rows and not cur and headers:
                headers += cells
            else:
                cur += cells            # row header
        elif s.startswith("|"):
            cur += _cells(s[1:], "||")
        elif cur:
            cur[-1] = (cur[-1] + " " + s).strip()   # cell spanning several lines
    if cur:
        rows.append(cur)
    return caption, headers, rows


def find_tables(raw: str) -> list[tuple[int, str, list[str], list[list[str]]]]:
    """All tables in a wikitext: (offset, caption, headers, rows)."""
    return [(m.start(), *parse_table(m.group(0))) for m in _TABLE_BLOCK.finditer(raw)]


def tables_to_rows(raw: str) -> str:
    """Render each wiki table as lines of text "header: cell; ...".

    Tables carry data that plain text loses (the Sheldon scale is a table; see
    docs/DESIGN.md, "Method notes"). Each row becomes a sentence of its own,
    with the column headers in front of the cells, so extraction reads it like
    any other sentence and the quotation is the row itself. Nested or irregular
    tables are approximated: cells in order, no rowspan/colspan.
    """
    out: list[str] = []
    pos = 0
    for m in _TABLE_BLOCK.finditer(raw):
        out.append(raw[pos:m.start()])
        pos = m.end()
        caption, headers, rows = parse_table(m.group(0))
        lines = []
        if caption:
            lines.append(caption + ".")
        for r in rows:
            r = [c for c in r]
            if sum(1 for c in r if c) < 2:
                continue
            if headers and len(headers) == len(r):
                parts = [f"{h}: {c}" for h, c in zip(headers, r) if c]
            else:
                parts = [c for c in r if c]
            lines.append("; ".join(parts) + ".")
        out.append("\n\n" + "\n\n".join(lines) + "\n\n")
    out.append(raw[pos:])
    return "".join(out)


def section_text(wikitext: str, start: int, end: int, lang: str) -> str:
    """Plain text of a section (including subsections): without the heading
    line, with tables rendered as rows and inner headings removed."""
    raw = wikitext[start:end]
    raw = _HEADING_LINE.sub("\n", raw)
    raw = tables_to_rows(raw)
    return clean_text(raw, lang)


def _without_lang_codes(params: list[str]) -> list[str]:
    """Drop the parameters that look like a language code (la, grc, zh-Hant),
    except right after a number, where they are a unit or a month: 150|km, 2|mai."""
    return [p for i, p in enumerate(params)
            if not re.fullmatch(r"[a-z]{2,3}(-[A-Za-z]+)?", p) or (i and re.fullmatch(r"[\d.,\s]*\d[\d.,\s]*", params[i - 1]))]


def _first_measure(params: list[str]) -> list[str]:
    """{{convert|5|to|10|km|mi|0}} -> 5 to 10 km: the target units and the precision are not text."""
    out: list[str] = []
    for p in params:
        out.append(p)
        if not re.search(r"\d", p) and p not in ("to", "and", "or", "by", "x", "-", "–", "to about", "+/-", "±"):
            break
        if re.search(r"\d", p) and len(out) > 1 and re.search(r"[A-Za-z]", p):     # a unit such as km2
            break
    return out


def clean_text(raw: str, lang: str) -> str:
    """Wikitext -> the plain text a reader sees (see lead_text)."""
    code = mwp.parse(raw)
    # Footnotes (<ref>) are not part of the reading text: drop them with their content.
    for tag in code.filter_tags(recursive=True):
        if str(tag.tag).strip().lower() in ("ref", "references", "gallery", "timeline", "imagemap"):
            try:
                code.remove(tag)
            except ValueError:
                pass
    for wl in code.filter_wikilinks(recursive=False):
        t = str(wl.title).strip()
        if ":" in t and t.split(":", 1)[0].strip().lower() in FILE_PREFIXES | SKIP_PREFIXES:
            code.remove(wl)
    # RECURSE_OTHERS: templates inside italics, bold or links too
    # (''{{lang|it|ducato}}''), but not templates inside other templates.
    for tpl in code.filter_templates(recursive=code.RECURSE_OTHERS):
        name = str(tpl.name).strip().lower()
        if lang == "it" and name == "bio":
            code.replace(tpl, _render_bio(tpl))
            continue
        s = str(tpl)
        block = raw.startswith(s) or f"\n{s}\n" in raw or raw.rstrip().endswith(s)
        # Inline templates with a short positional parameter ({{lang|la|Misopogon}},
        # {{nihongo|...}}): keep the first positional parameter that is not a
        # language code. Templates on a line of their own (infoboxes, notices,
        # short description) and pronunciation/citation templates are removed.
        params = [str(p.value).strip() for p in tpl.params if not p.showkey]
        params = _without_lang_codes([p for p in params if p])
        if name in ("convert", "cvt"):
            params = _first_measure(params)
        if ":" in name:  # parser function: {{formatnum:10000}}, {{#formatdate:…}}
            fn, _, arg = name.partition(":")
            params = [arg.strip()] + params if fn.strip("#") in ("formatnum", "formatdate", "ucfirst", "lc", "uc") else []
        noisy = name.startswith(_NOISY_PREFIXES) or name in _NOISY_NAMES
        if params and len(params[0]) <= 80 and not block and not noisy:
            # Dates and numbers come as several short parameters ({{date|2|janvier|1920}},
            # {{nombre|500|livres}}): keep them all; otherwise keep the first.
            if 2 <= len(params) <= 4 and all(len(p) <= 25 for p in params):
                # A one-character last parameter is a flag ({{д|04|10|1919|1}}).
                if len(params) >= 3 and len(params[-1]) == 1:
                    params = params[:-1]
                code.replace(tpl, " ".join(params))
            else:
                code.replace(tpl, params[0])
        else:
            code.remove(tpl)
    txt = code.strip_code(normalize=True, collapse=True)
    txt = re.sub(r"\(\s*[;,]?\s*", "(", txt)
    txt = re.sub(r"\s*[;,]?\s*\)", ")", txt)
    txt = re.sub(r"\(\s*\)", "", txt)
    txt = re.sub(r"[ \t]+", " ", txt)
    txt = re.sub(r" +([,.;:])", r"\1", txt)
    txt = re.sub(r"\n{3,}", "\n\n", txt)
    return txt.strip()


_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[^\sa-zà-öø-ÿ])|(?<=[。！？])")
# A full stop after these does not end the sentence: initials ("Robert A."),
# "a.C.", "н. э.", "p. 29", "ca.", "Dr.", "St.", "vs.", "n." etc.
_NO_BREAK = re.compile(
    r"(?:\b[A-ZА-ЯÀ-Ý]|\b[ad]\.C|\b[ad]\. ?C|\bн\. ?э|\bн|\bг|\bгг|\bв|\bвв|\bp|\bpp|\bn|\bnn|\bca|\bc|\bcirca|\bapprox|\betc"
    r"|\bSt|\bDr|\bMr|\bMrs|\bMs|\bJr|\bSr|\bvs|\bNo|\bnr|\bfl|\bvol|\bcap|\bart|\bcf|\bop|\bed|\bz|\bbzw|\bu|\bgeb|\bgest"
    r"|\bS|\bss|\bsec|\bJ\.-C|\bav|\bap|\bapr|\bur|\bzm|\bok|\bpor|\bprzed|\bнем|\bангл|\bфр|\bлат|\bитал|\bит|\bисп|\bпольск|\bрус|\bгреч|\bрод|\bок|\bсм|\bтыс|\bим|\bChr|\bJh|\bgeb|\bh|\bB|\bbzw|\bu\. a|\bu|\bz|\b\d{1,2})\.$")


def split_sentences(text: str) -> list[str]:
    """Sentences, one per item: split by paragraph, then at a full stop followed
    by a capital letter (or a digit, quote or bracket), and at 。 in languages
    that use it. Pieces ending with an abbreviation are joined to the next one."""
    out: list[str] = []
    for para in re.split(r"\n\s*\n|\n", text):
        para = para.strip()
        if not para:
            continue
        pieces = [s.strip() for s in _SPLIT.split(para) if s.strip()]
        merged: list[str] = []
        for s in pieces:
            if merged and _NO_BREAK.search(merged[-1]):
                merged[-1] = merged[-1] + " " + s
            else:
                merged.append(s)
        out.extend(s for s in merged if len(s) >= 2)
    return out


def numbered(sentences: list[str]) -> str:
    return "\n".join(f"[{i + 1}] {s}" for i, s in enumerate(sentences))
