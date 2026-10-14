import io
import wave
import pytest
from fastapi.testclient import TestClient
import app.main as main
from app.repositories import Repository
from app.services import LectureService, QuizService, DemoPortalService
from app.infrastructure import MediaProcessor, GroqSpeechToText, MockQuizGenerator
from app.config import Settings
from app.job_service import JobService
from app.worker import Worker
from app.auth import AuthService

@pytest.fixture
def client(tmp_path, monkeypatch):
    repo = Repository(tmp_path/'api.sqlite')
    monkeypatch.setattr(main,'repo',repo)
    monkeypatch.setattr(main,'DATA',tmp_path)
    monkeypatch.setattr(main,'lectures',LectureService(repo,MediaProcessor(),GroqSpeechToText(Settings())))
    monkeypatch.setattr(main,'portal',DemoPortalService(repo))
    class Gateway:
        def publish(self,quiz):
            return main.portal.receive(quiz)['id']
    monkeypatch.setattr(main,'quizzes',QuizService(repo,MockQuizGenerator(),Gateway()))
    monkeypatch.setattr(main,'jobs',JobService(repo,main.lectures,main.quizzes,Settings(data_dir=tmp_path)))
    monkeypatch.delenv('GROQ_API_KEY',raising=False)
    AuthService(repo).create_user('admin@example.test', 'long-demo-password', 'admin')
    with TestClient(main.app) as client:
        session = client.post('/api/auth/login', json={
            'email': 'admin@example.test', 'password': 'long-demo-password'}).json()
        client.headers.update({'X-CSRF-Token': session['csrf_token']})
        yield client

def test_api_approval_and_validation(client):
    lecture=client.post('/api/lectures/demo',json={'title':'HTTP'}).json()
    drain()
    quiz=client.post(f"/api/lectures/{lecture['id']}/quiz").json()
    drain()
    identifier=quiz['id']
    assert client.post(f'/api/quizzes/{identifier}/publish',json={'revision':1}).status_code==409
    quiz=client.get('/api/quizzes').json()[0]
    quiz['questions'][0]['source_ids']=['fabricated']
    assert client.put(f'/api/quizzes/{identifier}',json={'revision':1,'questions':quiz['questions']}).status_code==409
    assert client.get('/api/lectures/unknown').status_code==404

def test_real_upload_missing_key_has_explicit_error(client):
    content=io.BytesIO()
    with wave.open(content,'wb') as audio:
        audio.setnchannels(1);audio.setsampwidth(2);audio.setframerate(16000)
        audio.writeframes(b'\0\0'*32000)
    result=client.post('/api/lectures/upload',data={'title':'Real upload'},files={'file':('test.wav',content.getvalue(),'audio/wav')})
    assert result.status_code==202
    assert client.get('/api/lectures/'+result.json()['id']).json()['status'] == 'QUEUED'
    drain()
    lecture=client.get('/api/lectures/'+result.json()['id']).json()
    assert lecture['status']=='FAILED' and not lecture['demo'] and lecture['segments']==[]
    assert 'GROQ_API_KEY' in lecture['error']
    assert lecture['error_info']['code'] == 'AI_NOT_CONFIGURED'
    media_url = '/api/lectures/'+lecture['id']+'/media'
    response = client.get(media_url)
    assert response.status_code==200
    assert response.headers['content-type']=='audio/mp4'
    partial = client.get(media_url, headers={'Range':'bytes=0-99'})
    assert partial.status_code==206 and len(partial.content)==100
    assert partial.headers['content-range'].startswith('bytes 0-99/')

def test_empty_and_unsupported_uploads(client):
    assert client.post('/api/lectures/upload',data={'title':'Empty'},files={'file':('test.wav',b'','audio/wav')}).status_code==409
    assert client.post('/api/lectures/upload',data={'title':'Wrong'},files={'file':('test.txt',b'hello','text/plain')}).status_code==409


def test_api_errors_keep_detail_and_add_structured_info(client, monkeypatch):
    from app.errors import AppError
    lecture = client.post('/api/lectures/demo', json={'title': 'HTTP'}).json()
    def rate_limited(*args):
        raise AppError('AI_RATE_LIMITED', 'Chờ quota', retryable=True, retry_after_seconds=30, status=429)
    monkeypatch.setattr(main.jobs, 'retry_lecture', rate_limited)
    response = client.post(f"/api/lectures/{lecture['id']}/retry")
    assert response.status_code == 429
    body = response.json()
    assert body['detail'] == body['error']['message'] == 'Chờ quota'
    assert body['error']['retry_after_seconds'] == 30 and body['error']['retry_at'] > 0


def drain():
    worker = Worker(main.repo, main.lectures, main.quizzes, main.jobs.settings)
    for _ in range(10):
        if not worker.run_once(heartbeat=False):
            return
    raise AssertionError('Unexpected endless queue')


def test_api_returns_accepted_job_and_replays_idempotent_requests(client):
    headers = {'Idempotency-Key': 'same-demo'}
    first = client.post('/api/lectures/demo', json={'title':'HTTP'}, headers=headers)
    second = client.post('/api/lectures/demo', json={'title':'HTTP'}, headers=headers)
    assert first.status_code == 202 and second.json()['id'] == first.json()['id']
    assert client.post('/api/lectures/demo', json={'title':'Different'}, headers=headers).status_code == 409
    job = client.get('/api/jobs/'+first.json()['job_id']).json()
    assert job['status'] == 'QUEUED' and 'token' not in job and 'worker_id' not in job
    drain()
    assert client.get('/api/jobs/'+job['id']).json()['status'] == 'SUCCEEDED'
    lecture_id = first.json()['id']
    q1 = client.post(f'/api/lectures/{lecture_id}/quiz').json()
    q2 = client.post(f'/api/lectures/{lecture_id}/quiz').json()
    assert q1['id'] == q2['id'] and q1['job_id'] == q2['job_id']
