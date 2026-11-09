"""Prepare or validate real audio clips and their human-reference templates."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.preprocessing.pilot import check_pilot, prepare_pilot


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action', required=True)
    prepare = actions.add_parser('prepare')
    prepare.add_argument('input', type=Path)
    prepare.add_argument('--output', type=Path, required=True)
    prepare.add_argument('--starts', type=float, nargs='+', default=[600, 1800, 3600])
    prepare.add_argument('--seconds', type=float, default=60)
    check = actions.add_parser('check')
    check.add_argument('input', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action == 'prepare':
            result = prepare_pilot(args.input, args.output, args.starts, args.seconds)
        else:
            result = check_pilot(args.input)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'status': 'failed', 'error_code': getattr(exc, 'code', 'PILOT_FAILED'),
                          'message': str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
