"""Durable command submission and migration. Routes only validate transport."""
from pathlib import Path
from .checkpoints import fingerprint
from .config import Settings
from .errors import AppError
from .job_repository import JobRepository
from .repositories import Repository
from .services import LectureService, QuizService


class JobService:
    def __init__(self, repo: Repository, lectures: LectureService, quizzes: QuizService, settings: Settings):
        self.repo, self.lectures, self.quizzes, self.settings = repo, lectures, quizzes, settings
        self.queue = JobRepository(repo)

    def command(self, scope, key, payload, kind, action):
        with self.repo.transaction() as db:
            digest = fingerprint(payload)
            if key:
                receipt = db.execute('SELECT fingerprint,target_id FROM request_receipts WHERE scope=? AND key=?',
                                     (scope, key)).fetchone()
                if receipt:
                    if receipt[0] != digest:
                        raise AppError('IDEMPOTENCY_CONFLICT', 'Mã yêu cầu đã được dùng với nội dung khác.', status=409)
                    return self.repo.get(kind, receipt[1])
            target = action()
            if key:
                db.execute('INSERT INTO request_receipts VALUES (?,?,?,?)', (scope, key, digest, target['id']))
            return target

    def bind(self, kind, target, revision=0, retry=False):
        job = self.queue.enqueue(kind, target['id'], self.settings.job_max_attempts, revision, retry)
        target.update(job_id=job['id'], job_status=job['status'])
        return self.repo.save('lecture' if kind == 'transcribe' else 'quiz', target)

    def demo(self, title, course, key=None, owner_id=None):
        return self.command(f'demo:{owner_id}', key, [title, course], 'lecture', lambda:
            self.bind('transcribe', self.lectures.create(title, course, 'Bài giảng mẫu', True, owner_id=owner_id)))

    async def upload(self, root: Path, title, course, source, suffix, chunks, owner_id=None):
        def accepted(lecture):
            lecture['status'] = 'QUEUED'
            return self.bind('transcribe', lecture)
        lecture, _ = await self.lectures.accept_upload(root, title, course, source, suffix, chunks, accepted, owner_id)
        return lecture

    def retry_lecture(self, identifier, root, key=None, owner_id=None):
        def submit():
            lecture = self.repo.get('lecture', identifier)
            if lecture.get('job_id') and self.queue.get(lecture['job_id'])['status'] in ('QUEUED','RUNNING','RETRY_WAIT'):
                return lecture
            lecture, _ = self.lectures.retry(identifier, root)
            return self.bind('transcribe', lecture, retry=True)
        return self.command(f'retry_lecture:{owner_id}', key, identifier, 'lecture', submit)

    def generate(self, lecture_id, key=None, owner_id=None):
        def submit():
            for existing in self.repo.list('quiz'):
                if existing['lecture_id'] == lecture_id and existing.get('job_id'):
                    if self.queue.get(existing['job_id'])['status'] in ('QUEUED','RUNNING','RETRY_WAIT'):
                        return existing
            quiz = self.quizzes.start(lecture_id)
            if quiz['status'] in ('GENERATING','PROCESSING_AI'):
                return self.bind('generate', quiz, retry=True)
            return quiz
        return self.command(f'generate:{owner_id}', key, lecture_id, 'quiz', submit)

    def publish(self, identifier, revision, key=None, owner_id=None):
        def submit():
            quiz = self.repo.get('quiz', identifier)
            self.quizzes.check_revision(quiz, revision)
            if quiz['status'] == 'PUBLISHED':
                return quiz
            if quiz['status'] != 'APPROVED' or quiz['approved_revision'] != revision:
                raise ValueError('Chỉ được xuất bản phiên bản đã phê duyệt.')
            if quiz.get('job_id'):
                current = self.queue.get(quiz['job_id'])
                if current['kind'] == 'publish' and current['revision'] == revision and current['status'] in ('QUEUED','RUNNING','RETRY_WAIT'):
                    return quiz
            quiz.update(sync_status='SYNCING', error=None, error_info=None)
            return self.bind('publish', quiz, revision, retry=True)
        return self.command(f'publish:{owner_id}', key, [identifier, revision], 'quiz', submit)

    def recover_legacy(self, root):
        # Only adopt pre-M2 active records. Never reset jobs owned by a live worker.
        with self.repo.transaction():
            for lecture in self.repo.list('lecture'):
                if not lecture.get('job_id') and lecture['status'] in ('QUEUED','PROCESSING'):
                    path = root / 'media' / lecture['id'] / lecture.get('media_name', 'missing')
                    if lecture['demo'] or path.is_file():
                        self.bind('transcribe', lecture)
                    else:
                        lecture.update(status='FAILED', error='Thiếu file gốc; hãy tải lên lại.')
                        self.repo.save('lecture', lecture)
            for quiz in self.repo.list('quiz'):
                if quiz.get('job_id'):
                    continue
                if quiz['status'] in ('GENERATING','PROCESSING_AI'):
                    self.bind('generate', quiz)
                elif quiz['sync_status'] == 'SYNCING':
                    if quiz['status'] == 'APPROVED' and quiz['approved_revision'] == quiz['revision']:
                        self.bind('publish', quiz, quiz['revision'])
                    else:
                        quiz.update(sync_status='FAILED', error='Phiên bản chưa được phê duyệt; kiểm tra trước khi xuất bản.')
                        self.repo.save('quiz', quiz)

    def job(self, identifier):
        result = self.queue.get(identifier)
        # Internal ownership token is not part of the public API.
        return {key: value for key, value in result.items() if key not in ('token', 'worker_id')}
