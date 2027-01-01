"""Justick AI Lite — собственное «ядро понимания» без внешних нейросетей.
Двухэтапная схема, всё написано с нуля на стандартной библиотеке:
 1) analyze(): находит в тексте сущности (сайты, программы, папки, ссылки, пути), исправляет опечатки (difflib)
    и маскирует остальное: «открой ютуб» -> «открой <site>»;
 2) NaiveBayes: обучается при старте на шаблонах и определяет намерение (открыть сайт, поиск, папка, программа...).
Модель понимает ТОЛЬКО команды. Обычную болтовню («привет») она не понимает — это задумано."""
import ast, difflib, math, operator, os, platform, re, shutil, subprocess, webbrowser, ctypes, datetime
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import quote_plus

import mathx

SITES = {
    "youtube": "https://www.youtube.com", "ютуб": "https://www.youtube.com", "ютьюб": "https://www.youtube.com",
    "github": "https://github.com", "гитхаб": "https://github.com",
    "google": "https://www.google.com", "гугл": "https://www.google.com",
    "block": "https://block.xyz", "блок": "https://block.xyz",
    "wikipedia": "https://www.wikipedia.org", "википедия": "https://ru.wikipedia.org",
    "reddit": "https://www.reddit.com", "twitch": "https://www.twitch.tv", "твич": "https://www.twitch.tv",
    "telegram": "https://web.telegram.org", "телеграм": "https://web.telegram.org",
    "vk": "https://vk.com", "вк": "https://vk.com", "yandex": "https://ya.ru", "яндекс": "https://ya.ru",
    "minecraft": "https://www.minecraft.net", "майнкрафт": "https://www.minecraft.net",
    "stackoverflow": "https://stackoverflow.com", "huggingface": "https://huggingface.co",
    "gmail": "https://mail.google.com", "почта": "https://mail.google.com", "netflix": "https://www.netflix.com",
    "discord": "https://discord.com/app", "дискорд": "https://discord.com/app", "steam": "https://store.steampowered.com",
    "spotify": "https://open.spotify.com", "спотифай": "https://open.spotify.com", "instagram": "https://www.instagram.com", "инстаграм": "https://www.instagram.com",
    "tiktok": "https://www.tiktok.com", "тикток": "https://www.tiktok.com", "whatsapp": "https://web.whatsapp.com", "ватсап": "https://web.whatsapp.com",
    "twitter": "https://x.com", "твиттер": "https://x.com", "linkedin": "https://www.linkedin.com", "pinterest": "https://www.pinterest.com",
    "amazon": "https://www.amazon.com", "озон": "https://www.ozon.ru", "ozon": "https://www.ozon.ru", "wildberries": "https://www.wildberries.ru",
    "авито": "https://www.avito.ru", "avito": "https://www.avito.ru", "кинопоиск": "https://www.kinopoisk.ru", "хабр": "https://habr.com",
    "notion": "https://www.notion.so", "figma": "https://www.figma.com", "canva": "https://www.canva.com",
}
PROGRAMS = {
    "блокнот": "notepad.exe", "notepad": "notepad.exe", "калькулятор": "calc.exe", "calculator": "calc.exe",
    "calc": "calc.exe", "paint": "mspaint.exe", "пейнт": "mspaint.exe", "проводник": "explorer.exe",
    "explorer": "explorer.exe", "диспетчер задач": "taskmgr.exe", "task manager": "taskmgr.exe",
    "ножницы": "snippingtool.exe", "snipping tool": "snippingtool.exe",
    "параметры": "ms-settings:", "настройки windows": "ms-settings:", "windows settings": "ms-settings:",
}
FOLDERS = {
    "рабочий стол": "Desktop", "рабочего стола": "Desktop", "desktop": "Desktop", "загрузки": "Downloads",
    "downloads": "Downloads", "документы": "Documents", "documents": "Documents", "изображения": "Pictures",
    "картинки": "Pictures", "pictures": "Pictures", "музыка": "Music", "music": "Music", "видео": "Videos", "videos": "Videos",
}
RISKY_EXT = {".exe", ".bat", ".cmd", ".com", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".msi", ".msp",
             ".scr", ".lnk", ".reg", ".hta", ".jar", ".cpl", ".dll", ".py", ".pyw", ".sh"}
TLDS = {"com", "org", "net", "io", "ru", "dev", "ai", "app", "tv", "me", "gg", "xyz", "info", "edu", "gov", "co", "uk", "de", "fr", "by", "ua", "kz", "su", "ly", "to"}
LAUNCH_WORDS = {"запусти", "включи", "launch", "run", "start"}


SITE_SEARCH = {
    "https://www.youtube.com": "https://www.youtube.com/results?search_query={q}",
    "https://github.com": "https://github.com/search?q={q}",
    "https://www.google.com": "https://www.google.com/search?q={q}",
    "https://www.wikipedia.org": "https://en.wikipedia.org/w/index.php?search={q}",
    "https://ru.wikipedia.org": "https://ru.wikipedia.org/w/index.php?search={q}",
    "https://www.reddit.com": "https://www.reddit.com/search/?q={q}",
    "https://stackoverflow.com": "https://stackoverflow.com/search?q={q}",
    "https://ya.ru": "https://yandex.ru/search/?text={q}",
    "https://www.amazon.com": "https://www.amazon.com/s?k={q}",
    "https://open.spotify.com": "https://open.spotify.com/search/{q}",
    "https://www.twitch.tv": "https://www.twitch.tv/search?term={q}",
    "https://huggingface.co": "https://huggingface.co/models?search={q}",
    "https://www.ozon.ru": "https://www.ozon.ru/search/?text={q}",
    "https://www.avito.ru": "https://www.avito.ru/rossiya?q={q}",
    "https://www.kinopoisk.ru": "https://www.kinopoisk.ru/index.php?kp_query={q}",
    "https://habr.com": "https://habr.com/ru/search/?q={q}",
    "https://store.steampowered.com": "https://store.steampowered.com/search/?term={q}",
}

# ---------------- обучающие шаблоны ----------------
V_OPEN = ["открой", "открыть", "открой мне", "перейди на", "перейти на", "зайди на", "зайди в", "запусти", "включи", "покажи",
          "open", "go to", "visit", "launch", "navigate to", "открой сайт", "перейди на сайт", "зайди на сайт", "open site",
          "open website", "go to site", "пожалуйста открой", "please open", "открой страницу", "откройте", "запустите", "перейдите на", "зайдите на", "откройте сайт"]
