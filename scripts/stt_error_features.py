"""Reference-based error analysis only. No replacement rules or transcript rewriting."""
import hashlib
import json
import unicodedata
from collections import Counter

import jiwer
from score_stt_reference import normalize

# Vietnamese tone diacritics, not a subject vocabulary or a phoneme dictionary.
TONE_MARKS = {'\u0300': 'grave', '\u0301': 'acute', '\u0303': 'tilde',
              '\u0309': 'hook_above', '\u0323': 'dot_below'}


def character_distance(left, right):
    previous = list(range(len(right)+1))
    for i, a in enumerate(left, 1):
        current = [i]
        for j, b in enumerate(right, 1):
            current.append(min(current[-1]+1, previous[j]+1, previous[j-1]+(a != b)))
        previous = current
    return previous[-1]


def tone_pattern(text):
    return [[TONE_MARKS[ch] for ch in unicodedata.normalize('NFD', token) if ch in TONE_MARKS]
            for token in text.split()]


def without_tone(text):
    return unicodedata.normalize('NFC', ''.join(
        ch for ch in unicodedata.normalize('NFD', text) if ch not in TONE_MARKS))


def pair_features(observed, expected):
    observed, expected = normalize(observed), normalize(expected)
    distance = character_distance(observed, expected)
    denominator = max(len(observed), len(expected), 1)
    prefix = 0
    for a, b in zip(observed, expected):
        if a != b:
            break
        prefix += 1
    suffix = 0
    for a, b in zip(reversed(observed), reversed(expected)):
        if a != b:
            break
        suffix += 1
    return {'character_edit_distance': distance,
            'normalized_character_distance': distance/denominator,
            'tone_removed_edit_distance': character_distance(without_tone(observed), without_tone(expected)),
            'observed_tones': tone_pattern(observed), 'reference_tones': tone_pattern(expected),
            'same_tone_pattern': tone_pattern(observed) == tone_pattern(expected),
            'observed_token_count': len(observed.split()), 'reference_token_count': len(expected.split()),
            'common_prefix_characters': prefix, 'common_suffix_characters': suffix,
            'feature_scope': 'Orthographic features only; not phoneme distance, ASR confidence or proof of speaker intent'}


def analyze(reference, hypothesis, variant, context_tokens=5):
    if context_tokens < 0:
        raise ValueError('context_tokens must be nonnegative')
    reference, hypothesis = normalize(reference), normalize(hypothesis)
    if not reference:
        raise ValueError('Nonempty reference required for this diagnostic tool')
    aligned = jiwer.process_words(reference, hypothesis)
    ref_tokens, hyp_tokens = reference.split(), hypothesis.split()
    source_key = hashlib.sha256(json.dumps([reference, hypothesis, variant], ensure_ascii=False).encode()).hexdigest()
    rows = []
    for span in aligned.alignments[0]:
        if span.type == 'equal':
            continue
        ranges = [(span.ref_start_idx, span.ref_end_idx, span.hyp_start_idx, span.hyp_end_idx)]
        # Split a multi-token substitution into aligned token pairs; keep its context.
        if span.type == 'substitute' and span.ref_end_idx-span.ref_start_idx == span.hyp_end_idx-span.hyp_start_idx:
            ranges = [(r, r+1, h, h+1) for r,h in zip(
                range(span.ref_start_idx, span.ref_end_idx), range(span.hyp_start_idx, span.hyp_end_idx))]
        for rs, re, hs, he in ranges:
            expected, observed = ' '.join(ref_tokens[rs:re]), ' '.join(hyp_tokens[hs:he])
            error_id = hashlib.sha256(f'{source_key}:{span.type}:{rs}:{re}:{hs}:{he}'.encode()).hexdigest()[:20]
            rows.append({'error_id': error_id, 'variant': variant, 'alignment_type': span.type,
                'reference_text': expected, 'observed_text': observed,
                'reference_token_span': [rs,re], 'hypothesis_token_span': [hs,he],
                'reference_context': {'left':ref_tokens[max(0,rs-context_tokens):rs],
                                      'right':ref_tokens[re:re+context_tokens]},
                'hypothesis_context': {'left':hyp_tokens[max(0,hs-context_tokens):hs],
                                       'right':hyp_tokens[he:he+context_tokens]},
                'features':pair_features(observed,expected),
                'uses_reference':True, 'purpose':'oracle_error_analysis_not_deployable_correction',
                'audio_alignment':'clip_only_no_word_timestamps', 'asr_confidence':None,
                'cause_label':None, 'audio_reviewed':False, 'document_evidence':[],
                'annotation_status':'needs_review', 'reviewer_notes':''})
    substitutions = Counter((row['observed_text'],row['reference_text']) for row in rows if row['alignment_type']=='substitute')
    return {'variant':variant, 'normalization':'Same as score_stt_reference.normalize',
            'reference_normalized':reference, 'hypothesis_normalized':hypothesis,
            'wer':aligned.wer, 'substitutions':aligned.substitutions, 'deletions':aligned.deletions,
            'insertions':aligned.insertions, 'reference_tokens':len(ref_tokens),
            'analysis_uses_reference':True, 'rewritten_transcript_created':False,
            'substitution_pairs':[{'observed':o,'reference':r,'count':count}
                                  for (o,r),count in substitutions.most_common()],
            'errors':rows}
