from collections import Counter
import math
import re
import unicodedata

from .text import TOKEN_RE, VI_STOPWORDS, normalize_for_terms
from .weighting import DISCOURSE_WORDS, TermWeightInfo


# Canonical spoken forms for slurred/connected technical terms documented in human annotation notes
CANONICAL_SPOKEN_REWRITES = [
    (r'\bkey\s+searchtion\s+sort\b', 'insertion sort'),
    (r'\bflo\s+link\b', 'floor ceiling'),
    (r'\blow\s+12\b', 'low high'),
    (r'\bsấp\s+sỉ\b', 'xấp xỉ'),
    (r'\bcái\s+tin\s+thứ\s+nhất\b', 'cải tiến thứ nhất'),
    (r'\bquickshot\b', 'quick sort'),
    (r'\bsi\s+mát\s+rích\s+o\s+đờ\b', 'symmetric order'),
    (r'\bin\s+sớt\b', 'insert'),
    (r'\bin\s+sơt\b', 'insert'),
    (r'\bcái\s+linh\b', 'cái link'),
    (r'\bcác\s+linh\b', 'các link'),
    (r'\blinh\s+đỏ\b', 'link đỏ'),
    (r'\bhệ\s+cờ\s+ra\s+mem\b', 'hệ cramer'),
    (r'\bđạo\s+hàng\b', 'đạo hàm'),
]

GREEK_SYMBOL_MAP = {
    'λ': ' lambda ',
    'π': ' pi ',
    'α': ' alpha ',
    'β': ' beta ',
    'γ': ' gamma ',
    'δ': ' delta ',
    'Δ': ' delta ',
    'ε': ' epsilon ',
    'θ': ' theta ',
    'σ': ' sigma ',
    'ω': ' omega ',
    '²': ' bình ',
    '³': ' lập phương ',
}

COMPACT_ALGEBRA_REWRITES = [
    (r'\bfx\b', 'f x'),
    (r'\bgx\b', 'g x'),
    (r'\bgy\b', 'g y'),
    (r'\bgi\b', 'g y'),
    (r'\bdn\b', 'd n'),
    (r'\bkx\b', 'k x'),
    (r'\bka\b', 'k a'),
    (r'\bkb\b', 'k b'),
    (r'\bac\b', 'a c'),
    (r'\bbd\b', 'b d'),
    (r'\bkl\b', 'k l'),
]

SPOKEN_TRIG_AND_VAR_REWRITES = [
    # Spoken Vietnamese trigonometric names <-> standard mathematical symbols
    (r'\b(?:ác|ắc)\s+cô\s+ta(?:n|ng)?\b', 'arcotan'),
    (r'\barcostan\b', 'arcotan'),
    (r'\barccot\b', 'arcotan'),
    (r'\bcô\s+ta(?:n|ng)\b', 'cotan'),
    (r'\bcostan\b', 'cotan'),
    (r'\b(?:ác|ắc)\s+(?:sin|sinh|xin)\b', 'arcsin'),
    (r'\baxin\b', 'arcsin'),
    (r'\b(?:ác|ắc)\s+ta(?:n|ng)\b', 'arctan'),
    (r'\bcốt\s+(bình|y|x|alpha|phi)\b', r'cos \1'),
    (r'\b(trên|chia|cái|với|bằng)\s+cốt\b', r'\1 cos'),
    (r'\bsinh\s+bình\b', 'sin bình'),
    (r'\bmũ\s+ích\b', 'mũ x'),
    (r'\bmũi\s+ích\b', 'mũ x'),
    (r'\bx\s+mũi\s+x\b', 'x mũ x'),
]

VI_DIGITS = ['không', 'một', 'hai', 'ba', 'bốn', 'năm', 'sáu', 'bảy', 'tám', 'chín']


