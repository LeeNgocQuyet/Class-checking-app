from array import array
import csv
import json
import wave

import pytest

from app.preprocessing.domain import PreprocessingError
from app.preprocessing.pilot import check_pilot, prepare_pilot
from app.preprocessing.services import PreprocessingService
from app.preprocessing.storage import ResultStore, write_json


class FixtureChunker:
    identity = {'adapter': 'explicit-fixture-chunker'}

    def chunks(self, source, output_dir):
        output_dir.mkdir()
        with wave.open(str(source), 'rb') as audio:
            pcm = audio.readframes(audio.getnframes())
        paths = []
        for index, content in enumerate([pcm[:4 * 32000], pcm[4 * 32000:]]):
            path = output_dir / f'{index:04d}.wav'
            with wave.open(str(path), 'wb') as audio:
                audio.setnchannels(1)
                audio.setsampwidth(2)
                audio.setframerate(16000)
                audio.writeframes(content)
            paths.append(path)
        return paths


def media_fixture(tmp_path):
    source = tmp_path / 'explicit-audio-fixture.wav'
    pcm = array('h', range(-1000, 1000)).tobytes() * 48
    with wave.open(str(source), 'wb') as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(pcm)
    root = tmp_path / 'preprocessed'
    service = PreprocessingService(ResultStore(root), {}, FixtureChunker())
    outcome = service.prepare_media(source)
    write_json(root / 'batch.json', {'entries': [outcome]})
    write_json(root / 'latest.json', {'report': 'batch.json'})
    return root, pcm


def edit_annotation(root, **changes):
    path = root / 'annotations.csv'
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        rows, fields = list(reader), reader.fieldnames
    rows[0].update(changes)
    with path.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def test_pilot_copies_exact_pcm_across_prepared_chunks(tmp_path):
    root, pcm = media_fixture(tmp_path)
    pilot = tmp_path / 'pilot'
    result = prepare_pilot(root, pilot, [3], 2)
    assert result['clip_count'] == 1 and result['total_audio_seconds'] == 2
    manifest = json.loads((pilot / 'manifest.json').read_text(encoding='utf-8'))
    clip = manifest['clips'][0]
    with wave.open(str(pilot / clip['file']), 'rb') as audio:
        assert audio.readframes(audio.getnframes()) == pcm[3 * 32000:5 * 32000]
    assert (pilot / clip['reference_file']).read_text(encoding='utf-8') == ''
    assert check_pilot(pilot)['ready_count'] == 0


def test_reference_requires_text_and_explicit_audio_confirmation(tmp_path):
    root, _ = media_fixture(tmp_path)
    pilot = tmp_path / 'pilot'
    prepare_pilot(root, pilot, [0], 2)
    reference = pilot / 'references/clip-01.txt'
    reference.write_text('Explicit human reference fixture.', encoding='utf-8')
    assert check_pilot(pilot)['ready_count'] == 0
    edit_annotation(pilot, audio_reviewed='yes', reference_status='confirmed')
    assert check_pilot(pilot)['status'] == 'reference_ready'
    reference.write_text('', encoding='utf-8')
    assert check_pilot(pilot)['ready_count'] == 0


def test_pilot_rerun_preserves_existing_reference(tmp_path):
    root, _ = media_fixture(tmp_path)
    pilot = tmp_path / 'pilot'
    prepare_pilot(root, pilot, [0], 2)
    reference = pilot / 'references/clip-01.txt'
    reference.write_text('Explicit existing annotation fixture.', encoding='utf-8')
    with pytest.raises(PreprocessingError) as caught:
        prepare_pilot(root, pilot, [0], 2)
    assert caught.value.code == 'PILOT_EXISTS'
    assert reference.read_text(encoding='utf-8') == 'Explicit existing annotation fixture.'


def test_pilot_rejects_changed_audio_and_wrong_source_annotation(tmp_path):
    root, _ = media_fixture(tmp_path)
    pilot = tmp_path / 'pilot'
    prepare_pilot(root, pilot, [0], 2)
    edit_annotation(pilot, source_file='wrong source fixture')
    with pytest.raises(PreprocessingError):
        check_pilot(pilot)
    edit_annotation(pilot, source_file='explicit-audio-fixture.wav')
    (pilot / 'audio/clip-01.wav').write_bytes(b'explicit tampered audio fixture')
    with pytest.raises(PreprocessingError) as caught:
        check_pilot(pilot)
    assert caught.value.code == 'PILOT_INVALID'


@pytest.mark.parametrize('starts,seconds', [([-1], 2), ([0, 0], 2), ([0], 61), ([0], float('nan'))])
def test_invalid_pilot_selection(tmp_path, starts, seconds):
    root, _ = media_fixture(tmp_path)
    with pytest.raises(PreprocessingError) as caught:
        prepare_pilot(root, tmp_path / 'pilot', starts, seconds)
    assert caught.value.code == 'PILOT_INTERVAL_INVALID'
