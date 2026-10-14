"""End-to-end local processes, explicit demo data, no external AI calls."""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
import httpx
from app.auth import AuthService
from app.repositories import Repository


def test_api_can_stop_while_cli_worker_completes_jobs(tmp_path):
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
    root = Path(__file__).resolve().parents[1]
    base = f'http://127.0.0.1:{port}'
    env = {**os.environ, 'DATA_DIR':str(tmp_path), 'GROQ_API_KEY':'', 'GEMINI_API_KEY':'',
           'PORTAL_URL':base+'/api/demo-portal/quizzes', 'PORTAL_TOKEN':'isolated-test-only'}
    AuthService(Repository(tmp_path / 'lectureflow.sqlite')).create_user(
        'admin@example.test', 'long-demo-password', 'admin')
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    processes = []
    def api():
        process = subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(port)],
            cwd=root, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
        processes.append(process)
        deadline = time.monotonic()+20
        while time.monotonic() < deadline:
            assert process.poll() is None, 'API exited during startup'
            try:
                if httpx.get(base+'/api/health', timeout=0.5).status_code == 200:
                    return process
            except httpx.TransportError:
                pass
            time.sleep(0.1)
        raise AssertionError('API did not become ready')
    def stop(process):
        process.kill()
        process.wait(timeout=5)
    def worker():
        result = subprocess.run([sys.executable,'-m','app.worker','--once'], cwd=root, env=env,
            capture_output=True, text=True, timeout=20, creationflags=flags)
        assert result.returncode == 0, result.stderr
    try:
        server = api()
        with httpx.Client(base_url=base, timeout=5) as client:
            session = client.post('/api/auth/login', json={
                'email': 'admin@example.test', 'password': 'long-demo-password'}).json()
            client.headers.update({'X-CSRF-Token': session['csrf_token']})
            accepted = client.post('/api/lectures/demo', json={'title':'Explicit CLI demo'},
                                   headers={'Idempotency-Key':'cli-demo'})
            assert accepted.status_code == 202
            lecture = accepted.json()
            assert client.get('/api/jobs/'+lecture['job_id']).json()['status'] == 'QUEUED'
            stop(server)
            worker()  # Actual API process is gone; the worker must still finish.
            server = api()
            assert client.get('/api/lectures/'+lecture['id']).json()['status'] == 'READY'
            quiz = client.post('/api/lectures/'+lecture['id']+'/quiz').json()
            stop(server)
            worker()
            server = api()
            result = client.get('/api/quizzes').json()[0]
            assert result['status'] == 'DRAFT'
            reviewed = client.post('/api/quizzes/'+quiz['id']+'/review', json={'revision':result['revision']}).json()
            approved = client.post('/api/quizzes/'+quiz['id']+'/approve', json={'revision':reviewed['revision']}).json()
            published = client.post('/api/quizzes/'+quiz['id']+'/publish', json={'revision':approved['revision']})
            assert published.status_code == 202 and published.json()['sync_status'] == 'SYNCING'
            worker()  # Uses real HTTP to the isolated local demo portal.
            assert client.get('/api/quizzes').json()[0]['status'] == 'PUBLISHED'
            assert len(client.get('/api/demo-portal/quizzes').json()) == 1
    finally:
        for process in processes:
            if process.poll() is None:
                stop(process)