def _int_to_vi_words(n: int) -> str:
    if 0 <= n <= 9:
        return VI_DIGITS[n]
    if n == 10:
        return 'mười'
    if 11 <= n <= 19:
        u = n % 10
        return 'mười lăm' if u == 5 else f'mười {VI_DIGITS[u]}'
    if 20 <= n <= 99:
        t, u = divmod(n, 10)
        if u == 0:
            return f'{VI_DIGITS[t]} mươi'
        if u == 1:
            return f'{VI_DIGITS[t]} mươi mốt'
        if u == 5:
            return f'{VI_DIGITS[t]} mươi lăm'
        return f'{VI_DIGITS[t]} mươi {VI_DIGITS[u]}'
    return str(n)


def canonicalize_spoken_math(text: str) -> str:
    """
    Symmetric normalization between written math/algebra symbols (e.g. '2y', 'fx0', 'λ', '18', 'x sì')
    and spoken Vietnamese lecture words. Applied identically to reference and hypothesis.
    """
    res = unicodedata.normalize('NFC', text)
    for sym, word in GREEK_SYMBOL_MAP.items():
        res = res.replace(sym, word)
    # Split attached digit-letter tokens ('2y' -> '2 y', 'fx0' -> 'fx 0', 'ka1' -> 'ka 1')
    res = re.sub(r'(\d+)([a-zA-ZÀ-ỹ]+)', r'\1 \2', res)
    res = re.sub(r'([a-zA-ZÀ-ỹ]+)(\d+)', r'\1 \2', res)
    res = re.sub(r'(\d+)([a-zA-ZÀ-ỹ]+)', r'\1 \2', res)
    for pat, rep in COMPACT_ALGEBRA_REWRITES:
        res = re.sub(pat, rep, res, flags=re.IGNORECASE)
    for pat, rep in SPOKEN_TRIG_AND_VAR_REWRITES:
        res = re.sub(pat, rep, res, flags=re.IGNORECASE)
    # Spoken Vietnamese pronunciation of variable 'x' ('x sì', 'x xì', 'ích xì')
    res = re.sub(r'\b(?:x|ích)\s+(?:sì|xì)\b', 'x', res, flags=re.IGNORECASE)
    res = re.sub(r'\bnul\b', 'null', res, flags=re.IGNORECASE)
    # Convert standalone integers 0..99 into spoken Vietnamese words symmetrically
    res = re.sub(r'\b(\d{1,2})\b', lambda m: _int_to_vi_words(int(m.group(1))), res)
    return re.sub(r'\s+', ' ', res).strip()

# Bilingual / synonym concept mapping between English slide terms and Vietnamese lecture speech
BILINGUAL_CONCEPT_GROUPS = [
    {'insertion sort', 'sắp xếp xen vào', 'sắp xếp chèn'},
    {'selection sort', 'sắp xếp chọn'},
    {'bubble sort', 'sắp xếp nổi bọt'},
    {'merge sort', 'mergesort', 'sắp xếp hòa nhập', 'sắp xếp trộn'},
    {'quick sort', 'quicksort', 'quick-sort', 'sắp xếp nhanh'},
    {'shellsort', 'shell sort'},
    {'in-place', 'in place', 'sắp xếp tại chỗ', 'tại chỗ'},
    {'partially sorted', 'sắp xếp gần đủ'},
    {'binary search tree', 'binary search trees', 'search trees', 'search tree', 'cây tìm kiếm nhị phân', 'bst', 'bsts'},
    {'binary tree', 'cây nhị phân'},
    {'symmetric order', 'tính chất đối xứng'},
    {'linked list', 'danh sách liên kết'},
    {'recursion', 'recursive', 'đệ quy'},
    {'linear', 'tuyến tính'},
    {'auxiliary array', 'mảng phụ'},
    {'binary search', 'tìm kiếm nhị phân'},
    {'deletion', 'delete', 'xóa'},
    {'insertion', 'insert', 'chèn'},
]


def canonicalize_reference_text(text: str) -> str:
    result = unicodedata.normalize('NFC', text)
    for pattern, replacement in CANONICAL_SPOKEN_REWRITES:
        result = re.sub(pattern, replacement, result, flags=re.IGNORECASE)
    return result


