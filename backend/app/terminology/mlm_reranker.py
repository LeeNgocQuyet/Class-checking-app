from dataclasses import dataclass
from pathlib import Path
import re
from typing import Protocol

from .checkpoint import verify_checkpoint
from .correction import (
    COMMON_VI_WORDS,
    STRICT_VI_GRAMMAR_WORDS,
    SlideContextualCorrector,
    is_ascii_english_term,
    phonetic_similarity,
    phonetic_skeleton,
)


class ContextualSpanScorer(Protocol):
    identity: dict

    def score_spans(self, left_context: str, candidates: list[str], right_context: str) -> dict[str, float]: ...


class XlmRobertaMaskedLmScorer:
    """
    Lightweight, 100% offline Masked Language Model contextual scorer (Salazar et al., ACL 2020)
    using a SHA-256 verified local XLM-RoBERTa checkpoint on CPU/GPU (zero external APIs).
    """

    def __init__(self, checkpoint_dir: Path, device: str = 'cpu'):
        import torch
        from transformers import AutoModelForMaskedLM, AutoTokenizer

        manifest = verify_checkpoint(checkpoint_dir)
        self.torch = torch
        self.device = device
        self.tokenizer = AutoTokenizer.from_pretrained(
            str(checkpoint_dir.resolve()), local_files_only=True, trust_remote_code=False
        )
        self.model = AutoModelForMaskedLM.from_pretrained(
            str(checkpoint_dir.resolve()), local_files_only=True, trust_remote_code=False
        ).to(device)
        self.model.eval()
        self._cache: dict[tuple[str, tuple[str, ...], str], dict[str, float]] = {}
        self.identity = {
            'method': 'xlm_roberta_mlm_pll',
            'model_id': manifest['model_id'],
            'revision': manifest['revision'],
            'device': device,
        }

    def score_spans(self, left_context: str, candidates: list[str], right_context: str) -> dict[str, float]:
        left_trimmed = ' '.join(left_context.split()[-8:])
        right_trimmed = ' '.join(right_context.split()[:8])
        unique_cands = list(dict.fromkeys(candidates))
        cache_key = (left_trimmed, tuple(unique_cands), right_trimmed)
        if cache_key in self._cache:
            return dict(self._cache[cache_key])

        torch = self.torch
        mask_id = self.tokenizer.mask_token_id
        pad_id = self.tokenizer.pad_token_id

        left_ids = self.tokenizer.encode(left_trimmed, add_special_tokens=False) if left_trimmed else []
        right_ids = self.tokenizer.encode(right_trimmed, add_special_tokens=False) if right_trimmed else []

        all_masked_rows = []
        row_meta = []  # (cand, target_token_id)

        for cand in unique_cands:
            cand_ids = self.tokenizer.encode(cand, add_special_tokens=False)
            if not cand_ids:
                continue
            # Build [<s>] + left_ids + cand_ids + right_ids + [</s>]
            seq = [self.tokenizer.cls_token_id] + left_ids + cand_ids + right_ids + [self.tokenizer.sep_token_id]
            c_start = 1 + len(left_ids)
            c_end = c_start + len(cand_ids)
            # Evaluate PLL over candidate subwords plus +-1 immediate boundary subword
            eval_start = max(1, c_start - 1)
            eval_end = min(len(seq) - 1, c_end + 1)
            for pos in range(eval_start, eval_end):
                masked_seq = list(seq)
                target_id = masked_seq[pos]
                masked_seq[pos] = mask_id
                all_masked_rows.append((masked_seq, pos))
                row_meta.append((cand, target_id))

        if not all_masked_rows:
            return {c: -10.0 for c in unique_cands}

        scores_sum = {c: 0.0 for c in unique_cands}
        scores_cnt = {c: 0 for c in unique_cands}

        # Run in mini-batches of 32 for fast CPU execution
        batch_size = 32
        with torch.inference_mode():
            for b0 in range(0, len(all_masked_rows), batch_size):
                batch_slice = all_masked_rows[b0:b0 + batch_size]
                meta_slice = row_meta[b0:b0 + batch_size]
                max_len = max(len(r[0]) for r in batch_slice)
                input_ids = torch.full((len(batch_slice), max_len), pad_id, dtype=torch.long, device=self.device)
                attn_mask = torch.zeros((len(batch_slice), max_len), dtype=torch.long, device=self.device)
                for idx, (seq_ids, _) in enumerate(batch_slice):
                    input_ids[idx, :len(seq_ids)] = torch.tensor(seq_ids, dtype=torch.long, device=self.device)
                    attn_mask[idx, :len(seq_ids)] = 1

                logits = self.model(input_ids=input_ids, attention_mask=attn_mask).logits
                log_probs = torch.log_softmax(logits, dim=-1)

                for idx, ((_, pos), (cand, target_id)) in enumerate(zip(batch_slice, meta_slice)):
                    lp = float(log_probs[idx, pos, target_id].item())
                    scores_sum[cand] += lp
                    scores_cnt[cand] += 1

        result = {
            c: round(scores_sum[c] / scores_cnt[c], 4) if scores_cnt[c] > 0 else -10.0
            for c in unique_cands
        }
        self._cache[cache_key] = dict(result)
        return result


