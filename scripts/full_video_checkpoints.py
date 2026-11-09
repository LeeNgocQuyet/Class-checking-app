"""Small, model-independent checkpoint workflow embedded in the Kaggle notebook."""
import hashlib
import json
import math
from pathlib import Path
import shutil
import time


def identity_key(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     allow_nan=False).encode('utf-8')).hexdigest()


def atomic_json(path, value):
    temporary = path.with_suffix(path.suffix + '.pending')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2,
                                    allow_nan=False) + '\n', encoding='utf-8')
    temporary.replace(path)


def chunk_plan(total_frames, sample_rate, seconds):
    if total_frames <= 0 or sample_rate <= 0 or not math.isfinite(seconds) or seconds <= 0:
        raise ValueError('Audio and chunk duration must be positive')
    length = round(sample_rate * seconds)
    if length < 1:
        raise ValueError('Chunk duration is shorter than one sample')
    return [{'index': i, 'start_frame': start, 'end_frame': min(start + length, total_frames),
             'sample_rate': sample_rate}
            for i, start in enumerate(range(0, total_frames, length))]


class ChunkStore:
    def __init__(self, root, identity):
        self.identity = identity
        self.key = identity_key(identity)
        self.folder = Path(root) / self.key
        self.chunks = self.folder / 'chunks'
        self.chunks.mkdir(parents=True, exist_ok=True)
        manifest = self.folder / 'manifest.json'
        if manifest.exists():
            previous = json.loads(manifest.read_text(encoding='utf-8'))
            if previous.get('request_key') != self.key or previous.get('identity') != identity:
                raise ValueError('Checkpoint manifest does not match this input/model/configuration')
        else:
            atomic_json(manifest, {'request_key': self.key, 'identity': identity})

    def restore(self, source):
        source = Path(source)
        manifest = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))
        if manifest.get('request_key') != self.key or manifest.get('identity') != self.identity:
            raise ValueError('Restore directory belongs to a different input/model/configuration')
        for path in (source / 'chunks').glob('*.json'):
            if not path.stem.isdigit():
                raise ValueError('Unexpected checkpoint filename')
            target = self.chunks / path.name
            if not target.exists():
                shutil.copyfile(path, target)

    def load(self, plan, pcm_sha256):
        path = self.chunks / f'{plan["index"]:04d}.json'
        if not path.exists():
            return None
        row = json.loads(path.read_text(encoding='utf-8'))
        if (row.get('status') != 'succeeded' or row.get('request_key') != self.key
                or row.get('plan') != plan or row.get('pcm_sha256') != pcm_sha256):
            raise ValueError('Invalid checkpoint; do not reuse it with this audio/configuration')
        self.validate_output(row)
        if (not isinstance(row.get('empty_output'), bool)
                or row['empty_output'] != (not bool(row['text'].strip()))):
            raise ValueError('Invalid empty-output flag in checkpoint')
        return row

    @staticmethod
    def validate_output(row):
        if not isinstance(row.get('text'), str):
            raise ValueError('STT returned an invalid transcript type')
        seconds = row.get('inference_seconds')
        if (isinstance(seconds, bool) or not isinstance(seconds, (int, float))
                or not math.isfinite(seconds) or seconds < 0):
            raise ValueError('STT returned an invalid inference duration')

    def save(self, plan, pcm_sha256, output):
        self.validate_output(output)
        row = {'status': 'succeeded', 'request_key': self.key, 'plan': plan,
               'pcm_sha256': pcm_sha256, 'text': output['text'],
               'inference_seconds': output['inference_seconds'],
               'empty_output': not bool(output['text'].strip())}
        atomic_json(self.chunks / f'{plan["index"]:04d}.json', row)
        return row

    def snapshot(self, rows, plans, status, elapsed, error=None):
        segments = [{'index': row['plan']['index'],
                     'start': row['plan']['start_frame'] / row['plan']['sample_rate'],
                     'end': row['plan']['end_frame'] / row['plan']['sample_rate'],
                     'text': row['text'], 'empty_output': row['empty_output'],
                     'inference_seconds': row['inference_seconds'], 'cached': row['cached']}
                    for row in rows]
        cached = sum(row['cached'] for row in rows)
        audio_seconds = plans[-1]['end_frame'] / plans[-1]['sample_rate']
        fresh_seconds = sum(row['inference_seconds'] for row in rows if not row['cached'])
        fresh_audio_seconds = sum(s['end'] - s['start'] for s in segments if not s['cached'])
        result = {'schema_version': 1, 'status': status, 'request_key': self.key,
                  'identity': self.identity, 'audio_seconds': audio_seconds,
                  'completed_chunks': len(rows), 'total_chunks': len(plans),
                  'processed_audio_seconds': sum(s['end']-s['start'] for s in segments),
                  'cache_hits': cached, 'new_chunks': len(rows)-cached,
                  'attempt_wall_seconds': elapsed,
                  'inference_seconds_this_attempt': fresh_seconds,
                  'stored_inference_seconds_all_chunks': sum(row['inference_seconds'] for row in rows),
                  'new_audio_seconds_this_attempt': fresh_audio_seconds,
                  'new_inference_rtf': fresh_seconds/fresh_audio_seconds if fresh_audio_seconds else None,
                  'rtf': fresh_seconds/audio_seconds if status == 'completed' and not cached else None,
                  'segments': segments, 'error': error,
                  'quality_status': 'not_evaluated_for_full_video', 'wer': None, 'cer': None,
                  'timestamp_note': 'Segment boundaries are audio chunk ranges, not aligned word/sentence timestamps.'}
        atomic_json(self.folder / 'result.json', result)
        text = '\n\n'.join(s['text'] for s in segments if s['text'])
        if status != 'completed':
            text = '[PARTIAL TRANSCRIPT - processing not completed]\n\n' + text
        (self.folder / 'transcript.txt').write_text(text + '\n', encoding='utf-8')
        return result


def run_full_chunks(store, plans, read_audio, transcribe, on_progress=None):
    if not plans:
        raise ValueError('No audio chunks to process')
    rows = []
    started = time.perf_counter()
    try:
        for plan in plans:
            samples, pcm_sha256 = read_audio(plan)
            row = store.load(plan, pcm_sha256)
            cached = row is not None
            if row is None:
                row = store.save(plan, pcm_sha256, transcribe(samples))
            rows.append({**row, 'cached': cached})
            result = store.snapshot(rows, plans, 'running', time.perf_counter()-started)
            if on_progress:
                on_progress(result)
    except BaseException as exc:
        # Preserve completed chunks even on a notebook interrupt, then propagate it.
        store.snapshot(rows, plans, 'failed', time.perf_counter()-started,
                       {'exception_type': type(exc).__name__, 'failed_chunk': len(rows)})
        raise
    return store.snapshot(rows, plans, 'completed', time.perf_counter()-started)
