from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol


class PreprocessingError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class ExtractedUnit:
    raw_text: str
    kind: str = 'text'
    page: int | None = None
    section_path: list[str] = field(default_factory=list)


@dataclass
class ParsedDocument:
    title: str
    units: list[ExtractedUnit]


class DocumentReader(Protocol):
    identity: dict

    def extract(self, source: Path) -> ParsedDocument: ...
    def render_page(self, source: Path, page: int, target: Path) -> None: ...


class PageOcr(Protocol):
    identity: dict

    def extract(self, image: Path) -> str: ...


class MediaChunker(Protocol):
    identity: dict

    def chunks(self, source: Path, output_dir: Path) -> list[Path]: ...
