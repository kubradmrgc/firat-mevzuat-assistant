from dataclasses import dataclass
from pathlib import Path

QUESTIONS_PATH = Path(__file__).with_name("questions.txt")
ANY_LABEL = "*"


@dataclass(frozen=True)
class Question:
    text: str
    expected: tuple[tuple[int, str], ...]  # boşsa mevzuatta yanıtı yok
    evidence: str
    split: str  # ayar kararları yalnızca "dev" ile verilir, "test" sonucu raporlanır

    def accepts(self, document_id: int, label: str) -> bool:
        return any(doc == document_id and name in (ANY_LABEL, label) for doc, name in self.expected)


def load_questions(path: Path = QUESTIONS_PATH) -> list[Question]:
    questions = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        parts = [part.strip() for part in line.split("|")]
        if len(parts) != 3:
            raise ValueError(f"{path.name}:{number}: üç alan bekleniyordu")
        text, expected, evidence = parts
        sources = []
        for item in expected.split(",") if expected != "-" else []:
            document_id, label = item.strip().split(":")
            sources.append((int(document_id), label))
        split = "dev" if len(questions) % 2 == 0 else "test"
        questions.append(Question(text, tuple(sources), evidence, split))
    return questions


def check_answer_key(questions: list[Question], chunks) -> list[str]:
    """Mevzuat değişince bozulan soruları bulur: madde duruyor mu, kanıt ifadesi geçiyor mu?"""
    texts: dict[tuple[int, str], str] = {}
    for chunk in chunks:
        for label in (chunk.label, ANY_LABEL):
            key = (chunk.document_id, label)
            texts[key] = f"{texts.get(key, '')} {' '.join(chunk.text.split())}"
    problems = []
    for question in questions:
        missing = [source for source in question.expected if source not in texts]
        problems += [f"{question.text} → {doc}, {label} bulunamadı" for doc, label in missing]
        found = [texts[source].lower() for source in question.expected if source in texts]
        if question.evidence and not any(question.evidence.lower() in text for text in found):
            problems.append(f"{question.text} → “{question.evidence}” ifadesi bulunamadı")
    return problems
