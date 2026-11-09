"""Download a pinned public multilingual checkpoint for subsequent offline use."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.checkpoints import file_digest
from app.preprocessing.storage import write_json
from app.terminology.checkpoint import verify_checkpoint


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model-id', default='sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2')
    parser.add_argument('--revision', default='e8f8c211226b894fcb81acc59f3b34ba3efd5f42')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    from huggingface_hub import snapshot_download
    snapshot_download(args.model_id, revision=args.revision, local_dir=args.output,
                      token=False, max_workers=4,
                      allow_patterns=['*.json', '*.txt', '*.model', 'model.safetensors', '1_Pooling/*'],
                      ignore_patterns=['onnx/*', 'openvino/*'])
    files = {path.relative_to(args.output).as_posix(): file_digest(path)
             for path in sorted(args.output.rglob('*')) if path.is_file()
             and '.cache' not in path.relative_to(args.output).parts
             and path.name != 'checkpoint-manifest.json'}
    write_json(args.output / 'checkpoint-manifest.json', {'model_id': args.model_id,
               'revision': args.revision, 'files': files})
    verify_checkpoint(args.output)
    print(json.dumps({'status': 'downloaded_and_verified', 'model_id': args.model_id,
                      'revision': args.revision, 'output': str(args.output.resolve()),
                      'file_count': len(files)}, ensure_ascii=False))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
