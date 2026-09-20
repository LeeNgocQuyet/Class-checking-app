import wave
import pytest
from app.checkpoints import CheckpointSpeechToText
from app.domain import Segment
from app.repositories import Repository
from app.services import LectureService
from app.config import Settings


def audio(path, seconds=1):
    with wave.open(str(path), 'wb') as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16000)
        out.writeframes(b'\0\0' * int(16000 * seconds))


class Provider:
    def __init__(self):
        self.calls = []
        self.fail = True

    def transcribe(self, path, offset):
        self.calls.append(offset)
        if self.fail and offset > 0:
            raise ValueError('Simulated STT failure')
        return [Segment(id=f's{offset}', start=offset, end=offset+1, text='Nội dung thật')]


def test_retry_resumes_saved_chunks_across_repository_instances(tmp_path):
    paths = [tmp_path/'one.wav', tmp_path/'two.wav']
    audio(paths[0], 1.25)
    audio(paths[1])
    class Media:
        def prepare_playback(self, path):
            return path
        def chunks(self, path):
            return paths
    repo = Repository(tmp_path/'test.sqlite')
    provider = Provider()
    stt = CheckpointSpeechToText(provider, repo, {'model': 'one'})
    service = LectureService(repo, Media(), stt, Settings())
    lecture = service.create('Real', 'Web', 'upload')
    service.process(lecture['id'], paths[0])
    failed = repo.get('lecture', lecture['id'])
    assert failed['status'] == 'FAILED' and len(failed['segments']) == 1
    repo.save('lecture', {**failed, 'status': 'QUEUED'})
    provider.fail = False
    fresh_repo = Repository(tmp_path/'test.sqlite')
    service = LectureService(fresh_repo, Media(), CheckpointSpeechToText(provider, fresh_repo, {'model': 'one'}), Settings())
    service.process(lecture['id'], paths[0])
    result = repo.get('lecture', lecture['id'])
    assert result['status'] == 'READY' and len(result['segments']) == 2
    assert provider.calls == [0, 1.25, 1.25]
    assert result['segments'][1]['start'] == 1.25


def test_model_content_and_processing_changes_invalidate_cache(tmp_path):
    path = tmp_path/'source.wav'
    audio(path)
    repo = Repository(tmp_path/'test.sqlite')
    provider = Provider()
    cached = CheckpointSpeechToText(provider, repo, {'model': 'one', 'version': 1})
    cached.transcribe(path, 0)
    cached.transcribe(path, 0)
    assert len(provider.calls) == 1
    CheckpointSpeechToText(provider, repo, {'model': 'two', 'version': 1}).transcribe(path, 0)
    CheckpointSpeechToText(provider, repo, {'model': 'one', 'version': 2}).transcribe(path, 0)
    audio(path, 2)
    cached.transcribe(path, 0)
    assert len(provider.calls) == 4
