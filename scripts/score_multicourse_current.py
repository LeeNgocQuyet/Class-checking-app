"""Refresh Linear Algebra watermark-filtered rankings and score both Calculus (31s) and DSA (360s) separately + Macro/Micro."""
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
sys.path.insert(0, str(ROOT / 'scripts'))

from app.checkpoints import fingerprint
from app.preprocessing.corpus import read_batch, read_document
from app.preprocessing.services import normalize_text
from app.preprocessing.storage import ResultStore, write_json
from app.terminology.correction import SlideContextualCorrector
from app.terminology.evaluation import compute_ranking_metrics_at_k, measure_asr_with_terms, measure_correction_impact
from app.terminology.infrastructure import TfidfBaseline
from app.terminology.mlm_reranker import MlmSlideContextualCorrector, XlmRobertaMaskedLmScorer
from app.terminology.text import TOKEN_RE, normalize_for_terms, observed_acronyms, valid_term
from app.terminology.weighting import Bm25Ranker, DISCOURSE_WORDS, apply_weights_to_scores, compute_term_weights
from score_dsa_ablation_v2 import load_strict_slide_only_terms, main as run_dsa_ablation


def extract_filename_title_terms(preproc_root: Path) -> dict[str, float]:
    """Extract clean 2-4 word academic terms from uploaded PDF filenames (100% document metadata, 0% audio reference)."""
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
    from app.terminology.text import VI_STOPWORDS
    stopwords = set(ENGLISH_STOP_WORDS) | VI_STOPWORDS | DISCOURSE_WORDS | {'chiii', 'bg', 'ppt', 'pdf', 'p1', 'p2', 'tính', 'quy', 'tắc'}
    terms = {}
    if not preproc_root.is_dir():
        return terms
    pointer = 'reviewed-latest.json' if (preproc_root / 'reviewed-latest.json').is_file() else 'latest.json'
    _, batch = read_batch(preproc_root.resolve(), pointer=pointer)
    for entry in batch['entries']:
        src = entry.get('result', {}).get('source', {})
        fname = src.get('file', '')
        if not fname.lower().endswith('.pdf'):
            continue
        stem = Path(fname).stem.replace('.ppt', ' ').replace('_', ' ')
        norm = normalize_for_terms(stem)
        toks = [t for t in TOKEN_RE.findall(norm) if not any(ch.isdigit() for ch in t)]
        for w in range(2, 5):
            for i in range(len(toks) - w + 1):
                sub = toks[i:i + w]
                if any(p in stopwords for p in (sub[0], sub[-1])) or all(p in stopwords for p in sub):
                    continue
                phrase = ' '.join(sub)
                if valid_term(phrase, stopwords, set()):
                    terms[phrase] = 1.65
    return terms


