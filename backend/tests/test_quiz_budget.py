import json
import httpx
import pytest
from app.config import Settings
from app.domain import Segment, Question
from app.errors import AppError
from app.repositories import Repository
from app.quiz_planning import BudgetedQuizGenerator
from app.quiz_prompt import input_estimate
from app.infrastructure import GeminiQuizGenerator
from app.ai_http import AIHttp


def segment(identifier='s1', text='Nội dung bài giảng.'):
    return Segment(id=identifier, start=0, end=10, text=text)


def question(source, text='Câu hỏi kiểm thử?'):
    return Question(text=text, options=['A', 'B', 'C', 'D'], correct_index=0,
                    explanation='Giải thích từ transcript.', source_ids=[source])


class Provider:
    def __init__(self):
        self.calls = []
        self.fail_at = None
    def generate_group(self, segments, count):
        self.calls.append((segments, count))
        if self.fail_at == len(self.calls):
            raise AppError('AI_TIMEOUT', 'Test timeout')
        return [question(segments[0].id, f'Câu hỏi nhóm {segments[0].text[:20]} số {i}?') for i in range(count)]


def planner(tmp_path, provider=None, **config):
    return BudgetedQuizGenerator(provider or Provider(), Repository(tmp_path/'test.sqlite'), Settings(**config))


def test_oversized_source_preserves_text_and_original_source_id(tmp_path):
    text = 'Kiến thức tiếng Việt về HTTP. ' * 300
    plan = planner(tmp_path, quiz_input_tokens=4500)
    groups = plan.groups([segment(text=text)])
    assert len(groups) > 1
    assert ''.join(s.text for group in groups for s in group) == text.strip()
    assert all(s.id == 's1' for group in groups for s in group)
    assert all(input_estimate(g, 5, 4096) <= 4500 for g in groups)


def test_preflight_rejects_too_many_groups_without_api_calls(tmp_path):
    plan = planner(tmp_path, quiz_input_tokens=4500, quiz_max_groups=1)
    with pytest.raises(AppError) as error:
        plan.generate([segment(text='Nội dung dài. ' * 1000)])
    assert error.value.code == 'AI_INPUT_TOO_LARGE' and not plan.provider.calls


def test_quiz_retry_reuses_successful_groups_and_invalidates_model(tmp_path):
    provider = Provider()
    provider.fail_at = 2
    plan = planner(tmp_path, provider, quiz_input_tokens=4500)
    segments = [segment(f's{i}', f'Chủ đề {i} ' + 'x '*250) for i in range(5)]
    assert len(plan.groups(segments)) > 1
    with pytest.raises(AppError):
        plan.generate(segments)
    first = provider.calls[0]
    provider.fail_at = None
    result = plan.generate(segments)
    assert len(result) == 5
    assert provider.calls.count(first) == 1
    previous = len(provider.calls)
    plan.generate(segments)
    assert len(provider.calls) == previous
    new_plan = BudgetedQuizGenerator(provider, plan.repo, Settings(quiz_input_tokens=4500, gemini_model='other-model'))
    new_plan.generate(segments)
    assert len(provider.calls) > previous


def test_bad_source_never_cached(tmp_path):
    class Bad:
        def generate_group(self, segments, count):
            return [question('invented', f'Câu hỏi {i}') for i in range(count)]
    plan = planner(tmp_path, Bad())
    with pytest.raises(ValueError):
        plan.generate([segment()])
    with plan.repo.connect() as db:
        assert db.execute('SELECT COUNT(*) FROM ai_cache').fetchone()[0] == 0


def test_duplicate_questions_rejected(tmp_path):
    class Bad:
        def generate_group(self, segments, count):
            return [question('s1', ' Câu hỏi giống nhau?! ') for _ in range(count)]
    with pytest.raises(AppError) as error:
        planner(tmp_path, Bad()).generate([segment()])
    assert error.value.code == 'AI_DUPLICATE_QUESTIONS'


@pytest.mark.parametrize('finish,source,code', [('MAX_TOKENS','s1','AI_OUTPUT_TRUNCATED'),
    ('STOP','wrong','AI_INVALID_RESPONSE'), ('SAFETY','s1','AI_INVALID_RESPONSE')])
def test_gemini_rejects_truncation_and_invalid_sources(finish, source, code):
    settings = Settings(gemini_api_key='test', gemini_min_interval=0)
    def handler(request):
        sent = json.loads(request.content)
        assert sent['generationConfig']['maxOutputTokens'] == settings.quiz_output_tokens
        return httpx.Response(200, json={'candidates':[{'finishReason':finish, 'content':{'parts':[
            {'text':json.dumps({'questions':[question(source).model_dump()]})}]}}]})
    http = AIHttp(settings, 'Gemini', 0, transport=httpx.MockTransport(handler))
    with pytest.raises(AppError) as error:
        GeminiQuizGenerator(settings, http).generate_group([segment()], 1)
    assert error.value.code == code


def test_group_cache_changes_with_output_budget_and_question_count(tmp_path):
    provider = Provider()
    plan = planner(tmp_path, provider)
    plan.generate([segment()])
    for config in ({'quiz_output_tokens': 5000}, {'quiz_question_count': 3}):
        BudgetedQuizGenerator(provider, plan.repo, Settings(**config)).generate([segment()])
    assert len(provider.calls) == 3


def test_quiz_workflow_persists_error_and_recovers_checkpoint(tmp_path):
    from app.services import QuizService
    provider = Provider()
    provider.fail_at = 2
    plan = planner(tmp_path, provider, quiz_input_tokens=4500)
    segments = [segment(f's{i}', f'Chủ đề {i} ' + 'x '*250) for i in range(5)]
    plan.repo.save('lecture', {'id':'real', 'status':'READY', 'demo':False, 'title':'Real',
                             'course':'Web', 'segments':[s.model_dump() for s in segments]})
    service = QuizService(plan.repo, plan, None)
    quiz = service.start('real')
    service.generate(quiz['id'])
    failed = plan.repo.get('quiz', quiz['id'])
    assert failed['status'] == 'GENERATION_FAILED' and failed['error_info']['code'] == 'AI_TIMEOUT'
    assert 'nhóm 2/' in failed['progress']
    provider.fail_at = None
    service.start('real')
    service.generate(quiz['id'])
    result = plan.repo.get('quiz', quiz['id'])
    assert result['status'] == 'DRAFT' and result['error_info'] is None and len(result['questions']) == 5
