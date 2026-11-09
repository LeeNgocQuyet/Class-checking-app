"""Build a 0-31s inference-only comparison; ground truth stays local for scoring."""
import json
from pathlib import Path
from build_phowhisper_demo import cell
from build_phowhisper_diagnostics import build

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT/'notebooks'/'phowhisper-reference31'


def main():
    nb, metadata = build()
    nb['cells'][0] = cell('markdown', '''
        # Đối chiếu STT trên 0–31 giây audio thật

        Người dùng đã cung cấp bản chép đúng cho phạm vi này. Reference chỉ dùng
        chấm ở local sau khi tải output, không upload vào notebook, prompt,
        context hoặc dùng sửa output. Mọi model đều pretrained, không fine-tune.
        A/B/C giữ các đối chứng PhoWhisper-base; D là Whisper-large-v3-turbo.
        Một đoạn này chỉ phục vụ chẩn đoán/phát triển, chưa là tập test độc lập.
        ''')
    config = next(c for c in nb['cells'] if c['cell_type']=='code' and 'MODEL_ID =' in c['source'])
    config['source'] = config['source'].replace('DURATION_SECONDS = 60.0', 'DURATION_SECONDS = 31.0').replace('/kaggle/working/phowhisper_diagnostics', '/kaggle/working/phowhisper_reference31')
    nb['cells'].extend([
        cell('markdown', '''
        ## D. Một model đối chứng pretrained, cùng input, không có reference trong prompt
        D dùng pipeline/cửa sổ 25 giây và chỉ định tiếng Việt như B, với model
        và processor riêng của checkpoint mới. Khác kiến trúc/số tham số và
        feature extractor; chưa phải phép thử tách từng yếu tố. Không tự chọn D
        làm model demo trước khi đối chiếu reference.
        ''') ,
        cell('code', r'''
        candidate_id = 'openai/whisper-large-v3-turbo'
        candidate_revision = '41f01f3fe87f28c78e2fbf8b568835947dd65ed9'
        candidate_kwargs = {'language': 'vi', 'task': 'transcribe', 'do_sample': False, 'num_beams': 1}
        name = 'D_whisper_turbo25_vi_greedy'
        print('\nĐang tải model đối chứng:', candidate_id)
        candidate_load_started = time.perf_counter()
        try:
            candidate_processor = AutoProcessor.from_pretrained(candidate_id, revision=candidate_revision)
            candidate_model = AutoModelForSpeechSeq2Seq.from_pretrained(candidate_id,
                revision=candidate_revision, dtype=torch.float16, use_safetensors=True)
            candidate_asr = pipeline(task='automatic-speech-recognition', model=candidate_model,
                tokenizer=candidate_processor.tokenizer, feature_extractor=candidate_processor.feature_extractor,
                device=0, dtype=torch.float16)
            torch.cuda.synchronize()
            candidate_load_seconds = time.perf_counter() - candidate_load_started
            write_json(diagnostic_dir/'candidate_generation_config.json', candidate_model.generation_config.to_dict())
            torch.cuda.synchronize()
            started = time.perf_counter()
            with torch.inference_mode():
                response = candidate_asr({'array': audio.copy(), 'sampling_rate': sample_rate},
                    chunk_length_s=25, generate_kwargs=candidate_kwargs)
            torch.cuda.synchronize()
            elapsed = time.perf_counter() - started
            transcript = response['text'].strip()
            if not transcript:
                raise ValueError('Empty transcript')
            row = {'status':'succeeded','name':name,'model_id':candidate_id,
                'model_revision':candidate_revision, 'generate_kwargs':candidate_kwargs,
                'model_load_seconds':candidate_load_seconds, 'inference_seconds':elapsed,
                'rtf':elapsed/audio_seconds, 'transcription':transcript,
                'replacement_characters':transcript.count('\ufffd'), 'segments':[],
                'ground_truth_available':False,'wer':None,'cer':None,
                'device':'cuda:0','gpu':gpu_name,'dtype':'float16'}
            (diagnostic_dir/(name+'.txt')).write_text(transcript+'\n',encoding='utf-8')
            print(transcript)
            print(f'Model load: {candidate_load_seconds:.2f}s | Inference: {elapsed:.2f}s | RTF: {elapsed/audio_seconds:.3f}')
        except Exception as exc:
            row = {'status':'failed','name':name,'model_id':candidate_id,
                   'model_revision':candidate_revision,'exception_type':type(exc).__name__}
            print('Model đối chứng thất bại:',type(exc).__name__,'; không tạo transcript thay thế.')
        outputs.append(row)
        write_json(diagnostic_dir/'diagnostics.json', {
            'diagnostic_id':diagnostic_id,'environment':environment,
            'input_file':INPUT_PATH.name,'input_sha256':digest(INPUT_PATH),
            'prepared_audio_sha256':digest(AUDIO_PATH),'audio_seconds':audio_seconds,
            'input_start_seconds':START_SECONDS,'source_manifest':source_manifest,
            'variants':outputs,'quality_status':'pending_local_scoring_against_user_reference',
            'reference_used_for_inference':False,
            'timing_note':'Sequential diagnostic calls include warm-up effects; not a speed benchmark.'})
        display(FileLink(str(diagnostic_dir/'diagnostics.json')))
        ''')
    ])
    nb['cells'].extend([
        cell('markdown', '''
        ## E/F. Đối chứng đường giải mã của Whisper turbo
        E giữ cách chia 20 giây như C. F dùng generate long-form với toàn bộ
        audio 31 giây, không cắt mất phần quá 30 giây và có timestamp nội bộ.
        Không dùng reference, prompt hoặc context tài liệu.
        ''') ,
        cell('code', r'''
        for name, mode in [('E_turbo_direct20_vi', 'segments20'), ('F_turbo_native31_vi', 'native31')]:
            print('\nĐang chạy:', name)
            original_candidate_generation = None
            try:
                if outputs[-1].get('name') == 'D_whisper_turbo25_vi_greedy' and outputs[-1]['status'] != 'succeeded':
                    raise RuntimeError('Candidate model unavailable')
                original_candidate_generation = copy.deepcopy(candidate_model.generation_config)
                kwargs = {'language':'vi','task':'transcribe','do_sample':False,'num_beams':1}
                segments = []
                torch.cuda.synchronize()
                started = time.perf_counter()
                with torch.inference_mode():
                    if mode == 'segments20':
                        for start_sample in range(0,len(audio),20*sample_rate):
                            excerpt = audio[start_sample:start_sample+20*sample_rate]
                            features = candidate_processor(excerpt,sampling_rate=sample_rate,
                                return_tensors='pt',return_attention_mask=True)
                            inputs = features.input_features.to(device='cuda:0',dtype=torch.float16)
                            call_kwargs = dict(kwargs)
                            if 'attention_mask' in features:
                                call_kwargs['attention_mask'] = features.attention_mask.to('cuda:0')
                            ids = candidate_model.generate(inputs,**call_kwargs)
                            decoded = candidate_processor.batch_decode(ids,skip_special_tokens=True)[0].strip()
                            segments.append({'start':start_sample/sample_rate,
                                'end':(start_sample+len(excerpt))/sample_rate,'text':decoded})
                        transcript = ' '.join(s['text'] for s in segments).strip()
                    else:
                        features = candidate_processor(audio.copy(),sampling_rate=sample_rate,
                            return_tensors='pt',truncation=False,padding='longest',return_attention_mask=True)
                        inputs = features.input_features.to(device='cuda:0',dtype=torch.float16)
                        kwargs.update(return_timestamps=True,condition_on_prev_tokens=False)
                        ids = candidate_model.generate(inputs,
                            attention_mask=features.attention_mask.to('cuda:0'),**kwargs)
                        transcript = candidate_processor.batch_decode(ids,skip_special_tokens=True)[0].strip()
                torch.cuda.synchronize()
                elapsed = time.perf_counter()-started
                if not transcript:
                    raise ValueError('Empty transcript')
                row = {'status':'succeeded','name':name,'model_id':candidate_id,
                    'model_revision':candidate_revision,'generate_kwargs':kwargs,
                    'inference_seconds':elapsed,'rtf':elapsed/audio_seconds,
                    'transcription':transcript,'replacement_characters':transcript.count('\ufffd'),
                    'segments':segments,'ground_truth_available':False,'wer':None,'cer':None,
                    'device':'cuda:0','gpu':gpu_name,'dtype':'float16'}
                (diagnostic_dir/(name+'.txt')).write_text(transcript+'\n',encoding='utf-8')
                print(transcript)
                print(f'Inference: {elapsed:.2f}s | RTF: {elapsed/audio_seconds:.3f}')
            except Exception as exc:
                row = {'status':'failed','name':name,'model_id':candidate_id,
                    'model_revision':candidate_revision,'exception_type':type(exc).__name__}
                print('Đối chứng thất bại:',type(exc).__name__,'; không tạo transcript thay thế.')
            finally:
                if original_candidate_generation is not None:
                    candidate_model.generation_config = original_candidate_generation
            outputs.append(row)
            write_json(diagnostic_dir/'diagnostics.json', {
                'diagnostic_id':diagnostic_id,'environment':environment,
                'input_file':INPUT_PATH.name,'input_sha256':digest(INPUT_PATH),
                'prepared_audio_sha256':digest(AUDIO_PATH),'audio_seconds':audio_seconds,
                'input_start_seconds':START_SECONDS,'source_manifest':source_manifest,
                'variants':outputs,'quality_status':'pending_local_scoring_against_user_reference',
                'reference_used_for_inference':False,
                'timing_note':'Sequential calls include warm-up effects; not a speed benchmark.'})
        display(FileLink(str(diagnostic_dir/'diagnostics.json')))
        ''')
    ])
    metadata.update(id='quyetlengoc/kltn-stt-reference31-20261105',
                    title='KLTN STT Reference31 20261105', code_file='phowhisper-reference31.ipynb')
    DEST.mkdir(parents=True,exist_ok=True)
    for name,data in [('phowhisper-reference31.ipynb',nb),('kernel-metadata.json',metadata)]:
        (DEST/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('31-second comparison built; no reference text in notebook; original notebooks untouched.')


if __name__=='__main__':
    main()
