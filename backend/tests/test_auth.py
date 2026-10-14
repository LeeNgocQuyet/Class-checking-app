"""Authorization must hold for lists, guessed IDs, jobs, media and upload parts."""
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
