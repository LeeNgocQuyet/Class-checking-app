import shutil
import subprocess
from pathlib import Path
from threading import RLock
import httpx
import imageio_ffmpeg
from .domain import Segment, Question, QuestionSet, validate_sources
from .config import Settings
from .errors import AppError
from .ai_http import AIHttp, check_response
from .checkpoints import file_digest
from .quiz_prompt import payload, input_estimate
from .telemetry import event

class MediaProcessor:
    def __init__(self):
        self.playback_lock = RLock()

    def prepare_playback(self, source: Path) -> Path:
        # MediaRecorder WebM may have no duration/cues. Finalize a seekable
        # audio-only MP4 without changing the original used for transcription.
        target = source.parent / 'playback.m4a'
        with self.playback_lock:
            if target.is_file() and target.stat().st_size > 0:
                return target
            temporary = source.parent / 'playback.pending.m4a'
            try:
                ffmpeg_bin = shutil.which('ffmpeg') or imageio_ffmpeg.get_ffmpeg_exe()
                result = subprocess.run([ffmpeg_bin, '-nostdin', '-y', '-i', str(source),
                    '-map', '0:a:0', '-vn', '-c:a', 'aac', '-b:a', '96k', '-ar', '44100', '-ac', '2',
                    '-movflags', '+faststart', str(temporary)],
                    capture_output=True, timeout=300, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                if result.returncode or not temporary.is_file() or not temporary.stat().st_size:
                    raise ValueError('Không tạo được audio phát lại. File gốc vẫn được giữ nguyên.')
                temporary.replace(target)
                return target
            finally:
                temporary.unlink(missing_ok=True)

    def chunks(self, source: Path, *, output_dir: Path | None = None) -> list[Path]:
        folder = output_dir if output_dir is not None else source.parent / 'chunks' / file_digest(source)
        folder.mkdir(parents=True, exist_ok=True)
        ffmpeg_bin = shutil.which('ffmpeg') or imageio_ffmpeg.get_ffmpeg_exe()
        result = subprocess.run([ffmpeg_bin, '-nostdin', '-y', '-i', str(source),
            '-map', '0:a:0', '-vn', '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le',
            '-f', 'segment', '-segment_time', '90', '-reset_timestamps', '1', str(folder / '%04d.wav')],
            capture_output=True, timeout=300, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if result.returncode:
            raise ValueError('Không đọc được âm thanh. Kiểm tra file hoặc bật chia sẻ âm thanh tab.')
        chunks = sorted(folder.glob('*.wav'))
        if not chunks:
            raise ValueError('Bản ghi không có âm thanh.')
        return chunks

class GroqSpeechToText:
    def __init__(self, settings: Settings | None = None, http: AIHttp | None = None):
        self.settings = settings or Settings.load()
        self.http = http or AIHttp(self.settings, 'Groq', self.settings.groq_min_interval)

    def transcribe(self, path: Path, offset: float) -> list[Segment]:
        key = self.settings.groq_api_key.get_secret_value()
        if not key:
            raise AppError('AI_NOT_CONFIGURED', 'Chưa cấu hình GROQ_API_KEY trong backend/.env.', status=503)
        def send(client):
            # Reopen on every attempt: a retried multipart body must not be empty.
            with path.open('rb') as audio:
                return client.post('https://api.groq.com/openai/v1/audio/transcriptions',
                    headers={'Authorization': f'Bearer {key}'}, files={'file': (path.name, audio, 'audio/wav')},
                    data={'model': self.settings.groq_stt_model, 'response_format': 'verbose_json',
                        'prompt': 'Bài giảng tiếng Việt xen thuật ngữ English. Giữ nguyên ngôn ngữ người nói.', 'temperature': '0'})
        response = self.http.call(send)
        event('stt_response', provider='Groq', model=self.settings.groq_stt_model, offset=offset)
        try:
            return [Segment(id=f's{offset:.6f}-{i}', start=offset + s['start'], end=offset + s['end'], text=s['text'].strip())
                for i, s in enumerate(response.json()['segments']) if s['text'].strip()]
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise AppError('AI_INVALID_RESPONSE', 'Groq trả về transcript không hợp lệ.') from exc

class GeminiQuizGenerator:
    def __init__(self, settings: Settings | None = None, http: AIHttp | None = None):
        self.settings = settings or Settings.load()
        self.http = http or AIHttp(self.settings, 'Gemini', self.settings.gemini_min_interval)

    def generate(self, segments: list[Segment]) -> list[Question]:
        return self.generate_group(segments, self.settings.quiz_question_count)

    def generate_group(self, segments: list[Segment], count: int) -> list[Question]:
        key = self.settings.gemini_api_key.get_secret_value()
        if not key:
            raise AppError('AI_NOT_CONFIGURED', 'Chưa cấu hình GEMINI_API_KEY trong backend/.env.', status=503)
        if input_estimate(segments, count, self.settings.quiz_output_tokens) > self.settings.quiz_input_tokens:
            raise AppError('AI_INPUT_TOO_LARGE', 'Nội dung vượt ngân sách token của một request.')
        model = self.settings.gemini_model
        response = self.http.call(lambda client: client.post(f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent',
                headers={'x-goog-api-key': key}, json=payload(segments, count, self.settings.quiz_output_tokens)))
        try:
            body = response.json()
            usage = body.get('usageMetadata', {})
            event('ai_usage', provider='Gemini', model=model,
                  input_tokens=usage.get('promptTokenCount'), output_tokens=usage.get('candidatesTokenCount'),
                  total_tokens=usage.get('totalTokenCount'))
            candidate = body['candidates'][0]
            if candidate.get('finishReason') == 'MAX_TOKENS':
                raise AppError('AI_OUTPUT_TRUNCATED', 'Đầu ra AI bị cắt do giới hạn token. Tăng ngân sách đầu ra hoặc giảm số câu hỏi.')
            if candidate.get('finishReason') != 'STOP':
                raise AppError('AI_INVALID_RESPONSE', 'AI không hoàn tất câu trả lời. Kiểm tra nội dung rồi thử lại.')
            parts = candidate['content']['parts']
            data = QuestionSet.model_validate_json(''.join(p.get('text', '') for p in parts if not p.get('thought')))
            validate_sources(data.questions, [s.model_dump() for s in segments])
            if len(data.questions) != count:
                raise AppError('AI_INSUFFICIENT_QUESTIONS', 'AI chưa tạo đủ số câu có căn cứ. Hãy kiểm tra nội dung hoặc giảm số câu.')
            return data.questions
        except AppError:
            raise
        except (KeyError, IndexError, ValueError, TypeError, AttributeError) as exc:
            raise AppError('AI_INVALID_RESPONSE', 'Gemini trả về JSON hoặc nguồn câu hỏi không hợp lệ. Hãy thử tạo lại.') from exc

class HttpDemoPortalGateway:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or Settings.load()

    def publish(self, quiz: dict) -> str:
        with httpx.Client(timeout=20) as client:
            response = client.post(self.settings.portal_url,
                headers={'X-Portal-Token': self.settings.portal_token.get_secret_value()}, json=quiz)
        check_response(response, 'Portal')
        return response.json()['id']

DEMO_TEXTS = [
    'HTTP là giao thức giao tiếp giữa client và server. Client gửi request và server trả về response.',
    'Phương thức GET dùng để lấy tài nguyên. GET không nên làm thay đổi trạng thái dữ liệu trên server.',
    'POST thường được dùng để tạo tài nguyên mới, ví dụ tạo một bài viết. Dữ liệu gửi trong request body.',
    'Mã trạng thái 404 Not Found cho biết không tìm thấy tài nguyên được yêu cầu. 200 OK thể hiện thành công.',
    'API cần kiểm tra quyền ở backend. Chỉ ẩn nút trên giao diện không ngăn người dùng gọi API trực tiếp.'
]

class MockSpeechToText:
    def transcribe(self, path: Path | None = None, offset: float = 0) -> list[Segment]:
        return [Segment(id=f'demo-{i}', start=i*60, end=i*60+45, text=t) for i,t in enumerate(DEMO_TEXTS)]

class MockQuizGenerator:
    def generate(self, segments: list[Segment]) -> list[Question]:
        rows = [
            ('Ai gửi request trong mô hình HTTP?', ['Client', 'Server luôn gửi trước', 'Database', 'Trình biên dịch'], 0),
            ('Phương thức nào dùng để lấy tài nguyên?', ['POST', 'GET', 'DELETE', 'PATCH'], 1),
            ('Theo bài giảng, POST thường được dùng để làm gì?', ['Xóa cache', 'Đọc tài nguyên', 'Tạo tài nguyên mới', 'Đóng kết nối'], 2),
            ('Mã 404 cho biết điều gì?', ['Thành công', 'Chuyển hướng', 'Chưa đăng nhập', 'Không tìm thấy tài nguyên'], 3),
            ('Việc kiểm tra quyền cần được thực hiện ở đâu?', ['Chỉ ở CSS', 'Chỉ ở trình duyệt', 'Backend', 'Chỉ ẩn nút'], 2)
        ]
        return [Question(text=t, options=o, correct_index=c, explanation=DEMO_TEXTS[i], source_ids=[segments[i].id]) for i,(t,o,c) in enumerate(rows)]
