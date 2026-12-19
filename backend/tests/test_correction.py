from pathlib import Path

from app.terminology.correction import SlideContextualCorrector, phonetic_similarity, phonetic_skeleton
from app.terminology.evaluation import canonicalize_spoken_math, measure_asr_with_terms, measure_correction_impact
from app.terminology.mlm_reranker import MlmSlideContextualCorrector, XlmRobertaMaskedLmScorer
from app.terminology.weighting import extract_slide_bilingual_pairs


def test_phonetic_skeleton_maps_english_and_vietnamese_transliterations():
    assert phonetic_similarity('insertion short', 'insertion sort') == 1.0
    assert phonetic_similarity('in sớt', 'insert') >= 0.85
    assert phonetic_similarity('rì sét', 'reset') >= 0.85
    assert phonetic_similarity('xe lếch', 'select') >= 0.80
    assert phonetic_similarity('sy mát trích o đờ', 'symmetric order') >= 0.78
    assert phonetic_similarity('quích short', 'quick sort') >= 0.85


def test_slide_contextual_corrector_replaces_transliterated_slide_terms_and_abstains_on_vietnamese():
    slide_terms = {
        'insertion sort': 2.1,
        'quick sort': 2.0,
        'merge sort': 2.0,
        'symmetric order': 1.8,
        'reset': 1.5,
        'link': 1.5,
        'sắp xếp nhanh': 2.1,
    }
    corrector = SlideContextualCorrector(slide_terms)

    # 1. Dual-ASR alignment with Slide-verified English terms
    primary = 'chúng ta lùi lại rì sét cái linh khi chèn vào cuối danh sách liên kết'
    auxiliary = 'chúng ta lùi lại reset cái link khi chèn vào cuối danh sách liên kết'
    res = corrector.correct(primary, auxiliary_text=auxiliary)
    assert 'reset cái link' in res['corrected_text']
    assert 'danh sách liên kết' in res['corrected_text']
    assert len(res['edits']) == 2

    # 2. Standalone multi-syllable slide phonetic matching
    standalone = 'thuật toán quích short là thuật toán sắp xếp nhanh và dùng insertion short cho mảng bé'
    res2 = corrector.correct(standalone)
    assert 'quick sort' in res2['corrected_text']
    assert 'insertion sort' in res2['corrected_text']
    assert 'sắp xếp nhanh' in res2['corrected_text']

    # 3. Abstention on normal conversational Vietnamese without slide/phonetic match
    normal_vi = 'các bạn đọc ở đấy có bị khó hiểu chỗ nào thì phải nói vì diễn đạt chưa rõ'
    res3 = corrector.correct(normal_vi)
    assert res3['corrected_text'] == normal_vi
    assert res3['edits'] == []


def test_measure_correction_impact_tracks_beneficial_and_over_corrections():
    ref = 'dùng thuật toán insertion sort cho các mảng bé'
    raw = 'dùng thuật toán insertion short cho các mảng bé'
    good_cor = 'dùng thuật toán insertion sort cho các mảng bé'
    bad_cor = 'dùng thuật toán selection sort cho các mảng lớn'

    domain_terms = {'insertion sort': 2.0, 'selection sort': 2.0, 'mảng': 1.2}
    good_impact = measure_correction_impact(ref, raw, good_cor, domain_terms)
    assert good_impact['delta_wer'] < 0
    assert good_impact['delta_ter'] < 0
    assert good_impact['over_corrected_spans'] == 0
    assert good_impact['proposal_precision'] == 1.0

    bad_impact = measure_correction_impact(ref, raw, bad_cor, domain_terms)
    assert bad_impact['over_corrected_spans'] >= 1
    assert bad_impact['over_correction_rate'] > 0


def test_extract_slide_bilingual_pairs_finds_parenthetical_definitions():
    units = [{
        'request_key': 'r1',
        'source': {'file': 'Lec06_Sorting_VN.pdf', 'kind': 'pdf'},
        'unit': {
            'page': 2,
            'raw_text': 'Sắp xếp xen vào (Insertion Sort)\r\nSắp xếp nhanh (Quick Sort)',
            'text': 'Sắp xếp xen vào (Insertion Sort) Sắp xếp nhanh (Quick Sort)',
        },
    }]
    pairs = extract_slide_bilingual_pairs(units)
    extracted = {(p['left'], p['right']) for p in pairs}
    assert ('sắp xếp xen vào', 'insertion sort') in extracted
    assert ('sắp xếp nhanh', 'quick sort') in extracted


