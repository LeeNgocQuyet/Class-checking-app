import time


class AppError(ValueError):
    def __init__(self, code: str, message: str, *, retryable: bool = False,
                 retry_after_seconds: float | None = None, status: int = 502):
        super().__init__(message)
        self.code, self.retryable = code, retryable
        self.retry_after_seconds, self.status = retry_after_seconds, status

    def as_dict(self):
        return {'code': self.code, 'message': str(self), 'retryable': self.retryable,
                'retry_after_seconds': self.retry_after_seconds,
                'retry_at': time.time() + self.retry_after_seconds if self.retry_after_seconds else None}


def failure(exc: Exception, fallback: str) -> dict:
    error = exc if isinstance(exc, AppError) else AppError(
        'PROCESSING_FAILED', str(exc) if isinstance(exc, ValueError) else fallback)
    return {'error': str(error), 'error_info': error.as_dict()}
