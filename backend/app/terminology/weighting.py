from collections import Counter, defaultdict
from dataclasses import dataclass
import math
import re

from .domain import CandidateScores
from .text import TOKEN_RE, normalize_for_terms


DISCOURSE_WORDS = {
    'ví', 'dụ', 'tiếp', 'bài', 'giảng', 'tập', 'chương', 'phần', 'mục', 'trang', 'hình', 'bảng',
    'nhận', 'xét', 'chú', 'ý', 'ghi', 'nhớ', 'tóm', 'tắt', 'giới', 'thiệu', 'kết', 'luận',
    'tác', 'giả', 'người', 'dịch', 'tài', 'liệu', 'tham', 'khảo', 'giả', 'mã', 'câu', 'hỏi',
    'exercise', 'exercises', 'example', 'examples', 'sample', 'proposition', 'propositions',
    'property', 'properties', 'experiment', 'experiments', 'goal', 'goals', 'proof', 'proofs',
    'lecture', 'lectures', 'slide', 'slides', 'chapter', 'section', 'page', 'figure', 'table',
    'acknowledgement', 'acknowledgements', 'reference', 'references', 'edition', 'fourth',
    'overview', 'summary', 'introduction', 'conclusion', 'remark', 'note', 'notes', 'problem',
    'problems', 'creative', 'rules', 'game', 'client', 'clients',
    'basic', 'final', 'using', 'method', 'program', 'animation', 'animations', 'implementation',
}

DISCOURSE_PHRASES = {
    'ví dụ', 'ví dụ tiếp', 'dụ tiếp', 'bài tập', 'nhận xét', 'chú ý', 'giả mã',
    'tác giả', 'người dịch', 'tài liệu tham khảo', 'một số', 'cơ bản', 'tiếp theo',
    'fourth edition', 'basic implementation', 'sample sort', 'final order',
    'rules of the game', 'creative problems', 'sort the array',
}

CODE_SYNTAX_WORDS = {
    'public', 'private', 'protected', 'static', 'void', 'int', 'float', 'double',
    'boolean', 'char', 'byte', 'short', 'long', 'class', 'interface', 'extends',
    'implements', 'return', 'new', 'null', 'true', 'false', 'system', 'out', 'println',
    'printf', 'main', 'args', 'import', 'package', 'include', 'stdlib', 'stdio',
    'comparable', 'compareto', 'exch', 'less', 'isless', 'swap', 'readstrings',
    'filesorter', 'stringsorter', 'java', 'cpp',
}

ATTRIBUTION_WORDS = {
    'sedgewick', 'wayne', 'kevin', 'robert', 'goodrich', 'tamassia', 'mount',
    'princeton', 'algs', 'chau', 'dung',
}

ALLOWED_SINGLE_LETTER_MATH = {'log n', 'n log', 'n log n', 'o n', 'c n'}

PAREN_DEF_RE = re.compile(r'([^\(\)\r\n:;]{2,60})\(\s*([A-Za-zÀ-ỹ][A-Za-zÀ-ỹ0-9\s\-]{1,50})\s*\)')
CODE_LINE_RE = re.compile(r'(\b(?:public|private|static|void|class|return|for|while|if)\b|[{};]|<-|←)')
PHRASE_BOUNDARY_RE = re.compile(r'\d+|[\r\n\(\)\[\]\{\}:;|•‣/\\<>=+]+')


@dataclass
class TermWeightInfo:
    term: str
    total_weight: float
    zone_weight: float
    boundary_weight: float
    lexical_weight: float
    specificity_weight: float
    intraline_ratio: float
    in_title_or_heading: bool
    in_bilingual_def: bool
    noise_category: str | None
    cvalue_factor: float = 1.0


def _line_signature(line: str) -> str:
    without_digits = re.sub(r'\d+', ' ', line)
    return normalize_for_terms(without_digits)


def _intraline_ngrams(raw_text: str) -> set[str]:
    valid = set()
    for segment in PHRASE_BOUNDARY_RE.split(raw_text):
        norm = normalize_for_terms(segment)
        if not norm:
            continue
        tokens = TOKEN_RE.findall(norm)
        for width in range(1, 5):
            for idx in range(len(tokens) - width + 1):
                valid.add(' '.join(tokens[idx:idx + width]))
    return valid


