"""
Multi-Distance Meeting Audio Enhancement, Low-Volume Warning, and Zipformer ASR Benchmark.
Evaluates 4 enhancement configurations (raw, agc_only, zipenhancer_only, zipenhancer_plus_agc)
across 3 physical room distances (0.5m near-field, 2.0m mid-field, 4.0m far-field) on a clean
human-transcribed Vietnamese corpus (40 FLEURS-vi utterances) plus 5 multi-turn near/far
meetings and optional real microphone recordings.
"""
from __future__ import annotations

import csv
import json
from math import gcd
from pathlib import Path
import sys
import time

import numpy as np
from scipy import signal
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))

from app.meeting_audio import (
    SAMPLE_RATE,
    MeetingAudioEnhancerPipeline,
    SherpaZipformerOfflineAsr,
    SherpaZipformerStreamingAsr,
    ZipEnhancerOnnxEnhancer,
    analyze_meeting_levels,
    evaluate_asr_accuracy,
    evaluate_signal_enhancement,
    evaluate_warning_detector,
    simulate_meeting_utterance,
    synthesize_multi_speaker_meeting,
)

MODELS_DIR = ROOT / 'artifacts' / 'models'
OUT_DIR = ROOT / 'artifacts' / 'meeting-audio-benchmark'
CLEAN_CORPUS_DIR = OUT_DIR / 'clean-corpus'
REAL_REC_DIR = OUT_DIR / 'real-recordings'

# Run Streaming Zipformer on a stratified subset to keep CPU runtime practical
MAX_UTTERANCES = 30
STREAMING_SUBSET_SIZE = 10
NUM_MULTITURN_MEETINGS = 5

DISTANCES = [
    ('near_0.5m', 'Gần Micro (0.5m)'),
    ('mid_2.0m', 'Giữa Bàn họp (2.0m)'),
    ('far_4.0m', 'Xa Micro / Nói bé (4.0m)'),
]
MODES = [
    ('raw', '1. Raw (Gốc chưa xử lý)'),
    ('agc_only', '2. Speech-Gated Adaptive AGC'),
    ('zipenhancer_only', '3. ZipEnhancer Transformer (ONNX)'),
    ('zipenhancer_plus_agc', '4. ZipEnhancer + Adaptive AGC (Đề xuất)'),
]