V_SEARCH = ["найди", "найди информацию о", "найди информацию про", "найди информацию", "найди мне", "поищи", "поищи информацию о",
            "загугли", "погугли", "найти", "search for", "search", "google", "find", "find info about", "find information about",
            "look up", "что такое", "кто такой", "what is", "who is", "найди в интернете", "поищи в интернете", "search the web for", "найдите", "поищите", "найдите информацию о"]
V_PROG = ["запусти", "открой", "включи", "launch", "run", "start", "open", "запусти программу", "открой программу",
          "запусти приложение", "открой приложение", "open app", "launch app", "пожалуйста запусти", "please launch", "запустите", "откройте"]
V_FOLDER = ["открой папку", "открой", "покажи папку", "open folder", "open", "show folder", "открой директорию", "перейди в папку",
            "открой мне папку", "покажи", "open directory", "откройте папку"]
V_PATH = ["открой", "открой папку", "открой файл", "open", "open file", "open folder", "запусти", "run", "launch", "покажи", "откройте", "запустите"]
V_SITESEARCH = ["найди на", "поищи на", "найди в", "поищи в", "найди видео на", "search on", "find on", "search in", "ищи на", "искать на", "найди информацию на"]
V_PLAY = ["включи музыку", "поставь музыку", "включи песню", "поставь песню", "включи видео", "покажи видео", "найди видео", "play music",
          "play", "play video", "watch", "посмотреть", "посмотри", "включи клип", "включи трек", "хочу послушать", "хочу посмотреть"]
V_MAPS = ["маршрут до", "маршрут к", "как добраться до", "как доехать до", "покажи на карте", "найди на карте", "открой карту",
          "на карте", "show on map", "find on map", "directions to", "route to", "map of", "построй маршрут до"]
V_TRANSLATE = ["переведи", "переведи на английский", "переведи на русский", "переведи на английский язык", "переведи на русский язык",
               "translate", "translate to english", "translate to russian", "перевод", "переведи пожалуйста", "как переводится", "how to say"]
V_WEATHER = ["погода", "какая погода", "какая погода в", "погода в", "прогноз погоды", "прогноз погоды в", "weather", "weather in",
             "what is the weather in", "what's the weather", "покажи погоду", "покажи погоду в", "температура в", "что по погоде"]
POWER = ["выключи компьютер", "выключи пк", "выключить компьютер", "shutdown", "shut down", "shut down computer", "перезагрузи компьютер",
         "перезагрузи пк", "перезагрузить компьютер", "restart", "restart computer", "reboot", "заблокируй компьютер", "заблокируй пк",
         "заблокировать компьютер", "lock", "lock screen", "lock computer", "отмени выключение", "отмени перезагрузку", "cancel shutdown"]
V_CALC = ["посчитай", "сколько будет", "вычисли", "реши", "calculate", "compute"]
SYSINFO = ["информация о компьютере", "информацию о компьютере", "покажи информацию о компьютере", "характеристики пк",
           "характеристики компьютера", "информация о системе", "system info", "pc info", "computer info", "информация о пк",
           "сколько оперативной памяти", "сколько свободного места"]
TIME = ["который час", "сколько времени", "сколько сейчас времени", "какое время", "what time is it", "current time", "time",
        "время", "какое сегодня число", "какая сегодня дата", "what is the date", "today's date", "date", "какой сегодня день"]
HELP = ["помощь", "help", "что ты умеешь", "что ты можешь", "команды", "commands", "what can you do", "список команд"]
UNKNOWN = ["привет", "здравствуй", "hello", "hi", "как дела", "how are you", "спасибо", "thanks", "пока", "<w>", "<w> <w>",
           "<w> <w> <w>", "<w> <w> <w> <w>", "<w> <w> <w> <w> <w>"]


def training_set():
    ex = []
    for v in V_OPEN:
        for o in ("<site>", "<url>", "<w>"):
            ex.append((f"{v} {o}", "open_site"))
    for v in V_SEARCH:
        for o in ("<w>", "<w> <w>", "<w> <w> <w>", "<w> <w> <w> <w>", "<site>", "<prog>", "<folder>", "<url>", "<site> <w>"):
            ex.append((f"{v} {o}", "search"))
    for v in V_PROG:
        ex.append((f"{v} <prog>", "program"))
    for v in V_FOLDER:
        ex.append((f"{v} <folder>", "folder"))
    for v in V_PATH:
        ex.append((f"{v} <path>", "path"))
    for v in V_SITESEARCH:
        for o in ("<site> <w>", "<site> <w> <w>", "<site> <w> <w> <w>", "<site> <w> <w> <w> <w>"):
            ex.append((f"{v} {o}", "site_search"))
    for v in V_PLAY:
        for o in ("<w>", "<w> <w>", "<w> <w> <w>", "<w> <w> <w> <w>", "<w> <w> <w> <w> <w>"):
            ex.append((f"{v} {o}", "site_search"))
    for v in V_MAPS:
        for o in ("<w>", "<w> <w>", "<w> <w> <w>", "<w> <w> <w> <w>"):
            ex.append((f"{v} {o}", "maps"))
    for v in V_TRANSLATE:
        for o in ("<w>", "<w> <w>", "<w> <w> <w>", "<w> <w> <w> <w>", "<w> <w> <w> <w> <w> <w>", "<site>", "<prog>"):
            ex.append((f"{v} {o}", "translate"))
    for v in V_WEATHER:
        for o in ("", "<w>", "<w> <w>", "<site>"):
            ex.append(((v + " " + o).strip(), "weather"))
    for v in V_CALC:
        for o in ("<w>", "<w> <w>", "<w> <w> <w>", "<w> <w> <w> <w>", "<w> <w> <w> <w> <w>"):
            ex.append((f"{v} {o}", "calc"))
    for name, lst in (("power", POWER), ("sysinfo", SYSINFO), ("time", TIME), ("help", HELP), ("unknown", UNKNOWN)):
        ex += [(s, name) for s in lst]
    return ex


def norm(w: str) -> str:
    return w.lower().replace("ё", "е")


_EX = training_set()
TRIGGERS = {norm(w) for s, _ in _EX for w in s.split() if not w.startswith("<")}
SEARCH_FILLER = {norm(w) for v in V_SEARCH for w in v.split()} | {"мне", "пожалуйста", "please", "про", "об", "обо", "о", "the", "web", "info"}


