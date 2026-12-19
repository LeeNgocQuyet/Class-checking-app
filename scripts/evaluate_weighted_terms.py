"""Evaluate unweighted vs slide-weighted terminology extraction across TF-IDF, BM25, and KeyBERT."""
import argparse
import csv
import html
import json
import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.checkpoints import fingerprint
from app.preprocessing.corpus import read_batch, read_document
from app.preprocessing.review import spreadsheet_text
from app.preprocessing.services import normalize_text
from app.preprocessing.storage import ResultStore, write_json
from app.terminology.evaluation import compute_ranking_metrics_at_k, extract_spoken_relevance
from app.terminology.infrastructure import KeyBertRanker, TfidfBaseline
from app.terminology.text import normalize_for_terms, observed_acronyms
from app.terminology.weighting import (
    Bm25Ranker,
    apply_weights_to_scores,
    compute_term_weights,
    extract_slide_bilingual_pairs,
)


def aggregate_top5(scores, candidate_set, num_texts, top_k=150):
    items = []
    for record in scores:
        if record.term not in candidate_set or not record.unit_scores:
            continue
        val = sum(sorted(record.unit_scores.values(), reverse=True)[:5])
        items.append({
            'term': record.term,
            'score': round(float(val), 6),
            'scoring_units_with_term': len(record.unit_scores),
        })
    items.sort(key=lambda r: (-r['score'], -r['scoring_units_with_term'], r['term']))
    return items[:top_k]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, help='Preprocessed root (e.g. artifacts/preprocessing/dsa)')
    parser.add_argument('--model-dir', type=Path, default=Path('artifacts/models/multilingual-minilm-e8f8c211'))
    parser.add_argument('--pilot-dir', type=Path, default=Path('artifacts/stt-pilot/dsa-v1'))
    parser.add_argument('--output-dir', type=Path, default=Path('artifacts/preprocessing/dsa-weighted-terminology'))
    parser.add_argument('--top-k', type=int, default=150)
    parser.add_argument('--reviewed', action='store_true', default=True)
    args = parser.parse_args(argv)

    import torch
    torch.set_num_threads(4)

    root = args.input.resolve()
    store = ResultStore(root)
    pointer = 'reviewed-latest.json' if args.reviewed and (root / 'reviewed-latest.json').is_file() else 'latest.json'
    batch_name, batch = read_batch(root, pointer=pointer)

    sources, units, texts, positions = [], [], [], {}
    seen_requests = set()
    for entry in batch['entries']:
        if 'units_file' not in entry.get('result', {}) or entry['request_key'] in seen_requests:
            continue
        key = entry['request_key']
        seen_requests.add(key)
        _, document, document_units = read_document(store, key)
        sources.append({'request_key': key, 'source_id': document['source_id'], 'source': document['source']})
        for unit in document_units:
            approved = unit.get('review', {}).get('approved', False)
            if (not unit['eligible_for_terminology'] or not unit['text'].strip()
                    or unit['quality_issues'] and not approved
                    or not normalize_for_terms(unit['text']).strip()):
                continue
            digest = fingerprint({'text': normalize_text(unit['text'])})
            if digest not in positions:
                positions[digest] = len(texts)
                texts.append(unit['text'])
            units.append({'request_key': key, 'source': document['source'], 'unit': unit,
                          'score_index': positions[digest]})

    started = time.perf_counter()
    tfidf = TfidfBaseline()
    candidates, tfidf_scores = tfidf.prepare(texts)
    tfidf_sec = time.perf_counter() - started

    started = time.perf_counter()
    bm25 = Bm25Ranker()
    bm25_scores, bm25_meta = bm25.rank(texts, candidates)
    bm25_sec = time.perf_counter() - started

    started = time.perf_counter()
    keybert = KeyBertRanker(args.model_dir)
    keybert_scores, kb_meta = keybert.rank(texts, candidates)
    keybert_sec = time.perf_counter() - started

    started = time.perf_counter()
    acronyms = observed_acronyms(texts)
    term_weights = compute_term_weights(units, candidates, acronyms=acronyms)
    weight_sec = time.perf_counter() - started

    w_tfidf_scores = apply_weights_to_scores(tfidf_scores, term_weights)
    w_bm25_scores = apply_weights_to_scores(bm25_scores, term_weights)
    w_keybert_scores = apply_weights_to_scores(keybert_scores, term_weights)

    candidate_set = set(candidates)
    methods_raw = {
        'tfidf': tfidf_scores,
        'bm25': bm25_scores,
        'keybert': keybert_scores,
        'weighted_tfidf': w_tfidf_scores,
        'weighted_bm25': w_bm25_scores,
        'weighted_keybert': w_keybert_scores,
    }

    ranked = {name: aggregate_top5(sc, candidate_set, len(texts), args.top_k)
              for name, sc in methods_raw.items()}

    # Slide-Weighted Reciprocal Rank Fusion (RRF) across weighted TF-IDF, BM25, and KeyBERT
    full_w_tfidf = aggregate_top5(w_tfidf_scores, candidate_set, len(texts), len(candidates))
    full_w_bm25 = aggregate_top5(w_bm25_scores, candidate_set, len(texts), len(candidates))
    full_w_keybert = aggregate_top5(w_keybert_scores, candidate_set, len(texts), len(candidates))
    rrf_scores: dict[str, float] = {}
    unit_counts_map: dict[str, int] = {}
    for rank_list in (full_w_tfidf, full_w_bm25, full_w_keybert):
        for r_idx, item in enumerate(rank_list, 1):
            t = item['term']
            w_mult = term_weights[t].total_weight
            rrf_scores[t] = rrf_scores.get(t, 0.0) + (w_mult / (40.0 + r_idx))
            unit_counts_map[t] = max(unit_counts_map.get(t, 0), item['scoring_units_with_term'])
    hybrid_items = [
        {'term': t, 'score': round(sc, 6), 'scoring_units_with_term': unit_counts_map[t]}
        for t, sc in rrf_scores.items()
    ]
    hybrid_items.sort(key=lambda r: (-r['score'], -r['scoring_units_with_term'], r['term']))
    ranked['weighted_hybrid'] = hybrid_items[:args.top_k]

    bilingual_pairs = extract_slide_bilingual_pairs(units)

    # Read pilot reference transcripts ONLY to evaluate lecture spoken term recall/NDCG
    ref_texts = []
    if args.pilot_dir.is_dir():
        for ref_file in sorted((args.pilot_dir / 'references').glob('clip-*.txt')):
            txt = ref_file.read_text(encoding='utf-8-sig').strip()
            if txt:
                ref_texts.append(txt)

    spoken_relevance = extract_spoken_relevance(ref_texts, candidates, term_weights) if ref_texts else {}

    metrics_by_method = {}
    for name, items in ranked.items():
        term_list = [row['term'] for row in items]
        metrics_by_method[name] = compute_ranking_metrics_at_k(
            term_list, term_weights, spoken_relevance, k_values=[10, 30, 50, 100, 150]
        )
        for rank_idx, row in enumerate(items, 1):
            w = term_weights[row['term']]
            row.update({
                'rank': rank_idx,
                'total_weight': w.total_weight,
                'zone_weight': w.zone_weight,
                'boundary_weight': w.boundary_weight,
                'lexical_weight': w.lexical_weight,
                'specificity_weight': w.specificity_weight,
                'cvalue_factor': w.cvalue_factor,
                'intraline_ratio': w.intraline_ratio,
                'in_title_or_heading': w.in_title_or_heading,
                'in_bilingual_def': w.in_bilingual_def,
                'noise_category': w.noise_category,
                'spoken_relevance': spoken_relevance.get(row['term'], 0.0),
            })

    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    report = {
        'batch_report': batch_name,
        'eligible_units': len(units),
        'unique_scoring_units': len(texts),
        'candidate_count': len(candidates),
        'bilingual_pairs_count': len(bilingual_pairs),
        'bilingual_pairs': bilingual_pairs,
        'spoken_relevant_candidate_count': len(spoken_relevance),
        'spoken_relevant_terms': dict(sorted(spoken_relevance.items(), key=lambda x: -x[1])),
        'runtimes_seconds': {
            'tfidf': round(tfidf_sec, 4),
            'bm25': round(bm25_sec, 4),
            'keybert': round(keybert_sec, 4),
            'weighting': round(weight_sec, 4),
        },
        'metrics': metrics_by_method,
    }
    write_json(out / 'evaluation_summary.json', report)
    write_json(out / 'rankings_by_method.json', ranked)

    # Export strictly document-derived slide context vocabulary (NO audio reference data!)
    clean_slide_terms = []
    seen_clean = set()
    for row in hybrid_items[:300]:
        w = term_weights[row['term']]
        if w.noise_category is None and w.intraline_ratio >= 0.5 and row['term'] not in seen_clean:
            seen_clean.add(row['term'])
            clean_slide_terms.append({
                'term': row['term'],
                'hybrid_score': row['score'],
                'total_weight': w.total_weight,
                'in_title_or_heading': w.in_title_or_heading,
                'in_bilingual_def': w.in_bilingual_def,
                'units_count': row['scoring_units_with_term'],
            })
    write_json(out / 'slide_context_terms.json', {
        'version': 2,
        'reference_used': False,
        'source_batch': batch_name,
        'bilingual_pairs': bilingual_pairs,
        'terms': clean_slide_terms,
    })

    with (out / 'rankings_comparison.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=[
            'method', 'rank', 'term', 'score', 'total_weight', 'zone_weight',
            'intraline_ratio', 'in_title_or_heading', 'in_bilingual_def',
            'noise_category', 'spoken_relevance'
        ])
        writer.writeheader()
        for method, items in ranked.items():
            for item in items:
                writer.writerow({
                    'method': method,
                    'rank': item['rank'],
                    'term': spreadsheet_text(item['term']),
                    'score': item['score'],
                    'total_weight': item['total_weight'],
                    'zone_weight': item['zone_weight'],
                    'intraline_ratio': item['intraline_ratio'],
                    'in_title_or_heading': item['in_title_or_heading'],
                    'in_bilingual_def': item['in_bilingual_def'],
                    'noise_category': item['noise_category'] or '',
                    'spoken_relevance': item['spoken_relevance'],
                })

    print(json.dumps({
        'output_dir': str(out),
        'candidate_count': len(candidates),
        'spoken_relevant_terms_count': len(spoken_relevance),
        'k30_summary': {m: metrics_by_method[m]['k=30'] for m in metrics_by_method},
        'k50_summary': {m: metrics_by_method[m]['k=50'] for m in metrics_by_method},
    }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
