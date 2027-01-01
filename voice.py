"""Голосовой ввод: офлайн-распознавание речи Vosk (русская малая модель, ~45 МБ) + микрофон через sounddevice."""
import json, os, queue, shutil, subprocess, sys, threading, time, urllib.request, zipfile
from pathlib import Path

from memory import DATA_DIR

MODEL = "vosk-model-small-ru-0.22"
URLS = ["https://alphacephei.com/vosk/models/%s.zip", "https://huggingface.co/rhasspy/vosk-models/resolve/main/ru/%s.zip"]
MIN_BYTES = 5_000_000
MAX_SECONDS = 180
RATE = 16000


class Cancelled(Exception):
    pass


def base_dir():
    """Kaldi на Windows плохо открывает пути с кириллицей, поэтому при русском имени пользователя модель кладём в ASCII-путь."""
    d = DATA_DIR / "voice"
    try:
        str(d).encode("ascii")
        return d
    except UnicodeEncodeError:
        return Path(os.environ.get("PUBLIC") or "C:/Users/Public") / "JustickAI_voice"


def model_dir():
    return base_dir() / MODEL


def model_ready():
    return (model_dir() / "am" / "final.mdl").is_file()


def import_error():
    try:
        import vosk, sounddevice  # noqa
    except Exception as e:
        return f"{type(e).__name__}: {e}"
    return ""


def _extract(zp, base):
    root = base.resolve()
    with zipfile.ZipFile(zp) as z:
        for n in z.namelist():
            t = (base / n).resolve()
            if t != root and root not in t.parents:
                raise ValueError("подозрительный архив")
        shutil.rmtree(model_dir(), ignore_errors=True)
        z.extractall(base)


def download_model(progress=None, cancel=None):
    base = base_dir(); base.mkdir(parents=True, exist_ok=True)
    zp = base / (MODEL + ".zip.part"); last = None
    for tpl in URLS:
        try:
            req = urllib.request.Request(tpl % MODEL, headers={"User-Agent": "JustickAI-Lite"})
            done = 0
            with urllib.request.urlopen(req, timeout=30) as r, open(zp, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                while True:
                    if cancel and cancel():
                        raise Cancelled()
                    b = r.read(1 << 16)
                    if not b:
                        break
                    f.write(b); done += len(b)
                    if progress:
                        progress(done, total)
            if done < MIN_BYTES:
                raise IOError("скачался слишком маленький файл")
            _extract(zp, base); zp.unlink(missing_ok=True)
            if model_ready():
                return model_dir()
            raise IOError("в архиве нет модели")
        except Cancelled:
            zp.unlink(missing_ok=True); raise
        except Exception as e:
            last = e
    zp.unlink(missing_ok=True)
    raise RuntimeError(f"не удалось скачать модель: {last}")


def explain(e):
    s = f"{e}"
    low = s.lower()
    if any(k in low for k in ("querying device", "no default", "portaudio", "invalid device", "device unavailable", "-9996", "-9999")):
        return ("Не получилось открыть микрофон. Проверь, что он подключён и выбран устройством ввода, и что в Windows включён доступ: "
                "Параметры → Конфиденциальность → Микрофон → «Разрешить классическим приложениям доступ к микрофону».")
    return f"Ошибка распознавания: {s}"


class Listener:
    """Слушает микрофон в фоновом потоке и кладёт события в очередь: status / ready / partial / final / done / error (и level — в режиме звонка)."""
    _model = None

    def __init__(self, events, continuous=False):
        self.ev, self.active, self.thread = events, False, None
        self.continuous, self.muted, self._reset = continuous, False, False

    def start(self):
        self.active = True
        self.thread = threading.Thread(target=self._run, daemon=True); self.thread.start()

    def stop(self):
        self.active = False

    def mute(self, on):
        """Пока ассистент говорит или думает, микрофон не слушаем (иначе он услышит сам себя). При включении распознаватель сбрасывается."""
        if not on and self.muted:
            self._reset = True
        self.muted = on

    def _run(self):
        try:
            import sounddevice as sd, vosk
            from array import array
            vosk.SetLogLevel(-1)
            if Listener._model is None:
                self.ev.put(("status", "◌ Загружаю распознавание речи…"))
                Listener._model = vosk.Model(str(model_dir()))
            rec = vosk.KaldiRecognizer(Listener._model, RATE)
            audio = queue.Queue()
            last = [""]; lvl_t = [0.0]

            def cb(indata, frames, t, status):
                if not self.active:
                    return
                if self.continuous and time.time() - lvl_t[0] > 0.2:
                    lvl_t[0] = time.time()
                    a = array("h"); a.frombytes(bytes(indata))
                    self.ev.put(("level", 0 if self.muted or not a else max(map(abs, a))))
                if not self.muted:
                    audio.put(bytes(indata))

            def feed(data):
                if rec.AcceptWaveform(data):
                    txt = json.loads(rec.Result()).get("text", "").strip()
                    last[0] = ""
                    if txt:
                        self.ev.put(("final", txt))
                else:
                    p = json.loads(rec.PartialResult()).get("partial", "").strip()
                    if p != last[0]:
                        last[0] = p; self.ev.put(("partial", p))
            t0 = time.time()
            with sd.RawInputStream(samplerate=RATE, blocksize=3200, dtype="int16", channels=1, callback=cb):
                self.ev.put(("ready", ""))
                while self.active and (self.continuous or time.time() - t0 < MAX_SECONDS):
                    if self._reset:
                        self._reset = False
                        while not audio.empty():
                            audio.get_nowait()
                        try:
                            rec.Reset()
                        except AttributeError:
                            rec = vosk.KaldiRecognizer(Listener._model, RATE)
                        last[0] = ""
                    try:
                        feed(audio.get(timeout=0.2))
                    except queue.Empty:
                        continue
            while True:
                try:
                    feed(audio.get_nowait())
                except queue.Empty:
                    break
            txt = json.loads(rec.FinalResult()).get("text", "").strip()
            if txt:
                self.ev.put(("final", txt))
            self.ev.put(("done", ""))
        except Exception as e:
            self.ev.put(("error", explain(e)))


def selftest():
    """Запускается отдельным процессом (--voice-selftest): если библиотека не поддерживается процессором, падает он, а не программа."""
    try:
        import vosk
        vosk.SetLogLevel(-1)
        r = vosk.KaldiRecognizer(vosk.Model(str(model_dir())), RATE)
        r.AcceptWaveform(b"\x00\x00" * 8000); r.FinalResult()
        return 0
    except Exception:
        return 2


def check_engine(timeout=120):
    cmd = [sys.executable, "--voice-selftest"] if getattr(sys, "frozen", False) else [sys.executable, str(Path(__file__).with_name("main.py")), "--voice-selftest"]
    try:
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout,
                           creationflags=0x08000000 if os.name == "nt" else 0)
        return r.returncode == 0, r.returncode
    except Exception:
        return False, -1


