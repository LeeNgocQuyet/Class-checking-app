import pytest
from pydantic import ValidationError
from app.config import Settings


def test_env_precedence_and_secret_redaction(tmp_path, monkeypatch):
    env = tmp_path / '.env'
    env.write_text('GEMINI_MODEL=file-model\nGEMINI_API_KEY=private-test-key\n')
    monkeypatch.setenv('GEMINI_MODEL', 'env-model')
    monkeypatch.delenv('GEMINI_API_KEY', raising=False)
    settings = Settings.load(env)
    assert settings.gemini_model == 'env-model'
    assert 'private-test-key' not in repr(settings)


def test_invalid_budgets_fail_early():
    with pytest.raises(ValidationError):
        Settings(quiz_input_tokens=12000, quiz_context_tokens=4096)


@pytest.mark.parametrize('overrides', [
    {'public_access': True},
    {'public_access': True, 'session_cookie_secure': True},
    {'public_access': True, 'session_cookie_secure': True, 'portal_token': 'x' * 32},
    {'frontend_origins': 'https://lecture.example'},
    {'public_access': True, 'session_cookie_secure': True, 'portal_token': 'x' * 32,
     'frontend_origins': 'https://lecture.example,http://localhost:3000'},
])
def test_public_access_rejects_unsafe_configuration(overrides):
    with pytest.raises(ValidationError):
        Settings(**overrides)


def test_public_access_accepts_explicit_secure_configuration():
    settings = Settings(public_access=True, session_cookie_secure=True,
                        portal_token='a-secret-generated-for-this-environment-123',
                        frontend_origins='https://lecture.example')
    settings.require_public_security()
