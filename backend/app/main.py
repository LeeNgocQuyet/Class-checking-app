import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, Form, Header, HTTPException, Request, Response, Depends, Cookie
from starlette.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from .domain import LectureInput, QuizEdit, Revision, QuestionSet
from pydantic import BaseModel, Field
from .auth import AuthService, COOKIE_NAME, SESSION_SECONDS
from .config import Settings, is_local_host
from .errors import AppError
from .bootstrap import build
from .uploads import UploadService, UploadManifest, CHUNK_SIZE

settings = Settings.load()
DATA = settings.data_dir
repo, lectures, quizzes, portal, jobs = build(settings)
uploads = UploadService(jobs)


class LoginInput(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


def current_user(lectureflow_session: str | None = Cookie(default=None, alias=COOKIE_NAME)):
    return AuthService(repo).session(lectureflow_session)[0]


def write_user(lectureflow_session: str | None = Cookie(default=None, alias=COOKIE_NAME),
               x_csrf_token: str | None = Header(default=None)):
    return AuthService(repo).require_csrf(lectureflow_session, x_csrf_token)


@asynccontextmanager
async def lifespan(app: FastAPI):
    jobs.recover_legacy(DATA)
    yield

app = FastAPI(title='LectureFlow API', lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[x.strip() for x in settings.frontend_origins.split(',') if x.strip()], allow_methods=['*'], allow_headers=['*'])


class PublicAccessGuard:
    def __init__(self, wrapped):
        self.wrapped = wrapped

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'http':
            request = Request(scope)
            # ASGI's server address catches a directly exposed API even with a forged Host.
            # The Host check also catches ordinary reverse-proxy setups.
            server = scope.get('server')
            bound_host = server[0] if server else None
            request_host = request.url.hostname
            external = any(host and host != 'testserver' and not is_local_host(host)
                           for host in (bound_host, request_host))
            if external:
                try:
                    settings.require_public_security()
                except ValueError:
                    await JSONResponse(status_code=503, content={
                        'detail': 'Public access is not safely configured.'})(scope, receive, send)
                    return
                if request.url.scheme != 'https':
                    await JSONResponse(status_code=403, content={
                        'detail': 'HTTPS is required for public access.'})(scope, receive, send)
                    return
        await self.wrapped(scope, receive, send)


app.add_middleware(PublicAccessGuard)


@app.post('/api/auth/login')
def login(data: LoginInput, response: Response, request: Request):
    origin = request.headers.get('origin')
    allowed = {x.strip() for x in settings.frontend_origins.split(',') if x.strip()}
    if origin and origin not in allowed:
        raise AppError('ORIGIN_REJECTED', 'Nguồn đăng nhập không được phép.', status=403)
    user, token, csrf = AuthService(repo).login(data.email, data.password)
    response.set_cookie(COOKIE_NAME, token, max_age=SESSION_SECONDS, httponly=True,
                        secure=settings.session_cookie_secure, samesite='lax', path='/api')
    return {'user': user, 'csrf_token': csrf}


@app.get('/api/auth/me')
def me(lectureflow_session: str | None = Cookie(default=None, alias=COOKIE_NAME)):
    user, csrf = AuthService(repo).session(lectureflow_session)
    return {'user': user, 'csrf_token': csrf}


@app.post('/api/auth/logout')
def logout(response: Response, user: dict = Depends(write_user),
           lectureflow_session: str | None = Cookie(default=None, alias=COOKIE_NAME)):
    AuthService(repo).logout(lectureflow_session)
    response.delete_cookie(COOKIE_NAME, path='/api')
    return {'ok': True}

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
def list_lectures(user: dict = Depends(current_user)):
    return AuthService(repo).visible(user, 'lecture')

@app.get('/api/lectures/{identifier}')
def get_lecture(identifier: str, user: dict = Depends(current_user)):
    return AuthService(repo).require(user, 'lecture', identifier)

@app.post('/api/lectures/demo', status_code=202)
def demo(data: LectureInput, idempotency_key: str | None = Header(default=None, min_length=1, max_length=128),
         user: dict = Depends(write_user)):
    return jobs.demo(data.title, data.course, idempotency_key, user['id'])

@app.post('/api/lectures/upload', status_code=202)
async def upload(title: str = Form(..., min_length=1, max_length=200), course: str = Form('Lập trình web', max_length=200), source: str = Form('upload'), file: UploadFile = File(...), user: dict = Depends(write_user)):
    async def content():
        while chunk := await file.read(1024*1024):
            yield chunk
    try:
        lecture = await jobs.upload(DATA, title, course, source, Path(file.filename or '').suffix.lower(), content(), user['id'])
    finally:
        await file.close()
    return lecture

@app.post('/api/uploads', status_code=201)
def create_upload(data: UploadManifest, idempotency_key: str = Header(min_length=1, max_length=128),
                  user: dict = Depends(write_user)):
    return uploads.create(data, idempotency_key, user['id'])

@app.get('/api/uploads/{identifier}')
def upload_status(identifier: str, user: dict = Depends(current_user)):
    AuthService(repo).require(user, 'upload', identifier)
    return uploads.status(identifier)

@app.put('/api/uploads/{identifier}/chunks/{index}')
async def upload_chunk(identifier: str, index: int, request: Request, user: dict = Depends(write_user)):
    AuthService(repo).require(user, 'upload', identifier)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > CHUNK_SIZE:
            raise AppError('CHUNK_TOO_LARGE', 'Mỗi phần tối đa 1 MB.', status=413)
        data.extend(chunk)
    return await run_in_threadpool(uploads.put, identifier, index, bytes(data))

@app.post('/api/uploads/{identifier}/complete', status_code=202)
def complete_upload(identifier: str, user: dict = Depends(write_user)):
    AuthService(repo).require(user, 'upload', identifier)
    return uploads.complete(identifier)

@app.post('/api/lectures/{identifier}/retry', status_code=202)
def retry(identifier: str, idempotency_key: str | None = Header(default=None, min_length=1, max_length=128),
          user: dict = Depends(write_user)):
    AuthService(repo).require(user, 'lecture', identifier)
    return jobs.retry_lecture(identifier, DATA, idempotency_key, user['id'])

@app.get('/api/jobs/{identifier}')
def job_status(identifier: str, user: dict = Depends(current_user)):
    AuthService(repo).require(user, 'job', identifier)
    return jobs.job(identifier)

@app.get('/api/lectures/{identifier}/media')
def media(identifier: str, user: dict = Depends(current_user)):
    AuthService(repo).require(user, 'lecture', identifier)
    return FileResponse(lectures.playback_file(identifier, DATA), media_type='audio/mp4')

@app.get('/api/quizzes')
def list_quizzes(user: dict = Depends(current_user)):
    return AuthService(repo).visible(user, 'quiz')

@app.post('/api/lectures/{identifier}/quiz', status_code=202)
def generate(identifier: str, idempotency_key: str | None = Header(default=None, min_length=1, max_length=128),
             user: dict = Depends(write_user)):
    AuthService(repo).require(user, 'lecture', identifier)
    return jobs.generate(identifier, idempotency_key, user['id'])

@app.put('/api/quizzes/{identifier}')
def edit(identifier: str, data: QuizEdit, user: dict = Depends(write_user)):
    AuthService(repo).require(user, 'quiz', identifier)
    return quizzes.edit(identifier, data.questions, data.revision)

@app.post('/api/quizzes/{identifier}/{action}')
def transition(identifier: str, action: str, data: Revision,
               idempotency_key: str | None = Header(default=None, min_length=1, max_length=128),
               user: dict = Depends(write_user)):
    AuthService(repo).require(user, 'quiz', identifier)
    if action == 'publish':
        return JSONResponse(status_code=202, content=jobs.publish(identifier, data.revision, idempotency_key, user['id']))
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
def portal_list(user: dict = Depends(current_user)):
    return AuthService(repo).visible(user, 'portal')
