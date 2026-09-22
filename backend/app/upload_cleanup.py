"""Offline cleanup: stop API/worker first; preview by default, --apply to remove."""
import argparse
import re
import shutil
from .config import Settings
from .repositories import Repository


def candidates(repo, root):
    """Keep receipts for replay; remove only known completed/expired chunk folders."""
    base = (root / 'uploads').resolve()
    for session in repo.list('upload'):
        if session['status'] != 'COMPLETED' and session['expires_at'] > repo.clock():
            continue
        identifier = session['id']
        if not re.fullmatch(r'[a-f0-9]{32}', identifier):
            continue
        folder = base / identifier
        # Refuse symlinks/junctions escaping the upload root, including corrupt DB IDs.
        if folder.is_dir() and not folder.is_symlink() and folder.resolve().parent == base:
            yield folder


def cleanup(repo, root, apply=False):
    paths = list(candidates(repo, root))
    if apply:
        for folder in paths:
            shutil.rmtree(folder)
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='Delete listed chunks; API/worker must be stopped')
    args = parser.parse_args()
    settings = Settings.load()
    repo = Repository(settings.data_dir / 'lectureflow.sqlite')
    for folder in cleanup(repo, settings.data_dir, args.apply):
        print(('Removed: ' if args.apply else 'Would remove: ') + str(folder))


if __name__ == '__main__':
    main()
