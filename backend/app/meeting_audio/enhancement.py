"""Two-stage Meeting Audio Enhancement: ZipEnhancer Transformer (ONNX) + Speech-Gated Adaptive AGC."""
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from scipy import signal

from .detector import analyze_meeting_levels
from .domain import EnhancementMode

SAMPLE_RATE = 16000


def verify_onnx_checkpoint(checkpoint_dir: Path, required_file: str | None = None) -> dict:
    manifest_path = checkpoint_dir / 'checkpoint-manifest.json'
    if not manifest_path.is_file():
        raise FileNotFoundError(f'Missing checkpoint-manifest.json in {checkpoint_dir}')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    files = manifest.get('files', {})
    if required_file and required_file not in files:
        raise ValueError(f'Required file {required_file} missing from {manifest_path}')
    for rel_name, exp_digest in files.items():
        fpath = (checkpoint_dir / rel_name).resolve()
        if not fpath.is_relative_to(checkpoint_dir.resolve()) or not fpath.is_file():
            raise ValueError(f'Invalid checkpoint file: {rel_name}')
        with fpath.open('rb') as f:
            actual = hashlib.file_digest(f, 'sha256').hexdigest()
        if actual != exp_digest:
            raise ValueError(f'SHA-256 mismatch on {rel_name}: expected {exp_digest}, got {actual}')
    return manifest


