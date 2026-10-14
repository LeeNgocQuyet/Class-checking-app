"""Authorization must hold for lists, guessed IDs, jobs, media and upload parts."""
import asyncio
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.auth import AuthService
from app.errors import AppError
from app.bootstrap import build
from app.config import Settings
from app.uploads import UploadService
from app.worker import Worker


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    settings = Settings(data_dir=tmp_path)
    repo, lectures, quizzes, portal, jobs = build(settings)
    for name, value in [('repo', repo), ('DATA', tmp_path), ('lectures', lectures),
                        ('quizzes', quizzes), ('portal', portal), ('jobs', jobs),
                        ('uploads', UploadService(jobs))]:
        monkeypatch.setattr(main, name, value)
    accounts = AuthService(repo)
    accounts.create_user('a@example.test', 'password-for-user-a')
    accounts.create_user('b@example.test', 'password-for-user-b')
    accounts.create_user('admin@example.test', 'password-for-admin', 'admin')
    return repo, jobs


def login(client, email, password):
    result = client.post('/api/auth/login', json={'email': email, 'password': password})
    assert result.status_code == 200
    client.headers.update({'X-CSRF-Token': result.json()['csrf_token']})
    return result.json()['user']


def test_session_csrf_and_logout(isolated):
    with TestClient(main.app) as client:
        assert client.get('/api/lectures').status_code == 401
        assert client.post('/api/auth/login', json={
            'email': 'a@example.test', 'password': 'wrong'}).status_code == 401
        assert client.post('/api/auth/login', json={
            'email': 'a@example.test', 'password': 'password-for-user-a'},
            headers={'Origin': 'https://another-site.example'}).status_code == 403
        login(client, 'a@example.test', 'password-for-user-a')
        assert client.get('/api/auth/me').status_code == 200
        assert client.post('/api/lectures/demo', json={'title': 'Test'},
                           headers={'X-CSRF-Token': 'wrong'}).status_code == 403
        assert client.post('/api/lectures/demo', json={'title': 'Test'}).status_code == 202
        assert client.post('/api/auth/logout').status_code == 200
        assert client.get('/api/lectures').status_code == 401


def test_login_rate_limit_and_expired_session(isolated):
    repo, _ = isolated
    with TestClient(main.app) as client:
        for _ in range(5):
            assert client.post('/api/auth/login', json={
                'email': 'a@example.test', 'password': 'wrong'}).status_code == 401
        assert client.post('/api/auth/login', json={
            'email': 'a@example.test', 'password': 'password-for-user-a'}).status_code == 429
        repo.clock = lambda: 10000000000
        login(client, 'a@example.test', 'password-for-user-a')
        repo.clock = lambda: 10000000000 + 8 * 24 * 60 * 60
        assert client.get('/api/auth/me').status_code == 401


def test_owner_isolation_for_lecture_quiz_job_portal_and_upload(isolated):
    repo, jobs = isolated
    with TestClient(main.app) as owner, TestClient(main.app) as other, TestClient(main.app) as admin:
        owner_user = login(owner, 'a@example.test', 'password-for-user-a')
        login(other, 'b@example.test', 'password-for-user-b')
        login(admin, 'admin@example.test', 'password-for-admin')
        lecture = owner.post('/api/lectures/demo', json={'title': 'Private demo'}).json()
        lecture_id, job_id = lecture['id'], lecture['job_id']
        assert lecture['owner_id'] == owner_user['id']
        assert other.get('/api/lectures').json() == []
        assert other.get('/api/lectures/' + lecture_id).status_code == 404
        assert other.get('/api/jobs/' + job_id).status_code == 404
        assert other.get('/api/lectures/' + lecture_id + '/media').status_code == 404
        assert other.post('/api/lectures/' + lecture_id + '/quiz').status_code == 404
        assert admin.get('/api/lectures/' + lecture_id).status_code == 200
        worker = Worker(repo, main.lectures, main.quizzes, jobs.settings)
        assert worker.run_once()
        quiz = owner.post('/api/lectures/' + lecture_id + '/quiz').json()
        assert worker.run_once()
        assert other.get('/api/quizzes').json() == []
        questions = owner.get('/api/quizzes').json()[0]['questions']
        assert other.put('/api/quizzes/' + quiz['id'], json={
            'revision': 1, 'questions': questions}).status_code == 404
        assert other.post('/api/quizzes/' + quiz['id'] + '/review',
                          json={'revision': 1}).status_code == 404
        assert owner.get('/api/quizzes').json()[0]['id'] == quiz['id']
        assert admin.get('/api/quizzes').json()[0]['id'] == quiz['id']
        reviewed = owner.post('/api/quizzes/' + quiz['id'] + '/review',
                              json={'revision': 1}).json()
        approved = owner.post('/api/quizzes/' + quiz['id'] + '/approve',
                              json={'revision': reviewed['revision']}).json()
        main.portal.receive(approved)
        assert other.get('/api/demo-portal/quizzes').json() == []
        assert len(owner.get('/api/demo-portal/quizzes').json()) == 1
        assert len(admin.get('/api/demo-portal/quizzes').json()) == 1
        manifest = {'title': 'Audio', 'course': 'Web', 'source': 'upload',
                    'suffix': '.wav', 'size': 3,
                    'hashes': ['ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad']}
        upload = owner.post('/api/uploads', json=manifest, headers={'Idempotency-Key': 'up'}).json()
        other_upload = other.post('/api/uploads', json=manifest, headers={'Idempotency-Key': 'up'}).json()
        assert other_upload['id'] != upload['id']
        path = '/api/uploads/' + upload['id']
        assert other.get(path).status_code == 404
        assert other.put(path + '/chunks/0', content=b'abc').status_code == 404
        assert other.post(path + '/complete').status_code == 404
        assert owner.put(path + '/chunks/0', content=b'abc').status_code == 200