def fast_refresh_linear_algebra_weights():
    la_pre = ROOT / 'artifacts' / 'preprocessing' / 'linear-algebra'
    la_out = ROOT / 'artifacts' / 'preprocessing' / 'linear-algebra-weighted-terminology'
    store = ResultStore(la_pre.resolve())
    _, batch = read_batch(la_pre.resolve())
    units, texts, positions, seen_req = [], [], {}, set()
    for entry in batch['entries']:
        key = entry['request_key']
        if 'units_file' not in entry.get('result', {}) or key in seen_req:
            continue
        seen_req.add(key)
        _, document, doc_units = read_document(store, key)
        for u in doc_units:
            if not u['eligible_for_terminology'] or not u['text'].strip() or u['quality_issues'] or not normalize_for_terms(u['text']).strip():
                continue
            dg = fingerprint({'text': normalize_text(u['text'])})
            if dg not in positions:
                positions[dg] = len(texts)
                texts.append(u['text'])
            units.append({'request_key': key, 'source': document['source'], 'unit': u, 'score_index': positions[dg]})

    tfidf = TfidfBaseline()
    candidates, tfidf_scores = tfidf.prepare(texts)
    bm25_scores, _ = Bm25Ranker().rank(texts, candidates)
    term_weights = compute_term_weights(units, candidates, acronyms=observed_acronyms(texts))

    w_tfidf = apply_weights_to_scores(tfidf_scores, term_weights)
    w_bm25 = apply_weights_to_scores(bm25_scores, term_weights)

    def agg(scores, top_k=150):
        items = [{'term': r.term, 'score': round(float(sum(sorted(r.unit_scores.values(), reverse=True)[:5])), 6),
                  'scoring_units_with_term': len(r.unit_scores)} for r in scores if r.unit_scores]
        items.sort(key=lambda r: (-r['score'], -r['scoring_units_with_term'], r['term']))
        return items[:top_k]

    prev_rankings = json.loads((la_out / 'rankings_by_method.json').read_text(encoding='utf-8'))
    prev_summary = json.loads((la_out / 'evaluation_summary.json').read_text(encoding='utf-8'))

    # Re-weight existing KeyBERT top items + full TF-IDF/BM25 for clean hybrid top-150
    kb_raw_items = prev_rankings['keybert']
    w_kb_map = {}
    for item in prev_rankings['weighted_keybert'] + kb_raw_items:
        t = item['term']
        # Recover unweighted score from previous total_weight if needed
        old_w = item.get('total_weight', 1.0) or 1.0
        raw_s = item['score'] / old_w if t not in {x['term'] for x in kb_raw_items} else next(x['score'] for x in kb_raw_items if x['term'] == t)
        w_kb_map[t] = (raw_s * term_weights[t].total_weight, item.get('scoring_units_with_term', 1))

    full_wt = agg(w_tfidf, len(candidates))
    full_wb = agg(w_bm25, len(candidates))
    rrf = {}
    ucounts = {}
    for rlist in (full_wt, full_wb):
        for r_idx, row in enumerate(rlist, 1):
            t = row['term']
            rrf[t] = rrf.get(t, 0.0) + (term_weights[t].total_weight / (40.0 + r_idx))
            ucounts[t] = max(ucounts.get(t, 0), row['scoring_units_with_term'])
    w_kb_sorted = sorted(w_kb_map.items(), key=lambda x: -x[1][0])
    for r_idx, (t, (sc, uc)) in enumerate(w_kb_sorted, 1):
        rrf[t] = rrf.get(t, 0.0) + (term_weights[t].total_weight / (40.0 + r_idx))
        ucounts[t] = max(ucounts.get(t, 0), uc)

    prev_rankings['weighted_tfidf'] = full_wt[:150]
    prev_rankings['weighted_bm25'] = full_wb[:150]
    prev_rankings['weighted_keybert'] = [
        {'term': t, 'score': round(sc, 6), 'scoring_units_with_term': uc}
        for t, (sc, uc) in w_kb_sorted if term_weights[t].noise_category is None
    ][:150]
    prev_rankings['weighted_hybrid'] = sorted(
        [{'term': t, 'score': round(sc, 6), 'scoring_units_with_term': ucounts[t]} for t, sc in rrf.items()],
        key=lambda r: (-r['score'], -r['scoring_units_with_term'], r['term'])
    )[:150]

    for mname, items in prev_rankings.items():
        tlist = [r['term'] for r in items]
        prev_summary['metrics'][mname] = compute_ranking_metrics_at_k(tlist, term_weights, {}, k_values=[10, 30, 50, 100, 150])
        for idx, row in enumerate(items, 1):
            w = term_weights[row['term']]
            row.update({
                'rank': idx,
                'total_weight': w.total_weight,
                'zone_weight': w.zone_weight,
                'intraline_ratio': w.intraline_ratio,
                'in_title_or_heading': w.in_title_or_heading,
                'in_bilingual_def': w.in_bilingual_def,
                'noise_category': w.noise_category,
                'spoken_relevance': 0.0,
            })

    write_json(la_out / 'rankings_by_method.json', prev_rankings)
    write_json(la_out / 'evaluation_summary.json', prev_summary)


