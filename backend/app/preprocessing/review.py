import base64
import csv
import hashlib
import html
import json
from pathlib import Path
from uuid import uuid4

from ..checkpoints import fingerprint
from .corpus import read_batch, read_document
from .domain import PreprocessingError
from .storage import ResultStore, publish_directory, write_json


def spreadsheet_text(value: str) -> str:
    if value.lstrip().startswith(('=', '+', '-', '@')):
        return "'" + value
    return value


def export_document_review(root: Path, output: Path) -> dict:
    """Export verified source evidence and pending decisions into a new directory."""
    root, output = root.resolve(), output.resolve()
    if output.exists():
        raise PreprocessingError('REVIEW_EXISTS', 'Thư mục review đã tồn tại. Chọn thư mục mới để bảo toàn nhãn.')
    report_name, batch = read_batch(root)
    store = ResultStore(root)
    records = []
    sections = []
    seen_requests = set()
    for entry in batch['entries']:
        if 'units_file' not in entry.get('result', {}):
            continue
        key = entry['request_key']
        if key in seen_requests:
            continue
        seen_requests.add(key)
        folder, result, units = read_document(store, key)
        manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
        required = set(result['review_unit_ids'])
        found = set()
        for unit in units:
            if unit['id'] not in required:
                continue
            if unit['source_id'] != result['source_id'] or unit['id'] in found:
                raise PreprocessingError('REVIEW_SOURCE_INVALID', 'Unit review không khớp nguồn đã lưu.')
            found.add(unit['id'])
            basis = fingerprint({'request_key': key, 'unit': unit})
            record = {'request_key': key, 'source_id': unit['source_id'], 'unit_id': unit['id'],
                      'review_basis': basis, 'source': result['source'].get('url') or result['source']['file'],
                      'page': unit['page'], 'section_path': unit['section_path'],
                      'method': unit['method'], 'quality_issues': unit['quality_issues'],
                      'ocr_content_changes': unit.get('ocr_content_changes', []),
                      'ocr_error': unit['ocr_error'], 'native_text': unit['native_text'],
                      'ocr_text': unit['ocr_text'], 'selected_text': unit['text'],
                      'decision': 'pending', 'review_text': '', 'notes': ''}
            records.append(record)
            image = ''
            if isinstance(unit['page'], int):
                image_name = f"page-{unit['page']:05d}.png"
                if image_name in manifest['files']:
                    image_data = (folder / image_name).read_bytes()
                    if hashlib.sha256(image_data).hexdigest() != manifest['files'][image_name]:
                        raise PreprocessingError('CACHE_INVALID', 'Ảnh trang thay đổi trong lúc xuất review.')
                    encoded = base64.b64encode(image_data).decode('ascii')
                    image = f'<img alt="Ảnh trang nguồn" src="data:image/png;base64,{encoded}">'
            escape = html.escape
            ocr_text = unit['ocr_text']
            if ocr_text is None:
                ocr_text = '(Chưa có kết quả OCR)'
            elif not ocr_text.strip():
                ocr_text = '(OCR trả về văn bản rỗng)'
            issues = ', '.join([*record['quality_issues'], *record['ocr_content_changes']])
            sections.append(f'''<section>
<h2>{len(records)}. {escape(record['source'])} · Trang {escape(str(record['page']))}</h2>
<p>Chờ review. Bản đang chọn dùng {escape(record['method'])}.</p>
<p class="issues">{escape(issues)}</p>
<details><summary>Xem ảnh trang nguồn</summary>{image or '<p>Ảnh trang cần được render khi chạy OCR.</p>'}</details>
<div class="comparison"><div><h3>Text native</h3><pre>{escape(unit['native_text'])}</pre></div>
<div><h3>Text OCR</h3><pre>{escape(ocr_text)}</pre></div></div>
<details><summary>Text đang lưu và mã đối chiếu</summary>
<pre>{escape(unit['text'])}</pre><p class="identifier">{basis}</p></details>
</section>''')
        if found != required:
            raise PreprocessingError('REVIEW_SOURCE_INVALID', 'Thiếu unit được yêu cầu review trong kết quả nguồn.')
    output.parent.mkdir(parents=True, exist_ok=True)
    workspace = output.parent / f'.review-{uuid4().hex}.pending'
    workspace.mkdir()
    write_json(workspace / 'review.json', {'status': 'pending_review', 'batch_report': report_name,
                                         'count': len(records), 'records': records})
    fields = ['request_key', 'source_id', 'unit_id', 'review_basis', 'source', 'page', 'method',
              'quality_issues', 'ocr_content_changes', 'native_text', 'ocr_text',
              'decision', 'review_text', 'notes']
    with (workspace / 'review.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for record in records:
            row = {key: record[key] for key in fields}
            row['quality_issues'] = ', '.join(row['quality_issues'])
            row['ocr_content_changes'] = ', '.join(row['ocr_content_changes'])
            writer.writerow({key: spreadsheet_text(str(value)) if value is not None else ''
                             for key, value in row.items()})
    document = '''<!doctype html><html lang="vi"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Review tiền xử lý tài liệu</title><style>
body{font:16px/1.5 "Segoe UI",sans-serif;background:#f4f6f8;color:#182230;max-width:1400px;margin:24px auto;padding:0 20px}
section{background:white;padding:20px;margin:20px 0;border:1px solid #d9e0e8;border-radius:8px}
h2{font-size:20px}.issues{color:#8a4b08}.comparison{display:grid;grid-template-columns:1fr 1fr;gap:20px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f3f5f7;padding:12px;max-height:600px;overflow:auto}
img{display:block;max-width:100%;height:auto;margin-top:12px}.identifier{overflow-wrap:anywhere;font-size:12px}
summary{cursor:pointer}@media(max-width:800px){.comparison{grid-template-columns:1fr}}
</style><h1>Review tiền xử lý tài liệu</h1>
<p>Đối chiếu ảnh trang với text native và OCR. Mọi dòng đang chờ review.</p>
<p>Ghi quyết định trong review.csv. review.json giữ text đầy đủ và mã đối chiếu nguồn.</p>
<p>Các lựa chọn dự kiến gồm keep_native, accept_ocr, edit_text và needs_visual_review.
Bước xuất báo cáo tạo bản đối chiếu cùng mẫu nhãn. Việc áp quyết định vào pipeline thuộc bước xử lý review tiếp theo.</p>
'''
    document += f'<p>Tổng số đơn vị cần review là {len(records)}.</p>'
    document += '\n'.join(sections) + '</html>\n'
    (workspace / 'review.html').write_text(document, encoding='utf-8')
    try:
        publish_directory(workspace, output)
    except OSError as exc:
        if output.exists():
            raise PreprocessingError('REVIEW_EXISTS', 'Thư mục review vừa được tạo bởi lượt khác. Chọn thư mục mới.') from exc
        raise
    return {'status': 'pending_review', 'count': len(records), 'output_dir': str(output),
            'html': str(output / 'review.html'), 'csv': str(output / 'review.csv')}
