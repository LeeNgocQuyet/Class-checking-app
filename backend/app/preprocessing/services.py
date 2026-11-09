from dataclasses import asdict
from collections import Counter
import json
from pathlib import Path
import re
import unicodedata
import wave

from ..checkpoints import file_digest, fingerprint
from .domain import DocumentReader, MediaChunker, PageOcr, PreprocessingError
from .storage import ResultStore, copy_input


def normalize_text(raw: str, preserve_layout: bool = False) -> str:
    text = unicodedata.normalize('NFC', raw)
    text = ''.join(c if not unicodedata.category(c).startswith('C') or c in '\n\r\t'
                   else ' ' for c in text)
    if preserve_layout:
        return '\n'.join(line.rstrip() for line in text.splitlines()).strip('\n\r')
    return ' '.join(text.split())


def quality_issues(raw: str, minimum_characters: int) -> list[str]:
    issues = []
    if len(''.join(raw.split())) < minimum_characters:
        issues.append('sparse_text')
    if '\ufffd' in raw:
        issues.append('replacement_characters')
    if any(unicodedata.category(c) == 'Co' for c in raw):
        issues.append('private_use_characters')
    bad_controls = sum(unicodedata.category(c) == 'Cc' and c not in '\n\r\t' for c in raw)
    if bad_controls / max(1, len(raw)) > 0.01:
        issues.append('control_characters')
    return issues


def text_chunks(text: str, maximum_characters: int):
    start = 0
    while start < len(text):
        end = min(start + maximum_characters, len(text))
        if end < len(text):
            boundary = text.rfind(' ', start + maximum_characters // 2, end)
            if boundary > start:
                end = boundary
        yield start, end, text[start:end]
        start = end
        while start < len(text) and text[start].isspace():
            start += 1


def write_jsonl(path: Path, records: list[dict]) -> None:
    with path.open('w', encoding='utf-8', newline='\n') as stream:
        for record in records:
            stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + '\n')


def build_text_chunks(units: list[dict], maximum_characters: int) -> list[dict]:
    chunks = []
    first_occurrence = {}
    for unit in units:
        for start, end, content in text_chunks(unit['text'], maximum_characters):
            chunk_id = fingerprint({'unit_id': unit['id'], 'start': start, 'end': end})
            content_hash = fingerprint({'text': normalize_text(content)})
            chunks.append({'id': chunk_id, 'unit_id': unit['id'], 'source_id': unit['source_id'],
                           'page': unit['page'], 'section_path': unit['section_path'],
                           'kind': unit['kind'], 'start_char': start, 'end_char': end,
                           'text': content, 'content_hash': content_hash,
                           'duplicate_of': first_occurrence.get(content_hash),
                           'eligible_for_terminology': unit['eligible_for_terminology']})
            first_occurrence.setdefault(content_hash, chunk_id)
    return chunks