# ======================= Голос ассистента (TTS) =======================
import re, tarfile
from array import array

TTS_URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/%s.tar.bz2"
TTS_MIN_BYTES = 20_000_000
TTS_VOICES = {
    "irina": {"name": "Ирина", "desc": "женский, мягкий", "archive": "vits-piper-ru_RU-irina-medium", "onnx": "ru_RU-irina-medium.onnx", "mb": 64},
    "denis": {"name": "Денис", "desc": "мужской, ровный", "archive": "vits-piper-ru_RU-denis-medium", "onnx": "ru_RU-denis-medium.onnx", "mb": 64},
    "dmitri": {"name": "Дмитрий", "desc": "мужской, глубокий", "archive": "vits-piper-ru_RU-dmitri-medium", "onnx": "ru_RU-dmitri-medium.onnx", "mb": 64},
    "ruslan": {"name": "Руслан", "desc": "мужской, бодрый", "archive": "vits-piper-ru_RU-ruslan-medium", "onnx": "ru_RU-ruslan-medium.onnx", "mb": 64},
}
DEFAULT_VOICE = "irina"


def tts_dir(voice):
    return base_dir() / "tts" / TTS_VOICES[voice]["archive"]


def tts_ready(voice):
    d = tts_dir(voice)
    return (d / TTS_VOICES[voice]["onnx"]).is_file() and (d / "tokens.txt").is_file() and (d / "espeak-ng-data").is_dir()


def tts_import_error():
    try:
        import sherpa_onnx, sounddevice  # noqa
    except Exception as e:
        return f"{type(e).__name__}: {e}"
    return ""


