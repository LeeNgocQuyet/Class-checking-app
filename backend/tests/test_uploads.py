import hashlib
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.bootstrap import build
from app.config import Settings
from app.errors import AppError
from app.uploads import CHUNK_SIZE, SESSION_SECONDS, UploadManifest, UploadService


def service(tmp_path):
    return UploadService(build(Settings(data_dir=tmp_path))[4])


def manifest(parts, **changes):
    return UploadManifest(**{
        'title': 'Real audio', 'course': 'Web', 'source': 'upload', 'suffix': '.webm',
        'size': sum(map(len, parts)), 'hashes': [hashlib.sha256(p).hexdigest() for p in parts],
        **changes,
    })


def test_resume_after_restart_and_lost_responses(tmp_path):
    first = service(tmp_path)
    parts = [b'a' * CHUNK_SIZE, b'last bytes']
    payload = manifest(parts)
    session = first.create(payload, 'request-1')
    first.put(session['id'], 0, parts[0])  # Client lost the response.
    resumed = service(tmp_path)
    replay = resumed.create(payload, 'request-1')
    assert replay['id'] == session['id'] and replay['received'] == [0]
    resumed.put(session['id'], 0, parts[0])
    assert resumed.repo.list('lecture') == []
    with pytest.raises(AppError, match='Chưa nhận đủ'):
        resumed.complete(session['id'])
    resumed.put(session['id'], 1, parts[1])
    result = resumed.complete(session['id'])  # Lost completion response.
    replay = service(tmp_path).complete(session['id'])
    assert replay['id'] == result['id'] and replay['job_id'] == result['job_id']
    assert len(resumed.repo.list('lecture')) == 1
    assert not result['demo'] and result['status'] == 'QUEUED'
    assert (tmp_path / 'media' / result['id'] / 'original.webm').read_bytes() == b''.join(parts)


def test_rejects_wrong_bytes_index_manifest_and_key_reuse(tmp_path):
    uploads = service(tmp_path)
    payload = manifest([b'abc'])
    identifier = uploads.create(payload, 'same-key')['id']
    for index, data in [(0, b'ab'), (0, b'bad'), (-1, b'abc'), (1, b'abc')]:
        with pytest.raises(AppError):
            uploads.put(identifier, index, data)
    assert uploads.status(identifier)['received'] == []
    with pytest.raises(AppError) as error:
        uploads.create(manifest([b'xyz']), 'same-key')
    assert error.value.code == 'IDEMPOTENCY_CONFLICT'
    with pytest.raises(AppError):
        uploads.create(manifest([b'abc'], size=CHUNK_SIZE + 1), 'other')
    with pytest.raises(ValidationError):
        manifest([b'abc'], suffix='../bad')


def test_concurrent_parts_and_completion_create_one_job(tmp_path):
    uploads = service(tmp_path)
    identifier = uploads.create(manifest([b'abc']), 'key')['id']
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda _: service(tmp_path).put(identifier, 0, b'abc'), range(3)))
        results = list(pool.map(lambda _: service(tmp_path).complete(identifier), range(3)))
    assert len({item['id'] for item in results}) == 1
    with uploads.repo.connect() as db:
        assert db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0] == 1


def test_duplicate_part_does_not_replace_file_held_by_a_reader(tmp_path):
    uploads = service(tmp_path)
    identifier = uploads.create(manifest([b'abc']), 'key')['id']
    uploads.put(identifier, 0, b'abc')
    path = tmp_path / 'uploads' / identifier / '0'
    before = path.stat().st_ino
    with path.open('rb') as reader:
        assert uploads.put(identifier, 0, b'abc')['received'] == [0]
        assert reader.read() == b'abc'
    assert path.stat().st_ino == before


def test_commit_failure_after_rename_recovers_without_orphan_job(tmp_path, monkeypatch):
    uploads = service(tmp_path)
    identifier = uploads.create(manifest([b'abc']), 'key')['id']
    uploads.put(identifier, 0, b'abc')
    original = uploads.repo.save
    def fail(kind, record):
        if kind == 'upload' and record['status'] == 'COMPLETED':
            raise RuntimeError('crash before commit')
        return original(kind, record)
    monkeypatch.setattr(uploads.repo, 'save', fail)
    with pytest.raises(RuntimeError):
        uploads.complete(identifier)
    assert uploads.repo.list('lecture') == []
    with uploads.repo.connect() as db:
        assert db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0] == 0
    result = service(tmp_path).complete(identifier)
    assert result['status'] == 'QUEUED'


