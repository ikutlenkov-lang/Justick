"""Локальная модель: llama-server.exe (llama.cpp) как дочерний процесс + HTTP-клиент на localhost."""
import json, os, socket, subprocess, tempfile, threading, time, urllib.error, urllib.request
from pathlib import Path
import engine


class ThinkFilter:
    """Qwen3 может начать ответ с пустого/непустого блока <think>…</think> — вырезаем его из потока."""
    def __init__(self):
        self.buf, self.state = "", "start"

    def feed(self, piece):
        if self.state == "out":
            return piece
        self.buf += piece
        if self.state == "start":
            s = self.buf.lstrip()
            if not s:
                return ""
            if s.startswith("<think>"):
                self.state = "think"
            elif "<think>".startswith(s):
                return ""
            else:
                self.state, out, self.buf = "out", self.buf, ""
                return out
        i = self.buf.find("</think>")
        if i < 0:
            return ""
        out = self.buf[i + 8:].lstrip("\n")
        self.state, self.buf = "out", ""
        return out

    def flush(self):
        return self.buf if self.state == "start" else ""


def sse_pieces(lines):
    """Разбор потока SSE от llama-server: выдаёт куски текста ответа."""
    for raw in lines:
        line = raw.decode("utf-8", "replace").strip() if isinstance(raw, bytes) else raw.strip()
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload == "[DONE]":
            return
        try:
            obj = json.loads(payload)
        except ValueError:
            continue
        ch = obj.get("choices") or [{}]
        piece = (ch[0].get("delta") or {}).get("content")
        if piece:
            yield piece


class LocalLLM:
    def __init__(self):
        self.proc, self.port, self.path, self.n_ctx, self.ready, self.nothink = None, None, None, 0, False, False
        self.lock = threading.Lock()
        self.log_path = Path(tempfile.gettempdir()) / "justick_llama_server.log"

    @property
    def loaded(self):
        return self.ready

    @property
    def base(self):
        return f"http://127.0.0.1:{self.port}"

    def _launch(self, path, n_ctx, threads):
        srv = engine.find_server()
        if not srv:
            raise RuntimeError("Движок llama.cpp ещё не установлен.")
        s = socket.socket(); s.bind(("127.0.0.1", 0)); self.port = s.getsockname()[1]; s.close()
        log = open(self.log_path, "wb")
        self.proc = subprocess.Popen([str(srv), "-m", str(path), "--host", "127.0.0.1", "--port", str(self.port), "-c", str(n_ctx),
                                      "-t", str(threads), "-np", "1"], cwd=str(Path(srv).parent), stdout=log, stderr=log,
                                     creationflags=0x08000000 if os.name == "nt" else 0)

    def _explain_exit(self):
        code = self.proc.returncode
        try:
            tail = self.log_path.read_text(encoding="utf-8", errors="replace")[-500:].strip()
        except OSError:
            tail = ""
        if code in (3221225501, -1073741795):
            return "Движок llama.cpp завершился с ошибкой «недопустимая инструкция CPU» (0xC000001D). " + tail
        return f"Движок llama.cpp неожиданно завершился (код {code}). {tail}"

    def _wait_ready(self, timeout=240):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.proc is not None and self.proc.poll() is not None:
                raise RuntimeError(self._explain_exit())
            try:
                with urllib.request.urlopen(self.base + "/health", timeout=2) as r:
                    if r.status == 200:
                        return
            except Exception:
                pass
            time.sleep(0.4)
        raise RuntimeError("Модель не загрузилась за 4 минуты.")

    def load(self, path, n_ctx=4096, threads=0):
        if self.ready and self.path == str(path) and self.proc is not None and self.proc.poll() is None:
            return
        self.shutdown()
        self._launch(path, n_ctx, threads or max(2, (os.cpu_count() or 4) // 2))
        try:
            self._wait_ready()
        except Exception:
            self.shutdown(); raise
        self.path, self.n_ctx, self.ready = str(path), n_ctx, True
        self.nothink = "qwen3" in os.path.basename(str(path)).lower()

    def shutdown(self):
        self.ready = False
        p, self.proc = self.proc, None
        if p is not None and p.poll() is None:
            try:
                p.terminate(); p.wait(3)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass

    def count(self, text):
        try:
            req = urllib.request.Request(self.base + "/tokenize", data=json.dumps({"content": text}).encode(), headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                return len(json.load(r)["tokens"]) + 6
        except Exception:
            return len(text) // 2 + 6

    def fit(self, messages, reserve):
        budget = self.n_ctx - reserve - 48
        system, rest = messages[0], messages[1:]
        used = self.count(system["content"])
        kept = []
        for m in reversed(rest):
            c = self.count(m["content"])
            if used + c > budget:
                if not kept:
                    ratio = max(0.1, (budget - used) / max(c, 1)) * 0.9
                    kept.append({"role": m["role"], "content": m["content"][: int(len(m["content"]) * ratio)]})
                break
            kept.append(m); used += c
        return [system] + list(reversed(kept))

    def stream(self, messages, temperature=0.6, max_tokens=512, should_stop=lambda: False):
        with self.lock:
            msgs = self.fit(messages, max_tokens)
            if self.nothink and msgs[-1]["role"] == "user":
                msgs[-1] = {"role": "user", "content": msgs[-1]["content"] + " /no_think"}
            body = json.dumps({"messages": msgs, "stream": True, "temperature": temperature, "top_p": 0.9,
                               "repeat_penalty": 1.1, "max_tokens": max_tokens}).encode()
            req = urllib.request.Request(self.base + "/v1/chat/completions", data=body, headers={"Content-Type": "application/json"})
            try:
                resp = urllib.request.urlopen(req, timeout=300)
            except urllib.error.HTTPError as e:
                raise RuntimeError(f"Ошибка движка {e.code}: {e.read().decode('utf-8', 'replace')[:200]}")
            flt = ThinkFilter()
            try:
                def lines():
                    for raw in resp:
                        if should_stop():
                            return
                        yield raw
                for piece in sse_pieces(lines()):
                    out = flt.feed(piece)
                    if out:
                        yield out
            finally:
                resp.close()
            tail = flt.flush()
            if tail and not should_stop():
                yield tail
