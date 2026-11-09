"""Update the same Medium31 notebook for full MP4 input; never starts inference."""
import argparse
import json
from pathlib import Path
import shutil
from build_phowhisper_demo import cell, notebook

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT/'notebooks'/'phowhisper-medium-reference31'


def build():
    template = notebook()
    config = template['cells'][3]['source']
    config = config.replace('vinai/PhoWhisper-base','vinai/PhoWhisper-medium')
    config = config.replace('7ebdb9e88f5cc5271fb88f4d642c82ff9388650e','55a7e3eb6c906de891f8f06a107754427dd3be79')
    config = config.replace("'lecture_demo_60s.wav'", "'calculus_full.mp4'")
    config = '\n'.join(line for line in config.splitlines() if not line.startswith(
        ('START_SECONDS =', 'DURATION_SECONDS =', 'VERIFY_RERUN =', 'SAVE_CHECKPOINT =')))
    config = config.replace('/kaggle/working/phowhisper_demo','/kaggle/working/phowhisper_medium_full')
    config += '''

OUTER_CHUNK_SECONDS = 60
GENERATE_KWARGS = {'language': 'vi', 'task': 'transcribe', 'do_sample': False, 'num_beams': 1}
RUN_TAG = 'full-video-1'  # Giữ để resume; đổi tên để inference lại từ đầu
RESTORE_RUN_DIR = ''  # Tùy chọn: folder đã Add Input chứa manifest.json + chunks/
'''
    model_source = template['cells'][7]['source']
    helper = (ROOT/'scripts/full_video_checkpoints.py').read_text(encoding='utf-8')
    cells = [
        cell('markdown', '''
        # KLTN PhoWhisper Medium31 — phiên bản chạy toàn bộ video

        Vẫn dùng notebook cũ, lưu thành version mới. Version 1 giữ kết quả 31 giây.
        Bản này đọc toàn bộ MP4 từ giây 0 đến hết audio, không có giới hạn 31/180 giây.
        Chỉ PhoWhisper-medium, tiếng Việt, FP16 trên T4; không chạy 3 đối chứng hay
        inference lặp tự động. Không dùng PDF, prompt thuật ngữ, ground truth hoặc sửa tay.

        **Input cần gắn:** dataset riêng tư chứa `calculus_full.mp4` và tùy chọn
        `source_manifest.json`. T4 + Internet On. Chạy các cell theo thứ tự.
        WAV 60 giây trong dataset demo cũ không phải input của phiên bản này.

        **Chất lượng chưa được nghiệm thu:** medium đạt WER 37,59% trên mẫu 31 giây
        đã chấm trước đây, không phải tỷ lệ lỗi của toàn video. Reference đó thuộc
        giây 30–61 của video gốc. Mốc các đoạn bên dưới chỉ là khoảng audio,
        không phải timestamp từng từ/câu.
        ''') ,
        template['cells'][1],
        cell('markdown','## 1. Cấu hình — giữ tên file calculus_full.mp4 để không sửa đường dẫn'),
        cell('code',config),
        cell('code',helper),
        cell('markdown', '''
        ## 2. Đọc toàn bộ audio từ MP4
        FFmpeg không dùng -ss hoặc -t. Đọc thời lượng thực tế từ WAV, không ghi
        cứng 20 phút. Chỉ nghe thử 10 giây đầu; không cắt bỏ phần còn lại.
        ''') ,
        cell('code', r'''
        import numpy as np
        import soundfile as sf
        from IPython.display import Audio, FileLink, display

        INPUT_PATH = select_input(INPUT_FILENAME)
        if INPUT_PATH.suffix.lower() != '.mp4':
            fail('input', 'Phiên bản này yêu cầu MP4 nguyên video; không dùng WAV demo cũ.')
        ffmpeg = shutil.which('ffmpeg')
        if not ffmpeg:
            fail('audio', 'Không tìm thấy FFmpeg trong môi trường Kaggle.')
        input_sha256 = digest(INPUT_PATH)
        prepared_dir = RESULTS_ROOT/'prepared'/input_sha256
        prepared_dir.mkdir(parents=True,exist_ok=True)
        AUDIO_PATH = prepared_dir/'full_audio.wav'
        started = time.perf_counter()
        try:
            subprocess.run([ffmpeg,'-nostdin','-y','-i',str(INPUT_PATH),'-map','0:a:0',
                '-vn','-ac','1','-ar','16000','-c:a','pcm_s16le',str(AUDIO_PATH)],
                check=True,capture_output=True,timeout=1800)
            info = sf.info(AUDIO_PATH)
        except Exception as exc:
            fail('audio','Không đọc được toàn bộ audio. Kiểm tra MP4 có âm thanh hoặc upload bị hỏng.',exc)
        if info.samplerate != 16000 or info.channels != 1 or info.frames <= 0:
            fail('audio','WAV chuẩn hóa không hợp lệ hoặc rỗng.')
        sample_rate,total_frames = info.samplerate,info.frames
        audio_seconds = total_frames/sample_rate
        audio_prepare_seconds = time.perf_counter()-started
        prepared_sha256 = digest(AUDIO_PATH)
        PREPARED_INPUT_NAME = INPUT_FILENAME
        source_manifest = None
        manifest_path = INPUT_PATH.parent/'source_manifest.json'
        if manifest_path.is_file():
            source_manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
            if source_manifest.get('input_file') == INPUT_PATH.name and source_manifest.get('input_sha256') != input_sha256:
                fail('input','Hash MP4 không khớp source_manifest.json.')
        print('Video:',INPUT_PATH.name)
        print(f'Toàn bộ audio: {audio_seconds:.2f} giây ({audio_seconds/60:.2f} phút), mono 16 kHz')
        print(f'Chuẩn bị audio: {audio_prepare_seconds:.2f} giây')
        with sf.SoundFile(AUDIO_PATH) as stream:
            preview = stream.read(min(total_frames,10*sample_rate),dtype='float32')
        display(Audio(preview,rate=sample_rate))
        ''') ,
        cell('markdown','## 3. Tải PhoWhisper-medium một lần — GPU T4, không tự chuyển sang CPU'),
        cell('code',model_source),
        cell('markdown', '''
        ## 4. Chạy toàn bộ, lưu kết quả sau từng đoạn
        Mỗi đoạn ngoài dài 60 giây; pipeline dùng cửa sổ 25 giây bên trong như
        cấu hình đã thử. Có thể cắt lời ở ranh giới 60 giây; chưa khẳng định chất
        lượng cao hơn. Checkpoint phụ thuộc input/hash audio/model/revision/cấu hình.
        Chạy lại cùng RUN_TAG dùng các đoạn đã lưu và báo số cache hits. Đổi
        RUN_TAG để thực sự inference lại, không xóa hoặc ghi đè kết quả cũ.
        ''') ,
        cell('code', r'''
        def package_result(store,result):
            result.update(environment=environment,model_load_seconds_this_session=model_load_seconds,
                audio_prepare_seconds=audio_prepare_seconds,source_manifest=source_manifest)
            atomic_json(store.folder/'result.json',result)
            write_json(store.folder/'environment.json',environment)
            shutil.copyfile(AUDIO_PATH,store.folder/'full_audio.wav')
            sections = []
            for segment in result['segments']:
                body = html.escape(segment['text']) if segment['text'] else '(Model trả output rỗng tại đoạn này.)'
                sections.append(f'<section><h3>{segment["start"]:.2f}–{segment["end"]:.2f} giây</h3><p>{body}</p></section>')
            report = f"""<!doctype html><html lang="vi"><meta charset="utf-8">
            <title>PhoWhisper-medium — toàn video</title>
            <body style="max-width:1000px;margin:30px auto;padding:20px;font:17px/1.6 sans-serif">
            <h1>PhoWhisper-medium: kết quả toàn video đã lưu</h1>
            <p>Trạng thái xử lý: {html.escape(result['status'])};
            {result['completed_chunks']}/{result['total_chunks']} đoạn;
            audio {audio_seconds:.2f} giây; cache hits {result['cache_hits']}.</p>
            <p>Chưa đánh giá độ chính xác toàn video. Không có WER/CER toàn video.
            Thời gian dưới đây là khoảng audio từng đoạn, không phải alignment từ/câu.</p>
            <audio controls preload="metadata" src="full_audio.wav"></audio>
            {''.join(sections)}</body></html>"""
            (store.folder/'report.html').write_text(report,encoding='utf-8')
            archive = shutil.make_archive(str(store.folder.parent/(store.key[:16]+'-results')),
                                          'zip',root_dir=store.folder)
            print('Folder kết quả:',store.folder)
            for path in [store.folder/'result.json',store.folder/'transcript.txt',
                         store.folder/'report.html',Path(archive)]:
                display(FileLink(str(path)))

        def run_full_video():
            if INPUT_FILENAME != PREPARED_INPUT_NAME:
                fail('config','Input đã đổi; chạy lại cell chuẩn bị audio.')
            expected = (LOCAL_MODEL_DIR or MODEL_ID,MODEL_REVISION,globals().get('gpu_name'),'float16',OFFLINE_MODEL)
            if globals().get('_loaded_model_key') != expected or globals().get('asr') is None:
                fail('config','Model/cấu hình đã đổi; chạy lại cell tải model.')
            if not isinstance(RUN_TAG,str) or not RUN_TAG.strip():
                fail('config','RUN_TAG phải là chuỗi không rỗng.')
            if not 5 <= CHUNK_LENGTH_SECONDS <= 30 or not 25 <= OUTER_CHUNK_SECONDS <= 120:
                fail('config','Cửa sổ pipeline phải 5–30 giây; đoạn checkpoint 25–120 giây.')
            identity = {'input_sha256':input_sha256,'prepared_sha256':prepared_sha256,
                'model':MODEL_ID,'revision':MODEL_REVISION,'dtype':'float16',
                'transformers':environment['transformers'],'torch':environment['torch'],
                'processing_version':'full-video-ffmpeg-mono16k-pcm16-v1',
                'outer_chunk_seconds':OUTER_CHUNK_SECONDS,'pipeline_chunk_seconds':CHUNK_LENGTH_SECONDS,
                'generate_kwargs':GENERATE_KWARGS,'run_tag':RUN_TAG}
            store = ChunkStore(RESULTS_ROOT/'runs',identity)
            if RESTORE_RUN_DIR:
                try:
                    store.restore(RESTORE_RUN_DIR)
                except Exception as exc:
                    fail('checkpoint','Không khôi phục được checkpoint: kiểm tra đúng folder và input/model/cấu hình.',exc)
            plans = chunk_plan(total_frames,sample_rate,OUTER_CHUNK_SECONDS)
            print(f'Chuẩn bị xử lý {len(plans)} đoạn, tổng {audio_seconds:.2f} giây.')

            def read_audio(plan):
                with sf.SoundFile(AUDIO_PATH) as stream:
                    stream.seek(plan['start_frame'])
                    samples = stream.read(plan['end_frame']-plan['start_frame'],dtype='float32')
                if len(samples) != plan['end_frame']-plan['start_frame'] or not np.isfinite(samples).all():
                    raise ValueError('Audio chunk invalid')
                return samples,hashlib.sha256(samples.tobytes()).hexdigest()

            def transcribe(samples):
                torch.cuda.synchronize()
                started = time.perf_counter()
                with torch.inference_mode():
                    response = asr({'array':samples,'sampling_rate':sample_rate},
                        chunk_length_s=CHUNK_LENGTH_SECONDS,generate_kwargs=dict(GENERATE_KWARGS))
                torch.cuda.synchronize()
                elapsed = time.perf_counter()-started
                if not isinstance(response,dict) or not isinstance(response.get('text'),str):
                    raise ValueError('Model returned invalid transcript')
                return {'text':response['text'].strip(),'inference_seconds':elapsed}

            def progress(result):
                print(f"{result['completed_chunks']}/{result['total_chunks']} đoạn | "
                      f"{result['processed_audio_seconds']:.1f}/{audio_seconds:.1f}s audio | "
                      f"cache {result['cache_hits']}",flush=True)
                display(FileLink(str(store.folder/'result.json')))

            try:
                result = run_full_chunks(store,plans,read_audio,transcribe,progress)
            except Exception as exc:
                failed = json.loads((store.folder/'result.json').read_text(encoding='utf-8'))
                package_result(store,failed)
                fail('inference','Chưa xử lý hết video. Đã giữ các đoạn hoàn tất; tải ZIP hoặc chạy lại cell này để tiếp tục. Loại lỗi: '+type(exc).__name__,exc)
            package_result(store,result)
            print('ĐÃ XỬ LÝ HẾT AUDIO:',result['completed_chunks'],'đoạn.')
            print('Inference mới:',round(result['inference_seconds_this_attempt'],2),'giây')
            print('RTF toàn lượt (chỉ có khi không cache):',result['rtf'])
            print('Chất lượng nội dung: chưa được đánh giá cho toàn video.')
            return result

        full_result = run_full_video()
        ''') ,
        cell('markdown', '''
        ## Lưu và chạy tiếp
        Tải ZIP kết quả, giải nén rồi mở report.html. ZIP có WAV, transcript,
        JSON, manifest và chunks/. Không mở HTML trực tiếp trong ZIP.

        - Cùng session: chạy lại cell 4, giữ RUN_TAG để dùng các đoạn đã hoàn tất.
        - Session mất/reset: không mặc định /kaggle/working còn dữ liệu. Muốn resume,
          cần đã tải checkpoint trước đó; giải nén, upload folder làm dataset riêng
          tư, Add Input và đặt RESTORE_RUN_DIR vào folder chứa manifest.json + chunks/.
          Input/model/revision/cấu hình/RUN_TAG phải trùng. Chưa kiểm thử resume GPU
          xuyên session trong phiên chuẩn bị này.
        - Muốn đo inference lại thật: đổi RUN_TAG rồi chạy cell 4. Cache hits không
          được tính thành tốc độ inference mới. Chỉ đọc rtf toàn lượt khi không cache.
        - Output rỗng được ghi rõ; không thay bằng transcript mẫu. Thiếu GPU/model
          hoặc chunk lỗi thì báo lỗi, giữ phần đã hoàn tất và không đánh dấu toàn bộ thành công.
        - Version 1 của notebook vẫn là thí nghiệm 31 giây. Baseline PhoWhisper-base
          gốc không thay đổi. Bản full-video chưa chạy GPU trước khi bạn upload MP4.
        ''')
    ]
    nb = {**template,'cells':cells}
    metadata = json.loads((DEST/'kernel-metadata.json').read_text(encoding='utf-8'))
    # Keep the same notebook identity and existing inputs. User attaches full MP4 next.
    metadata.update(code_file='phowhisper-medium31.ipynb',is_private=True,
                    enable_gpu=True,enable_internet=True,machine_shape='NvidiaTeslaT4')
    return nb,metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    args = parser.parse_args()
    nb,metadata = build()
    for name,data in [('phowhisper-medium31.ipynb',nb),('kernel-metadata.json',metadata)]:
        path = DEST/name
        if args.check:
            assert json.loads(path.read_text(encoding='utf-8')) == data,f'Out of date: {path}'
        else:
            path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Full-video notebook '+('checked' if args.check else 'built')+'; same Medium31 ID; no inference started.')


if __name__=='__main__':
    main()
