"""Чтение файлов для вопросов и пересказа: TXT/MD/CSV/JSON/код, DOCX (zip+xml), PDF (pypdf), HTML."""
import html, os, re, zipfile
from pathlib import Path

MAX_BYTES = 25 * 1024 * 1024
MAX_CHARS = 400_000
TEXT_EXT = {".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".log", ".ini", ".cfg", ".yaml", ".yml", ".xml", ".toml", ".py", ".js", ".ts",
            ".java", ".c", ".cpp", ".h", ".cs", ".go", ".rs", ".php", ".sql", ".bat", ".ps1", ".sh", ".css", ".srt", ".rtf", ".tex"}


def _decode(raw: bytes) -> str:
    if raw.count(b"\x00") > len(raw) // 20 and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ValueError("Это не текстовый файл.")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16")
        except UnicodeError:
            pass
    for enc in ("utf-8-sig", "cp1251"):
        try:
            return raw.decode(enc)
        except UnicodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def _docx(path) -> str:
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="replace")
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab/>|<w:br\s*/>|<w:br [^>]*/>", lambda m: "\t" if "tab" in m.group(0) else "\n", xml)
    return html.unescape(re.sub(r"<[^>]+>", "", xml))


def _pptx(path) -> str:
    """Текст всех слайдов (заголовки, надписи, таблицы) и заметок докладчика."""
    def num(n):
        m = re.search(r"(\d+)\.xml$", n)
        return int(m.group(1)) if m else 0
    parts = []
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        for pat in (r"ppt/slides/slide\d+\.xml", r"ppt/notesSlides/notesSlide\d+\.xml"):
            for n in sorted((x for x in names if re.fullmatch(pat, x)), key=num):
                xml = z.read(n).decode("utf-8", errors="replace")
                xml = re.sub(r"</a:p>|<a:br\s*/>", "\n", xml)
                parts.append(html.unescape(re.sub(r"<[^>]+>", "", xml)))
    return "\n\n".join(parts)


_RUN_U = re.compile("[\u0400-\u04ff\u0020-\u007e\u00a0-\u00ff\u2010-\u2030\u2116]{5,}")
_RUN_B = re.compile(rb"[\x20-\x7e\xc0-\xff\xa8\xb8]{5,}")


def _legacy(path) -> str:
    """Старые .doc / .ppt (двоичные): вытаскиваем текстовые куски (UTF-16 и cp1251) — приблизительно, но для поиска фразы хватает."""
    raw = Path(path).read_bytes()[:MAX_BYTES]
    out = []
    for off in (0, 1):
        chunk = raw[off:]
        chunk = chunk[:len(chunk) - len(chunk) % 2]
        out += _RUN_U.findall(chunk.decode("utf-16-le", errors="ignore"))
    out += [m.decode("cp1251", errors="ignore") for m in _RUN_B.findall(raw)]
    return "\n".join(out)


def _pdf(path, max_pages=120) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        raise ValueError("Для чтения PDF не хватает модуля pypdf (он ставится через build.bat).")
    r = PdfReader(str(path))
    if r.is_encrypted:
        try:
            r.decrypt("")
        except Exception:
            raise ValueError("PDF защищён паролем.")
    out = []
    for page in r.pages[:max_pages]:
        out.append(page.extract_text() or "")
        if sum(map(len, out)) > MAX_CHARS:
            break
    return "\n".join(out)


def read_file(path):
    """(текст, примечание). Бросает ValueError/OSError с понятным сообщением."""
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"Файл не найден: {p}")
    if p.stat().st_size > MAX_BYTES:
        raise ValueError("Файл больше 25 МБ — это слишком много для чтения.")
    ext, approx = p.suffix.lower(), ""
    if ext == ".pdf":
        text = _pdf(p)
    elif ext in (".docx", ".docm"):
        text = _docx(p)
    elif ext in (".pptx", ".pptm"):
        text = _pptx(p)
    elif ext in (".doc", ".ppt"):
        text = _legacy(p); approx = " (старый формат %s: текст извлечён приблизительно)" % ext
    elif ext in (".html", ".htm"):
        text = html.unescape(re.sub(r"<(script|style)[^>]*>.*?</\1>|<[^>]+>", " ", _decode(p.read_bytes()), flags=re.S | re.I))
    elif ext in (".xls", ".xlsx", ".zip", ".rar", ".7z", ".exe", ".dll", ".png", ".jpg", ".jpeg", ".gif", ".mp3", ".mp4"):
        raise ValueError(f"Формат {ext} я пока не читаю. Умею: PDF, Word (DOC, DOCX), PowerPoint (PPT, PPTX), TXT, MD, CSV, JSON, код и другие текстовые файлы.")
    else:
        text = _decode(p.read_bytes())
    text = re.sub(r"[ \t\xa0]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    if len(text) < 20:
        raise ValueError("В файле почти нет текста (возможно, это скан без текстового слоя).")
    note = approx
    if len(text) > MAX_CHARS:
        text, note = text[:MAX_CHARS], " (прочитано только начало)"
    return text, note


def chunk_text(text, size=2400):
    """Режет текст на куски до size символов по абзацам и предложениям."""
    parts, cur = [], ""
    for para in re.split(r"\n\s*\n", text):
        for piece in re.split(r"(?<=[.!?])\s+", para) if len(para) > size else [para]:
            piece = piece[:size]
            if len(cur) + len(piece) + 2 > size and cur:
                parts.append(cur); cur = ""
            cur += (("\n\n" if cur else "") + piece)
    if cur:
        parts.append(cur)
    return parts


def pick_chunks(chunks, k=6):
    """Не больше k кусков, равномерно по документу (первый и последний обязательно)."""
    if len(chunks) <= k:
        return chunks
    idx = sorted({round(i * (len(chunks) - 1) / (k - 1)) for i in range(k)})
    return [chunks[i] for i in idx]


def excerpts(docs, question, limit=2800):
    """Выдержки из нескольких документов [(имя, текст)], самые подходящие под вопрос, суммарно не больше limit символов."""
    import web
    if sum(len(t) for _, t in docs) <= limit:
        return "\n\n".join((f"[{n}]\n" if len(docs) > 1 else "") + t for n, t in docs)
    terms = web._terms(question)
    cand = []
    for di, (_, text) in enumerate(docs):
        for i, c in enumerate(x[:400] for x in re.split(r"(?<=[.!?])\s+|\n+", text) if len(x.strip()) > 25):
            low = c.lower()
            cand.append((sum(1 for t in terms if t in low), -di, -i, di, i, c))
    chosen, used = [], 0
    best = sorted(cand, reverse=True)
    if not best or best[0][0] == 0:  # ничего не совпало с вопросом — берём начала документов поровну
        share = limit // len(docs)
        return "\n\n".join((f"[{n}]\n" if len(docs) > 1 else "") + t[:share] for n, t in docs)
    for sc, _, _, di, i, c in best:
        if sc == 0 and chosen:
            break
        if used + len(c) + 1 > limit:
            continue
        chosen.append((di, i, c)); used += len(c) + 1
    chosen.sort()
    out, cur = [], None
    for di, i, c in chosen:
        if di != cur and len(docs) > 1:
            out.append(f"\n[{docs[di][0]}]"); cur = di
        out.append(c)
    return " ".join(out).replace(" \n[", "\n[").strip()