def test_idempotency_keys_are_scoped_to_account(isolated):
    with TestClient(main.app) as first, TestClient(main.app) as second:
        login(first, 'a@example.test', 'password-for-user-a')
        login(second, 'b@example.test', 'password-for-user-b')
        headers = {'Idempotency-Key': 'same-client-key'}
        a = first.post('/api/lectures/demo', json={'title': 'Same'}, headers=headers).json()
        b = second.post('/api/lectures/demo', json={'title': 'Same'}, headers=headers).json()
        assert a['id'] != b['id']
        assert first.post('/api/lectures/demo', json={'title': 'Same'}, headers=headers).json()['id'] == a['id']


def test_legacy_records_are_claimed_by_first_admin(tmp_path):
    settings = Settings(data_dir=tmp_path)
    repo, lectures, _, _, jobs = build(settings)
    lecture = jobs.demo('Old demo', 'Web')
    accounts = AuthService(repo)
    user = accounts.create_user('user@example.test', 'password-for-user')
    assert accounts.visible(user, 'lecture') == []
    admin = accounts.create_user('admin@example.test', 'password-for-admin', 'admin')
    assert repo.get('lecture', lecture['id'])['owner_id'] == admin['id']


def test_password_reset_and_account_lock_revoke_sessions(tmp_path):
    accounts = AuthService(build(Settings(data_dir=tmp_path))[0])
    accounts.create_user('admin@example.test', 'password-for-admin', 'admin')
    accounts.create_user('user@example.test', 'password-for-user')
    _, token, _ = accounts.login('user@example.test', 'password-for-user')
    accounts.set_password('user@example.test', 'new-password-for-user')
    with pytest.raises(AppError, match='hết hạn'):
        accounts.session(token)
    with pytest.raises(AppError, match='không đúng'):
        accounts.login('user@example.test', 'password-for-user')
    _, token, _ = accounts.login('user@example.test', 'new-password-for-user')
    accounts.disable_user('user@example.test')
    with pytest.raises(AppError, match='hết hạn'):
        accounts.session(token)
    with pytest.raises(AppError, match='không đúng'):
        accounts.login('user@example.test', 'new-password-for-user')
    with pytest.raises(ValueError):
        accounts.disable_user('admin@example.test')


def test_public_requests_reject_demo_configuration_and_plain_http(isolated, monkeypatch):
    with TestClient(main.app, base_url='http://lecture.example') as client:
        assert client.get('/api/health').status_code == 503
        assert client.post('/api/auth/login', json={
            'email': 'a@example.test', 'password': 'password-for-user-a'}).status_code == 503
    monkeypatch.setattr(main, 'settings', Settings(
        data_dir=main.DATA, public_access=True, session_cookie_secure=True,
        portal_token='a-secret-generated-for-this-environment-123',
        frontend_origins='https://lecture.example'))
    with TestClient(main.app, base_url='http://lecture.example') as client:
        assert client.get('/api/health').status_code == 403
    with TestClient(main.app, base_url='https://lecture.example') as client:
        assert client.get('/api/health').status_code == 200
        response = client.post('/api/auth/login', json={
            'email': 'a@example.test', 'password': 'password-for-user-a'},
            headers={'Origin': 'https://lecture.example'})
        assert response.status_code == 200
        assert 'secure' in response.headers['set-cookie'].lower()
        assert 'httponly' in response.headers['set-cookie'].lower()
        cookie = client.cookies.get('lectureflow_session')
        assert cookie
        assert client.get('/api/auth/me').status_code == 200


