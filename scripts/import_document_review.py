"""Validate and apply human document decisions to a separate immutable revision."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.preprocessing.review_import import import_document_review


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('review', type=Path)
    parser.add_argument('--reviewer', default='')
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args(argv)
    try:
        result = import_document_review(args.input, args.review, args.reviewer, args.check_only)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'status': 'failed', 'error_code': getattr(exc, 'code', 'REVIEW_IMPORT_FAILED'),
                          'message': str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
