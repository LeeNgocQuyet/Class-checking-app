import json
import sqlite3
from pathlib import Path
from threading import RLock

class Repository:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.lock = RLock()
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS records (kind TEXT, id TEXT, body TEXT, PRIMARY KEY(kind,id))')
            db.execute('CREATE TABLE IF NOT EXISTS ai_cache (kind TEXT, key TEXT, body TEXT, PRIMARY KEY(kind,key))')

    def connect(self):
        return sqlite3.connect(self.path, timeout=30)

    def save(self, kind: str, record: dict) -> dict:
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO records VALUES (?,?,?)', (kind, record['id'], json.dumps(record, ensure_ascii=False)))
        return record

    def get(self, kind: str, identifier: str) -> dict:
        with self.connect() as db:
            row = db.execute('SELECT body FROM records WHERE kind=? AND id=?', (kind, identifier)).fetchone()
        if not row:
            raise KeyError('Không tìm thấy dữ liệu.')
        return json.loads(row[0])

    def list(self, kind: str) -> list[dict]:
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute('SELECT body FROM records WHERE kind=? ORDER BY rowid DESC', (kind,))]

    def cached(self, kind: str, key: str):
        with self.connect() as db:
            row = db.execute('SELECT body FROM ai_cache WHERE kind=? AND key=?', (kind, key)).fetchone()
        return json.loads(row[0]) if row else None

    def cache(self, kind: str, key: str, body):
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO ai_cache VALUES (?,?,?)', (kind, key, json.dumps(body, ensure_ascii=False)))

    def uncache(self, kind: str, key: str):
        with self.connect() as db:
            db.execute('DELETE FROM ai_cache WHERE kind=? AND key=?', (kind, key))
