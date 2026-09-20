"""Bounded retries and shared in-process pacing; not a durable quota scheduler."""
import math
import random
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from threading import Lock
from collections.abc import Callable
import httpx
from .config import Settings
from .errors import AppError
from .telemetry import event, progress


def retry_delay(response: httpx.Response) -> float | None:
    value = response.headers.get('retry-after')
    try:
        delay = float(value) if value else None
    except ValueError:
        try:
            delay = (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            delay = None
    if delay is None:
        try:
            details = response.json()['error'].get('details', [])
            delay = next(float(d['retryDelay'].removesuffix('s')) for d in details
                         if d.get('@type', '').endswith('RetryInfo'))
        except (ValueError, TypeError, KeyError, StopIteration, AttributeError):
            pass
    return max(0, delay) if delay is not None and math.isfinite(delay) else None


def check_response(response: httpx.Response, provider: str):
    if not response.is_error:
        return
    status = response.status_code
    if status == 429:
        # Only classify daily exhaustion from explicit quota metadata.
        try:
            details = response.json()['error'].get('details', [])
            daily = any('perday' in str(v.get('quotaId', '')).lower() or
                        'per_day' in str(v.get('quotaMetric', '')).lower()
                        for d in details if isinstance(d, dict) for v in d.get('violations', [])
                        if isinstance(v, dict))
        except (ValueError, TypeError, KeyError, AttributeError):
            daily = False
        delay = retry_delay(response)
        if daily:
            raise AppError('AI_QUOTA_EXHAUSTED', f'{provider}: hết hạn mức ngày. Kết quả đã có được giữ lại; thử lại sau khi quota phục hồi.', status=429)
        raise AppError('AI_RATE_LIMITED', f'{provider}: đang giới hạn yêu cầu hoặc quota. Thử lại sau.',
                       retryable=delay is not None, retry_after_seconds=delay, status=429)
    if status in (401, 403):
        raise AppError('AI_AUTH_ERROR', f'{provider}: API key không hợp lệ hoặc không có quyền dùng model.', status=503)
    if status in (408, 500, 502, 503, 504):
        raise AppError('AI_UNAVAILABLE', f'{provider}: tạm thời không phản hồi. Có thể thử lại.',
                       retryable=True, retry_after_seconds=retry_delay(response))
    raise AppError('AI_REQUEST_REJECTED', f'{provider}: yêu cầu bị từ chối (HTTP {status}). Kiểm tra model/cấu hình.')


class Pacer:
    def __init__(self, interval: float, clock=time.monotonic, sleep=time.sleep):
        self.interval, self.clock, self.sleep = interval, clock, sleep
        self.next_call = 0.0
        self.lock = Lock()

    def wait(self, budget: float) -> float:
        waited = 0.0
        while True:
            with self.lock:
                delay = max(0, self.next_call - self.clock())
                if delay > budget - waited:
                    raise AppError('AI_RATE_LIMITED', 'Đang chờ lượt gọi AI. Hãy thử lại sau.',
                                   retryable=True, retry_after_seconds=math.ceil(delay), status=429)
                if not delay:
                    self.next_call = self.clock() + self.interval
                    return waited
            # Never hold the shared lock while waiting or writing progress.
            # Recheck after sleep in case another call extended provider cooldown.
            progress(f'Đang chờ lượt gọi AI ({math.ceil(delay)} giây)…')
            self.sleep(delay)
            waited += delay

    def defer(self, delay: float):
        with self.lock:
            self.next_call = max(self.next_call, self.clock() + delay)


class AIHttp:
    def __init__(self, settings: Settings, provider: str, interval: float, *,
                 transport=None, clock=time.monotonic, sleep=time.sleep, jitter=random.random):
        self.settings, self.provider, self.transport = settings, provider, transport
        self.clock, self.jitter = clock, jitter
        self.pacer = Pacer(interval, clock, sleep)

    def call(self, send: Callable[[httpx.Client], httpx.Response]) -> httpx.Response:
        waited = 0.0
        started = self.clock()
        with httpx.Client(timeout=httpx.Timeout(self.settings.read_timeout,
                         connect=self.settings.connect_timeout), transport=self.transport) as client:
            for attempt in range(1, self.settings.ai_max_attempts + 1):
                waited += self.pacer.wait(max(0, self.settings.ai_max_wait_seconds - waited))
                try:
                    response = send(client)
                    check_response(response, self.provider)
                    event('ai_request', provider=self.provider, attempt=attempt,
                          elapsed_seconds=round(self.clock() - started, 3), status=response.status_code)
                    return response
                except httpx.TimeoutException:
                    error = AppError('AI_TIMEOUT', f'{self.provider}: quá thời gian kết nối. Có thể thử lại.', retryable=True)
                except httpx.TransportError:
                    error = AppError('AI_CONNECTION_ERROR', f'{self.provider}: không kết nối được. Có thể thử lại.', retryable=True)
                except AppError as exc:
                    error = exc
                event('ai_request_failed', provider=self.provider, attempt=attempt, code=error.code)
                progress(f'{self.provider}: lần gọi {attempt} chưa thành công; đang kiểm tra khả năng thử lại.')
                delay = error.retry_after_seconds
                if delay is not None:
                    self.pacer.defer(delay)
                if not error.retryable or attempt == self.settings.ai_max_attempts:
                    raise error
                delay = delay if delay is not None else min(2 ** (attempt - 1) + self.jitter(), 10)
                self.pacer.defer(delay)
                if delay > self.settings.ai_max_wait_seconds - waited:
                    error.retry_after_seconds = delay
                    raise error
        raise RuntimeError('Unreachable')