def extract_slide_bilingual_pairs(units: list[dict]) -> list[dict]:
    """Automatically extract parenthetical term pairs (e.g. 'Sắp xếp trộn (Merge Sort)') with provenance."""
    pairs = []
    seen = set()
    for record in units:
        unit = record['unit']
        raw_text = unit.get('raw_text') or unit['text']
        for line in raw_text.splitlines():
            line = line.strip()
            if not line or CODE_LINE_RE.search(line):
                continue
            for match in PAREN_DEF_RE.finditer(line):
                left_raw = match.group(1).strip(' -–—•‣\t')
                right_raw = match.group(2).strip()
                left_norm = normalize_for_terms(left_raw)
                right_norm = normalize_for_terms(right_raw)
                left_tokens = TOKEN_RE.findall(left_norm)
                right_tokens = TOKEN_RE.findall(right_norm)
                if 1 <= len(left_tokens) <= 5 and 1 <= len(right_tokens) <= 4:
                    left_term = ' '.join(left_tokens[-4:])
                    right_term = ' '.join(right_tokens)
                    if left_term != right_term and (left_term, right_term) not in seen:
                        seen.add((left_term, right_term))
                        pairs.append({
                            'left': left_term,
                            'right': right_term,
                            'surface': match.group(0).strip(),
                            'file': record['source'].get('file'),
                            'page': unit.get('page'),
                        })
    return pairs


def detect_repeated_boilerplate_lines(units: list[dict]) -> dict[str, set[str]]:
    by_request: dict[str, list[dict]] = defaultdict(list)
    for record in units:
        by_request[record['request_key']].append(record['unit'])

    # Track lines repeated across multiple documents or many pages (watermarks/slogans/headers)
    global_page_counts: Counter[str] = Counter()
    global_doc_sets: dict[str, set[str]] = defaultdict(set)
    total_pages = sum(len(v) for v in by_request.values())

    for request_key, doc_units in by_request.items():
        for unit in doc_units:
            lines = [line.strip() for line in (unit.get('raw_text') or unit['text']).splitlines() if line.strip()]
            border_lines = lines[:3] + (lines[-3:] if len(lines) > 3 else [])
            seen_page = set()
            for line in border_lines:
                if PAREN_DEF_RE.search(line):
                    continue
                sig = _line_signature(line)
                if sig and 2 <= len(sig.split()) <= 14:
                    seen_page.add(sig)
            for sig in seen_page:
                global_page_counts[sig] += 1
                global_doc_sets[sig].add(request_key)

    global_boiler = {
        sig for sig, count in global_page_counts.items()
        if len(global_doc_sets[sig]) >= 3 or (len(global_doc_sets[sig]) >= 2 and count >= max(6, math.ceil(total_pages * 0.10)))
    }

    repeated: dict[str, set[str]] = {}
    for request_key, doc_units in by_request.items():
        if len(doc_units) < 4:
            repeated[request_key] = set(global_boiler)
            continue
        numbered_counts: Counter[str] = Counter()
        unnumbered_counts: Counter[str] = Counter()
        for unit in doc_units:
            lines = [line.strip() for line in (unit.get('raw_text') or unit['text']).splitlines() if line.strip()]
            border_lines = lines[:3] + (lines[-2:] if len(lines) > 3 else [])
            seen_num, seen_unnum = set(), set()
            for line in border_lines:
                if PAREN_DEF_RE.search(line):
                    continue
                sig = _line_signature(line)
                if not sig or len(sig.split()) > 12:
                    continue
                if re.search(r'\b\d+\b', line):
                    seen_num.add(sig)
                else:
                    seen_unnum.add(sig)
            for sig in seen_num:
                numbered_counts[sig] += 1
            for sig in seen_unnum:
                unnumbered_counts[sig] += 1
        num_threshold = max(3, math.ceil(len(doc_units) * 0.25))
        unnum_threshold = max(5, math.ceil(len(doc_units) * 0.40)) if len(doc_units) >= 15 else max(5, math.ceil(len(doc_units) * 0.50))
        boiler = set(global_boiler)
        boiler |= {sig for sig, c in numbered_counts.items() if c >= num_threshold}
        boiler |= {sig for sig, c in unnumbered_counts.items() if c >= unnum_threshold}
        repeated[request_key] = boiler
    return repeated


