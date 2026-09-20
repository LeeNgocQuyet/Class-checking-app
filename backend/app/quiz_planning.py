"""Application workflow: bounded grouping, checkpoints, validation and selection."""
import unicodedata
from .config import Settings
from .domain import Segment, Question, QuizGroupGenerator, validate_sources
from .errors import AppError
from .checkpoints import fingerprint
from .quiz_prompt import PROMPT_VERSION, input_estimate
from .repositories import Repository
from .telemetry import event, progress


def normalized(text: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKC', text).casefold() if c.isalnum())


class BudgetedQuizGenerator:
    def __init__(self, provider: QuizGroupGenerator, repo: Repository, settings: Settings):
        self.provider, self.repo, self.settings = provider, repo, settings

    def fits(self, segments: list[Segment]) -> bool:
        return input_estimate(segments, self.settings.quiz_question_count,
                              self.settings.quiz_output_tokens) <= self.settings.quiz_input_tokens

    def groups(self, segments: list[Segment]) -> list[list[Segment]]:
        if not self.fits([]):
            raise AppError('AI_BUDGET_TOO_SMALL', 'Ngân sách token không đủ cho prompt/schema. Tăng QUIZ_INPUT_TOKENS.')
        result, current = [], []
        for segment in segments:
            remaining = segment.text.strip()
            while remaining:
                whole = segment.model_copy(update={'text': remaining})
                if self.fits(current + [whole]):
                    current.append(whole)
                    break
                if current:
                    result.append(current)
                    current = []
                    if len(result) >= self.settings.quiz_max_groups:
                        raise AppError('AI_INPUT_TOO_LARGE', 'Bài giảng vượt số nhóm AI cho phép. Tăng ngân sách hoặc chia bài giảng.')
                    continue
                # Oversized source: retain original source ID/timestamps, split text only.
                lo, hi = 0, len(remaining)
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if self.fits([segment.model_copy(update={'text': remaining[:mid]})]):
                        lo = mid
                    else:
                        hi = mid - 1
                if lo == 0:
                    raise AppError('AI_BUDGET_TOO_SMALL', 'Metadata nguồn vượt ngân sách token.')
                boundary = remaining.rfind(' ', 0, lo + 1)
                cut = boundary if boundary > lo // 2 else lo
                current = [segment.model_copy(update={'text': remaining[:cut]})]
                remaining = remaining[cut:]
                if remaining:
                    result.append(current)
                    current = []
                    if len(result) >= self.settings.quiz_max_groups:
                        raise AppError('AI_INPUT_TOO_LARGE', 'Bài giảng vượt số nhóm AI cho phép. Tăng ngân sách hoặc chia bài giảng.')
        if current:
            result.append(current)
        if not result:
            raise AppError('AI_EMPTY_INPUT', 'Transcript không có nội dung để tạo câu hỏi.')
        return result

    def generate(self, segments: list[Segment]) -> list[Question]:
        groups = self.groups(segments)  # Preflight before making any API request.
        target = self.settings.quiz_question_count
        counts = [1] * len(groups)
        # Distribute remaining questions approximately by content size.
        weights = [sum(len(s.text) for s in group) for group in groups]
        for _ in range(max(0, target - len(groups))):
            index = max(range(len(groups)), key=lambda i: weights[i] / counts[i])
            counts[index] += 1
        all_questions, seen = [], set()
        transcript_key = fingerprint([s.model_dump() for s in segments])
        for index, (group, count) in enumerate(zip(groups, counts)):
            key = fingerprint({'transcript': transcript_key, 'group': [s.model_dump() for s in group],
                'index': index, 'count': count, 'model': self.settings.gemini_model,
                'prompt': PROMPT_VERSION, 'schema_version': 1, 'planner_version': 1,
                'output_tokens': self.settings.quiz_output_tokens})
            progress(f'Tạo câu hỏi: nhóm {index+1}/{len(groups)}')
            cached = self.repo.cached('quiz_group', key)
            questions = ([Question.model_validate(q) for q in cached] if cached is not None
                         else self.provider.generate_group(group, count))
            validate_sources(questions, [s.model_dump() for s in group])
            if len(questions) != count:
                raise AppError('AI_INSUFFICIENT_QUESTIONS', 'AI chưa tạo đủ câu hỏi có căn cứ. Các nhóm đã hoàn thành được giữ lại.')
            unique = []
            local = set()
            for question in questions:
                text = normalized(question.text)
                if text not in seen and text not in local:
                    unique.append(question)
                    local.add(text)
            if len(unique) != count:
                # Invalidate only this conflicting group so manual retry can regenerate it.
                self.repo.uncache('quiz_group', key)
                raise AppError('AI_DUPLICATE_QUESTIONS', 'AI tạo câu hỏi trùng nội dung. Hãy thử lại nhóm chưa đạt.')
            if cached is None:
                self.repo.cache('quiz_group', key, [q.model_dump() for q in questions])
            event('quiz_group', group=index+1, groups=len(groups), cache_hit=cached is not None,
                  input_estimate=input_estimate(group, count, self.settings.quiz_output_tokens),
                  model=self.settings.gemini_model)
            seen.update(local)
            all_questions.extend(unique)
        # When groups exceed requested questions, sample across the whole lecture.
        if len(all_questions) > target:
            indices = ([len(all_questions)//2] if target == 1 else
                       [round(i*(len(all_questions)-1)/(target-1)) for i in range(target)])
            all_questions = [all_questions[i] for i in indices]
        return all_questions
