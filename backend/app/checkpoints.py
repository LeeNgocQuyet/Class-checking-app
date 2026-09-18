import hashlib
import json
from pathlib import Path
from .domain import Segment, SpeechToTextProvider
from .repositories import Repository
from .telemetry import event


def fingerprint(value) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def file_digest(path: Path) -> str:
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


class CheckpointSpeechToText:
    """Infrastructure decorator preserving the domain STT interface."""
    def __init__(self, provider: SpeechToTextProvider, repo: Repository, identity: dict):
        self.provider, self.repo, self.identity = provider, repo, identity

    def transcribe(self, path: Path, offset: float) -> list[Segment]:
        key = fingerprint({'audio': file_digest(path), 'offset': offset, 'provider': self.identity})
        cached = self.repo.cached('stt', key)
        if cached is not None:
            event('stt_checkpoint_hit', offset=offset)
            return [Segment.model_validate(s) for s in cached]
        segments = self.provider.transcribe(path, offset)
        self.repo.cache('stt', key, [s.model_dump() for s in segments])
        event('stt_checkpoint_saved', offset=offset, segments=len(segments))
        return segments