class NaiveBayes:
    def __init__(self):
        self.cls = Counter(); self.feat = defaultdict(Counter); self.tot = Counter(); self.vocab = set()

    @staticmethod
    def features(tokens):
        f = []
        for i, t in enumerate(tokens):
            f.append("w:" + t)
            if i == 0:
                f.append("first:" + t)
            if i + 1 < len(tokens):
                f.append("b:" + t + "_" + tokens[i + 1])
            if not t.startswith("<") and len(t) >= 3:
                p = f"#{t}#"
                f += ["c:" + p[j:j + 3] for j in range(len(p) - 2)]
        f.append("n:%d" % min(len(tokens), 6))
        return f

    def fit(self, data):
        for text, c in data:
            self.cls[c] += 1
            for f in self.features(text.split()):
                self.feat[c][f] += 1; self.tot[c] += 1; self.vocab.add(f)
        return self

    def predict(self, tokens):
        fs, n, V = self.features(tokens), sum(self.cls.values()), len(self.vocab) + 1
        scores = {}
        for c in self.cls:
            s = math.log(self.cls[c] / n)
            for f in fs:
                s += math.log((self.feat[c][f] + 0.1) / (self.tot[c] + 0.1 * V))
            scores[c] = s
        m = max(scores.values())
        z = sum(math.exp(v - m) for v in scores.values())
        best = max(scores, key=scores.get)
        return best, math.exp(scores[best] - m) / z


MODEL = NaiveBayes().fit(_EX)

# ---------------- анализ текста ----------------
PATH_RE = re.compile(r'[A-Za-z]:\\[^\r\n"«»<>|?*]*')
URL_RE = re.compile(r"(?:https?://)?(?:[\w-]+\.)+([a-z]{2,6})(?:[/?#]\S*)?", re.I)


@dataclass
class Analysis:
    masked: list = field(default_factory=list)
    spans: list = field(default_factory=list)
    ents: list = field(default_factory=list)
    slots: dict = field(default_factory=dict)
    words: list = field(default_factory=list)
    low: list = field(default_factory=list)
    unknown: list = field(default_factory=list)


def _close(w, keys, cutoff):
    r = difflib.get_close_matches(w, list(keys), n=1, cutoff=cutoff)
    return r[0] if r else None


def analyze(text: str, custom: dict = None) -> Analysis:
    custom = {norm(k): v for k, v in (custom or {}).items()}
    progs = {**PROGRAMS, **custom}
    t = text.strip(); a = Analysis()
    m = PATH_RE.search(t)
    if m:
        a.slots["path"] = m.group(0).strip().rstrip(".!?,;")
        t = t[:m.start()] + " PATHTOKEN " + t[m.end():]
    m = URL_RE.search(t)
    if m and m.group(1).lower() in TLDS:
        a.slots["url"] = m.group(0).rstrip(".,!?")
        t = t[:m.start()] + " URLTOKEN " + t[m.end():]
    a.words = re.findall(r"[\w'+#-]+", t)
    a.low = [norm(w) for w in a.words]
    single = {k: ("prog", k) for k in progs if " " not in k}
    single.update({k: ("folder", k) for k in FOLDERS if " " not in k})
    single.update({k: ("site", k) for k in SITES})
    i, n_words = 0, len(a.words)
    while i < n_words:
        w = a.words[i]
        if w in ("PATHTOKEN", "URLTOKEN"):
            a.masked.append("<path>" if w == "PATHTOKEN" else "<url>"); a.spans.append((i, i + 1)); i += 1; continue
        done = False
        for n in (3, 2, 1):
            ph = " ".join(a.low[i:i + n])
            if i + n > n_words:
                continue
            for kind, table in (("prog", progs), ("folder", FOLDERS), ("site", SITES)):
                if ph in table:
                    a.masked.append(f"<{kind}>"); a.ents.append((kind, ph)); a.spans.append((i, i + n)); i += n; done = True; break
            if done:
                break
        if done:
            continue
        lw = a.low[i]
        a.spans.append((i, i + 1))
        if lw in TRIGGERS:
            a.masked.append(lw)
        else:
            tr = _close(lw, TRIGGERS, 0.86) if len(lw) >= 5 else None
            en = _close(lw, single, 0.8) if len(lw) >= 4 else None
            if tr and not en:
                a.masked.append(tr)
            elif en:
                kind, key = single[en]; a.masked.append(f"<{kind}>"); a.ents.append((kind, en))
            else:
                a.masked.append("<w>"); a.unknown.append(w)
        i += 1
    return a


# ---------------- действия ----------------
@dataclass
class Plan:
    run: Callable[[], str]
    confirm: Optional[str] = None
    intent: str = ""
    web_query: str = ""
    payload: str = ""
    summarize: bool = False  # True — по web_query отвечает модель со сводкой; False — движок просто открывает Google


def shell_open(target: str):
    if os.name == "nt":
        os.startfile(target)  # noqa
    else:
        subprocess.Popen(["xdg-open", target])


def get_system_info() -> str:
    lines = [f"ОС: {platform.system()} {platform.release()} ({platform.version()})",
             f"Процессор: {platform.processor() or platform.machine()}", f"Логических ядер: {os.cpu_count()}"]
    if os.name == "nt":
        class MS(ctypes.Structure):
            _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong), ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong),
                        ("tpf", ctypes.c_ulonglong), ("apf", ctypes.c_ulonglong), ("tv", ctypes.c_ulonglong),
                        ("av", ctypes.c_ulonglong), ("ae", ctypes.c_ulonglong)]
        ms = MS(); ms.l = ctypes.sizeof(MS); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
        lines.append(f"ОЗУ: {ms.tp/2**30:.1f} ГБ всего, {ms.ap/2**30:.1f} ГБ свободно")
    root = os.path.abspath(os.sep); d = shutil.disk_usage(root)
    lines.append(f"Диск {root}: {d.total/2**30:.0f} ГБ всего, {d.free/2**30:.0f} ГБ свободно")
    return "\n".join(lines)


DAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"]


def now_text() -> str:
    n = datetime.datetime.now()
    return f"Сейчас {n:%H:%M}, {DAYS[n.weekday()]}, {n.day} {MONTHS[n.month-1]} {n.year}"


HELP_TEXT = ("Я Justick AI Lite — крошечный ассистент, который понимает только команды (RU/EN):\n"
             "• Сайты: «Открой YouTube», «Перейди на GitHub», «Открой сайт BLOCK», «Открой example.com»\n"
             "• Поиск: «Найди информацию о Minecraft», «Загугли …», «Найди на YouTube котиков», «Найди на GitHub requests», «Включи музыку lofi»\n"
             "• Программы: «Запусти блокнот / калькулятор / paint / проводник / диспетчер задач»\n"
             "• Папки и файлы: «Открой папку Загрузки», «Открой C:\\путь\\файл.txt»\n"
             "• Карты: «Маршрут до Красной площади» · Переводчик: «Переведи привет на английский» · Погода: «Какая погода в Минске»\n"
             "• Калькулятор: «Посчитай 12 * (3 + 4)» или просто «2+2*5»\n"
             "• Компьютер: «Информация о компьютере», «Который час», «Заблокируй компьютер», «Выключи компьютер» (с подтверждением)\n"
             "Опасные файлы (.exe, .bat, .ps1…), выключение и свои программы — только после подтверждения.")
