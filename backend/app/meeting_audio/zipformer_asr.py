"""Offline & Streaming Zipformer ASR adapters via sherpa-onnx (zero external APIs, CPU INT8 optimized)."""
from pathlib import Path
import time
import numpy as np
import soundfile as sf

from .enhancement import verify_onnx_checkpoint

SAMPLE_RATE = 16000


def _find_single_file(root: Path, pattern: str) -> Path:
    matches = sorted(root.glob(pattern))
    if not matches:
        raise FileNotFoundError(f'No file matching {pattern} in {root}')
    return matches[0]


class SherpaZipformerOfflineAsr:
    """
    Offline Vietnamese Zipformer-30M-RNNT-6000h recognizer using sherpa_onnx.OfflineRecognizer.
    """

    def __init__(self, checkpoint_dir: Path, num_threads: int = 4, decoding_method: str = 'greedy_search'):
        import sherpa_onnx

        manifest = verify_onnx_checkpoint(checkpoint_dir)
        encoder = _find_single_file(checkpoint_dir, 'encoder*.onnx')
        decoder = _find_single_file(checkpoint_dir, 'decoder*.onnx')
        joiner = _find_single_file(checkpoint_dir, 'joiner*.onnx')
        tokens = checkpoint_dir / 'tokens.txt'

        self.recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=str(encoder.resolve()),
            decoder=str(decoder.resolve()),
            joiner=str(joiner.resolve()),
            tokens=str(tokens.resolve()),
            num_threads=num_threads,
            sample_rate=SAMPLE_RATE,
            feature_dim=80,
            decoding_method=decoding_method,
            provider='cpu',
        )
        self.identity = {
            'method': 'sherpa_onnx_zipformer_offline',
            'model_id': manifest['model_id'],
            'revision': manifest['revision'],
            'encoder': encoder.name,
            'decoding_method': decoding_method,
        }

    def transcribe_pcm(self, pcm_16k: np.ndarray, sample_rate: int = SAMPLE_RATE) -> dict:
        x = np.asarray(pcm_16k, dtype=np.float32)
        dur = max(1e-3, x.size / sample_rate)
        t0 = time.perf_counter()
        stream = self.recognizer.create_stream()
        stream.accept_waveform(sample_rate, x)
        self.recognizer.decode_stream(stream)
        elapsed = time.perf_counter() - t0
        res = stream.result
        text = (res.text or '').strip().lower()
        tokens = list(getattr(res, 'tokens', []) or [])
        timestamps = [round(float(ts), 3) for ts in (getattr(res, 'timestamps', []) or [])]
        return {
            'text': text,
            'tokens': tokens,
            'timestamps': timestamps,
            'inference_seconds': round(elapsed, 4),
            'audio_seconds': round(dur, 3),
            'rtf': round(elapsed / dur, 5),
        }

    def transcribe_file(self, wav_path: Path) -> dict:
        pcm, sr = sf.read(str(wav_path), dtype='float32')
        if pcm.ndim > 1:
            pcm = np.mean(pcm, axis=1)
        return self.transcribe_pcm(pcm, sample_rate=sr)


class SherpaZipformerStreamingAsr:
    """
    True chunk-by-chunk Online/Streaming Zipformer recognizer (200ms packet simulation)
    using sherpa_onnx.OnlineRecognizer for live meeting transcription benchmarks.
    """

    def __init__(self, checkpoint_dir: Path, num_threads: int = 4, chunk_ms: int = 200):
        import sherpa_onnx

        manifest = verify_onnx_checkpoint(checkpoint_dir)
        encoder = _find_single_file(checkpoint_dir, 'encoder*int8*.onnx')
        decoder = _find_single_file(checkpoint_dir, 'decoder*.onnx')
        joiner = _find_single_file(checkpoint_dir, 'joiner*int8*.onnx')
        tokens = checkpoint_dir / 'tokens.txt'

        self.chunk_ms = chunk_ms
        self.recognizer = sherpa_onnx.OnlineRecognizer.from_transducer(
            tokens=str(tokens.resolve()),
            encoder=str(encoder.resolve()),
            decoder=str(decoder.resolve()),
            joiner=str(joiner.resolve()),
            num_threads=num_threads,
            sample_rate=SAMPLE_RATE,
            feature_dim=80,
            decoding_method='greedy_search',
            provider='cpu',
        )
        self.identity = {
            'method': 'sherpa_onnx_zipformer_streaming',
            'model_id': manifest['model_id'],
            'revision': manifest['revision'],
            'chunk_ms': chunk_ms,
        }

    def transcribe_pcm(self, pcm_16k: np.ndarray, sample_rate: int = SAMPLE_RATE) -> dict:
        x = np.asarray(pcm_16k, dtype=np.float32)
        dur = max(1e-3, x.size / sample_rate)
        chunk_samples = max(320, int(round(sample_rate * self.chunk_ms / 1000.0)))

        t0 = time.perf_counter()
        stream = self.recognizer.create_stream()
        partials: list[tuple[float, str]] = []
        last_txt = ''
        for pos in range(0, x.size, chunk_samples):
            packet = x[pos:pos + chunk_samples]
            stream.accept_waveform(sample_rate, packet)
            while self.recognizer.is_ready(stream):
                self.recognizer.decode_stream(stream)
            cur_txt = (self.recognizer.get_result(stream) or '').strip().lower()
            if cur_txt and cur_txt != last_txt:
                partials.append((round((pos + packet.size) / sample_rate, 3), cur_txt))
                last_txt = cur_txt

        # Tail padding (0.6s zeros) to flush final RNN-T lookahead frames
        tail = np.zeros(int(sample_rate * 0.6), dtype=np.float32)
        stream.accept_waveform(sample_rate, tail)
        stream.input_finished()
        while self.recognizer.is_ready(stream):
            self.recognizer.decode_stream(stream)
        final_txt = (self.recognizer.get_result(stream) or '').strip().lower()
        elapsed = time.perf_counter() - t0
        return {
            'text': final_txt,
            'partials_count': len(partials),
            'inference_seconds': round(elapsed, 4),
            'audio_seconds': round(dur, 3),
            'rtf': round(elapsed / dur, 5),
        }

    def transcribe_file(self, wav_path: Path) -> dict:
        pcm, sr = sf.read(str(wav_path), dtype='float32')
        if pcm.ndim > 1:
            pcm = np.mean(pcm, axis=1)
        return self.transcribe_pcm(pcm, sample_rate=sr)
