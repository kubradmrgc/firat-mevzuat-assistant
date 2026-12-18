"""Yanıtların kalitesini ölçer. Kullanım: python -m evaluation.answers [--split dev|test] [--show]

Soru ve yanıtlar data/reports altına yazılır; modeller bu dosyalardan yan yana karşılaştırılabilir.
Aynı modele aynı istem yeniden gönderilmez (data/answers.sqlite3).
"""

import argparse
import hashlib
import json
import sqlite3
import sys
import time
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from answering.__main__ import format_answer
from answering.answer import Answer, Assistant
from answering.config import AnswerSettings
from answering.conflicts import load_conflicts
from answering.llm import ChatModel, IncompleteReply, ModelError, create_model
from answering.pages import PageFinder
from indexing.embed import EmbeddingError, OllamaEmbedder
from indexing.index import open_client
from ingestion.store import Registry
from retrieval.search import Retriever

from .dataset import Question, load_questions


@dataclass(frozen=True)
class Outcome:
    question: Question
    answer: Answer
    retrieved: bool  # beklenen madde aramada bulundu mu?

    @property
    def cites_expected(self) -> bool:
        return any(self.question.accepts(c.document_id, c.label) for c in self.answer.citations)


class CachedModel:
    def __init__(self, inner: ChatModel, path: Path):
        self.name = inner.name
        self._inner = inner
        self._db = sqlite3.connect(path)
        self._db.execute("CREATE TABLE IF NOT EXISTS replies (key TEXT PRIMARY KEY, reply TEXT)")

    def close(self) -> None:
        self._db.close()

    def complete(self, system: str, user: str, schema: dict) -> dict:
        request = json.dumps([self.name, system, user, schema], ensure_ascii=False)
        key = hashlib.sha256(request.encode()).hexdigest()
        row = self._db.execute("SELECT reply FROM replies WHERE key = ?", (key,)).fetchone()
        if row:
            return json.loads(row[0])
        reply = self._inner.complete(system, user, schema)
        with self._db:
            self._db.execute("INSERT INTO replies VALUES (?, ?)", (key, json.dumps(reply)))
        return reply


def summarize(outcomes: list[Outcome]) -> dict[str, tuple[int, int]]:
    """Ölçüt → (sayı, toplam)."""
    answerable = [o for o in outcomes if o.question.expected]
    outside = [o for o in outcomes if not o.question.expected]
    answered = [o for o in answerable if not o.answer.refused]
    found = [o for o in answerable if o.retrieved]
    return {
        "kapsam dışı soruda doğru ret": (sum(o.answer.refused for o in outside), len(outside)),
        "yanıtlı soruda yanlış ret": (len(answerable) - len(answered), len(answerable)),
        "  bunlardan maddesi aramada bulunanlar": (sum(o.answer.refused for o in found), len(found)),
        "verilen yanıtta beklenen madde kaynak": (sum(o.cites_expected for o in answered), len(answered)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(prog="evaluation.answers", description="Yanıt kalitesini ölçer.")
    parser.add_argument("--split", choices=("dev", "test"), help="varsayılan: ikisi de")
    parser.add_argument("--show", action="store_true", help="bütün yanıtları yazdır")
    parser.add_argument("--output", type=Path, help="varsayılan: data/reports/yanitlar-<sağlayıcı>.jsonl")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

    settings = AnswerSettings()
    questions = [q for q in load_questions() if args.split in (None, q.split)]
    client = open_client(settings)
    registry = Registry(settings.db_path)
    try:
        model = CachedModel(create_model(settings), settings.data_path / "answers.sqlite3")
        embedder = OllamaEmbedder(
            settings.ollama_url,
            settings.embedding_model,
            settings.embedding_timeout_seconds,
            use_gpu=settings.query_embedding_on_gpu,
        )
        retriever = Retriever(client, embedder, settings)
        conflicts = load_conflicts(settings.conflicts_file)
        for conflict in conflicts:
            if conflict.passages(retriever) is None:
                print(
                    f"UYARI: “{conflict.topic}” çelişkisi mevzuatta bulunamadı, config/conflicts.json eski."
                )
        assistant = Assistant(retriever, model, conflicts, PageFinder(registry))
        # Arama önce biter; ekran kartı iki modeli aynı anda taşıyamazsa her soruda değiştirmek gerekmez.
        searches = [(question, retriever.search(question.text)) for question in questions]
        outcomes, started = [], time.perf_counter()
        for number, (question, hits) in enumerate(searches, 1):
            try:
                answer = assistant.answer_from(question.text, hits)
            except IncompleteReply:
                answer = Answer("Model yanıtı tamamlayamadı.", refused=True, reason="yarim_yanit")
            outcomes.append(Outcome(question, answer, any(question.accepts(*hit.source) for hit in hits)))
            print(f"\r{number}/{len(searches)}", end="", file=sys.stderr, flush=True)
        seconds = (time.perf_counter() - started) / len(searches)
        model.close()
    except (EmbeddingError, ModelError) as error:
        print(f"\nHATA: {error}", file=sys.stderr)
        return 1
    finally:
        registry.close()
        client.close()

    print(f"\n== {model.name} ({seconds:.1f} sn/soru, önbellek dâhil)")
    for split in ("dev", "test"):
        part = [o for o in outcomes if o.question.split == split]
        if part:
            print(split)
            for name, (count, total) in summarize(part).items():
                print(f"  {name:42} {count}/{total}  %{100 * count / max(1, total):.0f}")
    print("ret nedenleri:", dict(Counter(o.answer.reason for o in outcomes if o.answer.refused)))
    for o in outcomes:
        wrong = o.answer.refused == bool(o.question.expected)
        if args.show or wrong:
            mark = "✗" if wrong else "•"
            print(f"\n{mark} [{o.question.split}] {o.question.text} ({o.answer.reason or 'yanıt'})")
            if not o.answer.refused:
                print(format_answer(o.answer))
    output = args.output or settings.reports_path / f"yanitlar-{settings.llm_provider}.jsonl"
    _save(outcomes, model.name, output)
    return 0


def _save(outcomes: list[Outcome], model: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [
        {
            "model": model,
            "soru": o.question.text,
            "grup": o.question.split,
            "kapsam_disi": not o.question.expected,
        }
        | {"beklenen": o.question.expected, "beklenen_kaynak_var": o.cites_expected}
        | asdict(o.answer)
        for o in outcomes
    ]
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    print(f"\nBütün yanıtlar: {path}")


if __name__ == "__main__":
    sys.exit(main())
