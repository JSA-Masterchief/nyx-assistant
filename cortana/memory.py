"""Long-term memory in one SQLite file.

- facts: things she was asked to remember ("my sister's name is Simran")
- sessions / messages: every conversation, so the next one can pick up
  where the last ended
- notes and reminders: used by the productivity tools; reminders survive a
  restart and fire when due
"""
from __future__ import annotations

import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

SCHEMA = """
create table if not exists facts(id integer primary key, text text not null, created real not null);
create table if not exists sessions(id integer primary key, started real not null);
create table if not exists messages(id integer primary key, session integer not null,
    role text not null, content text not null, ts real not null);
create table if not exists notes(id integer primary key, text text not null, created real not null);
create table if not exists reminders(id integer primary key, text text not null, due real not null,
    done integer not null default 0);
"""

_STOP = set("a an the is are was were my me i you your of to in on at for and or it that this "
            "what what's who where when how do does did be name called".split())


def _stem(w: str) -> str:
    w = w.removesuffix("'s").strip("'")
    for suf in ("ing", "es", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def _words(s: str) -> set[str]:
    """Content words, lightly stemmed: "sister's" and "sisters" both match "sister"."""
    return {_stem(w) for w in re.findall(r"[a-z0-9']+", s.lower()) if w not in _STOP and len(w) > 1} - _STOP


@dataclass
class Reminder:
    id: int
    text: str
    due: float


class Memory:
    def __init__(self, path: Path | str = ":memory:"):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.lock = threading.Lock()
        with self.lock:
            self.db.executescript(SCHEMA)
        self.session: int | None = None

    def close(self) -> None:
        with self.lock:
            self.db.close()

    def _q(self, sql: str, args=()) -> list[tuple]:
        with self.lock:
            cur = self.db.execute(sql, args)
            self.db.commit()
            return cur.fetchall()

    # ------------------------------------------------------------ facts
    def remember(self, text: str) -> int:
        text = text.strip().rstrip(".")
        for fid, old in self._q("select id, text from facts"):
            if old.lower() == text.lower():
                return fid
        with self.lock:
            cur = self.db.execute("insert into facts(text, created) values(?, ?)", (text, time.time()))
            self.db.commit()
            return cur.lastrowid

    def facts(self) -> list[tuple[int, str]]:
        return self._q("select id, text from facts order by id")

    def recall(self, query: str, k: int = 5) -> list[tuple[int, str]]:
        q = _words(query)
        scored = []
        for fid, text in self.facts():
            score = len(q & _words(text))
            if score or not q:
                scored.append((score, fid, text))
        scored.sort(key=lambda s: (-s[0], -s[1]))
        return [(fid, text) for _, fid, text in scored[:k]]

    def matching_facts(self, query: str) -> list[tuple[int, str]]:
        """Facts that a 'forget ...' request refers to (all words must match)."""
        q = _words(query)
        if not q:
            return []
        return [(fid, t) for fid, t in self.facts() if q <= _words(t) or query.lower() in t.lower()]

    def forget(self, ids: list[int]) -> int:
        for fid in ids:
            self._q("delete from facts where id = ?", (fid,))
        return len(ids)

    # ------------------------------------------------------------ conversations
    def start_session(self) -> int:
        with self.lock:
            cur = self.db.execute("insert into sessions(started) values(?)", (time.time(),))
            self.db.commit()
            self.session = cur.lastrowid
        return self.session

    def log(self, role: str, content: str) -> None:
        if self.session is None:
            self.start_session()
        if content and role in ("user", "assistant"):
            self._q("insert into messages(session, role, content, ts) values(?, ?, ?, ?)",
                    (self.session, role, content, time.time()))

    def previous_session(self, n: int = 6) -> tuple[float, list[tuple[str, str]]] | None:
        """The last n messages of the most recent earlier conversation."""
        rows = self._q("select s.id, s.started from sessions s where s.id != ? and exists "
                       "(select 1 from messages m where m.session = s.id) order by s.id desc limit 1",
                       (self.session or -1,))
        if not rows:
            return None
        sid, started = rows[0]
        msgs = self._q("select role, content from messages where session = ? order by id desc limit ?", (sid, n))
        return started, list(reversed(msgs))

    # ------------------------------------------------------------ notes
    def add_note(self, text: str) -> int:
        with self.lock:
            cur = self.db.execute("insert into notes(text, created) values(?, ?)", (text.strip(), time.time()))
            self.db.commit()
            return cur.lastrowid

    def notes(self, n: int = 10) -> list[tuple[int, str, float]]:
        return self._q("select id, text, created from notes order by id desc limit ?", (n,))

    # ------------------------------------------------------------ reminders
    def add_reminder(self, text: str, due: float) -> int:
        with self.lock:
            cur = self.db.execute("insert into reminders(text, due) values(?, ?)", (text.strip(), due))
            self.db.commit()
            return cur.lastrowid

    def pending_reminders(self) -> list[Reminder]:
        return [Reminder(*r) for r in self._q("select id, text, due from reminders where done = 0 order by due")]

    def due_reminders(self, now: float | None = None) -> list[Reminder]:
        now = time.time() if now is None else now
        due = [r for r in self.pending_reminders() if r.due <= now]
        for r in due:
            self._q("update reminders set done = 1 where id = ?", (r.id,))
        return due

    def cancel_reminder(self, rid: int) -> bool:
        before = len(self.pending_reminders())
        self._q("update reminders set done = 1 where id = ? and done = 0", (rid,))
        return len(self.pending_reminders()) < before
