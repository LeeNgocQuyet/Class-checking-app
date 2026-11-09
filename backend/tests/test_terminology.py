import json
from pathlib import Path

import pytest

from app.checkpoints import file_digest
from app.preprocessing.domain import PreprocessingError
from app.preprocessing.services import PreprocessingService
from app.preprocessing.storage import ResultStore, write_json
from app.terminology.checkpoint import verify_checkpoint
from app.terminology.domain import CandidateScores
from app.terminology.infrastructure import TfidfBaseline, KeyBertRanker
from app.terminology.services import TerminologyService
from app.terminology.text import TOKEN_RE, normalize_for_terms, source_tokens, valid_term
from test_preprocessing import FixtureReader


class FixtureRanker:
    identity = {'method': 'explicit-fixture-ranker', 'version': 1}

    def __init__(self):
        self.calls = 0

    def rank(self, texts, candidates):
        self.calls += 1
        return [CandidateScores(term, {0: 0.5}) for term in candidates], {'fixture': True}


def corpus_fixture(tmp_path):
    source = tmp_path / 'explicit-source-fixture.pdf'
    source.write_bytes(b'explicit source fixture input')
    text = "An explicit source explains abstract indexing, memory allocation and ABC interfaces. Don't lose source evidence."
    root = tmp_path / 'preprocessed'
    service = PreprocessingService(ResultStore(root), {'.pdf': FixtureReader(text)})
    outcome = service.prepare_document(source)
    write_json(root / 'batch.json', {'entries': [outcome]})
    write_json(root / 'latest.json', {'report': 'batch.json'})
    return root, outcome, text


def test_source_token_offsets_match_baseline_normalization():
    text = "Don't lose ĐẶC-TRƯNG, ABC or Unicode İndex evidence."
    tokens = source_tokens(text)
    assert [term for term, _, _ in tokens] == TOKEN_RE.findall(normalize_for_terms(text))
    assert text[tokens[0][1]:tokens[0][2]] == "Don't"
    assert any(term == 'đặc-trưng' and text[start:end] == 'ĐẶC-TRƯNG' for term, start, end in tokens)


def test_urls_are_removed_without_changing_evidence_offsets():
    text = 'See https://example.org/irrelevant-path then inspect abstract indexing.'
    tokens = source_tokens(text)
    assert [term for term, _, _ in tokens] == TOKEN_RE.findall(normalize_for_terms(text))
    assert all(term not in {'https', 'example', 'org', 'irrelevant-path'} for term, _, _ in tokens)
    assert any(term == 'indexing' and text[start:end] == 'indexing' for term, start, end in tokens)


def test_url_only_unit_is_excluded_from_embedding_input(tmp_path):
    pytest.importorskip('sklearn')
    root, outcome, _ = corpus_fixture(tmp_path)
    source = tmp_path / 'explicit-url-fixture.pdf'
    source.write_bytes(b'explicit URL fixture input')
    reader = FixtureReader('https://example.org/a-long-explicit-fixture-link')
    service = PreprocessingService(ResultStore(root), {'.pdf': reader})
    url_outcome = service.prepare_document(source)
    write_json(root / 'batch.json', {'entries': [outcome, url_outcome]})
    result = TerminologyService(root, TfidfBaseline(), FixtureRanker()).extract(top_k=10)
    assert result['result']['excluded_units'] == 1
    assert result['result']['unique_scoring_units'] == 1


def test_short_acronyms_are_derived_from_source():
    pytest.importorskip('sklearn')
    baseline = TfidfBaseline()
    candidates, scores = baseline.prepare(['Explicit text containing ABC indexing interfaces.'])
    assert 'abc' in candidates and {row.term for row in scores} == set(candidates)
    assert not valid_term('xyz', baseline.stopwords, {'abc'})
    assert not valid_term('and records', baseline.stopwords, set())


def test_both_methods_share_candidates_and_every_term_has_source_spans(tmp_path):
    pytest.importorskip('sklearn')
    root, parent, text = corpus_fixture(tmp_path)
    ranker = FixtureRanker()
    service = TerminologyService(root, TfidfBaseline(), ranker)
    first = service.extract(top_k=20)
    assert not first['cache_hit'] and first['result']['quality_evaluation'] == 'pending_human_labels'
    assert first['result']['candidate_count'] > 0 and first['result']['excluded_units'] == 0
    output = Path(first['output_dir'])
    candidates = set(json.loads((output / 'candidates.json').read_text(encoding='utf-8')))
    for method in ['tfidf', 'keybert']:
        rows = json.loads((output / f'{method}.json').read_text(encoding='utf-8'))
        for row in rows:
            assert row['term'] in candidates and row['occurrences']
            for occurrence in row['occurrences']:
                assert occurrence['request_key'] == parent['request_key']
                assert occurrence['page'] == 1
                assert text[occurrence['start_char']:occurrence['end_char']] == occurrence['surface']
                assert ' '.join(token for token, _, _ in source_tokens(occurrence['surface'])) == row['term']
    assert service.extract(top_k=20)['cache_hit'] and ranker.calls == 1