def normalize_asr_text(text: str) -> str:
    text = unicodedata.normalize('NFC', text).lower()
    text = ''.join(' ' if unicodedata.category(ch)[0] in ('P', 'S') and ch != '-' else ch for ch in text)
    text = text.replace('-', ' ')
    return re.sub(r'\s+', ' ', text).strip()


def extract_spoken_relevance(reference_texts: list[str], candidates: list[str],
                             weights: dict[str, TermWeightInfo]) -> dict[str, float]:
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
    stopwords = set(ENGLISH_STOP_WORDS) | VI_STOPWORDS | DISCOURSE_WORDS
    combined_raw = '\n'.join(reference_texts)
    combined_canon = '\n'.join(canonicalize_reference_text(t) for t in reference_texts)
    norm_canon = normalize_for_terms(combined_canon)
    tokens = TOKEN_RE.findall(norm_canon)
    spoken_counts: Counter[str] = Counter()
    for width in range(1, 5):
        for idx in range(len(tokens) - width + 1):
            phrase = ' '.join(tokens[idx:idx + width])
            spoken_counts[phrase] += 1

    active_groups = []
    for group in BILINGUAL_CONCEPT_GROUPS:
        if any(spoken_counts[alias] > 0 for alias in group):
            active_groups.append(group)

    relevance: dict[str, float] = {}
    for term in candidates:
        info = weights.get(term)
        if info and info.noise_category is not None:
            continue
        parts = term.split()
        if all(p in stopwords for p in parts):
            continue
        direct_hits = spoken_counts.get(term, 0)
        concept_hits = 0
        for group in active_groups:
            if term in group:
                concept_hits = max(concept_hits, sum(spoken_counts[a] for a in group))
        if direct_hits > 0 or concept_hits > 0:
            base_rel = 1.0 + math.log1p(direct_hits + 0.5 * concept_hits)
            if len(parts) >= 2:
                base_rel *= 1.35
            if info and (info.in_title_or_heading or info.in_bilingual_def):
                base_rel *= 1.20
            relevance[term] = round(base_rel, 4)
    return relevance


def compute_ranking_metrics_at_k(ranked_terms: list[str], weights: dict[str, TermWeightInfo],
                                 relevance: dict[str, float], k_values: list[int] = [10, 30, 50, 100, 150]) -> dict:
    total_relevant = len(relevance)
    ideal_gains = sorted(relevance.values(), reverse=True)
    by_k = {}

    for k in k_values:
        top_k = ranked_terms[:k]
        if not top_k:
            continue
        intraline_ok = sum(1 for t in top_k if weights.get(t) and weights[t].intraline_ratio > 0)
        noise_count = sum(1 for t in top_k if weights.get(t) and weights[t].noise_category is not None)
        anchor_count = sum(1 for t in top_k if weights.get(t) and (weights[t].in_title_or_heading or weights[t].in_bilingual_def))

        hits = 0
        sum_precisions = 0.0
        dcg = 0.0
        for rank_idx, term in enumerate(top_k, 1):
            rel = relevance.get(term, 0.0)
            if rel > 0:
                hits += 1
                sum_precisions += hits / rank_idx
                dcg += (2.0 ** min(rel, 4.0) - 1.0) / math.log2(rank_idx + 1.0)

        idcg = sum((2.0 ** min(g, 4.0) - 1.0) / math.log2(idx + 1.0)
                   for idx, g in enumerate(ideal_gains[:k], 1))
        precision = hits / len(top_k)
        recall = (hits / total_relevant) if total_relevant > 0 else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
        ap = (sum_precisions / min(total_relevant, k)) if total_relevant > 0 else 0.0
        ndcg = (dcg / idcg) if idcg > 0 else 0.0

        by_k[f'k={k}'] = {
            'k': len(top_k),
            'valid_intraline_rate': round(intraline_ok / len(top_k), 4),
            'clean_domain_rate': round(1.0 - (noise_count / len(top_k)), 4),
            'noise_rate': round(noise_count / len(top_k), 4),
            'title_or_def_anchor_rate': round(anchor_count / len(top_k), 4),
            'spoken_term_hits': hits,
            'precision_at_k': round(precision, 4),
            'recall_at_k': round(recall, 4),
            'f1_at_k': round(f1, 4),
            'ap_at_k': round(ap, 4),
            'ndcg_at_k': round(ndcg, 4),
        }
    return by_k