UNKNOWN_TEXT = "Не понял. Я знаю только команды, например: «Открой YouTube» или «Найди информацию о Minecraft». Напиши «помощь»."


def resolve_folder(key_or_path: str):
    k = norm(key_or_path)
    if k in FOLDERS:
        for base in (Path.home(), Path.home() / "OneDrive"):
            p = base / FOLDERS[k]
            if p.is_dir():
                return p
        return None
    p = Path(os.path.expandvars(os.path.expanduser(key_or_path.strip().strip('"'))))
    return p if p.is_dir() else None



def _fill(verbs, extra=()):
    return {norm(w) for v in verbs for w in v.split()} | {"про", "о", "об", "обо", "на", "в", "мне", "пожалуйста", "please", "the", "a", "for", "to", "in", "me"} | set(extra)


FILL_SITE = _fill(V_SITESEARCH + V_PLAY, {"видео", "клип", "песню", "музыку"})
FILL_MAPS = _fill(V_MAPS)
FILL_TR = _fill(V_TRANSLATE, {"язык", "english", "russian"})
FILL_WEATHER = _fill(V_WEATHER + V_SEARCH, {"погоду"})
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
       ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv, ast.Pow: operator.pow}


def query_after(a, filler, drop_site=False):
    """Хвост запроса: пропускаем ведущие служебные слова (и первый сайт), остальное — это сам запрос."""
    out, leading, dropped = [], True, False
    for tok, (st, en) in zip(a.masked, a.spans):
        if leading:
            if not tok.startswith("<") and tok in filler:
                continue
            if tok == "<site>" and drop_site and not dropped:
                dropped = True
                continue
            leading = False
        out.extend(a.words[st:en])
    return " ".join(out).strip()


def safe_eval(expr: str):
    e = expr.lower().strip().rstrip("?=! ")
    for k, v in ((" умножить на ", "*"), (" разделить на ", "/"), (" в степени ", "**"), (" плюс ", "+"), (" минус ", "-"), ("×", "*"), ("÷", "/"), ("^", "**"), (":", "/")):
        e = e.replace(k, v)
    e = re.sub(r"(?<=[\d)\s])[xх](?=[\d(\s])", "*", e)
    e = re.sub(r"(?<=\d),(?=\d)", ".", e)
    if not e or len(e) > 120 or not re.fullmatch(r"[\d\s+\-*/().%]+", e):
        raise ValueError("bad expression")

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.UAdd, ast.USub)):
            v = ev(n.operand)
            return v if isinstance(n.op, ast.UAdd) else -v
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            x, y = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and (abs(y) > 256 or abs(x) > 1e9):
                raise ValueError("too big")
            return OPS[type(n.op)](x, y)
        raise ValueError("bad node")
    v = ev(ast.parse(e, mode="eval"))
    return e, (int(v) if float(v).is_integer() and abs(v) < 1e15 else float(f"{v:.10g}"))


def _sys(args):
    flags = 0x08000000 if os.name == "nt" else 0
    subprocess.run(args, creationflags=flags, check=False)


def _lock():
    if os.name == "nt":
        ctypes.windll.user32.LockWorkStation()


EXPLICIT_WEB_RE = re.compile(
    r"^\s*(?:пожалуйста[,\s]+|please\s+)?(?:найди|найти|найдите|поищи|поищите|ищи|search|find|look\s+up)\s+(?:мне\s+)?(?:это\s+)?"
    r"(?:в\s+(?:интернете|интернет|сети|инете|вебе)|on\s+the\s+(?:web|internet)|online)\s*[,:;\-—]*\s*(?P<q>.+?)\s*$", re.I | re.S)
EXPLICIT_WEB_TAIL_RE = re.compile(
    r"^\s*(?P<q>.+?)\s*[,;]?\s*(?:найди|поищи|ищи)\s+(?:это\s+|её\s+|его\s+)?(?:в\s+(?:интернете|интернет|сети|инете)|online)\s*[.!]?\s*$", re.I | re.S)

REMEMBER_RE = re.compile(r"^\s*(?:пожалуйста[,\s]+|please\s+)?(?:запомни|запиши\s+в\s+память|запиши\s+себе|remember)[:,\s]+(?:что\s+|that\s+)?(?P<t>.+?)\s*$", re.I | re.S)
RECALL_RE = re.compile(r"^\s*(?:что\s+ты\s+(?:обо\s+мне\s+)?(?:знаешь|помнишь)(?:\s+обо\s+мне)?|что\s+ты\s+знаешь\s+про\s+меня|покажи\s+(?:мою\s+)?память|мои\s+факты|what\s+do\s+you\s+(?:know|remember)(?:\s+about\s+me)?)\s*[?!.]*\s*$", re.I)
FORGET_RE = re.compile(r"^\s*(?:пожалуйста[,\s]+)?(?:забудь|удали\s+из\s+памяти|очисти\s+память|forget)\s*(?P<t>.*?)\s*[.!]*\s*$", re.I)
FILE_SUM_RE = re.compile(r"^\s*(?:пожалуйста\s+)?(?:перескажи(?:\s+мне)?|прочитай|прочти|суммаризируй|summari[sz]e|read)\s+(?:мне\s+)?(?:файл|документ|file|document)\s+(?P<p>.+?)\s*$", re.I)
SUMMARY_RE = re.compile(r"перескаж|пересказ|кратко|суммариз|выжимк|о\s+чём|о\s+чем|главное|summar|tl;?dr|в\s+двух\s+словах", re.I)