def test_expired_session_and_completed_receipt(tmp_path):
    uploads = service(tmp_path)
    clock = [1000]
    uploads.repo.clock = lambda: clock[0]
    pending = uploads.create(manifest([b'abc']), 'pending')['id']
    completed = uploads.create(manifest([b'abc']), 'complete')['id']
    uploads.put(completed, 0, b'abc')
    result = uploads.complete(completed)
    clock[0] += SESSION_SECONDS + 1
    for action in [lambda: uploads.status(pending), lambda: uploads.put(pending, 0, b'abc'),
                   lambda: uploads.complete(pending), lambda: uploads.create(manifest([b'abc']), 'pending')]:
        with pytest.raises(AppError) as error:
            action()
        assert error.value.status == 410
    assert uploads.complete(completed)['id'] == result['id']


def test_corrupted_part_never_enqueues(tmp_path):
    uploads = service(tmp_path)
    identifier = uploads.create(manifest([b'abc']), 'key')['id']
    uploads.put(identifier, 0, b'abc')
    (tmp_path / 'uploads' / identifier / '0').write_bytes(b'bad')
    assert uploads.status(identifier)['received'] == []
    with pytest.raises(AppError) as error:
        uploads.complete(identifier)
    assert error.value.code == 'CHUNK_MISMATCH'
    assert uploads.repo.list('lecture') == []
    uploads.put(identifier, 0, b'abc')
    assert uploads.complete(identifier)['status'] == 'QUEUED'


def test_http_validation_limits_and_actual_bytes(tmp_path, monkeypatch):
    import app.main as main
    from app.auth import AuthService
    uploads = service(tmp_path)
    monkeypatch.setattr(main, 'uploads', uploads)
    monkeypatch.setattr(main, 'jobs', uploads.jobs)
    monkeypatch.setattr(main, 'repo', uploads.repo)
    monkeypatch.setattr(main, 'DATA', tmp_path)
    AuthService(uploads.repo).create_user('admin@example.test', 'long-demo-password', 'admin')
    with TestClient(main.app) as client:
        session = client.post('/api/auth/login', json={
            'email': 'admin@example.test', 'password': 'long-demo-password'}).json()
        client.headers.update({'X-CSRF-Token': session['csrf_token']})
        payload = manifest([b'abc']).model_dump()
        assert client.post('/api/uploads', json=payload).status_code == 422
        headers = {'Idempotency-Key': 'key'}
        response = client.post('/api/uploads', json=payload, headers=headers)
        assert response.status_code == 201
        path = '/api/uploads/' + response.json()['id']
        assert client.get('/api/uploads/unknown').status_code == 404
        assert client.put(path + '/chunks/0', content=b'a' * (CHUNK_SIZE + 1)).status_code == 413
        assert client.put(path + '/chunks/0', content=b'bad').status_code == 409
        assert client.get(path).json()['received'] == []
        assert client.post(path + '/complete').status_code == 409
        assert client.put(path + '/chunks/0', content=b'abc').status_code == 200
        response = client.post(path + '/complete')
        assert response.status_code == 202 and response.json()['job_id']
        assert client.post(path + '/complete').json()['id'] == response.json()['id']


def test_configured_total_size_limit(tmp_path):
    uploads = UploadService(build(Settings(data_dir=tmp_path, upload_max_mb=1))[4])
    with pytest.raises(AppError) as error:
        uploads.create(manifest([b'a' * CHUNK_SIZE, b'b']), 'key')
    assert error.value.status == 413


def test_offline_cleanup_preserves_active_parts_original_and_receipt(tmp_path):
    from app.upload_cleanup import cleanup
    uploads = service(tmp_path)
    completed = uploads.create(manifest([b'abc']), 'complete')['id']
    active = uploads.create(manifest([b'abc']), 'active')['id']
    uploads.put(completed, 0, b'abc')
    uploads.put(active, 0, b'abc')
    lecture = uploads.complete(completed)
    assert cleanup(uploads.repo, tmp_path) == [tmp_path / 'uploads' / completed]
    assert (tmp_path / 'uploads' / completed).exists()
    cleanup(uploads.repo, tmp_path, apply=True)
    assert not (tmp_path / 'uploads' / completed).exists()
    assert uploads.status(active)['received'] == [0]
    assert uploads.complete(completed)['id'] == lecture['id']
    assert (tmp_path / 'media' / lecture['id'] / 'original.webm').read_bytes() == b'abc'


def test_new_process_recovers_saved_parts(tmp_path):
    import subprocess
    import sys
    from pathlib import Path
    uploads = service(tmp_path)
    identifier = uploads.create(manifest([b'abc']), 'process')['id']
    code = '''
import sys
from pathlib import Path
from app.bootstrap import build
from app.config import Settings
from app.uploads import UploadService
uploads = UploadService(build(Settings(data_dir=Path(sys.argv[1])))[4])
uploads.put(sys.argv[2], 0, b'abc')
'''
    subprocess.run([sys.executable, '-c', code, str(tmp_path), identifier],
                   cwd=Path(__file__).resolve().parents[1], check=True, timeout=30, capture_output=True)
    resumed = service(tmp_path)
    assert resumed.status(identifier)['received'] == [0]
    assert resumed.complete(identifier)['status'] == 'QUEUED'