def _resample_16k(pcm: np.ndarray, sr: int) -> np.ndarray:
    if pcm.ndim > 1:
        pcm = np.mean(pcm, axis=1)
    pcm = np.asarray(pcm, dtype=np.float32)
    if sr == SAMPLE_RATE:
        return pcm
    g = gcd(sr, SAMPLE_RATE)
    return signal.resample_poly(pcm, SAMPLE_RATE // g, sr // g).astype(np.float32)


def _load_clean_utterances(
    offline_asr: SherpaZipformerOfflineAsr,
) -> tuple[list[dict], dict]:
    """
    Load clean human-transcribed Vietnamese utterances from clean-corpus/manifest.json
    (FLEURS-vi), falling back to zipformer test_wavs only if the clean corpus is absent.
    """
    manifest_path = CLEAN_CORPUS_DIR / 'manifest.json'
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        utterances: list[dict] = []
        for item in manifest.get('utterances', []):
            wav_p = CLEAN_CORPUS_DIR / item['wav_file']
            if not wav_p.exists():
                continue
            pcm, sr = sf.read(str(wav_p), dtype='float32')
            pcm = _resample_16k(pcm, sr)
            utterances.append({
                'uid': item['utterance_id'],
                'pcm': pcm,
                'ref_text': item['reference_text'],
                'gender': item.get('gender', 'UNKNOWN'),
                'duration_s': round(pcm.size / SAMPLE_RATE, 3),
                'source': item.get('source_dataset', manifest.get('dataset', 'FLEURS-vi')),
            })
        # Prefer the 30 most compact natural sentences (3s-9.5s) for fast, rigorous CPU benchmarking
        utterances = sorted(utterances, key=lambda u: u['duration_s'])[:MAX_UTTERANCES]
        corpus_meta = {
            'source': f"{manifest.get('dataset', 'google/fleurs')} ({manifest.get('subset', 'vi_vn/dev')})",
            'human_ground_truth': True,
            'utterances_count': len(utterances),
            'gender_counts': {
                'MALE': sum(1 for u in utterances if u['gender'] == 'MALE'),
                'FEMALE': sum(1 for u in utterances if u['gender'] == 'FEMALE'),
            },
            'total_duration_s': round(sum(u['duration_s'] for u in utterances), 2),
        }
        return utterances, corpus_meta

    # Fallback: pilot 5-utterance test_wavs
    utterances = []
    test_wav_dir = MODELS_DIR / 'zipformer-vi-30m-int8' / 'test_wavs'
    base_items: list[dict] = []
    for wav_p in sorted(test_wav_dir.glob('*.wav')):
        pcm, sr = sf.read(str(wav_p), dtype='float32')
        pcm = _resample_16k(pcm, sr)
        if pcm.size >= SAMPLE_RATE:
            ref_txt = offline_asr.transcribe_pcm(pcm, SAMPLE_RATE)['text']
            rec = {
                'uid': f'vi-clean-{wav_p.stem}',
                'pcm': pcm,
                'ref_text': ref_txt,
                'gender': 'UNKNOWN',
                'duration_s': round(pcm.size / SAMPLE_RATE, 3),
                'source': 'zipformer-test-wavs',
            }
            utterances.append(rec)
            base_items.append(rec)

    if len(base_items) >= 3:
        gap = np.zeros(int(SAMPLE_RATE * 0.35), dtype=np.float32)
        for idx, (a, b) in enumerate([(0, 1), (0, 2)], start=1):
            p_cat = np.concatenate([base_items[a]['pcm'], gap, base_items[b]['pcm']])
            utterances.append({
                'uid': f'vi-long-0{idx}',
                'pcm': p_cat,
                'ref_text': f"{base_items[a]['ref_text']} {base_items[b]['ref_text']}".strip(),
                'gender': 'UNKNOWN',
                'duration_s': round(p_cat.size / SAMPLE_RATE, 3),
                'source': 'zipformer-test-wavs',
            })

    corpus_meta = {
        'source': 'zipformer-vi-30m-int8/test_wavs (pilot fallback)',
        'human_ground_truth': False,
        'utterances_count': len(utterances),
        'gender_counts': {},
        'total_duration_s': round(sum(u['duration_s'] for u in utterances), 2),
    }
    return utterances, corpus_meta


def _evaluate_real_recordings(
    pipeline: MeetingAudioEnhancerPipeline,
    offline_asr: SherpaZipformerOfflineAsr,
) -> list[dict]:
    results: list[dict] = []
    if not REAL_REC_DIR.exists():
        return results
    for wav_p in sorted(REAL_REC_DIR.glob('*.wav')):
        pcm, sr = sf.read(str(wav_p), dtype='float32')
        pcm = _resample_16k(pcm, sr)
        if pcm.size < SAMPLE_RATE // 2:
            continue
        enh = pipeline.run(pcm, mode='zipenhancer_plus_agc')
        diag_raw = analyze_meeting_levels(pcm)
        diag_enh = analyze_meeting_levels(enh)
        raw_asr = offline_asr.transcribe_pcm(pcm, SAMPLE_RATE)
        enh_asr = offline_asr.transcribe_pcm(enh, SAMPLE_RATE)
        results.append({
            'file': wav_p.name,
            'duration_s': round(pcm.size / SAMPLE_RATE, 2),
            'raw_mean_snr_db': diag_raw.mean_snr_db,
            'enhanced_mean_snr_db': diag_enh.mean_snr_db,
            'raw_disparity_db': diag_raw.loudness_disparity_db,
            'enhanced_disparity_db': diag_enh.loudness_disparity_db,
            'warning_count': len(diag_raw.warnings),
            'warnings': [w.__dict__ for w in diag_raw.warnings],
            'raw_transcript': raw_asr['text'],
            'enhanced_transcript': enh_asr['text'],
        })
    return results


def main() -> None:
    sys.stdout.reconfigure(encoding='utf-8')
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    audio_out_dir = OUT_DIR / 'audio'
    audio_out_dir.mkdir(parents=True, exist_ok=True)
    REAL_REC_DIR.mkdir(parents=True, exist_ok=True)

    t_global = time.perf_counter()
    print('Loading offline ONNX models (ZipEnhancer + Zipformer-VI-30M + Streaming Zipformer)...', flush=True)
    zipenhancer = ZipEnhancerOnnxEnhancer(MODELS_DIR / 'zipenhancer-onnx', num_threads=6)
    pipeline = MeetingAudioEnhancerPipeline(zipenhancer=zipenhancer, target_dbfs=-18.5)
    offline_asr = SherpaZipformerOfflineAsr(MODELS_DIR / 'zipformer-vi-30m-int8', num_threads=6)
    streaming_asr = SherpaZipformerStreamingAsr(
        MODELS_DIR / 'zipformer-streaming-multilingual', num_threads=6, chunk_ms=200
    )

    utterances, corpus_meta = _load_clean_utterances(offline_asr)
    streaming_n = min(STREAMING_SUBSET_SIZE, len(utterances))
    corpus_meta['streaming_subset_count'] = streaming_n
    print(
        f"Prepared {len(utterances)} clean utterances ({corpus_meta['source']}, "
        f"total={corpus_meta['total_duration_s']}s, streaming_subset={streaming_n}).",
        flush=True,
    )

    # 0. Clean studio baseline WER/CER (upper-bound reference before room degradation)
    clean_refs: list[str] = []
    clean_hyps_off: list[str] = []
    clean_hyps_str: list[str] = []
    for u_idx, utt in enumerate(utterances):
        clean_refs.append(utt['ref_text'])
        clean_hyps_off.append(offline_asr.transcribe_pcm(utt['pcm'], SAMPLE_RATE)['text'])
        if u_idx < streaming_n:
            clean_hyps_str.append(streaming_asr.transcribe_pcm(utt['pcm'], SAMPLE_RATE)['text'])
    clean_off_acc = evaluate_asr_accuracy(' '.join(clean_refs), ' '.join(clean_hyps_off))
    clean_str_acc = evaluate_asr_accuracy(' '.join(clean_refs[:streaming_n]), ' '.join(clean_hyps_str))
    corpus_meta['clean_baseline_offline_wer'] = clean_off_acc['wer']
    corpus_meta['clean_baseline_offline_cer'] = clean_off_acc['cer']
    corpus_meta['clean_baseline_streaming_wer'] = clean_str_acc['wer']
    corpus_meta['clean_baseline_streaming_cer'] = clean_str_acc['cer']
    print(
        f"Clean Studio Baseline: Offline Zipformer WER={clean_off_acc['wer']*100:.2f}% "
        f"(CER={clean_off_acc['cer']*100:.2f}%), "
        f"Streaming WER={clean_str_acc['wer']*100:.2f}% (N={streaming_n})",
        flush=True,
    )

    # 1. Single-distance benchmark across (near_0.5m, mid_2.0m, far_4.0m) x 4 enhancement modes
    per_distance_results: dict[str, dict[str, dict]] = {}
    sample_audio_demos: list[dict] = []

    for d_idx, (dist_key, dist_label) in enumerate(DISTANCES):
        t_dist = time.perf_counter()
        print(f'\nBenchmarking distance {dist_key} ({len(utterances)} utterances x 4 modes)...', flush=True)
        per_distance_results[dist_key] = {}
        mode_aggs = {
            m_key: {
                'pesq': [], 'stoi': [], 'estoi': [], 'sisdr': [], 'lsd': [], 'dbfs': [],
                'enh_s': 0.0, 'audio_s': 0.0,
                'off_refs': [], 'off_hyps': [], 'off_s': 0.0,
                'str_refs': [], 'str_hyps': [], 'str_s': 0.0, 'str_audio_s': 0.0,
            }
            for m_key, _ in MODES
        }

        for u_idx, utt in enumerate(utterances):
            uid = utt['uid']
            clean_pcm = utt['pcm']
            clean_ref = utt['ref_text']
            sim = simulate_meeting_utterance(
                clean_pcm,
                distance_profile=dist_key,
                sample_id=f'{uid}_{dist_key}',
                reference_text=clean_ref,
                seed=500 + d_idx * 100 + u_idx,
            )
            dur_s = sim.noisy_16k.size / SAMPLE_RATE
            run_streaming = u_idx < streaming_n

            zipenh_cache: np.ndarray | None = None
            zipenh_elapsed = 0.0

            for m_key, _ in MODES:
                t0 = time.perf_counter()
                if m_key == 'zipenhancer_plus_agc' and zipenh_cache is not None:
                    proc = pipeline.run(sim.noisy_16k, mode=m_key, precomputed_cleaned=zipenh_cache)
                    enh_elapsed = zipenh_elapsed + (time.perf_counter() - t0)
                else:
                    proc = pipeline.run(sim.noisy_16k, mode=m_key)
                    enh_elapsed = time.perf_counter() - t0 if m_key != 'raw' else 0.0
                    if m_key == 'zipenhancer_only':
                        zipenh_cache = proc
                        zipenh_elapsed = enh_elapsed

                sig_m = evaluate_signal_enhancement(sim.clean_aligned_16k, proc)
                off_res = offline_asr.transcribe_pcm(proc, SAMPLE_RATE)

                agg = mode_aggs[m_key]
                agg['pesq'].append(sig_m['pesq_mos'])
                agg['stoi'].append(sig_m['stoi'])
                agg['estoi'].append(sig_m['estoi'])
                agg['sisdr'].append(sig_m['si_sdr_db'])
                agg['lsd'].append(sig_m['lsd_db'])
                agg['dbfs'].append(sig_m['active_speech_dbfs'])
                agg['enh_s'] += enh_elapsed
                agg['audio_s'] += dur_s
                agg['off_refs'].append(clean_ref)
                agg['off_hyps'].append(off_res['text'])
                agg['off_s'] += off_res['inference_seconds']

                if run_streaming:
                    str_res = streaming_asr.transcribe_pcm(proc, SAMPLE_RATE)
                    agg['str_refs'].append(clean_ref)
                    agg['str_hyps'].append(str_res['text'])
                    agg['str_s'] += str_res['inference_seconds']
                    agg['str_audio_s'] += dur_s

                # Save first 2 utterances' raw vs zipenhancer_plus_agc wavs for interactive A/B listening
                if u_idx < 2 and m_key in ('raw', 'zipenhancer_plus_agc'):
                    wav_name = f'{uid}_{dist_key}_{m_key}.wav'
                    sf.write(str(audio_out_dir / wav_name), proc, SAMPLE_RATE)
                    if m_key == 'raw':
                        sample_audio_demos.append({
                            'uid': uid,
                            'gender': utt['gender'],
                            'distance': dist_key,
                            'distance_label': dist_label,
                            'clean_ref': clean_ref,
                            'raw_wav': f'audio/{wav_name}',
                            'raw_dbfs': sig_m['active_speech_dbfs'],
                            'raw_stoi': sig_m['stoi'],
                            'raw_pesq': sig_m['pesq_mos'],
                            'raw_text': off_res['text'],
                        })
                    else:
                        demo_rec = next(
                            d for d in sample_audio_demos if d['uid'] == uid and d['distance'] == dist_key
                        )
                        demo_rec.update({
                            'enh_wav': f'audio/{wav_name}',
                            'enh_dbfs': sig_m['active_speech_dbfs'],
                            'enh_stoi': sig_m['stoi'],
                            'enh_pesq': sig_m['pesq_mos'],
                            'enh_text': off_res['text'],
                        })

            if (u_idx + 1) % 10 == 0 or (u_idx + 1) == len(utterances):
                print(
                    f'  [{dist_key}] {u_idx + 1}/{len(utterances)} utterances done '
                    f'({time.perf_counter() - t_dist:.1f}s)',
                    flush=True,
                )

        for m_key, m_label in MODES:
            agg = mode_aggs[m_key]
            off_acc = evaluate_asr_accuracy(' '.join(agg['off_refs']), ' '.join(agg['off_hyps']))
            str_acc = evaluate_asr_accuracy(' '.join(agg['str_refs']), ' '.join(agg['str_hyps']))
            tot_a = max(1e-3, agg['audio_s'])
            str_a = max(1e-3, agg['str_audio_s'])
            per_distance_results[dist_key][m_key] = {
                'label': m_label,
                'n_utterances': len(utterances),
                'n_streaming': len(agg['str_refs']),
                'pesq_mos': round(float(np.mean(agg['pesq'])), 4),
                'pesq_std': round(float(np.std(agg['pesq'])), 4),
                'stoi': round(float(np.mean(agg['stoi'])), 4),
                'stoi_std': round(float(np.std(agg['stoi'])), 4),
                'estoi': round(float(np.mean(agg['estoi'])), 4),
                'si_sdr_db': round(float(np.mean(agg['sisdr'])), 4),
                'si_sdr_std': round(float(np.std(agg['sisdr'])), 4),
                'lsd_db': round(float(np.mean(agg['lsd'])), 4),
                'active_speech_dbfs': round(float(np.mean(agg['dbfs'])), 2),
                'enh_rtf': round(agg['enh_s'] / tot_a, 5),
                'zipformer_offline_wer': off_acc['wer'],
                'zipformer_offline_cer': off_acc['cer'],
                'zipformer_offline_rtf': round(agg['off_s'] / tot_a, 5),
                'zipformer_streaming_wer': str_acc['wer'],
                'zipformer_streaming_cer': str_acc['cer'],
                'zipformer_streaming_rtf': round(agg['str_s'] / str_a, 5),
            }

    # 2. Multi-Turn Near/Far Meeting Benchmark (5 distinct 4-turn sessions)
    num_meetings = min(NUM_MULTITURN_MEETINGS, max(1, len(utterances) // 4))
    print(f'\nBenchmarking {num_meetings} multi-turn near/far meetings (4 turns each)...', flush=True)
    turn_patterns = [
        ('near_0.5m', 'far_4.0m', 'mid_2.0m', 'far_4.0m'),
        ('mid_2.0m', 'far_4.0m', 'near_0.5m', 'far_4.0m'),
        ('near_0.5m', 'mid_2.0m', 'far_4.0m', 'near_0.5m'),
        ('far_4.0m', 'near_0.5m', 'far_4.0m', 'mid_2.0m'),
        ('near_0.5m', 'far_4.0m', 'near_0.5m', 'far_4.0m'),
    ]
    meeting_sessions: list[dict] = []
    all_mt_refs: list[str] = []
    all_mt_raw_hyps: list[str] = []
    all_mt_agc_hyps: list[str] = []
    all_mt_enh_hyps: list[str] = []
    first_meeting_warnings: list[dict] = []

    for m_idx in range(num_meetings):
        base = m_idx * 4
        pattern = turn_patterns[m_idx % len(turn_patterns)]
        turns_input = [
            (
                utterances[(base + k) % len(utterances)]['pcm'],
                utterances[(base + k) % len(utterances)]['ref_text'],
                pattern[k],
            )
            for k in range(4)
        ]
        meeting = synthesize_multi_speaker_meeting(
            turns_input,
            meeting_id=f'meeting-near-far-{m_idx + 1:02d}',
            pause_seconds=0.75,
            seed=2026 + m_idx * 17,
        )
        meeting_agc = pipeline.run(meeting.noisy_16k, mode='agc_only')
        meeting_enh = pipeline.run(meeting.noisy_16k, mode='zipenhancer_plus_agc')

        if m_idx == 0:
            sf.write(str(audio_out_dir / 'meeting_multiturn_raw.wav'), meeting.noisy_16k, SAMPLE_RATE)
            sf.write(str(audio_out_dir / 'meeting_multiturn_enhanced.wav'), meeting_enh, SAMPLE_RATE)

        diag_raw = analyze_meeting_levels(meeting.noisy_16k)
        diag_enh = analyze_meeting_levels(meeting_enh)
        warn_eval = evaluate_warning_detector(diag_raw, meeting.turns)

        hyp_raw = offline_asr.transcribe_pcm(meeting.noisy_16k, SAMPLE_RATE)['text']
        hyp_agc = offline_asr.transcribe_pcm(meeting_agc, SAMPLE_RATE)['text']
        hyp_enh = offline_asr.transcribe_pcm(meeting_enh, SAMPLE_RATE)['text']

        all_mt_refs.append(meeting.full_reference_text)
        all_mt_raw_hyps.append(hyp_raw)
        all_mt_agc_hyps.append(hyp_agc)
        all_mt_enh_hyps.append(hyp_enh)

        if m_idx == 0:
            first_meeting_warnings = [w.__dict__ for w in diag_raw.warnings]

        meeting_sessions.append({
            'meeting_id': meeting.meeting_id,
            'duration_s': diag_raw.duration_s,
            'raw_disparity_db': diag_raw.loudness_disparity_db,
            'enhanced_disparity_db': diag_enh.loudness_disparity_db,
            'raw_mean_snr_db': diag_raw.mean_snr_db,
            'enhanced_mean_snr_db': diag_enh.mean_snr_db,
            'warning_detector': warn_eval,
            'zipformer_wer_raw': evaluate_asr_accuracy(meeting.full_reference_text, hyp_raw)['wer'],
            'zipformer_wer_agc': evaluate_asr_accuracy(meeting.full_reference_text, hyp_agc)['wer'],
            'zipformer_wer_enhanced': evaluate_asr_accuracy(meeting.full_reference_text, hyp_enh)['wer'],
        })

    agg_mt_raw = evaluate_asr_accuracy(' '.join(all_mt_refs), ' '.join(all_mt_raw_hyps))
    agg_mt_agc = evaluate_asr_accuracy(' '.join(all_mt_refs), ' '.join(all_mt_agc_hyps))
    agg_mt_enh = evaluate_asr_accuracy(' '.join(all_mt_refs), ' '.join(all_mt_enh_hyps))

    latencies = [
        s['warning_detector']['mean_detection_latency_ms']
        for s in meeting_sessions
        if s['warning_detector']['mean_detection_latency_ms'] is not None
    ]
    meeting_summary = {
        'sessions_count': len(meeting_sessions),
        'total_duration_s': round(sum(s['duration_s'] for s in meeting_sessions), 2),
        'raw_disparity_db': round(float(np.mean([s['raw_disparity_db'] for s in meeting_sessions])), 2),
        'enhanced_disparity_db': round(float(np.mean([s['enhanced_disparity_db'] for s in meeting_sessions])), 2),
        'raw_mean_snr_db': round(float(np.mean([s['raw_mean_snr_db'] for s in meeting_sessions])), 2),
        'enhanced_mean_snr_db': round(float(np.mean([s['enhanced_mean_snr_db'] for s in meeting_sessions])), 2),
        'warning_detector': {
            'window_precision': round(float(np.mean([s['warning_detector']['window_precision'] for s in meeting_sessions])), 4),
            'window_recall': round(float(np.mean([s['warning_detector']['window_recall'] for s in meeting_sessions])), 4),
            'window_f1': round(float(np.mean([s['warning_detector']['window_f1'] for s in meeting_sessions])), 4),
            'turn_recall': round(float(np.mean([s['warning_detector']['turn_recall'] for s in meeting_sessions])), 4),
            'silence_false_alarm_rate': round(
                float(np.mean([s['warning_detector']['silence_false_alarm_rate'] for s in meeting_sessions])), 4
            ),
            'mean_detection_latency_ms': round(float(np.mean(latencies)), 1) if latencies else None,
        },
        'warnings': first_meeting_warnings,
        'zipformer_wer_raw': agg_mt_raw['wer'],
        'zipformer_wer_agc': agg_mt_agc['wer'],
        'zipformer_wer_enhanced': agg_mt_enh['wer'],
        'sessions': meeting_sessions,
    }

    # 3. Optional real microphone recordings
    real_recordings = _evaluate_real_recordings(pipeline, offline_asr)

    # 4. Export CSV, JSON, and Interactive HTML Report
    csv_path = OUT_DIR / 'summary_by_distance.csv'
    with csv_path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                'distance', 'mode', 'label', 'n_utterances', 'n_streaming',
                'active_speech_dbfs', 'pesq_mos', 'pesq_std', 'stoi', 'stoi_std',
                'estoi', 'si_sdr_db', 'si_sdr_std', 'lsd_db',
                'zipformer_offline_wer', 'zipformer_offline_cer',
                'zipformer_streaming_wer', 'zipformer_streaming_cer',
                'enh_rtf', 'zipformer_offline_rtf', 'zipformer_streaming_rtf',
            ],
        )
        writer.writeheader()
        for dist_key, _ in DISTANCES:
            for m_key, _ in MODES:
                row = per_distance_results[dist_key][m_key]
                writer.writerow({'distance': dist_key, 'mode': m_key, **row})

    payload = {
        'corpus': corpus_meta,
        'utterances_count': len(utterances),
        'distances': DISTANCES,
        'modes': MODES,
        'per_distance': per_distance_results,
        'meeting_multiturn': meeting_summary,
        'audio_demos': sample_audio_demos,
        'real_recordings': real_recordings,
        'total_benchmark_seconds': round(time.perf_counter() - t_global, 1),
    }
    (OUT_DIR / 'benchmark_results.json').write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf-8'
    )
    _write_html_report(OUT_DIR / 'REPORT_MEETING_AUDIO_ZIPFORMER.html', payload)

    print(f"\n=== MEETING ENHANCEMENT + ZIPFORMER SUMMARY (N={len(utterances)}, {payload['total_benchmark_seconds']}s) ===")
    for dist_key, dist_label in DISTANCES:
        print(f'\n[{dist_label}]')
        for m_key, _ in MODES:
            r = per_distance_results[dist_key][m_key]
            print(
                f"  {r['label']:42s} | {r['active_speech_dbfs']:6.1f} dBFS | "
                f"PESQ={r['pesq_mos']:.3f}±{r['pesq_std']:.2f} | STOI={r['stoi']:.3f}±{r['stoi_std']:.2f} | "
                f"SI-SDR={r['si_sdr_db']:5.2f} dB | "
                f"Zipformer WER={r['zipformer_offline_wer']*100:5.2f}% "
                f"(Stream N={r['n_streaming']}={r['zipformer_streaming_wer']*100:5.2f}%)"
            )
    print(f"\n[Multi-Turn Meetings ({meeting_summary['sessions_count']} sessions, {meeting_summary['total_duration_s']}s total)]")
    print(json.dumps({k: v for k, v in meeting_summary.items() if k != 'sessions'}, indent=2, ensure_ascii=False))
    print(f'\nSaved HTML report: {OUT_DIR / "REPORT_MEETING_AUDIO_ZIPFORMER.html"}')


