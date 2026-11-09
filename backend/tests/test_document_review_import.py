import csv
import hashlib
import json
from pathlib import Path

import pytest

from app.preprocessing.domain import PreprocessingError
from app.preprocessing.review_import import import_document_review
from app.preprocessing.storage import write_json
from test_preprocessing import read_units, review_fixture


def change_rows(review, **changes):
    path = review / 'review.csv'
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        rows, fields = list(reader), reader.fieldnames
    rows[0].update(changes)
    with path.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def prepare_review(tmp_path):
    from app.preprocessing.review import export_document_review
    root, outcome, raw = review_fixture(tmp_path)
    review = tmp_path / 'review'
    export_document_review(root, review)
    return root, outcome, review, raw


def test_pending_review_does_not_approve_or_publish(tmp_path):
    root, _, review, _ = prepare_review(tmp_path)
    result = import_document_review(root, review)
    assert result['approved_units'] == 0 and result['pending_units'] == 1
    assert not (root / 'reviewed-latest.json').exists()


def test_large_review_field_is_accepted_without_approving(tmp_path):
    root, _, review, _ = prepare_review(tmp_path)
    change_rows(review, notes='explicit fixture note ' * 10000)
    result = import_document_review(root, review, check_only=True)
    assert result['approved_units'] == 0 and result['pending_units'] == 1


def test_review_edit_creates_new_revision_and_preserves_inputs(tmp_path):
    root, parent, review, raw = prepare_review(tmp_path)
    edited = 'Explicit human-reviewed fixture text with a corrected source passage.'
    change_rows(review, decision='edit_text', review_text=edited, notes='Explicit reviewer fixture')
    before = hashlib.sha256((review / 'review.csv').read_bytes()).hexdigest()
    result = import_document_review(root, review, reviewer='Fixture reviewer')
    batch = json.loads(Path(result['batch_report']).read_text(encoding='utf-8'))
    assert batch['status'] == 'prepared' and batch['review_inputs'] == 0
    derived = batch['entries'][0]
    assert derived['request_key'] != parent['request_key']
    unit = read_units(derived)[0]
    assert unit['text'] == edited and unit['native_text'] == raw
    assert unit['review']['approved'] and unit['review']['reviewer'] == 'Fixture reviewer'
    assert unit['eligible_for_terminology'] and derived['result']['review_unit_ids'] == []
    assert read_units(parent)[0]['raw_text'] == raw
    assert hashlib.sha256((review / 'review.csv').read_bytes()).hexdigest() == before
    again = import_document_review(root, review, reviewer='Fixture reviewer')
    assert again['review_revision'] == result['review_revision']
    assert len(list((root / 'documents').iterdir())) == 2


def test_review_requires_real_reviewer_for_approval(tmp_path):
    root, _, review, _ = prepare_review(tmp_path)
    change_rows(review, decision='keep_native')
    checked = import_document_review(root, review, check_only=True)
    assert checked['approved_units'] == 1 and not (root / 'reviewed-latest.json').exists()
    with pytest.raises(PreprocessingError) as caught:
        import_document_review(root, review)
    assert caught.value.code == 'REVIEWER_REQUIRED'


@pytest.mark.parametrize('changes,code', [
    ({'review_basis': 'wrong'}, 'REVIEW_BASIS_MISMATCH'),
    ({'source_id': 'wrong'}, 'REVIEW_BASIS_MISMATCH'),
    ({'decision': 'accept_ocr'}, 'REVIEW_OCR_EMPTY'),
    ({'decision': 'edit_text', 'review_text': ''}, 'REVIEW_TEXT_REQUIRED'),
    ({'decision': 'edit_text', 'review_text': '\x01'}, 'REVIEW_TEXT_EMPTY'),
    ({'decision': 'keep_native', 'review_text': 'unapplied fixture'}, 'REVIEW_DECISION_INVALID'),
    ({'decision': 'invented-decision'}, 'REVIEW_DECISION_INVALID'),
    ({'native_text': 'tampered displayed source fixture'}, 'REVIEW_READONLY_CHANGED'),
])
def test_invalid_review_rejected_before_publish(tmp_path, changes, code):
    root, _, review, _ = prepare_review(tmp_path)
    change_rows(review, **changes)
    with pytest.raises(PreprocessingError) as caught:
        import_document_review(root, review, reviewer='Fixture reviewer')
    assert caught.value.code == code
    assert not (root / 'reviewed-latest.json').exists()
    assert len(list((root / 'documents').iterdir())) == 1


def test_review_rejects_changed_preprocessing_revision(tmp_path):
    root, _, review, _ = prepare_review(tmp_path)
    change_rows(review, decision='keep_native')
    write_json(root / 'new-batch.json', {'entries': []})
    write_json(root / 'latest.json', {'report': 'new-batch.json'})
    with pytest.raises(PreprocessingError) as caught:
        import_document_review(root, review, reviewer='Fixture reviewer')
    assert caught.value.code == 'REVIEW_STALE'


def test_visual_review_decision_keeps_unit_ineligible(tmp_path):
    root, _, review, _ = prepare_review(tmp_path)
    change_rows(review, decision='needs_visual_review', notes='Explicit diagram review fixture')
    result = import_document_review(root, review, reviewer='Fixture reviewer')
    batch = json.loads(Path(result['batch_report']).read_text(encoding='utf-8'))
    unit = read_units(batch['entries'][0])[0]
    assert not unit['eligible_for_terminology'] and not unit['review']['approved']
    assert result['approved_units'] == 0 and result['pending_units'] == 1


def test_reset_to_pending_creates_revision_without_reusing_old_approvals(tmp_path):
    root, _, review, _ = prepare_review(tmp_path)
    change_rows(review, decision='keep_native')
    first = import_document_review(root, review, reviewer='Fixture reviewer')
    change_rows(review, decision='pending')
    second = import_document_review(root, review, reviewer='Fixture reviewer')
    assert second['review_revision'] != first['review_revision']
    batch = json.loads(Path(second['batch_report']).read_text(encoding='utf-8'))
    unit = read_units(batch['entries'][0])[0]
    assert not unit['eligible_for_terminology'] and second['approved_units'] == 0
