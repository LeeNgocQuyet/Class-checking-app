from datetime import datetime, timezone
import hashlib
import ipaddress
import json
from pathlib import Path
import socket
from urllib.parse import urljoin, urlsplit
from uuid import uuid4

import httpx

from ...checkpoints import file_digest, fingerprint
from ..domain import PreprocessingError
from ..storage import write_json


def validate_url(url: str, resolve: bool = False) -> None:
    parsed = urlsplit(url)
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password:
        raise PreprocessingError('INVALID_URL', 'Cần URL HTTP/HTTPS công khai, không chứa tài khoản.')
    if resolve:
        try:
            addresses = socket.getaddrinfo(parsed.hostname, parsed.port or 443, type=socket.SOCK_STREAM)
        except (OSError, ValueError) as exc:
            raise PreprocessingError('WEB_UNAVAILABLE', 'Không phân giải được địa chỉ website.') from exc
        if not addresses or any(not ipaddress.ip_address(address[4][0]).is_global for address in addresses):
            raise PreprocessingError('INVALID_URL', 'URL tài liệu cần trỏ đến website công khai.')


class HttpWebSource:
    def __init__(self, root: Path, max_bytes: int = 20 * 1024 * 1024):
        self.root = root / 'web'
        self.max_bytes = max_bytes

    def load(self, url: str, offline: bool = False) -> tuple[Path, dict]:
        validate_url(url)
        folder = self.root / fingerprint({'url': url})
        folder.mkdir(parents=True, exist_ok=True)
        blobs = self.root / 'blobs'
        blobs.mkdir(exist_ok=True)
        if offline:
            try:
                metadata = json.loads((folder / 'latest.json').read_text(encoding='utf-8'))
                digest = metadata['sha256']
                if len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
                    raise ValueError('Invalid snapshot hash')
                snapshot = blobs / f'{digest}.html'
                if metadata['url'] != url or file_digest(snapshot) != digest:
                    raise ValueError('Invalid snapshot')
                return snapshot, metadata
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise PreprocessingError('OFFLINE_SOURCE_MISSING',
                                         'Thiếu snapshot HTML hợp lệ. Tải URL một lần trước khi chạy offline.') from exc
        try:
            with httpx.Client(timeout=30, follow_redirects=False,
                              headers={'User-Agent': 'KLTN-Document-Processing/1.0'}) as client:
                current = url
                for _ in range(6):
                    validate_url(current, resolve=True)
                    with client.stream('GET', current) as response:
                        if response.is_redirect:
                            current = urljoin(current, response.headers.get('location', ''))
                            continue
                        response.raise_for_status()
                        content_type = response.headers.get('content-type', '').lower()
                        if 'html' not in content_type:
                            raise PreprocessingError('WEB_NOT_HTML', 'URL trả về nội dung ngoài định dạng HTML.')
                        body = bytearray()
                        for chunk in response.iter_bytes():
                            body.extend(chunk)
                            if len(body) > self.max_bytes:
                                raise PreprocessingError('WEB_TOO_LARGE', 'Trang HTML vượt giới hạn tải đã cấu hình.')
                        break
                else:
                    raise PreprocessingError('WEB_REDIRECT_LIMIT', 'Website chuyển hướng quá nhiều lần.')
        except httpx.HTTPError as exc:
            raise PreprocessingError('WEB_UNAVAILABLE',
                                     'Không tải được website. Kiểm tra kết nối, quyền truy cập hoặc dùng snapshot offline.') from exc
        digest = hashlib.sha256(body).hexdigest()
        snapshot = blobs / f'{digest}.html'
        # Atomic replacement also handles two simultaneous downloads of the same page.
        temporary = blobs / f'.{uuid4().hex}.pending'
        try:
            temporary.write_bytes(body)
            temporary.replace(snapshot)
        finally:
            temporary.unlink(missing_ok=True)
        metadata = {'url': url, 'final_url': current, 'sha256': digest,
                    'fetched_at_utc': datetime.now(timezone.utc).isoformat(),
                    'content_type': content_type, 'bytes': len(body)}
        write_json(folder / f'{digest}.json', metadata)
        write_json(folder / 'latest.json', metadata)
        return snapshot, metadata
