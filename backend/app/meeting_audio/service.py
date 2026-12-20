"""
Application service for Near/Far-Field Meeting Audio Enhancement, Real-Time Low-Volume
Monitoring, and Offline Zipformer Vietnamese ASR.
Routes call this service after transport validation; all model loading, audio decoding,
validation, and workflow logic live here.
"""
from __future__ import annotations

import base64
import gc
import io
import json
from math import gcd
import os
from pathlib import Path
import threading
import time
from typing import Literal

import numpy as np
from scipy import signal
import soundfile as sf

from ..errors import AppError
from .detector import StreamingVolumeMonitor, analyze_meeting_levels
from .simulator import SAMPLE_RATE
from .enhancement import (
    EnhancementMode,
    MeetingAudioEnhancerPipeline,
    ZipEnhancerOnnxEnhancer,
)
from .zipformer_asr import SherpaZipformerOfflineAsr

VALID_MODES: tuple[EnhancementMode, ...] = (
    'raw',
    'agc_only',
    'zipenhancer_only',
    'zipenhancer_plus_agc',
)
MAX_AUDIO_BYTES = 50 * 1024 * 1024  # 50 MB WAV cap for interactive processing
MAX_DURATION_SECONDS = 300.0  # 5 minutes per interactive studio request
MAX_MONITOR_SESSIONS = 64
MONITOR_TTL_SECONDS = 1800.0