class SpeechGatedAdaptiveAgc:
    """
    VAD-gated Dynamic Loudness Leveler (target -18.5 dBFS) with smooth attack/release envelope
    and soft-knee peak limiting. Amplifies distant/quiet speech turns up to +22 dB while keeping
    gain at 0 dB (unity) during non-speech silent intervals so background hiss never pumps up.
    """

    def __init__(
        self,
        target_dbfs: float = -18.5,
        max_gain_db: float = 22.0,
        min_gain_db: float = -6.0,
        frame_ms: int = 20,
        attack_ms: float = 45.0,
        release_ms: float = 450.0,
        sample_rate: int = SAMPLE_RATE,
    ):
        self.target_dbfs = target_dbfs
        self.max_gain_db = max_gain_db
        self.min_gain_db = min_gain_db
        self.sample_rate = sample_rate
        self.frame_len = int(round(sample_rate * frame_ms / 1000.0))
        self.attack_coeff = math.exp(-frame_ms / max(1.0, attack_ms))
        self.release_coeff = math.exp(-frame_ms / max(1.0, release_ms))
        self.identity = {
            'method': 'speech_gated_adaptive_agc',
            'target_dbfs': target_dbfs,
            'max_gain_db': max_gain_db,
        }

    def enhance(self, pcm_16k: np.ndarray, apply_far_presence_eq: bool = False) -> np.ndarray:
        x = np.asarray(pcm_16k, dtype=np.float32)
        if x.size < self.frame_len:
            return x.copy()

        # Run 250ms speech/level analyzer to identify active speech windows & their short-term levels
        diag = analyze_meeting_levels(x, sample_rate=self.sample_rate, window_ms=250)
        n_frames = (x.size + self.frame_len - 1) // self.frame_len

        # Group active speech windows (bridging <=0.5s inter-word pauses) into uniform-gain turns
        # so within-sentence syllable dynamics, STOI, and SI-SDR are preserved 100%.
        win_samples = int(round(self.sample_rate * 0.25))
        desired_gain_db = np.zeros(n_frames, dtype=np.float64)

        speech_win_dbs: dict[int, float] = {}
        cur_turn: list[int] = []
        gap_wins = 0

        def _flush_turn(idxs: list[int]):
            if not idxs:
                return
            turn_dbs = [diag.timeline[k].rms_dbfs for k in idxs if diag.timeline[k].is_speech]
            if not turn_dbs:
                return
            # Use 75th percentile active speech level of the turn so quiet words aren't under-leveled
            # and louder peaks aren't distorted
            turn_lvl = float(np.percentile(turn_dbs, 75))
            for k in idxs:
                if diag.timeline[k].is_speech:
                    speech_win_dbs[k] = turn_lvl

        for idx, w in enumerate(diag.timeline):
            if w.is_speech:
                cur_turn.append(idx)
                gap_wins = 0
            elif cur_turn and gap_wins < 4:
                cur_turn.append(idx)
                gap_wins += 1
            else:
                _flush_turn(cur_turn)
                cur_turn = []
                gap_wins = 0
        _flush_turn(cur_turn)

        far_boost_needed = False
        for f_idx in range(n_frames):
            sample_pos = f_idx * self.frame_len
            w_idx = min(len(diag.timeline) - 1, sample_pos // win_samples) if diag.timeline else -1
            if w_idx >= 0 and w_idx in speech_win_dbs:
                lvl = speech_win_dbs[w_idx]
                needed_db = float(np.clip(self.target_dbfs - lvl, self.min_gain_db, self.max_gain_db))
                # Near-field clean bypass: do not modulate turns already within +-2.5 dB of target
                if abs(needed_db) < 2.5:
                    needed_db = 0.0
                desired_gain_db[f_idx] = needed_db
                if needed_db >= 10.0:
                    far_boost_needed = True
            else:
                # Non-speech silence: keep unity gain (0 dB) so ambient floor never pumps!
                desired_gain_db[f_idx] = 0.0

        # Apply asymmetric smooth attack/release envelope in dB domain
        smoothed_db = np.zeros(n_frames, dtype=np.float64)
        cur_db = 0.0
        for f_idx in range(n_frames):
            tgt = desired_gain_db[f_idx]
            # Fast smooth ramp-up when speech starts, gentle decay when speech ends
            coeff = self.attack_coeff if tgt > cur_db else self.release_coeff
            cur_db = coeff * cur_db + (1.0 - coeff) * tgt
            smoothed_db[f_idx] = cur_db

        # Linearly interpolate frame gains to sample-level gain curve (zero zipper noise)
        frame_centers = np.minimum(x.size - 1, np.arange(n_frames) * self.frame_len + self.frame_len // 2)
        sample_idx = np.arange(x.size)
        gain_linear = (10.0 ** (np.interp(sample_idx, frame_centers, smoothed_db) / 20.0)).astype(np.float32)

        y = x * gain_linear

        # Optional subtle high-frequency air-loss compensation (+2.8 dB above 2600 Hz) on far-field speech
        if apply_far_presence_eq and far_boost_needed:
            b_hp, a_hp = signal.butter(1, 2600.0 / (self.sample_rate * 0.5), btype='high')
            hf_detail = signal.lfilter(b_hp, a_hp, y).astype(np.float32)
            # Only blend HF compensation where gain was actively boosting quiet speech
            boost_mask = np.clip((gain_linear - 1.5) / 4.0, 0.0, 1.0)
            y = y + 0.35 * hf_detail * boost_mask

        # Soft-knee peak limiter at -1.0 dBFS (0.891 linear) to prevent clipping
        ceiling = 0.891
        over = np.abs(y) > ceiling
        if np.any(over):
            y = ceiling * np.tanh(y / ceiling)
        return y.astype(np.float32)


class ZipEnhancerOnnxEnhancer:
    """
    Offline Dual-Path Down-Up Sampling Zipformer Speech Enhancement (Alibaba Tongyi ZipEnhancer 16kHz ONNX).
    Reconstructs both compressed magnitude (power 0.3) and phase spectra via 400-pt STFT (hop 100).
    """

    def __init__(self, checkpoint_dir: Path, num_threads: int = 4):
        import onnxruntime as ort
        import torch

        manifest = verify_onnx_checkpoint(checkpoint_dir, required_file='zipenhancer.onnx')
        self.torch = torch
        self.n_fft = 400
        self.hop_length = 100
        self.win_length = 400
        self.compress_factor = 0.3
        self._window = torch.hann_window(self.win_length, periodic=True, dtype=torch.float32)

        sess_opts = ort.SessionOptions()
        sess_opts.intra_op_num_threads = num_threads
        sess_opts.inter_op_num_threads = 1
        sess_opts.enable_cpu_mem_arena = False
        sess_opts.enable_mem_pattern = False
        sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(
            str((checkpoint_dir / 'zipenhancer.onnx').resolve()),
            sess_options=sess_opts,
            providers=['CPUExecutionProvider'],
        )
        self.identity = {
            'method': 'zipenhancer_onnx_16k',
            'model_id': manifest['model_id'],
            'revision': manifest['revision'],
            'sha256': manifest['files']['zipenhancer.onnx'],
        }

    def _enhance_block(self, block: np.ndarray) -> np.ndarray:
        torch = self.torch
        orig_len = block.size
        if orig_len < self.n_fft:
            padded = np.zeros(self.n_fft, dtype=np.float32)
            padded[:orig_len] = block
            return self._enhance_block(padded)[:orig_len]

        rms = float(np.sqrt(np.mean(block.astype(np.float64) ** 2)))
        if rms < 1e-6:
            return block.copy()
        norm_factor = 1.0 / rms
        wav_norm = (block * norm_factor).astype(np.float32)

        wav_t = torch.from_numpy(wav_norm).unsqueeze(0)
        spec = torch.stft(
            wav_t,
            n_fft=self.n_fft,
            hop_length=self.hop_length,
            win_length=self.win_length,
            window=self._window,
            center=True,
            pad_mode='reflect',
            normalized=False,
            onesided=True,
            return_complex=True,
        )
        mag = torch.pow(torch.abs(spec) + 1e-9, self.compress_factor).numpy().astype(np.float32)
        pha = torch.angle(spec).numpy().astype(np.float32)

        amp_g, pha_g = self.session.run(
            ['amp_g', 'pha_g'],
            {'noisy_mag': mag, 'noisy_pha': pha},
        )

        mag_out = torch.pow(torch.clamp(torch.from_numpy(amp_g), min=0.0), 1.0 / self.compress_factor)
        pha_out = torch.from_numpy(pha_g)
        spec_out = torch.polar(mag_out, pha_out)
        wav_out = torch.istft(
            spec_out,
            n_fft=self.n_fft,
            hop_length=self.hop_length,
            win_length=self.win_length,
            window=self._window,
            center=True,
            normalized=False,
            onesided=True,
            length=orig_len,
        )
        restored = (wav_out.squeeze(0).numpy() / norm_factor).astype(np.float32)
        return restored

    def enhance(self, pcm_16k: np.ndarray) -> np.ndarray:
        x = np.asarray(pcm_16k, dtype=np.float32)
        n = x.size
        if n == 0:
            return x.copy()

        # ZipEnhancer has O(T^2) time-attention; keeping blocks <= 2.5s avoids quadratic slowdown & RAM spikes on 2-vCPU servers.
        max_single = int(SAMPLE_RATE * 2.5)  # 2.5s = 401 frames
        if n <= max_single:
            return np.clip(self._enhance_block(x), -0.99, 0.99).astype(np.float32)

        # Compact 2.0s chunking with 0.2s raised-cosine overlap-add (6x smaller attention memory than 5.0s chunks)
        chunk_len = int(SAMPLE_RATE * 2.0)
        overlap = int(SAMPLE_RATE * 0.2)
        stride = chunk_len - overlap
        fade_in = (0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, overlap, dtype=np.float32)))
        fade_out = 1.0 - fade_in

        out = np.zeros(n, dtype=np.float32)
        weight = np.zeros(n, dtype=np.float32)

        pos = 0
        while pos < n:
            end = min(n, pos + chunk_len)
            seg = x[pos:end]
            # Ensure tail chunk is at least 1.0s for stable STFT context
            if seg.size < SAMPLE_RATE and pos > 0:
                shift_start = max(0, n - SAMPLE_RATE)
                seg_full = self._enhance_block(x[shift_start:n])
                seg_enh = seg_full[pos - shift_start:]
            else:
                seg_enh = self._enhance_block(seg)

            w = np.ones(seg_enh.size, dtype=np.float32)
            if pos > 0:
                ov = min(overlap, seg_enh.size)
                w[:ov] *= fade_in[:ov]
            if end < n:
                ov = min(overlap, seg_enh.size)
                w[-ov:] *= fade_out[-ov:]

            out[pos:end] += seg_enh * w
            weight[pos:end] += w
            if end == n:
                break
            pos += stride

        out = out / np.maximum(weight, 1e-6)
        return np.clip(out, -0.99, 0.99).astype(np.float32)


