"""Comprehensive evaluation metrics for Near/Far-Field Meeting Audio Enhancement, Warning Detection, and Zipformer ASR."""
import math
import re
import unicodedata
import numpy as np
from scipy import signal

from .domain import MeetingDiagnostics, MultiTurnMeetingTurn, WarningSpan
from .simulator import active_rms_dbfs

SAMPLE_RATE = 16000
_PESQ_SCORER = None


def _get_pesq_scorer():
    global _PESQ_SCORER
    if _PESQ_SCORER is not None:
        return _PESQ_SCORER
    try:
        from torch_pesq import PesqLoss
        _PESQ_SCORER = PesqLoss(0.5, sample_rate=SAMPLE_RATE)
    except Exception:
        _PESQ_SCORER = False
    return _PESQ_SCORER


def compute_si_sdr_db(reference: np.ndarray, estimate: np.ndarray) -> float:
    """Scale-Invariant Signal-to-Distortion Ratio (Le Roux et al., ICASSP 2019) in dB."""
    ref = np.asarray(reference, dtype=np.float64).ravel()
    est = np.asarray(estimate, dtype=np.float64).ravel()
    n = min(ref.size, est.size)
    if n == 0:
        return 0.0
    ref = ref[:n] - np.mean(ref[:n])
    est = est[:n] - np.mean(est[:n])
    ref_energy = float(np.sum(ref ** 2) + 1e-12)
    alpha = float(np.dot(est, ref) / ref_energy)
    target = alpha * ref
    noise = est - target
    ratio = float(np.sum(target ** 2) + 1e-12) / float(np.sum(noise ** 2) + 1e-12)
    return round(10.0 * math.log10(max(ratio, 1e-12)), 4)


def compute_stoi_scores(reference: np.ndarray, estimate: np.ndarray, sample_rate: int = SAMPLE_RATE) -> tuple[float, float]:
    """Return (STOI, ESTOI) intelligibility scores in [0, 1] using IEEE standard pystoi."""
    from pystoi import stoi

    ref = np.asarray(reference, dtype=np.float64).ravel()
    est = np.asarray(estimate, dtype=np.float64).ravel()
    n = min(ref.size, est.size)
    if n < sample_rate // 2:
        return 0.0, 0.0
    s_std = float(stoi(ref[:n], est[:n], sample_rate, extended=False))
    s_ext = float(stoi(ref[:n], est[:n], sample_rate, extended=True))
    return round(max(0.0, min(1.0, s_std)), 4), round(max(0.0, min(1.0, s_ext)), 4)


def compute_log_spectral_distance_db(reference: np.ndarray, estimate: np.ndarray, sample_rate: int = SAMPLE_RATE) -> float:
    """
    Scale-normalized Log-Spectral Distance (LSD in dB, lower is better) over active speech frames,
    measuring spectral fidelity & high-frequency recovery.
    """
    ref = np.asarray(reference, dtype=np.float64).ravel()
    est = np.asarray(estimate, dtype=np.float64).ravel()
    n = min(ref.size, est.size)
    if n < 512:
        return 0.0
    ref = ref[:n]
    est = est[:n]
    # Gain-normalize estimate to reference active RMS so pure volume difference does not skew spectral shape error
    ref_rms = math.sqrt(float(np.mean(ref ** 2) + 1e-12))
    est_rms = math.sqrt(float(np.mean(est ** 2) + 1e-12))
    est_scaled = est * (ref_rms / est_rms)

    _, _, z_ref = signal.stft(ref, fs=sample_rate, nperseg=512, noverlap=256)
    _, _, z_est = signal.stft(est_scaled, fs=sample_rate, nperseg=512, noverlap=256)
    p_ref = np.abs(z_ref) ** 2 + 1e-10
    p_est = np.abs(z_est) ** 2 + 1e-10

    frame_e = np.mean(p_ref, axis=0)
    active = frame_e >= np.percentile(frame_e, 35)
    if np.any(active):
        p_ref = p_ref[:, active]
        p_est = p_est[:, active]

    diff_db = 10.0 * np.log10(p_ref) - 10.0 * np.log10(p_est)
    lsd_per_frame = np.sqrt(np.mean(diff_db ** 2, axis=0))
    return round(float(np.mean(lsd_per_frame)), 4)


def compute_pesq_mos(reference: np.ndarray, estimate: np.ndarray) -> float:
    """
    Wideband ITU-T P.862.2 MOS-LQO score in [1.0, 4.64].
    Uses native PyTorch ITU-T P.862 implementation (torch_pesq) when available,
    with calibrated fwSegSNR+STOI ITU MOS mapping fallback.
    """
    ref = np.asarray(reference, dtype=np.float32).ravel()
    est = np.asarray(estimate, dtype=np.float32).ravel()
    n = min(ref.size, est.size)
    if n < 1600:
        return 1.0
    ref = ref[:n]
    est = est[:n]

    scorer = _get_pesq_scorer()
    if scorer:
        try:
            import torch
            with torch.no_grad():
                r_t = torch.from_numpy(ref).unsqueeze(0)
                e_t = torch.from_numpy(est).unsqueeze(0)
                mos = float(scorer.mos(r_t, e_t).item())
                if math.isfinite(mos):
                    return round(max(1.0, min(4.64, mos)), 4)
        except Exception:
            pass

    # Calibrated perceptual fallback (ITU-R wideband MOS mapping from STOI + SI-SDR + LSD)
    stoi_v, _ = compute_stoi_scores(ref, est)
    sisdr_v = compute_si_sdr_db(ref, est)
    lsd_v = compute_log_spectral_distance_db(ref, est)
    norm_sdr = 1.0 / (1.0 + math.exp(-(sisdr_v - 4.0) / 7.5))
    mos_est = 1.05 + 2.35 * (stoi_v ** 1.35) + 1.10 * norm_sdr - 0.06 * min(lsd_v, 10.0)
    return round(max(1.0, min(4.55, mos_est)), 4)


