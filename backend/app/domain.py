from typing import Literal, Protocol
from pathlib import Path
from pydantic import BaseModel, Field, ConfigDict, model_validator

class Segment(BaseModel):
    id: str
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    text: str

    @model_validator(mode='after')
    def valid_interval(self):
        if self.end < self.start:
            raise ValueError('Thời điểm kết thúc phải sau thời điểm bắt đầu.')
        return self

class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=3, max_length=2000)
    options: list[str] = Field(min_length=4, max_length=4)
    correct_index: int = Field(ge=0, le=3)
    explanation: str = Field(min_length=3, max_length=4000)
    difficulty: Literal['easy', 'medium', 'hard'] = 'medium'
    source_ids: list[str] = Field(min_length=1, max_length=20)

    @model_validator(mode='after')
    def distinct_options(self):
        self.options = [x.strip() for x in self.options]
        if any(not x for x in self.options) or len(set(x.casefold() for x in self.options)) != 4:
            raise ValueError('Cần 4 lựa chọn không trống và khác nhau.')
        return self

class QuestionSet(BaseModel):
    questions: list[Question] = Field(min_length=1, max_length=20)

class QuizEdit(QuestionSet):
    revision: int

class Revision(BaseModel):
    revision: int

class LectureInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    course: str = Field(default='Lập trình web', max_length=200)

class SpeechToTextProvider(Protocol):
    def transcribe(self, path: Path, offset: float) -> list[Segment]: ...

class QuizGenerator(Protocol):
    def generate(self, segments: list[Segment]) -> list[Question]: ...

class QuizGroupGenerator(Protocol):
    def generate_group(self, segments: list[Segment], count: int) -> list[Question]: ...

class LearningPlatformGateway(Protocol):
    def publish(self, quiz: dict) -> str: ...

def validate_sources(questions: list[Question], segments: list[dict]) -> None:
    known = {s['id'] for s in segments}
    if any(not set(q.source_ids).issubset(known) for q in questions):
        raise ValueError('Câu hỏi tham chiếu nguồn không tồn tại trong bài giảng.')
