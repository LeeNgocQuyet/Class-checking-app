"""Score the full multi-stage STT & Slide-Contextual Correction ablation study on the 6 DSA clips."""
import argparse
import csv
import json
from pathlib import Path
import os
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.preprocessing.pilot import check_pilot
from app.preprocessing.storage import write_json
from app.terminology.correction import SlideContextualCorrector
from app.terminology.evaluation import (
    canonicalize_reference_text,
    measure_asr_with_terms,
    measure_correction_impact,
)
from app.terminology.mlm_reranker import MlmSlideContextualCorrector, XlmRobertaMaskedLmScorer
from score_dsa_stt_benchmark import load_domain_terms


def load_strict_slide_only_terms(weighted_terms_dir: Path,
                                 preproc_root: Path = Path('artifacts/preprocessing/dsa')) -> dict[str, float]:
    """
    Load terms STRICTLY from the lecture document corpus (100% PDF/HTML derived,
    reference_used=False). Zero ground-truth audio information is touched here!
    """
    from app.checkpoints import fingerprint
    from app.preprocessing.corpus import read_batch, read_document
    from app.preprocessing.services import normalize_text
    from app.preprocessing.storage import ResultStore
    from app.terminology.infrastructure import TfidfBaseline
    from app.terminology.text import normalize_for_terms, observed_acronyms
    from app.terminology.weighting import compute_term_weights

    slide_ctx_path = weighted_terms_dir / 'slide_context_terms.json'
    cache_path = weighted_terms_dir / 'strict_slide_vocab_cache.json'
    if cache_path.is_file() and slide_ctx_path.is_file() and cache_path.stat().st_mtime >= slide_ctx_path.stat().st_mtime:
        cached = json.loads(cache_path.read_text(encoding='utf-8'))
        if cached.get('reference_used') is False and cached.get('preproc_root') == str(preproc_root.resolve()):
            return {k: float(v) for k, v in cached['terms'].items()}
    data = json.loads(slide_ctx_path.read_text(encoding='utf-8'))
    if data.get('reference_used') is not False:
        raise ValueError('Refusing to use context terms where reference_used is not False')

    slide_vocab: dict[str, float] = {}
    for row in data['terms']:
        slide_vocab[row['term']] = float(row['total_weight'])

    # Also include all clean (noise_category is None, intraline_ratio >= 0.5) candidates from the document corpus
    if preproc_root.is_dir():
        store = ResultStore(preproc_root.resolve())
        pointer = 'reviewed-latest.json' if (preproc_root / 'reviewed-latest.json').is_file() else 'latest.json'
        _, batch = read_batch(preproc_root.resolve(), pointer=pointer)
        units, texts, positions, seen_req = [], [], {}, set()
        for entry in batch['entries']:
            if 'units_file' not in entry.get('result', {}) or entry['request_key'] in seen_req:
                continue
            key = entry['request_key']
            seen_req.add(key)
            _, document, doc_units = read_document(store, key)
            for u in doc_units:
                approved = u.get('review', {}).get('approved', False)
                if (not u['eligible_for_terminology'] or not u['text'].strip()
                        or u['quality_issues'] and not approved
                        or not normalize_for_terms(u['text']).strip()):
                    continue
                dg = fingerprint({'text': normalize_text(u['text'])})
                if dg not in positions:
                    positions[dg] = len(texts)
                    texts.append(u['text'])
                units.append({'request_key': key, 'source': document['source'], 'unit': u, 'score_index': positions[dg]})
        candidates, _ = TfidfBaseline().prepare(texts)
        weights = compute_term_weights(units, candidates, acronyms=observed_acronyms(texts))
        for term, w in weights.items():
            if w.noise_category is None and w.intraline_ratio >= 0.5:
                slide_vocab[term] = max(slide_vocab.get(term, 0.0), w.total_weight)

    for pair in data.get('bilingual_pairs', []):
        for side in (pair['left'], pair['right']):
            parts = side.split()
            if 1 <= len(parts) <= 4 and len(side) >= 3 and not (len(parts) >= 2 and (len(parts[0]) == 1 or len(parts[-1]) == 1)):
                slide_vocab[side] = max(slide_vocab.get(side, 0.0), 1.6)
    write_json(cache_path, {
        'reference_used': False,
        'preproc_root': str(preproc_root.resolve()),
        'terms': slide_vocab,
    })
    return slide_vocab


