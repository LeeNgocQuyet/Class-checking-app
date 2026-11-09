"""Prepare real media/PDF/HTML inputs through the reusable backend services."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import shutil
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))

from app.preprocessing.domain import PreprocessingError
from app.preprocessing.infrastructure.documents import HtmlReader, PdfiumReader, TesseractOcr
from app.preprocessing.infrastructure.media import ExistingMediaChunker
from app.preprocessing.infrastructure.web import HttpWebSource
from app.preprocessing.services import PreprocessingService
from app.preprocessing.storage import ResultStore, write_json


DOCUMENT_SUFFIXES = {'.pdf', '.html', '.htm'}
MEDIA_SUFFIXES = {'.mp3', '.mp4', '.webm', '.wav', '.m4a'}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inputs', nargs='*', type=Path, help='Files or directories of lecture inputs')
    parser.add_argument('--url', action='append', default=[], help='Public HTML source URL, repeatable')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--offline', action='store_true', help='Read URL snapshots previously saved in output')
    parser.add_argument('--skip-media', action='store_true')
    parser.add_argument('--no-ocr', action='store_true')
    parser.add_argument('--tesseract', type=Path, help='Explicit Tesseract executable')
    parser.add_argument('--tessdata-dir', type=Path, help='Directory containing OCR traineddata files')
    parser.add_argument('--ocr-language', default='vie+eng')
    parser.add_argument('--minimum-characters', type=int, default=40)
    parser.add_argument('--chunk-characters', type=int, default=1200)
    args = parser.parse_args(argv)
    if not args.inputs and not args.url:
        parser.error('Supply at least one input or --url')
    if args.no_ocr and (args.tesseract or args.tessdata_dir):
        parser.error('OCR paths cannot be combined with --no-ocr')
    supported = DOCUMENT_SUFFIXES | MEDIA_SUFFIXES
    paths = []
    for path in args.inputs:
        if path.is_dir():
            paths.extend(p for p in sorted(path.rglob('*')) if p.is_file()
                         and p.suffix.lower() in supported
                         and not p.resolve().is_relative_to(args.output.resolve()))
        else:
            paths.append(path)
    paths = list(dict.fromkeys(p.resolve() for p in paths))
    if args.skip_media:
        paths = [p for p in paths if p.suffix.lower() not in MEDIA_SUFFIXES]
    if not paths and not args.url:
        parser.error('No supported inputs found')
    try:
        readers = {}
        suffixes = {p.suffix.lower() for p in paths}
        if '.pdf' in suffixes:
            readers['.pdf'] = PdfiumReader()
        if suffixes & {'.html', '.htm'} or args.url:
            html = HtmlReader()
            readers.update({'.html': html, '.htm': html})
        ocr = None
        ocr_executable = args.tesseract or shutil.which('tesseract')
        if args.tessdata_dir and not ocr_executable:
            raise PreprocessingError('OCR_UNAVAILABLE', 'Cần --tesseract hoặc Tesseract trên PATH.')
        if not args.no_ocr and ocr_executable and '.pdf' in readers:
            ocr = TesseractOcr(str(ocr_executable), args.ocr_language, args.tessdata_dir)
        media = ExistingMediaChunker() if suffixes & MEDIA_SUFFIXES else None
        service = PreprocessingService(ResultStore(args.output), readers, media, ocr,
                                       args.minimum_characters, args.chunk_characters)
        web = HttpWebSource(args.output)
    except (ValueError, OSError) as exc:
        print(json.dumps({'status': 'failed', 'error_code': getattr(exc, 'code', 'SETUP_FAILED'),
                          'message': str(exc)}, ensure_ascii=False))
        return 1
    entries = []
    for source in [*paths, *dict.fromkeys(args.url)]:
        label = str(source)
        print(json.dumps({'status': 'processing', 'input': label}, ensure_ascii=False), flush=True)
        try:
            if isinstance(source, str):
                snapshot, metadata = web.load(source, offline=args.offline)
                outcome = service.prepare_document(snapshot, metadata)
            elif source.suffix.lower() in DOCUMENT_SUFFIXES:
                outcome = service.prepare_document(source)
            elif source.suffix.lower() in MEDIA_SUFFIXES:
                outcome = service.prepare_media(source)
            else:
                raise PreprocessingError('UNSUPPORTED_INPUT', 'Định dạng đầu vào chưa được hỗ trợ.')
            entry = {'input': label, **outcome}
            print(json.dumps({'status': outcome['result']['status'], 'input': label,
                              'cache_hit': outcome['cache_hit'], 'output_dir': outcome['output_dir']},
                             ensure_ascii=False), flush=True)
        except Exception as exc:
            entry = {'input': label, 'error_code': getattr(exc, 'code', 'PREPROCESSING_FAILED'),
                     'error_type': type(exc).__name__, 'message': str(exc)}
            print(json.dumps({'status': 'failed', **entry}, ensure_ascii=False), flush=True)
        entries.append(entry)
    occurrences = defaultdict(list)
    for entry in entries:
        result = entry.get('result', {})
        if 'chunks_file' in result:
            path = Path(entry['output_dir']) / result['chunks_file']
            for line in path.read_text(encoding='utf-8').splitlines():
                chunk = json.loads(line)
                occurrences[chunk['content_hash']].append({'source_id': chunk['source_id'],
                                                         'chunk_id': chunk['id']})
    failed = sum('error_code' in entry for entry in entries)
    review_inputs = sum(e.get('result', {}).get('status') == 'needs_review' for e in entries)
    status = 'prepared'
    if review_inputs:
        status = 'needs_review'
    if failed:
        status = 'failed'
    summary = {'status': status, 'failed_inputs': failed,
               'review_inputs': review_inputs,
               'ocr_available': ocr is not None, 'offline': args.offline, 'entries': entries,
               'exact_duplicate_groups': [items for items in occurrences.values() if len(items) > 1]}
    report = args.output / f'batch-{uuid4().hex}.json'
    write_json(report, summary)
    write_json(args.output / 'latest.json', {'report': report.name})
    print(json.dumps({'status': summary['status'], 'report': str(report.resolve()),
                      'failed_inputs': failed, 'review_inputs': summary['review_inputs'],
                      'ocr_available': summary['ocr_available']}, ensure_ascii=False))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