def analyze_unit_zones(units: list[dict]) -> list[dict]:
    boilerplate_map = detect_repeated_boilerplate_lines(units)
    unit_profiles = []
    for record in units:
        req = record['request_key']
        unit = record['unit']
        source_kind = record['source'].get('kind', 'pdf')
        raw_text = unit.get('raw_text') or unit['text']
        intraline = _intraline_ngrams(raw_text)
        title_ngrams: set[str] = set()
        def_ngrams: set[str] = set()
        explicit_paren_terms: set[str] = set()
        body_ngrams: set[str] = set()
        code_ngrams: set[str] = set()
        boiler_ngrams: set[str] = set()

        for sec in unit.get('section_path') or []:
            title_ngrams.update(_intraline_ngrams(sec))

        def _collect_paren_defs(text_segment: str):
            for match in PAREN_DEF_RE.finditer(text_segment):
                left_grams = _intraline_ngrams(match.group(1))
                right_norm = ' '.join(TOKEN_RE.findall(normalize_for_terms(match.group(2))))
                def_ngrams.update(left_grams)
                if right_norm and 1 <= len(right_norm.split()) <= 4:
                    def_ngrams.add(right_norm)
                    explicit_paren_terms.add(right_norm)
                left_tokens = TOKEN_RE.findall(normalize_for_terms(match.group(1)))
                if 2 <= len(left_tokens) <= 4:
                    explicit_paren_terms.add(' '.join(left_tokens))

        if source_kind == 'html':
            kind = unit.get('kind', 'text')
            if kind == 'head':
                title_ngrams.update(intraline)
            elif kind == 'code':
                code_ngrams.update(intraline)
            else:
                body_ngrams.update(intraline)
                _collect_paren_defs(raw_text)
        else:
            lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
            boiler_sigs = boilerplate_map.get(req, set())
            found_title = False
            for line in lines:
                sig = _line_signature(line)
                line_grams = _intraline_ngrams(line)
                if not line_grams:
                    continue
                if sig in boiler_sigs:
                    boiler_ngrams.update(line_grams)
                    continue
                if CODE_LINE_RE.search(line):
                    code_ngrams.update(line_grams)
                    continue
                if not found_title and len(sig.split()) <= 10:
                    title_ngrams.update(line_grams)
                    found_title = True
                else:
                    body_ngrams.update(line_grams)
                _collect_paren_defs(line)

        unit_profiles.append({
            'score_index': record['score_index'],
            'intraline': intraline,
            'title': title_ngrams,
            'definition': def_ngrams,
            'explicit_paren': explicit_paren_terms,
            'body': body_ngrams,
            'code': code_ngrams,
            'boilerplate': boiler_ngrams,
        })
    return unit_profiles


def classify_term_noise(term: str, intraline_ratio: float, only_boilerplate: bool) -> str | None:
    parts = term.split()
    if len(parts) >= 2 and sum(len(p) == 1 for p in parts) >= max(2, math.ceil(len(parts) / 2)):
        return 'single_char_trace'
    if len(parts) >= 2 and (len(parts[0]) == 1 or len(parts[-1]) == 1) and term not in ALLOWED_SINGLE_LETTER_MATH:
        return 'single_char_trace'
    if any(p in ATTRIBUTION_WORDS for p in parts):
        return 'attribution_boilerplate'
    if any(p in CODE_SYNTAX_WORDS for p in parts):
        return 'code_syntax'
    if term in DISCOURSE_PHRASES or all(p in DISCOURSE_WORDS for p in parts):
        return 'slide_discourse'
    if (parts[0] in {'ví', 'dụ', 'tiếp', 'ex', 'exercise', 'exercises', 'example', 'examples', 'goal', 'sample', 'animation'}
            or parts[-1] in {'ví', 'dụ', 'tiếp', 'example', 'examples', 'animation', 'animations', 'game', 'problems'}):
        return 'slide_discourse'
    if intraline_ratio == 0.0:
        return 'cross_line_artifact'
    if only_boilerplate:
        return 'repeated_header_footer'
    return None


