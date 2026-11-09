import json
from pathlib import Path

from ..checkpoints import file_digest
from ..preprocessing.domain import PreprocessingError


def verify_checkpoint(root: Path) -> dict:
    try:
        manifest = json.loads((root / 'checkpoint-manifest.json').read_text(encoding='utf-8'))
        if 'model.safetensors' not in manifest['files']:
            raise ValueError('Missing model weights')
        for name, digest in manifest['files'].items():
            path = root / name
            if not path.resolve().is_relative_to(root.resolve()) or path.is_symlink():
                raise ValueError('Invalid checkpoint path')
            if file_digest(path) != digest:
                raise ValueError('Checkpoint checksum mismatch')
        return manifest
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise PreprocessingError('EMBEDDING_CHECKPOINT_INVALID', 'Checkpoint embeddings thiếu hoặc sai hash.') from exc
