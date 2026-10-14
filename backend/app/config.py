"""Validated settings. Environment overrides .env; no secrets in repr/logs."""
import os
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit
from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

ROOT = Path(__file__).resolve().parents[1]
DEMO_PORTAL_TOKEN = 'local-demo-token'


def is_local_host(host: str | None) -> bool:
    if not host:
        return False
    if host.lower().rstrip('.') == 'localhost':
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)
    groq_api_key: SecretStr = SecretStr('')
    gemini_api_key: SecretStr = SecretStr('')
    groq_stt_model: str = Field(default='whisper-large-v3', min_length=1, pattern=r'^[\w.-]+$')
    gemini_model: str = Field(default='gemini-2.5-flash', min_length=1, pattern=r'^[\w.-]+$')
    portal_url: str = 'http://127.0.0.1:8000/api/demo-portal/quizzes'
    portal_token: SecretStr = SecretStr(DEMO_PORTAL_TOKEN)
    session_cookie_secure: bool = False
    public_access: bool = False
    frontend_origins: str = 'http://localhost:3000,http://127.0.0.1:3000'
    connect_timeout: float = Field(default=10, gt=0, le=60)
    read_timeout: float = Field(default=180, gt=0, le=600)
    ai_max_attempts: int = Field(default=3, ge=1, le=5)
    ai_max_wait_seconds: float = Field(default=30, ge=0, le=60)
    groq_min_interval: float = Field(default=2, ge=0, le=60)
    gemini_min_interval: float = Field(default=6, ge=0, le=60)
    quiz_input_tokens: int = Field(default=12000, ge=2048, le=100000)
    quiz_output_tokens: int = Field(default=4096, ge=256, le=16384)
    quiz_context_tokens: int = Field(default=32768, ge=4096)
    quiz_question_count: int = Field(default=5, ge=1, le=20)
    quiz_max_groups: int = Field(default=20, ge=1, le=100)
    upload_max_mb: int = Field(default=250, ge=1, le=250)
    data_dir: Path = ROOT / 'data'
    worker_lease_seconds: float = Field(default=60, ge=5, le=600)
    worker_heartbeat_seconds: float = Field(default=10, ge=1, le=120)
    worker_poll_seconds: float = Field(default=1, gt=0, le=30)
    job_max_attempts: int = Field(default=3, ge=1, le=10)
    job_retry_base_seconds: float = Field(default=15, ge=1, le=300)
    job_retry_max_seconds: float = Field(default=300, ge=1, le=3600)

    @model_validator(mode='after')
    def token_budget(self):
        if self.quiz_input_tokens + self.quiz_output_tokens > self.quiz_context_tokens:
            raise ValueError('Input and output budgets exceed QUIZ_CONTEXT_TOKENS')
        if self.worker_heartbeat_seconds * 2 >= self.worker_lease_seconds:
            raise ValueError('WORKER_LEASE_SECONDS must exceed twice WORKER_HEARTBEAT_SECONDS')
        if self.job_retry_base_seconds > self.job_retry_max_seconds:
            raise ValueError('JOB_RETRY_BASE_SECONDS exceeds JOB_RETRY_MAX_SECONDS')
        if self.public_access or any(not is_local_host(urlsplit(origin.strip()).hostname)
                                     for origin in self.frontend_origins.split(',') if origin.strip()):
            self.require_public_security()
        return self

    def require_public_security(self) -> None:
        if not self.public_access:
            raise ValueError('PUBLIC_ACCESS=true is required for non-local access')
        if not self.session_cookie_secure:
            raise ValueError('SESSION_COOKIE_SECURE=true is required for public access')
        token = self.portal_token.get_secret_value()
        if not token or token == DEMO_PORTAL_TOKEN or len(token) < 32:
            raise ValueError('Set a unique PORTAL_TOKEN of at least 32 characters for public access')
        origins = [origin.strip() for origin in self.frontend_origins.split(',') if origin.strip()]
        if not origins:
            raise ValueError('FRONTEND_ORIGINS must include an HTTPS origin for public access')
        for origin in origins:
            parsed = urlsplit(origin)
            if parsed.scheme != 'https' or not parsed.hostname or parsed.path not in ('', '/') or parsed.query or parsed.fragment or parsed.username or parsed.password:
                raise ValueError('FRONTEND_ORIGINS must contain only HTTPS origins for public access')

    @classmethod
    def load(cls, env_file: Path | None = ROOT / '.env'):
        values = dict(dotenv_values(env_file)) if env_file else {}
        values.update(os.environ)
        return cls(**{name: values[name.upper()] for name in cls.model_fields
                      if values.get(name.upper()) is not None})