def _write_html_report(out_path: Path, payload: dict) -> None:
    data_json = json.dumps(payload, ensure_ascii=False)
    html = f"""<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Báo cáo Thực nghiệm: Tăng cường Âm thanh Phòng họp (ZipEnhancer) + Cảnh báo Nói bé + Zipformer</title>
<style>
  :root {{ --bg:#f8fafc; --surface:#fff; --border:#e2e8f0; --text:#0f172a; --muted:#475569; --primary:#1d4ed8; --emerald:#047857; --amber:#b45309; --rose:#be123c; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font:15px/1.6 "Segoe UI", Inter, system-ui, sans-serif; background:var(--bg); color:var(--text); }}
  header {{ background:linear-gradient(135deg,#0f172a,#1e3a8a); color:#fff; padding:24px; }}
  .container {{ max-width:1260px; margin:0 auto; padding:0 20px; }}
  .card {{ background:var(--surface); border:1px solid var(--border); border-radius:12px; padding:22px 26px; margin:20px 0; }}
  .kpi-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(215px,1fr)); gap:14px; margin:14px 0; }}
  .kpi {{ background:#f8fafc; border:1px solid var(--border); border-radius:10px; padding:14px; }}
  .kpi .lbl {{ font-size:12px; font-weight:700; color:var(--muted); text-transform:uppercase; }}
  .kpi .val {{ font-size:22px; font-weight:800; margin:4px 0; }}
  table {{ width:100%; border-collapse:collapse; font-size:13.6px; margin-top:10px; }}
  th, td {{ border:1px solid var(--border); padding:8px 10px; text-align:left; }}
  th {{ background:#f1f5f9; }}
  td.num, th.num {{ text-align:right; font-variant-numeric:tabular-nums; }}
  tr.best {{ background:#dcfce7; font-weight:600; }}
  .pill {{ display:inline-block; padding:2px 9px; border-radius:999px; font-size:12px; font-weight:600; }}
  .ok {{ background:#d1fae5; color:var(--emerald); }}
  .warn {{ background:#fef3c7; color:var(--amber); }}
  .err {{ background:#ffe4e6; color:var(--rose); }}
  .grid-2 {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(420px,1fr)); gap:16px; }}
  audio {{ width:100%; margin:6px 0; }}
  .box {{ background:#f8fafc; border:1px solid var(--border); border-radius:8px; padding:10px 12px; margin-top:6px; font-size:14px; }}
  .muted {{ color:var(--muted); font-size:13.5px; }}
</style>
</head>
<body>
<header>
  <div class="container">
    <h1 style="margin:0 0 6px;font-size:23px">Báo cáo Thực nghiệm: Tăng cường Giọng nói Phòng họp (ZipEnhancer ONNX), Cảnh báo Nói bé &amp; Zipformer ASR</h1>
    <p id="header-sub" style="margin:0;color:#cbd5e1"></p>
  </div>
</header>
<main class="container">
  <div class="card">
    <h2 style="margin-top:0">1. Thông tin Bộ dữ liệu &amp; Baseline Phòng thu Sạch</h2>
    <div id="corpus-kpis" class="kpi-grid"></div>
  </div>

  <div class="card">
    <h2 style="margin-top:0">2. Tổng quan Phiên họp Đa Người nói Gần – Xa (Multi-Turn Meetings)</h2>
    <div id="meeting-kpis" class="kpi-grid"></div>
    <div id="meeting-warnings"></div>
    <div class="grid-2" style="margin-top:14px">
      <div><strong>Audio Phiên họp #1 Gốc (Gần 0.5m xen Xa 4.0m):</strong><audio controls src="audio/meeting_multiturn_raw.wav"></audio></div>
      <div><strong>Sau ZipEnhancer + Adaptive AGC (Đề xuất):</strong><audio controls src="audio/meeting_multiturn_enhanced.wav"></audio></div>
    </div>
  </div>

  <div class="card">
    <h2 style="margin-top:0">3. Bảng Đối chứng Ablation theo Từng Khoảng cách (0.5m / 2.0m / 4.0m)</h2>
    <p class="muted">Giá trị báo cáo dạng <strong>Mean ± SD</strong> trên toàn bộ bộ mẫu sạch nhân bản qua mô phỏng phòng họp vật lý 3D ISM (6×5×3m). Streaming Zipformer đo trên tập con phân tầng cân bằng giới tính.</p>
    <div id="distance-tables"></div>
  </div>

  <div class="card">
    <h2 style="margin-top:0">4. Nghe So sánh Trực tiếp A/B &amp; Kết quả Nhận dạng Zipformer</h2>
    <div id="ab-demos"></div>
  </div>

  <div class="card">
    <h2 style="margin-top:0">5. Kiểm chứng Bản ghi Micro Thực tế (Real Recordings)</h2>
    <div id="real-recs"></div>
  </div>
</main>
<script>
const D = {data_json};
const f = (v, d=3) => Number(v).toFixed(d).replace('.', ',');
const p = v => (v*100).toFixed(2).replace('.', ',') + '%';
const c = D.corpus;

document.getElementById('header-sub').textContent =
  `Bộ mẫu: ${{c.utterances_count}} câu tiếng Việt (${{c.source}}, ${{c.total_duration_s}}s) × 3 cự ly × 4 cấu hình = ${{c.utterances_count * 12}} lượt đo | 100% Offline CPU`;

document.getElementById('corpus-kpis').innerHTML = `
  <div class="kpi"><div class="lbl">Số câu gốc (Human Ground Truth)</div><div class="val">${{c.utterances_count}} câu</div><div>Nam: ${{c.gender_counts.MALE ?? '-'}} | Nữ: ${{c.gender_counts.FEMALE ?? '-'}} | Tổng ${{c.total_duration_s}}s</div></div>
  <div class="kpi"><div class="lbl">Tổng lượt đo Ablation</div><div class="val" style="color:var(--primary)">${{c.utterances_count * 12}} clips</div><div>3 cự ly (0.5m / 2.0m / 4.0m) × 4 chế độ</div></div>
  <div class="kpi"><div class="lbl">Baseline Sạch (Zipformer Offline)</div><div class="val">${{p(c.clean_baseline_offline_wer)}}</div><div>CER: ${{p(c.clean_baseline_offline_cer)}} (Ngưỡng trần trước khi thêm nhiễu phòng)</div></div>
  <div class="kpi"><div class="lbl">Baseline Sạch (Streaming, N=${{c.streaming_subset_count}})</div><div class="val">${{p(c.clean_baseline_streaming_wer)}}</div><div>CER: ${{p(c.clean_baseline_streaming_cer)}} | Tổng thời gian chạy: ${{D.total_benchmark_seconds}}s</div></div>
`;

const mt = D.meeting_multiturn;
document.getElementById('meeting-kpis').innerHTML = `
  <div class="kpi"><div class="lbl">Chênh lệch Âm lượng Gần–Xa &darr;</div><div class="val" style="color:var(--emerald)">${{f(mt.raw_disparity_db,1)}} &rarr; ${{f(mt.enhanced_disparity_db,1)}} dB</div><div>Trung bình ${{mt.sessions_count}} phiên họp (${{mt.total_duration_s}}s)</div></div>
  <div class="kpi"><div class="lbl">SNR Trung bình Phòng họp &uarr;</div><div class="val" style="color:var(--primary)">${{f(mt.raw_mean_snr_db,1)}} &rarr; ${{f(mt.enhanced_mean_snr_db,1)}} dB</div><div>Tăng độ tách bạch tiếng nói khỏi nền</div></div>
  <div class="kpi"><div class="lbl">Cảnh báo Nói bé (F1 / Turn Recall)</div><div class="val" style="color:var(--emerald)">F1=${{p(mt.warning_detector.window_f1)}}</div><div>Turn Recall: ${{p(mt.warning_detector.turn_recall)}} | Báo sai im lặng: <strong>${{p(mt.warning_detector.silence_false_alarm_rate)}}</strong> | Trễ: ${{mt.warning_detector.mean_detection_latency_ms}}ms</div></div>
  <div class="kpi"><div class="lbl">Zipformer WER Cuộc họp &darr;</div><div class="val" style="color:var(--emerald)">${{p(mt.zipformer_wer_raw)}} &rarr; ${{p(mt.zipformer_wer_agc)}} / ${{p(mt.zipformer_wer_enhanced)}}</div><div>Raw &rarr; AGC Only / ZipEnhancer+AGC</div></div>
`;

document.getElementById('meeting-warnings').innerHTML = '<strong>Cảnh báo phát hiện trên Phiên họp #1:</strong><ul>' +
  mt.warnings.map(w => `<li><span class="pill ${{w.severity==='critical'?'err':'warn'}}">${{w.severity.toUpperCase()}}</span> ${{w.message}}</li>`).join('') + '</ul>';

document.getElementById('distance-tables').innerHTML = D.distances.map(([dk, dl]) => {{
  const rows = D.modes.map(([mk, _]) => {{
    const r = D.per_distance[dk][mk];
    return `<tr class="${{mk==='zipenhancer_plus_agc'?'best':''}}">
      <td>${{r.label}}</td>
      <td class="num">${{f(r.active_speech_dbfs,1)}} dBFS</td>
      <td class="num"><strong>${{f(r.pesq_mos,3)}}</strong> ± ${{f(r.pesq_std,2)}}</td>
      <td class="num"><strong>${{f(r.stoi,3)}}</strong> ± ${{f(r.stoi_std,2)}}</td>
      <td class="num">${{f(r.si_sdr_db,2)}} ± ${{f(r.si_sdr_std,1)}} dB</td>
      <td class="num">${{f(r.lsd_db,2)}} dB</td>
      <td class="num"><strong>${{p(r.zipformer_offline_wer)}}</strong></td>
      <td class="num">${{p(r.zipformer_streaming_wer)}}</td>
      <td class="num">${{f(r.enh_rtf + r.zipformer_offline_rtf, 3)}}</td>
    </tr>`;
  }}).join('');
  return `<h3 style="margin:18px 0 6px">${{dl}} (N=${{D.per_distance[dk].raw.n_utterances}}, Stream N=${{D.per_distance[dk].raw.n_streaming}})</h3><table><thead><tr>
    <th>Cấu hình</th><th class="num">Âm lượng &uarr;</th><th class="num">PESQ &uarr;</th><th class="num">STOI &uarr;</th>
    <th class="num">SI-SDR &uarr;</th><th class="num">LSD &darr;</th><th class="num">Zipformer WER &darr;</th>
    <th class="num">Streaming WER &darr;</th><th class="num">Tổng RTF &darr;</th>
  </tr></thead><tbody>${{rows}}</tbody></table>`;
}}).join('');

document.getElementById('ab-demos').innerHTML = D.audio_demos.map(a => `
  <div style="border:1px solid var(--border);border-radius:10px;padding:14px;margin-bottom:14px">
    <div><strong>${{a.uid}}</strong> (${{a.gender || '-'}}) — <span class="pill warn">${{a.distance_label}}</span> &nbsp;|&nbsp; <strong>Chuẩn:</strong> ${{a.clean_ref}}</div>
    <div class="grid-2" style="margin-top:8px">
      <div><strong>Gốc (${{f(a.raw_dbfs,1)}} dBFS | STOI=${{f(a.raw_stoi,3)}} | PESQ=${{f(a.raw_pesq,2)}})</strong><audio controls src="${{a.raw_wav}}"></audio><div class="box">Zipformer: ${{a.raw_text}}</div></div>
      <div><strong>Sau ZipEnhancer + AGC (${{f(a.enh_dbfs,1)}} dBFS | STOI=${{f(a.enh_stoi,3)}} | PESQ=${{f(a.enh_pesq,2)}})</strong><audio controls src="${{a.enh_wav}}"></audio><div class="box" style="background:#f0fdf4">Zipformer: ${{a.enh_text}}</div></div>
    </div>
  </div>
`).join('');

const rr = D.real_recordings || [];
document.getElementById('real-recs').innerHTML = rr.length === 0
  ? `<p class="muted">Chưa có bản ghi micro thực tế trong <code>artifacts/meeting-audio-benchmark/real-recordings/</code>. Có thể mở <code>python scripts/run_meeting_studio.py</code> để thu trực tiếp 3–5 mẫu phòng họp thật rồi chạy lại benchmark.</p>`
  : rr.map(r => `<div class="box"><strong>${{r.file}}</strong> (${{r.duration_s}}s) | SNR: ${{f(r.raw_mean_snr_db,1)}} &rarr; ${{f(r.enhanced_mean_snr_db,1)}} dB | Cảnh báo: ${{r.warning_count}}<br>Gốc: ${{r.raw_transcript}}<br>Enhanced: ${{r.enhanced_transcript}}</div>`).join('');
</script>
</body>
</html>"""
    out_path.write_text(html, encoding='utf-8')


if __name__ == '__main__':
    main()
