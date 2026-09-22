import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, Form, Header, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from .domain import LectureInput, QuizEdit, Revision, QuestionSet
from .config import Settings
from .errors import AppError
from .bootstrap import build
from .uploads import UploadService, UploadManifest, CHUNK_SIZE

settings = Settings.load()
DATA = settings.data_dir
repo, lectures, quizzes, portal, jobs = build(settings)
uploads = UploadService(jobs)

@asynccontextmanager
async def lifespan(app: FastAPI):
    jobs.recover_legacy(DATA)
    yield

app = FastAPI(title='LectureFlow API', lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[x.strip() for x in settings.frontend_origins.split(',') if x.strip()], allow_methods=['*'], allow_headers=['*'])

@app.exception_handler(AppError)
async def provider_error(request, exc):
    return JSONResponse(status_code=exc.status, content={'detail': str(exc), 'error': exc.as_dict()})

@app.exception_handler(ValueError)
async def invalid(request, exc):
    error = AppError('WORKFLOW_REJECTED', str(exc), status=409)
    return JSONResponse(status_code=409, content={'detail': str(exc), 'error': error.as_dict()})

@app.exception_handler(KeyError)
async def missing(request, exc):
    error = AppError('NOT_FOUND', 'Không tìm thấy dữ liệu.', status=404)
    return JSONResponse(status_code=404, content={'detail': str(error), 'error': error.as_dict()})

@app.get('/api/health')
def health():
    return {'ok': True, 'groq_configured': bool(settings.groq_api_key.get_secret_value()),
            'gemini_configured': bool(settings.gemini_api_key.get_secret_value()), 'gemini_model': settings.gemini_model,
            'upload_max_mb': settings.upload_max_mb, 'quiz_question_count': settings.quiz_question_count,
            'worker_online': jobs.queue.worker_online(settings.worker_lease_seconds)}

@app.get('/api/lectures')
def list_lectures():
    return repo.list('lecture')

@app.get('/api/lectures/{identifier}')
def get_lecture(identifier: str):
    return repo.get('lecture', identifier)

@app.post('/api/lectures/demo', status_code=202)
def demo(data: LectureInput, idempotency_key: str | None = Header(default=None, min_length=1, max_length=128)):
    return jobs.demo(data.title, data.course, idempotency_key)

@app.post('/api/lectures/upload', status_code=202)
async def upload(title: str = Form(..., min_length=1, max_length=200), course: str = Form('Lập trình web', max_length=200), source: str = Form('upload'), file: UploadFile = File(...)):
    async def content():
        while chunk := await file.read(1024*1024):
            yield chunk
    try:
        lecture = await jobs.upload(DATA, title, course, source, Path(file.filename or '').suffix.lower(), content())
    finally:
        await file.close()
    return lecture

@app.post('/api/uploads', status_code=201)
def create_upload(data: UploadManifest, idempotency_key: str = Header(min_length=1, max_length=128)):
    return uploads.create(data, idempotency_key)

@app.get('/api/uploads/{identifier}')
def upload_status(identifier: str):
    return uploads.status(identifier)

@app.put('/api/uploads/{identifier}/chunks/{index}')
async def upload_chunk(identifier: str, index: int, request: Request):
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > CHUNK_SIZE:
            raise AppError('CHUNK_TOO_LARGE', 'Mỗi phần tối đa 1 MB.', status=413)
        data.extend(chunk)
    return await run_in_threadpool(uploads.put, identifier, index, bytes(data))

@app.post('/api/uploads/{identifier}/complete', status_code=202)
def complete_upload(identifier: str):
    return uploads.complete(identifier)

@app.post('/api/lectures/{identifier}/retry', status_code=202)
def retry(identifier: str, idempotency_key: str | None = Header(default=None, min_length=1, max_length=128)):
    return jobs.retry_lecture(identifier, DATA, idempotency_key)

@app.get('/api/jobs/{identifier}')
def job_status(identifier: str):
    return jobs.job(identifier)

@app.get('/api/lectures/{identifier}/media')
def media(identifier: str):
    return FileResponse(lectures.playback_file(identifier, DATA), media_type='audio/mp4')

@app.get('/api/quizzes')
def list_quizzes():
    return repo.list('quiz')

@app.post('/api/lectures/{identifier}/quiz', status_code=202)
def generate(identifier: str, idempotency_key: str | None = Header(default=None, min_length=1, max_length=128)):
    return jobs.generate(identifier, idempotency_key)

@app.put('/api/quizzes/{identifier}')
def edit(identifier: str, data: QuizEdit):
    return quizzes.edit(identifier, data.questions, data.revision)

@app.post('/api/quizzes/{identifier}/{action}')
def transition(identifier: str, action: str, data: Revision,
               idempotency_key: str | None = Header(default=None, min_length=1, max_length=128)):
    if action == 'publish':
        return JSONResponse(status_code=202, content=jobs.publish(identifier, data.revision, idempotency_key))
    return quizzes.transition(identifier, action, data.revision)

@app.post('/api/demo-portal/quizzes')
def receive(payload: dict, x_portal_token: str = Header('')):
    if not secrets.compare_digest(x_portal_token, settings.portal_token.get_secret_value()):
        raise HTTPException(403, 'Portal token không hợp lệ.')
    for key in ('id','revision','approved_revision','title','questions','status'):
        if key not in payload:
            raise HTTPException(422, 'Thiếu trường dữ liệu portal.')
    QuestionSet.model_validate(payload)
    return portal.receive(payload)

@app.get('/api/demo-portal/quizzes')
def portal_list():
    return repo.list('portal')
