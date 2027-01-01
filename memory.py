"""SQLite: чаты, сообщения, настройки."""
import os, sqlite3, threading, time
from pathlib import Path

DATA_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "JustickAI_Lite"
DB_PATH = DATA_DIR / "justick_lite.db"


class Memory:
    def __init__(self, path=None):
        if path is None:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            path = DB_PATH
        self.lock = threading.RLock()
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS conversations(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, updated REAL);
        CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
            role TEXT NOT NULL, content TEXT NOT NULL, created REAL);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS facts(id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT UNIQUE COLLATE NOCASE, created REAL);
        """)
        self.db.commit()

    def _run(self, sql, args=()):
        with self.lock:
            cur = self.db.execute(sql, args); self.db.commit(); return cur

    def _all(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def new_conversation(self, title="Новый чат"):
        return self._run("INSERT INTO conversations(title,updated) VALUES(?,?)", (title, time.time())).lastrowid

    def conversations(self):
        return self._all("SELECT id,title FROM conversations ORDER BY updated DESC, id DESC")

    def rename(self, cid, title):
        self._run("UPDATE conversations SET title=? WHERE id=?", (title[:50], cid))

    def delete(self, cid):
        self._run("DELETE FROM conversations WHERE id=?", (cid,))

    def delete_all(self):
        self._run("DELETE FROM conversations")

    def add(self, cid, role, content):
        t = time.time()
        self._run("INSERT INTO messages(conversation_id,role,content,created) VALUES(?,?,?,?)", (cid, role, content, t))
        self._run("UPDATE conversations SET updated=? WHERE id=?", (t, cid))

    def messages(self, cid):
        return self._all("SELECT role,content,created FROM messages WHERE conversation_id=? ORDER BY id", (cid,))

    def get(self, key, default=""):
        r = self._all("SELECT value FROM settings WHERE key=?", (key,))
        return r[0]["value"] if r else default

    def set(self, key, value):
        self._run("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))

    # ---- память о пользователе ----
    def add_fact(self, text) -> bool:
        text = " ".join(str(text).split())[:300]
        if not text:
            return False
        if any(f["text"].casefold() == text.casefold() for f in self.facts()):  # SQLite NOCASE не понимает кириллицу
            return False
        cur = self._run("INSERT OR IGNORE INTO facts(text,created) VALUES(?,?)", (text, time.time()))
        return cur.rowcount > 0

    def facts(self):
        return self._all("SELECT id,text FROM facts ORDER BY id")

    def delete_fact(self, fid):
        self._run("DELETE FROM facts WHERE id=?", (fid,))

    def delete_matching(self, sub) -> int:
        sub = sub.casefold().strip()
        n = 0
        for f in self.facts():
            if sub and sub in f["text"].casefold():
                self.delete_fact(f["id"]); n += 1
        return n

    def clear_facts(self) -> int:
        n = len(self.facts())
        self._run("DELETE FROM facts")
        return n