def score_calculus_31s(mlm_scorer: XlmRobertaMaskedLmScorer | None = None) -> dict:
    ref_spoken = (ROOT / 'data' / 'references' / 'lecture_demo_00_31.spoken.txt').read_text(encoding='utf-8').strip()
    ref31 = json.loads((ROOT / 'artifacts' / 'kaggle-demo' / 'reference31-final-scores' / 'scores.json').read_text(encoding='utf-8'))
    med31 = json.loads((ROOT / 'artifacts' / 'kaggle-demo' / 'medium31-scores' / 'scores.json').read_text(encoding='utf-8'))

    base_var = next(v for v in ref31['variants'] if v['name'] == 'B_pipeline25_vi')
    turbo_var = next(v for v in ref31['variants'] if v['name'] == 'D_whisper_turbo25_vi_greedy')
    med_var = next(v for v in med31['variants'] if v['name'] == 'H_medium25_vi')

    # Strictly document-derived terms for Calculus (PDF body + PDF titles, 0% audio reference!)
    calc_slide_terms = load_strict_slide_only_terms(
        ROOT / 'artifacts' / 'preprocessing' / 'calculus-weighted-terminology',
        ROOT / 'artifacts' / 'preprocessing' / 'calculus',
    )
    calc_slide_terms.update(extract_filename_title_terms(ROOT / 'artifacts' / 'preprocessing' / 'calculus'))
    corrector = SlideContextualCorrector(calc_slide_terms)

    eval_terms = {
        **calc_slide_terms,
        'đạo hàm': 2.0, 'hằng số': 1.8, 'hàm mũ': 1.8, 'giữ nguyên': 1.3, 'bình': 1.3, 'mũ': 1.5, 'len': 1.5,
    }

    fused_res = corrector.correct(med_var['transcription'], auxiliary_text=turbo_var['transcription'])
    impact = measure_correction_impact(ref_spoken, med_var['transcription'], fused_res['corrected_text'], eval_terms)

    calc_models = [
        {
            'key': 'phowhisper_base',
            'label': 'PhoWhisper-base (Baseline)',
            'rtf': round(base_var['rtf'], 4),
            'transcription': base_var['transcription'],
            'edits': [],
            'scores': measure_asr_with_terms(ref_spoken, base_var['transcription'], eval_terms),
        },
        {
            'key': 'whisper_large_v3_turbo',
            'label': 'Whisper-large-v3-turbo (Baseline)',
            'rtf': round(turbo_var['rtf'], 4),
            'transcription': turbo_var['transcription'],
            'edits': [],
            'scores': measure_asr_with_terms(ref_spoken, turbo_var['transcription'], eval_terms),
        },
        {
            'key': 'phowhisper_medium',
            'label': 'PhoWhisper-medium (Baseline)',
            'rtf': round(med_var['rtf'], 4),
            'transcription': med_var['transcription'],
            'edits': [],
            'scores': measure_asr_with_terms(ref_spoken, med_var['transcription'], eval_terms),
        },
        {
            'key': 'slide_weighted_fusion',
            'label': 'PhoWhisper-medium + Whisper-turbo + Slide Fusion',
            'rtf': round(med_var['rtf'] + turbo_var['rtf'], 4),
            'transcription': fused_res['corrected_text'],
            'edits': fused_res['edits'],
            'scores': impact['after'],
            'over_corrected_spans': impact['over_corrected_spans'],
        },
    ]

    if mlm_scorer is not None:
        mlm_cor = MlmSlideContextualCorrector(calc_slide_terms, mlm_scorer)
        t0 = time.perf_counter()
        mlm_res = mlm_cor.correct(med_var['transcription'], auxiliary_text=turbo_var['transcription'])
        mlm_rtf = (time.perf_counter() - t0) / 31.0
        mlm_imp = measure_correction_impact(ref_spoken, med_var['transcription'], mlm_res['corrected_text'], eval_terms)
        calc_models.append({
            'key': 'slide_weighted_mlm_fusion',
            'label': 'PhoWhisper-medium + Whisper-turbo + Slide Fusion + Offline XLM-RoBERTa MLM (Đề xuất)',
            'rtf': round(med_var['rtf'] + turbo_var['rtf'] + mlm_rtf, 4),
            'transcription': mlm_res['corrected_text'],
            'edits': mlm_res['edits'],
            'scores': mlm_imp['after'],
            'over_corrected_spans': mlm_imp['over_corrected_spans'],
        })

    return {
        'audio_seconds': 31.0,
        'reference_tokens': calc_models[0]['scores']['reference_tokens'],
        'reference_spoken': ref_spoken,
        'models': calc_models,
    }


