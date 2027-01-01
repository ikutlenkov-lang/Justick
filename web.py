"""Поиск в интернете (DuckDuckGo HTML) и чтение страниц — только стандартная библиотека."""
import concurrent.futures as cf
import html, json, re, urllib.parse, urllib.request
from html.parser import HTMLParser

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def _get(url, data=None, timeout=15, max_bytes=2_500_000):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept-Language": "ru,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        ctype = r.headers.get("Content-Type", "")
        if ctype and not any(x in ctype for x in ("html", "text", "xml")):
            raise ValueError("Неподдерживаемый тип страницы")
        raw = r.read(max_bytes)
        m = re.search(r"charset=([\w-]+)", ctype, re.I) or re.search(rb"charset=[\"']?([\w-]+)", raw[:3000], re.I)
        enc = (m.group(1).decode() if isinstance(m.group(1), bytes) else m.group(1)) if m else "utf-8"
    try:
        return raw.decode(enc, errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def _clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s))).strip()


def parse_search(page, n=5):
    out = []
    for block in page.split('class="result ')[1:]:
        if "result--ad" in block[:60]:
            continue
        a = re.search(r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', block, re.S) or \
            re.search(r'<a[^>]*href="([^"]+)"[^>]*class="result__a"[^>]*>(.*?)</a>', block, re.S)
        if not a:
            continue
        href = html.unescape(a.group(1))
        if "uddg=" in href:
            href = urllib.parse.unquote(urllib.parse.parse_qs(urllib.parse.urlparse(href).query).get("uddg", [""])[0])
        elif href.startswith("//"):
            href = "https:" + href
        if not href.startswith("http"):
            continue
        sn = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', block, re.S)
        out.append({"title": _clean(a.group(2)), "url": href, "snippet": _clean(sn.group(1)) if sn else ""})
        if len(out) >= n:
            break
    return out


def search(query, n=5):
    kl = "ru-ru" if re.search("[а-яё]", query, re.I) else "us-en"
    data = urllib.parse.urlencode({"q": query, "kl": kl}).encode()
    return parse_search(_get("https://html.duckduckgo.com/html/", data=data), n)


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "nav", "footer", "header", "aside", "form", "svg", "iframe"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth, self.parts, self.title, self._in_title = 0, [], "", False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.depth += 1
        if tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.depth:
            self.depth -= 1
        if tag == "title":
            self._in_title = False

    def handle_data(self, d):
        if self._in_title:
            self.title += d
        elif not self.depth and d.strip():
            self.parts.append(d.strip())


def page_text(url, max_chars=1800):
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https"):
        raise ValueError("Только http/https")
    t = _Text(); t.feed(_get(url))
    return t.title.strip(), re.sub(r"\s+", " ", " ".join(t.parts))[:max_chars]


def build_prompt(question, results, extra=""):
    parts = []
    for i, r in enumerate(results, 1):
        parts.append(f"[{i}] {r['title']} ({r['url']})\n{r['snippet']}")
    body = "\n\n".join(parts) + (f"\n\nТекст первой страницы:\n{extra}" if extra else "")
    return (f"Пользователь попросил найти в интернете: «{question}».\n"
            f"Используй результаты поиска ниже. Если это вопрос — ответь на него; если это слово или тема — объясни, что это. "
            f"Ответь кратко (3–6 предложений) на языке запроса. Если в результатах нет ответа, так и скажи.\n\n=== РЕЗУЛЬТАТЫ ПОИСКА ===\n{body}")


# ---------------- «умный поиск»: несколько источников -> сводка ----------------
STOPW = {"что", "такое", "кто", "такой", "такая", "как", "где", "когда", "почему", "зачем", "какой", "какая", "какие", "это", "для", "или",
         "the", "what", "is", "who", "how", "and", "for", "are", "про", "при", "над", "под"}


def _terms(q):
    return [w[:6] for w in re.findall(r"[\w-]{3,}", q.lower()) if w not in STOPW]


def best_text(text, query, limit):
    """Самые релевантные запросу предложения страницы, но не длиннее limit символов (в исходном порядке)."""
    if len(text) <= limit:
        return text
    terms = _terms(query)
    chunks = [c[:400] for c in re.split(r"(?<=[.!?])\s+", text) if len(c) > 25]
    scored = sorted(((sum(1 for t in terms if t in c.lower()), -i, i, c) for i, c in enumerate(chunks)), reverse=True)
    pick, total = [], 0
    for sc, _, i, c in scored:
        if total + len(c) + 1 > limit:
            continue
        pick.append((i, c)); total += len(c) + 1
    pick.sort()
    return " ".join(c for _, c in pick) or text[:limit]


def wiki_result(query):
    lang = "ru" if re.search("[а-яё]", query, re.I) else "en"
    url = f"https://{lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "generator": "search", "gsrsearch": query, "gsrlimit": 1, "prop": "extracts", "exintro": 1,
        "explaintext": 1, "exchars": 1800, "format": "json", "redirects": 1})
    pages = json.loads(_get(url)).get("query", {}).get("pages", {})
    for p in sorted(pages.values(), key=lambda x: x.get("index", 99)):
        if p.get("extract", "").strip():
            return {"title": "Википедия: " + p["title"], "url": f"https://{lang}.wikipedia.org/wiki/" + urllib.parse.quote(p["title"].replace(" ", "_")),
                    "text": p["extract"].strip()}
    return None


def research(query, n_pages=4, total_chars=3600):
    """Ищет, параллельно читает лучшие страницы и возвращает до 4 источников с выдержками, подходящими под запрос."""
    results = []
    try:
        results = search(query, 6)
    except Exception:
        pass
    wiki_hit = None
    if re.match(r"^\s*(что такое|кто такой|кто такая|what is|who is)", query, re.I) or len(query.split()) <= 3 or len(results) < 2:
        try:
            wiki_hit = wiki_result(query)
        except Exception:
            pass
    cand = [r for r in results if not re.search(r"\.(pdf|zip|exe|mp4|mp3)(\?|$)", r["url"], re.I)][:n_pages]

    def grab(r):
        try:
            return page_text(r["url"], 25000)[1]
        except Exception:
            return ""
    with cf.ThreadPoolExecutor(max_workers=4) as ex:
        texts = list(ex.map(grab, cand))
    srcs = [wiki_hit] if wiki_hit else []
    for r, txt in zip(cand, texts):
        body = txt if len(txt) > 200 else r["snippet"]
        if body:
            srcs.append({"title": r["title"], "url": r["url"], "text": body})
    srcs = srcs[:4]
    per = max(600, total_chars // max(1, len(srcs)))
    for s in srcs:
        s["excerpt"] = best_text(s["text"], query, per)
    return srcs


def build_research_prompt(question, srcs):
    body = "\n\n".join(f"[{i}] {s['title']} — {s['url']}\n{s['excerpt']}" for i, s in enumerate(srcs, 1))
    return (f"Запрос пользователя: «{question}».\n\nНиже выдержки из {len(srcs)} интернет-источников. Составь по ним сводку, как это делают умные ассистенты:\n"
            "1) Начни с короткого вывода в 1–2 предложения.\n"
            "2) Затем дай 3–5 пунктов с главными фактами; после каждого факта поставь номер источника в квадратных скобках, например [1] или [2][3].\n"
            "3) Если источники расходятся или данных не хватает — так и напиши.\n"
            "Используй только информацию из выдержек, ничего не выдумывай, не пересказывай рекламу и меню сайтов. Пиши на языке запроса.\n\n"
            "=== ИСТОЧНИКИ ===\n" + body)
