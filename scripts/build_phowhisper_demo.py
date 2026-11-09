"""Build the separate Kaggle demo notebook. Never edits either baseline notebook."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
from textwrap import dedent

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'notebooks' / 'phowhisper-demo'


def cell(kind, source):
    result = {'cell_type': kind, 'metadata': {}, 'source': dedent(source).strip() + '\n'}
    result['id'] = hashlib.sha256(result['source'].encode()).hexdigest()[:12]
    if kind == 'code':
        result.update(execution_count=None, outputs=[])
        # Compile only; do not execute imports, installation, or inference locally.
        ast.parse('\n'.join(line for line in result['source'].splitlines()
                            if not line.startswith('%')))
    return result


def notebook():
    return {
        'nbformat': 4, 'nbformat_minor': 5,
        'metadata': {'kernelspec': {'display_name': 'Python 3', 'language': 'python',
                                  'name': 'python3'}, 'language_info': {'name': 'python'}},
        'cells': [
            cell('markdown', r'''
            # KLTN — PhoWhisper-base: demo riêng cho báo cáo 06/11/2026

            **Audio thật → PhoWhisper-base trên Kaggle T4 → transcript và thời gian.**
            Notebook độc lập; không chỉnh sửa `kltn-stt-phowhisper-baseline`.
            Giữ pipeline pretrained đã chạy: mono 16 kHz, FP16, cửa sổ 25 giây.
            Không dùng thuật ngữ điền sẵn, PDF, hiệu chỉnh transcript hoặc fine-tuning.

            Baseline lịch sử: 120 giây audio / 15,25 giây inference / RTF 0,127.
            Số này chỉ để đối chiếu lịch sử, **không dùng làm kết quả demo mới**.
            Chưa có ground truth nên chưa kết luận WER/CER hay model nào tốt hơn.

            **Chuẩn bị:** Settings → Accelerator → GPU T4; Internet → On;
            Add Input → dataset riêng `quyetlengoc/kltn-phowhisper-demo-input`.
            Chạy lần lượt các cell. Input mặc định là đoạn bài giảng thật 60 giây,
            cắt từ giây 30 của video gốc; provenance nằm trong `source_manifest.json`.
            ''') ,
            cell('code', r'''
            # Phiên bản transformers/accelerate/librosa từ output baseline đã lưu.
            # Giữ PyTorch/CUDA sẵn có của Kaggle, không nâng cấp driver hoặc torch.
            %pip -q install transformers==5.22.1 accelerate==1.15.0 librosa==1.0.0 "soundfile>=0.13,<1"
            ''') ,
            cell('markdown', r'''
            ## 1. Chọn input và cấu hình
            Có thể gắn dataset chứa video/audio khác rồi đổi `INPUT_FILENAME`.
            Không tự chọn file đầu tiên khi có nhiều file trùng tên.
            Sau khi đổi cấu hình, chạy lại cell chuẩn bị audio và cell tải model.
            ''') ,
            cell('code', r'''
            from pathlib import Path
            import hashlib, html, importlib.metadata, json, math, os, platform
            import shutil, subprocess, time, uuid
            from datetime import datetime, timezone

            MODEL_ID = 'vinai/PhoWhisper-base'
            MODEL_REVISION = '7ebdb9e88f5cc5271fb88f4d642c82ff9388650e'
            INPUT_FILENAME = 'lecture_demo_60s.wav'  # Hoặc tên video/audio đã Add Input
            START_SECONDS = 0.0   # Tính từ đầu file input, không phải video gốc
            DURATION_SECONDS = 60.0
            CHUNK_LENGTH_SECONDS = 25
            REQUIRE_T4 = True
            LOCAL_MODEL_DIR = ''  # Checkpoint local đầy đủ nếu đã chuẩn bị dự phòng
            OFFLINE_MODEL = False  # Chỉ bật sau khi đã chuẩn bị checkpoint
            SAVE_CHECKPOINT = False  # Bật để xuất thêm checkpoint (~300 MB)
            VERIFY_RERUN = True  # Run All kiểm chứng gọi inference lần 2, không tải lại model
            RESULTS_ROOT = Path('/kaggle/working/phowhisper_demo')
            RESULTS_ROOT.mkdir(parents=True, exist_ok=True)

            def write_json(path, value):
                path.write_text(json.dumps(value, ensure_ascii=False, indent=2,
                                           allow_nan=False), encoding='utf-8')

            def digest(path):
                with Path(path).open('rb') as stream:
                    return hashlib.file_digest(stream, 'sha256').hexdigest()

            def fail(stage, message, exc=None):
                failure_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8]
                write_json(RESULTS_ROOT / f'failure-{failure_id}.json', {
                    'status': 'failed', 'stage': stage, 'message': message,
                    'exception_type': type(exc).__name__ if exc else None,
                    'at_utc': datetime.now(timezone.utc).isoformat()})
                # Không in exception/log chứa cấu hình tài khoản hoặc thông tin xác thực.
                raise RuntimeError(message) from None

            def select_input(filename):
                if not filename or Path(filename).name != filename:
                    fail('input', 'INPUT_FILENAME phải là tên file, không phải đường dẫn.')
                matches = sorted(p for p in Path('/kaggle/input').rglob('*')
                                 if p.is_file() and p.name == filename)
                if len(matches) != 1:
                    fail('input', f'Tìm thấy {len(matches)} file đúng tên. Kiểm tra Add Input và INPUT_FILENAME.')
                if matches[0].suffix.lower() not in {'.wav', '.mp3', '.mp4', '.m4a', '.webm', '.mkv', '.mov', '.flac'}:
                    fail('input', 'Định dạng input chưa được hỗ trợ.')
                return matches[0]

            print('Cấu hình:', MODEL_ID, '| revision:', MODEL_REVISION)
            ''') ,
            cell('markdown', r'''
            ## 2. Chuẩn hóa và nghe thử audio thật
            FFmpeg tạo PCM mono 16 kHz như baseline. Thời lượng được đọc từ dữ liệu,
            không ghi cứng 60 giây vào kết quả. Nghe thử để xác nhận có lời giảng.
            ''') ,
            cell('code', r'''
            import numpy as np
            import soundfile as sf
            from IPython.display import Audio, FileLink, Markdown, display

            if not (math.isfinite(START_SECONDS) and START_SECONDS >= 0
                    and math.isfinite(DURATION_SECONDS) and 0 < DURATION_SECONDS <= 180):
                fail('input', 'Điểm bắt đầu phải >= 0; đoạn demo phải dài từ hơn 0 đến 180 giây.')
            INPUT_PATH = select_input(INPUT_FILENAME)
            ffmpeg = shutil.which('ffmpeg')
            if not ffmpeg:
                fail('audio', 'Không tìm thấy FFmpeg trong môi trường Kaggle.')
            prepared_dir = RESULTS_ROOT / ('prepared-' + uuid.uuid4().hex[:8])
            prepared_dir.mkdir()
            AUDIO_PATH = prepared_dir / 'demo_audio.wav'
            started = time.perf_counter()
            try:
                subprocess.run([ffmpeg, '-nostdin', '-y', '-ss', str(START_SECONDS),
                    '-i', str(INPUT_PATH), '-t', str(DURATION_SECONDS), '-map', '0:a:0',
                    '-vn', '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', str(AUDIO_PATH)],
                    check=True, capture_output=True, timeout=180)
                audio, sample_rate = sf.read(AUDIO_PATH, dtype='float32')
            except Exception as exc:
                fail('audio', 'Không đọc được audio. Kiểm tra file có luồng âm thanh và điểm bắt đầu hợp lệ.', exc)
            if sample_rate != 16000 or audio.ndim != 1 or not len(audio) or not np.isfinite(audio).all():
                fail('audio', 'Audio chuẩn hóa rỗng hoặc không hợp lệ.')
            audio_seconds = len(audio) / sample_rate
            audio_prepare_seconds = time.perf_counter() - started
            AUDIO_CONFIG_KEY = (INPUT_FILENAME, START_SECONDS, DURATION_SECONDS)
            source_manifest = None
            manifest_path = INPUT_PATH.parent / 'source_manifest.json'
            if manifest_path.is_file():
                try:
                    source_manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
                    if source_manifest.get('clip_file') == INPUT_PATH.name and source_manifest.get('clip_sha256') != digest(INPUT_PATH):
                        fail('input', 'Hash input không khớp source_manifest.json.')
                except (ValueError, OSError):
                    fail('input', 'Không đọc được source_manifest.json; cần kiểm tra nguồn input.')
            print('Input:', INPUT_PATH.name)
            print(f'Audio thực tế: {audio_seconds:.2f} giây | {sample_rate} Hz | mono')
            print(f'Chuẩn bị audio: {audio_prepare_seconds:.2f} giây')
            display(Audio(audio, rate=sample_rate))
            ''') ,
            cell('markdown', r'''
            ## 3. Tải PhoWhisper-base một lần
            Lần đầu cần Internet để tải checkpoint. Cell này giữ lại model trong RAM/VRAM
            khi chạy lại với cùng cấu hình. Không tự chuyển sang CPU hoặc model khác nếu GPU lỗi.
            ''') ,
            cell('code', r'''
            if OFFLINE_MODEL:
                os.environ['HF_HUB_OFFLINE'] = '1'
            else:
                os.environ.pop('HF_HUB_OFFLINE', None)
            import torch
            import transformers
            from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor, pipeline

            if not torch.cuda.is_available():
                fail('gpu', 'CUDA không khả dụng. Bật GPU T4 trong Settings rồi khởi động lại session.')
            gpu_name = torch.cuda.get_device_name(0)
            if REQUIRE_T4 and 'T4' not in gpu_name:
                fail('gpu', f'GPU hiện tại là {gpu_name}. Chọn GPU T4 hoặc chủ động đổi REQUIRE_T4.')
            model_source = LOCAL_MODEL_DIR or MODEL_ID
            if LOCAL_MODEL_DIR and not Path(LOCAL_MODEL_DIR).is_dir():
                fail('model', 'Không tìm thấy LOCAL_MODEL_DIR. Không tự tải checkpoint khác thay thế.')
            model_key = (model_source, MODEL_REVISION, gpu_name, 'float16', OFFLINE_MODEL)
            if globals().get('_loaded_model_key') != model_key:
                # Không để model cũ tiếp tục được dùng sau khi cấu hình mới tải thất bại.
                asr = None
                _loaded_model_key = None
                torch.cuda.empty_cache()
                started = time.perf_counter()
                try:
                    processor = AutoProcessor.from_pretrained(model_source, revision=MODEL_REVISION,
                                                              local_files_only=OFFLINE_MODEL)
                    model = AutoModelForSpeechSeq2Seq.from_pretrained(model_source,
                        revision=MODEL_REVISION, dtype=torch.float16, local_files_only=OFFLINE_MODEL)
                    asr = pipeline(task='automatic-speech-recognition', model=model,
                        tokenizer=processor.tokenizer, feature_extractor=processor.feature_extractor,
                        device=0, dtype=torch.float16)
                    torch.cuda.synchronize()
                except Exception as exc:
                    fail('model', 'Không tải được PhoWhisper. Kiểm tra Internet/checkpoint/thư viện; nếu OOM hãy restart session và chỉ tải một model.', exc)
                model_load_seconds = time.perf_counter() - started
                _loaded_model_key = model_key
                inference_call_count = 0
                print(f'Tải model: {model_load_seconds:.2f} giây')
            else:
                print('Dùng lại model đã tải trong session hiện tại.')
            environment = {
                'python': platform.python_version(), 'torch': torch.__version__,
                'transformers': transformers.__version__, 'cuda': torch.version.cuda,
                'gpu': gpu_name, 'gpu_count': torch.cuda.device_count(), 'device': 'cuda:0',
                'dtype': 'float16', 'model': MODEL_ID, 'model_revision': MODEL_REVISION,
                'model_source': model_source,
                'packages': {name: importlib.metadata.version(name)
                             for name in ['accelerate', 'librosa', 'soundfile', 'numpy']}}
            write_json(RESULTS_ROOT / 'environment.json', environment)
            print(json.dumps(environment, ensure_ascii=False, indent=2))
            ''') ,
            cell('markdown', r'''
            ## 4. Demo trực tiếp — chạy lại cell này để nhận dạng lại
            Mỗi lần gọi thực sự chạy PhoWhisper; không lấy transcript từ cache.
            Đồng bộ CUDA trước/sau để đo inference. RTF = inference / thời lượng audio.
            Thời gian này không gồm cài thư viện, truyền dữ liệu hay tải model.
            ''') ,
            cell('code', r'''
            def run_demo():
                global inference_call_count
                if AUDIO_CONFIG_KEY != (INPUT_FILENAME, START_SECONDS, DURATION_SECONDS):
                    fail('config', 'Cấu hình input đã đổi. Chạy lại cell chuẩn bị audio trước.')
                expected_model_key = (LOCAL_MODEL_DIR or MODEL_ID, MODEL_REVISION, gpu_name, 'float16', OFFLINE_MODEL)
                if globals().get('_loaded_model_key') != expected_model_key or asr is None:
                    fail('config', 'Cấu hình model đã đổi hoặc model chưa sẵn sàng. Chạy lại cell tải model.')
                if not isinstance(CHUNK_LENGTH_SECONDS, (int, float)) or not 5 <= CHUNK_LENGTH_SECONDS <= 30:
                    fail('config', 'CHUNK_LENGTH_SECONDS phải nằm trong khoảng 5–30 giây.')
                run_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8]
                run_dir = RESULTS_ROOT / run_id
                run_dir.mkdir()
                print('Đang inference thật trên', gpu_name, '| run:', run_id)
                try:
                    torch.cuda.synchronize()
                    started = time.perf_counter()
                    with torch.inference_mode():
                        result = asr({'array': audio.copy(), 'sampling_rate': sample_rate},
                                     chunk_length_s=CHUNK_LENGTH_SECONDS)
                    torch.cuda.synchronize()
                    elapsed = time.perf_counter() - started
                except Exception as exc:
                    fail('inference', 'Inference thất bại. Nếu thiếu VRAM: restart session, tải lại một model và thử đoạn 30 giây.', exc)
                inference_call_count += 1
                text = result.get('text', '').strip() if isinstance(result, dict) else ''
                if not text:
                    fail('inference', 'Model trả transcript rỗng. Nghe thử audio và kiểm tra có lời nói.')
                payload = {
                    'schema_version': 1, 'status': 'succeeded', 'run_id': run_id,
                    'created_at_utc': datetime.now(timezone.utc).isoformat(),
                    'environment': environment, 'input_file': INPUT_PATH.name,
                    'input_sha256': digest(INPUT_PATH), 'prepared_audio_sha256': digest(AUDIO_PATH),
                    'input_start_seconds': START_SECONDS, 'audio_duration_seconds': audio_seconds,
                    'source_manifest': source_manifest,
                    'audio_prepare_seconds': audio_prepare_seconds,
                    'model_load_seconds_this_session': model_load_seconds,
                    'inference_seconds': elapsed, 'rtf': elapsed / audio_seconds,
                    'inference_call_index_this_session': inference_call_count,
                    'chunk_length_seconds': CHUNK_LENGTH_SECONDS,
                    'transcription': text, 'ground_truth_available': False,
                    'wer': None, 'cer': None,
                    'timing_note': 'Inference wall time synchronized with CUDA; excludes model load, audio preparation, installation and transfer. No transcript cache.'}
                write_json(run_dir / 'result.json', payload)
                (run_dir / 'transcript.txt').write_text(text + '\n', encoding='utf-8')
                shutil.copyfile(AUDIO_PATH, run_dir / 'demo_audio.wav')
                report = f"""<!doctype html><html lang="vi"><meta charset="utf-8">
                <title>PhoWhisper — kết quả chạy thật đã lưu</title>
                <body style="max-width:900px;margin:40px auto;font:18px/1.6 sans-serif;padding:20px">
                <h1>PhoWhisper-base: kết quả chạy thật đã lưu</h1>
                <p>Bản dự phòng từ lần chạy {html.escape(run_id)}. Đây không phải inference trực tiếp.</p>
                <p>Model: {html.escape(MODEL_ID)} · GPU: {html.escape(gpu_name)}</p>
                <p>Audio: {audio_seconds:.2f} s · Inference: {elapsed:.2f} s · RTF: {elapsed/audio_seconds:.3f}</p>
                <audio controls src="demo_audio.wav"></audio>
                <h2>Transcript</h2><p style="white-space:pre-wrap">{html.escape(text)}</p>
                <p>Chưa có ground truth; chưa đánh giá WER/CER hoặc mức cải thiện.</p></body></html>"""
                (run_dir / 'report.html').write_text(report, encoding='utf-8')
                print('\n===== TRANSCRIPT =====\n' + text)
                print(f'\nAudio: {audio_seconds:.2f} s | Inference: {elapsed:.2f} s | RTF: {elapsed/audio_seconds:.3f}')
                print('Lần inference trong session:', inference_call_count)
                print('Model load (riêng):', round(model_load_seconds, 2), 's')
                for name in ['result.json', 'transcript.txt', 'report.html', 'demo_audio.wav']:
                    display(FileLink(str(run_dir / name)))
                return payload

            latest_result = run_demo()
            ''') ,
            cell('markdown', r'''
            ## 4b. Kiểm chứng chạy lại trên cùng input, không sửa đường dẫn
            Khi Run All, mặc định gọi inference thật lần thứ hai và kiểm tra cùng
            model object/input/hash audio. Không lấy transcript lần trước để giả kết quả.
            Khi báo cáo trực tiếp chỉ cần chạy cell 4; cell 4b là bước nghiệm thu.
            ''') ,
            cell('code', r'''
            if VERIFY_RERUN:
                first_result = latest_result
                original_model_object = id(asr.model)
                second_result = run_demo()
                checks = {
                    'model_object_reused': id(asr.model) == original_model_object,
                    'same_input': first_result['input_sha256'] == second_result['input_sha256'],
                    'same_prepared_audio': first_result['prepared_audio_sha256'] == second_result['prepared_audio_sha256'],
                    'consecutive_inference_calls': second_result['inference_call_index_this_session'] == first_result['inference_call_index_this_session'] + 1,
                    'distinct_run_ids': first_result['run_id'] != second_result['run_id']}
                if not all(checks.values()):
                    fail('rerun', 'Kiểm chứng chạy lại không đạt; xem cấu hình và các run đã lưu.')
                write_json(RESULTS_ROOT / 'rerun_check.json', {
                    'status': 'passed', 'checks': checks,
                    'first_run_id': first_result['run_id'], 'second_run_id': second_result['run_id'],
                    'first_inference_seconds': first_result['inference_seconds'],
                    'second_inference_seconds': second_result['inference_seconds'],
                    'transcript_identical': first_result['transcription'] == second_result['transcription']})
                latest_result = second_result
                print('Chạy lại thành công; giữ model trong bộ nhớ; không sửa đường dẫn.')
                display(FileLink(str(RESULTS_ROOT / 'rerun_check.json')))
            else:
                print('Bỏ qua kiểm chứng chạy lại theo VERIFY_RERUN=False.')
            ''') ,
            cell('markdown', r'''
            ## 5. Dự phòng và giới hạn
            - Trước buổi báo cáo: tải cả thư mục kết quả gồm HTML, JSON, TXT và WAV;
              mở `report.html` trên máy để kiểm tra. Khi Kaggle lỗi, trình bày rõ đây là
              **kết quả chạy thật đã lưu**, không phải inference trực tiếp.
            - Mất Internet nhưng session/model vẫn còn: chạy lại cell inference.
            - Session mới cần tải model: nếu đã có checkpoint đầy đủ trong Add Input,
              đặt `LOCAL_MODEL_DIR` và `OFFLINE_MODEL=True`, rồi restart session.
              Cài thư viện vẫn cần Internet hoặc wheel đã chuẩn bị riêng.
            - Không có GPU/quota hoặc Kaggle lỗi: dùng báo cáo đã lưu; không giả transcript.
            - Không có ground truth: chưa tính WER/CER, chưa chọn model tốt nhất.
            - Cửa sổ 25 giây giữ theo baseline; chưa đánh giá lỗi tại ranh giới chunk.

            Tùy chọn bên dưới xuất checkpoint để chuẩn bị offline. Kết quả có thể lớn;
            mặc định tắt. Checkpoint local chỉ đáng tin khi có nguồn/revision rõ ràng.
            ''') ,
            cell('code', r'''
            if SAVE_CHECKPOINT:
                checkpoint_dir = RESULTS_ROOT / 'checkpoint'
                checkpoint_dir.mkdir(exist_ok=True)
                asr.model.save_pretrained(checkpoint_dir, safe_serialization=True)
                processor.save_pretrained(checkpoint_dir)
                write_json(checkpoint_dir / 'demo_model_provenance.json', {
                    'model': MODEL_ID, 'revision': MODEL_REVISION,
                    'files_sha256': {p.name: digest(p) for p in checkpoint_dir.iterdir()
                                     if p.is_file() and p.name != 'demo_model_provenance.json'}})
                print('Đã xuất checkpoint:', checkpoint_dir)
            else:
                print('Không xuất checkpoint. Kết quả demo đã lưu độc lập ở cell 4.')
            ''')
        ]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    nb = notebook()
    metadata = {
        'id': 'quyetlengoc/kltn-stt-phowhisper-demo-20261106',
        'title': 'KLTN STT PhoWhisper Demo 20261106',
        'code_file': 'phowhisper-demo.ipynb', 'language': 'python',
        'kernel_type': 'notebook', 'is_private': True,
        'enable_gpu': True, 'enable_internet': True,
        'machine_shape': 'NvidiaTeslaT4',
        'dataset_sources': ['quyetlengoc/kltn-phowhisper-demo-input'],
        'kernel_sources': [], 'competition_sources': [], 'model_sources': []}
    for filename, data in [('phowhisper-demo.ipynb', nb), ('kernel-metadata.json', metadata)]:
        path = DEST / filename
        if args.check:
            assert json.loads(path.read_text(encoding='utf-8')) == data, f'Out of date: {path}'
        else:
            DEST.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'Demo notebook {"checked" if args.check else "built"}; code cells compile; baselines untouched.')


if __name__ == '__main__':
    main()