def test_ranker_cannot_inject_terms_outside_source_pool(tmp_path):
    pytest.importorskip('sklearn')
    root, _, _ = corpus_fixture(tmp_path)

    class InvalidRanker:
        identity = {'method': 'explicit-invalid-fixture'}

        def rank(self, texts, candidates):
            return [CandidateScores('invented term outside source', {0: 1.0})], {}

    with pytest.raises(PreprocessingError) as caught:
        TerminologyService(root, TfidfBaseline(), InvalidRanker()).extract()
    assert caught.value.code == 'TERM_RANKING_INVALID'


def test_unreviewed_units_remain_excluded(tmp_path):
    pytest.importorskip('sklearn')
    root = tmp_path / 'preprocessed'
    source = tmp_path / 'explicit-review-fixture.pdf'
    source.write_bytes(b'explicit source fixture')
    service = PreprocessingService(ResultStore(root), {'.pdf': FixtureReader('')})
    outcome = service.prepare_document(source)
    write_json(root / 'batch.json', {'entries': [outcome]})
    write_json(root / 'latest.json', {'report': 'batch.json'})
    with pytest.raises(PreprocessingError) as caught:
        TerminologyService(root, TfidfBaseline(), FixtureRanker()).extract()
    assert caught.value.code == 'TERM_CORPUS_EMPTY'


def test_reviewed_corpus_uses_explicit_approval_revision(tmp_path):
    pytest.importorskip('sklearn')
    from test_document_review_import import change_rows, prepare_review
    from app.preprocessing.review_import import import_document_review
    root, _, review, _ = prepare_review(tmp_path)
    change_rows(review, decision='edit_text', review_text='Explicit reviewed fixture describing abstract indexing.')
    import_document_review(root, review, reviewer='Fixture reviewer')
    result = TerminologyService(root, TfidfBaseline(), FixtureRanker()).extract(reviewed=True)
    assert result['result']['eligible_source_units'] == 1
    rows = json.loads((Path(result['output_dir']) / 'tfidf.json').read_text(encoding='utf-8'))
    assert all(ref['review_approved'] for row in rows for ref in row['occurrences'])


def test_checkpoint_hash_verification_is_offline_and_rejects_changes(tmp_path):
    weights = tmp_path / 'model.safetensors'
    weights.write_bytes(b'explicit checkpoint fixture')
    write_json(tmp_path / 'checkpoint-manifest.json', {'model_id': 'explicit-fixture-model',
               'revision': 'explicit-fixture-revision', 'files': {weights.name: file_digest(weights)}})
    assert verify_checkpoint(tmp_path)['model_id'] == 'explicit-fixture-model'
    weights.write_bytes(b'explicit changed checkpoint fixture')
    with pytest.raises(PreprocessingError) as caught:
        verify_checkpoint(tmp_path)
    assert caught.value.code == 'EMBEDDING_CHECKPOINT_INVALID'


def test_keybert_window_pooling_covers_long_input_and_single_document():
    np = pytest.importorskip('numpy')
    pytest.importorskip('sklearn')

    class FixtureTokenizer:
        def num_special_tokens_to_add(self, pair=False):
            return 2

        def __call__(self, text, **kwargs):
            return {'input_ids': list(range(10))}

        def decode(self, tokens, **kwargs):
            return ' '.join(str(token) for token in tokens)

    class FixtureEncoder:
        max_seq_length = 6
        tokenizer = FixtureTokenizer()

        def encode(self, texts, **kwargs):
            return np.asarray([[1.0, 0.0] for text in texts])

    class FixtureModel:
        def extract_keywords(self, docs, **kwargs):
            assert kwargs['doc_embeddings'].shape == (1, 2)
            assert np.allclose(kwargs['doc_embeddings'], [[1.0, 0.0]])
            return [('explicit source', 0.5)]

    ranker = object.__new__(KeyBertRanker)
    ranker.encoder, ranker.model, ranker.load_seconds = FixtureEncoder(), FixtureModel(), 0.0
    scores, runtime = ranker.rank(['Explicit source fixture'], ['explicit source'])
    assert scores[0].unit_scores == {0: 0.5} and runtime['token_windows'] == 3
