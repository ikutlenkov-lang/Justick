"""Локальный поиск по файлам ПК: по имени (с нормализацией ё/е, основами слов, типами файлов) и по содержимому."""
import os, re, subprocess, threading, time
from datetime import datetime
from pathlib import Path

import files

SKIP_DIRS = {"node_modules", "__pycache__", "$recycle.bin", "system volume information", "venv", ".venv", "site-packages", "library", "proc", "sys", "dev", "recovery",
             "msocache", "winsxs", "servicing", "softwaredistribution", "installer", "driverstore"}  # системные папки Windows осматриваются, кроме служебных «свалок»
APPDATA_SKIP = {"cache", "cache2", "code cache", "gpucache", "shadercache", "d3dscache", "inetcache", "webcache", "crashpad", "crashdumps", "temp", "tmp", "blob_storage",
                "service worker", "packages", "comms", "history", "thumbnails", "iconcache", "application cache", "dawncache", "grshadercache"}  # в AppData — только главное, без кешей
SYSTEM_LAST = {"windows", "program files", "program files (x86)", "programdata", "appdata"}  # на диске обходятся в последнюю очередь, чтобы личные файлы нашлись раньше
EXT_GROUPS = {
    "doc": {".pdf", ".doc", ".docx", ".txt", ".rtf", ".odt", ".md", ".xls", ".xlsx", ".csv", ".ppt", ".pptx"},
    "img": {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".heic", ".svg", ".tif", ".tiff"},
    "video": {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".flv"},
    "audio": {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".wma"},
    "pres": {".ppt", ".pptx", ".pptm", ".odp"},
    "word": {".doc", ".docx", ".docm"},
    "table": {".xls", ".xlsx", ".csv", ".ods"},
    "archive": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "pdf": {".pdf"},
}
KIND_PATTERNS = [(r"документ\w*", "doc"), (r"фото\w*|картин\w*|изображени\w*|снимк\w*|скриншот\w*", "img"), (r"видео\w*|ролик\w*|фильм\w*", "video"),
                 (r"песн\w*|музык\w*|трек\w*|аудио\w*", "audio"), (r"презентаци\w*|powerpoint|пауэрпоинт\w*", "pres"), (r"ворд\w*|word|вордовск\w*", "word"), (r"таблиц\w*", "table"), (r"архив\w*", "archive"),
                 (r"папк\w*|каталог\w*", "folder"), (r"файл\w*", "file"), (r"pdf", "pdf")]
EXT_RE = re.compile(r"(?:(.+?)\.)?(pdf|docx?|txt|xlsx?|pptx?|rtf|odt|csv|md|jpe?g|png|gif|webp|mp3|mp4|mkv|avi|zip|rar|7z|py|exe|json|log)$")
STOP = set("""мой моя мое мои мою моих мне про о об по на в во с со у из и для называется название названием называющийся имя именем который которая которые где лежит лежат
есть там компьютере компьютер пк ноутбуке диске файле файлах словом слово слова текстом текст последние последний последнюю последнее новые свежие пожалуйста нужен нужна нужно хочу
все всё мною найди поищи ищи покажи мне ещё еще или""".split())
CONTENT_EXT = {".doc", ".docm", ".ppt", ".pptx", ".pptm", ".txt", ".md", ".markdown", ".csv", ".json", ".log", ".ini", ".cfg", ".yaml", ".yml", ".xml", ".py", ".js", ".html", ".htm", ".srt", ".sql", ".bat", ".docx", ".pdf", ".rtf", ".tex"}
RISKY_EXT = {".exe", ".bat", ".cmd", ".com", ".scr", ".msi", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".lnk", ".jar", ".reg", ".hta", ".cpl"}


def norm(s):
    return s.casefold().replace("ё", "е")


def stem(t):
    n = len(t)
    return t if n <= 4 else t[:max(4, n - 2)]


