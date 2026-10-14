"""Resumable media ingestion. Immutable chunks, atomic publication and enqueue."""
import hashlib
import os
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, ConfigDict

from .errors import AppError
from .services import now

CHUNK_SIZE = 1024 * 1024
SESSION_SECONDS = 7 * 24 * 60 * 60
Digest = Annotated[str, Field(pattern=r'^[a-f0-9]{64}$')]


class UploadManifest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')
    title: str = Field(min_length=1, max_length=200)
    course: str = Field(max_length=200)
    source: Literal['upload', 'meeting']
    suffix: Literal['.mp3', '.mp4', '.webm', '.wav', '.m4a']
    size: int = Field(gt=0, le=250 * CHUNK_SIZE, strict=True)
    hashes: list[Digest] = Field(min_length=1, max_length=250)


class UploadService:
    def __init__(self, jobs):
        self.jobs = jobs
        self.repo = jobs.repo
        self.root = jobs.settings.data_dir

    def create(self, manifest: UploadManifest, key: str, owner_id: str | None = None):
        if manifest.size > self.jobs.settings.upload_max_mb * CHUNK_SIZE:
            raise AppError('UPLOAD_TOO_LARGE', 'File vượt giới hạn upload.', status=413)
        if len(manifest.hashes) != (manifest.size + CHUNK_SIZE - 1) // CHUNK_SIZE:
            raise AppError('INVALID_MANIFEST', 'Số phần không khớp kích thước file.', status=422)
        def create():
            return self.repo.save('upload', {
                'id': uuid4().hex, 'manifest': manifest.model_dump(), 'status': 'OPEN',
                'lecture_id': uuid4().hex, 'expires_at': self.repo.clock() + SESSION_SECONDS,
                'owner_id': owner_id,
            })
        session = self.jobs.command(f'upload_session:{owner_id}', key, manifest.model_dump(), 'upload', create)
        return self.status(session['id'])

    def session(self, identifier):
        session = self.repo.get('upload', identifier)
        if session['status'] != 'COMPLETED' and session['expires_at'] <= self.repo.clock():
            raise AppError('UPLOAD_EXPIRED', 'Phiên tải lên đã hết hạn sau 7 ngày. Hãy tải lại.', status=410)
        return session

    def folder(self, session):
        # Use the stored UUID, never an untrusted request path.
        return self.root / 'uploads' / session['id']

    def status(self, identifier, verify=True):
        session = self.session(identifier)
        manifest = session['manifest']
        received = (list(range(len(manifest['hashes']))) if session['status'] == 'COMPLETED' else
                    [i for i, digest in enumerate(manifest['hashes'])
                     if (self.folder(session) / str(i)).is_file()
                     and (not verify or hashlib.sha256((self.folder(session) / str(i)).read_bytes()).hexdigest() == digest)])
        return {'id': session['id'], 'status': session['status'], 'chunk_size': CHUNK_SIZE,
                'received': received, 'expires_at': session['expires_at']}

    def put(self, identifier, index: int, data: bytes):
        session = self.session(identifier)
        manifest = session['manifest']
        if not 0 <= index < len(manifest['hashes']):
            raise AppError('INVALID_CHUNK', 'Chỉ số phần không hợp lệ.', status=422)
        expected = min(CHUNK_SIZE, manifest['size'] - index * CHUNK_SIZE)
        if len(data) != expected or hashlib.sha256(data).hexdigest() != manifest['hashes'][index]:
            raise AppError('CHUNK_MISMATCH', 'Kích thước hoặc checksum phần tải lên không khớp.', status=409)
        if session['status'] == 'COMPLETED':
            return self.status(identifier)
        folder = self.folder(session)
        folder.mkdir(parents=True, exist_ok=True)
        temporary = folder / (uuid4().hex + '.pending')
        try:
            with temporary.open('xb') as output:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
            target = folder / str(index)
            try:
                # Atomic create without replacing a part another request is reading.
                # Temp and destination live on the same local filesystem.
                os.link(temporary, target)
            except FileExistsError:
                if hashlib.sha256(target.read_bytes()).hexdigest() != manifest['hashes'][index]:
                    # Repair a corrupted part; healthy immutable parts are never replaced.
                    temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        return self.status(identifier, verify=False)

    def complete(self, identifier):
        session = self.session(identifier)
        if session['status'] == 'COMPLETED':
            return self.repo.get('lecture', session['lecture_id'])
        manifest = session['manifest']
        folder = self.root / 'media' / session['lecture_id']
        folder.mkdir(parents=True, exist_ok=True)
        temporary = folder / (uuid4().hex + '.pending')
        final = folder / ('original' + manifest['suffix'])
        try:
            # Disk I/O and hashing outside the SQLite write transaction.
            with temporary.open('xb') as output:
                for index, digest in enumerate(manifest['hashes']):
                    part = self.folder(session) / str(index)
                    if not part.is_file():
                        raise AppError('UPLOAD_INCOMPLETE', 'Chưa nhận đủ các phần của file.', status=409)
                    data = part.read_bytes()
                    expected = min(CHUNK_SIZE, manifest['size'] - index * CHUNK_SIZE)
                    if len(data) != expected or hashlib.sha256(data).hexdigest() != digest:
                        raise AppError('CHUNK_MISMATCH', 'Phần đã lưu bị lỗi. Hãy gửi lại phần đó.', status=409)
                    output.write(data)
                output.flush()
                os.fsync(output.fileno())
            with self.repo.transaction():
                session = self.session(identifier)
                if session['status'] == 'COMPLETED':
                    return self.repo.get('lecture', session['lecture_id'])
                # Rename precedes commit. A crash before commit can safely repeat assembly.
                temporary.replace(final)
                lecture = {
                    'id': session['lecture_id'], 'title': manifest['title'], 'course': manifest['course'],
                    'source': 'Google Meet / Chrome' if manifest['source'] == 'meeting' else 'Tải lên',
                    'demo': False, 'status': 'QUEUED', 'progress': 'Đang chờ xử lý',
                    'segments': [], 'created_at': now(), 'error': None, 'media_name': final.name,
                    'owner_id': session.get('owner_id'),
                }
                result = self.jobs.bind('transcribe', lecture)
                session['status'] = 'COMPLETED'
                self.repo.save('upload', session)
                return result
        finally:
            temporary.unlink(missing_ok=True)
