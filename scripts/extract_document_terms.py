"""Compare TF-IDF and pretrained KeyBERT on the same verified document units."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.terminology.infrastructure import KeyBertRanker, TfidfBaseline
from app.terminology.services import TerminologyService


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('--model-dir', type=Path, required=True)
    parser.add_argument('--top-k', type=int, default=150)
    parser.add_argument('--reviewed', action='store_true')
    parser.add_argument('--cpu-threads', type=int, default=4)
    args = parser.parse_args(argv)
    if args.cpu_threads < 1:
        parser.error('--cpu-threads must be positive')
    try:
        import torch
        torch.set_num_threads(args.cpu_threads)
        ranker = KeyBertRanker(args.model_dir)
        service = TerminologyService(args.input, TfidfBaseline(), ranker)
        result = service.extract(args.top_k, args.reviewed)
    except (ValueError, OSError, KeyError, TypeError, ImportError, RuntimeError) as exc:
        print(json.dumps({'status': 'failed', 'error_code': getattr(exc, 'code', 'TERMINOLOGY_FAILED'),
                          'message': str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps({'status': result['result']['status'], 'cache_hit': result['cache_hit'],
                      'output_dir': result['output_dir'], 'candidate_count': result['result']['candidate_count'],
                      'excluded_units': result['result']['excluded_units'],
                      'comparison': result['result']['comparison']}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