FACT_PATTERNS = [
    (re.compile(r"\bменя\s+зовут\s+([A-Za-zА-Яа-яЁё\-]{2,25})", re.I), "Пользователя зовут {}"),
    (re.compile(r"\bмне\s+(\d{1,2})\s+(?:лет|год|года)\b", re.I), "Пользователю {} лет"),
    (re.compile(r"\bя\s+живу\s+в\s+([A-Za-zА-Яа-яЁё\- ]{2,30}?)\s*(?:[.,!?]|$)", re.I), "Живёт в {}"),
    (re.compile(r"\bя\s+учусь\s+(.{3,60}?)\s*(?:[.,!?]|$)", re.I), "Учится: {}"),
    (re.compile(r"\bя\s+работаю\s+(.{3,60}?)\s*(?:[.,!?]|$)", re.I), "Работает: {}"),
    (re.compile(r"\bмне\s+нравится\s+(.{2,60}?)\s*(?:[.,!?]|$)", re.I), "Нравится: {}"),
    (re.compile(r"\bя\s+люблю\s+(.{2,60}?)\s*(?:[.,!?]|$)", re.I), "Любит: {}"),
    (re.compile(r"\bmy\s+name\s+is\s+([A-Za-z\-]{2,25})", re.I), "User's name is {}"),
    (re.compile(r"\bi\s+live\s+in\s+([A-Za-z\- ]{2,30}?)\s*(?:[.,!?]|$)", re.I), "Lives in {}"),
    (re.compile(r"\bi\s+am\s+(\d{1,2})\s+years\s+old", re.I), "User is {} years old"),
    (re.compile(r"\bi\s+like\s+(.{2,60}?)\s*(?:[.,!?]|$)", re.I), "Likes: {}"),
]


LOCAL_MARK = r"(?:мо[йяеию]\w*|у\s+меня|на\s+(?:моём\s+|моем\s+)?(?:компьютере|пк|ноутбуке|диске)|локальн\w+)"
FILE_KIND = r"(?:файл\w*|папк\w*|каталог\w*|документ\w*|фото\w*|картин\w*|изображени\w*|снимк\w*|скриншот\w*|видео\w*|ролик\w*|презентаци\w*|таблиц\w*|песн\w*|музык\w*|архив\w*|pdf)"
FIND_VERB = r"(?:найди|найти|поищи|ищи|покажи|где(?:\s+(?:мой|моя|моё|мое|мои))?(?:\s+лежит)?)"
CONTENT_FIND_RE = re.compile(r"^\s*(?:пожалуйста[,\s]+)?(?:найди|найти|поищи|ищи)\s+(?:мне\s+)?(?:на\s+(?:моём\s+|моем\s+)?(?:компьютере|пк|ноутбуке)\s+)?"
                             r"(?:в\s+(?:моих\s+)?(?:файлах|документах|текстах)|файл\w*\s+(?:где\s+(?:написано|есть|упоминается)|в\s+которых|со\s+словами?|содержащ\w+|с\s+текстом))"
                             r"\s*(?:слово|слова|текст|фразу)?\s*[:\-—]?\s*[«\"']?(?P<q>.+?)[»\"']?\s*$", re.I)
FILE_FIND_RE = re.compile(r"^\s*(?:пожалуйста[,\s]+)?" + FIND_VERB + r"\s+(?:мне\s+)?(?:(?:на|в)\s+(?:моём\s+|моем\s+)?(?:компьютере|пк|ноутбуке|диске\s*[A-Za-z]?:?|рабочем\s+столе|документах|загрузках)\s+)?(?:(?:мо[йяеию]\w*|все|последни\w+|нов\w+)\s+)*(?P<t>" + FILE_KIND + r"\b.*)$", re.I)
LOCAL_ANY_RE = re.compile(r"^\s*(?:пожалуйста[,\s]+)?(?:найди|найти|поищи|ищи)\s+(?:мне\s+)?(?:на\s+(?:моём\s+|моем\s+)?(?:компьютере|пк|ноутбуке)|у\s+меня\s+на\s+(?:компьютере|пк|диске))\s+(?P<t>.+?)\s*$", re.I)
SCOPE_ALL_RE = re.compile(r"\b(?:везде|на\s+всех\s+дисках|по\s+всему\s+(?:компьютеру|пк)|на\s+всём\s+(?:компьютере|пк)|на\s+всем\s+(?:компьютере|пк))\b", re.I)
SCOPE_USER_RE = re.compile(r"\b(?:только\s+)?(?:в\s+(?:моих\s+)?(?:документах|загрузках|папках|личных\s+папках)|на\s+рабочем\s+столе)\b", re.I)
SCOPE_DRIVE_RE = re.compile(r"\bна\s+диске\s+([A-Za-z])\b:?", re.I)
_ORD_FORMS = ["первый первая первое первую первого первой первым первому", "второй вторая второе вторую второго вторым второму", "третий третья третье третью третьего третьей третьим третьему",
              "четвертый четвертая четвертое четвертую четвертого четвертым четвертому", "пятый пятая пятое пятую пятого пятым пятому", "шестой шестая шестое шестую шестого шестым шестому",
              "седьмой седьмая седьмое седьмую седьмого седьмым седьмому", "восьмой восьмая восьмое восьмую восьмого восьмым восьмому", "девятый девятая девятое девятую девятого девятым девятому",
              "десятый десятая десятое десятую десятого десятым десятому"]
ORD_WORDS = {w: i for i, forms in enumerate(_ORD_FORMS, 1) for w in forms.split()}
LAST_WORDS = set("последний последняя последнее последнюю последнего последней последним последнему".split())
CARD_WORDS = {"один": 1, "одна": 1, "одно": 1, "два": 2, "две": 2, "три": 3, "четыре": 4, "пять": 5, "шесть": 6, "семь": 7, "восемь": 8, "девять": 9, "десять": 10}
_NOUN = r"(?:файл\w*|вариант\w*|результат\w*|документ\w*|пункт\w*|письм\w*|ссылк\w*|номер\w*)"
_REF = r"(?:номер\s+|№\s*|#)?(?P<ref>\d{1,2}(?:-?[а-я]{1,3})?|[а-я]+)"
_PRE = r"^\s*(?:пожалуйста[,\s]+)?(?:(?:а|ну|давай|теперь|тогда)[,\s]+)*"
_TAIL = r"(?:\s+" + _NOUN + r")?(?:[,\s]+(?:пожалуйста|пожалуй))?\s*[.!?]*\s*$"
FOUND_RES = [
    ("folder", re.compile(_PRE + r"(?:покажи|открой|открыть|open)\s+(?:(?:папку|папка|каталог|folder)\s+(?:(?:с|у|от|для)\s+)?|где\s+лежит\s+)(?:" + _NOUN + r"\s+)?" + _REF + _TAIL, re.I)),
    ("summary", re.compile(_PRE + r"(?:перескажи|прочитай|прочти|суммаризируй)\s+(?:мне\s+)?(?:" + _NOUN + r"\s+)?" + _REF + _TAIL, re.I)),
    ("attach", re.compile(_PRE + r"(?:прикрепи|добавь|загрузи)\s+(?:" + _NOUN + r"\s+)?" + _REF + _TAIL, re.I)),
    ("open", re.compile(_PRE + r"(?:открой|открыть|запусти|включи|покажи|open)\s+(?:мне\s+)?(?:" + _NOUN + r"\s+)?" + _REF + _TAIL, re.I)),
]
BARE_OPEN_RE = re.compile(_PRE + r"(?:(?P<noun>" + _NOUN + r")\s+)?" + _REF + _TAIL, re.I)
OPEN_NAME_RE = re.compile(_PRE + r"(?:открой|открыть|запусти|включи|покажи|open)\s+(?:мне\s+)?(?P<n>.+?)\s*[.!?]*\s*$", re.I)