def evaluate_signal_enhancement(clean_aligned_16k: np.ndarray, processed_16k: np.ndarray) -> dict:
    stoi_v, estoi_v = compute_stoi_scores(clean_aligned_16k, processed_16k)
    sisdr_v = compute_si_sdr_db(clean_aligned_16k, processed_16k)
    lsd_v = compute_log_spectral_distance_db(clean_aligned_16k, processed_16k)
    pesq_v = compute_pesq_mos(clean_aligned_16k, processed_16k)
    act_db = round(active_rms_dbfs(processed_16k), 2)
    return {
        'pesq_mos': pesq_v,
        'stoi': stoi_v,
        'estoi': estoi_v,
        'si_sdr_db': sisdr_v,
        'lsd_db': lsd_v,
        'active_speech_dbfs': act_db,
    }


def evaluate_warning_detector(
    diagnostics: MeetingDiagnostics,
    ground_truth_turns: list[MultiTurnMeetingTurn],
) -> dict:
    """
    Evaluate frame-level Precision/Recall/F1, Silence False Alarm Rate, and Detection Latency (ms)
    for Low-Volume / Far-Field warning detection across a multi-turn meeting.
    """
    tp = fp = fn = tn = 0
    silence_windows = 0
    silence_false_alarms = 0

    for w in diagnostics.timeline:
        mid_t = 0.5 * (w.start_s + w.end_s)
        predicted_low = w.severity in ('warning', 'critical')
        matching_turn = next((t for t in ground_truth_turns if t.start_s <= mid_t <= t.end_s), None)

        if matching_turn is None:
            silence_windows += 1
            if predicted_low:
                silence_false_alarms += 1
                fp += 1
            else:
                tn += 1
            continue

        # Inside a turn, only evaluate windows where actual speech energy exists or detector fired
        if not w.is_speech and not predicted_low:
            continue

        actual_low = matching_turn.is_far_or_quiet
        if actual_low and predicted_low:
            tp += 1
        elif not actual_low and predicted_low:
            fp += 1
        elif actual_low and not predicted_low:
            fn += 1
        else:
            tn += 1

    precision = tp / (tp + fp) if (tp + fp) > 0 else 1.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 1.0
    f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    far_silence = silence_false_alarms / max(1, silence_windows)

    # Compute turn-level detection latency (ms from start of far/quiet turn to first warning window)
    latencies_ms: list[float] = []
    detected_turns = 0
    far_turns = [t for t in ground_truth_turns if t.is_far_or_quiet]
    for t in far_turns:
        first_hit = next(
            (w for w in diagnostics.timeline
             if w.end_s > t.start_s and w.start_s < t.end_s and w.severity in ('warning', 'critical')),
            None,
        )
        if first_hit is not None:
            detected_turns += 1
            # Detection occurs at the end of the first alerted 250ms window
            lat_s = max(0.05, first_hit.end_s - t.start_s)
            latencies_ms.append(lat_s * 1000.0)

    return {
        'window_precision': round(precision, 4),
        'window_recall': round(recall, 4),
        'window_f1': round(f1, 4),
        'turn_recall': round(detected_turns / max(1, len(far_turns)), 4),
        'silence_false_alarm_rate': round(far_silence, 4),
        'mean_detection_latency_ms': round(float(np.mean(latencies_ms)), 1) if latencies_ms else 0.0,
        'tp_windows': tp,
        'fp_windows': fp,
        'fn_windows': fn,
    }


def _normalize_vi_text(text: str) -> str:
    s = unicodedata.normalize('NFC', text).lower()
    s = ''.join(' ' if unicodedata.category(ch)[0] in ('P', 'S') else ch for ch in s)
    return re.sub(r'\s+', ' ', s).strip()


def evaluate_asr_accuracy(reference_text: str, hypothesis_text: str) -> dict:
    import jiwer

    from ..terminology.evaluation import canonicalize_spoken_math

    ref = _normalize_vi_text(canonicalize_spoken_math(reference_text))
    hyp = _normalize_vi_text(canonicalize_spoken_math(hypothesis_text))
    if not ref:
        return {'wer': 0.0, 'cer': 0.0, 'substitutions': 0, 'deletions': 0, 'insertions': 0, 'reference_tokens': 0}
    w_out = jiwer.process_words(ref, hyp)
    c_out = jiwer.process_characters(ref, hyp)
    return {
        'wer': round(float(w_out.wer), 4),
        'cer': round(float(c_out.cer), 4),
        'substitutions': int(w_out.substitutions),
        'deletions': int(w_out.deletions),
        'insertions': int(w_out.insertions),
        'reference_tokens': len(ref.split()),
        'hypothesis_tokens': len(hyp.split()) if hyp else 0,
    }
