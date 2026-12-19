"""API transport, authentication, and service workflow tests for /api/meeting-audio/* endpoints."""
import base64
import io

from fastapi.testclient import TestClient
import numpy as np
import soundfile as sf

from app import main as app_main
from app.auth import AuthService
from app.meeting_audio import SAMPLE_RATE
from app.repositories import Repository


def _login_headers(client: TestClient, tmp_path, monkeypatch) -> dict[str, str]:
    repo = Repository(tmp_path / 'meeting_audio_api.db')
    monkeypatch.setattr(app_main, 'repo', repo)
    email = 'meeting-audio-tester@example.com'
    password = 'MeetingAudioTestPassword!123'
    AuthService(repo).create_user(email, password, role='user')
    res = client.post('/api/auth/login', json={'email': email, 'password': password})
    assert res.status_code == 200
    return {'X-CSRF-Token': res.json()['csrf_token']}


def _make_wav_bytes(duration_s: float = 1.2, amp: float = 0.15) -> bytes:
    t = np.arange(int(SAMPLE_RATE * duration_s), dtype=np.float32) / SAMPLE_RATE
    pcm = (amp * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32)
    buf = io.BytesIO()
    sf.write(buf, pcm, SAMPLE_RATE, format='WAV', subtype='PCM_16')
    return buf.getvalue()


def test_meeting_audio_requires_authentication(tmp_path, monkeypatch):
    monkeypatch.setattr(app_main, 'repo', Repository(tmp_path / 'auth_check.db'))
    client = TestClient(app_main.app)
    assert client.get('/api/meeting-audio/status').status_code == 401
    assert client.post('/api/meeting-audio/monitor', json={'session_id': 's1', 'pcm16k_b64': 'AAAA'}).status_code == 401


def test_meeting_audio_status_monitor_and_agc_process(tmp_path, monkeypatch):
    client = TestClient(app_main.app)
    headers = _login_headers(client, tmp_path, monkeypatch)

    st = client.get('/api/meeting-audio/status')
    assert st.status_code == 200
    body = st.json()
    assert body['ok'] is True
    assert len(body['modes']) == 4

    # Push a 250ms quiet chunk into real-time volume monitor
    chunk = np.zeros(int(SAMPLE_RATE * 0.25), dtype=np.float32)
    b64 = base64.b64encode(chunk.tobytes()).decode('ascii')
    mon = client.post(
        '/api/meeting-audio/monitor',
        json={'session_id': 'pytest-session', 'pcm16k_b64': b64},
        headers=headers,
    )
    assert mon.status_code == 200
    assert mon.json()['severity'] == 'ok'
    assert mon.json()['is_speech'] is False

    # Reset monitor
    rst = client.post('/api/meeting-audio/monitor/pytest-session/reset', headers=headers)
    assert rst.status_code == 200

    # Process a valid WAV using agc_only with run_asr=False (fast, deterministic)
    wav_bytes = _make_wav_bytes(duration_s=1.2, amp=0.05)
    proc = client.post(
        '/api/meeting-audio/process',
        files={'file': ('sample.wav', wav_bytes, 'audio/wav')},
        data={'mode': 'agc_only', 'run_asr': 'false', 'save_recording': 'false'},
        headers=headers,
    )
    assert proc.status_code == 200
    pdata = proc.json()
    assert pdata['mode'] == 'agc_only'
    assert pdata['duration_s'] >= 1.1
    assert 'raw_metrics' in pdata and 'enhanced_metrics' in pdata
    assert len(pdata['raw_wav_b64']) > 100
    assert len(pdata['enhanced_wav_b64']) > 100


def test_meeting_audio_rejects_corrupt_wav(tmp_path, monkeypatch):
    client = TestClient(app_main.app)
    headers = _login_headers(client, tmp_path, monkeypatch)
    proc = client.post(
        '/api/meeting-audio/process',
        files={'file': ('bad.wav', b'not-a-valid-wav-file', 'audio/wav')},
        data={'mode': 'agc_only', 'run_asr': 'false'},
        headers=headers,
    )
    assert proc.status_code == 400
    assert proc.json()['error']['code'] == 'UNSUPPORTED_AUDIO'
