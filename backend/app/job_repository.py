"""SQLite job persistence. All read/modify/write operations use short transactions."""
import json
from uuid import uuid4
from .repositories import Repository, LeaseLost


class JobRepository:
    def __init__(self, repo: Repository):
        self.repo = repo

    @staticmethod
    def row(cursor):
        row = cursor.fetchone()
        if not row:
            return None
        result = dict(zip([d[0] for d in cursor.description], row))
        result['error'] = json.loads(result['error']) if result['error'] else None
        return result

    def get(self, identifier):
        with self.repo.connect() as db:
            result = self.row(db.execute('SELECT * FROM jobs WHERE id=?', (identifier,)))
        if result is None:
            raise KeyError('Không tìm thấy job.')
        return result

    def enqueue(self, kind, target_id, max_attempts, revision=0, retry=False):
        if kind not in ('transcribe', 'generate', 'publish'):
            raise ValueError('Loại job không hợp lệ.')
        now = self.repo.clock()
        with self.repo.transaction() as db:
            db.execute('''INSERT INTO jobs (id,kind,target_id,revision,status,max_attempts,available_at,created_at,updated_at)
                VALUES (?,?,?,?,'QUEUED',?,?,?,?) ON CONFLICT(kind,target_id,revision) DO NOTHING''',
                (uuid4().hex, kind, target_id, revision, max_attempts, now, now, now))
            job = self.row(db.execute('SELECT * FROM jobs WHERE kind=? AND target_id=? AND revision=?',
                                     (kind, target_id, revision)))
            if retry and job['status'] == 'FAILED':
                db.execute("""UPDATE jobs SET status='QUEUED', attempts=0, max_attempts=?, available_at=?,
                    error=NULL, token=NULL, worker_id=NULL, lease_until=NULL, updated_at=? WHERE id=?""",
                    (max_attempts, now, now, job['id']))
            return self.get(job['id'])

    def claim(self, worker_id, lease_seconds):
        now = self.repo.clock()
        with self.repo.transaction() as db:
            # A crashed attempt counts towards the limit, just like a failed API attempt.
            expired = db.execute("SELECT id FROM jobs WHERE status='RUNNING' AND lease_until<=?", (now,)).fetchall()
            for (identifier,) in expired:
                job = self.get(identifier)
                kind = 'lecture' if job['kind'] == 'transcribe' else 'quiz'
                if self.completed(job, self.repo.get(kind, job['target_id'])):
                    self._set_result(db, job, 'SUCCEEDED', now, None)
                    self._target_state(job, 'SUCCEEDED', None, now, db=db)
                    continue
                exhausted = job['attempts'] >= job['max_attempts']
                error = {'code': 'WORKER_INTERRUPTED', 'message': 'Worker bị gián đoạn.', 'retryable': not exhausted}
                self._set_result(db, job, 'FAILED' if exhausted else 'RETRY_WAIT', now, error)
                self._target_state(job, 'FAILED' if exhausted else 'RETRY_WAIT', error, now)
            job = self.row(db.execute("""SELECT * FROM jobs WHERE status IN ('QUEUED','RETRY_WAIT')
                AND available_at<=? AND attempts<max_attempts ORDER BY available_at,created_at,id LIMIT 1""", (now,)))
            if job is None:
                return None
            db.execute("""UPDATE jobs SET status='RUNNING', attempts=attempts+1, token=?, worker_id=?,
                lease_until=?, updated_at=? WHERE id=?""", (uuid4().hex, worker_id, now+lease_seconds, now, job['id']))
            self.touch_worker(worker_id)
            return self.get(job['id'])

    def heartbeat(self, job, lease_seconds):
        now = self.repo.clock()
        with self.repo.transaction() as db:
            result = db.execute("""UPDATE jobs SET lease_until=?, updated_at=? WHERE id=? AND token=?
                AND status='RUNNING' AND lease_until>?""", (now+lease_seconds, now, job['id'], job['token'], now))
            if result.rowcount != 1:
                raise LeaseLost('Lease đã hết hạn hoặc được cấp lại.')
            self.touch_worker(job['worker_id'])

    def finish(self, job, status, error=None, delay=0):
        with self.repo.owned_job(job), self.repo.transaction() as db:
            available = self.repo.clock() + delay
            self._set_result(db, job, status, available, error)
            # Job state + user-facing state commit together. Lease check already acquired above.
            self._target_state(job, status, error, available, db=db)

    def _set_result(self, db, job, status, available, error):
        db.execute('''UPDATE jobs SET status=?, available_at=?, error=?, token=NULL, worker_id=NULL,
            lease_until=NULL, updated_at=? WHERE id=?''',
            (status, available, json.dumps(error) if error else None, self.repo.clock(), job['id']))

    def _target_state(self, job, status, error, available, db=None):
        kind = 'lecture' if job['kind'] == 'transcribe' else 'quiz'
        target = self.repo.get(kind, job['target_id'])
        # Do not resurrect obsolete jobs or undo a result committed before a worker crash.
        terminal = (job['kind'] == 'transcribe' and target['status'] == 'READY' or
                    job['kind'] == 'generate' and target['status'] not in ('GENERATING','PROCESSING_AI','GENERATION_FAILED') or
                    job['kind'] == 'publish' and (target['status'] == 'PUBLISHED' or target['revision'] != job['revision']))
        if target.get('job_id') != job['id']:
            return
        if terminal and status != 'SUCCEEDED':
            return
        target.update(job_status=status, error_info=error, error=error['message'] if error else None)
        if status == 'SUCCEEDED':
            target['retry_at'] = None
        elif job['kind'] == 'publish':
            target['sync_status'] = 'FAILED' if status == 'FAILED' else 'SYNCING'
        else:
            target['status'] = ('FAILED' if kind == 'lecture' else 'GENERATION_FAILED') if status == 'FAILED' else (
                'QUEUED' if kind == 'lecture' else 'GENERATING')
        if status == 'RETRY_WAIT':
            target['progress'] = 'Đang chờ tự động thử lại'
            target['retry_at'] = available
        # We may have just cleared the lease in this same transaction; direct write is intentional.
        if db is not None:
            db.execute('UPDATE records SET body=? WHERE kind=? AND id=?', (json.dumps(target, ensure_ascii=False), kind, target['id']))
        else:
            self.repo.save(kind, target)

    @staticmethod
    def completed(job, target):
        if job['kind'] == 'transcribe':
            return target['status'] == 'READY'
        if job['kind'] == 'generate':
            return target['status'] in ('DRAFT','UNDER_REVIEW','APPROVED','PUBLISHED','CLOSED')
        published_revision = target.get('published_revision', target.get('approved_revision'))
        return published_revision == job['revision'] and target['sync_status'] == 'SYNCED'

    def touch_worker(self, worker_id):
        with self.repo.transaction() as db:
            db.execute('INSERT OR REPLACE INTO worker_heartbeats VALUES (?,?)', (worker_id, self.repo.clock()))

    def worker_online(self, max_age):
        with self.repo.connect() as db:
            return bool(db.execute('SELECT 1 FROM worker_heartbeats WHERE updated_at>? LIMIT 1',
                                   (self.repo.clock()-max_age,)).fetchone())
