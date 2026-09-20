import httpx
import pytest
from app.ai_http import AIHttp, check_response
from app.config import Settings
from app.errors import AppError
from app.infrastructure import GroqSpeechToText


class Clock:
    def __init__(self):
        self.now = 0
        self.waits = []

    def time(self):
        return self.now

    def sleep(self, delay):
        self.waits.append(delay)
        self.now += delay


def client(handler, **overrides):
    clock = Clock()
    config = Settings(**overrides)
    http = AIHttp(config, 'Test', 0, transport=httpx.MockTransport(handler),
                  clock=clock.time, sleep=clock.sleep, jitter=lambda: 0)
    return http, clock


def test_transient_failure_retries_with_backoff():
    calls = []
    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            raise httpx.ReadTimeout('test')
        return httpx.Response(503 if len(calls) == 2 else 200)
    http, clock = client(handler)
    assert http.call(lambda c: c.get('https://example.test')).status_code == 200
    assert len(calls) == 3 and clock.waits == [1, 2]


@pytest.mark.parametrize('status,code', [(401, 'AI_AUTH_ERROR'), (403, 'AI_AUTH_ERROR'),
                                        (400, 'AI_REQUEST_REJECTED'), (429, 'AI_RATE_LIMITED')])
def test_permanent_or_unknown_quota_does_not_retry(status, code):
    calls = []
    def handler(request):
        calls.append(1)
        return httpx.Response(status)
    http, clock = client(handler)
    with pytest.raises(AppError) as error:
        http.call(lambda c: c.get('https://example.test'))
    assert error.value.code == code and len(calls) == 1 and not clock.waits


def test_retry_after_and_wait_budget():
    calls = []
    def handler(request):
        calls.append(1)
        return httpx.Response(429, headers={'Retry-After': '60'})
    http, clock = client(handler, ai_max_wait_seconds=5)
    with pytest.raises(AppError) as error:
        http.call(lambda c: c.get('https://example.test'))
    assert error.value.retry_after_seconds == 60 and len(calls) == 1 and not clock.waits
    # The same provider also gates a new operation during cooldown.
    with pytest.raises(AppError):
        http.call(lambda c: c.get('https://example.test'))
    assert len(calls) == 1


def test_known_retry_after_is_honored():
    calls = []
    def handler(request):
        calls.append(1)
        return httpx.Response(429, headers={'Retry-After': '4'}) if len(calls) == 1 else httpx.Response(200)
    http, clock = client(handler)
    http.call(lambda c: c.get('https://example.test'))
    assert clock.waits == [4]


def test_daily_quota_does_not_retry_even_with_retry_info():
    response = httpx.Response(429, json={'error': {'details': [
        {'violations': [{'quotaId': 'GenerateRequestsPerDayPerProject'}]},
        {'@type': 'type.googleapis.com/google.rpc.RetryInfo', 'retryDelay': '3s'}]}})
    with pytest.raises(AppError) as error:
        check_response(response, 'Gemini')
    assert error.value.code == 'AI_QUOTA_EXHAUSTED' and not error.value.retryable


def test_multipart_file_is_reopened_for_retry(tmp_path):
    source = tmp_path / 'audio.wav'
    source.write_bytes(b'test-audio-content')
    bodies = []
    def handler(request):
        bodies.append(request.read())
        return httpx.Response(503) if len(bodies) == 1 else httpx.Response(200, json={'segments': []})
    http, _ = client(handler)
    provider = GroqSpeechToText(Settings(groq_api_key='test'), http)
    assert provider.transcribe(source, 0) == []
    assert len(bodies) == 2 and all(b'test-audio-content' in body for body in bodies)


def test_attempt_limit():
    calls = []
    def handler(request):
        calls.append(1)
        return httpx.Response(503)
    http, _ = client(handler)
    with pytest.raises(AppError):
        http.call(lambda c: c.get('https://example.test'))
    assert len(calls) == 3


def test_pacing_applies_across_operations():
    clock = Clock()
    http = AIHttp(Settings(), 'Test', 6, transport=httpx.MockTransport(lambda r: httpx.Response(200)),
                  clock=clock.time, sleep=clock.sleep)
    for _ in range(3):
        http.call(lambda c: c.get('https://example.test'))
    assert clock.waits == [6, 6]


def test_cumulative_wait_is_bounded():
    http, clock = client(lambda r: httpx.Response(503), ai_max_wait_seconds=2)
    with pytest.raises(AppError):
        http.call(lambda c: c.get('https://example.test'))
    assert sum(clock.waits) <= 2
