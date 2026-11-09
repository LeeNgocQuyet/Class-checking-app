from importlib.metadata import version
from pathlib import Path
import re
import shutil
import subprocess
from threading import RLock
import xml.etree.ElementTree as ET

from ...checkpoints import file_digest
from ..domain import ExtractedUnit, ParsedDocument, PreprocessingError


PDFIUM_LOCK = RLock()


class PdfiumReader:
    def __init__(self):
        try:
            import pypdfium2
        except ImportError as exc:
            raise PreprocessingError('DEPENDENCY_MISSING',
                                     'Cài backend/requirements-preprocessing.txt để đọc PDF.') from exc
        self.pdfium = pypdfium2
        self.identity = {'parser': 'pypdfium2', 'version': version('pypdfium2')}

    def extract(self, source: Path) -> ParsedDocument:
        units = []
        # PDFium requires serialization even when threads read different files.
        with PDFIUM_LOCK, self.pdfium.PdfDocument(source) as document:
            for index in range(len(document)):
                page = document[index]
                try:
                    text_page = page.get_textpage()
                    try:
                        units.append(ExtractedUnit(text_page.get_text_range(), page=index + 1))
                    finally:
                        text_page.close()
                finally:
                    page.close()
        return ParsedDocument(source.stem, units)

    def render_page(self, source: Path, page: int, target: Path) -> None:
        with PDFIUM_LOCK, self.pdfium.PdfDocument(source) as document:
            pdf_page = document[page - 1]
            try:
                bitmap = pdf_page.render(scale=200 / 72)
                try:
                    with bitmap.to_pil() as image:
                        image.save(target)
                finally:
                    bitmap.close()
            finally:
                pdf_page.close()


class HtmlReader:
    def __init__(self):
        try:
            import trafilatura
        except ImportError as exc:
            raise PreprocessingError('DEPENDENCY_MISSING',
                                     'Cài backend/requirements-preprocessing.txt để đọc HTML.') from exc
        self.trafilatura = trafilatura
        self.identity = {'parser': 'trafilatura', 'version': version('trafilatura')}

    def extract(self, source: Path) -> ParsedDocument:
        extracted = self.trafilatura.extract(source.read_bytes(), output_format='xml',
                    include_comments=False, include_tables=True, include_formatting=True,
                    include_links=True, deduplicate=False)
        if not extracted:
            raise PreprocessingError('HTML_EMPTY', 'Không trích được nội dung chính từ HTML.')
        root = ET.fromstring(extracted)
        main = root.find('main')
        if main is None:
            raise PreprocessingError('HTML_EMPTY', 'HTML thiếu phần nội dung có thể trích xuất.')
        units = []
        sections = []

        def append_unit(text: str, kind: str) -> None:
            if text.strip():
                units.append(ExtractedUnit(text.strip(), kind=kind,
                             section_path=[title for _, title in sections]))

        append_unit(main.text or '', 'text')
        for element in main:
            kind = element.tag
            if element.tag == 'code' or (element.tag == 'quote' and element.find('code') is not None):
                kind = 'code'
            separator = '' if kind == 'code' else ' '
            text = separator.join(element.itertext()).strip()
            if element.tag == 'table':
                text = '\n'.join('\t'.join(''.join(cell.itertext()) for cell in row)
                                 for row in element if row.tag == 'row')
            if element.tag == 'head':
                level_match = re.search(r'[1-6]', element.get('rend', ''))
                level = int(level_match.group()) if level_match else 1
                sections = [(n, title) for n, title in sections if n < level]
                sections.append((level, text))
            append_unit(text, kind)
            append_unit(element.tail or '', 'text')
        if not units:
            raise PreprocessingError('HTML_EMPTY', 'HTML không có đoạn văn bản sử dụng được.')
        title = next((u.raw_text for u in units if u.kind == 'head'), source.stem)
        return ParsedDocument(root.get('title') or title, units)

    def render_page(self, source: Path, page: int, target: Path) -> None:
        raise PreprocessingError('UNSUPPORTED_RENDER', 'Nhánh OCR hiện nhận trang PDF.')


class TesseractOcr:
    def __init__(self, executable: str | None = None, languages: str = 'vie+eng',
                 data_dir: Path | None = None):
        self.executable = executable or shutil.which('tesseract')
        if not self.executable:
            raise PreprocessingError('OCR_UNAVAILABLE', 'Thiếu Tesseract để OCR trang PDF.')
        self.executable = str(Path(shutil.which(self.executable) or self.executable).resolve())
        if not re.fullmatch(r'[a-z0-9_]+(?:\+[a-z0-9_]+)*', languages):
            raise ValueError('Invalid OCR language codes')
        self.languages = languages
        self.data_dir = data_dir.resolve() if data_dir else None
        result = self._run(['--list-langs'])
        available = set(result.stdout.splitlines())
        if not set(languages.split('+')).issubset(available):
            raise PreprocessingError('OCR_LANGUAGE_MISSING', 'Thiếu gói ngôn ngữ Tesseract đã chọn.')
        if self.data_dir is None:
            location = re.search(r'"([^"]+)"', result.stdout)
            if location is None:
                raise PreprocessingError('OCR_DATA_UNVERIFIED',
                                         'Chưa xác định được checkpoint OCR. Cấu hình --tessdata-dir.')
            self.data_dir = Path(location.group(1)).resolve()
        try:
            traineddata = {language: file_digest(self.data_dir / f'{language}.traineddata')
                           for language in languages.split('+')}
        except OSError as exc:
            raise PreprocessingError('OCR_DATA_UNVERIFIED',
                                     'Không đọc được checkpoint OCR trong thư mục tessdata đã chọn.') from exc
        info = self._run(['--version']).stdout.splitlines()
        self.identity = {'engine': 'tesseract', 'version': info[0] if info else 'unknown',
                         'languages': languages, 'traineddata_sha256': traineddata,
                         'psm': 3, 'dpi': 200}

    def _run(self, arguments: list[str]):
        try:
            command = [self.executable]
            if self.data_dir is not None:
                command.extend(['--tessdata-dir', str(self.data_dir)])
            result = subprocess.run([*command, *arguments], capture_output=True,
                                    text=True, encoding='utf-8', errors='replace', timeout=120,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise PreprocessingError('OCR_FAILED', 'Tesseract không chạy được hoặc hết thời gian.') from exc
        if result.returncode:
            raise PreprocessingError('OCR_FAILED', 'Tesseract xử lý thất bại. Kiểm tra engine và ngôn ngữ.')
        return result

    def extract(self, image: Path) -> str:
        return self._run([str(image), 'stdout', '-l', self.languages, '--psm', '3']).stdout
