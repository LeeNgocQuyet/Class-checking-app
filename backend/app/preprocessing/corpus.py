import json
from pathlib import Path

from .domain import PreprocessingError
from .storage import ResultStore


def read_batch(root: Path, name: str | None = None, pointer: str = 'latest.json') -> tuple[str, dict]:
    try:
        if name is None:
            name = json.loads((root / pointer).read_text(encoding='utf-8'))['report']
        if not isinstance(name, str) or Path(name).name != name:
            raise ValueError('Invalid batch filename')
        batch = json.loads((root / name).read_text(encoding='utf-8'))
        if not isinstance(batch['entries'], list):
            raise ValueError('Invalid batch entries')
        return name, batch
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise PreprocessingError('BATCH_INVALID', 'Không đọc được báo cáo batch tiền xử lý.') from exc


def read_document(store: ResultStore, key: str) -> tuple[Path, dict, list[dict]]:
    folder, result = store.read('documents', key)
    try:
        path = folder / result['units_file']
        if not path.resolve().is_relative_to(folder.resolve()):
            raise ValueError('Invalid units path')
        units = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
        identifiers = [unit['id'] for unit in units]
        if len(set(identifiers)) != len(identifiers):
            raise ValueError('Duplicate source units')
        if any(unit['source_id'] != result['source_id'] or not isinstance(unit['text'], str) for unit in units):
            raise ValueError('Unit source mismatch')
        if not set(result['review_unit_ids']).issubset(identifiers):
            raise ValueError('Missing review units')
        return folder, result, units
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise PreprocessingError('DOCUMENT_INVALID', 'Các đơn vị văn bản không khớp nguồn đã lưu.') from exc