class _StubMlmScorer:
    identity = {'method': 'stub_mlm'}

    def __init__(self, scores: dict[str, float]):
        self.scores = scores

    def score_spans(self, left_context: str, candidates: list[str], right_context: str) -> dict[str, float]:
        return {c: self.scores.get(c.lower(), -5.0) for c in candidates}


def test_mlm_slide_contextual_corrector_reranks_compounds_and_protects_math_variables():
    slide_terms = {
        'ma trận chuyển vị': 1.6,
        'ma trận nghịch đảo': 1.7,
        'đạo hàm': 1.7,
        'hàm mũ': 1.7,
        'insertion sort': 2.1,
        'symmetric order': 0.85,
    }
    scorer = _StubMlmScorer({
        'ma trận chủ địa': -4.8,
        'ma trận chuyển vị': -1.4,
        'ma trận nghịch đảo': -2.0,
        'đàn hàm': -6.2,
        'đạo hàm': -1.1,
        'hàm u': -3.5,
        'hàm mũ': -1.2,
        'israel dùng sót': -5.1,
        'insertion sort': -2.2,
        'sy mát trích o đờ': -5.4,
        'symmetric order': -1.8,
        'cây tìm kiếm nhiệt phân': -4.2,
        'cây tìm kiếm nhị phân': -1.3,
    })
    corrector = MlmSlideContextualCorrector(slide_terms, scorer)

    # 1. Fixes 'ma trận chủ địa' -> 'ma trận chuyển vị' (onset match blocks 'nghịch đảo')
    la_res = corrector.correct('chúng ta hiểu là ma trận chủ địa sẽ chuyển hàng thành cột')
    assert 'ma trận chuyển vị' in la_res['corrected_text']
    assert 'ma trận nghịch đảo' not in la_res['corrected_text']

    # 2. Fixes 'đàn hàm' -> 'đạo hàm' while protecting 1-letter math variable 'hàm u'
    calc_res = corrector.correct('chỉ đạo hàm u thôi vì đàn hàm mũ vẫn ra mũ')
    assert 'hàm u thôi' in calc_res['corrected_text']
    assert 'vì đạo hàm mũ' in calc_res['corrected_text']

    # 3. Recovers wedged English compound & self-consistent Vietnamese 5-word compound
    dsa_res = corrector.correct(
        'cài trên cây tìm kiếm nhiệt phân với tính chất sy mát trích o đờ của cây tìm kiếm nhị phân và dùng israel dùng sót'
    )
    assert 'cây tìm kiếm nhị phân với tính chất symmetric order' in dsa_res['corrected_text']
    assert 'insertion sort' in dsa_res['corrected_text']


def test_xlm_roberta_masked_lm_scorer_runs_offline_when_checkpoint_present():
    ckpt = Path(__file__).resolve().parents[2] / 'artifacts' / 'models' / 'xlm-roberta-base'
    if not (ckpt / 'checkpoint-manifest.json').is_file():
        return
    scorer = XlmRobertaMaskedLmScorer(ckpt, device='cpu')
    scores = scorer.score_spans(
        'như vậy chúng ta hiểu là',
        ['ma trận chủ địa', 'ma trận chuyển vị'],
        'sẽ là ma trận chuyển hàng thành cột',
    )
    assert scores['ma trận chuyển vị'] > scores['ma trận chủ địa']


def test_symmetric_spoken_math_normalization_aligns_written_symbols_and_speech():
    ref = 'ta có fx0 cộng 2y trừ 3z bằng 0 và λ 2 nhân mười tám tại nút x sì với in sớt'
    hyp = 'ta có f x không cộng hai y trừ ba z bằng không và lambda hai nhân 18 tại nút x với insert'
    lit = measure_asr_with_terms(ref, hyp, {'insert': 1.5}, academic_normalize=False)
    can = measure_asr_with_terms(ref, hyp, {'insert': 1.5}, academic_normalize=True)
    assert lit['wer'] > 0.40
    assert can['wer'] == 0.0
    assert can['ter'] == 0.0
    assert 'lambda hai' in canonicalize_spoken_math('λ 2')


