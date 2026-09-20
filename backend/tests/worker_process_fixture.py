"""Explicit test-only providers for process-crash tests; never imported by the application."""
import sys
import time
from pathlib import Path

# Executed as a script in a fresh interpreter.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import Settings
from app.repositories import Repository
from app.domain import Segment
from app.checkpoints import CheckpointSpeechToText
from app.services import LectureService, QuizService
from app.infrastructure import MockQuizGenerator
from app.worker import Worker

root = Path(sys.argv[1])
mode = sys.argv[2]
settings = Settings(data_dir=root, worker_lease_seconds=5, worker_heartbeat_seconds=1)
repo = Repository(root/'worker.sqlite')


class TestMedia:
    def prepare_playback(self, source):
        return source
    def chunks(self, source):
        return [root/'one.wav', root/'two.wav']


class TestSTT:
    def transcribe(self, path, offset):
        with (root/'calls.txt').open('a') as out:
            out.write(f'{offset}\n')
        if offset and mode == 'pause':
            (root/'blocked').write_text('test provider is waiting')
            time.sleep(60)
        return [Segment(id=f's{offset}', start=offset, end=offset+1, text='Explicit test fixture')]


lectures = LectureService(repo, TestMedia(), CheckpointSpeechToText(TestSTT(), repo, {'test':1}), settings)
quizzes = QuizService(repo, MockQuizGenerator(), None)
Worker(repo, lectures, quizzes, settings).run_once()
