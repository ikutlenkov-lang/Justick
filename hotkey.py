"""Глобальная горячая клавиша Windows (RegisterHotKey): срабатывает в любом окне, даже когда Justick свёрнут или спрятан в трей."""
import os
import threading

HOTKEY_ID = 0x4A01
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x0001, 0x0002, 0x4000


class GlobalHotkey:
    def __init__(self, q, vk=0x4A, mods=MOD_CONTROL | MOD_ALT | MOD_NOREPEAT):  # Ctrl+Alt+J
        self.q, self.vk, self.mods = q, vk, mods
        self.ok, self.error, self.tid = False, "", 0
        self._ready = threading.Event()

    def start(self, wait=1.5):
        if os.name != "nt":
            self.error = "только Windows"
            return False
        threading.Thread(target=self._run, daemon=True).start()
        self._ready.wait(wait)
        return self.ok

    def _run(self):
        try:
            import ctypes
            from ctypes import wintypes
            u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
            self.tid = k32.GetCurrentThreadId()
            if not u32.RegisterHotKey(None, HOTKEY_ID, self.mods, self.vk):
                self.error = f"клавиша занята другой программой (код {ctypes.GetLastError()})"
                return
            self.ok = True
            self._ready.set()
            msg = wintypes.MSG()
            while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    self.q.put(("hotkey", ""))
            u32.UnregisterHotKey(None, HOTKEY_ID)
        except Exception as e:  # noqa
            self.error = str(e)
        finally:
            self.ok = False
            self._ready.set()

    def stop(self):
        if os.name == "nt" and self.tid:
            try:
                import ctypes
                ctypes.windll.user32.PostThreadMessageW(self.tid, WM_QUIT, 0, 0)
            except Exception:
                pass
