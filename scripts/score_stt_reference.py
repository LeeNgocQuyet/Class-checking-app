"""Score an aligned diagnostic clip, keeping reference annotations explicit."""
import argparse
import hashlib
import html
import importlib.metadata
import json
from pathlib import Path
import re
import shutil
import unicodedata
import wave

import jiwer


def normalize(text):
    """Same general rule for reference/hypothesis; no domain term corrections."""
    text = unicodedata.normalize('NFC', text).lower()
    text = ''.join(' ' if unicodedata.category(ch)[0] in ('P', 'S') else ch for ch in text)
    return re.sub(r'\s+', ' ', text).strip()


def measure(reference, hypothesis):
    ref, hyp = normalize(reference), normalize(hypothesis)
    if not ref:
        raise ValueError('Reference is empty after normalization')
    words = jiwer.process_words(ref, hyp)
    chars = jiwer.process_characters(ref, hyp)
    return {
        'wer': words.wer, 'cer': chars.cer,
        'reference_tokens': len(ref.split()), 'hypothesis_tokens': len(hyp.split()),
        'substitutions': words.substitutions, 'deletions': words.deletions,
        'insertions': words.insertions, 'hits': words.hits,
        'reference_normalized': ref, 'hypothesis_normalized': hyp,
        'alignment': jiwer.visualize_alignment(words),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('diagnostics', type=Path)
    parser.add_argument('--reference-dir', type=Path, default=Path('data/references'))
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    data = json.loads(args.diagnostics.read_text(encoding='utf-8'))
    if data['audio_seconds'] != 31 or data.get('input_start_seconds') != 0:
        raise ValueError('This reference covers 0-31 seconds; refusing to score a different clip length')
    original = Path('data/kaggle-demo-input/lecture_demo_60s.wav')
    if hashlib.sha256(original.read_bytes()).hexdigest() != data['input_sha256']:
        raise ValueError('Diagnostic parent input does not match the referenced audio')
    actual_audio = args.diagnostics.parent/'demo_audio.wav'
    with wave.open(str(original)) as source, wave.open(str(actual_audio)) as actual:
        if (actual.getframerate(), actual.getnchannels(), actual.getsampwidth(), actual.getnframes()) != (16000, 1, 2, 31*16000):
            raise ValueError('Prepared audio format or duration does not match the reference interval')
        if actual.readframes(actual.getnframes()) != source.readframes(31*16000):
            raise ValueError('Prepared audio is not the exact first 31 seconds of the referenced input')
    if hashlib.sha256(actual_audio.read_bytes()).hexdigest() != data['prepared_audio_sha256']:
        raise ValueError('Prepared audio hash differs from diagnostic metadata')
    references = {
        'user_literal': args.reference_dir/'lecture_demo_00_31.raw.txt',
        'spoken_confirmed': args.reference_dir/'lecture_demo_00_31.spoken.txt',
    }
    report = {
        'audio_seconds': 31, 'input_sha256': data['input_sha256'],
        'prepared_audio_sha256': data['prepared_audio_sha256'],
        'jiwer_version': importlib.metadata.version('jiwer'),
        'normalization': 'NFC, lowercase, Unicode punctuation/symbols replaced with spaces, collapse whitespace; keep Vietnamese accents and digits; CER includes normalized spaces',
        'word_unit': 'Whitespace-delimited tokens, often syllables in Vietnamese; no word segmentation',
        'reference_note': 'Literal contains mathematical symbols/annotations. Spoken math readings confirmed by user. 31-second endpoint is user-stated, not independently word-aligned. Error rates are not semantic correctness percentages.',
        'data_role': 'Diagnostic/development sample, not held-out model-selection evidence',
        'reference_sha256': {name: hashlib.sha256(path.read_bytes()).hexdigest() for name,path in references.items()},
        'variants': []}
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for variant in data['variants']:
        if variant['status'] != 'succeeded':
            report['variants'].append({'name': variant['name'], 'status': variant['status']})
            continue
        row = {'name': variant['name'], 'status': 'succeeded', 'transcription': variant['transcription'],
               'model': variant.get('model_id', data['environment']['model']),
               'model_revision': variant.get('model_revision', data['environment']['model_revision']),
               'inference_seconds': variant['inference_seconds'], 'rtf': variant['rtf'], 'scores': {}}
        for label, path in references.items():
            score = measure(path.read_text(encoding='utf-8'), variant['transcription'])
            (args.output_dir/f'{variant["name"]}.{label}.alignment.txt').write_text(score.pop('alignment'), encoding='utf-8')
            row['scores'][label] = score
        report['variants'].append(row)
    output = args.output_dir/'scores.json'
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    shutil.copyfile(actual_audio, args.output_dir/'audio_0_31.wav')
    rows, transcripts = [], []
    for variant in report['variants']:
        name = html.escape(variant['name'])
        if variant['status'] != 'succeeded':
            rows.append(f'<tr><td>{name}</td><td colspan="4">Inference thất bại</td></tr>')
            continue
        score = variant['scores']['spoken_confirmed']
        literal = variant['scores']['user_literal']
        rows.append(f'<tr><td>{name}</td><td>{score["wer"]:.2%}</td><td>{score["cer"]:.2%}</td>'
                    f'<td>{score["substitutions"]}/{score["deletions"]}/{score["insertions"]}</td>'
                    f'<td>{literal["wer"]:.2%} / {literal["cer"]:.2%}</td></tr>')
        transcripts.append(f'<section><h2>{name}</h2><p>{html.escape(variant["model"])}</p>'
                           f'<p style="white-space:pre-wrap">{html.escape(variant["transcription"])}</p>'
                           f'<a href="{name}.spoken_confirmed.alignment.txt">Đối chiếu từng token</a></section>')
    spoken = references['spoken_confirmed'].read_text(encoding='utf-8')
    raw = references['user_literal'].read_text(encoding='utf-8')
    page = f'''<!doctype html><html lang="vi"><meta charset="utf-8">
    <title>Đối chiếu STT — audio 0–31 giây</title>
    <body style="font:17px/1.6 sans-serif;max-width:1200px;margin:32px auto;padding:20px">
    <h1>Đối chiếu STT trên cùng đoạn 0–31 giây</h1>
    <p>Đây là kết quả thực nghiệm đã lưu. Reference do người dùng cung cấp và
    xác nhận cách đọc công thức; không đưa reference vào inference.</p>
    <audio controls src="audio_0_31.wav"></audio>
    <p>WER theo token cách nhau bằng khoảng trắng, giữ dấu tiếng Việt; CER gồm
    khoảng trắng đã chuẩn hóa. S/D/I là thay/thiếu/thêm. Các tỷ lệ không phải
    phần trăm sai về ngữ nghĩa. Ký hiệu toán/cách viết chữ cái vẫn ảnh hưởng điểm.</p>
    <table border="1" cellpadding="8" style="border-collapse:collapse"><thead><tr>
    <th>Cấu hình</th><th>WER: lời đọc</th><th>CER: lời đọc</th><th>S/D/I</th>
    <th>WER / CER: bản ký hiệu</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
    <h2>Reference lời đọc đã xác nhận</h2><p>{html.escape(spoken)}</p>
    <details><summary>Bản người dùng gửi nguyên văn</summary><p>{html.escape(raw)}</p></details>
    {''.join(transcripts)}
    <p>Chỉ một mẫu chẩn đoán, mốc kết thúc theo người dùng; chưa phải benchmark
    độc lập hoặc kết luận model tốt nhất. Thời gian các cấu hình chạy nối tiếp
    chịu hiệu ứng warm-up, không dùng để xếp hạng tốc độ.</p></body></html>'''
    (args.output_dir/'comparison.html').write_text(page, encoding='utf-8')
    print(json.dumps({v['name']: {label: {'wer': s['wer'], 'cer': s['cer'], 'S': s['substitutions'], 'D': s['deletions'], 'I': s['insertions'], 'N': s['reference_tokens']} for label,s in v.get('scores',{}).items()} for v in report['variants']}, indent=2))
    print('Saved:', output)


if __name__ == '__main__':
    main()
