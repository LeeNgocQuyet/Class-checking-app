from pathlib import Path
import numpy as np
import soundfile as sf

from app.meeting_audio import (
    SAMPLE_RATE,
    MeetingAudioEnhancerPipeline,
    SherpaZipformerOfflineAsr,
    SherpaZipformerStreamingAsr,
    SpeechGatedAdaptiveAgc,
    ZipEnhancerOnnxEnhancer,
    active_rms_dbfs,
    analyze_meeting_levels,
    compute_si_sdr_db,
    compute_stoi_scores,
    evaluate_warning_detector,
    simulate_meeting_utterance,
    synthesize_multi_speaker_meeting,
)

ROOT = Path(__file__).resolve().parents[2]
MODELS_DIR = ROOT / 'artifacts' / 'models'


def _synthetic_voiced_speech(duration_s: float = 2.4, f0_hz: float = 145.0) -> np.ndarray:
    """Generate harmonic formant-modulated speech-like signal with syllable envelope for deterministic DSP tests."""
    n = int(round(duration_s * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    sig = np.zeros_like(t)
    # Rich harmonics inside 300-2600 Hz voice formant band
    for h in range(1, 18):
        freq = f0_hz * h
        if freq > 3400:
            break
        formant_weight = np.exp(-((freq - 650.0) ** 2) / (2 * 350.0 ** 2)) + 0.7 * np.exp(-((freq - 1650.0) ** 2) / (2 * 450.0 ** 2))
        sig += (0.15 + formant_weight) * np.sin(2.0 * np.pi * freq * t + 0.3 * h)
    # Syllable amplitude modulation at ~3.5 Hz
    syllable_env = 0.35 + 0.65 * np.maximum(0.0, np.sin(2.0 * np.pi * 3.5 * t))
    out = (sig * syllable_env).astype(np.float32)
    out = out / max(float(np.max(np.abs(out))), 1e-4) * 0.35
    return out


def _load_real_or_synthetic_clean_16k() -> np.ndarray:
    sample_wav = MODELS_DIR / 'zipformer-vi-30m-int8' / 'test_wavs' / '0.wav'
    if sample_wav.is_file():
        pcm, sr = sf.read(str(sample_wav), dtype='float32')
        if pcm.ndim > 1:
            pcm = np.mean(pcm, axis=1)
        if sr == SAMPLE_RATE and pcm.size >= SAMPLE_RATE:
            return pcm
    return _synthetic_voiced_speech(3.0)


def test_room_simulator_distance_attenuation():
    clean = _load_real_or_synthetic_clean_16k()
    near = simulate_meeting_utterance(clean, 'near_0.5m', 's-near', seed=10)
    mid = simulate_meeting_utterance(clean, 'mid_2.0m', 's-mid', seed=10)
    far = simulate_meeting_utterance(clean, 'far_4.0m', 's-far', seed=10)

    assert near.distance_meters < mid.distance_meters < far.distance_meters
    assert near.direct_delay_samples < mid.direct_delay_samples < far.direct_delay_samples

    db_near = active_rms_dbfs(near.noisy_16k)
    db_mid = active_rms_dbfs(mid.noisy_16k)
    db_far = active_rms_dbfs(far.noisy_16k)

    assert db_near > db_mid > db_far
    assert (db_near - db_far) >= 16.0


def test_volume_detector_alerts_on_far_field_and_abstains_on_silence():
    clean = _load_real_or_synthetic_clean_16k()[:SAMPLE_RATE * 3]
    meeting = synthesize_multi_speaker_meeting(
        utterances=[
            (clean, 'lượt gần một', 'near_0.5m'),
            (clean, 'lượt xa một', 'far_4.0m'),
            (clean, 'lượt giữa hai', 'mid_2.0m'),
            (clean, 'lượt xa hai', 'far_4.0m'),
        ],
        pause_seconds=0.8,
        seed=77,
    )
    diag = analyze_meeting_levels(meeting.noisy_16k)
    scores = evaluate_warning_detector(diag, meeting.turns)

    assert diag.overall_severity == 'critical'
    assert len(diag.warnings) >= 2
    assert scores['silence_false_alarm_rate'] == 0.0
    assert scores['turn_recall'] >= 0.66
    assert scores['mean_detection_latency_ms'] <= 750.0


def test_speech_gated_agc_levels_quiet_speech_without_boosting_noise_floor():
    rng = np.random.default_rng(123)
    quiet_speech = _synthetic_voiced_speech(2.5) * 0.12  # ~ -38 dBFS active speech
    silent_tail = rng.standard_normal(SAMPLE_RATE * 2).astype(np.float32) * 0.003  # ~ -50 dBFS noise
    combined = np.concatenate([silent_tail[:SAMPLE_RATE // 2], quiet_speech, silent_tail]).astype(np.float32)

    agc = SpeechGatedAdaptiveAgc(target_dbfs=-18.5)
    leveled = agc.enhance(combined)

    speech_slice_before = combined[SAMPLE_RATE // 2:SAMPLE_RATE // 2 + quiet_speech.size]
    speech_slice_after = leveled[SAMPLE_RATE // 2:SAMPLE_RATE // 2 + quiet_speech.size]
    tail_after = leveled[-SAMPLE_RATE:]

    assert active_rms_dbfs(speech_slice_after) > active_rms_dbfs(speech_slice_before) + 12.0
    assert active_rms_dbfs(speech_slice_after) >= -23.5
    # Non-speech tail should stay quiet (below -38 dBFS) instead of pumping up +20 dB
    tail_rms_db = 20.0 * np.log10(float(np.sqrt(np.mean(tail_after ** 2) + 1e-12)))
    assert tail_rms_db < -38.0


def test_zipenhancer_onnx_improves_snr_and_preserves_length():
    ckpt = MODELS_DIR / 'zipenhancer-onnx'
    if not (ckpt / 'checkpoint-manifest.json').is_file():
        return
    enhancer = ZipEnhancerOnnxEnhancer(ckpt, num_threads=2)
    clean_short = _load_real_or_synthetic_clean_16k()
    # Test >6.0s audio so overlap-add cross-fade chunking is also verified
    clean_long = np.concatenate([clean_short, clean_short, clean_short])[:int(SAMPLE_RATE * 6.8)]
    sim_far = simulate_meeting_utterance(clean_long, 'far_4.0m', 'long-far', seed=99)

    pipeline = MeetingAudioEnhancerPipeline(zipenhancer=enhancer, target_dbfs=-18.5)
    cleaned_only = pipeline.run(sim_far.noisy_16k, mode='zipenhancer_only')
    enhanced = pipeline.run(sim_far.noisy_16k, mode='zipenhancer_plus_agc')

    assert cleaned_only.shape == sim_far.noisy_16k.shape
    assert enhanced.shape == sim_far.noisy_16k.shape
    raw_sdr = compute_si_sdr_db(sim_far.clean_aligned_16k, sim_far.noisy_16k)
    cln_sdr = compute_si_sdr_db(sim_far.clean_aligned_16k, cleaned_only)
    enh_sdr = compute_si_sdr_db(sim_far.clean_aligned_16k, enhanced)
    raw_stoi, _ = compute_stoi_scores(sim_far.clean_aligned_16k, sim_far.noisy_16k)
    cln_stoi, _ = compute_stoi_scores(sim_far.clean_aligned_16k, cleaned_only)
    enh_stoi, _ = compute_stoi_scores(sim_far.clean_aligned_16k, enhanced)

    assert cln_sdr > raw_sdr + 1.5
    assert cln_stoi > raw_stoi + 0.05
    assert enh_sdr > raw_sdr
    assert enh_stoi > raw_stoi + 0.02
    assert active_rms_dbfs(enhanced) >= -22.5


def test_sherpa_zipformer_transcribes_vietnamese_offline_and_streaming():
    vi_ckpt = MODELS_DIR / 'zipformer-vi-30m-int8'
    sample_wav = vi_ckpt / 'test_wavs' / '0.wav'
    if not (vi_ckpt / 'checkpoint-manifest.json').is_file() or not sample_wav.is_file():
        return

    offline_asr = SherpaZipformerOfflineAsr(vi_ckpt, num_threads=2)
    res_off = offline_asr.transcribe_file(sample_wav)
    assert len(res_off['text'].split()) >= 3
    assert res_off['rtf'] < 1.0

    stream_ckpt = MODELS_DIR / 'zipformer-streaming-multilingual'
    if (stream_ckpt / 'checkpoint-manifest.json').is_file():
        stream_asr = SherpaZipformerStreamingAsr(stream_ckpt, num_threads=2, chunk_ms=200)
        res_str = stream_asr.transcribe_file(sample_wav)
        assert isinstance(res_str['text'], str)
        assert len(res_str['text']) >= 3