def main():
    fast_refresh_linear_algebra_weights()
    mlm_ckpt = ROOT / 'artifacts' / 'models' / 'xlm-roberta-base'
    mlm_scorer = None
    if (mlm_ckpt / 'checkpoint-manifest.json').is_file():
        os.environ.setdefault('HF_HUB_OFFLINE', '1')
        os.environ.setdefault('TRANSFORMERS_OFFLINE', '1')
        mlm_scorer = XlmRobertaMaskedLmScorer(mlm_ckpt, device='cpu')

    # Re-run DSA ablation with Stage 4 SlideContextualCorrector + Stage 5 Offline XLM-RoBERTa MLM
    run_dsa_ablation([], mlm_scorer=mlm_scorer)
    calc_report = score_calculus_31s(mlm_scorer=mlm_scorer)

    dsa_ablation = json.loads((ROOT / 'artifacts' / 'stt-pilot' / 'dsa-v2-ablation-scores' / 'ablation_scores.json').read_text(encoding='utf-8'))
    dsa_by_key = {v['key']: v for v in dsa_ablation['variants']}

    # Compute Macro & Micro averages across Calculus (31s, 133 tok) and DSA (360s, 1020 tok)
    pairings = [
        ('phowhisper_base', 'phowhisper_base', 'PhoWhisper-base (Baseline)'),
        ('whisper_large_v3_turbo', 'whisper_large_v3_turbo', 'Whisper-large-v3-turbo (Baseline)'),
        ('phowhisper_medium', 'phowhisper_medium', 'PhoWhisper-medium (Baseline)'),
        ('slide_weighted_fusion', 'phowhisper_medium_plus_turbo_vad_slide_fusion', 'Giai đoạn 4: Hợp nhất theo Trọng số Slide (Dual-ASR + Phonetic)'),
    ]
    if 'phowhisper_medium_plus_turbo_vad_slide_mlm' in dsa_by_key:
        pairings.append((
            'slide_weighted_mlm_fusion',
            'phowhisper_medium_plus_turbo_vad_slide_mlm',
            'Giai đoạn 5: Hợp nhất Slide + Offline XLM-RoBERTa MLM (Đề xuất)',
        ))
    calc_by_key = {m['key']: m for m in calc_report['models']}
    cross_course_summary = []
    for ck, dk, label in pairings:
        cs = calc_by_key[ck]['scores']
        ds = dsa_by_key[dk]['overall_canonical']
        macro_wer = round((cs['wer'] + ds['wer']) / 2, 6)
        macro_wwer = round((cs['wwer'] + ds['wwer']) / 2, 6)
        macro_ter = round((cs['ter'] + ds['ter']) / 2, 6)
        # Token-weighted micro WER
        tot_tok = cs['reference_tokens'] + ds['reference_tokens']
        tot_err = (cs['substitutions'] + cs['deletions'] + cs['insertions']) + (ds['substitutions'] + ds['deletions'] + ds['insertions'])
        micro_wer = round(tot_err / tot_tok, 6)
        cross_course_summary.append({
            'label': label,
            'calculus_wer': cs['wer'],
            'calculus_wwer': cs['wwer'],
            'calculus_ter': cs['ter'],
            'dsa_wer': ds['wer'],
            'dsa_wwer': ds['wwer'],
            'dsa_ter': ds['ter'],
            'macro_wer': macro_wer,
            'macro_wwer': macro_wwer,
            'macro_ter': macro_ter,
            'micro_wer': micro_wer,
        })

    out_path = ROOT / 'artifacts' / 'benchmark-v3' / 'cross_course_report_data.json'
    write_json(out_path, {
        'calculus_31s': calc_report,
        'cross_course_summary': cross_course_summary,
    })
    print('\n=== CROSS-COURSE SUMMARY (SEPARATE + MACRO/MICRO) ===')
    print(json.dumps(cross_course_summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
