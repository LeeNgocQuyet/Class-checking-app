from pathlib import Path
import sys
import unittest
import json
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from stt_error_features import analyze,character_distance,pair_features,without_tone
from analyze_stt_errors import main as export_main


class ErrorFeatureTests(unittest.TestCase):
    def test_distance_handles_empty_and_nonempty_strings(self):
        self.assertEqual(character_distance('','abc'),3)
        self.assertEqual(character_distance('abc',''),3)
        self.assertEqual(character_distance('abc','adc'),1)

    def test_unicode_normalization_does_not_create_a_false_error(self):
        report=analyze('mũ','mu\u0303','explicit-unit-fixture')
        self.assertEqual(report['errors'],[])

    def test_same_tone_is_not_equal_text_or_phonetic_confidence(self):
        # User-reported example is a test fixture, never a replacement rule.
        features=pair_features('vũ','mũ')
        self.assertTrue(features['same_tone_pattern'])
        self.assertEqual(features['character_edit_distance'],1)
        self.assertIn('not phoneme',features['feature_scope'])

    def test_removing_tone_preserves_vowel_shape(self):
        self.assertEqual(without_tone('mũ'), 'mu')
        self.assertEqual(without_tone('mứ'), 'mư')
        self.assertEqual(without_tone('mất'), 'mât')

    def test_error_cause_stays_unreviewed_and_text_is_not_rewritten(self):
        report=analyze('một hai','một ba','explicit-unit-fixture')
        self.assertEqual(report['substitutions'],1)
        row=report['errors'][0]
        self.assertEqual((row['reference_text'],row['observed_text']),('hai','ba'))
        self.assertIsNone(row['cause_label'])
        self.assertIsNone(row['asr_confidence'])
        self.assertFalse(row['audio_reviewed'])
        self.assertFalse(report['rewritten_transcript_created'])

    def test_insertions_and_deletions_keep_empty_spans(self):
        deletion=analyze('một hai','một','fixture')['errors'][0]
        insertion=analyze('một','một hai','fixture')['errors'][0]
        self.assertEqual((deletion['alignment_type'],deletion['observed_text']),('delete',''))
        self.assertEqual((insertion['alignment_type'],insertion['reference_text']),('insert',''))

    def test_context_and_ids_are_stable(self):
        first=analyze('một hai ba','một bốn ba','fixture',context_tokens=1)
        second=analyze('một hai ba','một bốn ba','fixture',context_tokens=1)
        row=first['errors'][0]
        self.assertEqual(row['hypothesis_context'],{'left':['một'],'right':['ba']})
        self.assertEqual(row['error_id'],second['errors'][0]['error_id'])
        with self.assertRaises(ValueError):analyze('','text','fixture')

    def test_existing_human_review_is_not_overwritten(self):
        root=Path('artifacts/error-feature-tests')/uuid4().hex
        root.mkdir(parents=True)
        report={'audio_seconds':1,'input_sha256':'explicit-unit-fixture',
            'prepared_audio_sha256':'explicit-unit-fixture',
            'variants':[{'name':'fixture','status':'succeeded','model':'fixture',
                'model_revision':'fixture','scores':{'spoken_confirmed':{
                    'reference_normalized':'một hai','hypothesis_normalized':'một ba','wer':0.5}}}]}
        scores=root/'scores.json';scores.write_text(json.dumps(report),encoding='utf-8')
        output=root/'review';output.mkdir()
        review=output/'review.csv';review.write_text('existing human annotation',encoding='utf-8')
        with patch('sys.argv',['analyze_stt_errors.py',str(scores),'--variant','fixture','--output-dir',str(output)]):
            with self.assertRaises(ValueError):export_main()
        self.assertEqual(review.read_text(encoding='utf-8'),'existing human annotation')
        self.assertFalse((output/'error_analysis.json').exists())


if __name__=='__main__':
    unittest.main()
