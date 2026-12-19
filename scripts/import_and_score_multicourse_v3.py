"""Import human-confirmed references from Annotation Studio V3 and score all 3 courses separately (Dev vs Held-out Test) + Macro/Micro."""
import argparse
import csv
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
sys.path.insert(0, str(ROOT / 'scripts'))

from app.preprocessing.storage import write_json
from app.terminology.correction import SlideContextualCorrector
from app.terminology.evaluation import (
    canonicalize_reference_text,
    canonicalize_spoken_math,
    measure_asr_with_terms,
    measure_correction_impact,
)
from app.terminology.mlm_reranker import MlmSlideContextualCorrector, XlmRobertaMaskedLmScorer
from score_dsa_ablation_v2 import load_strict_slide_only_terms
from score_multicourse_current import extract_filename_title_terms


COURSE_CONFIG = {
    'calculus': {
        'title': 'Giải tích 1 (Calculus)',
        'weighted_dir': ROOT / 'artifacts' / 'preprocessing' / 'calculus-weighted-terminology',
        'preproc_dir': ROOT / 'artifacts' / 'preprocessing' / 'calculus',
        'extra_eval_terms': {
            'đạo hàm': 2.0, 'hằng số': 1.8, 'hàm mũ': 1.8, 'đa thức': 1.6,
            'quy tắc': 1.4, 'thương': 1.4, 'tích': 1.4, 'tổng': 1.3, 'hiệu': 1.3,
            'vi phân': 1.8, 'tiếp tuyến': 1.6, 'hàm hợp': 1.8, 'lôgarit': 1.6, 'len': 1.5,
            'arctan': 2.0, 'arcsin': 2.0, 'arccos': 2.0, 'arcotan': 1.8, 'sin': 1.5, 'cos': 1.5, 'tan': 1.5,
            'căn bậc hai': 1.8, 'hàm ngược': 1.8, 'triệt tiêu': 1.5, 'biến': 1.4,
            'quotient rule': 2.0, 'product rule': 2.0, 'power rule': 2.0,
        },
    },
    'dsa': {
        'title': 'Cấu trúc dữ liệu & Giải thuật (DSA)',
        'weighted_dir': ROOT / 'artifacts' / 'preprocessing' / 'dsa-weighted-terminology',
        'preproc_dir': ROOT / 'artifacts' / 'preprocessing' / 'dsa',
        'extra_eval_terms': {
            'insertion sort': 2.0, 'merge sort': 2.0, 'quick sort': 2.0, 'selection sort': 2.0,
            'in-place': 1.8, 'partially sorted': 1.8, 'symmetric order': 1.8,
            'binary search tree': 2.0, 'cây tìm kiếm nhị phân': 2.0, 'cây nhị phân': 1.8, 'nút nhị phân': 1.8,
            'danh sách liên kết': 1.8, 'phân hoạch': 1.8, 'độ phức tạp': 1.8, 'tối ưu': 1.5,
            'đệ quy': 1.8, 'tuyến tính': 1.6, 'mảng phụ': 1.6, 'sắp xếp': 1.6, 'n log n': 1.8,
            'key value': 2.0, 'null': 1.6, 'count': 1.5, 'nút con': 1.5, 'nút cha': 1.5,
            'floor': 1.5, 'ceiling': 1.5, 'select': 1.5, 'rank': 1.5, 'min': 1.4, 'max': 1.4,
            'node': 1.4, 'nút': 1.4, 'link': 1.4, 'key': 1.4, 'value': 1.4, 'insert': 1.5, 'reset': 1.5, 'tricky': 1.4,
        },
    },
    'linear_algebra': {
        'title': 'Đại số tuyến tính (Linear Algebra)',
        'weighted_dir': ROOT / 'artifacts' / 'preprocessing' / 'linear-algebra-weighted-terminology',
        'preproc_dir': ROOT / 'artifacts' / 'preprocessing' / 'linear-algebra',
        'extra_eval_terms': {
            'ma trận': 2.0, 'ma trận chuyển vị': 2.0, 'ma trận vuông': 2.0, 'định thức': 2.0,
            'hạng': 1.6, 'hạng của ma trận': 2.0, 'ma trận nghịch đảo': 2.0, 'khả nghịch': 1.8,
            'hệ phương trình tuyến tính': 2.0, 'phương trình tuyến tính': 1.8, 'nghiệm duy nhất': 1.8,
            'hệ cramer': 2.0, 'cramer': 2.0, 'không gian vector': 2.0, 'không gian véc tơ': 2.0,
            'độc lập tuyến tính': 2.0, 'phụ thuộc tuyến tính': 2.0, 'cơ sở': 1.6, 'số chiều': 1.6,
            'ánh xạ tuyến tính': 2.0, 'tuyến tính': 1.8, 'trị riêng': 2.0, 'vector riêng': 2.0, 'vector': 1.8,
            'số phức': 1.8, 'phần thực': 1.6, 'phần ảo': 1.6, 'lượng giác': 1.6, 'chính tắc': 1.6,
            'phép khử gauss': 2.0, 'bậc thang': 1.8, 'chuyển vị': 1.8, 'lambda': 1.8, 'tọa độ': 1.6, 'tung độ': 1.6,
        },
    },
}


