import json
import os
from pathlib import Path
import shutil
import time
from uuid import uuid4

from ..checkpoints import file_digest, fingerprint
from .domain import PreprocessingError


OUTPUT_KINDS = {'documents', 'media', 'terminology'}


def write_json(path: Path, value) -> None:
    temporary = path.with_name(f'.{uuid4().hex}.pending')
    try:
        temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2,
                                        allow_nan=False) + '\n', encoding='utf-8')
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def copy_input(source: Path, workspace: Path, expected_digest: str) -> Path:
    folder = workspace / 'input'
    folder.mkdir()
    snapshot = folder / source.name
    shutil.copyfile(source, snapshot)
    if file_digest(snapshot) != expected_digest:
        raise PreprocessingError('SOURCE_CHANGED', 'File thay đổi trong lúc chuẩn bị. Hãy chạy lại.')
    return snapshot


def publish_directory(source: Path, target: Path) -> None:
    for attempt in range(4):
        try:
            source.rename(target)
            return
        except PermissionError:
            # Windows scanners can briefly hold a just-written directory.
            if target.exists() or attempt == 3:
                raise
            time.sleep(0.1 * (attempt + 1))


class ResultStore:
    """Publish complete, immutable outputs after processing in a private workspace."""

    def __init__(self, root: Path):
        self.root = root.resolve()
        self.pending = self.root / '.pending'
        self.pending.mkdir(parents=True, exist_ok=True)

    def _load(self, folder: Path, key: str, identity: dict) -> dict:
        try:
            manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
            if (manifest['request_key'] != key or manifest['identity'] != identity
                    or fingerprint(identity) != key):
                raise ValueError('Identity mismatch')
            if manifest['state'] != 'complete' or 'result.json' not in manifest['files']:
                raise ValueError('Incomplete output')
            for name, digest in manifest['files'].items():
                path = folder / name
                if not path.resolve().is_relative_to(folder.resolve()) or path.is_symlink():
                    raise ValueError('Invalid artifact path')
                if file_digest(path) != digest:
                    raise ValueError('Artifact checksum mismatch')
            return json.loads((folder / 'result.json').read_text(encoding='utf-8'))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise PreprocessingError('CACHE_INVALID',
                                     'Kết quả lưu bị thiếu hoặc sai hash. Kiểm tra folder kết quả hoặc chọn output mới.') from exc

    def read(self, kind: str, key: str) -> tuple[Path, dict]:
        if (kind not in OUTPUT_KINDS or not isinstance(key, str)
                or len(key) != 64 or any(c not in '0123456789abcdef' for c in key)):
            raise PreprocessingError('CACHE_INVALID', 'Mã kết quả tiền xử lý không hợp lệ.')
        folder = self.root / kind / key
        try:
            manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
            identity = manifest['identity']
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise PreprocessingError('CACHE_INVALID', 'Không đọc được manifest kết quả tiền xử lý.') from exc
        return folder, self._load(folder, key, identity)

    def _discard_own_workspace(self, workspace: Path) -> None:
        resolved = workspace.resolve()
        if resolved.parent != self.pending.resolve() or workspace.is_symlink():
            raise PreprocessingError('INVALID_WORKSPACE', 'Workspace nằm ngoài thư mục xử lý.')
        shutil.rmtree(resolved)

    def execute(self, kind: str, identity: dict, build) -> dict:
        started = time.perf_counter()
        if kind not in OUTPUT_KINDS:
            raise ValueError('Unknown preprocessing output kind')
        key = fingerprint(identity)
        folder = self.root / kind / key
        if folder.exists():
            result = self._load(folder, key, identity)
            return {'request_key': key, 'output_dir': str(folder), 'cache_hit': True,
                    'elapsed_seconds': time.perf_counter() - started, 'result': result}
        folder.parent.mkdir(parents=True, exist_ok=True)
        workspace = self.pending / uuid4().hex
        workspace.mkdir()
        try:
            result = build(workspace)
            result['build_seconds'] = time.perf_counter() - started
            write_json(workspace / 'result.json', result)
            files = {path.relative_to(workspace).as_posix(): file_digest(path)
                     for path in sorted(workspace.rglob('*')) if path.is_file()}
            write_json(workspace / 'manifest.json', {'state': 'complete', 'request_key': key,
                                                    'identity': identity, 'files': files})
            try:
                publish_directory(workspace, folder)
            except OSError:
                # Another process may have published this same input/configuration.
                if not folder.exists():
                    raise
                result = self._load(folder, key, identity)
                self._discard_own_workspace(workspace)
            return {'request_key': key, 'output_dir': str(folder), 'cache_hit': False,
                    'elapsed_seconds': time.perf_counter() - started, 'result': result}
        except Exception as exc:
            if workspace.exists():
                write_json(workspace / 'failure.json', {'state': 'failed', 'request_key': key,
                           'error_type': type(exc).__name__,
                           'error_code': getattr(exc, 'code', 'PREPROCESSING_FAILED')})
            raise