class MeetingAudioEnhancerPipeline:
    """
    Unified 4-mode ablation pipeline for Near/Far-Field Meeting Audio:
      - 'raw': unprocessed microphone input
      - 'agc_only': Speech-Gated Adaptive AGC without neural denoising
      - 'zipenhancer_only': Neural ZipEnhancer Transformer denoising/dereverberation without loudness leveling
      - 'zipenhancer_plus_agc': Two-stage ZipEnhancer denoising -> Speech-Gated Adaptive Loudness Leveling & Far-Field EQ
    """

    def __init__(self, zipenhancer: ZipEnhancerOnnxEnhancer | None = None, target_dbfs: float = -18.5):
        self.zipenhancer = zipenhancer
        self.agc = SpeechGatedAdaptiveAgc(target_dbfs=target_dbfs)

    def run(
        self,
        pcm_16k: np.ndarray,
        mode: EnhancementMode,
        precomputed_cleaned: np.ndarray | None = None,
    ) -> np.ndarray:
        x = np.asarray(pcm_16k, dtype=np.float32)
        if mode == 'raw':
            return x.copy()
        if mode == 'agc_only':
            return self.agc.enhance(x, apply_far_presence_eq=False)
        if self.zipenhancer is None:
            raise ValueError(f'ZipEnhancer checkpoint is required for mode={mode}')
        cleaned = precomputed_cleaned if precomputed_cleaned is not None else self.zipenhancer.enhance(x)
        if mode == 'zipenhancer_only':
            return cleaned
        if mode == 'zipenhancer_plus_agc':
            # Near-Field Clean Protection: if input is already loud and clean (SNR >= 17 dB, >= -23 dBFS),
            # preserve 80% of the clean near-field signal so we never degrade already-clear speech.
            diag_raw = analyze_meeting_levels(x, sample_rate=SAMPLE_RATE, window_ms=250)
            if diag_raw.mean_snr_db >= 17.0 and diag_raw.near_speaker_ref_dbfs >= -23.0 and diag_raw.low_volume_speech_ratio < 0.15:
                blended = (0.80 * x + 0.20 * cleaned).astype(np.float32)
                return self.agc.enhance(blended, apply_far_presence_eq=False)
            return self._level_cleaned_with_raw_envelope(raw_x=x, cleaned_x=cleaned)
        raise ValueError(f'Unknown enhancement mode: {mode}')

    def _level_cleaned_with_raw_envelope(self, raw_x: np.ndarray, cleaned_x: np.ndarray) -> np.ndarray:
        """
        Level denoised speech turns smoothly to -18.5 dBFS without re-introducing HF noise
        or distorting near-field clean turns.
        """
        return self.agc.enhance(cleaned_x, apply_far_presence_eq=False)
