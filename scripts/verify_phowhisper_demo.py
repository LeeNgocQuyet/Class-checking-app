"""Check downloaded real Kaggle demo artifacts; does not run a model or upload data."""
import argparse
import hashlib
import html
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import wave


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


class ReportParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.audio_sources = []
        self.external_resources = []

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if tag == 'audio' and name == 'src':
                self.audio_sources.append(value)
            if name in ('src', 'href') and value and value.startswith(('http:', 'https:', '//')):
                self.external_resources.append(value)


def verify(root, original_input=None):
    paths = sorted(root.rglob('result.json'))
    if not paths:
        raise ValueError('No result.json found in the downloaded output directory')
    results = []
    by_id = {}
    for path in paths:
        result = json.loads(path.read_text(encoding='utf-8'))
        folder = path.parent
        assert result['status'] == 'succeeded', path
        assert result['environment']['model'] == 'vinai/PhoWhisper-base', path
        assert 'T4' in result['environment']['gpu'], path
        assert result['environment']['device'] == 'cuda:0', path
        assert result['environment']['dtype'] == 'float16', path
        assert result['transcription'].strip(), path
        assert result['wer'] is None and result['cer'] is None, 'No ground truth supplied'
        for key in ('audio_duration_seconds', 'inference_seconds', 'rtf',
                    'model_load_seconds_this_session', 'audio_prepare_seconds'):
            assert math.isfinite(result[key]) and result[key] >= 0, (path, key)
        assert result['audio_duration_seconds'] > 0 and result['inference_seconds'] > 0
        assert math.isclose(result['rtf'], result['inference_seconds'] / result['audio_duration_seconds'])
        for name in ('result.json', 'transcript.txt', 'report.html', 'demo_audio.wav'):
            assert (folder / name).is_file() and (folder / name).stat().st_size > 0
        assert (folder / 'transcript.txt').read_text(encoding='utf-8').strip() == result['transcription']
        audio = folder / 'demo_audio.wav'
        assert digest(audio) == result['prepared_audio_sha256']
        with wave.open(str(audio)) as wav:
            assert wav.getframerate() == 16000 and wav.getnchannels() == 1
            assert wav.getsampwidth() == 2
            assert math.isclose(wav.getnframes() / wav.getframerate(), result['audio_duration_seconds'])
        if original_input:
            assert digest(original_input) == result['input_sha256']
        manifest = result.get('source_manifest')
        if manifest and manifest.get('clip_file') == result['input_file']:
            assert manifest['clip_sha256'] == result['input_sha256']
        report = (folder / 'report.html').read_text(encoding='utf-8')
        assert html.escape(result['transcription']) in report
        parser = ReportParser()
        parser.feed(report)
        assert parser.audio_sources == ['demo_audio.wav']
        assert not parser.external_resources, 'Fallback report must not depend on Internet resources'
        summary = {'run_id': result['run_id'], 'gpu': result['environment']['gpu'],
                   'audio_seconds': result['audio_duration_seconds'],
                   'model_load_seconds': result['model_load_seconds_this_session'],
                   'inference_seconds': result['inference_seconds'], 'rtf': result['rtf'],
                   'call_index': result['inference_call_index_this_session'],
                   'report': str(folder / 'report.html')}
        results.append(summary)
        by_id[result['run_id']] = result
    rerun_paths = sorted(root.rglob('rerun_check.json'))
    for path in rerun_paths:
        check = json.loads(path.read_text(encoding='utf-8'))
        assert check['status'] == 'passed' and all(check['checks'].values())
        first, second = by_id[check['first_run_id']], by_id[check['second_run_id']]
        assert first['input_sha256'] == second['input_sha256']
        assert first['prepared_audio_sha256'] == second['prepared_audio_sha256']
        assert first['run_id'] != second['run_id']
        assert second['inference_call_index_this_session'] == first['inference_call_index_this_session'] + 1
        assert check['first_inference_seconds'] == first['inference_seconds']
        assert check['second_inference_seconds'] == second['inference_seconds']
    return {'status': 'passed', 'runs': results, 'rerun_checks': len(rerun_paths),
            'scope': 'Artifact/provenance checks; no human accuracy judgment or browser/audio playback test.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output_dir', type=Path)
    parser.add_argument('--input', type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.output_dir, args.input), ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