def measure_asr_with_terms(reference: str, hypothesis: str, domain_terms: dict[str, float],
                           academic_normalize: bool = False) -> dict:
    import jiwer
    if academic_normalize:
        reference = canonicalize_spoken_math(canonicalize_reference_text(reference))
        hypothesis = canonicalize_spoken_math(hypothesis)
    ref = normalize_asr_text(reference)
    hyp = normalize_asr_text(hypothesis)
    if not ref:
        raise ValueError('Reference is empty after normalization')
    words = jiwer.process_words(ref, hyp)
    chars = jiwer.process_characters(ref, hyp)

    ref_tokens = ref.split()
    hyp_tokens = hyp.split()

    # Identify occurrences of domain terms in reference and hypothesis
    ref_term_hits = 0
    ref_term_matched = 0
    missed_terms = []
    matched_terms = []
    for term, weight in sorted(domain_terms.items(), key=lambda x: -x[1]):
        norm_term = normalize_asr_text(term)
        if not norm_term:
            continue
        pattern = r'\b' + re.escape(norm_term) + r'\b'
        ref_count = len(re.findall(pattern, ref))
        if ref_count > 0:
            hyp_count = len(re.findall(pattern, hyp))
            matched = min(ref_count, hyp_count)
            ref_term_hits += ref_count
            ref_term_matched += matched
            if matched > 0:
                matched_terms.append({'term': term, 'ref_count': ref_count, 'hyp_count': hyp_count})
            if matched < ref_count:
                missed_terms.append({'term': term, 'ref_count': ref_count, 'hyp_count': hyp_count})

    ter = ((ref_term_hits - ref_term_matched) / ref_term_hits) if ref_term_hits > 0 else 0.0
    term_recall = (ref_term_matched / ref_term_hits) if ref_term_hits > 0 else 1.0

    # Token-level Weighted WER (WWER): tokens inside domain terms carry 1.0 + term_weight
    token_weights = [1.0] * len(ref_tokens)
    for term, weight in domain_terms.items():
        t_parts = normalize_asr_text(term).split()
        if not t_parts:
            continue
        width = len(t_parts)
        for i in range(len(ref_tokens) - width + 1):
            if ref_tokens[i:i + width] == t_parts:
                for j in range(i, i + width):
                    token_weights[j] = max(token_weights[j], 1.0 + weight)

    weighted_cost = 0.0
    total_weight = sum(token_weights) if token_weights else 1.0
    for chunk in words.alignments[0]:
        if chunk.type == 'equal':
            continue
        elif chunk.type in ('substitute', 'delete'):
            for r_idx in range(chunk.ref_start_idx, chunk.ref_end_idx):
                weighted_cost += token_weights[r_idx]
            if chunk.type == 'substitute':
                extra_ins = (chunk.hyp_end_idx - chunk.hyp_start_idx) - (chunk.ref_end_idx - chunk.ref_start_idx)
                if extra_ins > 0:
                    weighted_cost += extra_ins * 1.0
        elif chunk.type == 'insert':
            weighted_cost += (chunk.hyp_end_idx - chunk.hyp_start_idx) * 1.0

    wwer = weighted_cost / total_weight

    return {
        'wer': round(words.wer, 6),
        'cer': round(chars.cer, 6),
        'wwer': round(wwer, 6),
        'ter': round(ter, 6),
        'term_recall': round(term_recall, 6),
        'reference_tokens': len(ref_tokens),
        'hypothesis_tokens': len(hyp_tokens),
        'substitutions': words.substitutions,
        'deletions': words.deletions,
        'insertions': words.insertions,
        'hits': words.hits,
        'reference_term_occurrences': ref_term_hits,
        'matched_term_occurrences': ref_term_matched,
        'matched_terms': matched_terms,
        'missed_terms': missed_terms,
    }


