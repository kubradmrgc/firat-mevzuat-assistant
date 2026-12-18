"""Kullanım: python -m evaluation [--mode hibrit|anlam|sozcuk] [--misses]"""

import argparse
import sys
import time

from indexing.embed import EmbeddingError, OllamaEmbedder
from indexing.index import load_chunks, open_client
from ingestion.store import Registry
from retrieval.config import SearchSettings
from retrieval.search import Retriever

from .dataset import check_answer_key, load_questions
from .metrics import Result, gate_rates, mean_reciprocal_rank, recall_at

MODES = {"hibrit": {}, "anlam": {"bm25_weight": 0.0}, "sozcuk": {"dense_weight": 0.0}}
THRESHOLD_STEPS = (-0.05, 0.0, 0.05, 0.10)


def main() -> int:
    parser = argparse.ArgumentParser(prog="evaluation", description="Arama kalitesini ölçer.")
    parser.add_argument("--mode", choices=MODES, action="append", help="varsayılan: hepsi")
    parser.add_argument("--misses", action="store_true", help="bulunamayan soruları listele")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

    settings = SearchSettings()
    questions = load_questions()
    registry = Registry(settings.db_path)
    problems = check_answer_key(questions, [chunk for chunk, _ in load_chunks(registry)])
    registry.close()
    if problems:
        print("Cevap anahtarı mevzuatla uyuşmuyor:", *problems, sep="\n  ", file=sys.stderr)
        return 1

    modes = args.mode or list(MODES)
    client = open_client(settings)
    try:
        embedder = None
        if modes != ["sozcuk"]:
            embedder = OllamaEmbedder(
                settings.ollama_url, settings.embedding_model, settings.embedding_timeout_seconds
            )
        for mode in modes:
            mode_settings = settings.model_copy(update=MODES[mode])
            _report(mode, Retriever(client, embedder, mode_settings), questions, mode_settings, args.misses)
    except EmbeddingError as error:
        print(f"HATA: {error}", file=sys.stderr)
        return 1
    finally:
        client.close()
    return 0


def _report(mode: str, retriever: Retriever, questions, settings: SearchSettings, show_misses: bool) -> None:
    started = time.perf_counter()
    results = [Result(question, retriever.search(question.text)) for question in questions]
    seconds = (time.perf_counter() - started) / len(questions)
    print(f"\n== {mode} ({seconds:.2f} sn/soru)")
    for split in ("dev", "test"):
        part = [result for result in results if result.question.split == split]
        count = sum(bool(result.question.expected) for result in part)
        rates = "  ".join(
            f"ilk {k}: %{recall_at(part, k) * 100:.0f}" for k in (1, 3, 5, settings.search_limit)
        )
        print(f"{split:5} {count} yanıtlı soru  {rates}  MRR: {mean_reciprocal_rank(part):.2f}")
    if mode != "sozcuk":
        for threshold in (settings.min_similarity + step for step in THRESHOLD_STEPS):
            rates = [
                gate_rates([r for r in results if r.question.split == s], threshold) for s in ("dev", "test")
            ]
            cells = "  ".join(
                f"{split}: yanlış ret %{wrong * 100:.0f}, doğru ret %{right * 100:.0f}"
                for split, (wrong, right) in zip(("dev", "test"), rates, strict=True)
            )
            print(f"eşik {threshold:.2f}  {cells}")
    if show_misses:
        for result in results:
            if result.question.expected and not result.rank:
                found = ", ".join(
                    f"{doc} {label}".strip() for doc, label in (h.source for h in result.hits[:4])
                )
                print(f"  ✗ [{result.question.split}] {result.question.text} → {found}")


if __name__ == "__main__":
    sys.exit(main())
