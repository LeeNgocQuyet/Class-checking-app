from collections import Counter
import copy
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import unicodedata

from ..checkpoints import fingerprint
from .corpus import read_batch, read_document
from .domain import PreprocessingError
from .review import spreadsheet_text
from .services import build_text_chunks, normalize_text, quality_issues, write_jsonl
from .storage import ResultStore, write_json


DECISIONS = {'pending', 'keep_native', 'accept_ocr', 'edit_text', 'needs_visual_review'}
APPROVALS = {'keep_native', 'accept_ocr', 'edit_text'}


def import_document_review(root: Path, review: Path, reviewer: str = '', check_only: bool = False) -> dict:
    root, review = root.resolve(), review.resolve()
    reviewer = reviewer.strip()
    store = ResultStore(root)
    try:
        exported = json.loads((review / 'review.json').read_text(encoding='utf-8'))
        csv_bytes = (review / 'review.csv').read_bytes()
        csv.field_size_limit(max(csv.field_size_limit(), len(csv_bytes)))
        csv_reader = csv.DictReader(io.StringIO(csv_bytes.decode('utf-8-sig'), newline=''))
        required_fields = {'request_key', 'source_id', 'unit_id', 'review_basis',
                           'decision', 'review_text', 'notes'}
        if not required_fields.issubset(csv_reader.fieldnames or []):
            raise ValueError('Missing review columns')
        rows = list(csv_reader)
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
        raise PreprocessingError('REVIEW_INVALID', 'Không đọc được bộ review CSV/JSON hợp lệ.') from exc
    base_name, base_batch = read_batch(root, exported['batch_report'])
    _, current = read_batch(root)
    base_keys = {entry['request_key'] for entry in base_batch['entries'] if 'units_file' in entry.get('result', {})}
    current_keys = {entry['request_key'] for entry in current['entries'] if 'units_file' in entry.get('result', {})}
    if not base_keys.issubset(current_keys):
        raise PreprocessingError('REVIEW_STALE', 'Nguồn hoặc cấu hình tiền xử lý đã đổi. Cần xuất review theo bản hiện tại.')
    documents = {key: read_document(store, key) for key in base_keys}
    expected = {}
    for key, (_, result, units) in documents.items():
        for unit in units:
            if unit['id'] in result['review_unit_ids']:
                expected[(key, unit['id'])] = unit
    exported_keys = []
    for record in exported['records']:
        pair = (record['request_key'], record['unit_id'])
        unit = expected.get(pair)
        if (unit is None or record['source_id'] != unit['source_id']
                or record['review_basis'] != fingerprint({'request_key': pair[0], 'unit': unit})):
            raise PreprocessingError('REVIEW_BASIS_MISMATCH', 'Bộ review không khớp phiên bản nguồn đã lưu.')
        exported_keys.append(pair)
    if len(set(exported_keys)) != len(exported_keys) or set(exported_keys) != set(expected):
        raise PreprocessingError('REVIEW_INVALID', 'Bộ review có đơn vị trùng hoặc thiếu metadata nguồn.')
    decisions = {}
    for row in rows:
        pair = (row.get('request_key'), row.get('unit_id'))
        unit = expected.get(pair)
        if (None in row or unit is None or pair in decisions
                or row.get('source_id') != unit['source_id']
                or row.get('review_basis') != fingerprint({'request_key': pair[0], 'unit': unit})):
            raise PreprocessingError('REVIEW_BASIS_MISMATCH', 'Dòng review trùng, sai nguồn hoặc sai mã đối chiếu.')
        parent = documents[pair[0]][1]
        readonly = {'source': parent['source'].get('url') or parent['source']['file'],
                    'page': str(unit['page']) if unit['page'] is not None else '',
                    'method': unit['method'], 'quality_issues': ', '.join(unit['quality_issues']),
                    'ocr_content_changes': ', '.join(unit.get('ocr_content_changes', [])),
                    'native_text': unit['native_text'], 'ocr_text': unit['ocr_text'] or ''}
        for field, value in readonly.items():
            if field not in row:
                continue
            actual = unicodedata.normalize('NFC', (row[field] or '').replace('\r\n', '\n').replace('\r', '\n'))
            expected_value = unicodedata.normalize('NFC', value.replace('\r\n', '\n').replace('\r', '\n'))
            if actual not in {expected_value, spreadsheet_text(expected_value)}:
                raise PreprocessingError('REVIEW_READONLY_CHANGED', 'Cột nguồn chỉ để đối chiếu. Ghi sửa đổi vào review_text.')
        decision = (row.get('decision') or '').strip() or 'pending'
        text = row.get('review_text') or ''
        if decision not in DECISIONS:
            raise PreprocessingError('REVIEW_DECISION_INVALID', 'Giá trị decision không hợp lệ.')
        if decision == 'edit_text' and not text.strip():
            raise PreprocessingError('REVIEW_TEXT_REQUIRED', 'edit_text cần nội dung trong review_text.')
        if decision in {'keep_native', 'accept_ocr'} and text.strip():
            raise PreprocessingError('REVIEW_DECISION_INVALID', 'Chọn edit_text để áp nội dung review_text.')
        if decision == 'accept_ocr' and not (unit['ocr_text'] or '').strip():
            raise PreprocessingError('REVIEW_OCR_EMPTY', 'OCR rỗng nên cần chọn text native hoặc edit_text.')
        if decision == 'keep_native' and not unit['native_text'].strip():
            raise PreprocessingError('REVIEW_NATIVE_EMPTY', 'Text native rỗng nên cần chọn OCR hoặc edit_text.')
        if decision in APPROVALS:
            selected = {'keep_native': unit['native_text'], 'accept_ocr': unit['ocr_text'], 'edit_text': text}[decision]
            if not normalize_text(selected, preserve_layout=unit['kind'] == 'code').strip():
                raise PreprocessingError('REVIEW_TEXT_EMPTY', 'Nội dung sau chuẩn hóa rỗng.')
        decisions[pair] = {'decision': decision, 'review_text': text, 'notes': row.get('notes') or '',
                           'review_basis': row['review_basis']}
    counts = Counter(record['decision'] for record in decisions.values())
    counts['pending'] += len(expected) - len(decisions)
    approved = sum(counts[decision] for decision in APPROVALS)
    has_decisions = any(record['decision'] != 'pending' for record in decisions.values())
    prior_review = (root / 'reviewed-latest.json').is_file()
    if (has_decisions or prior_review) and not reviewer and not check_only:
        raise PreprocessingError('REVIEWER_REQUIRED', 'Cần tên người xác nhận bằng --reviewer khi áp quyết định.')
    summary = {'status': 'checked' if check_only else 'pending_review', 'decision_counts': dict(counts),
               'approved_units': approved, 'pending_units': counts['pending'] + counts['needs_visual_review']}
    if check_only or not has_decisions and not prior_review:
        return summary
    csv_digest = hashlib.sha256(csv_bytes).hexdigest()
    outcomes = {}
    for key, (folder, result, units) in documents.items():
        changes = {unit_id: record for (request, unit_id), record in decisions.items()
                   if request == key and record['decision'] != 'pending'}
        if not changes:
            continue
        identity = {'operation': 'document_review', 'version': 1, 'parent_request_key': key,
                    'reviewer': reviewer, 'csv_sha256': csv_digest, 'decisions': changes}

        def build(workspace):
            shutil.copytree(folder / 'input', workspace / 'input')
            manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
            for name in manifest['files']:
                if re.fullmatch(r'page-\d+\.png', name):
                    shutil.copyfile(folder / name, workspace / name)
            revised = copy.deepcopy(units)
            for unit in revised:
                record = changes.get(unit['id'])
                if record is None:
                    continue
                decision = record['decision']
                unit['review'] = {**record, 'reviewer': reviewer, 'approved': decision in APPROVALS}
                if decision == 'needs_visual_review':
                    unit['quality_issues'] = [*unit['quality_issues'], 'needs_visual_review']
                    unit['eligible_for_terminology'] = False
                    continue
                if decision == 'keep_native':
                    raw, method = unit['native_text'], result['reader']['parser']
                elif decision == 'accept_ocr':
                    raw, method = unit['ocr_text'], result['ocr']['engine']
                else:
                    raw, method = record['review_text'], 'human_review'
                unit['raw_text'] = raw
                unit['text'] = normalize_text(raw, preserve_layout=unit['kind'] == 'code')
                if not unit['text'].strip():
                    raise PreprocessingError('REVIEW_TEXT_EMPTY', 'Nội dung sau chuẩn hóa rỗng.')
                unit['method'] = method
                unit['quality_issues'] = quality_issues(raw, 1)
                unit['eligible_for_terminology'] = True
            parent = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))['identity']
            maximum = parent.get('maximum_chunk_characters', 1200)
            chunks = build_text_chunks(revised, maximum)
            write_jsonl(workspace / 'units.jsonl', revised)
            write_jsonl(workspace / 'chunks.jsonl', chunks)
            (workspace / 'review-input.csv').write_bytes(csv_bytes)
            remaining = [unit['id'] for unit in revised if not unit['eligible_for_terminology']]
            return {**result, 'status': 'needs_review' if remaining else 'prepared',
                    'review_unit_ids': remaining, 'chunk_count': len(chunks),
                    'parent_request_key': key, 'reviewer': reviewer, 'review_csv_sha256': csv_digest}

        outcomes[key] = store.execute('documents', identity, build)
    revised_entries = [{**entry, **outcomes.get(entry.get('request_key'), {})} for entry in base_batch['entries']]
    revision = fingerprint({'base_document_keys': sorted(base_keys), 'csv_sha256': csv_digest,
                            'reviewer': reviewer, 'decisions': {f'{key}/{unit}': row for (key, unit), row in decisions.items()}})
    name = f'reviewed-batch-{revision}.json'
    remaining_inputs = sum(entry.get('result', {}).get('status') == 'needs_review' for entry in revised_entries)
    status = 'needs_review' if remaining_inputs else 'prepared'
    if base_batch.get('failed_inputs', 0):
        status = 'failed'
    write_json(root / name, {**base_batch, 'status': status, 'review_inputs': remaining_inputs,
                            'entries': revised_entries, 'base_batch': base_name,
                            'base_document_keys': sorted(base_keys), 'review_revision': revision,
                            'reviewer': reviewer, 'review_csv_sha256': csv_digest})
    write_json(root / 'reviewed-latest.json', {'report': name})
    return {**summary, 'status': 'imported', 'review_revision': revision, 'batch_report': str(root / name)}
