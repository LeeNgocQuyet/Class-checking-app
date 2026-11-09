import csv
import hashlib
import html
import json
import math
from pathlib import Path
from uuid import uuid4
import wave

from ..checkpoints import file_digest, fingerprint
from .corpus import read_batch
from .domain import PreprocessingError
from .review import spreadsheet_text
from .storage import ResultStore, publish_directory, write_json


def audio_interval(folder: Path, media: dict, start: int, end: int) -> bytes:
    parts = []
    position = 0
    for chunk in media['chunks']:
        next_position = position + chunk['frames']
        first, last = max(start, position), min(end, next_position)
        if first < last:
            path = folder / chunk['file']
            if not path.resolve().is_relative_to(folder.resolve()):
                raise PreprocessingError('PILOT_SOURCE_INVALID', 'Audio chunk nằm ngoài thư mục nguồn.')
            with wave.open(str(path), 'rb') as audio:
                if (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) != (16000, 1, 2):
                    raise PreprocessingError('PILOT_SOURCE_INVALID', 'Audio nguồn cần mono 16 kHz PCM16.')
                audio.setpos(first - position)
                samples = audio.readframes(last - first)
            if len(samples) != (last - first) * 2:
                raise PreprocessingError('PILOT_SOURCE_INVALID', 'Audio nguồn thiếu mẫu trong đoạn đã chọn.')
            parts.append(samples)
        position = next_position
        if position >= end:
            break
    content = b''.join(parts)
    if len(content) != (end - start) * 2:
        raise PreprocessingError('PILOT_SOURCE_INVALID', 'Không lấy đủ khoảng audio yêu cầu.')
    return content