def test_public_guard_uses_actual_server_address_even_with_local_host_header(isolated):
    messages = []

    async def send(message):
        messages.append(message)

    async def receive():
        return {'type': 'http.request', 'body': b'', 'more_body': False}

    scope = {'type': 'http', 'method': 'GET', 'path': '/api/health', 'root_path': '',
             'scheme': 'http', 'query_string': b'', 'http_version': '1.1',
             'headers': [(b'host', b'localhost')], 'server': ('192.0.2.10', 8000),
             'client': ('192.0.2.11', 1234)}
    asyncio.run(main.PublicAccessGuard(main.app)(scope, receive, send))
    assert messages[0]['status'] == 503


def test_authorization_matrix_for_sensitive_endpoints(isolated):
    repo, jobs = isolated
    with (TestClient(main.app) as anonymous, TestClient(main.app) as owner,
          TestClient(main.app) as other, TestClient(main.app) as admin):
        login(owner, 'a@example.test', 'password-for-user-a')
        login(other, 'b@example.test', 'password-for-user-b')
        login(admin, 'admin@example.test', 'password-for-admin')
        lecture = owner.post('/api/lectures/demo', json={'title': 'Owned'}).json()
        lecture_id = lecture['id']
        worker = Worker(repo, main.lectures, main.quizzes, jobs.settings)
        assert worker.run_once()
        quiz = owner.post(f'/api/lectures/{lecture_id}/quiz').json()
        assert worker.run_once()
        quiz_id = quiz['id']
        questions = repo.get('quiz', quiz_id)['questions']
        upload = owner.post('/api/uploads', json={
            'title': 'Audio', 'course': 'Web', 'source': 'upload', 'suffix': '.wav',
            'size': 3, 'hashes': ['ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'],
        }, headers={'Idempotency-Key': 'matrix-upload'}).json()
        upload_id = upload['id']
        # The owner/admin media path must be reachable; authorization precedes playback.
        media_dir = main.DATA / 'media' / lecture_id
        media_dir.mkdir(parents=True)
        (media_dir / 'original.wav').write_bytes(b'audio')
        (media_dir / 'playback.m4a').write_bytes(b'playback')
        lecture['media_name'] = 'original.wav'
        repo.save('lecture', lecture)

        cases = [
            ('GET', f'/api/lectures/{lecture_id}', None),
            ('GET', f'/api/jobs/{lecture["job_id"]}', None),
            ('GET', f'/api/jobs/{quiz["job_id"]}', None),
            ('GET', f'/api/lectures/{lecture_id}/media', None),
            ('POST', f'/api/lectures/{lecture_id}/retry', None),
            ('POST', f'/api/lectures/{lecture_id}/quiz', None),
            ('GET', f'/api/uploads/{upload_id}', None),
            ('PUT', f'/api/uploads/{upload_id}/chunks/0', b'abc'),
            ('POST', f'/api/uploads/{upload_id}/complete', None),
            ('PUT', f'/api/quizzes/{quiz_id}', {'revision': 1, 'questions': questions}),
            *[('POST', f'/api/quizzes/{quiz_id}/{action}', {'revision': 1})
              for action in ('review', 'reject', 'approve', 'publish', 'close')],
        ]
        for method, path, body in cases:
            kwargs = {'json': body} if isinstance(body, dict) else (
                {'content': body} if isinstance(body, bytes) else {})
            assert anonymous.request(method, path, **kwargs).status_code == 401, path
            assert other.request(method, path, **kwargs).status_code == 404, path
            if method != 'GET':
                assert owner.request(method, path, headers={'X-CSRF-Token': ''},
                                     **kwargs).status_code == 403, path
            assert owner.request(method, path, **kwargs).status_code not in (401, 403, 404), path
            assert admin.request(method, path, **kwargs).status_code not in (401, 403, 404), path

        for path in ('/api/lectures', '/api/quizzes', '/api/demo-portal/quizzes'):
            assert anonymous.get(path).status_code == 401
        assert all(item['id'] != lecture_id for item in other.get('/api/lectures').json())
        assert all(item['id'] != quiz_id for item in other.get('/api/quizzes').json())
        completed_lecture = repo.get('upload', upload_id)['lecture_id']
        assert other.get(f'/api/lectures/{completed_lecture}').status_code == 404
        assert owner.get(f'/api/lectures/{completed_lecture}').status_code == 200
        assert admin.get(f'/api/lectures/{completed_lecture}').status_code == 200


def test_anonymous_cannot_create_or_receive_resources(isolated):
    with TestClient(main.app) as client:
        assert client.post('/api/lectures/demo', json={'title': 'Private'}).status_code == 401
        assert client.post('/api/lectures/upload', data={'title': 'Private'},
                           files={'file': ('audio.wav', b'audio', 'audio/wav')}).status_code == 401
        assert client.post('/api/uploads', json={}).status_code == 401
        assert client.post('/api/demo-portal/quizzes', json={},
                           headers={'X-Portal-Token': 'wrong'}).status_code == 403