def import_exported_json(exported_json: Path, bench_dir: Path) -> int:
    data = json.loads(exported_json.read_text(encoding='utf-8'))
    manifest_path = bench_dir / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    by_code = {c['clip_code']: c for c in manifest['clips']}

    confirmed_count = 0
    for item in data.get('clips', []):
        code = item['clip_code']
        if code not in by_code:
            continue
        txt = (item.get('reference_text') or '').strip()
        is_conf = bool(item.get('confirmed')) and bool(txt)
        if txt:
            (bench_dir / by_code[code]['reference_file']).write_text(txt + '\n', encoding='utf-8')
        by_code[code]['reference_status'] = 'confirmed' if is_conf else 'pending'
        by_code[code]['notes'] = item.get('notes', '')
        if is_conf:
            confirmed_count += 1

    write_json(manifest_path, manifest)
    return confirmed_count


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--import-json', type=Path, help='Optional multicourse_references_v3.json from Annotation Studio')
    parser.add_argument('--bench-dir', type=Path, default=ROOT / 'artifacts' / 'benchmark-v3')
    parser.add_argument('--mlm-checkpoint', type=Path, default=ROOT / 'artifacts' / 'models' / 'xlm-roberta-base')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'artifacts' / 'benchmark-v3' / 'scores')
    args = parser.parse_args(argv)

    if args.import_json and args.import_json.is_file():
        n_conf = import_exported_json(args.import_json, args.bench_dir)
        print(f'Imported {n_conf} confirmed clip references into {args.bench_dir}')

    manifest = json.loads((args.bench_dir / 'manifest.json').read_text(encoding='utf-8'))
    kaggle_json = args.bench_dir / 'kaggle-output' / 'multicourse_stt_v3' / 'multicourse_v3_results.json'
    if not kaggle_json.is_file():
        raise FileNotFoundError(f'Missing Kaggle output: {kaggle_json}')
    kdata = json.loads(kaggle_json.read_text(encoding='utf-8'))
    if kdata.get('reference_used_for_inference'):
        raise ValueError('Refusing to score non-blind inference')

    mlm_scorer = None
    if (args.mlm_checkpoint / 'checkpoint-manifest.json').is_file():
        os.environ.setdefault('HF_HUB_OFFLINE', '1')
        os.environ.setdefault('TRANSFORMERS_OFFLINE', '1')
        mlm_scorer = XlmRobertaMaskedLmScorer(args.mlm_checkpoint, device='cpu')

    # Build per-course SlideContextualCorrector & MlmSlideContextualCorrector (strictly from each course's own PDFs!)
    correctors = {}
    mlm_correctors = {}
    eval_terms_by_course = {}
    for course_key, cfg in COURSE_CONFIG.items():
        strict_terms = load_strict_slide_only_terms(cfg['weighted_dir'], cfg['preproc_dir'])
        strict_terms.update(extract_filename_title_terms(cfg['preproc_dir']))
        correctors[course_key] = SlideContextualCorrector(strict_terms)
        if mlm_scorer is not None:
            mlm_correctors[course_key] = MlmSlideContextualCorrector(strict_terms, mlm_scorer)
        ev: dict[str, float] = {}
        rankings_path = cfg['weighted_dir'] / 'rankings_by_method.json'
        if rankings_path.is_file():
            rdata = json.loads(rankings_path.read_text(encoding='utf-8'))
            for method in ('weighted_keybert', 'weighted_bm25', 'weighted_tfidf', 'weighted_hybrid'):
                for row in rdata.get(method, [])[:100]:
                    if not row.get('noise_category'):
                        ev[row['term']] = max(ev.get(row['term'], 0.0), float(row.get('total_weight', 1.0)))
        for k, v in cfg['extra_eval_terms'].items():
            ev[k] = max(ev.get(k, 0.0), v)
        eval_terms_by_course[course_key] = ev

    models_map = {m['key']: m for m in kdata['models'] if m.get('status') == 'succeeded'}

    # Add Slide-Weighted Fusion & Offline XLM-RoBERTa MLM variants per clip using ONLY that clip's course Slide vocabulary!
    if 'phowhisper_medium_vad' in models_map and 'whisper_turbo_vad' in models_map:
        pm = models_map['phowhisper_medium_vad']
        tb = models_map['whisper_turbo_vad']
        pm_by_code = {c['clip_code']: c for c in pm['clips']}
        tb_by_code = {c['clip_code']: c for c in tb['clips']}
        fused_clips = []
        mlm_clips = []
        tb_fused_clips = []
        tb_mlm_clips = []
        t0_mlm = time.perf_counter()
        tot_dur = 0.0
        for pc in pm['clips']:
            code = pc['clip_code']
            course = pc['course']
            tc = tb_by_code[code]
            aux_txt = tc['transcription']
            cor_res = correctors[course].correct(pc['transcription'], auxiliary_text=aux_txt)
            fused_clips.append({
                **pc,
                'transcription': cor_res['corrected_text'],
                'correction_edits': cor_res['edits'],
            })
            tb_cor_res = correctors[course].correct(tc['transcription'], auxiliary_text=pc['transcription'])
            tb_fused_clips.append({
                **tc,
                'transcription': tb_cor_res['corrected_text'],
                'correction_edits': tb_cor_res['edits'],
            })
            if course in mlm_correctors:
                tot_dur += float(pc.get('duration_seconds') or 27.0)
                mlm_res = mlm_correctors[course].correct(pc['transcription'], auxiliary_text=aux_txt)
                mlm_clips.append({
                    **pc,
                    'transcription': mlm_res['corrected_text'],
                    'correction_edits': mlm_res['edits'],
                })
                tb_mlm_res = mlm_correctors[course].correct(tc['transcription'], auxiliary_text=pc['transcription'])
                tb_mlm_clips.append({
                    **tc,
                    'transcription': tb_mlm_res['corrected_text'],
                    'correction_edits': tb_mlm_res['edits'],
                })
        mlm_s = time.perf_counter() - t0_mlm
        mlm_rtf_each = (mlm_s / 2.0) / max(1.0, tot_dur)
        models_map['slide_weighted_fusion_v3'] = {
            'key': 'slide_weighted_fusion_v3',
            'model_id': 'PhoWhisper-medium + Whisper-turbo (Course-Slide Fusion)',
            'mean_rtf': round(pm['mean_rtf'] + tb['mean_rtf'], 6),
            'clips': fused_clips,
        }
        models_map['turbo_slide_fusion_v3'] = {
            'key': 'turbo_slide_fusion_v3',
            'model_id': 'Whisper-turbo + PhoWhisper-medium (Course-Slide Fusion)',
            'mean_rtf': round(pm['mean_rtf'] + tb['mean_rtf'], 6),
            'clips': tb_fused_clips,
        }
        if mlm_clips:
            models_map['slide_weighted_mlm_fusion_v3'] = {
                'key': 'slide_weighted_mlm_fusion_v3',
                'model_id': 'PhoWhisper-medium + Whisper-turbo + Slide Fusion + Offline XLM-RoBERTa MLM',
                'mean_rtf': round(pm['mean_rtf'] + tb['mean_rtf'] + mlm_rtf_each, 6),
                'clips': mlm_clips,
            }
            models_map['turbo_slide_mlm_fusion_v3'] = {
                'key': 'turbo_slide_mlm_fusion_v3',
                'model_id': 'Whisper-turbo + PhoWhisper-medium + Slide Fusion + Offline XLM-RoBERTa MLM',
                'mean_rtf': round(pm['mean_rtf'] + tb['mean_rtf'] + mlm_rtf_each, 6),
                'clips': tb_mlm_clips,
            }

    # Score ONLY confirmed clips, grouped by (course, split) and per-course overall + macro/micro
    ready_codes = set()
    raw_ref_by_code = {}
    meta_by_code = {}
    for c in manifest['clips']:
        txt = (args.bench_dir / c['reference_file']).read_text(encoding='utf-8-sig').strip()
        if txt and c.get('reference_status') == 'confirmed':
            ready_codes.add(c['clip_code'])
            raw_ref_by_code[c['clip_code']] = txt
            meta_by_code[c['clip_code']] = c

    if not ready_codes:
        print('No confirmed references in benchmark-v3 yet. Open ANNOTATION_STUDIO.html to confirm clips.')
        return

    pm_raw_by_code = {
        c['clip_code']: c['transcription']
        for c in models_map.get('phowhisper_medium_vad', {}).get('clips', [])
    }
    tb_raw_by_code = {
        c['clip_code']: c['transcription']
        for c in models_map.get('whisper_turbo_vad', {}).get('clips', [])
    }

    report_models = {}
    for mkey, mdata in models_map.items():
        by_course_split: dict[tuple[str, str], tuple[list[str], list[str]]] = {}
        by_course_all: dict[str, tuple[list[str], list[str]]] = {}
        per_clip_records = []
        total_edits = 0
        for clip_out in mdata['clips']:
            code = clip_out['clip_code']
            if code not in ready_codes:
                continue
            course = clip_out['course']
            split = clip_out['split']
            raw_ref = raw_ref_by_code[code]
            hyp = clip_out['transcription']
            edits = clip_out.get('correction_edits', [])
            total_edits += len(edits)

            by_course_split.setdefault((course, split), ([], []))
            by_course_split[(course, split)][0].append(raw_ref)
            by_course_split[(course, split)][1].append(hyp)
            by_course_all.setdefault(course, ([], []))
            by_course_all[course][0].append(raw_ref)
            by_course_all[course][1].append(hyp)

            per_clip_records.append({
                'clip_code': code,
                'course': course,
                'split': split,
                'duration_seconds': meta_by_code[code].get('duration_seconds'),
                'notes': meta_by_code[code].get('notes', ''),
                'reference_literal': raw_ref,
                'reference_canonical': canonicalize_spoken_math(canonicalize_reference_text(raw_ref)),
                'transcription': hyp,
                'correction_edits': edits,
                'scores_literal': measure_asr_with_terms(raw_ref, hyp, eval_terms_by_course[course], academic_normalize=False),
                'scores_canonical': measure_asr_with_terms(raw_ref, hyp, eval_terms_by_course[course], academic_normalize=True),
            })

        course_scores = {}
        tot_tok_can = 0
        tot_err_can = 0
        for course, (refs, hyps) in by_course_all.items():
            sc_lit = measure_asr_with_terms(' '.join(refs), ' '.join(hyps), eval_terms_by_course[course], academic_normalize=False)
            sc_can = measure_asr_with_terms(' '.join(refs), ' '.join(hyps), eval_terms_by_course[course], academic_normalize=True)
            tot_tok_can += sc_can['reference_tokens']
            tot_err_can += sc_can['substitutions'] + sc_can['deletions'] + sc_can['insertions']
            course_entry = {
                'all': sc_can,
                'all_literal': sc_lit,
                'splits': {},
            }
            if mkey in ('slide_weighted_fusion_v3', 'slide_weighted_mlm_fusion_v3', 'turbo_slide_fusion_v3', 'turbo_slide_mlm_fusion_v3'):
                raw_lookup = tb_raw_by_code if mkey.startswith('turbo_') else pm_raw_by_code
                base_hyps = [raw_lookup[c['clip_code']] for c in mdata['clips'] if c['clip_code'] in ready_codes and c['course'] == course]
                can_refs_str = ' '.join(canonicalize_spoken_math(canonicalize_reference_text(r)) for r in refs)
                can_base_str = ' '.join(canonicalize_spoken_math(b) for b in base_hyps)
                can_hyp_str = ' '.join(canonicalize_spoken_math(h) for h in hyps)
                course_entry['correction_impact'] = measure_correction_impact(
                    can_refs_str, can_base_str, can_hyp_str, eval_terms_by_course[course]
                )
            for sp in ('dev', 'test'):
                if (course, sp) in by_course_split:
                    r_sp, h_sp = by_course_split[(course, sp)]
                    course_entry['splits'][sp] = {
                        'canonical': measure_asr_with_terms(' '.join(r_sp), ' '.join(h_sp), eval_terms_by_course[course], academic_normalize=True),
                        'literal': measure_asr_with_terms(' '.join(r_sp), ' '.join(h_sp), eval_terms_by_course[course], academic_normalize=False),
                    }
            course_scores[course] = course_entry

        if course_scores:
            macro_wer = sum(v['all']['wer'] for v in course_scores.values()) / len(course_scores)
            macro_wwer = sum(v['all']['wwer'] for v in course_scores.values()) / len(course_scores)
            macro_ter = sum(v['all']['ter'] for v in course_scores.values()) / len(course_scores)
            macro_lit_wer = sum(v['all_literal']['wer'] for v in course_scores.values()) / len(course_scores)
            test_courses = [v['splits']['test']['canonical'] for v in course_scores.values() if 'test' in v['splits']]
            test_macro_wer = sum(x['wer'] for x in test_courses) / len(test_courses) if test_courses else 0.0
            test_macro_wwer = sum(x['wwer'] for x in test_courses) / len(test_courses) if test_courses else 0.0
            test_macro_ter = sum(x['ter'] for x in test_courses) / len(test_courses) if test_courses else 0.0
            micro_wer = tot_err_can / max(1, tot_tok_can)
        else:
            macro_wer = macro_wwer = macro_ter = macro_lit_wer = test_macro_wer = test_macro_wwer = test_macro_ter = micro_wer = 0.0

        report_models[mkey] = {
            'model_id': mdata['model_id'],
            'mean_rtf': mdata.get('mean_rtf'),
            'total_edits': total_edits,
            'courses': course_scores,
            'macro_average': {
                'wer': round(macro_wer, 6),
                'wer_literal': round(macro_lit_wer, 6),
                'wwer': round(macro_wwer, 6),
                'ter': round(macro_ter, 6),
                'micro_wer': round(micro_wer, 6),
            },
            'heldout_test_macro_average': {
                'wer': round(test_macro_wer, 6),
                'wwer': round(test_macro_wwer, 6),
                'ter': round(test_macro_ter, 6),
            },
            'clips': per_clip_records,
        }

    args.output_dir.mkdir(parents=True, exist_ok=True)
    write_json(args.output_dir / 'multicourse_scores.json', {
        'confirmed_clips_count': len(ready_codes),
        'total_audio_seconds': round(sum(float(meta_by_code[c].get('duration_seconds') or 0.0) for c in ready_codes), 2),
        'reference_used_for_inference_or_correction': False,
        'models': report_models,
    })
    print(json.dumps({
        k: {
            'macro_all': v['macro_average'],
            'macro_heldout_test': v['heldout_test_macro_average'],
            'per_course_canonical': {
                ck: {'wer': cv['all']['wer'], 'wwer': cv['all']['wwer'], 'ter': cv['all']['ter'], 'lit_wer': cv['all_literal']['wer']}
                for ck, cv in v['courses'].items()
            },
            'per_course_heldout_test': {
                ck: {'wer': cv['splits']['test']['canonical']['wer'], 'wwer': cv['splits']['test']['canonical']['wwer'], 'ter': cv['splits']['test']['canonical']['ter']}
                for ck, cv in v['courses'].items() if 'test' in cv['splits']
            },
        }
        for k, v in report_models.items()
    }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
