import json
import sqlite3
import time
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from threading import RLock

class Repository:
    def __init__(self, path: Path, clock=time.time):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.lock = RLock()
        self.clock = clock
        self._connection = ContextVar(f'connection-{id(self)}', default=None)
        self._lease = ContextVar(f'lease-{id(self)}', default=None)
        with self.connect() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE IF NOT EXISTS records (kind TEXT, id TEXT, body TEXT, PRIMARY KEY(kind,id))')
            db.execute('CREATE TABLE IF NOT EXISTS ai_cache (kind TEXT, key TEXT, body TEXT, PRIMARY KEY(kind,key))')
            db.executescript('''
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, kind TEXT NOT NULL, target_id TEXT NOT NULL,
                    revision INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL,
                    available_at REAL NOT NULL, lease_until REAL, token TEXT, worker_id TEXT,
                    error TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL,
                    UNIQUE(kind, target_id, revision)
                );
                CREATE INDEX IF NOT EXISTS jobs_due ON jobs(status, available_at);
                CREATE TABLE IF NOT EXISTS request_receipts (
                    scope TEXT NOT NULL, key TEXT NOT NULL, fingerprint TEXT NOT NULL,
                    target_id TEXT NOT NULL, PRIMARY KEY(scope, key)
                );
                CREATE TABLE IF NOT EXISTS worker_heartbeats (id TEXT PRIMARY KEY, updated_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('user','admin')),
                    active INTEGER NOT NULL DEFAULT 1, created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
                    csrf_token TEXT NOT NULL, expires_at REAL NOT NULL, created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);
                CREATE TABLE IF NOT EXISTS login_failures (
                    email TEXT PRIMARY KEY, attempts INTEGER NOT NULL,
                    window_start REAL NOT NULL, locked_until REAL NOT NULL DEFAULT 0
                );
            ''')

    @contextmanager
    def connect(self):
        existing = self._connection.get()
        if existing is not None:
            yield existing
            return
        db = sqlite3.connect(self.path, timeout=30)
        try:
            with db:
                yield db
        finally:
            db.close()

    @contextmanager
    def transaction(self):
        existing = self._connection.get()
        if existing is not None:
            self._check_lease(existing)
            yield existing
            return
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            context = self._connection.set(db)
            try:
                self._check_lease(db)
                yield db
            finally:
                self._connection.reset(context)

    def _check_lease(self, db):
        lease = self._lease.get()
        if lease and not db.execute(
            "SELECT 1 FROM jobs WHERE id=? AND token=? AND status='RUNNING' AND lease_until>?",
            (*lease, self.clock())).fetchone():
            raise LeaseLost('Worker không còn quyền ghi job này.')

    @contextmanager
    def owned_job(self, job: dict):
        context = self._lease.set((job['id'], job['token']))
        try:
            yield
        finally:
            self._lease.reset(context)

    def save(self, kind: str, record: dict) -> dict:
        with self.transaction() as db:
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
        with self.transaction() as db:
            db.execute('INSERT OR REPLACE INTO ai_cache VALUES (?,?,?)', (kind, key, json.dumps(body, ensure_ascii=False)))

    def uncache(self, kind: str, key: str):
        with self.transaction() as db:
            db.execute('DELETE FROM ai_cache WHERE kind=? AND key=?', (kind, key))


class LeaseLost(RuntimeError):
    pass