def score_variant_clips(key: str, label: str, stage: str, clips_hyp: list[dict],
                        clips_by_id: dict, pilot_dir: Path, eval_domain_terms: dict[str, float],
                        baseline_clips_hyp: list[dict] | None = None,
                        meta: dict | None = None) -> dict:
    all_ref_lit, all_ref_can, all_hyp, all_base_hyp = [], [], [], []
    clip_records = []
    total_edits = 0

    for idx, ch in enumerate(clips_hyp):
        cid = ch['clip_id']
        exp = clips_by_id[cid]
        if ch['audio_sha256'] != exp['audio_sha256'] or ch['pcm_sha256'] != exp['pcm_sha256']:
            raise ValueError(f'Audio checksum mismatch on {cid}')
        raw_ref = (pilot_dir / exp['reference_file']).read_text(encoding='utf-8-sig').strip()
        can_ref = canonicalize_reference_text(raw_ref)
        hyp = ch['transcription']

        all_ref_lit.append(raw_ref)
        all_ref_can.append(can_ref)
        all_hyp.append(hyp)

        sc_lit = measure_asr_with_terms(raw_ref, hyp, eval_domain_terms)
        sc_can = measure_asr_with_terms(can_ref, hyp, eval_domain_terms)

        edits = ch.get('correction_edits', [])
        total_edits += len(edits)

        rec = {
            'clip_index': ch['clip_index'],
            'clip_id': cid,
            'file': ch['file'],
            'source_file': ch['source_file'],
            'start_seconds': ch['start_seconds'],
            'end_seconds': ch['end_seconds'],
            'inference_seconds': ch.get('inference_seconds', 0.0),
            'rtf': ch.get('rtf', 0.0),
            'transcription': hyp,
            'correction_edits': edits,
            'reference_literal': raw_ref,
            'reference_canonical': can_ref,
            'scores_literal': sc_lit,
            'scores_canonical': sc_can,
        }
        if baseline_clips_hyp is not None:
            base_h = baseline_clips_hyp[idx]['transcription']
            all_base_hyp.append(base_h)
            rec['correction_impact'] = measure_correction_impact(can_ref, base_h, hyp, eval_domain_terms)
        clip_records.append(rec)

    overall_lit = measure_asr_with_terms(' '.join(all_ref_lit), ' '.join(all_hyp), eval_domain_terms)
    overall_can = measure_asr_with_terms(' '.join(all_ref_can), ' '.join(all_hyp), eval_domain_terms)

    out = {
        'key': key,
        'label': label,
        'stage': stage,
        'status': 'succeeded',
        'total_correction_edits': total_edits,
        **(meta or {}),
        'overall_literal': overall_lit,
        'overall_canonical': overall_can,
        'clips': clip_records,
    }
    if baseline_clips_hyp is not None:
        out['overall_correction_impact'] = measure_correction_impact(
            ' '.join(all_ref_can), ' '.join(all_base_hyp), ' '.join(all_hyp), eval_domain_terms
        )
    return out


