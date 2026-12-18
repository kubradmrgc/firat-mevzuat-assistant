from dataclasses import dataclass

from retrieval.search import Hit

from .dataset import Question


@dataclass(frozen=True)
class Result:
    question: Question
    hits: list[Hit]

    @property
    def rank(self) -> int | None:
        """Beklenen maddenin sırası. Aynı maddenin parçaları ayrı ayrı sayılır."""
        for position, hit in enumerate(self.hits, 1):
            if self.question.accepts(*hit.source):
                return position
        return None

    @property
    def top_similarity(self) -> float:
        return max((hit.similarity or 0.0 for hit in self.hits), default=0.0)


def recall_at(results: list[Result], k: int) -> float:
    answerable = [result for result in results if result.question.expected]
    return sum(1 for r in answerable if r.rank and r.rank <= k) / max(1, len(answerable))


def mean_reciprocal_rank(results: list[Result]) -> float:
    answerable = [result for result in results if result.question.expected]
    return sum(1 / r.rank for r in answerable if r.rank) / max(1, len(answerable))


def gate_rates(results: list[Result], threshold: float) -> tuple[float, float]:
    """(yanlışlıkla reddedilen yanıtlı soru oranı, doğru reddedilen yanıtsız soru oranı)"""
    answerable = [r for r in results if r.question.expected]
    unanswerable = [r for r in results if not r.question.expected]
    wrong = sum(r.top_similarity < threshold for r in answerable) / max(1, len(answerable))
    right = sum(r.top_similarity < threshold for r in unanswerable) / max(1, len(unanswerable))
    return wrong, right
