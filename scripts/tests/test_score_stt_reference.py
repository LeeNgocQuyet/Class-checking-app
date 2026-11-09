import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from score_stt_reference import measure, normalize


class ReferenceScoringTest(unittest.TestCase):
    def test_unicode_case_punctuation_whitespace_are_symmetric(self):
        self.assertEqual(normalize('A\u0301, \n B!'), 'á b')
        self.assertEqual(measure('A\u0301, B!', 'á b')['wer'], 0)

    def test_substitution_and_deletion_counts(self):
        result = measure('một hai ba', 'một bốn')
        self.assertEqual((result['substitutions'], result['deletions'], result['insertions']), (1, 1, 0))
        self.assertAlmostEqual(result['wer'], 2/3)

    def test_insertions_may_make_wer_exceed_one(self):
        self.assertEqual(measure('a', 'a b c')['wer'], 2)

    def test_empty_hypothesis_is_all_deletions(self):
        result = measure('một hai', '')
        self.assertEqual(result['deletions'], 2)
        self.assertEqual(result['wer'], 1)

    def test_empty_reference_is_rejected(self):
        with self.assertRaises(ValueError):
            measure(' ! ', 'text')

    def test_math_not_silently_rewritten(self):
        self.assertEqual(normalize('u/v'), 'u v')
        self.assertNotEqual(normalize('u/v'), normalize('u trên vê'))

    def test_cer_counts_normalized_spaces(self):
        self.assertAlmostEqual(measure('a b', 'ab')['cer'], 1/3)


if __name__ == '__main__':
    unittest.main()