def _extract_tar(path, base):
    root = base.resolve()
    with tarfile.open(path, "r:bz2") as t:
        members = t.getmembers()
        for m in members:
            tgt = (base / m.name).resolve()
            if m.issym() or m.islnk() or (tgt != root and root not in tgt.parents):
                raise ValueError("подозрительный архив")
        try:
            t.extractall(base, members=members, filter="data")
        except TypeError:
            t.extractall(base, members=members)


def download_tts(voice, progress=None, cancel=None):
    """Скачивает и распаковывает голос (около 64 МБ) в папку голосов. Бросает Cancelled при отмене."""
    base = base_dir() / "tts"; base.mkdir(parents=True, exist_ok=True)
    name = TTS_VOICES[voice]["archive"]; part = base / (name + ".tar.bz2.part")
    try:
        done = 0
        req = urllib.request.Request(TTS_URL % name, headers={"User-Agent": "JustickAI-Lite"})
        with urllib.request.urlopen(req, timeout=30) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            while True:
                if cancel and cancel():
                    raise Cancelled()
                b = r.read(1 << 16)
                if not b:
                    break
                f.write(b); done += len(b)
                if progress:
                    progress(done, total)
        if done < TTS_MIN_BYTES:
            raise IOError("скачался слишком маленький файл")
        shutil.rmtree(tts_dir(voice), ignore_errors=True)
        _extract_tar(part, base)
        if not tts_ready(voice):
            raise IOError("в архиве нет голоса")
        return tts_dir(voice)
    except Cancelled:
        raise
    except Exception as e:
        raise RuntimeError(f"не удалось скачать голос: {e}")
    finally:
        part.unlink(missing_ok=True)


def speech_text(raw):
    """Markdown и служебные значки → чистый текст для озвучки."""
    t = re.sub(r"```.*?(?:```|$)", " ", raw, flags=re.S)
    t = re.sub(r"\n\s*Источники:.*$", " ", t, flags=re.S)
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"https?://\S+", " ", t)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"^\s*[-•*+]\s+", "", t, flags=re.M)
    t = re.sub(r"(?<![\w])[*_#>~|]+|[*_#>~|]+(?![\w])", " ", t)
    t = re.sub("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200d⧉◌●■▮▯]", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return re.sub(r"\s+([,.;:!?…])", r"\1", t)


def split_sentences(text, maxlen=220):
    """Режет на фразы для потоковой озвучки: короткие склеивает, слишком длинные делит по запятым и пробелам."""
    out, cur = [], ""
    for sent in re.split(r"(?<=[.!?…])\s+", text):
        sent = sent.strip()
        if not sent:
            continue
        if len(sent) > maxlen and cur:
            out.append(cur); cur = ""
        while len(sent) > maxlen:
            cut = max(sent.rfind(", ", 0, maxlen), sent.rfind("; ", 0, maxlen), sent.rfind(" ", 0, maxlen))
            cut = cut + 1 if cut > 40 else maxlen
            out.append(sent[:cut].strip()); sent = sent[cut:].strip()
        if cur and len(cur) < 25:
            cur += " " + sent
        else:
            if cur:
                out.append(cur)
            cur = sent
    if cur:
        out.append(cur)
    return out


def _load_tts(voice):
    import sherpa_onnx
    d = tts_dir(voice)
    cfg = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
        vits=sherpa_onnx.OfflineTtsVitsModelConfig(model=str(d / TTS_VOICES[voice]["onnx"]), tokens=str(d / "tokens.txt"), data_dir=str(d / "espeak-ng-data")),
        num_threads=max(2, min(4, os.cpu_count() or 2)), provider="cpu"))
    return sherpa_onnx.OfflineTts(cfg)


def _synth(tts, text, speed):
    import sherpa_onnx
    try:
        audio = tts.generate(text, sid=0, speed=speed)
    except TypeError:
        gc = sherpa_onnx.GenerationConfig(); gc.sid = 0; gc.speed = speed
        audio = tts.generate(text, gc)
    pcm = array("h", (max(-32768, min(32767, int(x * 32767)) ) for x in audio.samples))
    return pcm.tobytes(), int(audio.sample_rate)


def tts_selftest(voice=DEFAULT_VOICE):
    """Запускается отдельным процессом (--tts-selftest): если библиотека не подходит процессору, падает он, а не программа."""
    try:
        pcm, sr = _synth(_load_tts(voice), "Проверка связи.", 1.0)
        return 0 if len(pcm) > 1000 and sr > 8000 else 2
    except Exception:
        return 2


