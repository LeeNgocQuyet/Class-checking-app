from datetime import datetime, timezone
from uuid import uuid4
from pathlib import Path
from collections.abc import AsyncIterator
import wave
from .domain import Question, Segment, SpeechToTextProvider, QuizGenerator, LearningPlatformGateway, validate_sources
from .repositories import Repository
from .infrastructure import MediaProcessor, MockSpeechToText, MockQuizGenerator
from .config import Settings
from .errors import AppError, failure
import httpx
from .telemetry import event, operation, progress_callback

def now() -> str:
    return datetime.now(timezone.utc).isoformat()

class LectureService:
    def __init__(self, repo: Repository, media: MediaProcessor, stt: SpeechToTextProvider, settings: Settings | None = None):
        self.repo, self.media, self.stt = repo, media, stt
        self.settings = settings or Settings.load()

    def create(self, title: str, course: str, source: str, demo: bool = False, status: str = 'QUEUED', owner_id: str | None = None) -> dict:
        return self.repo.save('lecture', {'id': uuid4().hex, 'title': title, 'course': course, 'source': source,
            'demo': demo, 'status': status, 'progress': 'Đang chờ xử lý', 'segments': [], 'created_at': now(), 'error': None,
            'owner_id': owner_id})

    def playback_file(self, identifier: str, root: Path) -> Path:
        lecture = self.repo.get('lecture', identifier)
        source = root / 'media' / lecture['id'] / lecture.get('media_name', 'missing')
        if not source.is_file():
            raise KeyError('Không có bản ghi âm.')
        return self.media.prepare_playback(source)

    async def accept_upload(self, root: Path, title: str, course: str, source: str, suffix: str,
                            chunks: AsyncIterator[bytes], on_accept=None, owner_id: str | None = None) -> tuple[dict, Path]:
        if suffix not in ('.mp3','.mp4','.webm','.wav','.m4a'):
            raise ValueError('Chọn file MP3, MP4, WebM, WAV hoặc M4A.')
        lecture = self.create(title, course, 'Google Meet / Chrome' if source == 'meeting' else 'Tải lên', status='UPLOADING', owner_id=owner_id)
        folder = root / 'media' / lecture['id']
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / ('original' + suffix)
        size = 0
        try:
            temporary = path.with_suffix(path.suffix + '.pending')
            with temporary.open('wb') as output:
                async for chunk in chunks:
                    size += len(chunk)
                    if size > self.settings.upload_max_mb*1024*1024:
                        raise ValueError(f'File vượt giới hạn {self.settings.upload_max_mb} MB.')
                    output.write(chunk)
            if not size:
                raise ValueError('File trống.')
            temporary.replace(path)
        except Exception as exc:
            path.with_suffix(path.suffix + '.pending').unlink(missing_ok=True)
            lecture.update(status='FAILED', error=str(exc) if isinstance(exc,ValueError) else 'Upload không hoàn tất. Hãy thử lại.')
            self.repo.save('lecture', lecture)
            raise ValueError(lecture['error']) from exc
        lecture['media_name'] = path.name
        with self.repo.transaction():
            self.repo.save('lecture', lecture)
            if on_accept:
                lecture = on_accept(lecture)
            return lecture, path

    def retry(self, identifier: str, root: Path) -> tuple[dict, Path]:
        with self.repo.transaction():
            lecture = self.repo.get('lecture', identifier)
            if lecture['status'] != 'FAILED':
                raise ValueError('Chỉ thử lại bài giảng xử lý thất bại.')
            path = root / 'media' / identifier / lecture.get('media_name','missing')
            if not lecture['demo'] and not path.is_file():
                raise ValueError('Không còn file gốc. Hãy tải lên lại.')
            lecture.update(status='QUEUED', error=None, error_info=None)
            return self.repo.save('lecture', lecture), path

    def process(self, identifier: str, path: Path | None):
        with self.repo.transaction():
            lecture = self.repo.get('lecture', identifier)
            if lecture['status'] != 'QUEUED':
                return
            lecture.update(status='PROCESSING', error=None, error_info=None, segments=[], progress='Chuẩn hóa âm thanh')
            self.repo.save('lecture', lecture)
        context = operation.set({'lecture_id': identifier, 'attempt_id': uuid4().hex})
        def update_progress(message):
            lecture['progress'] = message
            self.repo.save('lecture', lecture)
        progress_context = progress_callback.set(update_progress)
        try:
            lecture.update(status='PROCESSING', error=None, error_info=None, progress='Chuẩn hóa âm thanh')
            self.repo.save('lecture', lecture)
            if lecture['demo']:
                segments = MockSpeechToText().transcribe()
            else:
                lecture['progress'] = 'Chuẩn bị audio phát lại có thời lượng đầy đủ'
                self.repo.save('lecture', lecture)
                self.media.prepare_playback(path)
                chunks = self.media.chunks(path)
                segments = []
                offset = 0.0
                for i, chunk in enumerate(chunks):
                    lecture['progress'] = f'Nhận dạng giọng nói: đoạn {i+1}/{len(chunks)}'
                    self.repo.save('lecture', lecture)
                    segments.extend(self.stt.transcribe(chunk, offset))
                    lecture.update(segments=[s.model_dump() for s in segments],
                                   completed_chunks=i+1, total_chunks=len(chunks))
                    self.repo.save('lecture', lecture)
                    with wave.open(str(chunk)) as audio:
                        offset += audio.getnframes() / audio.getframerate()
            if not segments:
                raise ValueError('Không nhận dạng được lời nói. Hãy kiểm tra âm thanh bản ghi.')
            lecture.update(segments=[s.model_dump() for s in segments], status='READY', progress='Transcript sẵn sàng')
        except Exception as exc:
            lecture.update(status='FAILED', **failure(exc, 'Xử lý âm thanh thất bại hoặc quá thời gian. Hãy thử lại.'))
            event('lecture_failed', code=lecture['error_info']['code'])
        finally:
            progress_callback.reset(progress_context)
            operation.reset(context)
        self.repo.save('lecture', lecture)