def _ref_value(tok):
    tok = tok.lower().replace("ё", "е")
    m = re.match(r"^(\d{1,2})(?:-?[а-я]{1,3})?$", tok)
    if m:
        return int(m.group(1))
    if tok in ORD_WORDS:
        return ORD_WORDS[tok]
    if tok in LAST_WORDS:
        return -1
    return CARD_WORDS.get(tok)


def parse_found_cmd(text):
    """«Открой 2», «Открой второй вариант», «Покажи папку с третьим», «Перескажи последний», просто «второй вариант» →
    (действие, номер). Номер −1 означает «последний». Работает, если до этого был поиск файлов."""
    t = text.lower().replace("ё", "е")
    for act, rx in FOUND_RES:
        m = rx.match(t)
        if m:
            v = _ref_value(m.group("ref"))
            if v is not None and (v == -1 or 1 <= v <= 99):
                return act, v
    m = BARE_OPEN_RE.match(t)
    if m:
        v = _ref_value(m.group("ref"))
        if v is not None and (v == -1 or 1 <= v <= 99) and (m.group("noun") or m.group("ref") in ORD_WORDS or m.group("ref") in LAST_WORDS):
            return "open", v
    return None


def open_name(text):
    """«Открой письмо Деду Морозу» → «письмо деду морозу» (что именно просят открыть) или None."""
    m = OPEN_NAME_RE.match(text.lower().replace("ё", "е"))
    return m.group("n").strip() if m else None


CF_HEAD_RE = re.compile(r"^\s*(?:пожалуйста[,\s]+)?(?:найди|найти|поищи|ищи|отыщи|покажи)\s+(?:мне\s+)?(?P<rest>.+?)\s*$", re.I | re.S)
CF_TRIG_RE = re.compile(r"(?:^|[\s,:;\-—])(?P<trig>в\s+котор\w+|где(?:\s+я)?|со\s+словами?|содержащ\w+|с\s+текстом|с\s+фразой|внутри\s+котор\w+|с\s+надписью)\s+", re.I)
CF_VERB_RE = re.compile(r"^(?:есть|написано|написан\w*|упоминается|упоминаются|встречается|указано|сказано|говорится|стоит|слово|слова|фраза|фразу|текст|надпись|писал\w*)\b|^[«\"“„']", re.I)
CF_FILL_RE = re.compile(r"^(?:есть|написано|написан\w*|упоминается|упоминаются|встречается|указано|сказано|говорится|стоит|слово|слова|словом|словами|фраза|фразу|фразой|текст|текстом|надпись|надписью|предложение|что|я|писал\w*|пишется)\b[\s,:—\-]*", re.I)
CF_NOUN_RE = re.compile(r"файл|документ|презентаци|ворд|word|powerpoint|пауэр|повер|слайд|вордовск", re.I)


def content_phrase(text):
    """«Найди файл, в котором написано "Буду рад денежному призу"» → «буду рад денежному призу» (искать внутри Word, PowerPoint и др.); «ворд» / «презентация» сужают поиск (метки @word / @pres)."""
    m = CF_HEAD_RE.match(text)
    if not m:
        return None
    rest = m.group("rest")
    tm = CF_TRIG_RE.search(rest)
    if not tm:
        return None
    head, tail, trig = rest[:tm.start()], rest[tm.end():], tm.group("trig").lower()
    weak = trig.startswith(("где", "в котор"))
    if weak and not CF_VERB_RE.match(tail.strip()):
        return None  # «найди файл где лежит курсовая» — это поиск по имени, а не по содержимому
    if not CF_NOUN_RE.search(head) and not (not head.strip() and trig.startswith("где")):
        return None
    mq = re.search(r"[«\"“„'](.+?)[»\"”']", tail, re.S)
    if mq:
        q = mq.group(1)
    else:
        q = tail.strip()
        while True:
            new = CF_FILL_RE.sub("", q, count=1)
            if new == q:
                break
            q = new
    q = " ".join(q.strip(" .,!?…\"'«»“”„").split())
    if len(q) < 2:
        return None
    hl = head.lower()
    pres = re.search(r"презентаци|powerpoint|пауэр|повер|слайд", hl)
    word = re.search(r"ворд|word|вордовск|документ", hl)
    mark = "@pres" if pres and not word else "@word" if word and not pres else "@office" if pres and word else ""
    return (q + " " + mark).strip()  # без уточнения «ворд/презентация» ищем во всех читаемых типах (Word, PowerPoint, PDF, текстовые)


def local_find(text):
    """Фразы про поиск файлов на ПК → payload «режим<TAB>область<TAB>запрос» или None."""
    mode, t = "name", None
    cp = content_phrase(text)
    m = None if cp else CONTENT_FIND_RE.match(text)
    if cp:
        mode, t = "content", cp
    elif m:
        mode, t = "content", m.group("q")
    else:
        m = FILE_FIND_RE.match(text)
        if m:
            t = m.group("t")
            first = re.match(r"\w+", t).group(0).lower()
            if not re.match(r"(?:файл|папк|каталог)", first) and not re.search(LOCAL_MARK, text, re.I):
                return None  # «найди фото кота» без «мои/на компьютере» — это скорее веб-запрос
        else:
            m = LOCAL_ANY_RE.match(text)
            if m:
                t = m.group("t")
    if t is None:
        return None
    scope = "all"  # по умолчанию — весь компьютер (все диски); сузить: «в документах / на рабочем столе / на диске D»
    if SCOPE_USER_RE.search(text):
        scope = "user"; t = SCOPE_USER_RE.sub(" ", t)
    if SCOPE_ALL_RE.search(text):
        scope = "all"; t = SCOPE_ALL_RE.sub(" ", t)
    d = SCOPE_DRIVE_RE.search(text)
    if d:
        scope = d.group(1).upper(); t = SCOPE_DRIVE_RE.sub(" ", t)
    return f"{mode}\t{scope}\t{' '.join(t.split())}"