def main(argv=None, mlm_scorer: XlmRobertaMaskedLmScorer | None = None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--v1-json', type=Path,
                        default=Path('artifacts/stt-pilot/dsa-v1-kaggle-output/dsa_stt_benchmark/benchmark_results.json'))
    parser.add_argument('--v2-json', type=Path,
                        default=Path('artifacts/stt-pilot/dsa-v2-kaggle-output/dsa_stt_v2/benchmark_v2_results.json'))
    parser.add_argument('--pilot-dir', type=Path, default=Path('artifacts/stt-pilot/dsa-v1'))
    parser.add_argument('--weighted-terms-dir', type=Path, default=Path('artifacts/preprocessing/dsa-weighted-terminology'))
    parser.add_argument('--mlm-checkpoint', type=Path, default=Path('artifacts/models/xlm-roberta-base'))
    parser.add_argument('--output-dir', type=Path, default=Path('artifacts/stt-pilot/dsa-v2-ablation-scores'))
    args = parser.parse_args(argv)

    pilot_status = check_pilot(args.pilot_dir)
    if pilot_status['status'] != 'reference_ready':
        raise ValueError(f'Pilot references not ready: {pilot_status}')

    manifest = json.loads((args.pilot_dir / 'manifest.json').read_text(encoding='utf-8'))
    clips_by_id = {c['id']: c for c in manifest['clips']}

    # Domain terms for EVALUATION ONLY
    eval_domain_terms = load_domain_terms(args.weighted_terms_dir)
    # Slide terms STRICTLY from PDF/HTML documents (0% audio reference!) for SlideContextualCorrector
    strict_slide_terms = load_strict_slide_only_terms(args.weighted_terms_dir)
    corrector = SlideContextualCorrector(strict_slide_terms)

    v1_data = json.loads(args.v1_json.read_text(encoding='utf-8'))
    v2_data = json.loads(args.v2_json.read_text(encoding='utf-8'))
    if v1_data.get('reference_used_for_inference') or v2_data.get('reference_used_for_inference'):
        raise ValueError('Refusing to score runs with reference_used_for_inference')

    v1_by_key = {m['key']: m for m in v1_data['models'] if m.get('status') == 'succeeded'}
    v2_by_key = {m['key']: m for m in v2_data['models'] if m.get('status') == 'succeeded'}

    results = []

    # 1. Baseline v1 models
    v1_labels = {
        'phowhisper_base': 'PhoWhisper-base (Baseline v1: Blind 25s, Beam=1)',
        'phowhisper_medium': 'PhoWhisper-medium (Baseline v1: Blind 25s, Beam=1)',
        'whisper_small': 'Whisper-small (Baseline v1: Blind 25s, Beam=1)',
        'whisper_large_v3_turbo': 'Whisper-large-v3-turbo (Baseline v1: Blind 25s, Beam=1)',
    }
    for k, lbl in v1_labels.items():
        if k in v1_by_key:
            m = v1_by_key[k]
            results.append(score_variant_clips(
                k, lbl, '1_baseline_v1', m['clips'], clips_by_id, args.pilot_dir, eval_domain_terms,
                meta={'model_id': m['model_id'], 'mean_rtf': m['mean_rtf'], 'peak_vram_mb': m.get('peak_vram_mb')}
            ))

    # 2. Stage 2 & 3: Kaggle GPU v2 models (Pause-VAD + Beam=5 + Slide Prompt)
    v2_labels = {
        'phowhisper_medium_vad_beam5': ('PhoWhisper-medium + Pause-VAD + Beam=5', '2_vad_beam5'),
        'phowhisper_medium_vad_slide_prompt': ('PhoWhisper-medium + Pause-VAD + Beam=5 + Slide Prompt', '3_slide_prompt'),
        'whisper_turbo_vad_beam5': ('Whisper-large-v3-turbo + Pause-VAD + Beam=5', '2_vad_beam5'),
        'whisper_turbo_vad_slide_prompt': ('Whisper-large-v3-turbo + Pause-VAD + Beam=5 + Slide Prompt', '3_slide_prompt'),
        'phowhisper_large_vad_beam5': ('PhoWhisper-large + Pause-VAD + Beam=5', '2_vad_beam5'),
    }
    for k, (lbl, stg) in v2_labels.items():
        if k in v2_by_key:
            m = v2_by_key[k]
            results.append(score_variant_clips(
                k, lbl, stg, m['clips'], clips_by_id, args.pilot_dir, eval_domain_terms,
                meta={'model_id': m['model_id'], 'mean_rtf': m['mean_rtf'], 'peak_vram_mb': m.get('peak_vram_mb')}
            ))

    # 3. Stage 4: Slide-Constrained Contextual Post-Correction (Single-ASR & Dual-ASR Fusion)
    def build_corrected_clips(primary_clips: list[dict], aux_clips: list[dict] | None = None) -> list[dict]:
        out_clips = []
        for i, pc in enumerate(primary_clips):
            aux_txt = aux_clips[i]['transcription'] if aux_clips is not None else None
            res = corrector.correct(pc['transcription'], auxiliary_text=aux_txt)
            out_clips.append({
                **pc,
                'transcription': res['corrected_text'],
                'correction_edits': res['edits'],
            })
        return out_clips

    aux_turbo_key = 'whisper_turbo_vad_beam5'
    aux_turbo = v2_by_key.get(aux_turbo_key)

    if 'phowhisper_medium' in v1_by_key:
        pm_v1 = v1_by_key['phowhisper_medium']
        pm_v1_single = build_corrected_clips(pm_v1['clips'], None)
        results.append(score_variant_clips(
            'phowhisper_medium_slide_phonetic',
            'PhoWhisper-medium + Slide Phonetic Correction',
            '4_slide_post_correction',
            pm_v1_single, clips_by_id, args.pilot_dir, eval_domain_terms,
            baseline_clips_hyp=pm_v1['clips'],
            meta={'model_id': pm_v1['model_id'], 'mean_rtf': pm_v1['mean_rtf'], 'peak_vram_mb': pm_v1.get('peak_vram_mb')}
        ))
        if aux_turbo is not None:
            pm_v1_dual = build_corrected_clips(pm_v1['clips'], aux_turbo['clips'])
            combined_rtf = round(pm_v1['mean_rtf'] + aux_turbo['mean_rtf'], 6)
            results.append(score_variant_clips(
                'phowhisper_medium_plus_turbo_vad_slide_fusion',
                'PhoWhisper-medium + Whisper-turbo (VAD) + Slide-Weighted Fusion',
                '4_dual_asr_slide_fusion',
                pm_v1_dual, clips_by_id, args.pilot_dir, eval_domain_terms,
                baseline_clips_hyp=pm_v1['clips'],
                meta={'model_id': 'PhoWhisper-medium + Whisper-turbo-VAD (Slide-Constrained)', 'mean_rtf': combined_rtf,
                      'peak_vram_mb': max(pm_v1.get('peak_vram_mb') or 0, aux_turbo.get('peak_vram_mb') or 0)}
            ))

    if 'phowhisper_medium_vad_beam5' in v2_by_key:
        pm = v2_by_key['phowhisper_medium_vad_beam5']
        # Standalone phonetic slide correction
        pm_single_cor = build_corrected_clips(pm['clips'], None)
        results.append(score_variant_clips(
            'phowhisper_medium_vad_slide_phonetic',
            'PhoWhisper-medium (VAD+Beam5) + Slide Phonetic Correction',
            '4_slide_post_correction',
            pm_single_cor, clips_by_id, args.pilot_dir, eval_domain_terms,
            baseline_clips_hyp=pm['clips'],
            meta={'model_id': pm['model_id'], 'mean_rtf': pm['mean_rtf'], 'peak_vram_mb': pm.get('peak_vram_mb')}
        ))
        # Dual-ASR Slide-Anchored Fusion
        if aux_turbo is not None:
            pm_dual_cor = build_corrected_clips(pm['clips'], aux_turbo['clips'])
            combined_rtf = round(pm['mean_rtf'] + aux_turbo['mean_rtf'], 6)
            results.append(score_variant_clips(
                'phowhisper_medium_plus_turbo_slide_fusion',
                'PhoWhisper-medium + Whisper-turbo + Slide-Weighted Fusion',
                '4_dual_asr_slide_fusion',
                pm_dual_cor, clips_by_id, args.pilot_dir, eval_domain_terms,
                baseline_clips_hyp=pm['clips'],
                meta={'model_id': 'PhoWhisper-medium + Whisper-turbo (Slide-Constrained)', 'mean_rtf': combined_rtf,
                      'peak_vram_mb': max(pm.get('peak_vram_mb') or 0, aux_turbo.get('peak_vram_mb') or 0)}
            ))

    if 'phowhisper_large_vad_beam5' in v2_by_key:
        pl = v2_by_key['phowhisper_large_vad_beam5']
        pl_single_cor = build_corrected_clips(pl['clips'], None)
        results.append(score_variant_clips(
            'phowhisper_large_vad_slide_phonetic',
            'PhoWhisper-large (VAD+Beam5) + Slide Phonetic Correction',
            '4_slide_post_correction',
            pl_single_cor, clips_by_id, args.pilot_dir, eval_domain_terms,
            baseline_clips_hyp=pl['clips'],
            meta={'model_id': pl['model_id'], 'mean_rtf': pl['mean_rtf'], 'peak_vram_mb': pl.get('peak_vram_mb')}
        ))
        if aux_turbo is not None:
            pl_dual_cor = build_corrected_clips(pl['clips'], aux_turbo['clips'])
            combined_rtf = round(pl['mean_rtf'] + aux_turbo['mean_rtf'], 6)
            results.append(score_variant_clips(
                'phowhisper_large_plus_turbo_slide_fusion',
                'PhoWhisper-large + Whisper-turbo + Slide-Weighted Fusion',
                '4_dual_asr_slide_fusion',
                pl_dual_cor, clips_by_id, args.pilot_dir, eval_domain_terms,
                baseline_clips_hyp=pl['clips'],
                meta={'model_id': 'PhoWhisper-large + Whisper-turbo (Slide-Constrained)', 'mean_rtf': combined_rtf,
                      'peak_vram_mb': max(pl.get('peak_vram_mb') or 0, aux_turbo.get('peak_vram_mb') or 0)}
            ))

    if aux_turbo is not None:
        tb_single_cor = build_corrected_clips(aux_turbo['clips'], None)
        results.append(score_variant_clips(
            f'{aux_turbo_key}_slide_phonetic',
            f'{aux_turbo["model_id"]} (VAD+Beam5) + Slide Phonetic Correction',
            '4_slide_post_correction',
            tb_single_cor, clips_by_id, args.pilot_dir, eval_domain_terms,
            baseline_clips_hyp=aux_turbo['clips'],
            meta={'model_id': aux_turbo['model_id'], 'mean_rtf': aux_turbo['mean_rtf'],
                  'peak_vram_mb': aux_turbo.get('peak_vram_mb')}
        ))

    # 4. Stage 5: Self-Hosted Offline Masked LM Reranker (XLM-RoBERTa PLL, Zero External APIs)
    if mlm_scorer is None and (args.mlm_checkpoint / 'checkpoint-manifest.json').is_file():
        os.environ.setdefault('HF_HUB_OFFLINE', '1')
        os.environ.setdefault('TRANSFORMERS_OFFLINE', '1')
        mlm_scorer = XlmRobertaMaskedLmScorer(args.mlm_checkpoint, device='cpu')

    if mlm_scorer is not None and aux_turbo is not None and 'phowhisper_medium' in v1_by_key:
        mlm_corrector = MlmSlideContextualCorrector(strict_slide_terms, mlm_scorer)
        pm_v1 = v1_by_key['phowhisper_medium']
        mlm_clips = []
        total_audio_s = sum(float(c['end_seconds'] - c['start_seconds']) for c in pm_v1['clips'])
        t0_mlm = time.perf_counter()
        for i, pc in enumerate(pm_v1['clips']):
            aux_txt = aux_turbo['clips'][i]['transcription']
            res_mlm = mlm_corrector.correct(pc['transcription'], auxiliary_text=aux_txt)
            mlm_clips.append({
                **pc,
                'transcription': res_mlm['corrected_text'],
                'correction_edits': res_mlm['edits'],
            })
        mlm_cpu_s = time.perf_counter() - t0_mlm
        mlm_total_rtf = round(pm_v1['mean_rtf'] + aux_turbo['mean_rtf'] + (mlm_cpu_s / max(1.0, total_audio_s)), 6)
        results.append(score_variant_clips(
            'phowhisper_medium_plus_turbo_vad_slide_mlm',
            'PhoWhisper-medium + Whisper-turbo (VAD) + Slide Fusion + Offline XLM-RoBERTa MLM',
            '5_offline_mlm_reranker',
            mlm_clips, clips_by_id, args.pilot_dir, eval_domain_terms,
            baseline_clips_hyp=pm_v1['clips'],
            meta={
                'model_id': 'PhoWhisper-medium + Whisper-turbo-VAD + XLM-RoBERTa-MLM (Offline)',
                'mean_rtf': mlm_total_rtf,
                'mlm_cpu_seconds': round(mlm_cpu_s, 3),
                'mlm_identity': mlm_scorer.identity,
                'peak_vram_mb': max(pm_v1.get('peak_vram_mb') or 0, aux_turbo.get('peak_vram_mb') or 0),
            }
        ))

    out_dir = args.output_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    write_json(out_dir / 'ablation_scores.json', {
        'environment': v2_data.get('environment', {}),
        'slide_terms_strict_count': len(strict_slide_terms),
        'eval_domain_terms_count': len(eval_domain_terms),
        'reference_used_for_inference_or_correction': False,
        'variants': results,
    })

    with (out_dir / 'ablation_summary.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=[
            'stage', 'key', 'label', 'wer_canonical', 'cer_canonical', 'wwer_canonical',
            'ter_canonical', 'term_recall', 'matched_terms_count', 'substitutions', 'deletions',
            'insertions', 'total_edits', 'over_corrected_spans', 'over_correction_rate', 'mean_rtf'
        ])
        writer.writeheader()
        for r in results:
            c = r['overall_canonical']
            imp = r.get('overall_correction_impact', {})
            writer.writerow({
                'stage': r['stage'],
                'key': r['key'],
                'label': r['label'],
                'wer_canonical': c['wer'],
                'cer_canonical': c['cer'],
                'wwer_canonical': c['wwer'],
                'ter_canonical': c['ter'],
                'term_recall': c['term_recall'],
                'matched_terms_count': f"{c['matched_term_occurrences']}/{c['reference_term_occurrences']}",
                'substitutions': c['substitutions'],
                'deletions': c['deletions'],
                'insertions': c['insertions'],
                'total_edits': r.get('total_correction_edits', 0),
                'over_corrected_spans': imp.get('over_corrected_spans', ''),
                'over_correction_rate': imp.get('over_correction_rate', ''),
                'mean_rtf': r.get('mean_rtf', ''),
            })

    summary_print = []
    for r in results:
        c = r['overall_canonical']
        imp = r.get('overall_correction_impact', {})
        summary_print.append({
            'key': r['key'],
            'WER': f"{c['wer']*100:.2f}%",
            'CER': f"{c['cer']*100:.2f}%",
            'WWER': f"{c['wwer']*100:.2f}%",
            'TER': f"{c['ter']*100:.2f}%",
            'TermRecall': f"{c['term_recall']*100:.2f}% ({c['matched_term_occurrences']}/{c['reference_term_occurrences']})",
            'S/D/I': f"{c['substitutions']}/{c['deletions']}/{c['insertions']}",
            'Edits': r.get('total_correction_edits', 0),
            'OverCorr': imp.get('over_corrected_spans', '-'),
            'RTF': r.get('mean_rtf'),
        })
    print(json.dumps(summary_print, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