def compute_term_weights(units: list[dict], candidates: list[str], acronyms: set[str] | None = None) -> dict[str, TermWeightInfo]:
    acronyms = acronyms or set()
    profiles = analyze_unit_zones(units)

    raw_stats: dict[str, dict] = {}
    unit_sets: dict[str, set[int]] = {}

    for term in candidates:
        total_hits = 0
        intraline_hits = 0
        title_hits = 0
        def_hits = 0
        paren_hits = 0
        body_hits = 0
        code_hits = 0
        boiler_hits = 0
        doc_indices: set[int] = set()

        for prof_idx, prof in enumerate(profiles):
            in_intra = term in prof['intraline']
            in_title = term in prof['title']
            in_def = term in prof['definition']
            in_paren = term in prof['explicit_paren']
            in_body = term in prof['body']
            in_code = term in prof['code']
            in_boiler = term in prof['boilerplate']
            if in_intra or in_title or in_def or in_body or in_code or in_boiler:
                total_hits += 1
                doc_indices.add(prof_idx)
                if in_intra:
                    intraline_hits += 1
                if in_title:
                    title_hits += 1
                if in_def:
                    def_hits += 1
                if in_paren:
                    paren_hits += 1
                if in_body:
                    body_hits += 1
                if in_code:
                    code_hits += 1
                if in_boiler and not (in_title or in_def or in_body):
                    boiler_hits += 1

        intraline_ratio = (intraline_hits / total_hits) if total_hits > 0 else 0.0
        only_boiler = total_hits > 0 and boiler_hits == total_hits
        noise = classify_term_noise(term, intraline_ratio, only_boiler)
        raw_stats[term] = {
            'total_hits': total_hits,
            'intraline_ratio': intraline_ratio,
            'title_hits': title_hits,
            'def_hits': def_hits,
            'paren_hits': paren_hits,
            'body_hits': body_hits,
            'code_hits': code_hits,
            'only_boiler': only_boiler,
            'noise': noise,
        }
        unit_sets[term] = doc_indices

    # C-value nested fragment suppression: penalize multi-word or single-word fragments
    # that almost exclusively appear inside a longer clean candidate phrase.
    clean_multiword = [t for t in candidates if len(t.split()) >= 2 and raw_stats[t]['noise'] is None and raw_stats[t]['intraline_ratio'] >= 0.5]
    super_terms_by_sub: dict[str, list[str]] = defaultdict(list)
    for long_term in clean_multiword:
        lt_tokens = long_term.split()
        for w in range(1, len(lt_tokens)):
            for idx in range(len(lt_tokens) - w + 1):
                sub = ' '.join(lt_tokens[idx:idx + w])
                if sub in raw_stats:
                    super_terms_by_sub[sub].append(long_term)

    weights: dict[str, TermWeightInfo] = {}
    for term in candidates:
        parts = term.split()
        st = raw_stats[term]
        noise = st['noise']
        intraline_ratio = st['intraline_ratio']

        if st['paren_hits'] > 0 and st['title_hits'] > 0:
            zone_weight = 1.70
        elif st['paren_hits'] > 0:
            zone_weight = 1.60
        elif st['title_hits'] > 0 and st['def_hits'] > 0:
            zone_weight = 1.55
        elif st['title_hits'] > 0:
            zone_weight = 1.40
        elif st['def_hits'] > 0:
            zone_weight = 1.35
        elif st['body_hits'] > 0:
            zone_weight = 1.00
        elif st['code_hits'] > 0:
            zone_weight = 0.55
        elif st['only_boiler']:
            zone_weight = 0.20
        else:
            zone_weight = 0.85

        boundary_weight = 1.0 if intraline_ratio >= 0.5 else (0.55 if intraline_ratio > 0 else 0.18)

        if noise == 'single_char_trace':
            lexical_weight = 0.08
        elif noise == 'cross_line_artifact':
            lexical_weight = 0.15
        elif noise in {'attribution_boilerplate', 'repeated_header_footer'}:
            lexical_weight = 0.15
        elif noise == 'slide_discourse':
            lexical_weight = 0.18
        elif noise == 'code_syntax':
            lexical_weight = 0.22
        else:
            lexical_weight = 1.0

        cvalue_factor = 1.0
        if noise is None and st['paren_hits'] == 0 and term in super_terms_by_sub:
            my_df = len(unit_sets[term])
            if my_df > 0:
                max_super_df = max(len(unit_sets[sup]) for sup in super_terms_by_sub[term])
                dominance = max_super_df / my_df
                if dominance >= 0.85:
                    # Term almost never appears outside its longer parent phrase (e.g. 'xếp nhanh' inside 'sắp xếp nhanh')
                    cvalue_factor = 0.42 if len(parts) >= 2 else 0.65

        specificity_weight = 1.0
        if noise is None:
            if 2 <= len(parts) <= 3:
                specificity_weight *= 1.25
            elif len(parts) == 4:
                specificity_weight *= 1.12
            if term in acronyms or any(p in acronyms for p in parts):
                specificity_weight *= 1.15

        total_weight = round(zone_weight * boundary_weight * lexical_weight * specificity_weight * cvalue_factor, 6)
        weights[term] = TermWeightInfo(
            term=term,
            total_weight=total_weight,
            zone_weight=zone_weight,
            boundary_weight=boundary_weight,
            lexical_weight=lexical_weight,
            specificity_weight=specificity_weight,
            intraline_ratio=round(intraline_ratio, 4),
            in_title_or_heading=st['title_hits'] > 0,
            in_bilingual_def=(st['def_hits'] > 0 or st['paren_hits'] > 0),
            noise_category=noise,
            cvalue_factor=round(cvalue_factor, 4),
        )
    return weights