class PreprocessingService:
    def __init__(self, store: ResultStore, readers: dict[str, DocumentReader],
                 media: MediaChunker | None = None, ocr: PageOcr | None = None,
                 minimum_characters: int = 40, maximum_chunk_characters: int = 1200):
        if minimum_characters < 1 or maximum_chunk_characters < 100:
            raise ValueError('Invalid text quality/chunk limits')
        self.store = store
        self.readers = readers
        self.media = media
        self.ocr = ocr
        self.minimum_characters = minimum_characters
        self.maximum_chunk_characters = maximum_chunk_characters

    def prepare_document(self, source: Path, web_metadata: dict | None = None) -> dict:
        source = source.resolve()
        suffix = source.suffix.lower()
        if suffix not in self.readers:
            raise PreprocessingError('UNSUPPORTED_DOCUMENT', 'Hỗ trợ PDF và HTML trong phiên bản này.')
        digest = file_digest(source)
        source_info = {'file': source.name, 'sha256': digest, 'kind': suffix.lstrip('.')}
        if web_metadata:
            if digest != web_metadata.get('sha256'):
                raise PreprocessingError('SOURCE_HASH_MISMATCH', 'Snapshot HTML không khớp thông tin nguồn.')
            source_info.update({key: web_metadata[key] for key in ('url', 'final_url')})
        source_id = fingerprint(source_info)
        reader = self.readers[suffix]
        identity = {'processing_version': 4, 'source': source_info, 'reader': reader.identity,
                    'ocr': self.ocr.identity if self.ocr else None,
                    'minimum_characters': self.minimum_characters,
                    'maximum_chunk_characters': self.maximum_chunk_characters}

        def build(workspace):
            snapshot = copy_input(source, workspace, digest)
            parsed = reader.extract(snapshot)
            if not parsed.units:
                raise PreprocessingError('EMPTY_DOCUMENT', 'Tài liệu không có trang/đoạn có thể xử lý.')
            units = []
            for index, extracted in enumerate(parsed.units):
                raw = extracted.raw_text
                minimum = self.minimum_characters if suffix == '.pdf' else 1
                native_issues = quality_issues(raw, minimum)
                issues = list(native_issues)
                method = reader.identity['parser']
                ocr_text = None
                ocr_issues = None
                ocr_content_changes = []
                ocr_error = None
                if suffix == '.pdf' and native_issues:
                    if self.ocr is None:
                        issues.append('ocr_unavailable')
                    else:
                        image = workspace / f'page-{extracted.page:05d}.png'
                        try:
                            reader.render_page(snapshot, extracted.page, image)
                            ocr_text = self.ocr.extract(image)
                            ocr_issues = quality_issues(ocr_text, self.minimum_characters)
                            native_numbers = Counter(re.findall(r'\d+', extracted.raw_text))
                            ocr_numbers = Counter(re.findall(r'\d+', ocr_text))
                            if native_numbers - ocr_numbers:
                                ocr_content_changes.append('numeric_content_changed')
                            if (ocr_text.strip() and not ocr_content_changes
                                    and len(ocr_issues) < len(native_issues)):
                                raw, issues = ocr_text, ocr_issues
                                method = self.ocr.identity['engine']
                                issues = [*issues, 'ocr_requires_review']
                        except PreprocessingError as exc:
                            issues.append('ocr_failed')
                            ocr_error = exc.code
                text = normalize_text(raw, preserve_layout=extracted.kind == 'code')
                unit_id = fingerprint({'source_id': source_id, 'unit': index})
                unit = {**asdict(extracted), 'id': unit_id, 'source_id': source_id,
                        'native_text': extracted.raw_text, 'ocr_text': ocr_text,
                        'raw_text': raw, 'text': text, 'method': method,
                        'native_quality_issues': native_issues, 'quality_issues': issues,
                        'ocr_quality_issues': ocr_issues,
                        'ocr_content_changes': ocr_content_changes,
                        'ocr_error': ocr_error, 'eligible_for_terminology': not issues}
                units.append(unit)
            chunks = build_text_chunks(units, self.maximum_chunk_characters)
            write_jsonl(workspace / 'units.jsonl', units)
            write_jsonl(workspace / 'chunks.jsonl', chunks)
            review = [u['id'] for u in units if u['quality_issues']]
            return {'status': 'needs_review' if review else 'prepared', 'source_id': source_id,
                    'source': source_info, 'web_metadata': web_metadata,
                    'snapshot': snapshot.relative_to(workspace).as_posix(), 'title': parsed.title,
                    'unit_count': len(units), 'chunk_count': len(chunks),
                    'review_unit_ids': review, 'reader': reader.identity,
                    'ocr': self.ocr.identity if self.ocr else None,
                    'quality_check': 'heuristic_requires_human_validation',
                    'units_file': 'units.jsonl', 'chunks_file': 'chunks.jsonl'}

        return self.store.execute('documents', identity, build)

    def prepare_media(self, source: Path) -> dict:
        if self.media is None:
            raise PreprocessingError('MEDIA_UNAVAILABLE', 'Chưa cấu hình adapter xử lý audio.')
        source = source.resolve()
        digest = file_digest(source)
        source_info = {'file': source.name, 'sha256': digest}
        identity = {'processing_version': 1, 'source': source_info, 'adapter': self.media.identity}

        def build(workspace):
            snapshot = copy_input(source, workspace, digest)
            paths = self.media.chunks(snapshot, workspace / 'audio')
            if not paths:
                raise PreprocessingError('EMPTY_AUDIO', 'Không có audio sau khi chuẩn hóa.')
            chunks = []
            total_frames = 0
            for index, path in enumerate(paths):
                if not path.resolve().is_relative_to(workspace.resolve()):
                    raise PreprocessingError('INVALID_AUDIO_PATH', 'Audio chunk nằm ngoài workspace.')
                with wave.open(str(path), 'rb') as audio:
                    if (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) != (16000, 1, 2):
                        raise PreprocessingError('INVALID_AUDIO', 'Yêu cầu audio mono 16 kHz PCM16.')
                    frames = audio.getnframes()
                    actual_bytes = 0
                    while data := audio.readframes(16000):
                        actual_bytes += len(data)
                    if frames <= 0 or actual_bytes != frames * 2:
                        raise PreprocessingError('INVALID_AUDIO', 'Audio chunk rỗng hoặc thiếu dữ liệu PCM.')
                chunks.append({'index': index, 'file': path.relative_to(workspace).as_posix(),
                               'sha256': file_digest(path), 'frames': frames,
                               'start_seconds': total_frames / 16000,
                               'end_seconds': (total_frames + frames) / 16000})
                total_frames += frames
            return {'status': 'prepared', 'source': source_info,
                    'source_id': fingerprint(source_info), 'adapter': self.media.identity,
                    'snapshot': snapshot.relative_to(workspace).as_posix(),
                    'sample_rate': 16000, 'channels': 1, 'sample_width': 2,
                    'total_frames': total_frames, 'audio_seconds': total_frames / 16000,
                    'chunk_count': len(chunks), 'chunks': chunks}

        return self.store.execute('media', identity, build)
