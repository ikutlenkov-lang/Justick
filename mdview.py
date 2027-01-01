"""Мини-Markdown для пузырей чата: разбор + раскладка по строкам с переносами (без зависимости от Tk — шрифты передаются функциями)."""
import re

INLINE_RE = re.compile(r"""
 (?P<code>`+)(?P<codet>.+?)(?P=code)
|(?P<link>\[(?P<lt>[^\]\n]+)\]\((?P<lu>https?://[^)\s]+)\))
|(?P<url>https?://[^\s<>()\[\]"«»]+)
|(?P<bi>(?<![\w*])\*\*\*(?P<bit>[^\s*](?:[^*\n]*?[^\s*])?)\*\*\*(?![\w*]))
|(?P<b>(?<![\w*])\*\*(?P<bt>[^\s*](?:[^*\n]*?[^\s*])?)\*\*(?![\w*]))
|(?P<b2>(?<![\w_])__(?P<b2t>[^\s_](?:[^_\n]*?[^\s_])?)__(?![\w_]))
|(?P<i>(?<![\w*])\*(?P<it>[^\s*](?:[^*\n]*?[^\s*])?)\*(?![\w*]))
|(?P<i2>(?<![\w_])_(?P<i2t>[^\s_](?:[^_\n]*?[^\s_])?)_(?![\w_]))
""", re.X)


def _add(fl, c):
    return fl if c in fl else fl + c


def parse_inline(text, fl=""):
    """→ список (текст, флаги, url). Флаги: b — жирный, i — курсив, c — код, l — ссылка."""
    out, pos = [], 0
    for m in INLINE_RE.finditer(text):
        if m.start() > pos:
            out.append((text[pos:m.start()], fl, None))
        pos = m.end()
        if m.group("code"):
            out.append((m.group("codet"), "c", None))
        elif m.group("link"):
            out.append((m.group("lt"), _add(fl, "l"), m.group("lu")))
        elif m.group("url"):
            u = m.group("url"); tail = ""
            while u and u[-1] in ".,;:!?":
                tail = u[-1] + tail; u = u[:-1]
            out.append((u, _add(fl, "l"), u))
            if tail:
                out.append((tail, fl, None))
        elif m.group("bi"):
            out += parse_inline(m.group("bit"), _add(_add(fl, "b"), "i"))
        elif m.group("b") or m.group("b2"):
            out += parse_inline(m.group("bt") or m.group("b2t"), _add(fl, "b"))
        else:
            out += parse_inline(m.group("it") or m.group("i2t"), _add(fl, "i"))
    if pos < len(text):
        out.append((text[pos:], fl, None))
    return out


def font_key(fl, override=None):
    if "c" in fl:
        return "c"
    if "l" in fl:
        return "l"
    if override:
        return override
    return "bi" if "b" in fl and "i" in fl else "b" if "b" in fl else "i" if "i" in fl else "n"


def _table(lines):
    rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines]
    rows = [r for r in rows if not all(re.fullmatch(r":?-{2,}:?", c) or not c for c in r) or not any(r)]
    rows = [r for r in rows if not (r and all(re.fullmatch(r":?-{2,}:?", c) for c in r if c) and any(r))]
    if not rows:
        return list(lines)
    n = max(map(len, rows)); rows = [r + [""] * (n - len(r)) for r in rows]
    w = [max(len(r[i]) for r in rows) for i in range(n)]
    out = [" │ ".join(r[i].ljust(w[i]) for i in range(n)).rstrip() for r in rows]
    if len(out) > 1:
        out.insert(1, "─┼─".join("─" * w[i] for i in range(n)))
    return out