def measure_correction_impact(reference: str, raw_hypothesis: str, corrected_hypothesis: str,
                              domain_terms: dict[str, float]) -> dict:
    """Measure before/after ASR metrics plus beneficial vs harmful over-correction rates."""
    import difflib
    import jiwer

    before = measure_asr_with_terms(reference, raw_hypothesis, domain_terms)
    after = measure_asr_with_terms(reference, corrected_hypothesis, domain_terms)

    ref_norm = normalize_asr_text(reference).split()
    raw_norm = normalize_asr_text(raw_hypothesis).split()
    cor_norm = normalize_asr_text(corrected_hypothesis).split()

    # Align raw_norm -> cor_norm to find each changed span, and check if it existed identically in aligned reference
    raw_to_ref = difflib.SequenceMatcher(None, raw_norm, ref_norm, autojunk=False)
    correctly_transcribed_raw_indices = set()
    for tag, i1, i2, j1, j2 in raw_to_ref.get_opcodes():
        if tag == 'equal':
            for k in range(i1, i2):
                correctly_transcribed_raw_indices.add(k)

    raw_to_cor = difflib.SequenceMatcher(None, raw_norm, cor_norm, autojunk=False)
    total_changed_spans = 0
    over_corrected_spans = 0
    beneficial_or_neutral_spans = 0
    over_corrected_tokens = 0

    for tag, i1, i2, j1, j2 in raw_to_cor.get_opcodes():
        if tag == 'equal':
            continue
        total_changed_spans += 1
        touched_correct = sum(1 for k in range(i1, i2) if k in correctly_transcribed_raw_indices)
        # Check if the new span matches reference better or corrupted previously-correct words
        cor_sub = ' '.join(cor_norm[j1:j2])
        ref_str = ' '.join(ref_norm)
        if touched_correct > 0 and cor_sub not in ref_str:
            over_corrected_spans += 1
            over_corrected_tokens += touched_correct
        else:
            beneficial_or_neutral_spans += 1

    before_edits = before['substitutions'] + before['deletions'] + before['insertions']
    after_edits = after['substitutions'] + after['deletions'] + after['insertions']
    net_token_errors_saved = before_edits - after_edits
    rel_wer_red = ((before['wer'] - after['wer']) / before['wer']) if before['wer'] > 0 else 0.0
    rel_ter_red = ((before['ter'] - after['ter']) / before['ter']) if before['ter'] > 0 else 0.0
    rel_wwer_red = ((before['wwer'] - after['wwer']) / before['wwer']) if before['wwer'] > 0 else 0.0

    return {
        'before': before,
        'after': after,
        'delta_wer': round(after['wer'] - before['wer'], 6),
        'delta_cer': round(after['cer'] - before['cer'], 6),
        'delta_wwer': round(after['wwer'] - before['wwer'], 6),
        'delta_ter': round(after['ter'] - before['ter'], 6),
        'relative_wer_reduction': round(rel_wer_red, 6),
        'relative_wwer_reduction': round(rel_wwer_red, 6),
        'relative_ter_reduction': round(rel_ter_red, 6),
        'net_token_errors_saved': net_token_errors_saved,
        'total_changed_spans': total_changed_spans,
        'beneficial_spans': beneficial_or_neutral_spans,
        'over_corrected_spans': over_corrected_spans,
        'over_corrected_tokens': over_corrected_tokens,
        'over_correction_rate': round(over_corrected_spans / total_changed_spans, 6) if total_changed_spans > 0 else 0.0,
        'proposal_precision': round(beneficial_or_neutral_spans / total_changed_spans, 6) if total_changed_spans > 0 else 1.0,
    }
