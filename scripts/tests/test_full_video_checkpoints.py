import json
from pathlib import Path
import sys
import unittest
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from full_video_checkpoints import ChunkStore, chunk_plan, run_full_chunks


class FullVideoCheckpointTests(unittest.TestCase):
    def setUp(self):
        # Named workspace directory avoids Windows tempfile ACL issues.
        self.root = Path('artifacts/full-video-tests') / uuid4().hex
        self.root.mkdir(parents=True)
        self.identity = {'input': 'test-fixture', 'model': 'fixture', 'revision': '1'}
        self.plans = chunk_plan(125, 1, 60)

    def test_plan_covers_tail_once(self):
        self.assertEqual([(p['start_frame'], p['end_frame']) for p in self.plans],
                         [(0, 60), (60, 120), (120, 125)])
        with self.assertRaises(ValueError):
            chunk_plan(0, 16000, 60)

    def test_failure_keeps_checkpoints_and_resume_skips_completed_calls(self):
        calls = []
        def fixture_read(plan):
            return plan['index'], f'fixture-pcm-{plan["index"]}'
        def fail_second(index):
            calls.append(index)
            if index == 1:
                raise RuntimeError('Explicit unit-test failure')
            return {'text': 'Explicit unit-test fixture', 'inference_seconds': 1}
        store = ChunkStore(self.root, self.identity)
        with self.assertRaises(RuntimeError):
            run_full_chunks(store, self.plans, fixture_read, fail_second)
        failed = json.loads((store.folder/'result.json').read_text())
        self.assertEqual((failed['status'], failed['completed_chunks']), ('failed', 1))
        self.assertTrue((store.folder/'transcript.txt').read_text().startswith('[PARTIAL'))
        def succeed(index):
            calls.append(index)
            return {'text': 'Explicit unit-test fixture', 'inference_seconds': 2}
        result = run_full_chunks(ChunkStore(self.root, self.identity), self.plans,
                                 fixture_read, succeed)
        self.assertEqual(calls, [0, 1, 1, 2])
        self.assertEqual((result['status'], result['cache_hits'], result['new_chunks']), ('completed', 1, 2))
        self.assertIsNone(result['rtf'])
        self.assertEqual(result['inference_seconds_this_attempt'], 4)
        self.assertEqual(result['processed_audio_seconds'], 125)

    def test_changed_model_gets_separate_cache(self):
        first = ChunkStore(self.root, self.identity)
        changed = ChunkStore(self.root, {**self.identity, 'revision': '2'})
        self.assertNotEqual(first.folder, changed.folder)
        with self.assertRaises(ValueError):
            changed.restore(first.folder)

    def test_changed_pcm_or_corrupt_checkpoint_is_rejected(self):
        store = ChunkStore(self.root, self.identity)
        store.save(self.plans[0], 'old-pcm', {'text': '', 'inference_seconds': 1})
        with self.assertRaises(ValueError):
            store.load(self.plans[0], 'new-pcm')
        self.assertTrue(store.load(self.plans[0], 'old-pcm')['empty_output'])
        (store.chunks/'0000.json').write_text('{}')
        with self.assertRaises(ValueError):
            store.load(self.plans[0], 'old-pcm')

    def test_no_fake_transcript_for_invalid_provider_response(self):
        store = ChunkStore(self.root, self.identity)
        for output in [{'text': None, 'inference_seconds': 1},
                       {'text': 'fixture', 'inference_seconds': float('nan')}]:
            with self.assertRaises(ValueError):
                store.save(self.plans[0], 'pcm', output)
        self.assertFalse((store.chunks/'0000.json').exists())


if __name__ == '__main__':
    unittest.main()
