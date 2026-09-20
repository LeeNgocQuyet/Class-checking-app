"""Shared composition root for API and worker; importing this module has no side effects."""
from .config import Settings
from .repositories import Repository
from .infrastructure import MediaProcessor, GroqSpeechToText, GeminiQuizGenerator, HttpDemoPortalGateway
from .checkpoints import CheckpointSpeechToText
from .quiz_planning import BudgetedQuizGenerator
from .services import LectureService, QuizService, DemoPortalService
from .job_service import JobService


def build(settings: Settings):
    repo = Repository(settings.data_dir / 'lectureflow.sqlite')
    stt = CheckpointSpeechToText(GroqSpeechToText(settings), repo,
        {'provider': 'groq', 'model': settings.groq_stt_model, 'prompt_version': 1,
         'processing_version': 'pcm-mono-16k-v1', 'temperature': 0})
    lectures = LectureService(repo, MediaProcessor(), stt, settings)
    quizzes = QuizService(repo, BudgetedQuizGenerator(GeminiQuizGenerator(settings), repo, settings), HttpDemoPortalGateway(settings))
    jobs = JobService(repo, lectures, quizzes, settings)
    return repo, lectures, quizzes, DemoPortalService(repo), jobs