def parse_spec(text):
    """Из фразы вида «курсовая pdf» / «мои фото с моря» делает условия поиска."""
    kinds, exts, tokens, recent = set(), set(), [], False
    for tok in re.findall(r"@?[\w.+#\-]+", norm(text)):
        tok = tok.strip(".-")
        if not tok:
            continue
        if tok in ("@word", "@pres", "@office"):  # служебные метки: искать только в Word / PowerPoint
            kinds |= {"word", "pres"} if tok == "@office" else {tok[1:]}; continue
        if tok in ("последние", "последний", "последнюю", "последнее", "новые", "свежие"):
            recent = True; continue
        if tok in STOP:
            continue
        hit = next((k for rx, k in KIND_PATTERNS if re.fullmatch(rx, tok)), None)
        if hit:
            kinds.add(hit); continue
        m = EXT_RE.fullmatch(tok)
        if m:
            exts.add("." + m.group(2)); 
            if m.group(1):
                tokens.append(m.group(1))
            continue
        tokens.append(tok)
    return {"tokens": tokens, "exts": exts, "kinds": kinds, "recent": recent}


def match_names(name, paths):
    """Какие из найденных файлов подходят под фразу «письмо деду морозу» → индексы лучших совпадений (пусто, если ничего похожего)."""
    skip = {"файл", "файлы", "мой", "моё", "мое", "мою", "тот", "этот", "эту", "тот", "что", "там", "который"}
    toks = [stem(t) for t in re.findall(r"\w+", norm(name).replace("_", " ")) if len(t) >= 3 and t not in skip]
    if not toks:
        return []
    scores = []
    for i, pth in enumerate(paths):
        base = [stem(t) for t in re.findall(r"\w+", norm(Path(pth).stem).replace("_", " ")) if len(t) >= 2]
        hit = sum(1 for t in toks if any(b.startswith(t) or t.startswith(b) for b in base if len(b) >= 3))
        scores.append((hit / len(toks), i))
    best = max(scores)[0] if scores else 0
    return [i for sc, i in scores if sc == best] if best >= 0.6 else []


def default_roots():
    home = Path.home()
    out = []
    for n in ("Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music", "Рабочий стол", "Документы", "Загрузки"):
        p = home / n
        if p.is_dir():
            out.append(p)
    for od in sorted(home.glob("OneDrive*")):
        for n in ("Desktop", "Documents", "Pictures", "Рабочий стол", "Документы", "Изображения"):
            if (od / n).is_dir():
                out.append(od / n)
    uniq = []
    for p in out:
        rp = p.resolve()
        if not any(rp == q or q in rp.parents for q in uniq):
            uniq = [q for q in uniq if rp not in q.parents] + [rp]
    return uniq or [home]


