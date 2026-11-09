"""Export verified document evidence for a later human review."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))

from app.preprocessing.review import export_document_review


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, help='Preprocessing output containing latest.json')
    parser.add_argument('--output', type=Path, required=True, help='New review output directory')
    args = parser.parse_args(argv)
    try:
        result = export_document_review(args.input, args.output)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'status': 'failed', 'error_code': getattr(exc, 'code', 'REVIEW_FAILED'),
                          'message': str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
