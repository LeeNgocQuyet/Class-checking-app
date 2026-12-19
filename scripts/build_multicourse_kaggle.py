"""Build Kaggle GPU notebook to run blind multi-model STT inference on the 30 Multi-Course Benchmark V3 clips."""
import json
from pathlib import Path
from build_phowhisper_demo import cell

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'notebooks' / 'multicourse-stt-v3'


def build():
    cells = [
        cell('markdown', '''
        # KLTN — Blind Multi-Model STT Inference trên 30 Đoạn Bài giảng Đa Môn (V3)

        - **Phạm vi:** 30 đoạn WAV ngắn (~26–30 giây/đoạn, căn chỉnh điểm nghỉ `Pause-VAD`) thuộc **3 môn học / 3 giảng viên độc lập**:
          1. **Giải tích 1** (`calculus`: 10 đoạn — 4 Dev + 6 Held-out Test)
          2. **Cấu trúc dữ liệu & Giải thuật** (`dsa`: 8 đoạn Held-out Test)
          3. **Đại số tuyến tính** (`linear_algebra`: 12 đoạn — 4 Dev + 8 Held-out Test từ 6 bài giảng khác chương)
        - **Tính khách quan (Double-blind):** Chạy suy luận trước khi gán nhãn (`reference_included=False`). Kết quả lưu tại `multicourse_v3_results.json`.
        '''),
        cell('code', r'''
        import gc
        import hashlib
        import json
        from pathlib import Path
        import platform
        import time
        import wave

        import numpy as np
        import soundfile as sf
        import torch
        import transformers
        from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor

        OUTPUT_DIR = Path('/kaggle/working/multicourse_stt_v3')
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

        assert torch.cuda.is_available(), 'Cần bật GPU T4 trên Kaggle.'
        gpu_name = torch.cuda.get_device_name(0)
        vram_gb = round(torch.cuda.get_device_properties(0).total_memory / (1024 ** 3), 2)
        print(f'GPU: {gpu_name} ({vram_gb} GB VRAM) | PyTorch: {torch.__version__} | Transformers: {transformers.__version__}')
        '''),
        cell('code', r'''
        def sha256_file(path: Path) -> str:
            h = hashlib.sha256()
            with path.open('rb') as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b''):
                    h.update(chunk)
            return h.hexdigest()

        def segment_audio_at_pauses(audio: np.ndarray, sr: int = 16000,
                                    min_sec: float = 11.0, max_sec: float = 22.0) -> list[tuple[int, int]]:
            total = len(audio)
            if total <= int(26.0 * sr):
                # Each clip in v3 is already ~25-30s pause-aligned, fits inside a single 30s Whisper window!
                # Split only if > 26s so we never approach the 30s boundary.
                return [(0, total)]
            segments = []
            cursor = 0
            hop_len = int(0.02 * sr)
            pause_win = int(0.20 * sr)
            while cursor < total:
                rem = total - cursor
                if rem <= int(max_sec * sr):
                    segments.append((cursor, total))
                    break
                search_start = cursor + int(min_sec * sr)
                search_end = min(total, cursor + int(max_sec * sr))
                region = audio[search_start:search_end]
                best_pos = search_end
                best_rms = float('inf')
                for offset in range(0, max(1, len(region) - pause_win), hop_len):
                    w = region[offset:offset + pause_win]
                    rms = float(np.sqrt(np.mean(w * w) + 1e-12))
                    if rms < best_rms:
                        best_rms = rms
                        best_pos = search_start + offset + (pause_win // 2)
                segments.append((cursor, best_pos))
                cursor = best_pos
            return segments

        manifests = list(Path('/kaggle/input').rglob('audio_manifest.json'))
        if not manifests:
            raise FileNotFoundError('Không tìm thấy audio_manifest.json trong /kaggle/input.')
        manifest_path = manifests[0]
        input_root = manifest_path.parent
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))

        clips_data = []
        for clip in manifest['clips']:
            wav_path = input_root / clip['file']
            assert wav_path.is_file(), f'Thiếu file {wav_path}'
            assert sha256_file(wav_path) == clip['audio_sha256']
            with wave.open(str(wav_path), 'rb') as wf:
                assert (wf.getframerate(), wf.getnchannels(), wf.getsampwidth()) == (16000, 1, 2)
                pcm = wf.readframes(wf.getnframes())
                assert hashlib.sha256(pcm).hexdigest() == clip['pcm_sha256']
            audio_arr, sr = sf.read(str(wav_path), dtype='float32')
            segs = segment_audio_at_pauses(audio_arr, sr=16000)
            clips_data.append({
                **clip,
                'array': audio_arr,
                'segments': segs,
            })
        print(f'Đã xác minh {len(clips_data)} đoạn WAV (tổng {sum(c["audio_seconds"] for c in clips_data):.1f}s).')
        '''),
        cell('code', r'''
        def transcribe_clip(model, processor, clip_dict: dict, num_beams: int = 5) -> str:
            sr = 16000
            audio = clip_dict['array']
            seg_texts = []
            for s_start, s_end in clip_dict['segments']:
                chunk = audio[s_start:s_end]
                rms = float(np.sqrt(np.mean(chunk * chunk) + 1e-12))
                if rms < 1e-4:
                    continue
                feats = processor(chunk, sampling_rate=sr, return_tensors='pt', return_attention_mask=True)
                input_features = feats.input_features.to(device='cuda:0', dtype=torch.float16)
                gen_kwargs = {
                    'language': 'vi',
                    'task': 'transcribe',
                    'do_sample': False,
                    'num_beams': num_beams,
                    'no_repeat_ngram_size': 4,
                }
                if 'attention_mask' in feats:
                    gen_kwargs['attention_mask'] = feats.attention_mask.to('cuda:0')
                pred_ids = model.generate(input_features, **gen_kwargs)
                decoded = processor.batch_decode(pred_ids, skip_special_tokens=True)[0].strip()
                seg_texts.append(decoded)
            return ' '.join(t for t in seg_texts if t).strip()

        MODELS = [
            {'key': 'phowhisper_base_vad', 'model_id': 'vinai/PhoWhisper-base', 'revision': '7ebdb9e88f5cc5271fb88f4d642c82ff9388650e', 'beams': 5},
            {'key': 'phowhisper_medium_vad', 'model_id': 'vinai/PhoWhisper-medium', 'revision': '55a7e3eb6c906de891f8f06a107754427dd3be79', 'beams': 5},
            {'key': 'whisper_small_vad', 'model_id': 'openai/whisper-small', 'revision': None, 'beams': 5},
            {'key': 'whisper_turbo_vad', 'model_id': 'openai/whisper-large-v3-turbo', 'revision': '41f01f3fe87f28c78e2fbf8b568835947dd65ed9', 'beams': 5},
        ]

        all_runs = []
        for spec in MODELS:
            mkey = spec['key']
            mid = spec['model_id']
            rev = spec['revision']
            print(f"\n==================== {mkey} ({mid}) ====================")
            gc.collect()
            torch.cuda.empty_cache()
            torch.cuda.reset_peak_memory_stats(0)

            load_t0 = time.perf_counter()
            try:
                proc_kw = {'revision': rev} if rev else {}
                mod_kw = {'dtype': torch.float16}
                if rev:
                    mod_kw['revision'] = rev
                processor = AutoProcessor.from_pretrained(mid, **proc_kw)
                model = AutoModelForSpeechSeq2Seq.from_pretrained(mid, **mod_kw).to('cuda:0')
                model.eval()
                torch.cuda.synchronize()
                load_sec = time.perf_counter() - load_t0

                clip_outputs = []
                total_inf = 0.0
                total_dur = 0.0
                for clip in clips_data:
                    torch.cuda.synchronize()
                    t0 = time.perf_counter()
                    with torch.inference_mode():
                        text = transcribe_clip(model, processor, clip, num_beams=spec['beams'])
                    torch.cuda.synchronize()
                    elapsed = time.perf_counter() - t0
                    rtf = elapsed / clip['audio_seconds']
                    total_inf += elapsed
                    total_dur += clip['audio_seconds']
                    clip_outputs.append({
                        'clip_index': clip['clip_index'],
                        'clip_code': clip['clip_code'],
                        'clip_id': clip['id'],
                        'course': clip['course'],
                        'split': clip['split'],
                        'file': clip['file'],
                        'source_file': clip['source_file'],
                        'start_seconds': clip['start_seconds'],
                        'end_seconds': clip['end_seconds'],
                        'audio_seconds': clip['audio_seconds'],
                        'audio_sha256': clip['audio_sha256'],
                        'pcm_sha256': clip['pcm_sha256'],
                        'inference_seconds': round(elapsed, 4),
                        'rtf': round(rtf, 6),
                        'transcription': text,
                    })
                    print(f"  [{clip['clip_code']} | {clip['course']}] ({elapsed:.2f}s): {text[:95]}...")

                peak_vram_mb = round(torch.cuda.max_memory_allocated(0) / (1024 ** 2), 2)
                all_runs.append({
                    'status': 'succeeded',
                    'key': mkey,
                    'model_id': mid,
                    'revision': rev or getattr(model.config, '_commit_hash', 'default'),
                    'num_beams': spec['beams'],
                    'model_load_seconds': round(load_sec, 4),
                    'total_audio_seconds': round(total_dur, 3),
                    'total_inference_seconds': round(total_inf, 4),
                    'mean_rtf': round(total_inf / total_dur, 6),
                    'peak_vram_mb': peak_vram_mb,
                    'clips': clip_outputs,
                })
            except Exception as exc:
                print(f"  [FAILED] {mkey}: {type(exc).__name__}: {exc}")
                all_runs.append({'status': 'failed', 'key': mkey, 'model_id': mid, 'error': str(exc)})
            finally:
                for vn in ('model', 'processor'):
                    if vn in locals():
                        del locals()[vn]
                gc.collect()
                torch.cuda.empty_cache()

            (OUTPUT_DIR / 'multicourse_v3_results.json').write_text(
                json.dumps({
                    'version': 3,
                    'environment': {
                        'python': platform.python_version(),
                        'torch': torch.__version__,
                        'transformers': transformers.__version__,
                        'gpu': gpu_name,
                        'vram_gb': vram_gb,
                        'dtype': 'float16',
                    },
                    'reference_used_for_inference': False,
                    'models': all_runs,
                }, ensure_ascii=False, indent=2) + '\n',
                encoding='utf-8',
            )

        print('\nHOÀN TẤT MULTICOURSE V3 INFERENCE.')
        '''),
    ]

    nb = {
        'metadata': {
            'kernelspec': {'display_name': 'Python 3', 'language': 'python', 'name': 'python3'},
            'language_info': {'name': 'python', 'pygments_lexer': 'ipython3'},
        },
        'nbformat': 4,
        'nbformat_minor': 5,
        'cells': cells,
    }
    metadata = {
        'id': 'quyetlengoc/kltn-multicourse-stt-v3-20261201',
        'title': 'KLTN MultiCourse STT V3 20261201',
        'code_file': 'multicourse-stt-v3.ipynb',
        'language': 'python',
        'kernel_type': 'notebook',
        'is_private': 'true',
        'enable_gpu': 'true',
        'enable_tpu': 'false',
        'enable_internet': 'true',
        'dataset_sources': ['quyetlengoc/kltn-multicourse-audio-v3'],
        'competition_sources': [],
        'kernel_sources': [],
        'model_sources': [],
    }
    DEST.mkdir(parents=True, exist_ok=True)
    (DEST / 'multicourse-stt-v3.ipynb').write_text(json.dumps(nb, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (DEST / 'kernel-metadata.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('Built MultiCourse V3 Kaggle notebook in', DEST)


if __name__ == '__main__':
    build()
