import csv
import html
import math
from pathlib import Path
import time

from ..checkpoints import fingerprint
from ..preprocessing.corpus import read_batch, read_document
from ..preprocessing.domain import PreprocessingError
from ..preprocessing.review import spreadsheet_text
from ..preprocessing.services import normalize_text
from ..preprocessing.storage import ResultStore, write_json
from .domain import KeywordRanker
from .text import normalize_for_terms, source_tokens


class TerminologyService:
    def __init__(self, root: Path, baseline, ranker: KeywordRanker):
        self.root = root.resolve()
        self.store = ResultStore(self.root)
        self.baseline = baseline
        self.ranker = ranker

    def extract(self, top_k: int = 150, reviewed: bool = False) -> dict:
        if top_k < 1:
            raise ValueError('top_k must be positive')
        pointer = 'reviewed-latest.json' if reviewed else 'latest.json'
        batch_name, batch = read_batch(self.root, pointer=pointer)
        if reviewed:
            _, current = read_batch(self.root)
            current_keys = {entry['request_key'] for entry in current['entries'] if 'units_file' in entry.get('result', {})}
            if not set(batch['base_document_keys']).issubset(current_keys):
                raise PreprocessingError('REVIEW_STALE', 'Bản review khác phiên bản tiền xử lý hiện tại.')
        sources, units, texts, positions = [], [], [], {}
        excluded = 0
        seen_requests = set()
        for entry in batch['entries']:
            if 'units_file' not in entry.get('result', {}) or entry['request_key'] in seen_requests:
                continue
            key = entry['request_key']
            seen_requests.add(key)
            _, document, document_units = read_document(self.store, key)
            sources.append({'request_key': key, 'source_id': document['source_id'], 'source': document['source']})
            for unit in document_units:
                approved = unit.get('review', {}).get('approved', False)
                if (not unit['eligible_for_terminology'] or not unit['text'].strip()
                        or unit['quality_issues'] and not approved
                        or not normalize_for_terms(unit['text']).strip()):
                    excluded += 1
                    continue
                digest = fingerprint({'text': normalize_text(unit['text'])})
                if digest not in positions:
                    positions[digest] = len(texts)
                    texts.append(unit['text'])
                units.append({'request_key': key, 'source': document['source'], 'unit': unit,
                              'score_index': positions[digest]})
        if not texts:
            raise PreprocessingError('TERM_CORPUS_EMPTY', 'Chưa có văn bản đủ điều kiện để trích ứng viên.')
        identity = {'operation': 'terminology', 'version': 3, 'sources': sources,
                    'top_k': top_k, 'baseline': self.baseline.identity, 'ranker': self.ranker.identity,
                    'deduplication': 'exact normalized whitespace, keep every source occurrence',
                    'aggregation': 'sum of five highest unit scores, as in the baseline notebook'}

        def build(workspace):
            started = time.perf_counter()
            candidates, baseline_scores = self.baseline.prepare(texts)
            tfidf_seconds = time.perf_counter() - started
            started = time.perf_counter()
            keybert_scores, runtime = self.ranker.rank(texts, candidates)
            keybert_seconds = time.perf_counter() - started
            candidate_set = set(candidates)
            methods = {'tfidf': baseline_scores, 'keybert': keybert_scores}
            ranked, score_maps = {}, {}
            for method, scores in methods.items():
                seen_terms = set()
                items = []
                maps = {}
                for record in scores:
                    if record.term not in candidate_set or record.term in seen_terms:
                        raise PreprocessingError('TERM_RANKING_INVALID', 'Ranker trả ứng viên ngoài tập nguồn hoặc trùng.')
                    seen_terms.add(record.term)
                    if any(not isinstance(index, int) or not 0 <= index < len(texts)
                           or not math.isfinite(score) for index, score in record.unit_scores.items()):
                        raise PreprocessingError('TERM_RANKING_INVALID', 'Điểm hoặc chỉ số đơn vị nguồn không hợp lệ.')
                    if not record.unit_scores:
                        continue
                    score = sum(sorted(record.unit_scores.values(), reverse=True)[:5])
                    items.append({'term': record.term, 'score': score,
                                  'scoring_units_with_term': len(record.unit_scores)})
                    maps[record.term] = record.unit_scores
                items.sort(key=lambda row: (-row['score'], -row['scoring_units_with_term'], row['term']))
                ranked[method] = items[:top_k]
                score_maps[method] = maps
            selected = {row['term'] for items in ranked.values() for row in items}
            occurrences = {term: [] for term in selected}
            for record in units:
                unit = record['unit']
                tokens = source_tokens(unit['text'])
                for width in range(1, 5):
                    for index in range(len(tokens) - width + 1):
                        span = tokens[index:index + width]
                        term = ' '.join(token[0] for token in span)
                        if term in selected:
                            start, end = span[0][1], span[-1][2]
                            occurrences[term].append({'request_key': record['request_key'],
                                'source_id': unit['source_id'], 'unit_id': unit['id'],
                                'method': unit['method'], 'review_approved': unit.get('review', {}).get('approved', False),
                                'file': record['source']['file'], 'url': record['source'].get('url'),
                                'page': unit['page'], 'section_path': unit['section_path'],
                                'start_char': start, 'end_char': end, 'surface': unit['text'][start:end],
                                'scoring_unit': record['score_index']})
            for method, items in ranked.items():
                for rank, item in enumerate(items, 1):
                    evidence = occurrences[item['term']]
                    if not evidence:
                        raise PreprocessingError('TERM_EVIDENCE_MISSING', 'Ứng viên thiếu span nguồn đối chiếu.')
                    item.update({'rank': rank, 'occurrence_count': len(evidence),
                                 'source_units_with_term': len({(ref['request_key'], ref['unit_id']) for ref in evidence}),
                                 'occurrences': [{**ref, 'unit_score': score_maps[method][item['term']].get(ref['scoring_unit'])}
                                                 for ref in evidence]})
            left = {item['term'] for item in ranked['tfidf']}
            right = {item['term'] for item in ranked['keybert']}
            comparison = {'top_k': top_k, 'intersection_count': len(left & right),
                          'union_count': len(left | right),
                          'jaccard': len(left & right) / len(left | right) if left | right else 0,
                          'interpretation': 'ranking overlap; quality metrics await human terminology labels'}
            write_json(workspace / 'candidates.json', candidates)
            for method, items in ranked.items():
                write_json(workspace / f'{method}.json', items)
            with (workspace / 'rankings.csv').open('w', encoding='utf-8-sig', newline='') as stream:
                writer = csv.DictWriter(stream, fieldnames=['method', 'rank', 'term', 'score', 'occurrence_count'])
                writer.writeheader()
                for method, items in ranked.items():
                    for item in items:
                        writer.writerow({'method': method, 'rank': item['rank'], 'term': spreadsheet_text(item['term']),
                                         'score': item['score'], 'occurrence_count': item['occurrence_count']})
            rows = []
            for method, items in ranked.items():
                for item in items:
                    ref = item['occurrences'][0]
                    source = ref['url'] or ref['file']
                    rows.append(f'<tr><td>{method}</td><td>{item["rank"]}</td><td>{html.escape(item["term"])}</td>'
                                f'<td>{item["score"]:.5f}</td><td>{html.escape(source)}</td>'
                                f'<td>{html.escape(str(ref["page"] or "/".join(ref["section_path"])))}</td></tr>')
            page = '''<!doctype html><html lang="vi"><meta charset="utf-8"><title>Ứng viên thuật ngữ</title>
<style>body{font:16px/1.5 sans-serif;margin:24px}table{border-collapse:collapse}td,th{border:1px solid #ccd3db;padding:8px}</style>
<h1>So sánh ứng viên TF-IDF và KeyBERT</h1><p>Cùng tập ứng viên và cùng tài liệu đủ điều kiện.
Điểm là tổng năm điểm đơn vị cao nhất của từng phương pháp. Chất lượng thuật ngữ cần nhãn đánh giá.</p>
<p>JSON giữ toàn bộ occurrence và span nguồn. Các trang chờ review được loại khỏi corpus trích xuất.</p>
<table><tr><th>Phương pháp</th><th>Hạng</th><th>Ứng viên</th><th>Điểm xếp hạng</th><th>Nguồn đầu tiên</th><th>Trang/đề mục</th></tr>
'''
            (workspace / 'comparison.html').write_text(page + '\n'.join(rows) + '</table></html>\n', encoding='utf-8')
            return {'status': 'candidate_preview', 'batch_report': batch_name, 'sources': sources,
                    'eligible_source_units': len(units), 'unique_scoring_units': len(texts),
                    'excluded_units': excluded, 'candidate_count': len(candidates),
                    'candidate_pool_hash': fingerprint(candidates), 'top_k': top_k,
                    'baseline': self.baseline.identity, 'ranker': self.ranker.identity,
                    'tfidf_seconds': tfidf_seconds, 'keybert_seconds': keybert_seconds,
                    'embedding_runtime': runtime, 'comparison': comparison,
                    'source_offsets': 'Unicode code points in prepared unit.text',
                    'quality_evaluation': 'pending_human_labels',
                    'outputs': ['candidates.json', 'tfidf.json', 'keybert.json', 'rankings.csv', 'comparison.html']}

        return self.store.execute('terminology', identity, build)