def prepare_pilot(root: Path, output: Path, starts: list[float], seconds: float = 60) -> dict:
    root, output = root.resolve(), output.resolve()
    if output.exists():
        raise PreprocessingError('PILOT_EXISTS', 'Thư mục pilot đã tồn tại. Chọn thư mục mới để giữ bản chép lời.')
    if (not starts or not math.isfinite(seconds) or not 0 < seconds <= 60
            or any(not math.isfinite(start) or start < 0 for start in starts)
            or len(set(starts)) != len(starts)):
        raise PreprocessingError('PILOT_INTERVAL_INVALID', 'Cần các mốc khác nhau và thời lượng dương tối đa 60 giây.')
    batch_name, batch = read_batch(root)
    store = ResultStore(root)
    sources = []
    for entry in batch['entries']:
        if 'audio_seconds' in entry.get('result', {}):
            folder, media = store.read('media', entry['request_key'])
            sources.append((entry['request_key'], folder, media))
    if not sources:
        raise PreprocessingError('PILOT_MEDIA_MISSING', 'Batch thiếu media đã chuẩn hóa. Chạy tiền xử lý kèm video trước.')
    output.parent.mkdir(parents=True, exist_ok=True)
    workspace = output.parent / f'.pilot-{uuid4().hex}.pending'
    workspace.mkdir()
    (workspace / 'audio').mkdir()
    (workspace / 'references').mkdir()
    clips = []
    sections = []
    for source_key, folder, media in sources:
        for offset in starts:
            start, end = round(offset * 16000), round((offset + seconds) * 16000)
            if end > media['total_frames'] or start >= end:
                raise PreprocessingError('PILOT_INTERVAL_INVALID', 'Mốc audio nằm ngoài thời lượng nguồn.')
            content = audio_interval(folder, media, start, end)
            index = len(clips) + 1
            filename = f'clip-{index:02d}.wav'
            path = workspace / 'audio' / filename
            with wave.open(str(path), 'wb') as audio:
                audio.setnchannels(1)
                audio.setsampwidth(2)
                audio.setframerate(16000)
                audio.writeframes(content)
            reference = f'references/clip-{index:02d}.txt'
            (workspace / reference).write_text('', encoding='utf-8')
            clip = {'id': 'clip-' + fingerprint({'source_key': source_key, 'start_frame': start, 'end_frame': end}),
                    'file': f'audio/{filename}', 'reference_file': reference,
                    'source_request_key': source_key, 'source_id': media['source_id'],
                    'source_file': media['source']['file'], 'source_sha256': media['source']['sha256'],
                    'start_frame': start, 'end_frame': end, 'start_seconds': start / 16000,
                    'end_seconds': end / 16000, 'audio_seconds': (end - start) / 16000,
                    'audio_sha256': file_digest(path), 'pcm_sha256': hashlib.sha256(content).hexdigest()}
            clips.append(clip)
            sections.append(f'<section><h2>Đoạn {index:02d}</h2><p>{html.escape(clip["source_file"])}</p>'
                            f'<p>Mốc audio chuẩn hóa {clip["start_seconds"]:g}–{clip["end_seconds"]:g} giây.</p>'
                            f'<audio controls preload="none" src="audio/{filename}"></audio>'
                            f'<p>Ghi lời đọc vào {reference} và xác nhận trong annotations.csv.</p></section>')
    manifest = {'version': 1, 'data_role': 'development_pilot', 'sample_rate': 16000,
                'channels': 1, 'sample_width': 2, 'source_batch': batch_name,
                'timeline': 'normalized_audio_seconds', 'selection': 'fixed_requested_windows',
                'utterance_boundaries_reviewed': False, 'reference_use': 'evaluation_only', 'clips': clips}
    write_json(workspace / 'manifest.json', manifest)
    fields = ['clip_id', 'source_file', 'start_seconds', 'end_seconds', 'audio_reviewed',
              'reference_status', 'speaker_id', 'suspected_speaker_error', 'notes']
    with (workspace / 'annotations.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for clip in clips:
            writer.writerow({'clip_id': clip['id'], 'source_file': spreadsheet_text(clip['source_file']),
                             'start_seconds': clip['start_seconds'], 'end_seconds': clip['end_seconds'],
                             'audio_reviewed': 'no', 'reference_status': 'pending',
                             'suspected_speaker_error': 'unknown'})
    page = '''<!doctype html><html lang="vi"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Audio pilot STT</title>
<style>body{font:17px/1.6 "Segoe UI",sans-serif;max-width:1000px;margin:30px auto;padding:16px}
section{border:1px solid #d7dce2;border-radius:8px;padding:18px;margin:18px 0}audio{width:100%}</style>
<h1>Audio pilot để chép lời</h1><p>Nghe và điền các file references/*.txt.
Các file đang để trống. Mốc cắt theo thời gian cố định, cần nghe kiểm tra ranh giới từ.</p>
<p>Giữ nguyên lời nói thực tế. Ghi nghi vấn nói nhầm và chỗ nghe chưa rõ vào annotations.csv.</p>
'''
    (workspace / 'listen.html').write_text(page + '\n'.join(sections) + '</html>\n', encoding='utf-8')
    instructions = '''# Chép lời audio pilot

1. Mở listen.html bằng Chrome và nghe từng đoạn. Có thể mở WAV riêng bằng trình phát audio.
2. Điền lời đọc thực tế vào references/clip-XX.txt tương ứng bằng VS Code hoặc trình soạn thảo UTF-8.
3. Giữ từ lặp, ngập ngừng và chỗ nói nhầm. Ghi phần hiệu đính kiến thức riêng trong notes.
4. Thống nhất cách viết số, tên chữ cái, ký hiệu và thuật ngữ Anh–Việt. Ghi quy ước trong notes.
5. Ghi chỗ chưa nghe rõ trong notes và giữ reference_status=pending khi còn cần xác minh.
6. Sau khi nghe và xác nhận bản chép, đặt audio_reviewed=yes và reference_status=confirmed.
7. Điền speaker_id nếu xác định được người nói. suspected_speaker_error nhận unknown, yes hoặc no.

Các mốc cắt là cửa sổ thời gian cố định. Nếu ranh giới cắt vào từ, ghi rõ trong notes.
Thời gian thuộc audio đã chuẩn hóa. Đây là pilot phát triển, cần thiết kế tập đánh giá độc lập
theo video/người nói khi có thêm dữ liệu. Reference chỉ dùng để đánh giá.
'''
    (workspace / 'INSTRUCTIONS.md').write_text(instructions, encoding='utf-8')
    publish_directory(workspace, output)
    return {'status': 'pending_reference', 'clip_count': len(clips),
            'total_audio_seconds': sum(clip['audio_seconds'] for clip in clips), 'output_dir': str(output)}


def check_pilot(root: Path) -> dict:
    root = root.resolve()
    try:
        manifest = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
        if not manifest['clips']:
            raise ValueError('Empty pilot')
        with (root / 'annotations.csv').open(encoding='utf-8-sig', newline='') as stream:
            annotations = list(csv.DictReader(stream))
        by_id = {row['clip_id']: row for row in annotations}
        if len(by_id) != len(annotations) or set(by_id) != {clip['id'] for clip in manifest['clips']}:
            raise ValueError('Annotation IDs mismatch')
        outcomes = []
        for clip in manifest['clips']:
            audio_path, reference_path = root / clip['file'], root / clip['reference_file']
            if not audio_path.resolve().is_relative_to(root) or not reference_path.resolve().is_relative_to(root):
                raise ValueError('Invalid clip path')
            if file_digest(audio_path) != clip['audio_sha256']:
                raise ValueError('Audio checksum mismatch')
            with wave.open(str(audio_path), 'rb') as audio:
                if (audio.getframerate(), audio.getnchannels(), audio.getsampwidth(), audio.getnframes()) != (
                        16000, 1, 2, clip['end_frame'] - clip['start_frame']):
                    raise ValueError('Audio format mismatch')
                pcm = audio.readframes(audio.getnframes())
                if hashlib.sha256(pcm).hexdigest() != clip['pcm_sha256']:
                    raise ValueError('PCM checksum mismatch')
            row = by_id[clip['id']]
            if (row['source_file'] != spreadsheet_text(clip['source_file']) or float(row['start_seconds']) != clip['start_seconds']
                    or float(row['end_seconds']) != clip['end_seconds']):
                raise ValueError('Annotation source mismatch')
            if (row['audio_reviewed'] not in {'yes', 'no'} or row['reference_status'] not in {'pending', 'confirmed'}
                    or row['suspected_speaker_error'] not in {'unknown', 'yes', 'no'}):
                raise ValueError('Invalid annotation status')
            reference_bytes = reference_path.read_bytes()
            reference = reference_bytes.decode('utf-8-sig')
            ready = bool(reference.strip()) and row['audio_reviewed'] == 'yes' and row['reference_status'] == 'confirmed'
            outcomes.append({'clip_id': clip['id'], 'ready': ready,
                             'reference_sha256': hashlib.sha256(reference_bytes).hexdigest(),
                             'reference_characters': len(reference.strip())})
        return {'status': 'reference_ready' if all(row['ready'] for row in outcomes) else 'pending_reference',
                'clip_count': len(outcomes), 'ready_count': sum(row['ready'] for row in outcomes), 'clips': outcomes}
    except (OSError, ValueError, KeyError, TypeError, wave.Error) as exc:
        raise PreprocessingError('PILOT_INVALID', 'Bộ pilot thiếu file, sai hash hoặc nhãn không khớp audio.') from exc
