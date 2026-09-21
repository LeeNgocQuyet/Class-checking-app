import os
import subprocess
import sys
import time
import wave
from pathlib import Path
from app.repositories import Repository
from app.job_repository import JobRepository


def test_killed_process_recovers_checkpoint_in_fresh_worker(tmp_path):
    for name in ('one.wav', 'two.wav'):
        with wave.open(str(tmp_path/name), 'wb') as audio:
            audio.setnchannels(1)
            audio.setsampwidth(2)
            audio.setframerate(16000)
            audio.writeframes(b'\0\0'*16000)
    repo = Repository(tmp_path/'worker.sqlite')
    jobs = JobRepository(repo)
    with repo.transaction():
        job = jobs.enqueue('transcribe', 'test-recording', 3)
        repo.save('lecture', {'id':'test-recording','status':'QUEUED','demo':False,'job_id':job['id'],
            'title':'Explicit fixture', 'segments':[], 'media_name':'test.wav'})
    script = Path(__file__).with_name('worker_process_fixture.py')
    command = [sys.executable, str(script), str(tmp_path)]
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    process = subprocess.Popen([*command, 'pause'], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, creationflags=flags)
    try:
        deadline = time.monotonic() + 20
        while not (tmp_path/'blocked').exists() and time.monotonic() < deadline:
            assert process.poll() is None, 'Fixture worker exited before checkpoint'
            time.sleep(0.05)
        assert (tmp_path/'blocked').exists()
        assert repo.get('lecture','test-recording')['completed_chunks'] == 1
        old_lease = jobs.get(job['id'])['lease_until']
        # Heartbeat must advance while the provider is blocked (no main-thread activity).
        deadline = time.monotonic() + 5
        while jobs.get(job['id'])['lease_until'] <= old_lease and time.monotonic() < deadline:
            time.sleep(0.05)
        assert jobs.get(job['id'])['lease_until'] > old_lease
        process.kill()
        process.wait(timeout=5)
        # Allow the actual persisted lease to expire; no patched clocks in this test.
        remaining = jobs.get(job['id'])['lease_until'] - time.time()
        if remaining > 0:
            time.sleep(remaining + 0.1)
        result = subprocess.run([*command, 'resume'], capture_output=True, text=True, timeout=20, creationflags=flags)
        assert result.returncode == 0, result.stderr
        assert jobs.get(job['id'])['status'] == 'SUCCEEDED'
        assert jobs.get(job['id'])['attempts'] == 2
        assert repo.get('lecture','test-recording')['status'] == 'READY'
        # First chunk was checkpointed: only the interrupted second chunk is called again.
        assert (tmp_path/'calls.txt').read_text().splitlines() == ['0.0','1.0','1.0']
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
