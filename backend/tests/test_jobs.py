from concurrent.futures import ThreadPoolExecutor
import pytest
from app.repositories import Repository, LeaseLost
from app.job_repository import JobRepository


def setup(tmp_path, clock=lambda: 1000):
    repo = Repository(tmp_path/'jobs.sqlite', clock=clock)
    queue = JobRepository(repo)
    with repo.transaction():
        repo.save('lecture', {'id':'l1', 'status':'QUEUED'})
        job = queue.enqueue('transcribe', 'l1', 3)
        repo.save('lecture', {'id':'l1', 'status':'QUEUED', 'job_id':job['id']})
    return repo, queue, job


def test_entity_and_job_roll_back_together(tmp_path):
    repo = Repository(tmp_path/'jobs.sqlite')
    queue = JobRepository(repo)
    with pytest.raises(RuntimeError), repo.transaction():
        repo.save('lecture', {'id':'rollback', 'status':'QUEUED'})
        queue.enqueue('transcribe', 'rollback', 3)
        raise RuntimeError('Simulated crash before commit')
    assert repo.list('lecture') == []
    with repo.connect() as db:
        assert db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0] == 0


def test_concurrent_enqueue_and_claim_are_atomic(tmp_path):
    repo, queue, original = setup(tmp_path)
    def enqueue(_):
        return JobRepository(Repository(repo.path, repo.clock)).enqueue('transcribe', 'l1', 3)['id']
    with ThreadPoolExecutor(4) as pool:
        assert set(pool.map(enqueue, range(8))) == {original['id']}
        claimed = list(pool.map(lambda i: JobRepository(Repository(repo.path, repo.clock)).claim(str(i), 60), range(4)))
    assert sum(job is not None for job in claimed) == 1


def test_expired_lease_is_fenced_including_cache(tmp_path):
    clock = [1000]
    repo, queue, _ = setup(tmp_path, lambda: clock[0])
    old = queue.claim('old', 10)
    clock[0] += 11
    fresh = JobRepository(Repository(repo.path, repo.clock)).claim('new', 10)
    assert fresh['id'] == old['id'] and fresh['token'] != old['token'] and fresh['attempts'] == 2
    with pytest.raises(LeaseLost), repo.owned_job(old):
        repo.save('lecture', {'id':'l1', 'status':'READY'})
    with pytest.raises(LeaseLost), repo.owned_job(old):
        repo.cache('stt', 'stale', [])
    with pytest.raises(LeaseLost):
        queue.finish(old, 'SUCCEEDED')
    with pytest.raises(LeaseLost):
        queue.heartbeat(old, 10)
    assert queue.get(fresh['id'])['token'] == fresh['token']


def test_heartbeat_extends_lease_and_crash_attempts_are_bounded(tmp_path):
    clock = [1000]
    repo, queue, job = setup(tmp_path, lambda: clock[0])
    first = queue.claim('w', 10)
    clock[0] += 9
    queue.heartbeat(first, 10)
    clock[0] += 2
    assert queue.claim('other', 10) is None
    for _ in range(3):
        clock[0] += 20
        queue.claim('restart', 10)
    assert queue.get(job['id'])['status'] == 'FAILED'
    assert repo.get('lecture', 'l1')['status'] == 'FAILED'


def test_completion_and_retry_schedule_are_persistent(tmp_path):
    clock = [1000]
    repo, queue, job = setup(tmp_path, lambda: clock[0])
    running = queue.claim('w', 60)
    queue.finish(running, 'RETRY_WAIT', {'code':'AI_TIMEOUT','message':'Retry', 'retryable':True}, 20)
    restarted = JobRepository(Repository(repo.path, repo.clock))
    assert restarted.claim('restart', 60) is None
    clock[0] += 21
    new = restarted.claim('restart', 60)
    assert new['attempts'] == 2
    with repo.owned_job(new):
        record = repo.get('lecture','l1')
        repo.save('lecture', {**record, 'status':'READY'})
    restarted.finish(new, 'SUCCEEDED')
    assert restarted.get(job['id'])['status'] == 'SUCCEEDED'
    assert repo.get('lecture','l1')['job_status'] == 'SUCCEEDED'


def test_result_committed_before_crash_is_not_reprocessed(tmp_path):
    clock = [1000]
    repo, queue, job = setup(tmp_path, lambda: clock[0])
    running = queue.claim('w', 10)
    with repo.owned_job(running):
        repo.save('lecture', {**repo.get('lecture','l1'), 'status':'READY'})
    clock[0] += 11
    assert queue.claim('restart', 10) is None
    assert queue.get(job['id'])['status'] == 'SUCCEEDED'
