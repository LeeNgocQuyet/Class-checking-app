"""Run with python -m app.worker. One worker per installation is the supported topology."""
import argparse
import random
import signal
from threading import Event, Thread
from uuid import uuid4
from .bootstrap import build
from .config import Settings
from .errors import failure
from .job_repository import JobRepository
from .repositories import LeaseLost
from .telemetry import event


class Worker:
    def __init__(self, repo, lectures, quizzes, settings, worker_id=None):
        self.repo, self.lectures, self.quizzes, self.settings = repo, lectures, quizzes, settings
        self.queue = JobRepository(repo)
        self.worker_id = worker_id or uuid4().hex

    def run_once(self, heartbeat=True):
        self.queue.touch_worker(self.worker_id)
        job = self.queue.claim(self.worker_id, self.settings.worker_lease_seconds)
        if not job:
            return False
        event('worker_attempt_started', job_id=job['id'], target_id=job['target_id'],
              kind=job['kind'], attempt=job['attempts'])
        stopped = Event()
        def keep_alive():
            while not stopped.wait(self.settings.worker_heartbeat_seconds):
                try:
                    self.queue.heartbeat(job, self.settings.worker_lease_seconds)
                except Exception:
                    event('worker_heartbeat_failed', job_id=job['id'])
                    return  # Lease fencing prevents writes if it expires.
        thread = Thread(target=keep_alive, daemon=True)
        if heartbeat:
            thread.start()
        try:
            with self.repo.owned_job(job):
                kind = 'lecture' if job['kind'] == 'transcribe' else 'quiz'
                with self.repo.transaction():
                    target = self.repo.get(kind, job['target_id'])
                    done = self.queue.completed(job, target)
                    if not done:
                        if target.get('job_id') != job['id']:
                            raise ValueError('Job đã được thay thế bởi yêu cầu khác.')
                        target.update(job_status='RUNNING', retry_at=None, error=None, error_info=None)
                        if job['kind'] == 'transcribe':
                            target['status'] = 'QUEUED'
                        elif job['kind'] == 'generate':
                            target['status'] = 'GENERATING'
                        self.repo.save(kind, target)
                if not done:
                    if job['kind'] == 'transcribe':
                        path = self.settings.data_dir / 'media' / target['id'] / target.get('media_name', 'missing')
                        self.lectures.process(target['id'], None if target['demo'] else path)
                    elif job['kind'] == 'generate':
                        self.quizzes.generate(target['id'])
                    else:
                        self.quizzes.publish(target['id'], job['revision'], managed=True)
                target = self.repo.get(kind, job['target_id'])
                if self.queue.completed(job, target):
                    self.queue.finish(job, 'SUCCEEDED')
                else:
                    self.failed(job, target.get('error_info') or {
                        'code':'PROCESSING_FAILED', 'message':'Xử lý chưa hoàn tất.', 'retryable':False})
        except LeaseLost:
            event('worker_lease_lost', job_id=job['id'])
        except Exception as exc:
            try:
                self.failed(job, failure(exc, 'Worker xử lý thất bại.')['error_info'])
            except LeaseLost:
                event('worker_lease_lost', job_id=job['id'])
        finally:
            stopped.set()
            if heartbeat:
                thread.join(timeout=1)
        event('worker_attempt_finished', job_id=job['id'], attempt=job['attempts'])
        return True

    def failed(self, job, error):
        retry = bool(error.get('retryable')) and job['attempts'] < job['max_attempts']
        delay = 0
        if retry:
            backoff = min(self.settings.job_retry_base_seconds * 2 ** (job['attempts']-1),
                          self.settings.job_retry_max_seconds)
            provider_delay = error.get('retry_after_seconds')
            if provider_delay is None:
                provider_delay = max(0, (error.get('retry_at') or 0) - self.repo.clock())
            delay = max(backoff + random.random(), provider_delay)
            error = {**error, 'retry_after_seconds': delay, 'retry_at': self.repo.clock()+delay}
        self.queue.finish(job, 'RETRY_WAIT' if retry else 'FAILED', error, delay)

    def run(self, stop: Event):
        try:
            while not stop.is_set():
                try:
                    worked = self.run_once()
                except Exception:
                    event('worker_poll_failed')
                    worked = False
                if not worked:
                    stop.wait(self.settings.worker_poll_seconds)
        finally:
            with self.repo.transaction() as db:
                db.execute('DELETE FROM worker_heartbeats WHERE id=?', (self.worker_id,))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--once', action='store_true', help='Process at most one due job, then exit')
    args = parser.parse_args()
    settings = Settings.load()
    repo, lectures, quizzes, _, jobs = build(settings)
    jobs.recover_legacy(settings.data_dir)
    worker = Worker(repo, lectures, quizzes, settings)
    stop = Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    if args.once:
        worker.run_once()
        with repo.transaction() as db:
            db.execute('DELETE FROM worker_heartbeats WHERE id=?', (worker.worker_id,))
    else:
        worker.run(stop)


if __name__ == '__main__':
    main()
