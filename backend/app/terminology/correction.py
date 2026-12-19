from dataclasses import dataclass
import difflib
import re
import unicodedata


COMMON_VI_WORDS = {
    'cái', 'này', 'đấy', 'thì', 'chỉ', 'có', 'vài', 'cặp', 'sai', 'thứ', 'tự', 'như', 'thế',
    'thôi', 'và', 'sáu', 'nó', 'nhỏ', 'hơn', 'phải', 'cho', 'số', 'cụ', 'thể', 'được', 'các',
    'bạn', 'tính', 'ra', 'công', 'thức', 'là', 'không', 'hoặc', 'bậc', 'cao', 'tuyến', 'nếu',
    'chúng', 'ta', 'một', 'trở', 'xuống', 'gọi', 'với', 'những', 'sẽ', 'dùng', 'giải', 'quyết',
    'tối', 'đa', 'đổi', 'chỗ', 'tiếp', 'nên', 'trong', 'trường', 'hợp', 'chạy', 'bước', 'rất',
    'tốt', 'nhất', 'dữ', 'liệu', 'sắp', 'xếp', 'gần', 'đủ', 'sau', 'còn', 'nữa', 'mà', 'cần',
    'phụ', 'kích', 'thước', 'phần', 'hai', 'chứ', 'xấp', 'xỉ', 'thậm', 'chí', 'sửa', 'thuật',
    'toán', 'để', 'thành', 'đến', 'mảng', 'cơ', 'rắc', 'rối', 'nhiều', 'nhưng', 'chả', 'hiệu',
    'quả', 'ai', 'tóm', 'lại', 'gì', 'tại', 'câu', 'hỏi', 'nhớ', 'biến', 'trộn', 'thêm', 'cũng',
    'bây', 'giờ', 'cải', 'tiến', 'hay', 'bé', 'buổi', 'hơi', 'ngạc', 'nhiên', 'về', 'chuyện',
    'sợ', 'quá', 'mọi', 'năm', 'tốn', 'dạy', 'hết', 'vì', 'sao', 'nhồi', 'nhét', 'cứ', 'thử',
    'xem', 'nào', 'bởi', 'ít', 'bài', 'giảng', 'cộng', 'cả', 'viết', 'bằng', 'tiếng', 'việt',
    'ở', 'đọc', 'bị', 'khó', 'hiểu', 'nói', 'khi', 'tôi', 'dịch', 'chuẩn', 'lắm', 'ý', 'diễn',
    'đạt', 'rõ', 'chẳng', 'hạn', 'nối', 'vào', 'cuối', 'đệ', 'quy', 'nút', 'danh', 'sách',
    'liên', 'kết', 'đúng', 'kiểu', 'đây', 'cây', 'thực', 'giống', 'nhau', 'mặt', 'chiến', 'lược',
    'lùi', 'xét', 'ngắn', 'đoạn', 'ngược', 'kỹ', 'trước', 'đó', 'chèn', 'lần', 'hi', 'hy',
    'vọng', 'loạt', 'cài', 'phương', 'trên', 'tìm', 'kiếm', 'nhị', 'phân', 'nhắc', 'bảng',
    'lớn', 'dễ', 'thấy', 'rằng', 'chất', 'đối', 'xứng', 'nằm', 'bên', 'trái', 'rỗng', 'nghĩa',
    'tương', 'vậy', 'làm', 'cùng', 'xóa', 'đi', 'xong', 'kéo', 'lên', 'vị', 'trí',
    'đã', 'theo', 'tên', 'ngắt', 'cắm', 'việc', 'rồi', 'từ', 'mới', 'nhá', 'nhé',
    'đâu', 'kia', 'vừa', 'mỗi', 'lúc',
}

STRICT_VI_GRAMMAR_WORDS = {
    'cái', 'là', 'của', 'trong', 'cho', 'với', 'các', 'những', 'một', 'được', 'khi',
    'thì', 'đó', 'này', 'từ', 'về', 'trên', 'dưới', 'như', 'đã', 'sẽ', 'chúng', 'ta',
    'bạn', 'có', 'không', 'để', 'cũng', 'theo', 'vào', 'ra', 'vì', 'nên', 'mà', 'đâu', 'kia',
}

VI_DIACRITIC_RE = re.compile(r'[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]', re.IGNORECASE)
EN_CLUSTER_RE = re.compile(r'([fjwz]|sh|ck|st|rt|rd|rk|lt|lk|nk|mp|nt|ct|pt|ee|oo|ea|ou)', re.IGNORECASE)


