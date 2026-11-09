from dataclasses import dataclass
from typing import Protocol


@dataclass
class CandidateScores:
    term: str
    unit_scores: dict[int, float]


class KeywordRanker(Protocol):
    identity: dict

    def rank(self, texts: list[str], candidates: list[str]) -> tuple[list[CandidateScores], dict]: ...
