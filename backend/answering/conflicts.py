"""Yürürlükteki iki belgenin farklı hüküm koyduğu, elle doğrulanmış konular."""

import json
from dataclasses import dataclass
from pathlib import Path

from retrieval.search import Hit, Retriever

from .facts import canonical


@dataclass(frozen=True)
class Side:
    document_id: int
    label: str
    value: str

    @property
    def source(self) -> tuple[int, str]:
        return self.document_id, self.label

    def stated_in(self, text: str) -> bool:
        return canonical(self.value) in canonical(text)


@dataclass(frozen=True)
class Conflict:
    topic: str
    sides: tuple[Side, ...]
    keywords: tuple[tuple[str, ...], ...]
    exclude: tuple[str, ...] = ()

    def is_asked_in(self, question: str) -> bool:
        """Her gruptan en az bir kelime geçmeli, dışlanan kelimelerden hiçbiri geçmemeli."""
        question = canonical(question)
        return all(any(canonical(word) in question for word in group) for group in self.keywords) and not any(
            canonical(word) in question for word in self.exclude
        )

    def passages(self, retriever: Retriever) -> list[Hit] | None:
        """Her tarafın ilgili parçası. Hüküm mevzuatta artık yoksa çelişki de yoktur: None."""
        found = []
        for side in self.sides:
            parts = retriever.article(side.document_id, side.label)
            hit = next((part for part in parts if side.stated_in(part.payload["text"])), None)
            if hit is None:
                return None
            found.append(hit)
        return found


def load_conflicts(path: Path) -> list[Conflict]:
    if not path.exists():
        return []
    return [
        Conflict(
            topic=item["topic"],
            sides=tuple(Side(**side) for side in item["sides"]),
            keywords=tuple(tuple(group) for group in item["keywords"]),
            exclude=tuple(item.get("exclude", ())),
        )
        for item in json.loads(path.read_text(encoding="utf-8"))["conflicts"]
    ]
