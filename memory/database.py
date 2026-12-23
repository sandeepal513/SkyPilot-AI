"""SQLite task history. Stores outcomes and errors only, never screenshots or audio.

A new connection is opened for every operation, because the agent writes from a worker
thread while the object is created on the UI thread. SQLite connections can't be shared
across threads.
"""
import json
import sqlite3
from contextlib import closing
import threading
import time
from pathlib import Path

from core.config import ROOT

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks(
    id INTEGER PRIMARY KEY, goal TEXT, status TEXT, created REAL, finished REAL);
CREATE TABLE IF NOT EXISTS actions(
    id INTEGER PRIMARY KEY, task_id INTEGER, step INTEGER, tool TEXT,
    args TEXT, ok INTEGER, message TEXT, created REAL);
"""


class TaskStore:
    def __init__(self, path: Path = ROOT / "logs" / "skypilot.db"):
        self.path = path
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn, conn:
            conn.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def _run(self, sql: str, params=()):
        with self._lock, closing(self._connect()) as conn, conn:
            cur = conn.execute(sql, params)
            return cur.lastrowid

    def start_task(self, goal: str) -> int:
        return self._run(
            "INSERT INTO tasks(goal, status, created) VALUES (?, 'running', ?)",
            (goal, time.time()),
        )

    def log_action(self, task_id: int, step: int, entry: dict) -> None:
        self._run(
            "INSERT INTO actions(task_id, step, tool, args, ok, message, created) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (task_id, step, entry["tool"], json.dumps(entry["args"]),
             int(entry["ok"]), entry["message"], time.time()),
        )

    def finish_task(self, task_id: int, status: str) -> None:
        self._run(
            "UPDATE tasks SET status = ?, finished = ? WHERE id = ?",
            (status, time.time(), task_id),
        )

    def clear_history(self) -> None:
        with self._lock, closing(self._connect()) as conn, conn:
            conn.executescript("DELETE FROM actions; DELETE FROM tasks;")

