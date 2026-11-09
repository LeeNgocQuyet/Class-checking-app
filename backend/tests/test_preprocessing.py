"""Explicit fixtures test preparation, with no STT output substitution."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import csv
import json
from pathlib import Path
import subprocess
import sys
from threading import Barrier
import wave

import httpx
import pytest

from app.preprocessing.domain import ExtractedUnit, ParsedDocument, PreprocessingError
from app.preprocessing.infrastructure.documents import HtmlReader, PdfiumReader, TesseractOcr
from app.preprocessing.infrastructure.media import ExistingMediaChunker
from app.preprocessing.infrastructure import web as web_module
from app.preprocessing.services import PreprocessingService, normalize_text, text_chunks
from app.preprocessing.storage import ResultStore, write_json
from app.preprocessing.review import export_document_review


class FixtureReader:
    identity = {'parser': 'explicit-test-fixture', 'version': 1}

    def __init__(self, text='An explicit test fixture containing sufficient readable source text.'):
        self.text = text
        self.calls = 0

    def extract(self, source):
        self.calls += 1
        return ParsedDocument('Fixture', [ExtractedUnit(self.text, page=1)])

    def render_page(self, source, page, target):
        target.write_bytes(b'explicit image fixture')


def document_service(tmp_path, reader=None, **kwargs):
    source = tmp_path / 'fixture.pdf'
    if not source.exists():
        source.write_bytes(b'explicit reader fixture input')
    reader = reader or FixtureReader()
    service = PreprocessingService(ResultStore(tmp_path / 'output'), {'.pdf': reader}, **kwargs)
    return source, reader, service


def read_units(outcome):
    path = Path(outcome['output_dir']) / 'units.jsonl'
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]


def test_normalization_preserves_accents_formulas_and_code_layout():
    assert normalize_text('  ca\u0302y\x01  a < b  ') == 'cây a < b'
    assert normalize_text('x\n    y\n', preserve_layout=True) == 'x\n    y'
    assert normalize_text('    x\n', preserve_layout=True) == '    x'


def test_chunk_offsets_match_cleaned_source_without_losing_words():
    text = ' '.join(f'word{i}' for i in range(100))
    chunks = list(text_chunks(text, 100))
    assert ' '.join(content for _, _, content in chunks) == text
    assert all(text[start:end] == content and end - start <= 100 for start, end, content in chunks)


def test_document_cache_source_changes_and_reader_versions(tmp_path):
    source, reader, service = document_service(tmp_path)
    first = service.prepare_document(source)
    assert not first['cache_hit'] and first['result']['status'] == 'prepared'
    assert service.prepare_document(source)['cache_hit']
    assert reader.calls == 1
    unit = read_units(first)[0]
    assert unit['source_id'] == first['result']['source_id'] and unit['page'] == 1
    assert unit['native_text'] == unit['raw_text'] == reader.text
    source.write_bytes(b'a changed explicit fixture input')
    second = service.prepare_document(source)
    assert second['request_key'] != first['request_key'] and reader.calls == 2
    reader.identity = {**reader.identity, 'version': 2}
    assert service.prepare_document(source)['request_key'] != second['request_key']


def test_ocr_unavailable_keeps_native_text_and_marks_review(tmp_path):
    source, _, service = document_service(tmp_path, FixtureReader(''))
    outcome = service.prepare_document(source)
    unit = read_units(outcome)[0]
    assert outcome['result']['status'] == 'needs_review'
    assert unit['text'] == '' and unit['ocr_text'] is None
    assert unit['quality_issues'] == ['sparse_text', 'ocr_unavailable']
    assert not unit['eligible_for_terminology']


def test_ocr_selected_with_native_evidence_retained(tmp_path):
    class FixtureOcr:
        identity = {'engine': 'explicit-fixture-ocr', 'version': 1}

        def extract(self, image):
            return 'Explicit OCR fixture output with enough readable content for this page.'

    source, _, service = document_service(tmp_path, FixtureReader(''), ocr=FixtureOcr())
    unit = read_units(service.prepare_document(source))[0]
    assert unit['native_text'] == '' and unit['raw_text'] == unit['ocr_text']
    assert unit['method'] == 'explicit-fixture-ocr'
    assert unit['ocr_quality_issues'] == []
    assert unit['quality_issues'] == ['ocr_requires_review']
    assert not unit['eligible_for_terminology']


def test_ocr_failure_is_reported_as_review(tmp_path):
    class BrokenOcr:
        identity = {'engine': 'explicit-failing-fixture'}

        def extract(self, image):
            raise PreprocessingError('OCR_LANGUAGE_MISSING', 'Explicit failure fixture')

    source, _, service = document_service(tmp_path, FixtureReader(''), ocr=BrokenOcr())
    outcome = service.prepare_document(source)
    unit = read_units(outcome)[0]
    assert outcome['result']['status'] == 'needs_review'
    assert unit['ocr_error'] == 'OCR_LANGUAGE_MISSING' and 'ocr_failed' in unit['quality_issues']


def test_ocr_losing_numeric_content_keeps_native_text(tmp_path):
    class FixtureOcr:
        identity = {'engine': 'explicit-fixture-ocr'}

        def extract(self, image):
            return 'Explicit fixture output with plenty of words but a missing number 12.'

    native = 'Explicit source fixture with numbers 12 and 34. ' * 2 + '\ufffd'
    source, _, service = document_service(tmp_path, FixtureReader(native), ocr=FixtureOcr())
    unit = read_units(service.prepare_document(source))[0]
    assert unit['raw_text'] == native and unit['method'] == 'explicit-test-fixture'
    assert unit['ocr_quality_issues'] == []
    assert unit['ocr_content_changes'] == ['numeric_content_changed']
    assert not unit['eligible_for_terminology']


def test_tesseract_checkpoint_hashes_invalidate_cache(tmp_path, monkeypatch):
    models = tmp_path / 'models'
    models.mkdir()
    for language in ['vie', 'eng']:
        (models / f'{language}.traineddata').write_bytes(b'explicit checkpoint fixture')

    def run(ocr, arguments):
        text = 'Explicit OCR fixture output containing sufficient words for a readable page.'
        if arguments == ['--list-langs']:
            text = 'vie\neng\n'
        elif arguments == ['--version']:
            text = 'tesseract explicit-test-fixture\n'
        return subprocess.CompletedProcess([], 0, stdout=text)

    monkeypatch.setattr(TesseractOcr, '_run', run)
    ocr = TesseractOcr('explicit-fixture-engine', data_dir=models)
    expected = hashlib.sha256(b'explicit checkpoint fixture').hexdigest()
    assert ocr.identity['traineddata_sha256'] == {'vie': expected, 'eng': expected}
    source, reader, service = document_service(tmp_path, FixtureReader(''), ocr=ocr)
    first = service.prepare_document(source)
    (models / 'vie.traineddata').write_bytes(b'explicit updated checkpoint fixture')
    updated = TesseractOcr('explicit-fixture-engine', data_dir=models)
    updated_service = PreprocessingService(service.store, {'.pdf': reader}, ocr=updated)
    assert updated_service.prepare_document(source)['request_key'] != first['request_key']


def test_tesseract_discovers_default_model_path(tmp_path, monkeypatch):
    model = tmp_path / 'eng.traineddata'
    model.write_bytes(b'explicit checkpoint fixture')

    def run(ocr, arguments):
        text = 'tesseract explicit-test-fixture\n'
        if arguments == ['--list-langs']:
            text = f'List of available languages in "{tmp_path}" (1):\neng\n'
        return subprocess.CompletedProcess([], 0, stdout=text)

    monkeypatch.setattr(TesseractOcr, '_run', run)
    ocr = TesseractOcr('explicit-fixture-engine', languages='eng')
    assert ocr.data_dir == tmp_path.resolve()
    model.unlink()
    with pytest.raises(PreprocessingError) as caught:
        TesseractOcr('explicit-fixture-engine', languages='eng')
    assert caught.value.code == 'OCR_DATA_UNVERIFIED'


def test_tesseract_passes_explicit_model_path_to_process(tmp_path, monkeypatch):
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, stdout='eng\n')

    monkeypatch.setattr(subprocess, 'run', run)
    ocr = object.__new__(TesseractOcr)
    ocr.executable = 'explicit-fixture-engine'
    ocr.data_dir = tmp_path
    ocr._run(['--list-langs'])
    assert commands == [['explicit-fixture-engine', '--tessdata-dir', str(tmp_path), '--list-langs']]


def test_replacement_character_is_not_silently_accepted(tmp_path):
    source, _, service = document_service(tmp_path, FixtureReader('Some source text ' * 10 + '\ufffd'))
    unit = read_units(service.prepare_document(source))[0]
    assert '\ufffd' in unit['raw_text'] and 'replacement_characters' in unit['quality_issues']


def test_cache_corruption_is_rejected(tmp_path):
    source, _, service = document_service(tmp_path)
    outcome = service.prepare_document(source)
    (Path(outcome['output_dir']) / 'units.jsonl').write_text('tampered', encoding='utf-8')
    with pytest.raises(PreprocessingError, match='hash') as caught:
        service.prepare_document(source)
    assert caught.value.code == 'CACHE_INVALID'


def test_failure_does_not_publish_result_and_can_be_retried(tmp_path):
    store = ResultStore(tmp_path / 'store')

    def fail(workspace):
        (workspace / 'partial.txt').write_text('explicit partial fixture')
        raise RuntimeError('Explicit failure fixture')

    with pytest.raises(RuntimeError):
        store.execute('documents', {'fixture': 1}, fail)
    assert not list((tmp_path / 'store' / 'documents').glob('*/result.json'))
    assert len(list(store.pending.glob('*/failure.json'))) == 1
    success = ResultStore(tmp_path / 'store').execute('documents', {'fixture': 1}, lambda _: {'status': 'prepared'})
    assert success['result']['status'] == 'prepared'


def test_concurrent_publication_preserves_one_complete_result(tmp_path):
    store = ResultStore(tmp_path / 'store')
    barrier = Barrier(2)

    def build(workspace):
        (workspace / 'evidence.txt').write_text('explicit concurrent fixture')
        barrier.wait(timeout=10)
        return {'status': 'prepared'}

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(store.execute, 'documents', {'fixture': 2}, build) for _ in range(2)]
        results = [future.result() for future in futures]
    assert results[0]['output_dir'] == results[1]['output_dir']
    assert store.execute('documents', {'fixture': 2}, build)['cache_hit']
    assert not list(store.pending.iterdir())


def test_publication_retries_transient_windows_directory_lock(tmp_path, monkeypatch):
    original_rename = Path.rename
    attempts = []

    def rename(path, target):
        attempts.append(path)
        if len(attempts) == 1:
            raise PermissionError('Explicit Windows sharing-violation fixture')
        return original_rename(path, target)

    monkeypatch.setattr(Path, 'rename', rename)
    result = ResultStore(tmp_path / 'store').execute('documents', {'fixture': 3},
                                                    lambda _: {'status': 'prepared'})
    assert result['result']['status'] == 'prepared' and len(attempts) == 2


def write_pdf_fixture(path):
    content = b'BT /F1 12 Tf 30 140 Td (Explicit PDF extraction fixture with readable words.) Tj ET'
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
               b'<< /Type /Pages /Count 1 /Kids [3 0 R] >>',
               b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>',
               b'<< /Length ' + str(len(content)).encode() + b' >>\nstream\n' + content + b'\nendstream',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    data = bytearray(b'%PDF-1.4\n')
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(f'{index} 0 obj\n'.encode() + obj + b'\nendobj\n')
    xref = len(data)
    data.extend(f'xref\n0 {len(offsets)}\n0000000000 65535 f \n'.encode())
    for offset in offsets[1:]:
        data.extend(f'{offset:010d} 00000 n \n'.encode())
    data.extend(f'trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode())
    path.write_bytes(data)


def test_pdfium_extracts_and_renders_explicit_pdf_fixture(tmp_path):
    pytest.importorskip('pypdfium2')
    path = tmp_path / 'fixture.pdf'
    write_pdf_fixture(path)
    reader = PdfiumReader()
    document = reader.extract(path)
    assert len(document.units) == 1 and 'Explicit PDF extraction' in document.units[0].raw_text
    reader.render_page(path, 1, tmp_path / 'fixture.png')
    assert (tmp_path / 'fixture.png').read_bytes().startswith(b'\x89PNG')


def test_html_preserves_heading_tails_sections_code_and_removes_navigation(tmp_path):
    pytest.importorskip('trafilatura')
    path = tmp_path / 'fixture.html'
    text = 'An explicit main article fixture discusses comparison and ordering of items. ' * 12
    path.write_text(f'<html><body><nav>UNRELATED MENU</nav><main><h1>Fixture title</h1>'
                    f'{text}<h2>Operations</h2><p>{text}</p><pre>if (x &lt; y) {{\n    swap(x, y);\n}}</pre>'
                    '</main></body></html>', encoding='utf-8')
    document = HtmlReader().extract(path)
    assert any('comparison' in unit.raw_text for unit in document.units)
    assert all('UNRELATED MENU' not in unit.raw_text for unit in document.units)
    code = next(unit for unit in document.units if unit.kind == 'code')
    assert 'x < y' in code.raw_text and 'swap(x, y)' in code.raw_text
    assert 'Operations' in code.section_path


def test_existing_media_processor_prepares_all_fixture_audio_and_cache(tmp_path):
    source = tmp_path / 'explicit-silent-audio-fixture.wav'
    with wave.open(str(source), 'wb') as audio:
        audio.setnchannels(2)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(b'\0' * 8000 * 4 * 92)
    original = hashlib.sha256(source.read_bytes()).hexdigest()
    service = PreprocessingService(ResultStore(tmp_path / 'store'), {}, ExistingMediaChunker())
    outcome = service.prepare_media(source)
    result = outcome['result']
    assert result['chunk_count'] == 2 and result['audio_seconds'] == 92
    assert result['chunks'][1]['start_seconds'] == result['chunks'][0]['end_seconds']
    assert result['chunks'][-1]['end_seconds'] == 92
    assert service.prepare_media(source)['cache_hit']
    assert hashlib.sha256(source.read_bytes()).hexdigest() == original


def test_broken_media_does_not_publish_success(tmp_path):
    path = tmp_path / 'broken.mp4'
    path.write_bytes(b'explicit invalid media fixture')
    service = PreprocessingService(ResultStore(tmp_path / 'store'), {}, ExistingMediaChunker())
    with pytest.raises(ValueError):
        service.prepare_media(path)
    assert not list((tmp_path / 'store' / 'media').glob('*/result.json'))


def test_web_download_and_offline_snapshot(tmp_path, monkeypatch):
    original_client = httpx.Client
    body = b'<html><body><main>Explicit web download fixture.</main></body></html>'
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=body,
                                    headers={'content-type': 'text/html'}))
    monkeypatch.setattr(web_module.httpx, 'Client', lambda **kwargs: original_client(transport=transport, **kwargs))
    monkeypatch.setattr(web_module.socket, 'getaddrinfo',
                        lambda *args, **kwargs: [(2, 1, 6, '', ('93.184.216.34', 443))])
    loader = web_module.HttpWebSource(tmp_path)
    path, metadata = loader.load('https://example.org/fixture')
    assert path.read_bytes() == body and metadata['url'] == 'https://example.org/fixture'
    with pytest.raises(PreprocessingError) as caught:
        web_module.HttpWebSource(tmp_path, max_bytes=5).load('https://example.org/large')
    assert caught.value.code == 'WEB_TOO_LARGE'
    monkeypatch.setattr(web_module.socket, 'getaddrinfo', lambda *args, **kwargs: pytest.fail('Offline DNS call'))
    assert loader.load('https://example.org/fixture', offline=True) == (path, metadata)
    with pytest.raises(PreprocessingError) as caught:
        loader.load('https://example.org/missing', offline=True)
    assert caught.value.code == 'OFFLINE_SOURCE_MISSING'
    path.write_bytes(b'explicit tampered snapshot fixture')
    with pytest.raises(PreprocessingError) as caught:
        loader.load('https://example.org/fixture', offline=True)
    assert caught.value.code == 'OFFLINE_SOURCE_MISSING'


def test_web_rejects_private_destination():
    with pytest.raises(PreprocessingError) as caught:
        web_module.validate_url('http://127.0.0.1/fixture', resolve=True)
    assert caught.value.code == 'INVALID_URL'


def test_web_metadata_hash_mismatch_is_rejected(tmp_path):
    source, _, service = document_service(tmp_path)
    with pytest.raises(PreprocessingError) as caught:
        service.prepare_document(source, {'sha256': 'incorrect'})
    assert caught.value.code == 'SOURCE_HASH_MISMATCH'


def test_cached_manifest_cannot_reference_outside_output(tmp_path):
    source, _, service = document_service(tmp_path)
    outcome = service.prepare_document(source)
    manifest_path = Path(outcome['output_dir']) / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    manifest['files']['../../outside.txt'] = '0' * 64
    manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
    with pytest.raises(PreprocessingError) as caught:
        service.prepare_document(source)
    assert caught.value.code == 'CACHE_INVALID'


def test_web_rejects_non_html_and_private_redirect(tmp_path, monkeypatch):
    original_client = httpx.Client
    monkeypatch.setattr(web_module.socket, 'getaddrinfo',
                        lambda host, *args, **kwargs: [(2, 1, 6, '',
                            ('127.0.0.1' if host == '127.0.0.1' else '93.184.216.34', 443))])

    def response(request):
        if request.url.path == '/redirect':
            return httpx.Response(302, headers={'location': 'http://127.0.0.1/private'})
        return httpx.Response(200, content=b'fixture', headers={'content-type': 'application/pdf'})

    monkeypatch.setattr(web_module.httpx, 'Client', lambda **kwargs:
                        original_client(transport=httpx.MockTransport(response), **kwargs))
    loader = web_module.HttpWebSource(tmp_path)
    with pytest.raises(PreprocessingError) as caught:
        loader.load('https://example.org/pdf')
    assert caught.value.code == 'WEB_NOT_HTML'
    with pytest.raises(PreprocessingError) as caught:
        loader.load('https://example.org/redirect')
    assert caught.value.code == 'INVALID_URL'


def test_cli_records_partial_batch_failure_and_valid_media(tmp_path):
    broken = tmp_path / 'explicit-broken-fixture.mp4'
    broken.write_bytes(b'explicit invalid media fixture')
    audio_path = tmp_path / 'explicit-audio-fixture.wav'
    with wave.open(str(audio_path), 'wb') as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(b'\0' * 32000)
    output = tmp_path / 'out'
    script = Path(__file__).resolve().parents[2] / 'scripts' / 'preprocess_data.py'
    completed = subprocess.run([sys.executable, str(script), str(broken), str(audio_path),
                               '--output', str(output)], capture_output=True, timeout=60)
    assert completed.returncode == 1, completed.stdout.decode('utf-8', errors='replace')
    latest = json.loads((output / 'latest.json').read_text(encoding='utf-8'))
    report = json.loads((output / latest['report']).read_text(encoding='utf-8'))
    assert report['status'] == 'failed' and report['failed_inputs'] == 1
    prepared = [entry for entry in report['entries'] if 'result' in entry]
    assert len(prepared) == 1 and prepared[0]['result']['audio_seconds'] == 1


def test_cli_offline_missing_source_reports_failure(tmp_path):
    pytest.importorskip('trafilatura')
    script = Path(__file__).resolve().parents[2] / 'scripts' / 'preprocess_data.py'
    completed = subprocess.run([sys.executable, str(script), '--url', 'https://example.org/fixture',
                               '--offline', '--output', str(tmp_path / 'out')],
                               capture_output=True, timeout=60)
    assert completed.returncode == 1
    assert b'OFFLINE_SOURCE_MISSING' in completed.stdout


def review_fixture(tmp_path):
    raw = '=1+1 <script>explicit review fixture</script> ' * 3 + '\ufffd'
    source, _, service = document_service(tmp_path, FixtureReader(raw))
    outcome = service.prepare_document(source)
    root = service.store.root
    write_json(root / 'batch-fixture.json', {'entries': [outcome]})
    write_json(root / 'latest.json', {'report': 'batch-fixture.json'})
    return root, outcome, raw


def test_review_export_preserves_evidence_and_pending_decisions(tmp_path):
    root, outcome, raw = review_fixture(tmp_path)
    # Unlisted images are excluded from evidence even if added after processing.
    (Path(outcome['output_dir']) / 'page-00001.png').write_bytes(b'unverified image fixture')
    output = tmp_path / 'review'
    report = export_document_review(root, output)
    assert report['count'] == 1 and report['status'] == 'pending_review'
    record = json.loads((output / 'review.json').read_text(encoding='utf-8'))['records'][0]
    assert record['native_text'] == raw and record['decision'] == 'pending'
    assert record['request_key'] == outcome['request_key']
    assert record['review_basis']
    with (output / 'review.csv').open(encoding='utf-8-sig', newline='') as stream:
        row = next(csv.DictReader(stream))
    assert row['native_text'].startswith("'=1+1") and row['decision'] == 'pending'
    document = (output / 'review.html').read_text(encoding='utf-8')
    assert '<script>' not in document and '&lt;script&gt;' in document
    assert 'data:image/png;base64' not in document


def test_review_export_preserves_existing_human_notes(tmp_path):
    root, _, _ = review_fixture(tmp_path)
    output = tmp_path / 'review'
    export_document_review(root, output)
    notes = output / 'review.csv'
    notes.write_text('explicit human review fixture', encoding='utf-8')
    with pytest.raises(PreprocessingError) as caught:
        export_document_review(root, output)
    assert caught.value.code == 'REVIEW_EXISTS'
    assert notes.read_text(encoding='utf-8') == 'explicit human review fixture'


def test_review_export_rejects_corrupted_evidence(tmp_path):
    root, outcome, _ = review_fixture(tmp_path)
    (Path(outcome['output_dir']) / 'units.jsonl').write_text('tampered fixture', encoding='utf-8')
    with pytest.raises(PreprocessingError) as caught:
        export_document_review(root, tmp_path / 'review')
    assert caught.value.code == 'CACHE_INVALID'
    assert not (tmp_path / 'review').exists()


def test_result_store_read_validates_manifest_identity(tmp_path):
    root, outcome, _ = review_fixture(tmp_path)
    store = ResultStore(root)
    _, result = store.read('documents', outcome['request_key'])
    assert result['source_id'] == outcome['result']['source_id']
    with pytest.raises(PreprocessingError):
        store.read('documents', '../../outside')
    manifest_path = Path(outcome['output_dir']) / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    manifest['identity']['minimum_characters'] = 41
    write_json(manifest_path, manifest)
    with pytest.raises(PreprocessingError) as caught:
        store.read('documents', outcome['request_key'])
    assert caught.value.code == 'CACHE_INVALID'