FACT_START_RE = re.compile(r"^\s*(?:(?:привет|здравствуй\w*|добрый\s+\w+|hello|hi)[,!.\s]+)?(?:меня\s+зовут|мне\s+\d|я\s+(?:живу|учусь|работаю|люблю)|мне\s+нравится|my\s+name\s+is|i\s+(?:live|am\s+\d|like))", re.I)


WEB_SUM_RE = re.compile(r"сводк|перескаж|суммариз|кратко|коротко|расскаж|summar|с\s+источниками", re.I)
WEB_SUM_LEAD_RE = re.compile(r"^(?:и\s+)?(?:(?:перескажи|расскажи|сделай\s+сводку|дай\s+сводку|сделай\s+краткую\s+сводку)(?:\s+мне)?|кратко|коротко)\s*[,:\-—]?\s*(?:про|о|об|что\s+такое)?\s*", re.I)


def extract_facts(text):
    """Факты о пользователе, которые он сам сообщил («меня зовут…», «мне 15 лет», «я живу в…»). Вопросы пропускаем."""
    if text.strip().endswith("?"):
        return []
    out = []
    for rx, tpl in FACT_PATTERNS:
        m = rx.search(text)
        if m:
            v = m.group(1).strip(" .,!?")
            out.append(tpl.format(v[:1].upper() + v[1:] if tpl.startswith(("Пользователя зовут", "User's name")) else v))
    return out


CALC_RE = re.compile(r"^[\d\s+\-*/().,^%xх:÷]+$", re.I)


def _open_url(url, label):
    def run():
        webbrowser.open(url)
        return f"Открываю {label}"
    return Plan(run, intent="open_site")


def _calc_plan(expr):
    def run():
        try:
            e, v = mathx.calc(expr)
        except ZeroDivisionError:
            return "Делить на ноль нельзя."
        except OverflowError:
            return "Слишком большое число, такое я не потяну."
        except Exception:
            return "Не смог посчитать. Пример: «Посчитай 12 * (3 + 4)» или «двенадцать плюс двенадцать»."
        return f"{e} = {mathx.show(v)}"
    return Plan(run, intent="calc")


def _calc_plan_old(expr):
    def run():
        try:
            e, v = safe_eval(expr)
        except ZeroDivisionError:
            return "Делить на ноль нельзя."
        except Exception:
            return "Не смог посчитать. Пример: «Посчитай 12 * (3 + 4)»."
        return f"{e.replace('**', '^')} = {v}"
    return Plan(run, intent="calc")