@dataclass
class CorrectionEdit:
    start_token: int
    end_token: int
    original_span: str
    replacement: str
    source: str
    phonetic_similarity: float
    slide_weight: float


def strip_vietnamese_tones(text: str) -> str:
    text = text.lower().replace('đ', 'd')
    decomposed = unicodedata.normalize('NFD', text)
    stripped = ''.join(ch for ch in decomposed if unicodedata.category(ch) != 'Mn')
    return unicodedata.normalize('NFC', stripped)


def phonetic_skeleton(phrase: str) -> str:
    """
    Map English or Vietnamese-transliterated tokens into a unified coarse acoustic skeleton
    without any domain-specific dictionary.
    """
    s = strip_vietnamese_tones(phrase)
    s = re.sub(r'[^a-z0-9\s]', ' ', s)
    words = s.split()
    out_words = []
    for w in words:
        w = re.sub(r'^qu', 'k', w)
        w = re.sub(r'^kw', 'k', w)
        w = re.sub(r'^ph', 'f', w)
        w = re.sub(r'^th', 't', w)
        w = re.sub(r'^ch', 'c', w)
        w = re.sub(r'^(?:sh|x)', 's', w)
        w = re.sub(r'^(re|de)(?=[stlpkm])', lambda m: m.group(1)[0] + 'i', w)
        w = re.sub(r'^c(?=[aou])', 'k', w)
        w = re.sub(r'^c(?=[ei])', 's', w)
        w = re.sub(r'^gh', 'g', w)
        w = re.sub(r'^ng', 'n', w)
        w = re.sub(r'^nh', 'n', w)
        w = w.replace('tion', 'son').replace('sion', 'son')
        w = w.replace('tch', 'c').replace('dge', 't').replace('ge', 't')
        w = w.replace('ck', 'k').replace('ch', 'k').replace('sh', 's')
        w = re.sub(r'c$', 'k', w)
        w = re.sub(r'ee', 'i', w)
        w = re.sub(r'ea', 'i', w)
        w = re.sub(r'oo', 'u', w)
        w = re.sub(r'(?:ou|ow|aw|au)', 'o', w)
        w = re.sub(r'(?:er|ir|ur|or)', 'o', w)
        w = w.replace('ar', 'a')
        w = re.sub(r'r(?=[tdkpsbmnl])', '', w)
        w = re.sub(r'e$', '', w) if len(w) > 3 else w
        w = re.sub(r'(?:ft|st|rt|pt|ct|dt|d)$', 't', w)
        w = re.sub(r'(?:nk|nc|ng|rk)$', 'n', w)
        w = re.sub(r'y', 'i', w)
        w = re.sub(r'(.)\1+', r'\1', w)
        if w:
            out_words.append(w)
    return ''.join(out_words)


def phonetic_similarity(span_a: str, span_b: str) -> float:
    skel_a = phonetic_skeleton(span_a)
    skel_b = phonetic_skeleton(span_b)
    if not skel_a or not skel_b:
        return 0.0
    if skel_a == skel_b:
        return 1.0
    ratio = difflib.SequenceMatcher(None, skel_a, skel_b).ratio()
    return round(ratio, 4)


def is_ascii_english_term(term: str) -> bool:
    return not bool(VI_DIACRITIC_RE.search(term)) and any(ch.isalpha() for ch in term)


def has_foreign_or_rare_signal(tokens: list[str]) -> bool:
    for tok in tokens:
        low = tok.lower()
        if EN_CLUSTER_RE.search(low):
            return True
        if low not in COMMON_VI_WORDS and not VI_DIACRITIC_RE.search(low) and len(low) >= 3:
            return True
        if low not in COMMON_VI_WORDS:
            return True
    return False


def _canonical_en_form(term: str, all_terms: dict[str, float]) -> str:
    """Prefer space-separated form over hyphenated when both exist on slides (except standard 'in-place')."""
    if '-' in term and term != 'in-place':
        spaced = term.replace('-', ' ')
        if spaced in all_terms:
            return spaced
    return term