VI_FUNCTION_WORDS = STRICT_VI_GRAMMAR_WORDS | {
    'ai', 'gì', 'nào', 'ấy', 'thế', 'vậy', 'rồi', 'thôi', 'nữa', 'lắm',
    'quá', 'rất', 'hơi', 'nhé', 'nhá', 'chứ', 'cơ', 'ạ', 'ờ', 'ừm', 'nhỉ', 'nhở',
    'thứ', 'nhất', 'hai', 'ba', 'bốn', 'năm', 'sáu', 'cách', 'việc', 'chuyện',
    'trường', 'hợp', 'ví', 'dụ', 'bài', 'câu', 'chỗ', 'lần', 'lúc', 'người', 'mình', 'lớp', 'cô', 'thầy',
}


VI_CLAUSE_BAN_WORDS = (VI_FUNCTION_WORDS - {'của'}) | {
    'gọi', 'phải', 'cần', 'muốn', 'biết', 'hiểu', 'thấy', 'lấy', 'xét', 'nói', 'giả', 'sử',
}


class MlmSlideContextualCorrector:
    """
    Two-stage self-hosted ASR post-corrector (Zero External APIs):
      Stage A: SlideContextualCorrector (Dual-ASR + strict phonetic anchors)
      Stage B: Candidate Lattice Generation from Slide Vocabulary + Intra-Transcript Consistency,
               verified by Masked LM Pseudo-Log-Likelihood (PLL) using offline XLM-RoBERTa.
    """

    def __init__(self, slide_terms: dict[str, float], mlm_scorer: ContextualSpanScorer):
        self.base_corrector = SlideContextualCorrector(slide_terms)
        self.scorer = mlm_scorer
        self.slide_terms = self.base_corrector.slide_terms
        self.english_slide_terms = self.base_corrector.english_slide_terms

        # Inverted index for multi-word Vietnamese slide compounds (2-5 words, pure noun/domain phrases)
        self.vi_by_width_anchor: dict[tuple[int, str], list[tuple[list[str], str, float, str]]] = {}
        self._seen_vi_terms: set[str] = set()
        vi_w2_count = 0
        vi_long_count = 0
        for term, weight in sorted(self.slide_terms.items(), key=lambda x: -x[1]):
            parts = term.split()
            if not (2 <= len(parts) <= 5) or is_ascii_english_term(term):
                continue
            if any(len(p) == 1 or p in VI_CLAUSE_BAN_WORDS for p in parts):
                continue
            if parts[0] == 'của' or parts[-1] == 'của':
                continue
            if len(parts) == 2 and (weight < 1.45 or vi_w2_count >= 180):
                continue
            if len(parts) >= 3 and (weight < 1.25 or vi_long_count >= 350):
                continue
            content_anchors = [p for p in parts if p not in VI_FUNCTION_WORDS and len(p) >= 2]
            if not content_anchors:
                continue
            entry = (parts, term, weight, 'mlm_vi_slide_compound')
            self._seen_vi_terms.add(term)
            for anc in set(content_anchors):
                self.vi_by_width_anchor.setdefault((len(parts), anc), []).append(entry)
            if len(parts) == 2:
                vi_w2_count += 1
            else:
                vi_long_count += 1

        # Multi-word English slide compounds (2-3 words, weight >= 0.70, excluding prose fragments)
        en_prose_stop = {'of', 'the', 'to', 'for', 'with', 'from', 'by', 'is', 'are', 'be', 'as', 'at', 'on', 'that', 'this'}
        self.en_compounds: list[tuple[str, float, str, list[str]]] = []
        for term, weight in sorted(self.english_slide_terms.items(), key=lambda x: -x[1]):
            if weight < 0.70:
                continue
            en_parts = term.split()
            if 2 <= len(en_parts) <= 3 and not any(p in en_prose_stop for p in en_parts):
                self.en_compounds.append((term, weight, phonetic_skeleton(term), en_parts))

    def _tokenize_with_spans(self, text: str) -> list[tuple[str, int, int]]:
        return [(m.group(0), m.start(), m.end()) for m in re.finditer(r'[\wÀ-ỹ-]+', text, flags=re.UNICODE)]

    def _collect_discourse_compounds(self, working_text: str) -> dict[tuple[int, str], list[tuple[list[str], str, float, str]]]:
        """Index clean 4-5 word Vietnamese noun compounds within the clip itself for self-consistency."""
        extra: dict[tuple[int, str], list[tuple[list[str], str, float, str]]] = {}
        seen = set(self._seen_vi_terms)
        wlist = [m.group(0).lower() for m in re.finditer(r'[\wÀ-ỹ-]+', working_text, flags=re.UNICODE)]
        for width in (4, 5):
            for i in range(len(wlist) - width + 1):
                sub = wlist[i:i + width]
                phrase = ' '.join(sub)
                if phrase in seen:
                    continue
                if any(len(p) <= 1 or p == 'unk' or p in VI_CLAUSE_BAN_WORDS or p in VI_FUNCTION_WORDS or is_ascii_english_term(p) for p in sub):
                    continue
                seen.add(phrase)
                entry = (sub, phrase, 1.25, 'mlm_discourse_compound')
                for p in set(sub):
                    extra.setdefault((width, p), []).append(entry)
        return extra

    def correct(self, primary_text: str, auxiliary_text: str | None = None) -> dict:
        # Stage A: High-precision Dual-ASR + strict standalone phonetic anchors
        stage_a = self.base_corrector.correct(primary_text, auxiliary_text=auxiliary_text)
        working_text = stage_a['corrected_text']
        edits = list(stage_a['edits'])

        toks = self._tokenize_with_spans(working_text)
        if not toks:
            return {'corrected_text': working_text, 'edits': edits}

        words = [t[0] for t in toks]
        n = len(words)
        locked = [False] * n
        mlm_edits = []
        discourse_index = self._collect_discourse_compounds(working_text)

        idx = 0
        while idx < n:
            if locked[idx]:
                idx += 1
                continue

            best_accepted = None
            for width in range(min(5, n - idx), 1, -1):
                if any(locked[idx + k] for k in range(width)):
                    continue
                span_words = words[idx:idx + width]
                span_raw = ' '.join(span_words)
                span_low = span_raw.lower()
                if span_low in self.slide_terms or span_low in self.english_slide_terms:
                    break

                # Do not absorb adjacent tokens around an already-valid English slide compound
                if width >= 3:
                    prefix_low = ' '.join(w.lower() for w in span_words[:-1])
                    suffix_low = ' '.join(w.lower() for w in span_words[1:])
                    if prefix_low in self.english_slide_terms or suffix_low in self.english_slide_terms:
                        continue

                candidates_for_span: dict[str, tuple[float, float, str]] = {}

                # 1. Multi-word Vietnamese Slide / Self-Consistent Compound via O(1) anchor lookup
                if not any(is_ascii_english_term(w) and w.lower() in self.english_slide_terms for w in span_words):
                    low_parts = [w.lower() for w in span_words]
                    seen_comp: set[str] = set()
                    candidate_entries = []
                    for lp in low_parts:
                        if lp not in VI_FUNCTION_WORDS and len(lp) >= 2:
                            for entry in self.vi_by_width_anchor.get((width, lp), ()):
                                if entry[1] not in seen_comp:
                                    seen_comp.add(entry[1])
                                    candidate_entries.append(entry)
                            if width >= 4:
                                for entry in discourse_index.get((width, lp), ()):
                                    if entry[1] not in seen_comp and entry[1] != span_low:
                                        seen_comp.add(entry[1])
                                        candidate_entries.append(entry)

                    for comp_parts, comp_term, comp_w, comp_kind in candidate_entries:
                        exact_content = sum(
                            1 for a, b in zip(low_parts, comp_parts)
                            if a == b and a not in VI_FUNCTION_WORDS
                        )
                        exact_total = sum(1 for a, b in zip(low_parts, comp_parts) if a == b)
                        if comp_kind == 'mlm_discourse_compound':
                            # Discourse self-consistency requires (width - 1) exact words in 4-5 word phrase
                            if exact_total < width - 1 or exact_content < width - 2:
                                continue
                        else:
                            if width == 2 and (exact_total < 1 or exact_content < 1):
                                continue
                            if width == 3 and (exact_total < 2 or exact_content < 1):
                                continue
                            if width >= 4 and (exact_total < 2 or exact_content < 2):
                                continue

                        diff_indices = [k for k in range(width) if low_parts[k] != comp_parts[k]]
                        if not diff_indices:
                            continue
                        # Never overwrite 1-letter mathematical variables (u, v, k, x, e, h, a, b...)
                        if any(len(low_parts[k]) == 1 for k in diff_indices):
                            continue
                        # Never absorb sentence-final/discourse particles or grammar words unless skeleton-identical ('mà'->'ma', 'để'->'đệ')
                        if any(
                            (low_parts[k] in STRICT_VI_GRAMMAR_WORDS or low_parts[k] in VI_FUNCTION_WORDS)
                            and phonetic_skeleton(low_parts[k]) != phonetic_skeleton(comp_parts[k])
                            for k in diff_indices
                        ):
                            if not (width >= 4 and exact_total == width - 1 and low_parts[0] not in VI_FUNCTION_WORDS and low_parts[-1] not in VI_FUNCTION_WORDS):
                                continue

                        orig_diff = ' '.join(low_parts[k] for k in diff_indices)
                        cand_diff = ' '.join(comp_parts[k] for k in diff_indices)
                        orig_d_skel = phonetic_skeleton(low_parts[diff_indices[0]])
                        cand_d_skel = phonetic_skeleton(comp_parts[diff_indices[0]])

                        # Require onset consonant match unless >=3 out of 4-5 words match identically
                        high_lexical_anchor = (width >= 4 and exact_total >= width - 1)
                        if not high_lexical_anchor:
                            if not orig_d_skel or not cand_d_skel or orig_d_skel[0] != cand_d_skel[0]:
                                continue

                        diff_sim = phonetic_similarity(orig_diff, cand_diff)
                        full_sim = phonetic_similarity(span_low, comp_term)
                        if high_lexical_anchor:
                            if full_sim >= 0.78:
                                candidates_for_span[comp_term] = (full_sim, comp_w, comp_kind)
                        else:
                            min_diff_sim = 0.65 if width == 2 else (0.50 if width == 3 else 0.45)
                            if diff_sim >= min_diff_sim and full_sim >= 0.72:
                                candidates_for_span[comp_term] = (full_sim, comp_w, comp_kind)

                # 2. Cross-lingual English Slide Compound (e.g. 'israeli dùng sót' -> 'insertion sort',
                #    'sy mát trích o đờ' -> 'symmetric order')
                math_short_ops = {'sin', 'cos', 'tan', 'cot', 'log', 'lim', 'min', 'max'}
                if (span_words[0].lower() not in COMMON_VI_WORDS
                        and span_words[-1].lower() not in COMMON_VI_WORDS
                        and span_words[0].lower() not in math_short_ops
                        and not any(w.lower() in STRICT_VI_GRAMMAR_WORDS or w.lower() in VI_FUNCTION_WORDS for w in span_words)
                        and not any(len(w) == 1 and w.lower() not in {'o', 'a'} for w in span_words)):
                    common_inside = sum(1 for w in span_words if w.lower() in COMMON_VI_WORDS)
                    if common_inside <= 1:
                        span_skel = phonetic_skeleton(span_low)
                        if len(span_skel) >= 6:
                            first_w_low = span_words[0].lower()
                            last_w_low = span_words[-1].lower()
                            existing_en = {
                                w.lower() for w in span_words
                                if is_ascii_english_term(w) and len(w) >= 3 and w.lower() in self.english_slide_terms
                            }
                            for en_term, en_w, en_skel, en_parts in self.en_compounds:
                                if not en_skel or span_skel[0] != en_skel[0]:
                                    continue
                                if existing_en and not existing_en.issubset(set(en_parts)):
                                    continue
                                if abs(len(span_skel) - len(en_skel)) > max(4, len(en_skel) // 2):
                                    continue
                                sim = phonetic_similarity(span_low, en_term)
                                last_word_hit = phonetic_similarity(last_w_low, en_parts[-1]) >= 0.85
                                first_word_hit = phonetic_similarity(first_w_low, en_parts[0]) >= 0.85
                                boundary_word_hit = last_word_hit or first_word_hit
                                if common_inside == 1 and not last_word_hit:
                                    continue
                                if sim >= 0.68 or (sim >= 0.50 and boundary_word_hit):
                                    rank_sim = round(sim + (0.12 if boundary_word_hit else 0.0), 4)
                                    candidates_for_span[en_term] = (rank_sim, en_w, 'mlm_en_slide_compound')

                if not candidates_for_span:
                    continue

                # Score original span vs top 4 slide candidates with offline XLM-RoBERTa Masked LM
                top_cands = [
                    c for c, _ in sorted(candidates_for_span.items(), key=lambda x: (-x[1][0], -x[1][1]))[:4]
                ]
                left_ctx = ' '.join(words[max(0, idx - 12):idx])
                right_ctx = ' '.join(words[idx + width:min(n, idx + width + 12)])
                pll_scores = self.scorer.score_spans(left_ctx, [span_raw] + top_cands, right_ctx)
                orig_pll = pll_scores.get(span_raw, -10.0)

                ranked_valid = []
                for cand in top_cands:
                    cand_pll = pll_scores.get(cand, -10.0)
                    sim, w_sl, kind = candidates_for_span[cand]
                    delta_pll = cand_pll - orig_pll
                    if kind == 'mlm_discourse_compound':
                        min_delta = 1.05
                        if cand_pll < -2.60:
                            continue
                    elif kind == 'mlm_vi_slide_compound':
                        min_delta = 0.85 if width == 2 else 0.75
                        if sim >= 0.82:
                            min_delta -= 0.25
                    else:
                        min_delta = 0.35 if sim >= 0.72 else 0.25
                    if delta_pll >= min_delta:
                        combined = delta_pll + 1.5 * sim + 0.15 * w_sl
                        ranked_valid.append((combined, cand, sim, w_sl, kind, round(delta_pll, 4)))

                if ranked_valid:
                    ranked_valid.sort(key=lambda x: -x[0])
                    _, best_cand, best_sim, best_w, best_kind, best_dpll = ranked_valid[0]
                    best_accepted = (width, span_raw, best_cand, best_sim, best_w, best_kind, best_dpll)
                    break

            if best_accepted is not None:
                width, orig_s, rep_s, b_sim, b_w, b_kind, best_dpll = best_accepted
                mlm_edits.append({
                    'start_token': idx,
                    'end_token': idx + width,
                    'original': orig_s,
                    'replacement': rep_s,
                    'source': b_kind,
                    'phonetic_similarity': b_sim,
                    'slide_weight': b_w,
                    'delta_pll': best_dpll,
                })
                for k in range(idx, idx + width):
                    locked[k] = True
                idx += width
            else:
                idx += 1

        if not mlm_edits:
            return {'corrected_text': working_text, 'edits': edits}

        pieces = []
        cursor = 0
        for ed in mlm_edits:
            c_start = toks[ed['start_token']][1]
            c_end = toks[ed['end_token'] - 1][2]
            pieces.append(working_text[cursor:c_start])
            pieces.append(ed['replacement'])
            cursor = c_end
        pieces.append(working_text[cursor:])
        final_text = ''.join(pieces)

        return {
            'corrected_text': final_text,
            'edits': edits + mlm_edits,
        }
