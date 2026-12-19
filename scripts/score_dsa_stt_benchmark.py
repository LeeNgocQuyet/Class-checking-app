"""Score multi-model Kaggle STT benchmark results against DSA pilot human references and weighted slide terms."""
import argparse
import csv
import hashlib
import html
import json
from pathlib import Path
import sys
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.preprocessing.pilot import check_pilot
from app.preprocessing.storage import write_json
from app.terminology.evaluation import (
    BILINGUAL_CONCEPT_GROUPS,
    canonicalize_reference_text,
    measure_asr_with_terms,
)


def load_domain_terms(weighted_terms_dir: Path, top_k: int = 100) -> dict[str, float]:
    terms: dict[str, float] = {}
    rankings_path = weighted_terms_dir / 'rankings_by_method.json'
    if rankings_path.is_file():
        data = json.loads(rankings_path.read_text(encoding='utf-8'))
        for method in ('weighted_keybert', 'weighted_bm25', 'weighted_tfidf'):
            for row in data.get(method, [])[:top_k]:
                if not row.get('noise_category'):
                    t = row['term']
                    w = float(row.get('total_weight', 1.0))
                    terms[t] = max(terms.get(t, 0.0), w)
    # Also include all bilingual lecture concepts so both Vietnamese and English spoken terms are tracked
    for group in BILINGUAL_CONCEPT_GROUPS:
        for alias in group:
            terms[alias] = max(terms.get(alias, 0.0), 1.5)
    # Core single-token DSA terms spoken in the 6 clips
    for core in ('sort', 'sắp xếp', 'đệ quy', 'tuyến tính', 'mảng phụ', 'node', 'nút', 'link',
                 'insert', 'min', 'max', 'select', 'rank', 'floor', 'ceiling', 'key', 'tricky', 'reset'):
        terms[core] = max(terms.get(core, 0.0), 1.25)
    return terms


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('benchmark_json', type=Path, help='Path to benchmark_results.json from Kaggle')
    parser.add_argument('--pilot-dir', type=Path, default=Path('artifacts/stt-pilot/dsa-v1'))
    parser.add_argument('--weighted-terms-dir', type=Path, default=Path('artifacts/preprocessing/dsa-weighted-terminology'))
    parser.add_argument('--output-dir', type=Path, default=Path('artifacts/stt-pilot/dsa-v1-scores'))
    args = parser.parse_args(argv)

    pilot_status = check_pilot(args.pilot_dir)
    if pilot_status['status'] != 'reference_ready':
        raise ValueError(f'Pilot references are not ready: {pilot_status}')

    manifest = json.loads((args.pilot_dir / 'manifest.json').read_text(encoding='utf-8'))
    clips_by_id = {c['id']: c for c in manifest['clips']}

    benchmark = json.loads(args.benchmark_json.read_text(encoding='utf-8'))
    if benchmark.get('reference_used_for_inference'):
        raise ValueError('Refusing to score benchmark that used reference during inference')

    domain_terms = load_domain_terms(args.weighted_terms_dir)

    out_dir = args.output_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    scored_models = []
    for model_entry in benchmark.get('models', []):
        if model_entry.get('status') != 'succeeded':
            scored_models.append(model_entry)
            continue

        clip_scores = []
        all_ref_literal, all_ref_canonical, all_hyp = [], [], []
        for clip_out in model_entry['clips']:
            cid = clip_out['clip_id']
            expected_clip = clips_by_id.get(cid)
            if expected_clip is None:
                raise ValueError(f'Unknown clip_id in benchmark: {cid}')
            if (clip_out['audio_sha256'] != expected_clip['audio_sha256']
                    or clip_out['pcm_sha256'] != expected_clip['pcm_sha256']):
                raise ValueError(f'Audio checksum mismatch for {cid}')

            ref_path = args.pilot_dir / expected_clip['reference_file']
            raw_ref = ref_path.read_text(encoding='utf-8-sig').strip()
            canon_ref = canonicalize_reference_text(raw_ref)
            hyp = clip_out['transcription']

            all_ref_literal.append(raw_ref)
            all_ref_canonical.append(canon_ref)
            all_hyp.append(hyp)

            sc_literal = measure_asr_with_terms(raw_ref, hyp, domain_terms)
            sc_canon = measure_asr_with_terms(canon_ref, hyp, domain_terms)

            clip_scores.append({
                'clip_index': clip_out['clip_index'],
                'clip_id': cid,
                'file': clip_out['file'],
                'source_file': clip_out['source_file'],
                'start_seconds': clip_out['start_seconds'],
                'end_seconds': clip_out['end_seconds'],
                'inference_seconds': clip_out['inference_seconds'],
                'rtf': clip_out['rtf'],
                'transcription': hyp,
                'reference_literal': raw_ref,
                'reference_canonical': canon_ref,
                'scores_literal': sc_literal,
                'scores_canonical': sc_canon,
            })

        overall_literal = measure_asr_with_terms(' '.join(all_ref_literal), ' '.join(all_hyp), domain_terms)
        overall_canonical = measure_asr_with_terms(' '.join(all_ref_canonical), ' '.join(all_hyp), domain_terms)

        scored_models.append({
            'key': model_entry['key'],
            'model_id': model_entry['model_id'],
            'revision': model_entry['revision'],
            'status': 'succeeded',
            'model_load_seconds': model_entry['model_load_seconds'],
            'total_audio_seconds': model_entry['total_audio_seconds'],
            'total_inference_seconds': model_entry['total_inference_seconds'],
            'mean_rtf': model_entry['mean_rtf'],
            'peak_vram_mb': model_entry.get('peak_vram_mb'),
            'overall_literal': overall_literal,
            'overall_canonical': overall_canonical,
            'clips': clip_scores,
        })

    report = {
        'environment': benchmark.get('environment', {}),
        'clip_count': len(manifest['clips']),
        'total_audio_seconds': sum(c['audio_seconds'] for c in manifest['clips']),
        'domain_term_count': len(domain_terms),
        'models': scored_models,
    }
    write_json(out_dir / 'scores.json', report)

    with (out_dir / 'summary_models.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=[
            'model_key', 'model_id', 'wer_literal', 'cer_literal', 'wwer_literal', 'ter_literal',
            'wer_canonical', 'cer_canonical', 'wwer_canonical', 'ter_canonical', 'term_recall_canonical',
            'substitutions', 'deletions', 'insertions', 'mean_rtf', 'total_inference_seconds', 'peak_vram_mb'
        ])
        writer.writeheader()
        for m in scored_models:
            if m.get('status') != 'succeeded':
                continue
            lit = m['overall_literal']
            can = m['overall_canonical']
            writer.writerow({
                'model_key': m['key'],
                'model_id': m['model_id'],
                'wer_literal': lit['wer'],
                'cer_literal': lit['cer'],
                'wwer_literal': lit['wwer'],
                'ter_literal': lit['ter'],
                'wer_canonical': can['wer'],
                'cer_canonical': can['cer'],
                'wwer_canonical': can['wwer'],
                'ter_canonical': can['ter'],
                'term_recall_canonical': can['term_recall'],
                'substitutions': can['substitutions'],
                'deletions': can['deletions'],
                'insertions': can['insertions'],
                'mean_rtf': m['mean_rtf'],
                'total_inference_seconds': m['total_inference_seconds'],
                'peak_vram_mb': m.get('peak_vram_mb', ''),
            })

    print(json.dumps({
        m['key']: {
            'wer_literal': m['overall_literal']['wer'],
            'wer_canonical': m['overall_canonical']['wer'],
            'cer_canonical': m['overall_canonical']['cer'],
            'wwer_canonical': m['overall_canonical']['wwer'],
            'ter_canonical': m['overall_canonical']['ter'],
            'term_recall': m['overall_canonical']['term_recall'],
            'mean_rtf': m['mean_rtf'],
            'peak_vram_mb': m.get('peak_vram_mb'),
        }
        for m in scored_models if m.get('status') == 'succeeded'
    }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
