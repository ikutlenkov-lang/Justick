"""Движок llama.cpp: официальный llama-server.exe (сборка сама выбирает набор CPU-инструкций) — скачивается один раз."""
import json, os, urllib.request, zipfile
from pathlib import Path
import model_manager

ENGINE_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "JustickAI_Lite" / "engine"
SERVER_NAME = "llama-server.exe"
API = "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=12"
UA = "JustickAI-Lite/0.9"


def find_server():
    if not ENGINE_DIR.is_dir():
        return None
    return next(ENGINE_DIR.rglob(SERVER_NAME), None)


def pick_asset(release: dict):
    """Windows x64 CPU-сборка из ответа GitHub API: (url, name, size) или None."""
    assets = release.get("assets", [])
    for a in assets:
        if a.get("name", "").lower().endswith("bin-win-cpu-x64.zip"):
            return a["browser_download_url"], a["name"], a.get("size", 0)
    for a in assets:
        n = a.get("name", "").lower()
        if n.endswith(".zip") and "win" in n and "x64" in n and "cpu" in n and not any(x in n for x in ("cuda", "vulkan", "hip", "sycl", "opencl")):
            return a["browser_download_url"], a["name"], a.get("size", 0)
    return None


def download_engine(progress=lambda d, t, s: None, cancelled=lambda: False):
    req = urllib.request.Request(API, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            releases = json.load(r)
    except Exception as e:
        raise OSError(f"Не удалось получить список версий llama.cpp (нужен интернет): {e}")
    if isinstance(releases, dict):
        releases = [releases]
    asset = None
    for rel in releases:  # самый свежий релиз, в котором уже загружена Windows-сборка (бинарники лежат в релизах bNNNN)
        asset = pick_asset(rel)
        if asset:
            break
    if not asset:
        raise OSError("Среди последних релизов llama.cpp не нашлась Windows-сборка для CPU.")
    ENGINE_DIR.mkdir(parents=True, exist_ok=True)
    z = model_manager.download(asset[0], ENGINE_DIR / "engine.zip", progress, cancelled, magic=b"PK\x03\x04")
    with zipfile.ZipFile(z) as zf:
        zf.extractall(ENGINE_DIR)
    Path(z).unlink(missing_ok=True)
    srv = find_server()
    if not srv:
        raise OSError("В скачанном архиве нет llama-server.exe.")
    return srv