def _resample_to_16k(pcm: np.ndarray, sr: int) -> np.ndarray:
    if pcm.ndim > 1:
        pcm = np.mean(pcm, axis=1)
    pcm = np.asarray(pcm, dtype=np.float32)
    if sr == SAMPLE_RATE:
        return pcm
    g = gcd(sr, SAMPLE_RATE)
    return signal.resample_poly(pcm, SAMPLE_RATE // g, sr // g).astype(np.float32)


def _encode_wav_b64(pcm: np.ndarray, sr: int = SAMPLE_RATE) -> str:
    buf = io.BytesIO()
    sf.write(buf, np.clip(pcm, -0.99, 0.99).astype(np.float32), sr, format='WAV', subtype='PCM_16')
    return base64.b64encode(buf.getvalue()).decode('ascii')


class MeetingAudioService:
    """Thread-safe lazy-loading service for meeting audio diagnostics, enhancement, and offline ASR."""

    def __init__(self, project_root: Path | None = None, num_threads: int | None = None):
        self.root = project_root or Path(__file__).resolve().parents[3]
        self.models_dir = self.root / 'artifacts' / 'models'
        self.benchmark_dir = self.root / 'artifacts' / 'meeting-audio-benchmark'
        self.real_rec_dir = self.benchmark_dir / 'real-recordings'
        self.num_threads = num_threads or min(4, max(1, os.cpu_count() or 2))

        self._model_lock = threading.Lock()
        self._monitor_lock = threading.Lock()
        self._pipeline: MeetingAudioEnhancerPipeline | None = None
        self._offline_asr: SherpaZipformerOfflineAsr | None = None
        self._monitors: dict[str, tuple[StreamingVolumeMonitor, float]] = {}

    @property
    def zipenhancer_dir(self) -> Path:
        return self.models_dir / 'zipenhancer-onnx'

    @property
    def zipformer_dir(self) -> Path:
        return self.models_dir / 'zipformer-vi-30m-int8'

    def _has_zipenhancer(self) -> bool:
        return (self.zipenhancer_dir / 'zipenhancer.onnx').exists() and (
            self.zipenhancer_dir / 'checkpoint-manifest.json'
        ).exists()

    def _has_zipformer(self) -> bool:
        return (self.zipformer_dir / 'checkpoint-manifest.json').exists() and (
            self.zipformer_dir / 'tokens.txt'
        ).exists()

    def _get_pipeline(self, mode: EnhancementMode) -> MeetingAudioEnhancerPipeline:
        needs_neural = mode in ('zipenhancer_only', 'zipenhancer_plus_agc')
        with self._model_lock:
            if self._pipeline is None:
                enhancer = None
                if self._has_zipenhancer():
                    enhancer = ZipEnhancerOnnxEnhancer(self.zipenhancer_dir, num_threads=self.num_threads)
                self._pipeline = MeetingAudioEnhancerPipeline(zipenhancer=enhancer, target_dbfs=-18.5)
            if needs_neural and self._pipeline.zipenhancer is None:
                raise AppError(
                    'MODEL_NOT_READY',
                    'Chưa tìm thấy checkpoint ZipEnhancer ONNX. Hãy chạy scripts/download_meeting_models.py trước.',
                    status=503,
                )
            return self._pipeline

    def _get_asr(self) -> SherpaZipformerOfflineAsr:
        with self._model_lock:
            if self._offline_asr is None:
                if not self._has_zipformer():
                    raise AppError(
                        'MODEL_NOT_READY',
                        'Chưa tìm thấy checkpoint Zipformer-VI-30M ONNX. Hãy chạy scripts/download_meeting_models.py trước.',
                        status=503,
                    )
                self._offline_asr = SherpaZipformerOfflineAsr(self.zipformer_dir, num_threads=self.num_threads)
            return self._offline_asr

    def _demo_sample_catalog(self) -> list[dict]:
        audio_dir = self.benchmark_dir / 'audio'
        candidates = [
            (
                'meeting_multiturn_raw',
                'Phiên họp đa người nói (0.5m xen 4.0m)',
                'Cuộc họp 4 lượt nói gần–xa micro liên tiếp để thử cảnh báo nói bé và cân bằng âm lượng.',
                audio_dir / 'meeting_multiturn_raw.wav',
            ),
            (
                'fleurs_far_4m',
                'Mẫu xa micro 4.0m (FLEURS-vi)',
                'Giọng nói ở xa micro 4.0m (-39 dBFS, dội âm + nhiễu phòng họp).',
                audio_dir / 'fleurs-vi-01_far_4.0m_raw.wav',
            ),
            (
                'fleurs_mid_2m',
                'Mẫu giữa bàn họp 2.0m (FLEURS-vi)',
                'Giọng nói ở giữa bàn họp 2.0m (-30 dBFS).',
                audio_dir / 'fleurs-vi-01_mid_2.0m_raw.wav',
            ),
            (
                'fleurs_near_05m',
                'Mẫu gần micro 0.5m (FLEURS-vi)',
                'Giọng nói gần micro 0.5m (-18.5 dBFS, rõ nét).',
                audio_dir / 'fleurs-vi-01_near_0.5m_raw.wav',
            ),
        ]
        items: list[dict] = []
        for key, label, desc, path in candidates:
            if path.exists():
                items.append({'key': key, 'label': label, 'description': desc, 'filename': path.name})
        return items

    def status(self) -> dict:
        return {
            'ok': True,
            'zipenhancer_ready': self._has_zipenhancer(),
            'zipformer_ready': self._has_zipformer(),
            'benchmark_available': (self.benchmark_dir / 'benchmark_results.json').exists(),
            'modes': [
                {'id': 'zipenhancer_plus_agc', 'label': 'ZipEnhancer + Adaptive AGC (Đề xuất)'},
                {'id': 'zipenhancer_only', 'label': 'ZipEnhancer Transformer (ONNX)'},
                {'id': 'agc_only', 'label': 'Speech-Gated Adaptive AGC'},
                {'id': 'raw', 'label': 'Raw (Gốc chưa xử lý)'},
            ],
            'demo_samples': self._demo_sample_catalog(),
        }

    def benchmark_summary(self) -> dict:
        path = self.benchmark_dir / 'benchmark_results.json'
        if not path.exists():
            return {'available': False}
        data = json.loads(path.read_text(encoding='utf-8'))
        return {
            'available': True,
            'corpus': data.get('corpus', {}),
            'distances': data.get('distances', []),
            'modes': data.get('modes', []),
            'per_distance': data.get('per_distance', {}),
            'meeting_multiturn': {
                k: v for k, v in data.get('meeting_multiturn', {}).items() if k != 'sessions'
            },
            'total_benchmark_seconds': data.get('total_benchmark_seconds'),
        }

    def monitor_chunk(self, session_id: str, pcm16k_b64: str) -> dict:
        if not session_id or len(session_id) > 128:
            raise AppError('INVALID_SESSION', 'Mã phiên giám sát không hợp lệ.', status=400)
        try:
            raw_bytes = base64.b64decode(pcm16k_b64, validate=True)
        except Exception as exc:
            raise AppError('INVALID_PCM', 'Dữ liệu âm thanh base64 không hợp lệ.', status=400) from exc
        if len(raw_bytes) == 0 or len(raw_bytes) % 4 != 0 or len(raw_bytes) > 1024 * 1024:
            raise AppError('INVALID_PCM', 'Gói âm thanh float32 16kHz không hợp lệ.', status=400)

        pcm = np.frombuffer(raw_bytes, dtype=np.float32)
        now = time.monotonic()
        with self._monitor_lock:
            # Evict expired sessions
            expired = [k for k, (_, ts) in self._monitors.items() if now - ts > MONITOR_TTL_SECONDS]
            for k in expired:
                self._monitors.pop(k, None)
            if session_id not in self._monitors:
                if len(self._monitors) >= MAX_MONITOR_SESSIONS:
                    oldest_key = min(self._monitors.items(), key=lambda kv: kv[1][1])[0]
                    self._monitors.pop(oldest_key, None)
                self._monitors[session_id] = (
                    StreamingVolumeMonitor(sample_rate=SAMPLE_RATE, adaptive_mic_calibration=True),
                    now,
                )
            monitor, _ = self._monitors[session_id]
            self._monitors[session_id] = (monitor, now)
            win = monitor.process_window(pcm)

        return {
            'rms_dbfs': win.rms_dbfs,
            'snr_db': win.snr_db,
            'relative_drop_db': win.relative_drop_db,
            'is_speech': win.is_speech,
            'severity': win.severity,
            'alert_message': win.reason if win.severity != 'ok' else None,
            'near_ref_dbfs': round(monitor.near_speaker_ref_dbfs, 2),
        }

    def reset_monitor(self, session_id: str) -> dict:
        with self._monitor_lock:
            self._monitors.pop(session_id, None)
        return {'ok': True}

    def process_wav_bytes(
        self,
        wav_bytes: bytes,
        mode: EnhancementMode = 'zipenhancer_plus_agc',
        filename: str = 'meeting.wav',
        run_asr: bool = True,
        save_recording: bool = False,
        source_kind: Literal['upload', 'live_mic', 'demo_fixture'] = 'upload',
    ) -> dict:
        if mode not in VALID_MODES:
            raise AppError('INVALID_MODE', f'Chế độ xử lý không hợp lệ: {mode}', status=400)
        if not wav_bytes or len(wav_bytes) > MAX_AUDIO_BYTES:
            raise AppError(
                'INVALID_AUDIO',
                'Tệp âm thanh trống hoặc vượt quá giới hạn 50 MB.',
                status=400,
            )

        try:
            pcm, sr = sf.read(io.BytesIO(wav_bytes), dtype='float32')
        except Exception as exc:
            raise AppError(
                'UNSUPPORTED_AUDIO',
                'Không đọc được tệp âm thanh. Hãy tải lên tệp WAV hợp lệ (PCM/Float).',
                status=400,
            ) from exc

        pcm_16k = _resample_to_16k(pcm, int(sr))
        dur_s = pcm_16k.size / SAMPLE_RATE
        if dur_s < 0.3:
            raise AppError('AUDIO_TOO_SHORT', 'Đoạn âm thanh quá ngắn (cần tối thiểu 0,3 giây).', status=400)
        if dur_s > MAX_DURATION_SECONDS:
            raise AppError(
                'AUDIO_TOO_LONG',
                f'Đoạn âm thanh vượt quá giới hạn {int(MAX_DURATION_SECONDS)} giây cho xử lý tương tác.',
                status=400,
            )

        t0 = time.perf_counter()
        pipeline = self._get_pipeline(mode)
        diag_raw = analyze_meeting_levels(pcm_16k, sample_rate=SAMPLE_RATE)
        enhanced = pipeline.run(pcm_16k, mode=mode)
        diag_enh = analyze_meeting_levels(enhanced, sample_rate=SAMPLE_RATE)

        raw_transcript = ''
        enhanced_transcript = ''
        asr_seconds = 0.0
        if run_asr:
            asr = self._get_asr()
            r_raw = asr.transcribe_pcm(pcm_16k, SAMPLE_RATE)
            r_enh = asr.transcribe_pcm(enhanced, SAMPLE_RATE)
            raw_transcript = r_raw['text']
            enhanced_transcript = r_enh['text']
            asr_seconds = round(r_raw['inference_seconds'] + r_enh['inference_seconds'], 3)

        saved_name: str | None = None
        if save_recording:
            self.real_rec_dir.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime('%Y%m%d_%H%M%S')
            saved_name = f'live_meeting_{stamp}.wav'
            sf.write(str(self.real_rec_dir / saved_name), pcm_16k, SAMPLE_RATE)

        def _noise_floor(diag) -> float:
            if not diag.timeline:
                return -60.0
            return round(float(np.median([w.noise_floor_dbfs for w in diag.timeline])), 2)

        elapsed = round(time.perf_counter() - t0, 3)
        raw_b64 = _encode_wav_b64(pcm_16k)
        enh_b64 = _encode_wav_b64(enhanced)
        gc.collect()
        return {
            'filename': Path(filename or 'meeting.wav').name,
            'source_kind': source_kind,
            'mode': mode,
            'duration_s': round(dur_s, 2),
            'processing_seconds': elapsed,
            'asr_seconds': asr_seconds,
            'saved_recording': saved_name,
            'raw_metrics': {
                'mean_snr_db': diag_raw.mean_snr_db,
                'noise_floor_dbfs': _noise_floor(diag_raw),
                'near_speaker_ref_dbfs': diag_raw.near_speaker_ref_dbfs,
                'loudness_disparity_db': diag_raw.loudness_disparity_db,
                'low_volume_speech_ratio': diag_raw.low_volume_speech_ratio,
            },
            'enhanced_metrics': {
                'mean_snr_db': diag_enh.mean_snr_db,
                'noise_floor_dbfs': _noise_floor(diag_enh),
                'near_speaker_ref_dbfs': diag_enh.near_speaker_ref_dbfs,
                'loudness_disparity_db': diag_enh.loudness_disparity_db,
                'low_volume_speech_ratio': diag_enh.low_volume_speech_ratio,
            },
            'warnings': [w.__dict__ for w in diag_raw.warnings],
            'raw_transcript': raw_transcript,
            'enhanced_transcript': enhanced_transcript,
            'raw_wav_b64': raw_b64,
            'enhanced_wav_b64': enh_b64,
        }

    def process_demo_sample(
        self,
        sample_key: str,
        mode: EnhancementMode = 'zipenhancer_plus_agc',
        run_asr: bool = True,
    ) -> dict:
        catalog = {item['key']: item for item in self._demo_sample_catalog()}
        if sample_key not in catalog:
            raise AppError('DEMO_SAMPLE_NOT_FOUND', f'Không tìm thấy mẫu demo: {sample_key}', status=404)
        wav_path = self.benchmark_dir / 'audio' / catalog[sample_key]['filename']
        return self.process_wav_bytes(
            wav_bytes=wav_path.read_bytes(),
            mode=mode,
            filename=wav_path.name,
            run_asr=run_asr,
            save_recording=False,
            source_kind='demo_fixture',
        )
