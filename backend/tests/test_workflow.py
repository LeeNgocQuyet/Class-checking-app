import wave
from pathlib import Path
import pytest
from app.domain import Question, validate_sources
from app.infrastructure import MediaProcessor, MockSpeechToText, MockQuizGenerator
from app.repositories import Repository
from app.services import LectureService, QuizService, DemoPortalService

class Gateway:
    def __init__(self, repo):
        self.portal = DemoPortalService(repo)
        self.calls = 0
        self.fail_after_receive = False
    def publish(self, quiz):
        self.calls += 1
        result = self.portal.receive(quiz)
        if self.fail_after_receive:
            self.fail_after_receive = False
            raise TimeoutError()
        return result['id']

@pytest.fixture
def workflow(tmp_path):
    repo = Repository(tmp_path/'test.sqlite')
    lectures = LectureService(repo, MediaProcessor(), MockSpeechToText())
    lecture = lectures.create('HTTP', 'Web', 'Demo', True)
    lectures.process(lecture['id'], None)
    gateway = Gateway(repo)
    service = QuizService(repo, MockQuizGenerator(), gateway)
    quiz = service.start(lecture['id'])
    service.generate(quiz['id'])
    return repo, service, gateway, quiz['id']

def approve(repo, service, identifier):
    q = repo.get('quiz', identifier)
    q = service.transition(identifier, 'review', q['revision'])
    return service.transition(identifier, 'approve', q['revision'])

def test_draft_cannot_publish(workflow):
    repo, service, gateway, identifier = workflow
    with pytest.raises(ValueError):
        service.publish(identifier, 1)
    assert gateway.calls == 0

def test_edit_invalidates_approval_and_stale_revision(workflow):
    repo, service, gateway, identifier = workflow
    q = approve(repo, service, identifier)
    old_revision = q['revision']
    q = service.edit(identifier, [Question(**x) for x in q['questions']], old_revision)
    assert q['status'] == 'UNDER_REVIEW' and q['approved_revision'] is None
    with pytest.raises(ValueError):
        service.publish(identifier, q['revision'])
    with pytest.raises(ValueError):
        service.transition(identifier, 'approve', old_revision)

def test_unknown_source_rejected(workflow):
    repo, service, gateway, identifier = workflow
    q = repo.get('quiz', identifier)
    question = Question(**q['questions'][0])
    question.source_ids = ['invented-slide-99']
    with pytest.raises(ValueError):
        service.edit(identifier, [question], q['revision'])

def test_publish_retry_is_idempotent_after_lost_response(workflow):
    repo, service, gateway, identifier = workflow
    q = approve(repo, service, identifier)
    gateway.fail_after_receive = True
    q = service.publish(identifier, q['revision'])
    assert q['status'] == 'APPROVED' and q['sync_status'] == 'FAILED'
    q = service.publish(identifier, q['revision'])
    assert q['status'] == 'PUBLISHED' and q['sync_status'] == 'SYNCED'
    assert len(repo.list('portal')) == 1
    service.publish(identifier, q['revision'])
    assert gateway.calls == 2
    with pytest.raises(ValueError):
        service.edit(identifier, [Question(**x) for x in q['questions']], q['revision'])

def test_provider_failure_is_not_mocked(tmp_path):
    class Broken:
        def generate(self, segments):
            raise ValueError('Missing API key')
    repo = Repository(tmp_path/'test.sqlite')
    lecture = {'id':'real','status':'READY','demo':False,'title':'Real audio','course':'Web',
        'segments':[s.model_dump() for s in MockSpeechToText().transcribe()]}
    repo.save('lecture',lecture)
    service = QuizService(repo,Broken(),Gateway(repo))
    q = service.start('real')
    service.generate(q['id'])
    q = repo.get('quiz',q['id'])
    assert q['status'] == 'GENERATION_FAILED' and not q['questions']

def test_duplicate_or_blank_answers_rejected():
    data = MockQuizGenerator().generate(MockSpeechToText().transcribe())[0].model_dump()
    data['options'] = [' A ', 'a', '', 'B']
    with pytest.raises(ValueError):
        Question(**data)

def test_ffmpeg_real_audio_chunking(tmp_path):
    source = tmp_path/'original.wav'
    with wave.open(str(source),'wb') as out:
        out.setnchannels(1); out.setsampwidth(2); out.setframerate(16000)
        out.writeframes(b'\0\0' * 16000 * 92)
    chunks = MediaProcessor().chunks(source)
    assert len(chunks) == 2
    with wave.open(str(chunks[0])) as audio:
        assert audio.getframerate() == 16000 and audio.getnchannels() == 1
        assert 89 <= audio.getnframes()/16000 <= 91

def test_portal_rejects_unapproved(workflow):
    repo, service, gateway, identifier = workflow
    with pytest.raises(ValueError):
        DemoPortalService(repo).receive(repo.get('quiz',identifier))