class QuizService:
    def __init__(self, repo: Repository, generator: QuizGenerator, gateway: LearningPlatformGateway):
        self.repo, self.generator, self.gateway = repo, generator, gateway

    def start(self, lecture_id: str) -> dict:
        with self.repo.transaction():
            lecture = self.repo.get('lecture', lecture_id)
            if lecture['status'] != 'READY':
                raise ValueError('Cần transcript sẵn sàng trước khi sinh câu hỏi.')
            existing = [q for q in self.repo.list('quiz') if q['lecture_id'] == lecture_id]
            if existing:
                quiz = existing[0]
                if quiz['status'] == 'GENERATION_FAILED':
                    quiz.update(status='GENERATING', error=None, error_info=None)
                    return self.repo.save('quiz', quiz)
                return quiz
            return self.repo.save('quiz', {'id': uuid4().hex, 'lecture_id': lecture_id, 'title': lecture['title'],
                'course': lecture['course'], 'demo': lecture['demo'], 'owner_id': lecture.get('owner_id'),
                'status': 'GENERATING', 'revision': 1,
                'approved_revision': None, 'questions': [], 'sync_status': 'NOT_SYNCED', 'external_id': None,
                'error': None, 'created_at': now()})

    def generate(self, identifier: str):
        # Transactional claim; durable worker also fences every save using its lease.
        with self.repo.transaction():
            quiz = self.repo.get('quiz', identifier)
            if quiz['status'] != 'GENERATING':
                return
            quiz['status'] = 'PROCESSING_AI'
            self.repo.save('quiz', quiz)
        context = operation.set({'quiz_id': identifier, 'attempt_id': uuid4().hex})
        def update_progress(message):
            quiz['progress'] = message
            self.repo.save('quiz', quiz)
        progress_context = progress_callback.set(update_progress)
        try:
            lecture = self.repo.get('lecture', quiz['lecture_id'])
            provider = MockQuizGenerator() if lecture['demo'] else self.generator
            questions = provider.generate([Segment(**s) for s in lecture['segments']])
            validate_sources(questions, lecture['segments'])
            quiz.update(questions=[q.model_dump() for q in questions], status='DRAFT', progress='Câu hỏi sẵn sàng để kiểm duyệt')
        except Exception as exc:
            quiz.update(status='GENERATION_FAILED', **failure(exc, 'Không kết nối được AI. Hãy thử lại.'))
            event('quiz_failed', code=quiz['error_info']['code'])
        finally:
            progress_callback.reset(progress_context)
            operation.reset(context)
        self.repo.save('quiz', quiz)

    def edit(self, identifier: str, questions: list[Question], revision: int) -> dict:
        with self.repo.transaction():
            quiz = self.repo.get('quiz', identifier)
            self.check_revision(quiz, revision)
            if quiz['status'] not in ('DRAFT', 'UNDER_REVIEW', 'APPROVED') or quiz['sync_status'] == 'SYNCING':
                raise ValueError('Không thể sửa quiz đang xử lý hoặc đã xuất bản.')
            validate_sources(questions, self.repo.get('lecture', quiz['lecture_id'])['segments'])
            quiz.update(questions=[q.model_dump() for q in questions], revision=revision+1,
                approved_revision=None, status='UNDER_REVIEW', sync_status='NOT_SYNCED', error=None)
            return self.repo.save('quiz', quiz)

    def transition(self, identifier: str, action: str, revision: int) -> dict:
        with self.repo.transaction():
            quiz = self.repo.get('quiz', identifier)
            self.check_revision(quiz, revision)
            target = {('DRAFT','review'): 'UNDER_REVIEW', ('UNDER_REVIEW','approve'): 'APPROVED',
                ('UNDER_REVIEW','reject'): 'DRAFT', ('PUBLISHED','close'): 'CLOSED'}.get((quiz['status'],action))
            if not target:
                raise ValueError('Chuyển trạng thái không hợp lệ.')
            if target == 'APPROVED':
                if not quiz['questions']:
                    raise ValueError('Quiz phải có ít nhất một câu hỏi.')
                validate_sources([Question(**q) for q in quiz['questions']], self.repo.get('lecture', quiz['lecture_id'])['segments'])
                quiz['approved_revision'] = revision
            quiz['status'] = target
            quiz['revision'] += 1
            if target == 'APPROVED':
                quiz['approved_revision'] = quiz['revision']
            return self.repo.save('quiz', quiz)

    def publish(self, identifier: str, revision: int, managed: bool = False) -> dict:
        with self.repo.transaction():
            quiz = self.repo.get('quiz', identifier)
            self.check_revision(quiz, revision)
            if quiz['status'] == 'PUBLISHED':
                return quiz
            if quiz['status'] != 'APPROVED' or quiz['approved_revision'] != revision:
                raise ValueError('Chỉ được xuất bản phiên bản đã phê duyệt.')
            if quiz['sync_status'] == 'SYNCING' and not managed:
                raise ValueError('Quiz đang được gửi sang portal.')
            quiz.update(sync_status='SYNCING', error=None)
            self.repo.save('quiz', quiz)
        try:
            external_id = self.gateway.publish(quiz)
            quiz.update(status='PUBLISHED', sync_status='SYNCED', external_id=external_id, published_revision=revision)
        except Exception as exc:
            if isinstance(exc, (httpx.TransportError, TimeoutError)):
                exc = AppError('PORTAL_UNAVAILABLE', 'Portal tạm thời không kết nối được.', retryable=True)
            quiz.update(sync_status='SYNCING' if managed else 'FAILED',
                        **failure(exc, 'Chưa gửi được sang portal. Có thể thử xuất bản lại an toàn.'))
        return self.repo.save('quiz', quiz)

    @staticmethod
    def check_revision(quiz: dict, revision: int):
        if quiz['revision'] != revision:
            raise ValueError('Dữ liệu đã thay đổi. Hãy tải lại trước khi tiếp tục.')

class DemoPortalService:
    def __init__(self, repo: Repository):
        self.repo = repo

    def receive(self, quiz: dict) -> dict:
        if quiz.get('status') != 'APPROVED' or quiz.get('approved_revision') != quiz.get('revision'):
            raise ValueError('Portal chỉ nhận quiz đã duyệt.')
        identifier = f"portal-{quiz['id']}-{quiz['revision']}"
        with self.repo.transaction():
            try:
                existing = self.repo.get('portal', identifier)
            except KeyError:
                existing = None
            if existing:
                # Retry metadata may change; the approved content must not.
                fields = ('revision','approved_revision','title','course','questions','lecture_id','demo')
                if any(existing.get(field) != quiz.get(field) for field in fields):
                    raise ValueError('Phiên bản đã xuất bản có nội dung khác. Không được ghi đè.')
                return existing
            return self.repo.save('portal', {**quiz, 'id': identifier, 'origin_id': quiz['id'], 'received_at': now()})