class SlideContextualCorrector:
    """
    Selective, evidence-backed post-correction using ONLY slide-extracted weighted terms.
    Supports:
      1. Dual-ASR alignment fusion (Vietnamese backbone + Multilingual ASR anchored on Slide terms)
      2. Phonetic loanword span matching for multi-syllable English Slide terms
    """

    def __init__(self, slide_terms: dict[str, float]):
        cleaned_raw = {}
        for t, w in slide_terms.items():
            tl = t.lower().strip()
            parts = tl.split()
            if not parts or float(w) < 0.7:
                continue
            # Exclude broken single-letter math prefixes/suffixes except standard complexity phrases
            if len(parts) >= 2 and (len(parts[0]) == 1 or len(parts[-1]) == 1) and tl not in {'log n', 'n log', 'n log n', 'o n', 'c n'}:
                continue
            cleaned_raw[tl] = max(cleaned_raw.get(tl, 0.0), float(w))

        self.slide_terms = dict(cleaned_raw)
        self.english_slide_terms: dict[str, float] = {}
        self.english_vocab_tokens: set[str] = set()

        for term, weight in list(self.slide_terms.items()):
            if is_ascii_english_term(term):
                canon = _canonical_en_form(term, self.slide_terms)
                self.english_slide_terms[canon] = max(self.english_slide_terms.get(canon, 0.0), weight)
                for tok in canon.split():
                    if len(tok) >= 3:
                        self.english_vocab_tokens.add(tok)
                        # Add singular stem for regular plural slide nouns (e.g. keys -> key, nodes -> node, links -> link)
                        if len(tok) >= 4 and tok.endswith('s') and not tok.endswith('ss'):
                            singular = tok[:-1]
                            self.english_vocab_tokens.add(singular)
                            self.english_slide_terms[singular] = max(self.english_slide_terms.get(singular, 0.0), 1.0)

        for tok in list(self.english_vocab_tokens):
            if tok not in self.english_slide_terms and len(tok) >= 3:
                self.english_slide_terms[tok] = 1.0

        # Only high-salience multi-word or distinctive (>=6 chars, weight >= 1.25) English slide terms
        # are eligible for standalone Pass-2 phonetic matching without Dual-ASR confirmation
        self.multi_syllable_en_terms = [
            (term, weight, phonetic_skeleton(term))
            for term, weight in sorted(self.english_slide_terms.items(), key=lambda x: (-len(x[0].split()), -x[1]))
            if (len(term.split()) >= 2 and weight >= 1.20) or (len(term) >= 5 and weight >= 1.35 and term not in {'linear'})
        ]

    def _tokenize_with_spans(self, text: str) -> list[tuple[str, int, int]]:
        return [(m.group(0), m.start(), m.end()) for m in re.finditer(r'[\wÀ-ỹ-]+', text, flags=re.UNICODE)]

    def correct(self, primary_text: str, auxiliary_text: str | None = None) -> dict:
        prim_tokens = self._tokenize_with_spans(primary_text)
        if not prim_tokens:
            return {'corrected_text': primary_text, 'edits': []}

        words = [t[0] for t in prim_tokens]
        locked = [False] * len(words)
        edits: list[CorrectionEdit] = []

        # Pass 1: Dual-ASR Slide-Anchored Code-Switching Alignment
        if auxiliary_text:
            aux_tokens = [m.group(0) for m in re.finditer(r'[\wÀ-ỹ-]+', auxiliary_text, flags=re.UNICODE)]
            prim_norm = [strip_vietnamese_tones(w) for w in words]
            aux_norm = [strip_vietnamese_tones(w) for w in aux_tokens]
            matcher = difflib.SequenceMatcher(None, prim_norm, aux_norm, autojunk=False)

            for tag, i1, i2, j1, j2 in matcher.get_opcodes():
                if tag != 'replace':
                    continue
                if (i2 - i1) > 6 or (j2 - j1) > 5 or (i2 - i1) == 0 or (j2 - j1) == 0:
                    continue
                left_ok = (i1 > 0 and j1 > 0 and prim_norm[i1 - 1] == aux_norm[j1 - 1])
                right_ok = (i2 < len(prim_norm) and j2 < len(aux_norm) and prim_norm[i2] == aux_norm[j2])
                if not (left_ok or right_ok):
                    continue

                # Trim identical or strict Vietnamese grammar tokens at the boundaries of a replace block
                while i1 < i2 and j1 < j2 and words[i1].lower() == aux_tokens[j1].lower():
                    i1 += 1
                    j1 += 1
                while i1 < i2 and j1 < j2 and words[i2 - 1].lower() == aux_tokens[j2 - 1].lower():
                    i2 -= 1
                    j2 -= 1
                while i1 < i2 and words[i1].lower() in STRICT_VI_GRAMMAR_WORDS and not is_ascii_english_term(words[i1]):
                    i1 += 1
                while i1 < i2 and words[i2 - 1].lower() in STRICT_VI_GRAMMAR_WORDS and not is_ascii_english_term(words[i2 - 1]):
                    i2 -= 1
                if i1 >= i2 or j1 >= j2:
                    continue
                if any(w.lower() in {'cái', 'của', 'trong', 'chúng', 'những', 'được'} for w in words[i1:i2]):
                    continue

                aux_phrase_low = ' '.join(aux_tokens[j1:j2]).lower()
                prim_phrase_raw = ' '.join(words[i1:i2])
                prim_phrase_low = prim_phrase_raw.lower()

                if prim_phrase_low in self.slide_terms or prim_phrase_low in self.english_slide_terms:
                    continue

                matched_slide_term = None
                matched_weight = 0.0
                if aux_phrase_low in self.english_slide_terms:
                    matched_slide_term = _canonical_en_form(aux_phrase_low, self.slide_terms)
                    matched_weight = self.english_slide_terms[aux_phrase_low]
                elif is_ascii_english_term(aux_phrase_low) and all(tok in self.english_slide_terms for tok in aux_phrase_low.split()):
                    # Consecutive verified English slide terms (e.g. 'key value', 'floor ceiling', 'select rank')
                    matched_slide_term = aux_phrase_low
                    matched_weight = max(self.english_slide_terms[tok] for tok in aux_phrase_low.split())
                elif is_ascii_english_term(aux_phrase_low) and len(aux_phrase_low.split()) >= 2:
                    # Multi-word English near-homophone from auxiliary (e.g. 'insertion short' -> 'insertion sort')
                    best_term, best_sim, best_w = self._best_slide_match(aux_phrase_low, min_words=2)
                    if best_term and best_sim >= 0.88:
                        matched_slide_term = best_term
                        matched_weight = best_w
                elif not is_ascii_english_term(aux_phrase_low):
                    # Check if aux_phrase_low (or aux_phrase_low with 1-2 matched neighbor tokens) forms a verified multi-word Vietnamese slide term
                    if len(aux_phrase_low.split()) >= 2 and aux_phrase_low in self.slide_terms and self.slide_terms[aux_phrase_low] >= 1.10:
                        matched_slide_term = aux_phrase_low
                        matched_weight = self.slide_terms[aux_phrase_low]
                    else:
                        for l_ctx in (0, 1, 2):
                            for r_ctx in (0, 1):
                                if l_ctx == 0 and r_ctx == 0:
                                    continue
                                if i1 - l_ctx < 0 or j1 - l_ctx < 0 or i2 + r_ctx > len(words) or j2 + r_ctx > len(aux_tokens):
                                    continue
                                # Verify the context tokens actually match between primary and auxiliary
                                if [w.lower() for w in words[i1 - l_ctx:i1]] != [w.lower() for w in aux_tokens[j1 - l_ctx:j1]]:
                                    continue
                                if [w.lower() for w in words[i2:i2 + r_ctx]] != [w.lower() for w in aux_tokens[j2:j2 + r_ctx]]:
                                    continue
                                exp_aux = ' '.join(aux_tokens[j1 - l_ctx:j2 + r_ctx]).lower()
                                exp_prim = ' '.join(words[i1 - l_ctx:i2 + r_ctx]).lower()
                                if (len(exp_aux.split()) >= 2 and exp_aux in self.slide_terms
                                        and self.slide_terms[exp_aux] >= 1.10
                                        and exp_prim not in self.slide_terms
                                        and phonetic_similarity(exp_prim, exp_aux) >= 0.70):
                                    matched_slide_term = aux_phrase_low
                                    matched_weight = self.slide_terms[exp_aux]
                                    break
                            if matched_slide_term:
                                break

                if matched_slide_term:
                    sim_prim = phonetic_similarity(prim_phrase_low, matched_slide_term)
                    min_sim = 0.50 if not is_ascii_english_term(matched_slide_term) else (0.56 if (left_ok and right_ok) else 0.72)
                    if sim_prim >= min_sim:
                        edits.append(CorrectionEdit(
                            start_token=i1,
                            end_token=i2,
                            original_span=prim_phrase_raw,
                            replacement=matched_slide_term,
                            source='dual_asr_slide_anchor',
                            phonetic_similarity=sim_prim,
                            slide_weight=matched_weight,
                        ))
                        for k in range(i1, i2):
                            locked[k] = True

        # Pass 2: Standalone Slide-Phonetic Span Matcher (strictly bounded away from common VI words)
        n = len(words)
        idx = 0
        while idx < n:
            if locked[idx]:
                idx += 1
                continue
            best_edit = None
            for width in range(min(5, n - idx), 0, -1):
                if any(locked[idx + k] for k in range(width)):
                    continue
                span_tokens = words[idx:idx + width]
                # Never absorb common Vietnamese words inside a standalone foreign phonetic span
                if any(t.lower() in COMMON_VI_WORDS for t in span_tokens):
                    continue
                span_low = ' '.join(span_tokens).lower()
                if span_low in self.slide_terms or span_low in self.english_slide_terms:
                    break
                if not has_foreign_or_rare_signal(span_tokens):
                    continue

                cand_term, sim, second_sim, weight = self._best_multi_syllable_match(span_tokens)
                if cand_term is None:
                    continue
                en_words = cand_term.split()
                # Never collapse a span that already contains a valid slide term into a single word
                if len(en_words) == 1 and any(t.lower() in self.slide_terms or t.lower() in self.english_slide_terms for t in span_tokens):
                    continue
                threshold = 0.82 if len(en_words) >= 2 else 0.90
                if any(is_ascii_english_term(t) and t.lower() in self.english_vocab_tokens for t in span_tokens):
                    threshold = 0.76
                if sim >= threshold and (sim - second_sim >= 0.05 or sim >= 0.92):
                    best_edit = CorrectionEdit(
                        start_token=idx,
                        end_token=idx + width,
                        original_span=' '.join(span_tokens),
                        replacement=cand_term,
                        source='slide_phonetic_anchor',
                        phonetic_similarity=sim,
                        slide_weight=weight,
                    )
                    break
            if best_edit is not None:
                edits.append(best_edit)
                for k in range(best_edit.start_token, best_edit.end_token):
                    locked[k] = True
                idx = best_edit.end_token
            else:
                idx += 1

        if not edits:
            return {'corrected_text': primary_text, 'edits': []}

        edits.sort(key=lambda e: e.start_token)
        pieces = []
        cursor = 0
        for ed in edits:
            char_start = prim_tokens[ed.start_token][1]
            char_end = prim_tokens[ed.end_token - 1][2]
            pieces.append(primary_text[cursor:char_start])
            pieces.append(ed.replacement)
            cursor = char_end
        pieces.append(primary_text[cursor:])
        corrected_text = ''.join(pieces)

        return {
            'corrected_text': corrected_text,
            'edits': [
                {
                    'start_token': e.start_token,
                    'end_token': e.end_token,
                    'original': e.original_span,
                    'replacement': e.replacement,
                    'source': e.source,
                    'phonetic_similarity': e.phonetic_similarity,
                    'slide_weight': e.slide_weight,
                }
                for e in edits
            ],
        }

    def _best_slide_match(self, phrase_low: str, min_words: int = 1) -> tuple[str | None, float, float]:
        best_t, best_s, best_w = None, 0.0, 0.0
        for term, weight in self.english_slide_terms.items():
            if len(term.split()) < min_words:
                continue
            sim = phonetic_similarity(phrase_low, term)
            if sim > best_s or (sim == best_s and weight > best_w):
                best_t, best_s, best_w = term, sim, weight
        return best_t, best_s, best_w

    def _best_multi_syllable_match(self, span_tokens: list[str]) -> tuple[str | None, float, float, float]:
        span_str = ' '.join(span_tokens).lower()
        span_skel = phonetic_skeleton(span_str)
        if len(span_skel) < 5:
            return None, 0.0, 0.0, 0.0

        n_toks = len(span_tokens)
        scored = []
        for term, weight, term_skel in self.multi_syllable_en_terms:
            if not term_skel or span_skel[0] != term_skel[0]:
                continue
            en_word_count = len(term.split())
            if n_toks < en_word_count or n_toks > en_word_count + 3:
                continue
            if abs(len(span_skel) - len(term_skel)) > max(2, len(term_skel) // 3):
                continue
            sim = difflib.SequenceMatcher(None, span_skel, term_skel).ratio()
            scored.append((sim, weight, term))

        if not scored:
            return None, 0.0, 0.0, 0.0
        scored.sort(key=lambda x: (-x[0], -x[1]))
        best_sim, best_w, best_term = scored[0]
        best_norm = best_term.replace('-', ' ')
        second_sim = 0.0
        for s, _, t in scored[1:]:
            t_norm = t.replace('-', ' ')
            if t_norm != best_norm and best_norm not in t_norm and t_norm not in best_norm:
                second_sim = s
                break
        return best_term, round(best_sim, 4), round(second_sim, 4), best_w
