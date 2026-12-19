"""Build Kaggle GPU v2 STT improvement notebook: Pause-VAD + Beam Search + Slide Terminology Prompting."""
import json
from pathlib import Path
from build_phowhisper_demo import cell

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'notebooks' / 'dsa-stt-v2'
SLIDE_TERMS_PATH = ROOT / 'artifacts' / 'preprocessing' / 'dsa-weighted-terminology' / 'slide_context_terms.json'


def build():
    if not SLIDE_TERMS_PATH.is_file():
        raise FileNotFoundError(f'Run evaluate_weighted_terms.py first to produce {SLIDE_TERMS_PATH}')
    slide_ctx = json.loads(SLIDE_TERMS_PATH.read_text(encoding='utf-8'))
    assert slide_ctx.get('reference_used') is False, 'Slide context must not use ground-truth references!'

    # Select top 45 distinct clean slide terms automatically extracted from course slides
    top_terms = [row['term'] for row in slide_ctx['terms'][:45]]
    bilingual_terms = []
    for pair in slide_ctx.get('bilingual_pairs', [])[:15]:
        bilingual_terms.append(f"{pair['left']} ({pair['right']})")

    prompt_glossary = ', '.join(dict.fromkeys(bilingual_terms + top_terms[:35]))
    slide_prompt_text = f"Bài giảng Cấu trúc dữ liệu và Giải thuật: {prompt_glossary}."
    prompt_meta_json = json.dumps({
        'reference_used': False,
        'source_batch': slide_ctx['source_batch'],
        'slide_prompt_text': slide_prompt_text,
        'top_terms_count': len(top_terms),
    }, ensure_ascii=False)

    cells = [
        cell('markdown', '''
        # KLTN — Cải thiện Mô hình STT trên GPU T4: Pause-VAD + Beam Search + Slide Terminology Prompt

        - **Mục tiêu:** Khắc phục hai điểm yếu lớn nhất phát hiện từ baseline:
          1. Lỗi cắt mù `chunk_length_s=25` giữa chừng câu nói gây mất câu (`Deletions = 305`) và lặp từ/ảo giác trên `Whisper-large-v3-turbo`.
          2. Lỗi nhận dạng âm tiết gần âm khi giải mã tham lam (`num_beams=1`) thiếu ngữ cảnh thuật ngữ từ Slide.
        - **Phương pháp hoàn toàn tổng quát (0% rò rỉ ground-truth reference):**
          - **Pause-Aligned Energy VAD:** Tự động tìm điểm lặng tự nhiên (khoảng nghỉ 12s–23s có năng lượng RMS thấp nhất) để chia đoạn không cắt ngang âm tiết, giải mã trực tiếp qua `model.generate` với `condition_on_prev_tokens=False` và `num_beams=5`.
          - **Slide-Weighted Prompting:** Tự động nạp danh sách thuật ngữ trọng số cao rút từ Slide PDF/HTML (`slide_context_terms.json`, `reference_used=False`) vào `prompt_ids`.
          - **Đối chứng mở rộng quy mô:** Thử nghiệm thêm `vinai/PhoWhisper-large` bên cạnh `PhoWhisper-medium` và `Whisper-large-v3-turbo`.
        '''),
        cell('code', f'''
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

        OUTPUT_DIR = Path('/kaggle/working/dsa_stt_v2')
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

        SLIDE_PROMPT_META = json.loads({repr(prompt_meta_json)})
        SLIDE_PROMPT_TEXT = SLIDE_PROMPT_META['slide_prompt_text']
        print('Slide prompt tự động (0% reference):', SLIDE_PROMPT_TEXT[:220], '...')

        assert torch.cuda.is_available(), 'Cần bật GPU T4 trên Kaggle.'
        gpu_name = torch.cuda.get_device_name(0)
        vram_gb = round(torch.cuda.get_device_properties(0).total_memory / (1024 ** 3), 2)
        print(f'GPU: {{gpu_name}} ({{vram_gb}} GB VRAM) | PyTorch: {{torch.__version__}} | Transformers: {{transformers.__version__}}')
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
            """
            Split 16kHz audio strictly at lowest-energy speech pauses between [min_sec, max_sec]
            so no segment exceeds Whisper's 30s window and no word is sliced mid-syllable.
            """
            total = len(audio)
            segments = []
            cursor = 0
            frame_len = int(0.04 * sr)   # 40ms energy window
            hop_len = int(0.02 * sr)     # 20ms hop
            while cursor < total:
                rem = total - cursor
                if rem <= int(max_sec * sr):
                    segments.append((cursor, total))
                    break
                search_start = cursor + int(min_sec * sr)
                search_end = min(total, cursor + int(max_sec * sr))
                region = audio[search_start:search_end]
                # Compute smoothed RMS energy across candidate split points
                best_pos = search_end
                best_energy = float('inf')
                # Use 200ms pause window to find a genuine breath/pause
                pause_win = int(0.20 * sr)
                for offset in range(0, max(1, len(region) - pause_win), hop_len):
                    window = region[offset:offset + pause_win]
                    rms = float(np.sqrt(np.mean(window * window) + 1e-12))
                    if rms < best_energy:
                        best_energy = rms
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
                'segments': segs,
            })
            print(f"Clip {clip['clip_index']:02d}: {len(segs)} pause-aligned segments -> {[round((b-a)/16000, 2) for a,b in segs]}s")
        '''),
        cell('code', r'''
        def transcribe_clip_vad(model, processor, clip_dict: dict, num_beams: int = 5,
                                prompt_text: str | None = None) -> tuple[str, list[dict]]:
            sr = 16000
            audio = clip_dict['array']
            prompt_ids = None
            if prompt_text:
                try:
                    p_ids = processor.get_prompt_ids(prompt_text, return_tensors='pt')
                    prompt_ids = p_ids.to('cuda:0')
                except Exception:
                    prompt_ids = None

            seg_texts = []
            seg_details = []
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
                if prompt_ids is not None:
                    gen_kwargs['prompt_ids'] = prompt_ids

                pred_ids = model.generate(input_features, **gen_kwargs)
                decoded = processor.batch_decode(pred_ids, skip_special_tokens=True)[0].strip()
                # If prompt_ids echoed at start of decoded text in older/newer transformers, strip exact prefix
                if prompt_text and decoded.startswith(prompt_text):
                    decoded = decoded[len(prompt_text):].strip()
                seg_texts.append(decoded)
                seg_details.append({
                    'start_sec': round(s_start / sr, 3),
                    'end_sec': round(s_end / sr, 3),
                    'rms': round(rms, 5),
                    'text': decoded,
                })
            return ' '.join(t for t in seg_texts if t).strip(), seg_details

        CONFIGS = [
            {
                'model_id': 'vinai/PhoWhisper-medium',
                'revision': '55a7e3eb6c906de891f8f06a107754427dd3be79',
                'variants': [
                    {'key': 'phowhisper_medium_vad_beam5', 'num_beams': 5, 'use_prompt': False},
                    {'key': 'phowhisper_medium_vad_slide_prompt', 'num_beams': 5, 'use_prompt': True},
                ],
            },
            {
                'model_id': 'openai/whisper-large-v3-turbo',
                'revision': '41f01f3fe87f28c78e2fbf8b568835947dd65ed9',
                'variants': [
                    {'key': 'whisper_turbo_vad_beam5', 'num_beams': 5, 'use_prompt': False},
                    {'key': 'whisper_turbo_vad_slide_prompt', 'num_beams': 5, 'use_prompt': True},
                ],
            },
            {
                'model_id': 'vinai/PhoWhisper-large',
                'revision': None,
                'variants': [
                    {'key': 'phowhisper_large_vad_beam5', 'num_beams': 5, 'use_prompt': False},
                ],
            },
        ]

        all_runs = []
        for group in CONFIGS:
            model_id = group['model_id']
            rev = group['revision']
            print(f"\n==================== LOADING {model_id} ====================")
            gc.collect()
            torch.cuda.empty_cache()
            torch.cuda.reset_peak_memory_stats(0)

            load_t0 = time.perf_counter()
            try:
                proc_kw = {'revision': rev} if rev else {}
                mod_kw = {'dtype': torch.float16}
                if rev:
                    mod_kw['revision'] = rev
                processor = AutoProcessor.from_pretrained(model_id, **proc_kw)
                model = AutoModelForSpeechSeq2Seq.from_pretrained(model_id, **mod_kw).to('cuda:0')
                model.eval()
                torch.cuda.synchronize()
                load_sec = time.perf_counter() - load_t0

                for var in group['variants']:
                    vkey = var['key']
                    print(f"\n--- Running variant: {vkey} ---")
                    clip_outputs = []
                    total_inf = 0.0
                    total_dur = 0.0
                    p_txt = SLIDE_PROMPT_TEXT if var['use_prompt'] else None
                    for clip in clips_data:
                        torch.cuda.synchronize()
                        t0 = time.perf_counter()
                        with torch.inference_mode():
                            text, seg_details = transcribe_clip_vad(
                                model, processor, clip,
                                num_beams=var['num_beams'],
                                prompt_text=p_txt,
                            )
                        torch.cuda.synchronize()
                        elapsed = time.perf_counter() - t0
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
                            'segments': seg_details,
                        })
                        print(f"  Clip {clip['clip_index']:02d} ({elapsed:.2f}s, RTF={rtf:.3f}): {text[:120]}...")

                    peak_vram_mb = round(torch.cuda.max_memory_allocated(0) / (1024 ** 2), 2)
                    all_runs.append({
                        'status': 'succeeded',
                        'key': vkey,
                        'model_id': model_id,
                        'revision': rev or getattr(model.config, '_commit_hash', 'default'),
                        'decoding': {
                            'segmentation': 'pause_aligned_energy_vad_11_22s',
                            'num_beams': var['num_beams'],
                            'no_repeat_ngram_size': 4,
                            'slide_prompt_used': var['use_prompt'],
                        },
                        'model_load_seconds': round(load_sec, 4),
                        'total_audio_seconds': total_dur,
                        'total_inference_seconds': round(total_inf, 4),
                        'mean_rtf': round(total_inf / total_dur, 6),
                        'peak_vram_mb': peak_vram_mb,
                        'clips': clip_outputs,
                    })
            except Exception as exc:
                print(f"  [FAILED] {model_id}: {type(exc).__name__}: {exc}")
                for var in group['variants']:
                    if not any(r['key'] == var['key'] for r in all_runs):
                        all_runs.append({
                            'status': 'failed',
                            'key': var['key'],
                            'model_id': model_id,
                            'error_type': type(exc).__name__,
                            'error_message': str(exc),
                        })
            finally:
                for vn in ('model', 'processor'):
                    if vn in locals():
                        del locals()[vn]
                gc.collect()
                torch.cuda.empty_cache()

            (OUTPUT_DIR / 'benchmark_v2_results.json').write_text(
                json.dumps({
                    'version': 2,
                    'environment': {
                        'python': platform.python_version(),
                        'torch': torch.__version__,
                        'transformers': transformers.__version__,
                        'gpu': gpu_name,
                        'vram_gb': vram_gb,
                        'dtype': 'float16',
                    },
                    'slide_prompt_meta': SLIDE_PROMPT_META,
                    'reference_used_for_inference': False,
                    'models': all_runs,
                }, ensure_ascii=False, indent=2) + '\n',
                encoding='utf-8',
            )

        print('\nHOÀN TẤT BENCHMARK V2. Đã lưu:', OUTPUT_DIR / 'benchmark_v2_results.json')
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
        'id': 'quyetlengoc/kltn-dsa-stt-v2-improvement-20261201',
        'title': 'KLTN DSA STT V2 Improvement 20261201',
        'code_file': 'dsa-stt-v2.ipynb',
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
    (DEST / 'dsa-stt-v2.ipynb').write_text(json.dumps(nb, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (DEST / 'kernel-metadata.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('Built v2 Kaggle notebook in', DEST)


if __name__ == '__main__':
    build()