def apply_weights_to_scores(scores: list[CandidateScores], weights: dict[str, TermWeightInfo]) -> list[CandidateScores]:
    weighted = []
    for record in scores:
        info = weights.get(record.term)
        multiplier = info.total_weight if info is not None else 1.0
        weighted.append(CandidateScores(
            term=record.term,
            unit_scores={unit_idx: float(score * multiplier) for unit_idx, score in record.unit_scores.items()},
        ))
    return weighted


class Bm25Ranker:
    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.identity = {
            'method': 'bm25',
            'version': 1,
            'k1': k1,
            'b': b,
            'ngram_range': [1, 4],
            'aggregation': 'sum of five highest unit scores',
        }

    def rank(self, texts: list[str], candidates: list[str]) -> tuple[list[CandidateScores], dict]:
        from sklearn.feature_extraction.text import CountVectorizer
        from .text import TOKEN_PATTERN
        normalized = [normalize_for_terms(text) for text in texts]
        vectorizer = CountVectorizer(ngram_range=(1, 4), lowercase=False,
                                     token_pattern=TOKEN_PATTERN, vocabulary=candidates)
        tf_matrix = vectorizer.fit_transform(normalized).tocsc()
        doc_lengths = [len(TOKEN_RE.findall(doc)) for doc in normalized]
        avgdl = (sum(doc_lengths) / len(doc_lengths)) if doc_lengths else 1.0
        avgdl = max(avgdl, 1.0)
        n_docs = len(normalized)
        max_df = 0.90 if n_docs > 1 else 1.0

        scores: list[CandidateScores] = []
        for idx, term in enumerate(candidates):
            col = tf_matrix[:, idx].tocoo()
            df = col.nnz
            if df == 0 or (n_docs > 1 and df / n_docs > max_df):
                continue
            idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
            unit_scores: dict[int, float] = {}
            for doc_idx, tf in zip(col.row.tolist(), col.data.tolist()):
                dl = doc_lengths[doc_idx]
                denom = tf + self.k1 * (1.0 - self.b + self.b * (dl / avgdl))
                score = idf * ((tf * (self.k1 + 1.0)) / denom) if denom > 0 else 0.0
                if score > 0:
                    unit_scores[int(doc_idx)] = float(score)
            if unit_scores:
                scores.append(CandidateScores(term, unit_scores))
        return scores, {'units': n_docs, 'avg_doc_tokens': round(avgdl, 2)}
