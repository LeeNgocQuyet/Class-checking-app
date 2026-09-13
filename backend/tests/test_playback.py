import hashlib
import subprocess
import imageio_ffmpeg
from app.infrastructure import MediaProcessor

def test_durationless_webm_is_finalized_and_original_preserved(tmp_path):
    original = tmp_path / 'original.webm'
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-nostdin', '-y', '-f', 'lavfi',
        '-i', 'sine=frequency=440:duration=4', '-c:a', 'libopus', '-f', 'webm', '-live', '1', str(original)],
        capture_output=True, check=True)
    def probe(path):
        return subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-hide_banner', '-i', str(path)],
                              capture_output=True, text=True).stderr
    assert 'Duration: N/A' in probe(original)
    digest = hashlib.sha256(original.read_bytes()).hexdigest()
    processor = MediaProcessor()
    playback = processor.prepare_playback(original)
    report = probe(playback)
    assert 'Duration: 00:00:04.' in report and 'Duration: N/A' not in report
    assert hashlib.sha256(original.read_bytes()).hexdigest() == digest
    modified = playback.stat().st_mtime_ns
    assert processor.prepare_playback(original) == playback
    assert playback.stat().st_mtime_ns == modified

def test_failed_conversion_does_not_leave_cache(tmp_path):
    import pytest
    original = tmp_path / 'original.webm'
    original.write_bytes(b'not media')
    with pytest.raises(ValueError):
        MediaProcessor().prepare_playback(original)
    assert original.read_bytes() == b'not media'
    assert not (tmp_path / 'playback.m4a').exists()
    assert not (tmp_path / 'playback.pending.m4a').exists()
