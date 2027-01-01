"""Каталог маленьких GGUF-моделей и загрузка с докачкой (только стандартная библиотека)."""
import os, shutil, time, urllib.error, urllib.request
from pathlib import Path

UA = "JustickAI-Lite/0.5"
DEFAULT_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "JustickAI_Lite" / "models"
CATALOG = [
    {"name": "Qwen3 0.6B — самая лёгкая, лучший русский среди мини-моделей", "file": "Qwen3-0.6B-Q4_K_M.gguf", "size_mb": 397,
     "url": "https://huggingface.co/unsloth/Qwen3-0.6B-GGUF/resolve/main/Qwen3-0.6B-Q4_K_M.gguf"},
    {"name": "Gemma 3 1B — крупнее (около 0,8 ГБ), обычно лучше с русским", "file": "gemma-3-1b-it-Q4_K_M.gguf", "size_mb": 806,
     "url": "https://huggingface.co/unsloth/gemma-3-1b-it-GGUF/resolve/main/gemma-3-1b-it-Q4_K_M.gguf"},
    {"name": "Qwen2.5 0.5B Instruct — запасной вариант", "file": "qwen2.5-0.5b-instruct-q4_k_m.gguf", "size_mb": 491,
     "url": "https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf"},
]


class Cancelled(Exception):
    pass


def is_gguf(path) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"GGUF"
    except OSError:
        return False


def _req(url, method="GET", start=0):
    h = {"User-Agent": UA}
    if start:
        h["Range"] = f"bytes={start}-"
    return urllib.request.Request(url, headers=h, method=method)


def remote_size(url) -> int:
    with urllib.request.urlopen(_req(url, "HEAD"), timeout=20) as r:
        return int(r.headers.get("Content-Length") or 0)


def has_magic(path, magic: bytes) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(len(magic)) == magic
    except OSError:
        return False


def download(url, dest, progress=lambda done, total, speed: None, cancelled=lambda: False, magic: bytes = b"GGUF") -> Path:
    """Скачивает файл с докачкой (.part). Один GET-запрос (без HEAD: подписанные ссылки CDN его не любят)."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and has_magic(dest, magic):
        progress(dest.stat().st_size, dest.stat().st_size, 0)
        return dest
    part = dest.with_suffix(dest.suffix + ".part")
    have = part.stat().st_size if part.exists() else 0
    try:
        resp = urllib.request.urlopen(_req(url, "GET", have), timeout=30)
    except urllib.error.HTTPError as e:
        if e.code == 416 and part.exists() and has_magic(part, magic):  # файл уже докачан
            part.replace(dest)
            return dest
        raise OSError(f"Сервер ответил {e.code}. Проверь интернет и повтори — загрузка продолжится.") from e
    except urllib.error.URLError as e:
        raise OSError(f"Нет соединения: {e.reason}") from e
    with resp:
        length = int(resp.headers.get("Content-Length") or 0)
        if resp.getcode() == 206:
            total = have + length
        else:
            have, total = 0, length
        free = shutil.disk_usage(dest.parent).free
        if total and free < (total - have) * 1.05:
            raise OSError(f"Недостаточно места: нужно {(total - have) / 2**20:.0f} МБ, свободно {free / 2**20:.0f} МБ")
        done, last, since = have, time.time(), 0
        with open(part, "ab" if have else "wb") as f:
            while True:
                if cancelled():
                    raise Cancelled()
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk); done += len(chunk); since += len(chunk)
                now = time.time()
                if now - last >= 0.3:
                    progress(done, total, since / (now - last)); last, since = now, 0
    size = part.stat().st_size
    if total and size != total:
        raise OSError(f"Файл скачан не полностью ({size} из {total} байт). Повтори — загрузка продолжится с того же места.")
    if not has_magic(part, magic):
        part.unlink(missing_ok=True)
        raise OSError("Скачанный файл имеет неверный формат.")
    part.replace(dest)
    progress(size, size, 0)
    return dest


def find_local(models_dir):
    """Путь к уже скачанной модели: сначала из каталога (по порядку лёгкости), затем любой .gguf в папке."""
    d = Path(models_dir)
    if not d.is_dir():
        return None
    for c in CATALOG:
        f = d / c["file"]
        if f.is_file() and is_gguf(f):
            return str(f)
    for f in sorted(d.glob("*.gguf")):
        if is_gguf(f):
            return str(f)
    return None