def check_tts(voice, timeout=240):
    cmd = [sys.executable, "--tts-selftest", voice] if getattr(sys, "frozen", False) else [sys.executable, str(Path(__file__).with_name("main.py")), "--tts-selftest", voice]
    try:
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout,
                           creationflags=0x08000000 if os.name == "nt" else 0)
        return r.returncode == 0, r.returncode
    except Exception:
        return False, -1


class Speaker:
    """Озвучивает текст по фразам. Генерация следующей фразы идёт, пока играет предыдущая. События: spoken (ответ договорён) / error."""

    def __init__(self, events, engine="piper", voice=DEFAULT_VOICE, speed=1.0):
        self.ev, self.engine, self.voice, self.speed = events, engine, voice, float(speed)
        self.q, self.aq = queue.Queue(), queue.Queue(maxsize=3)
        self.epoch, self.pending, self.lock = 0, 0, threading.Lock()
        self._tts, self._proc, self._started, self._tlock = {}, None, False, threading.Lock()

    # --- публичное ---
    def start(self):
        if not self._started:
            self._started = True
            threading.Thread(target=self._gen_loop, daemon=True).start()
            threading.Thread(target=self._play_loop, daemon=True).start()

    def say(self, text):
        sents = split_sentences(speech_text(text))
        for s in sents:
            self._put(("text", s))
        return len(sents)

    def end_turn(self):
        self._put(("end", ""))

    def stop(self):
        self.epoch += 1
        p = self._proc
        if p is not None:
            try:
                p.kill()
            except Exception:
                pass

    def idle(self):
        return self.pending == 0

    def shutdown(self):
        self.stop(); self._put(("quit", ""))

    def preload(self):
        if self.engine == "piper":
            self._get_tts()

    # --- внутреннее ---
    def _put(self, item):
        with self.lock:
            self.pending += 1
        self.q.put((self.epoch,) + item)

    def _done(self):
        with self.lock:
            self.pending = max(0, self.pending - 1)

    def _get_tts(self):
        with self._tlock:
            if self.voice not in self._tts:
                self._tts[self.voice] = _load_tts(self.voice)
            return self._tts[self.voice]

    def _gen_loop(self):
        while True:
            ep, kind, text = self.q.get()
            if kind == "quit":
                self.aq.put((ep, "quit", None, 0)); return
            if ep != self.epoch:
                self._done(); continue
            try:
                if kind == "text" and self.engine == "piper":
                    pcm, sr = _synth(self._get_tts(), text, self.speed)
                    self.aq.put((ep, "pcm", pcm, sr))
                else:
                    self.aq.put((ep, kind, text, 0))
            except Exception as e:
                self.ev.put(("tts_error", f"Голос не работает: {e}"))
                self._done()

    def _play_loop(self):
        stream = None
        try:
            while True:
                ep, kind, data, sr = self.aq.get()
                if kind == "quit":
                    return
                if ep != self.epoch:
                    if stream is not None:
                        stream = self._close(stream, abort=True)
                    self._done(); continue
                try:
                    if kind == "pcm":
                        import sounddevice as sd
                        if stream is not None and getattr(stream, "_jt_sr", None) != sr:
                            stream = self._close(stream)
                        if stream is None:
                            stream = sd.RawOutputStream(samplerate=sr, channels=1, dtype="int16"); stream._jt_sr = sr; stream.start()
                        for i in range(0, len(data), 8192):
                            if ep != self.epoch:
                                stream = self._close(stream, abort=True); break
                            stream.write(data[i:i + 8192])
                    elif kind == "text":
                        self._sapi(data, ep)
                    elif kind == "end":
                        if stream is not None:
                            stream = self._close(stream)
                        self.ev.put(("spoken", ""))
                except Exception as e:
                    stream = self._close(stream, abort=True) if stream is not None else None
                    self.ev.put(("tts_error", f"Не получилось воспроизвести звук: {e}"))
                finally:
                    self._done()
                    if self.aq.empty() and self.q.empty() and stream is not None and self.pending == 0:
                        stream = self._close(stream)
        finally:
            if stream is not None:
                self._close(stream, abort=True)

    @staticmethod
    def _close(stream, abort=False):
        try:
            stream.abort() if abort else stream.stop()
            stream.close()
        except Exception:
            pass
        return None

    def _sapi(self, text, ep):
        env = dict(os.environ, JT_TEXT=text, JT_RATE=str(max(-10, min(10, round((self.speed - 1.0) * 10)))))
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command",
               "Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.Rate = [int]$env:JT_RATE; $s.Speak($env:JT_TEXT)"]
        self._proc = subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                      creationflags=0x08000000 if os.name == "nt" else 0)
        try:
            while self._proc.poll() is None:
                if ep != self.epoch:
                    self._proc.kill(); break
                time.sleep(0.05)
        finally:
            self._proc = None


