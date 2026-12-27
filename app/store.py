import json
import sqlite3
from pathlib import Path


class RunStore:
    """A local-demo reservation and result cache, NOT a distributed job queue."""
    def __init__(self, path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.execute("CREATE TABLE IF NOT EXISTS runs (run_key TEXT PRIMARY KEY, run_id TEXT NOT NULL, state TEXT NOT NULL, result TEXT)")

    def connection(self):
        return sqlite3.connect(self.path, timeout=5)

    def claim(self, key, run_id):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT state, result FROM runs WHERE run_key=?", (key,)).fetchone()
            if row:
                return row[0], json.loads(row[1]) if row[1] else None
            db.execute("INSERT INTO runs VALUES (?, ?, 'running', NULL)", (key, run_id))
            return "claimed", None

    def finish(self, key, result):
        with self.connection() as db:
            db.execute("UPDATE runs SET state='finished', result=? WHERE run_key=?", (json.dumps(result), key))

    def release(self, key):
        # A provider failure can be retried; an unsuccessful quality review stays audited.
        with self.connection() as db:
            db.execute("DELETE FROM runs WHERE run_key=? AND state='running'", (key,))
