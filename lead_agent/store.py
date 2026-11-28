"""Remembers which posts were already processed, so each lead is sent only once."""
import sqlite3
import time
from pathlib import Path


class SeenStore:
    def __init__(self, path: Path):
        self.conn = sqlite3.connect(path)
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS seen (post_id TEXT PRIMARY KEY, group_name TEXT, "
            "relevant INTEGER, ts REAL)"
        )
        self.conn.commit()

    def is_seen(self, post_id: str) -> bool:
        return self.conn.execute("SELECT 1 FROM seen WHERE post_id=?", (post_id,)).fetchone() is not None

    def mark(self, post_id: str, group_name: str, relevant: bool) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO seen VALUES (?, ?, ?, ?)",
            (post_id, group_name, int(relevant), time.time()),
        )
        self.conn.commit()