def drives():
    """Все постоянные (не сетевые и не съёмные) диски Windows."""
    if os.name != "nt":
        return []
    import ctypes
    return [Path(f"{c}:\\") for c in "CDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(f"{c}:\\") and ctypes.windll.kernel32.GetDriveTypeW(f"{c}:\\") == 3]


def roots_for(scope):
    """all — весь компьютер: сначала личные папки (быстро), затем все диски; буква — один диск; иначе только личные папки."""
    if scope == "all":
        dr = drives()
        return (default_roots() + dr) if dr else default_roots()
    if re.fullmatch(r"[A-Za-z]", scope or ""):
        return [Path(scope.upper() + ":\\")] if os.name == "nt" else default_roots()
    return default_roots()


def _read_for_search(path, ext, size):
    if ext in (".docx", ".docm"):
        return files._docx(path)
    if ext in (".pptx", ".pptm"):
        return files._pptx(path)
    if ext in (".doc", ".ppt"):
        return files._legacy(path) if size <= 25 * 1024 * 1024 else ""
    if ext == ".pdf":
        return files._pdf(path, max_pages=15) if size <= 15 * 1024 * 1024 else ""
    if size > 8 * 1024 * 1024:
        return ""
    with open(path, "rb") as f:
        return files._decode(f.read(1_500_000))


def _score(spec, name, depth, mtime, now):
    n = norm(name); st = norm(Path(name).stem); toks = spec["tokens"]
    sc = 50 - 2 * depth
    if toks:
        if st == " ".join(toks) or (len(toks) == 1 and st == toks[0]):
            sc += 100
        elif st.startswith(stem(toks[0])):
            sc += 40
        sc += sum(10 for t in toks if re.search(r"(?<!\w)" + re.escape(stem(t)), n))
    age = (now - mtime) / 86400
    sc += 10 if age < 30 else 5 if age < 365 else 0
    return sc


def search(spec, roots, content=False, limit=8, max_seconds=15, stop=None, progress=None, skip=()):
    """Возвращает (результаты, инфо). Результат: dict(path,name,size,mtime,snippet). Каждый корень (диск, папка) сканируется в своём потоке;
    skip — папки, которые уже сканируются отдельно (например, личные папки при обходе диска C)."""
    import concurrent.futures
    t0, now = time.time(), time.time()
    toks = [stem(t) for t in spec["tokens"]]
    exts = set(spec["exts"])
    if not exts:
        for k in spec["kinds"]:
            exts |= EXT_GROUPS.get(k, set())
    want_dirs = "folder" in spec["kinds"]
    phrase_rx = re.compile(r"(?:\W+(?:\w+\W+){0,2}?)".join(re.escape(t) + r"\w*" for t in toks)) if len(toks) >= 2 else None
    lock, state = threading.Lock(), {"scanned": 0, "stopped": "", "where": ""}
    skipset = {os.path.normcase(os.path.normpath(str(x))) for x in skip}

    def scan(root):
        found, cnt = [], 0
        stack = [(Path(root), 0)]
        while stack and not state["stopped"]:
            d, depth = stack.pop()
            try:
                it = list(os.scandir(d))
            except OSError:
                continue
            state["where"] = str(d)
            if depth <= 1:  # системные папки — после всего остального (стек достаёт последним добавленное)
                it.sort(key=lambda e_: 0 if e_.name.lower() in SYSTEM_LAST else 1)
            for e in it:
                if stop and stop():
                    state["stopped"] = "stop"; break
                if time.time() - t0 > max_seconds:
                    state["stopped"] = "time"; break
                name = e.name
                try:
                    isdir = e.is_dir(follow_symlinks=False)
                except OSError:
                    continue
                if isdir:
                    low = name.lower()
                    if low in APPDATA_SKIP and (os.sep + "appdata" + os.sep) in e.path.lower() + os.sep:
                        continue
                    if low == "microsoft" and (os.sep + "appdata" + os.sep + "local" + os.sep) in e.path.lower() + os.sep:
                        continue
                    if depth < 14 and low not in SKIP_DIRS and not name.startswith(".") and not e.is_symlink() and os.path.normcase(e.path) not in skipset:
                        stack.append((Path(e.path), depth + 1))
                    if want_dirs and toks and all(t in norm(name) for t in toks):
                        try:
                            found.append((_score(spec, name, depth, e.stat().st_mtime, now), e.path, "", 0))
                        except OSError:
                            pass
                    continue
                if want_dirs:
                    continue
                cnt += 1
                if cnt >= 400:
                    with lock:
                        state["scanned"] += cnt
                    cnt = 0
                ext = os.path.splitext(name)[1].lower()
                if exts and ext not in exts:
                    continue
                if not content:
                    if toks and not all(t in norm(name) for t in toks):
                        continue
                    try:
                        found.append((_score(spec, name, depth, e.stat().st_mtime, now), e.path, "", 0))
                    except OSError:
                        pass
                    continue
                if ext not in CONTENT_EXT or not toks:
                    continue
                try:
                    size = e.stat().st_size
                    raw = _read_for_search(e.path, ext, size)
                    low = norm(raw)
                except Exception:
                    continue
                hits = sum(1 for t in toks if t in low)
                if hits == len(toks) or (len(toks) >= 4 and hits >= -(-len(toks) * 7 // 10)):
                    pm = phrase_rx.search(low) if phrase_rx and hits == len(toks) else None
                    first = next((t for t in toks if t in low), toks[0])
                    pos = pm.start() if pm else max(0, low.find(first))
                    snip = " ".join(raw[max(0, pos - 60):pos + 140].split())
                    if hits == len(toks):
                        sc = _score(spec, name, depth, e.stat().st_mtime, now) + 5 * min(low.count(toks[0]), 10) + (80 if pm else 0)
                    else:
                        sc = hits * 10 - 1000  # неточное совпадение (часть слов) — берём, только если точных нет
                    found.append((sc, e.path, snip, size))
            if len(found) > 3000:
                break
        with lock:
            state["scanned"] += cnt
        return found

    roots = list(roots)
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(8, len(roots)))) as ex:
        futs = [ex.submit(scan, r) for r in roots]
        pending = set(futs)
        while pending:
            _, pending = concurrent.futures.wait(pending, timeout=1.0)
            if progress:
                try:
                    progress(state["scanned"], state["where"])
                except Exception:
                    pass
    best = {}
    for fu in futs:
        try:
            for item in fu.result():
                k = os.path.normcase(item[1])
                if k not in best or item[0] > best[k][0]:
                    best[k] = item
        except Exception:
            continue
    found = list(best.values())
    partial = False
    if any(x[0] > -500 for x in found):
        found = [x for x in found if x[0] > -500]
    elif found:
        partial = True
    out = []
    for sc, path, snip, _ in sorted(found, key=lambda x: (-x[0], x[1]))[:max(limit, 1)] if not spec["recent"] and toks else \
            sorted(found, key=lambda x: -os.path.getmtime(x[1]))[:limit]:
        try:
            stt = os.stat(path)
        except OSError:
            continue
        out.append({"path": path, "name": os.path.basename(path), "size": stt.st_size, "mtime": stt.st_mtime, "snippet": snip})
    return out, {"scanned": state["scanned"], "stopped": state["stopped"], "total": len(found), "partial": partial, "roots": [Path(r).name or str(r) for r in roots]}


def fmt_size(n):
    for u in ("Б", "КБ", "МБ", "ГБ"):
        if n < 1024 or u == "ГБ":
            return f"{n:.0f} {u}" if u == "Б" else f"{n:.1f} {u}".replace(".0 ", " ")
        n /= 1024


def format_results(results, info, content=False):
    if not results:
        where = ", ".join(dict.fromkeys(info["roots"]))
        extra = " Поиск остановился по времени." if info["stopped"] == "time" else ""
        return (f"Ничего не нашёл (искал в: {where}; проверил файлов: {info['scanned']}).{extra} Попробуй другое слово или скажи «найди на всём компьютере …».")
    lines = [f"🔎 Нашёл {info['total']}" + (f", показываю {len(results)}" if info["total"] > len(results) else "") + ":", ""]
    if info.get("partial"):
        lines[0] = "🔎 Точной фразы не нашёл, но вот файлы, где есть большая часть этих слов (" + str(info["total"]) + "):"
    for i, r in enumerate(results, 1):
        par = "\\".join(Path(r["path"]).parent.parts[-2:])
        when = datetime.fromtimestamp(r["mtime"]).strftime("%d.%m.%Y")
        lines.append(f"{i}. {r['name']} — {par} · {fmt_size(r['size'])} · {when}")
        if r["snippet"]:
            lines.append(f"   …{r['snippet']}…")
    if info["stopped"] == "time":
        lines += ["", "(Поиск остановлен по времени, это не все возможные совпадения.)"]
    lines += ["", "Скажи: «Открой 1», «Покажи папку 2» или «Перескажи 3»."]
    return "\n".join(lines)


def open_path(path):
    if os.name == "nt":
        os.startfile(path)  # noqa
    else:
        subprocess.Popen(["xdg-open", path])


def reveal(path):
    if os.name == "nt":
        subprocess.Popen(["explorer", f"/select,{os.path.normpath(path)}"])
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path)])
