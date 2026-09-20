from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pytest
from app.config import Settings
from app.errors import AppError
from app.repositories import Repository
from app.services import LectureService, QuizService, DemoPortalService
from app.infrastructure import MediaProcessor, MockSpeechToText, MockQuizGenerator
from app.job_service import JobService
from app.worker import Worker


def system(tmp_path, generator=None, clock=lambda: 1000):
    settings = Settings(data_dir=tmp_path, job_retry_base_seconds=1)
    repo = Repository(tmp_path/'worker.sqlite', clock)
    lectures = LectureService(repo, MediaProcessor(), MockSpeechToText(), settings)
    class Portal:
        def publish(self, quiz):
            return DemoPortalService(repo).receive(quiz)['id']
    quizzes = QuizService(repo, generator or MockQuizGenerator(), Portal())
    jobs = JobService(repo, lectures, quizzes, settings)
    return repo, jobs, Worker(repo, lectures, quizzes, settings)


def real_transcript(repo):
    repo.save('lecture', {'id':'real', 'title':'Real', 'course':'Web', 'status':'READY',
        'demo':False, 'segments':[s.model_dump() for s in MockSpeechToText().transcribe()]})


def test_worker_retries_temporary_failure_after_restart(tmp_path):
    clock = [1000]
    class Transient:
        calls = 0
        def generate(self, segments):
            self.calls += 1
            if self.calls == 1:
                raise AppError('AI_TIMEOUT', 'Transient test failure', retryable=True, retry_after_seconds=30)
            return MockQuizGenerator().generate(segments)
    provider = Transient()
    repo, jobs, worker = system(tmp_path, provider, lambda: clock[0])
    real_transcript(repo)
    quiz = jobs.generate('real', 'initial')
    worker.run_once(heartbeat=False)
    pending = jobs.queue.get(quiz['job_id'])
    assert pending['status'] == 'RETRY_WAIT' and pending['available_at'] == 1030
    assert repo.get('quiz', quiz['id'])['status'] == 'GENERATING'
    # Repeated submissions cannot bypass the scheduled delay.
    assert jobs.generate('real')['job_id'] == quiz['job_id']
    assert jobs.queue.get(quiz['job_id'])['available_at'] == 1030
    repo2, jobs2, restarted = system(tmp_path, provider, lambda: clock[0])
    jobs2.recover_legacy(tmp_path)
    assert not restarted.run_once(heartbeat=False)
    clock[0] += 31
    assert restarted.run_once(heartbeat=False)
    assert repo2.get('quiz', quiz['id'])['status'] == 'DRAFT'
    assert jobs2.queue.get(quiz['job_id'])['status'] == 'SUCCEEDED'


@pytest.mark.parametrize('code', ['AI_AUTH_ERROR','AI_QUOTA_EXHAUSTED','AI_INVALID_RESPONSE'])
def test_non_retryable_failure_stops_and_manual_retry_is_idempotent(tmp_path, code):
    class Broken:
        def generate(self, segments):
            raise AppError(code, 'Permanent test error')
    repo, jobs, worker = system(tmp_path, Broken())
    real_transcript(repo)
    quiz = jobs.generate('real', 'first')
    worker.run_once(heartbeat=False)
    assert jobs.queue.get(quiz['job_id'])['status'] == 'FAILED'
    assert not worker.run_once(heartbeat=False)
    # Replay of original command returns current resource and never restarts failed work.
    jobs.generate('real', 'first')
    assert jobs.queue.get(quiz['job_id'])['status'] == 'FAILED'
    jobs.generate('real', 'manual-retry')
    assert jobs.queue.get(quiz['job_id'])['attempts'] == 0
    worker.run_once(heartbeat=False)
    jobs.generate('real', 'manual-retry')
    assert jobs.queue.get(quiz['job_id'])['status'] == 'FAILED'


def test_retries_exhaust_and_do_not_loop_forever(tmp_path):
    clock = [1000]
    class Broken:
        def generate(self, segments):
            raise AppError('AI_TIMEOUT', 'Timeout', retryable=True)
    repo, jobs, worker = system(tmp_path, Broken(), lambda: clock[0])
    real_transcript(repo)
    quiz = jobs.generate('real')
    for _ in range(3):
        assert worker.run_once(heartbeat=False)
        clock[0] += 1000
    assert not worker.run_once(heartbeat=False)
    assert jobs.queue.get(quiz['job_id'])['status'] == 'FAILED'
    assert repo.get('quiz', quiz['id'])['status'] == 'GENERATION_FAILED'


