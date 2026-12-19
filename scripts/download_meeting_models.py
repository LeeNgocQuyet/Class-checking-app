"""Download and SHA-256 verify offline ONNX checkpoints for ZipEnhancer and Vietnamese/Streaming Zipformer."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = ROOT / 'artifacts' / 'models'


def sha256_file(path: Path) -> str:
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def download_and_manifest(repo_id: str, target_dir: Path, allow_patterns: list[str],
                          expected_sha256: dict[str, str] | None = None) -> dict:
    from huggingface_hub import HfApi, snapshot_download

    target_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = target_dir / 'checkpoint-manifest.json'
    if manifest_path.is_file():
        existing = json.loads(manifest_path.read_text(encoding='utf-8'))
        all_ok = True
        for rel_name, exp_hash in existing.get('files', {}).items():
            fpath = target_dir / rel_name
            if not fpath.is_file() or sha256_file(fpath) != exp_hash:
                all_ok = False
                break
        if all_ok and existing.get('files'):
            print(f'[CACHED & VERIFIED] {repo_id} -> {target_dir}')
            return existing

    api = HfApi()
    info = api.model_info(repo_id)
    revision = info.sha
    print(f'Downloading {repo_id} @ {revision} into {target_dir} ...', flush=True)
    snapshot_download(
        repo_id=repo_id,
        revision=revision,
        local_dir=str(target_dir),
        allow_patterns=allow_patterns,
    )

    files_hash: dict[str, str] = {}
    for p in sorted(target_dir.rglob('*')):
        if not p.is_file():
            continue
        rel = p.relative_to(target_dir).as_posix()
        if rel.startswith('.cache/') or rel == 'checkpoint-manifest.json' or rel == '.gitattributes':
            continue
        digest = sha256_file(p)
        if expected_sha256 and rel in expected_sha256 and digest != expected_sha256[rel]:
            raise ValueError(f'SHA-256 mismatch for {rel}: expected {expected_sha256[rel]}, got {digest}')
        files_hash[rel] = digest

    manifest = {
        'model_id': repo_id,
        'revision': revision,
        'files': files_hash,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f'[VERIFIED] {repo_id} ({len(files_hash)} files)', flush=True)
    return manifest


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    # 1. ZipEnhancer 16kHz Portable ONNX (9.59 MB)
    download_and_manifest(
        repo_id='PatiPix/ZipEnhancer-ONNX',
        target_dir=MODELS_DIR / 'zipenhancer-onnx',
        allow_patterns=['zipenhancer.onnx', 'README.md', 'LICENSE'],
        expected_sha256={
            'zipenhancer.onnx': '4ae0b92cd0d5933dc3f4896cd0ad62132e0249d4b6f4b33d95c7518a364d3c70',
        },
    )

    # 2. Vietnamese Zipformer-30M-RNNT-6000h INT8 ONNX (sherpa-onnx)
    download_and_manifest(
        repo_id='csukuangfj2/sherpa-onnx-zipformer-vi-30M-int8-2026-02-09',
        target_dir=MODELS_DIR / 'zipformer-vi-30m-int8',
        allow_patterns=['*.onnx', 'tokens.txt', 'bpe.model', 'test_wavs/*.wav', 'test_wavs/*.txt', 'README.md'],
    )

    # 3. Streaming Multilingual Zipformer (includes Vietnamese + English, INT8 ONNX)
    download_and_manifest(
        repo_id='csukuangfj/sherpa-onnx-streaming-zipformer-ar_en_id_ja_ru_th_vi_zh-2025-02-10',
        target_dir=MODELS_DIR / 'zipformer-streaming-multilingual',
        allow_patterns=['*int8*.onnx', 'decoder-*.onnx', 'tokens.txt', 'bpe.model', 'README.md'],
    )


if __name__ == '__main__':
    main()