def parse_blocks(text):
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    i, blocks = 0, []
    while i < len(lines):
        ln = lines[i]; s = ln.strip()
        m = re.match(r"^\s*(`{3,}|~{3,})\s*([\w+#.\-]*)\s*$", ln)
        if m:
            fence, lang, body = m.group(1)[:3], m.group(2), []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith(fence):
                body.append(lines[i]); i += 1
            i += 1
            blocks.append(("code", lang, body)); continue
        if not s:
            blocks.append(("blank",)); i += 1; continue
        if re.fullmatch(r"(?:-{3,}|\*{3,}|_{3,})", s):
            blocks.append(("hr",)); i += 1; continue
        m = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", s)
        if m:
            blocks.append(("h", min(len(m.group(1)), 3), m.group(2))); i += 1; continue
        if s.startswith("|") and s.count("|") >= 2:
            tl = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                tl.append(lines[i]); i += 1
            blocks.append(("table", _table(tl))); continue
        m = re.match(r"^(\s*)[-*+•]\s+(.*)$", ln)
        if m:
            blocks.append(("li", min(len(m.group(1).replace("\t", "  ")) // 2, 3), "•", m.group(2))); i += 1; continue
        m = re.match(r"^(\s*)(\d{1,3})[.)]\s+(.*)$", ln)
        if m:
            blocks.append(("li", min(len(m.group(1).replace("\t", "  ")) // 2, 3), m.group(2) + ".", m.group(3))); i += 1; continue
        m = re.match(r"^\s*>\s?(.*)$", ln)
        if m:
            blocks.append(("quote", m.group(1))); i += 1; continue
        blocks.append(("p", s)); i += 1
    return blocks


def _flow(spans, avail, measure, height, override=None):
    """Раскладывает фрагменты по строкам шириной avail → [(w, h, [(x, text, fk, url)])]."""
    lines, segs, x = [], [], 0

    def end_line():
        nonlocal segs, x
        if segs and segs[-1][1].endswith(" "):
            sx, tx, fk, u = segs.pop(); st = tx.rstrip(" ")
            x -= measure(fk, tx[len(st):])
            if st:
                segs.append((sx, st, fk, u))
        h = max([height(s[2]) for s in segs] or [height(override or "n")])
        lines.append((max(x, 0), h, segs)); segs, x = [], 0

    def put(text, fk, url):
        nonlocal x
        w = measure(fk, text)
        if segs and segs[-1][2] == fk and segs[-1][3] == url:
            segs[-1] = (segs[-1][0], segs[-1][1] + text, fk, url)
        else:
            segs.append((x, text, fk, url))
        x += w

    for txt, fl, url in spans:
        fk = font_key(fl, override)
        for tok in re.findall(r"\s+|\S+", txt):
            if tok.isspace():
                if segs:
                    put(" ", fk, url)
                continue
            w = measure(fk, tok)
            if x + w > avail and segs:
                end_line()
            while measure(fk, tok) > avail and len(tok) > 1:
                n = 1
                while n < len(tok) - 1 and measure(fk, tok[:n + 1]) <= max(avail - x, 1):
                    n += 1
                put(tok[:n], fk, url); end_line(); tok = tok[n:]
            put(tok, fk, url)
    if segs or not lines:
        end_line()
    return lines


def layout(text, maxw, measure, height):
    """→ {"rows": [...], "width": px, "height": px}. measure(fk, s) и height(fk) задаёт вызывающий (fk: n b i bi c l h1 h2 h3)."""
    rows, y, width, prev = [], 0, 0, None

    def add(row):
        nonlocal y, width
        row["y"] = y; rows.append(row); y += row["h"]; width = max(width, row.get("w", 0))

    for b in parse_blocks(text):
        t = b[0]
        if t == "blank":
            if prev not in (None, "blank"):
                y += 7
            prev = "blank"; continue
        if prev not in (None, "blank"):
            y += 3
        if t == "p" or t == "quote" or t == "h":
            if t == "h" and rows:
                y += 4
            override = {1: "h1", 2: "h2", 3: "h3"}[b[1]] if t == "h" else None
            ind = 14 if t == "quote" else 0
            for w, h, segs in _flow(parse_inline(b[2] if t == "h" else b[1]), maxw - ind, measure, height, override):
                add({"type": "text", "h": h + 1, "w": w + ind, "segs": [(sx + ind, s, fk, u) for sx, s, fk, u in segs], "marker": None, "bar": t == "quote", "muted": t == "quote"})
        elif t == "li":
            lvl, mk, body = b[1], b[2], b[3]
            mx = lvl * 18; mw = measure("n", mk); ind = mx + mw + 7
            first = True
            for w, h, segs in _flow(parse_inline(body), max(maxw - ind, 40), measure, height):
                add({"type": "text", "h": h + 1, "w": w + ind, "segs": [(sx + ind, s, fk, u) for sx, s, fk, u in segs],
                     "marker": (mx, mk, "n") if first else None, "bar": False, "muted": False})
                first = False
        elif t == "code":
            lang, body = b[1], b[2]
            add({"type": "codehead", "h": height("n") + 6, "w": measure("n", lang) + measure("n", "⧉ копировать") + 40, "lang": lang, "code": "\n".join(body)})
            n = max((maxw - 24) // max(measure("c", "M"), 1), 8)
            for ln in body or [""]:
                ln = ln.expandtabs(4).rstrip()
                for k in range(0, max(len(ln), 1), n):
                    ch = ln[k:k + n]
                    add({"type": "code", "h": height("c"), "w": measure("c", ch) + 24, "segs": [(12, ch, "c", None)] if ch else []})
            add({"type": "code", "h": 6, "w": 0, "segs": []})
        elif t == "table":
            for ln in b[1]:
                add({"type": "code", "h": height("c"), "w": measure("c", ln) + 24, "segs": [(12, ln, "c", None)]})
            add({"type": "code", "h": 6, "w": 0, "segs": []})
        elif t == "hr":
            add({"type": "hr", "h": 12, "w": 0})
        prev = t
    if not rows:
        add({"type": "text", "h": height("n") + 1, "w": 0, "segs": [], "marker": None, "bar": False, "muted": False})
    return {"rows": rows, "width": min(width, maxw), "height": y}