# ======================= Слово пробуждения =======================
import difflib

WAKE_DEFAULT = "привет джастик"


def _wtoks(text):
    return re.sub(r"[^a-zа-я0-9 ]", " ", text.lower().replace("ё", "е")).split()


def _wthr(word):
    """Порог похожести: «джастик» маленькая модель слышит по-разному («даст ик», «жастик»), поэтому для него мягче."""
    return 0.66 if len(word) >= 6 and not word.startswith("прив") else 0.8


def wake_match(text, phrase=WAKE_DEFAULT):
    """Есть ли в распознанном тексте слово пробуждения. → (да/нет, что сказано после него). Допускает «склейки» слов и неточное распознавание."""
    toks, ptoks = _wtoks(text), _wtoks(phrase)
    if not toks or not ptoks:
        return False, ""
    whole = "".join(ptoks)
    for i in range(len(toks)):
        if len(ptoks) > 1 and difflib.SequenceMatcher(None, toks[i], whole).ratio() >= 0.85:  # фраза, склеенная в одно слово («приветджастик»)
            return True, " ".join(toks[i + 1:])
        j, ok = i, True
        for pt in ptoks:
            cands = [(difflib.SequenceMatcher(None, "".join(toks[j:j + n]), pt).ratio(), -n) for n in (1, 2, 3) if toks[j:j + n]]
            best = max(cands) if cands else None
            if best is None or best[0] < _wthr(pt):
                ok = False; break
            j += -best[1]
        if ok:
            return True, " ".join(toks[j:])
    return False, ""


class WakeListener:
    """Фоновое прослушивание микрофона ради одной фразы. Тихие участки в распознавание не отправляются (почти нет нагрузки на процессор).
    События: ("wake", что_сказано_после) / ("error", текст)."""
    PEAK = 900       # громкость, выше которой считаем, что кто-то говорит (int16)
    TAIL = 6         # сколько блоков по 0,2 с добавлять после речи
    MAXSPEECH = 60   # блоков (12 с) — слишком длинную речь принудительно закрываем

    def __init__(self, events, phrase=WAKE_DEFAULT):
        self.ev, self.phrase, self.active, self.thread = events, phrase, False, None

    def start(self):
        self.active = True
        self.thread = threading.Thread(target=self._run, daemon=True); self.thread.start()

    def stop(self):
        self.active = False

    def _run(self):
        try:
            import sounddevice as sd, vosk
            from array import array
            vosk.SetLogLevel(-1)
            if Listener._model is None:
                Listener._model = vosk.Model(str(model_dir()))
            rec = vosk.KaldiRecognizer(Listener._model, RATE)
            audio = queue.Queue()

            def cb(indata, frames, t, status):
                if self.active:
                    audio.put(bytes(indata))

            def flush():
                nonlocal rec
                try:
                    txt = json.loads(rec.FinalResult()).get("text", "")
                except Exception:
                    txt = ""
                try:
                    rec.Reset()
                except AttributeError:
                    rec = vosk.KaldiRecognizer(Listener._model, RATE)
                ok, rest = wake_match(txt, self.phrase)
                if ok:
                    self.ev.put(("wake", rest))
            hold = spoken = 0
            with sd.RawInputStream(samplerate=RATE, blocksize=3200, dtype="int16", channels=1, callback=cb):
                while self.active:
                    try:
                        data = audio.get(timeout=0.3)
                    except queue.Empty:
                        continue
                    a = array("h"); a.frombytes(data)
                    if a and max(map(abs, a)) > self.PEAK:
                        hold = self.TAIL
                    if hold > 0:
                        rec.AcceptWaveform(data); hold -= 1; spoken += 1
                        if hold == 0 or spoken >= self.MAXSPEECH:
                            flush(); hold = spoken = 0
        except Exception as e:
            self.ev.put(("error", explain(e)))