def interpret(text: str, custom: dict = None, threshold: float = 0.6) -> Plan:
    if mathx.detect(text):  # любой пример: «12 плюс 12», «двенадцать плюс двенадцать», «корень из 144», «15 процентов от 200»
        return _calc_plan(text)
    if CALC_RE.match(text.strip()) and re.search(r"\d", text) and re.search(r"[+\-*/^%xх:÷]", text.strip().lstrip("+-")):
        return _calc_plan(text.strip())
    m = REMEMBER_RE.match(text)
    if m:
        return Plan(lambda: "", intent="remember", payload=m.group("t").strip())
    if RECALL_RE.match(text):
        return Plan(lambda: "", intent="recall")
    m = FORGET_RE.match(text)
    if m and (m.group("t") or re.match(r"^\s*(?:очисти\s+память)", text, re.I)):
        t = m.group("t").strip()
        return Plan(lambda: "", intent="forget", payload="*" if not t or re.fullmatch(r"(?:всё|все|всю\s+память|память|everything|all)", t, re.I) else t)
    m = FILE_SUM_RE.match(text)
    if m:
        return Plan(lambda: "", intent="file_summary", payload=m.group("p").strip(' "«»\''))
    if "в интернете" not in text.lower() and "в сети" not in text.lower():
        lf = local_find(text)
        if lf:
            return Plan(lambda: "", intent="file_find", payload=lf)
    if FACT_START_RE.match(text) and extract_facts(text):  # «Меня зовут …», «Я живу в …» — это рассказ о себе, а не команда
        return Plan(lambda: UNKNOWN_TEXT, intent="unknown")
    m = EXPLICIT_WEB_RE.match(text) or EXPLICIT_WEB_TAIL_RE.match(text)
    if m:
        q = m.group("q").strip(" «»\"'")
        if q:
            summ = bool(WEB_SUM_RE.search(q))
            if summ:
                q = WEB_SUM_LEAD_RE.sub("", q).strip() or q
            return Plan(lambda: (webbrowser.open("https://www.google.com/search?q=" + quote_plus(q)), f"Ищу в Google: «{q}»")[1],
                        intent="search", web_query=q, summarize=summ)
    a = analyze(text, custom)
    if not a.words:
        return Plan(lambda: UNKNOWN_TEXT, intent="unknown")
    intent, conf = MODEL.predict(a.masked)
    if conf < threshold:
        intent = "unknown"
    if intent == "unknown":
        return Plan(lambda: UNKNOWN_TEXT, intent=intent)
    if intent == "help":
        return Plan(lambda: HELP_TEXT, intent=intent)
    if intent == "time":
        return Plan(now_text, intent=intent)
    if intent == "sysinfo":
        return Plan(get_system_info, intent=intent)
    if intent == "open_site":
        if "url" in a.slots:
            u = a.slots["url"]; u = u if u.lower().startswith("http") else "https://" + u
            return _open_url(u, u)
        sites = [k for kd, k in a.ents if kd == "site"]
        if sites:
            return _open_url(SITES[sites[0]], f"{sites[0]} ({SITES[sites[0]]})")
        launching = bool(a.low and a.low[0] in LAUNCH_WORDS)
        if len(a.unknown) == 1 and re.fullmatch(r"[A-Za-z0-9-]+", a.unknown[0]) and not launching:
            u = f"https://www.{a.unknown[0].lower()}.com"
            return _open_url(u, f"{a.unknown[0]} — адрес угадан: {u}")
        what = " ".join(a.unknown) or text
        return Plan(lambda: f"Не знаю «{what}»: это не сайт и не программа из списка разрешённых.", intent=intent)
    if intent == "site_search":
        key = next((k for kd, k in a.ents if kd == "site"), "youtube")
        q = query_after(a, FILL_SITE, drop_site=True)
        if not q:
            return Plan(lambda: "Что искать? Например: «Найди на YouTube котиков» или «Включи музыку lofi».", intent=intent)
        base = SITES[key]
        tpl = SITE_SEARCH.get(base) or ("https://www.google.com/search?q=site%3A" + re.sub(r"^https?://(www\.)?", "", base).split("/")[0] + "+{q}")
        url = tpl.replace("{q}", quote_plus(q))
        return Plan(lambda: (webbrowser.open(url), f"Ищу «{q}» на {key}")[1], intent=intent)
    if intent == "maps":
        q = query_after(a, FILL_MAPS)
        url = "https://www.google.com/maps/search/?api=1&query=" + quote_plus(q) if q else "https://www.google.com/maps"
        return Plan(lambda: (webbrowser.open(url), f"Открываю карту: {q}" if q else "Открываю карты")[1], intent=intent)
    if intent == "translate":
        q = query_after(a, FILL_TR)
        low = " ".join(a.low)
        tl = "en" if re.search(r"англ|english", low) and not re.search(r"на русск|to russian", low) else ("ru" if re.search(r"русск|russian", low) else None)
        q = re.sub(r"\s+(?:на|to|in|into)\s+(?:английск\w*|русск\w*|english|russian)(?:\s+язык\w*)?$", "", q, flags=re.I).strip()
        if not q:
            return Plan(lambda: "Что перевести? Например: «Переведи привет на английский».", intent=intent)
        tl = tl or ("en" if re.search("[а-яё]", q, re.I) else "ru")
        url = f"https://translate.google.com/?sl=auto&tl={tl}&text={quote_plus(q)}&op=translate"
        return Plan(lambda: (webbrowser.open(url), f"Открываю переводчик: «{q}» → {tl}")[1], intent=intent)
    if intent == "weather":
        q = query_after(a, FILL_WEATHER)
        cyr = bool(re.search("[а-яё]", text, re.I)) or not re.search("[a-z]", text, re.I)
        query = (("погода " if cyr else "weather ") + q).strip()
        return Plan(lambda: (webbrowser.open("https://www.google.com/search?q=" + quote_plus(query)), f"Смотрю погоду: {query}")[1], intent=intent)
    if intent == "power":
        low = " ".join(a.low)
        if re.search(r"заблок|lock", low):
            return Plan(lambda: (_lock(), "Блокирую компьютер")[1], intent=intent)
        if re.search(r"отмен|cancel", low):
            return Plan(lambda: (_sys(["shutdown", "/a"]), "Отменил запланированное выключение/перезагрузку")[1], intent=intent)
        if re.search(r"перезагр|restart|reboot", low):
            return Plan(lambda: (_sys(["shutdown", "/r", "/t", "30"]), "Перезагрузка через 30 секунд. Чтобы отменить, напиши «отмени выключение».")[1],
                        "Перезагрузить компьютер через 30 секунд?\n\nНесохранённые данные могут пропасть.", intent)
        if re.search(r"выключ|shut", low):
            return Plan(lambda: (_sys(["shutdown", "/s", "/t", "30"]), "Выключение через 30 секунд. Чтобы отменить, напиши «отмени выключение».")[1],
                        "Выключить компьютер через 30 секунд?\n\nНесохранённые данные могут пропасть.", intent)
        return Plan(lambda: UNKNOWN_TEXT, intent="unknown")
    if intent == "calc":
        if not re.search(r"\d", text):  # «сколько стоит биткоин» — это вопрос к модели, а не пример
            return Plan(lambda: UNKNOWN_TEXT, intent="unknown")
        expr = re.sub(r"^(?:пожалуйста\s+|please\s+)?(?:посчитай|сколько\s+будет|вычисли|реши|calculate|compute)\s*", "", text.strip(), flags=re.I)
        return _calc_plan(expr)
    if intent == "search":
        i = 0
        while i < len(a.low) and (a.low[i] in SEARCH_FILLER):
            i += 1
        q = " ".join(a.words[i:]).strip()
        if not q:
            return Plan(lambda: "Что искать? Например: «Найди информацию о Minecraft».", intent=intent)
        asky = bool(re.search(r"в\s+интернете|в\s+сети|in\s+the\s+internet|on\s+the\s+web|online|что\s+такое|кто\s+такой|кто\s+такая|what\s+is|who\s+is", text, re.I))
        know = bool(re.search(r"что\s+такое|кто\s+такой|кто\s+такая|what\s+is|who\s+is", text, re.I))
        return Plan(lambda: (webbrowser.open("https://www.google.com/search?q=" + quote_plus(q)), f"Ищу в Google: «{q}»")[1], intent=intent,
                    web_query=q if asky else "", summarize=know and not re.search(r"в\s+интернете|в\s+сети|in\s+the\s+internet|on\s+the\s+web|online", text, re.I) or bool(asky and WEB_SUM_RE.search(text)))
    if intent == "program":
        custom_n = {norm(k) for k in (custom or {})}
        key = next((k for kd, k in a.ents if kd == "prog"), None)
        if key is None:
            return Plan(lambda: UNKNOWN_TEXT, intent="unknown")
        is_custom = key in custom_n and key not in PROGRAMS
        target = {norm(k): v for k, v in (custom or {}).items()}[key] if is_custom else PROGRAMS[key]
        conf_t = f"Запустить программу из твоего списка?\n\n{key} → {target}" if is_custom else None
        return Plan(lambda: (shell_open(target), f"Запускаю: {key}")[1], conf_t, intent)
    if intent == "folder":
        key = next((k for kd, k in a.ents if kd == "folder"), None)
        p = resolve_folder(key) if key else None
        if not p:
            return Plan(lambda: f"Папка «{key}» не найдена.", intent=intent)
        return Plan(lambda: (shell_open(str(p)), f"Открываю папку {p}")[1], intent=intent)
    if intent == "path":
        raw = a.slots.get("path", "")
        p = Path(os.path.expandvars(os.path.expanduser(raw)))
        if p.is_dir():
            return Plan(lambda: (shell_open(str(p)), f"Открываю папку {p}")[1], intent=intent)
        if p.is_file():
            risky = p.suffix.lower() in RISKY_EXT
            return Plan(lambda: (shell_open(str(p)), f"Открываю файл {p}")[1],
                        f"Запустить исполняемый/скриптовый файл?\n\n{p}\n\nДелай это, только если доверяешь файлу." if risky else None, intent)
        return Plan(lambda: f"Путь не найден: {raw}", intent=intent)
    return Plan(lambda: UNKNOWN_TEXT, intent="unknown")


def parse_custom(raw: str) -> dict:
    out = {}
    for line in (raw or "").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            if k.strip() and v.strip():
                out[k.strip().lower()] = v.strip().strip('"')
    return out
