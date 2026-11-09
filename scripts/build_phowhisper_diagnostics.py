"""Build an isolated decoding diagnostic; do not modify the demo or baseline."""
import json
from pathlib import Path
from build_phowhisper_demo import cell, notebook

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'notebooks' / 'phowhisper-diagnostics'


def build():
    base = notebook()
    # Reuse dependency installation, input/provenance checks and model loading.
    # Stop before the regular demo's run_demo() and repeated inference cells.
    cells = []
    for current in base['cells']:
        if current['cell_type'] == 'markdown' and current['source'].startswith('## 4. Demo'):
            break
        cells.append(current)
    cells[0] = cell('markdown', '''
        # PhoWhisper-base — chẩn đoán sai nội dung, 05/11/2026

        Người dùng báo transcript demo v2 sai khoảng 70% theo nghe đối chiếu.
        Đây chưa phải WER đo được. Notebook này giữ nguyên audio/model để thử
        ba cấu hình giải mã, không chọn cấu hình tốt nhất khi chưa có ground truth.
        Không dùng prompt thuật ngữ, sửa tay transcript hoặc fine-tuning.
        Baseline gốc và notebook demo v2 giữ nguyên.
        ''')
    config = next(c for c in cells if c['cell_type'] == 'code' and 'MODEL_ID =' in c['source'])
    config['source'] = config['source'].replace("/kaggle/working/phowhisper_demo", "/kaggle/working/phowhisper_diagnostics")
    cells.extend([
        cell('markdown', '''
        ## Ba đối chứng trên cùng audio thật

        - A: pipeline cửa sổ 25 giây, tự nhận diện ngôn ngữ như demo v2.
        - B: cùng pipeline/cửa sổ; chỉ định language='vi', task='transcribe'.
        - C: processor + model.generate trực tiếp trên từng đoạn 20 giây,
          language='vi', task='transcribe', greedy, không overlap, không ghép
          bằng thuật toán pipeline. Ranh giới 20 giây có thể cắt câu và gây lỗi.

        C thay đổi cả cách chia đoạn và API giải mã; chưa thể quy kết tác động
        cho một tham số riêng lẻ. Thời gian bao gồm các lần gọi theo thứ tự, có
        hiệu ứng warm-up; không dùng để tuyên bố cấu hình nào nhanh hơn.
        ''') ,
        cell('code', r'''
        import copy

        diagnostic_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8]
        diagnostic_dir = RESULTS_ROOT / diagnostic_id
        diagnostic_dir.mkdir()
        effective_generation = model.generation_config.to_dict()
        write_json(diagnostic_dir / 'generation_config.json', effective_generation)
        variants = [
            {'name': 'A_pipeline25_auto', 'kind': 'pipeline', 'generate_kwargs': {}},
            {'name': 'B_pipeline25_vi', 'kind': 'pipeline',
             'generate_kwargs': {'language': 'vi', 'task': 'transcribe'}},
            {'name': 'C_direct20_vi_greedy', 'kind': 'direct',
             'generate_kwargs': {'language': 'vi', 'task': 'transcribe', 'do_sample': False, 'num_beams': 1}},
        ]
        outputs = []
        for variant in variants:
            print('\nĐang chạy cấu hình:', variant['name'])
            original_generation = copy.deepcopy(model.generation_config)
            torch.cuda.synchronize()
            started = time.perf_counter()
            segments = []
            try:
                with torch.inference_mode():
                    if variant['kind'] == 'pipeline':
                        response = asr({'array': audio.copy(), 'sampling_rate': sample_rate},
                            chunk_length_s=25, generate_kwargs=variant['generate_kwargs'])
                        transcript = response['text'].strip()
                    else:
                        for start_sample in range(0, len(audio), 20 * sample_rate):
                            excerpt = audio[start_sample:start_sample + 20 * sample_rate]
                            features = processor(excerpt, sampling_rate=sample_rate,
                                                 return_tensors='pt', return_attention_mask=True)
                            inputs = features.input_features.to(device='cuda:0', dtype=torch.float16)
                            kwargs = dict(variant['generate_kwargs'])
                            if 'attention_mask' in features:
                                kwargs['attention_mask'] = features.attention_mask.to('cuda:0')
                            ids = model.generate(inputs, **kwargs)
                            decoded = processor.batch_decode(ids, skip_special_tokens=True)[0].strip()
                            segments.append({'start': start_sample/sample_rate,
                                'end': (start_sample+len(excerpt))/sample_rate, 'text': decoded})
                        transcript = ' '.join(s['text'] for s in segments).strip()
                torch.cuda.synchronize()
                elapsed = time.perf_counter() - started
                if not transcript:
                    raise ValueError('Empty transcript')
                row = {'status': 'succeeded', 'name': variant['name'],
                    'generate_kwargs': variant['generate_kwargs'], 'segments': segments,
                    'transcription': transcript, 'replacement_characters': transcript.count('\ufffd'),
                    'inference_seconds': elapsed, 'rtf': elapsed/audio_seconds,
                    'ground_truth_available': False, 'wer': None, 'cer': None}
                (diagnostic_dir / (variant['name']+'.txt')).write_text(transcript+'\n', encoding='utf-8')
                print(transcript)
                print(f'Thời gian: {elapsed:.2f}s | RTF: {elapsed/audio_seconds:.3f}')
            except Exception as exc:
                row = {'status': 'failed', 'name': variant['name'],
                       'generate_kwargs': variant['generate_kwargs'], 'exception_type': type(exc).__name__}
                print('Cấu hình thất bại:', type(exc).__name__, '; không tạo transcript thay thế.')
            finally:
                model.generation_config = original_generation
            outputs.append(row)
            write_json(diagnostic_dir / 'diagnostics.json', {
                'diagnostic_id': diagnostic_id, 'environment': environment,
                'input_file': INPUT_PATH.name, 'input_sha256': digest(INPUT_PATH),
                'prepared_audio_sha256': digest(AUDIO_PATH), 'audio_seconds': audio_seconds,
                'input_start_seconds': START_SECONDS,
                'source_manifest': source_manifest, 'variants': outputs,
                'quality_status': 'unverified_pending_ground_truth',
                'timing_note': 'Sequential diagnostic calls include warm-up effects; not a speed benchmark.'})
        shutil.copyfile(AUDIO_PATH, diagnostic_dir / 'demo_audio.wav')
        display(FileLink(str(diagnostic_dir / 'diagnostics.json')))
        display(FileLink(str(diagnostic_dir / 'demo_audio.wav')))
        if not any(row['status'] == 'succeeded' for row in outputs):
            fail('diagnostics', 'Tất cả cấu hình giải mã thất bại; xem diagnostics.json.')
        ''')
    ])
    base['cells'] = cells
    metadata = json.loads((ROOT/'notebooks/phowhisper-demo/kernel-metadata.json').read_text())
    metadata.update(id='quyetlengoc/kltn-phowhisper-diagnostics-20261105',
                    title='KLTN PhoWhisper Diagnostics 20261105', code_file='phowhisper-diagnostics.ipynb')
    return base, metadata


def main():
    base, metadata = build()
    DEST.mkdir(parents=True, exist_ok=True)
    (DEST/'phowhisper-diagnostics.ipynb').write_text(json.dumps(base, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    (DEST/'kernel-metadata.json').write_text(json.dumps(metadata, indent=2)+'\n', encoding='utf-8')
    print('Isolated diagnostics built; all code cells compile; no upload or inference performed by builder.')


if __name__ == '__main__':
    main()
