"""
Download and prepare a clean, human-transcribed Vietnamese speech corpus (40 utterances,
gender-balanced and multi-speaker) from Google FLEURS (`vi_vn` dev split) via huggingface_hub
for statistically rigorous near/mid/far-field meeting enhancement and Zipformer ASR benchmarking.
"""
from __future__ import annotations

import csv
import io
import json
from math import gcd
from pathlib import Path
import sys
import tarfile

from huggingface_hub import hf_hub_download
import numpy as np
from scipy import signal
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / 'artifacts' / 'meeting-audio-benchmark' / 'clean-corpus'
TARGET_SR = 16000
TARGET_COUNT = 40
MIN_DURATION_S = 3.0
MAX_DURATION_S = 11.5


def _resample_to_16k(pcm: np.ndarray, sr: int) -> np.ndarray:
    if pcm.ndim > 1:
        pcm = np.mean(pcm, axis=1)
    pcm = np.asarray(pcm, dtype=np.float32)
    if sr == TARGET_SR:
        return pcm
    g = gcd(sr, TARGET_SR)
    return signal.resample_poly(pcm, TARGET_SR // g, sr // g).astype(np.float32)


def _trim_and_normalize_clean(pcm: np.ndarray) -> np.ndarray:
    """Remove DC offset and gently peak-limit only if clipping; preserve natural studio dynamics."""
    pcm = pcm - float(np.mean(pcm))
    peak = float(np.max(np.abs(pcm))) if pcm.size else 0.0
    if peak > 0.98:
        pcm = pcm * (0.95 / peak)
    return pcm.astype(np.float32)


def main() -> None:
    sys.stdout.reconfigure(encoding='utf-8')
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = OUT_DIR / 'manifest.json'

    print('Downloading Google FLEURS vi_vn dev metadata and audio archive from HuggingFace...')
    tsv_path = Path(
        hf_hub_download(
            repo_id='google/fleurs',
            repo_type='dataset',
            filename='data/vi_vn/dev.tsv',
            revision='refs/convert/parquet' if False else 'main',
        )
    )
    tar_path = Path(
        hf_hub_download(
            repo_id='google/fleurs',
            repo_type='dataset',
            filename='data/vi_vn/audio/dev.tar.gz',
            revision='main',
        )
    )
    print(f'Downloaded TSV: {tsv_path.name} ({tsv_path.stat().st_size / 1024:.1f} KB)')
    print(f'Downloaded TAR: {tar_path.name} ({tar_path.stat().st_size / (1024 * 1024):.1f} MB)')

    # FLEURS TSV columns: id, filename, raw_transcription, transcription, words, num_samples, gender
    rows_by_file: dict[str, dict] = {}
    with tsv_path.open('r', encoding='utf-8') as f:
        reader = csv.reader(f, delimiter='\t')
        for idx, row in enumerate(reader):
            if len(row) < 7:
                continue
            utt_id, fname, raw_text, norm_text, _words, num_samples_str, gender = row[:7]
            text = (norm_text or raw_text).strip()
            if len(text.split()) < 7:
                continue
            try:
                num_samples = int(num_samples_str)
            except ValueError:
                num_samples = 0
            est_dur = num_samples / TARGET_SR if num_samples > 0 else 0.0
            if est_dur > 0 and not (MIN_DURATION_S <= est_dur <= MAX_DURATION_S):
                continue
            rows_by_file[fname.strip()] = {
                'source_id': utt_id.strip(),
                'source_file': fname.strip(),
                'raw_text': raw_text.strip(),
                'reference_text': text,
                'gender': gender.strip().upper() or 'UNKNOWN',
                'est_duration_s': round(est_dur, 3),
                'row_idx': idx,
            }

    print(f'Found {len(rows_by_file)} candidate FLEURS vi_vn dev utterances in [{MIN_DURATION_S}s, {MAX_DURATION_S}s].')

    # Deterministic gender-balanced selection (20 MALE + 20 FEMALE, or best available split)
    male_cands = sorted(
        [r for r in rows_by_file.values() if r['gender'] == 'MALE'],
        key=lambda r: (r['row_idx'], r['source_file']),
    )
    female_cands = sorted(
        [r for r in rows_by_file.values() if r['gender'] == 'FEMALE'],
        key=lambda r: (r['row_idx'], r['source_file']),
    )
    other_cands = sorted(
        [r for r in rows_by_file.values() if r['gender'] not in ('MALE', 'FEMALE')],
        key=lambda r: (r['row_idx'], r['source_file']),
    )

    def _pick_evenly(items: list[dict], k: int) -> list[dict]:
        if len(items) <= k:
            return list(items)
        indices = np.linspace(0, len(items) - 1, num=k, dtype=int)
        seen: set[int] = set()
        picked: list[dict] = []
        for i in indices:
            ii = int(i)
            while ii in seen and ii + 1 < len(items):
                ii += 1
            if ii not in seen:
                seen.add(ii)
                picked.append(items[ii])
        return picked

    # Oversample generously in case one gender has fewer than 20 or some clips are quiet
    pool = _pick_evenly(male_cands, 45) + _pick_evenly(female_cands, 45) + _pick_evenly(other_cands, 10)
    wanted_names = {r['source_file']: r for r in pool}

    extracted: list[dict] = []
    with tarfile.open(tar_path, 'r:gz') as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            base = Path(member.name).name
            if base not in wanted_names:
                continue
            fobj = tf.extractfile(member)
            if fobj is None:
                continue
            raw_bytes = fobj.read()
            pcm, sr = sf.read(io.BytesIO(raw_bytes), dtype='float32')
            pcm = _trim_and_normalize_clean(_resample_to_16k(pcm, sr))
            dur_s = pcm.size / TARGET_SR
            if not (MIN_DURATION_S <= dur_s <= MAX_DURATION_S):
                continue
            rms = float(np.sqrt(np.mean(pcm ** 2) + 1e-12))
            if rms < 0.003:
                continue
            rec = dict(wanted_names[base])
            rec['pcm'] = pcm
            rec['duration_s'] = round(dur_s, 3)
            rec['rms_dbfs'] = round(float(20.0 * np.log10(rms + 1e-12)), 2)
            extracted.append(rec)

    # Interleave MALE and FEMALE deterministically; if one gender < 20, top up from the other
    males = sorted([r for r in extracted if r['gender'] == 'MALE'], key=lambda r: r['source_file'])
    females = sorted([r for r in extracted if r['gender'] == 'FEMALE'], key=lambda r: r['source_file'])
    others = sorted([r for r in extracted if r['gender'] not in ('MALE', 'FEMALE')], key=lambda r: r['source_file'])

    selected: list[dict] = []
    for i in range(max(len(males), len(females))):
        if i < len(males):
            selected.append(males[i])
        if i < len(females):
            selected.append(females[i])
    for r in others:
        selected.append(r)
    selected = selected[:TARGET_COUNT]

    if len(selected) < 20:
        raise RuntimeError(f'Only extracted {len(selected)} valid FLEURS utterances; expected at least 20.')

    # Clean old wavs in clean-corpus if re-running
    for old_wav in OUT_DIR.glob('*.wav'):
        old_wav.unlink()

    manifest_items: list[dict] = []
    for idx, rec in enumerate(selected, start=1):
        uid = f'fleurs-vi-{idx:02d}'
        wav_name = f'{uid}.wav'
        sf.write(str(OUT_DIR / wav_name), rec['pcm'], TARGET_SR)
        manifest_items.append({
            'utterance_id': uid,
            'wav_file': wav_name,
            'source_dataset': 'google/fleurs (vi_vn/dev)',
            'source_id': rec['source_id'],
            'source_file': rec['source_file'],
            'gender': rec['gender'],
            'duration_s': rec['duration_s'],
            'rms_dbfs': rec['rms_dbfs'],
            'reference_text': rec['reference_text'],
            'raw_text': rec['raw_text'],
        })

    n_male = sum(1 for x in manifest_items if x['gender'] == 'MALE')
    n_female = sum(1 for x in manifest_items if x['gender'] == 'FEMALE')
    total_dur = round(sum(x['duration_s'] for x in manifest_items), 2)
    manifest = {
        'dataset': 'google/fleurs',
        'subset': 'vi_vn/dev',
        'sample_rate': TARGET_SR,
        'utterance_count': len(manifest_items),
        'gender_counts': {'MALE': n_male, 'FEMALE': n_female},
        'total_duration_s': total_dur,
        'utterances': manifest_items,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding='utf-8')
    print(
        f'Saved {len(manifest_items)} clean Vietnamese utterances '
        f'(MALE={n_male}, FEMALE={n_female}, total={total_dur}s) -> {manifest_path}'
    )


if __name__ == '__main__':
    main()
