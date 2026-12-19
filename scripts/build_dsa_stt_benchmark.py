"""Build the Kaggle GPU multi-model STT benchmark notebook for the 6 DSA pilot clips."""
import json
from pathlib import Path
from build_phowhisper_demo import cell

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'notebooks' / 'dsa-stt-benchmark'


def build():
    cells = [
        cell('markdown', '''
        # KLTN — Benchmark Đa Mô hình STT trên 6 Đoạn Audio Bài giảng DSA (360 giây)

        - **Mục tiêu:** Chạy inference khách quan trên cùng 6 đoạn audio bài giảng Cấu trúc dữ liệu & Giải thuật (`clip-01.wav` đến `clip-06.wav`, tổng 360 giây, mono 16 kHz PCM16).
        - **Các mô hình Pretrained so sánh trên cùng GPU T4 (FP16):**
          1. `vinai/PhoWhisper-base`
          2. `vinai/PhoWhisper-medium`
          3. `openai/whisper-small`
          4. `openai/whisper-large-v3-turbo`
        - **Nguyên tắc:** Không đưa ground-truth reference vào dataset, notebook hay prompt. Kết quả lưu thành `benchmark_results.json` để tải về chấm `WER`, `CER`, `TER (Term Error Rate)`, `WWER (Weighted WER)` và `RTF` tại local.
        '''),
        cell('code', r'''
        import gc
        import hashlib
        import json
        import os
        from pathlib import Path
        import platform
        import time
        import wave

        import numpy as np
        import soundfile as sf
        import torch
        import transformers
        from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor, pipeline

        OUTPUT_DIR = Path('/kaggle/working/dsa_stt_benchmark')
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
            assert sha256_file(wav_path) == clip['audio_sha256'], f'Sai SHA256 cho {wav_path}'
            with wave.open(str(wav_path), 'rb') as wf:
                assert (wf.getframerate(), wf.getnchannels(), wf.getsampwidth()) == (16000, 1, 2)
                pcm = wf.readframes(wf.getnframes())
                assert hashlib.sha256(pcm).hexdigest() == clip['pcm_sha256']
            audio_arr, sr = sf.read(str(wav_path), dtype='float32')
            assert sr == 16000
            clips_data.append({
                'clip_index': clip['clip_index'],
                'id': clip['id'],
                'file': clip['file'],
                'source_file': clip['source_file'],
                'start_seconds': clip['start_seconds'],
                'end_seconds': clip['end_seconds'],
                'audio_seconds': clip['audio_seconds'],
                'audio_sha256': clip['audio_sha256'],
                'pcm_sha256': clip['pcm_sha256'],
                'array': audio_arr,
            })
        print(f'Đã xác minh {len(clips_data)} đoạn WAV (tổng {sum(c["audio_seconds"] for c in clips_data):.1f}s).')
        '''),
        cell('code', r'''
        MODELS = [
            {
                'key': 'phowhisper_base',
                'model_id': 'vinai/PhoWhisper-base',
                'revision': '7ebdb9e88f5cc5271fb88f4d642c82ff9388650e',
                'use_safetensors': False,
            },
            {
                'key': 'phowhisper_medium',
                'model_id': 'vinai/PhoWhisper-medium',
                'revision': '55a7e3eb6c906de891f8f06a107754427dd3be79',
                'use_safetensors': False,
            },
            {
                'key': 'whisper_small',
                'model_id': 'openai/whisper-small',
                'revision': None,
                'use_safetensors': True,
            },
            {
                'key': 'whisper_large_v3_turbo',
                'model_id': 'openai/whisper-large-v3-turbo',
                'revision': '41f01f3fe87f28c78e2fbf8b568835947dd65ed9',
                'use_safetensors': True,
            },
        ]

        GEN_KWARGS = {'language': 'vi', 'task': 'transcribe', 'do_sample': False, 'num_beams': 1}
        model_runs = []

        for spec in MODELS:
            key = spec['key']
            model_id = spec['model_id']
            rev = spec['revision']
            print(f'\n==================== {key} ({model_id}) ====================')
            gc.collect()
            torch.cuda.empty_cache()
            torch.cuda.reset_peak_memory_stats(0)

            load_start = time.perf_counter()
            try:
                proc_kwargs = {'revision': rev} if rev else {}
                mod_kwargs = {'dtype': torch.float16}
                if rev:
                    mod_kwargs['revision'] = rev
                processor = AutoProcessor.from_pretrained(model_id, **proc_kwargs)
                model = AutoModelForSpeechSeq2Seq.from_pretrained(model_id, **mod_kwargs)
                asr = pipeline(
                    task='automatic-speech-recognition',
                    model=model,
                    tokenizer=processor.tokenizer,
                    feature_extractor=processor.feature_extractor,
                    device=0,
                    dtype=torch.float16,
                )
                torch.cuda.synchronize()
                load_seconds = time.perf_counter() - load_start

                clip_outputs = []
                total_inf = 0.0
                total_dur = 0.0
                for clip in clips_data:
                    torch.cuda.synchronize()
                    t0 = time.perf_counter()
                    with torch.inference_mode():
                        res = asr(
                            {'array': clip['array'].copy(), 'sampling_rate': 16000},
                            chunk_length_s=25,
                            generate_kwargs=dict(GEN_KWARGS),
                        )
                    torch.cuda.synchronize()
                    elapsed = time.perf_counter() - t0
                    text = res['text'].strip()
                    rtf = elapsed / clip['audio_seconds']
                    total_inf += elapsed
                    total_dur += clip['audio_seconds']
                    clip_outputs.append({
                        'clip_index': clip['clip_index'],
                        'clip_id': clip['id'],
                        'file': clip['file'],
                        'source_file': clip['source_file'],
                        'start_seconds': clip['start_seconds'],
                        'end_seconds': clip['end_seconds'],
                        'audio_seconds': clip['audio_seconds'],
                        'audio_sha256': clip['audio_sha256'],
                        'pcm_sha256': clip['pcm_sha256'],
                        'inference_seconds': round(elapsed, 4),
                        'rtf': round(rtf, 6),
                        'replacement_characters': text.count('\ufffd'),
                        'transcription': text,
                    })
                    print(f"  Clip {clip['clip_index']:02d} ({ elapsed:.2f}s, RTF={rtf:.3f}): {text[:110]}...")

                peak_vram_mb = round(torch.cuda.max_memory_allocated(0) / (1024 ** 2), 2)
                run_record = {
                    'status': 'succeeded',
                    'key': key,
                    'model_id': model_id,
                    'revision': rev or getattr(model.config, '_commit_hash', 'default'),
                    'chunk_length_s': 25,
                    'generate_kwargs': GEN_KWARGS,
                    'model_load_seconds': round(load_seconds, 4),
                    'total_audio_seconds': total_dur,
                    'total_inference_seconds': round(total_inf, 4),
                    'mean_rtf': round(total_inf / total_dur, 6),
                    'peak_vram_mb': peak_vram_mb,
                    'clips': clip_outputs,
                }
            except Exception as exc:
                run_record = {
                    'status': 'failed',
                    'key': key,
                    'model_id': model_id,
                    'revision': rev,
                    'error_type': type(exc).__name__,
                    'error_message': str(exc),
                }
                print(f'  [FAILED] {key}: {type(exc).__name__}: {exc}')
            finally:
                for var_name in ('asr', 'model', 'processor'):
                    if var_name in locals():
                        del locals()[var_name]
                gc.collect()
                torch.cuda.empty_cache()

            model_runs.append(run_record)
            (OUTPUT_DIR / 'benchmark_results.json').write_text(
                json.dumps({
                    'version': 1,
                    'environment': {
                        'python': platform.python_version(),
                        'torch': torch.__version__,
                        'transformers': transformers.__version__,
                        'gpu': gpu_name,
                        'vram_gb': vram_gb,
                        'dtype': 'float16',
                    },
                    'reference_used_for_inference': False,
                    'models': model_runs,
                }, ensure_ascii=False, indent=2) + '\n',
                encoding='utf-8',
            )

        print('\nHOÀN TẤT BENCHMARK. Đã lưu:', OUTPUT_DIR / 'benchmark_results.json')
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
        'id': 'quyetlengoc/kltn-dsa-stt-benchmark-20261117',
        'title': 'KLTN DSA STT Benchmark 20261117',
        'code_file': 'dsa-stt-benchmark.ipynb',
        'language': 'python',
        'kernel_type': 'notebook',
        'is_private': 'true',
        'enable_gpu': 'true',
        'enable_tpu': 'false',
        'enable_internet': 'true',
        'dataset_sources': ['quyetlengoc/kltn-dsa-pilot-audio-v1'],
        'competition_sources': [],
        'kernel_sources': [],
        'model_sources': [],
    }
    DEST.mkdir(parents=True, exist_ok=True)
    (DEST / 'dsa-stt-benchmark.ipynb').write_text(json.dumps(nb, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (DEST / 'kernel-metadata.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('Built notebook in', DEST)


if __name__ == '__main__':
    build()
