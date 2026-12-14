"""SQLite persistence layer for notes, reminders, alarms, clipboard, and command logs."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterator, List


@dataclass(frozen=True)
class NoteRecord:
    id: int
    content: str
    created_at: str


@dataclass(frozen=True)
class ReminderRecord:
    id: int
    title: str
    due_text: str
    is_done: bool
    created_at: str


@dataclass(frozen=True)
class AlarmRecord:
    id: int
    label: str
    trigger_at: str
    triggered: bool
    created_at: str


@dataclass(frozen=True)
class CommandLogRecord:
    id: int
    source: str
    command_text: str
    intent_tag: str
    confidence: float
    status: str
    action_name: str
    response_text: str
    created_at: str


@dataclass(frozen=True)
class UnknownLogRecord:
    id: int
    source: str
    command_text: str
    best_guess: str
    confidence: float
    created_at: str


class JarvisStorage:
    """Thread-safe SQLite storage backend for Jarvis desktop state."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    due_text TEXT NOT NULL DEFAULT '',
                    is_done INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS alarms (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    label TEXT NOT NULL,
                    trigger_at TEXT NOT NULL,
                    triggered INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS clipboard_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS command_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL,
                    command_text TEXT NOT NULL,
                    intent_tag TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    status TEXT NOT NULL,
                    action_name TEXT NOT NULL,
                    response_text TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS unknown_commands (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL,
                    command_text TEXT NOT NULL,
                    best_guess TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    @staticmethod
    def _now_iso() -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # --- Notes ---
    def add_note(self, content: str) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO notes (content, created_at) VALUES (?, ?)",
                (content.strip(), self._now_iso()),
            )
            return int(cur.lastrowid)

    def list_notes(self, limit: int = 10) -> List[NoteRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, content, created_at FROM notes ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [NoteRecord(r["id"], r["content"], r["created_at"]) for r in rows]

    def delete_note(self, note_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
            return cur.rowcount > 0

    # --- Reminders ---
    def add_reminder(self, title: str, due_text: str = "") -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO reminders (title, due_text, is_done, created_at) VALUES (?, ?, 0, ?)",
                (title.strip(), due_text.strip(), self._now_iso()),
            )
            return int(cur.lastrowid)

    def list_reminders(self, include_done: bool = False, limit: int = 10) -> List[ReminderRecord]:
        query = (
            "SELECT id, title, due_text, is_done, created_at FROM reminders "
            + ("" if include_done else "WHERE is_done = 0 ")
            + "ORDER BY id DESC LIMIT ?"
        )
        with self._connect() as conn:
            rows = conn.execute(query, (limit,)).fetchall()
        return [
            ReminderRecord(r["id"], r["title"], r["due_text"], bool(r["is_done"]), r["created_at"])
            for r in rows
        ]

    def complete_reminder(self, reminder_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("UPDATE reminders SET is_done = 1 WHERE id = ?", (reminder_id,))
            return cur.rowcount > 0

    def delete_reminder(self, reminder_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))
            return cur.rowcount > 0

    # --- Alarms ---
    def add_alarm(self, label: str, trigger_at: str) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO alarms (label, trigger_at, triggered, created_at) VALUES (?, ?, 0, ?)",
                (label.strip(), trigger_at, self._now_iso()),
            )
            return int(cur.lastrowid)

    def list_alarms(self, include_triggered: bool = False, limit: int = 10) -> List[AlarmRecord]:
        query = (
            "SELECT id, label, trigger_at, triggered, created_at FROM alarms "
            + ("" if include_triggered else "WHERE triggered = 0 ")
            + "ORDER BY trigger_at ASC LIMIT ?"
        )
        with self._connect() as conn:
            rows = conn.execute(query, (limit,)).fetchall()
        return [
            AlarmRecord(r["id"], r["label"], r["trigger_at"], bool(r["triggered"]), r["created_at"])
            for r in rows
        ]

    def pop_due_alarms(self, now: datetime | None = None) -> List[AlarmRecord]:
        now_str = (now or datetime.now()).strftime("%Y-%m-%d %H:%M")
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, label, trigger_at, triggered, created_at FROM alarms "
                "WHERE triggered = 0 AND trigger_at <= ? ORDER BY trigger_at ASC",
                (now_str,),
            ).fetchall()
            if rows:
                ids = [(r["id"],) for r in rows]
                conn.executemany("UPDATE alarms SET triggered = 1 WHERE id = ?", ids)
        return [
            AlarmRecord(r["id"], r["label"], r["trigger_at"], True, r["created_at"])
            for r in rows
        ]

    # --- Clipboard ---
    def save_clipboard(self, content: str) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO clipboard_history (content, created_at) VALUES (?, ?)",
                (content, self._now_iso()),
            )
            return int(cur.lastrowid)

    def list_clipboard(self, limit: int = 5) -> List[tuple[int, str, str]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, content, created_at FROM clipboard_history ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [(r["id"], r["content"], r["created_at"]) for r in rows]

    # --- Command & Unknown Logs ---
    def log_command(
        self,
        source: str,
        command_text: str,
        intent_tag: str,
        confidence: float,
        status: str,
        action_name: str,
        response_text: str,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO command_history
                (source, command_text, intent_tag, confidence, status, action_name, response_text, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (source, command_text, intent_tag, confidence, status, action_name, response_text, self._now_iso()),
            )

    def recent_commands(self, limit: int = 25) -> List[CommandLogRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, source, command_text, intent_tag, confidence, status, action_name, response_text, created_at "
                "FROM command_history ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            CommandLogRecord(
                r["id"],
                r["source"],
                r["command_text"],
                r["intent_tag"],
                r["confidence"],
                r["status"],
                r["action_name"],
                r["response_text"],
                r["created_at"],
            )
            for r in rows
        ]

    def log_unknown(self, source: str, command_text: str, best_guess: str, confidence: float) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO unknown_commands (source, command_text, best_guess, confidence, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (source, command_text, best_guess, confidence, self._now_iso()),
            )

    def recent_unknowns(self, limit: int = 25) -> List[UnknownLogRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, source, command_text, best_guess, confidence, created_at "
                "FROM unknown_commands ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            UnknownLogRecord(
                r["id"], r["source"], r["command_text"], r["best_guess"], r["confidence"], r["created_at"]
            )
            for r in rows
        ]