def test_publish_lost_response_recovers_without_duplicate_portal_record(tmp_path):
    clock = [1000]
    repo, jobs, worker = system(tmp_path, clock=lambda: clock[0])
    lecture = jobs.demo('HTTP', 'Web')
    worker.run_once(heartbeat=False)
    quiz = jobs.generate(lecture['id'])
    worker.run_once(heartbeat=False)
    review = jobs.quizzes.transition(quiz['id'], 'review', 1)
    approved = jobs.quizzes.transition(quiz['id'], 'approve', review['revision'])
    original = worker.quizzes.gateway
    class Lost:
        calls = 0
        def publish(self, quiz):
            result = original.publish(quiz)
            self.calls += 1
            if self.calls == 1:
                raise TimeoutError('Response lost')
            return result
    worker.quizzes.gateway = Lost()
    queued = jobs.publish(quiz['id'], approved['revision'])
    assert jobs.publish(quiz['id'], approved['revision'])['job_id'] == queued['job_id']
    worker.run_once(heartbeat=False)
    assert len(repo.list('portal')) == 1
    assert jobs.queue.get(queued['job_id'])['status'] == 'RETRY_WAIT'
    assert repo.get('quiz', quiz['id'])['sync_status'] == 'SYNCING'
    with pytest.raises(ValueError):
        from app.domain import Question
        jobs.quizzes.edit(quiz['id'], [Question(**q) for q in approved['questions']], approved['revision'])
    clock[0] += 10
    worker.run_once(heartbeat=False)
    assert repo.get('quiz', quiz['id'])['status'] == 'PUBLISHED'
    assert len(repo.list('portal')) == 1


def test_two_api_instances_do_not_create_duplicate_quizzes_and_revision_edits(tmp_path):
    repo, jobs, worker = system(tmp_path)
    lecture = jobs.demo('HTTP', 'Web')
    worker.run_once(heartbeat=False)
    def create(_):
        return system(tmp_path)[1].generate(lecture['id'])['id']
    with ThreadPoolExecutor(4) as pool:
        identifiers = list(pool.map(create, range(8)))
    assert len(set(identifiers)) == 1
    worker.run_once(heartbeat=False)
    def review(_):
        try:
            return system(tmp_path)[1].quizzes.transition(identifiers[0], 'review', 1)
        except ValueError:
            return None
    with ThreadPoolExecutor(2) as pool:
        assert sum(result is not None for result in pool.map(review, range(2))) == 1


def test_api_restart_does_not_reset_running_job_and_adopts_legacy(tmp_path):
    repo, jobs, worker = system(tmp_path)
    lecture = jobs.demo('HTTP', 'Web')
    running = jobs.queue.claim('w', 60)
    jobs.recover_legacy(tmp_path)
    assert jobs.queue.get(running['id'])['token'] == running['token']
    old = jobs.lectures.create('Legacy', 'Web', 'Demo', True)
    old['status'] = 'PROCESSING'
    repo.save('lecture', old)
    jobs.recover_legacy(tmp_path)
    assert repo.get('lecture', old['id'])['job_id']
    jobs.recover_legacy(tmp_path)
    with repo.connect() as db:
        assert db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0] == 2


def test_portal_idempotency_rejects_changed_content(tmp_path):
    repo, jobs, worker = system(tmp_path)
    lecture = jobs.demo('HTTP', 'Web')
    worker.run_once(heartbeat=False)
    quiz = jobs.generate(lecture['id'])
    worker.run_once(heartbeat=False)
    review = jobs.quizzes.transition(quiz['id'], 'review', 1)
    approved = jobs.quizzes.transition(quiz['id'], 'approve', review['revision'])
    portal = DemoPortalService(repo)
    accepted = portal.receive(approved)
    assert portal.receive({**approved, 'job_status':'RETRY_WAIT'}) == accepted
    with pytest.raises(ValueError):
        portal.receive({**approved, 'title':'Changed content on same revision'})
    assert repo.list('portal') == [accepted]


def test_close_immediately_after_publication_does_not_fail_job(tmp_path):
    repo, jobs, worker = system(tmp_path)
    lecture = jobs.demo('HTTP', 'Web')
    worker.run_once(heartbeat=False)
    quiz = jobs.generate(lecture['id'])
    worker.run_once(heartbeat=False)
    reviewed = jobs.quizzes.transition(quiz['id'], 'review', 1)
    approved = jobs.quizzes.transition(quiz['id'], 'approve', reviewed['revision'])
    queued = jobs.publish(quiz['id'], approved['revision'])
    original = worker.quizzes.publish
    def publish_and_close(identifier, revision, managed=False):
        result = original(identifier, revision, managed)
        return jobs.quizzes.transition(identifier, 'close', result['revision'])
    worker.quizzes.publish = publish_and_close
    worker.run_once(heartbeat=False)
    assert repo.get('quiz', quiz['id'])['status'] == 'CLOSED'
    assert jobs.queue.get(queued['job_id'])['status'] == 'SUCCEEDED'
