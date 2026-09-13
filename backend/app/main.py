import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, BackgroundTasks, UploadFile, File, Form, Header, HTTPException
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from .domain import LectureInput, QuizEdit, Revision, QuestionSet
from .repositories import Repository
from .infrastructure import MediaProcessor, GroqSpeechToText, GeminiQuizGenerator, HttpDemoPortalGateway
from .services import LectureService, QuizService, DemoPortalService

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')
DATA = ROOT / 'data'
repo = Repository(DATA / 'lectureflow.sqlite')
lectures = LectureService(repo, MediaProcessor(), GroqSpeechToText())
quizzes = QuizService(repo, GeminiQuizGenerator(), HttpDemoPortalGateway())
portal = DemoPortalService(repo)

@asynccontextmanager
async def lifespan(app: FastAPI):
    for lecture in repo.list('lecture'):
        if lecture['status'] in ('QUEUED', 'PROCESSING'):
            lecture.update(status='FAILED', error='Ứng dụng đã khởi động lại. Hãy thử xử lý lại.')
            repo.save('lecture', lecture)
    for quiz in repo.list('quiz'):
        if quiz['status'] in ('GENERATING','PROCESSING_AI'):
            quiz.update(status='GENERATION_FAILED', error='Ứng dụng đã khởi động lại. Hãy tạo lại quiz.')
        if quiz['sync_status'] == 'SYNCING':
            quiz.update(sync_status='FAILED', error='Kết nối bị gián đoạn. Hãy thử xuất bản lại.')
        repo.save('quiz', quiz)
    yield

app = FastAPI(title='LectureFlow API', lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=['http://localhost:3000','http://127.0.0.1:3000'], allow_methods=['*'], allow_headers=['*'])

@app.exception_handler(ValueError)
async def invalid(request, exc):
    return JSONResponse(status_code=409, content={'detail': str(exc)})

@app.exception_handler(KeyError)
async def missing(request, exc):
    return JSONResponse(status_code=404, content={'detail': 'Không tìm thấy dữ liệu.'})

@app.get('/api/health')
def health():
    return {'ok': True, 'groq_configured': bool(os.getenv('GROQ_API_KEY')), 'gemini_configured': bool(os.getenv('GEMINI_API_KEY')), 'gemini_model': os.getenv('GEMINI_MODEL','gemini-2.5-flash')}

@app.get('/api/lectures')
def list_lectures():
    return repo.list('lecture')

@app.get('/api/lectures/{identifier}')
def get_lecture(identifier: str):
    return repo.get('lecture', identifier)

@app.post('/api/lectures/demo')
def demo(data: LectureInput, tasks: BackgroundTasks):
    lecture = lectures.create(data.title, data.course, 'Bài giảng mẫu', True)
    tasks.add_task(lectures.process, lecture['id'], None)
    return lecture

@app.post('/api/lectures/upload')
async def upload(tasks: BackgroundTasks, title: str = Form(..., min_length=1, max_length=200), course: str = Form('Lập trình web', max_length=200), source: str = Form('upload'), file: UploadFile = File(...)):
    async def content():
        while chunk := await file.read(1024*1024):
            yield chunk
    try:
        lecture, path = await lectures.accept_upload(DATA, title, course, source, Path(file.filename or '').suffix.lower(), content())
    finally:
        await file.close()
    tasks.add_task(lectures.process, lecture['id'], path)
    return lecture

@app.post('/api/lectures/{identifier}/retry')
def retry(identifier: str, tasks: BackgroundTasks):
    lecture, path = lectures.retry(identifier, DATA)
    tasks.add_task(lectures.process, identifier, path)
    return lecture

@app.get('/api/lectures/{identifier}/media')
def media(identifier: str):
    lecture = repo.get('lecture', identifier)
    path = DATA / 'media' / lecture['id'] / lecture.get('media_name','missing')
    if not path.is_file():
        raise HTTPException(404, 'Bài mẫu không có file ghi âm.')
    return FileResponse(path)

@app.get('/api/quizzes')
def list_quizzes():
    return repo.list('quiz')

@app.post('/api/lectures/{identifier}/quiz')
def generate(identifier: str, tasks: BackgroundTasks):
    quiz = quizzes.start(identifier)
    if quiz['status'] == 'GENERATING':
        tasks.add_task(quizzes.generate, quiz['id'])
    return quiz

@app.put('/api/quizzes/{identifier}')
def edit(identifier: str, data: QuizEdit):
    return quizzes.edit(identifier, data.questions, data.revision)

@app.post('/api/quizzes/{identifier}/{action}')
def transition(identifier: str, action: str, data: Revision):
    return quizzes.publish(identifier, data.revision) if action == 'publish' else quizzes.transition(identifier, action, data.revision)

@app.post('/api/demo-portal/quizzes')
def receive(payload: dict, x_portal_token: str = Header('')):
    if not secrets.compare_digest(x_portal_token, os.getenv('PORTAL_TOKEN','local-demo-token')):
        raise HTTPException(403, 'Portal token không hợp lệ.')
    for key in ('id','revision','approved_revision','title','questions','status'):
        if key not in payload:
            raise HTTPException(422, 'Thiếu trường dữ liệu portal.')
    QuestionSet.model_validate(payload)
    return portal.receive(payload)

@app.get('/api/demo-portal/quizzes')
def portal_list():
    return repo.list('portal')
