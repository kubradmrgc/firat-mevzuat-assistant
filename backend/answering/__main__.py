"""Kullanım: python -m answering "soru" """

import argparse
import sys

from indexing.embed import EmbeddingError

from .answer import Answer
from .config import AnswerSettings
from .llm import ModelError
from .runtime import Runtime


def main() -> int:
    parser = argparse.ArgumentParser(prog="answering", description="Mevzuata dayalı, kaynaklı yanıt verir.")
    parser.add_argument("questions", nargs="+", metavar="soru")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

    try:
        runtime = Runtime(AnswerSettings())
    except (EmbeddingError, ModelError) as error:
        print(f"HATA: {error}", file=sys.stderr)
        return 1
    try:
        for question in args.questions:
            print(f"\nSORU: {question}\n{format_answer(runtime.assistant.ask(question))}")
    except (EmbeddingError, ModelError) as error:
        print(f"HATA: {error}", file=sys.stderr)
        return 1
    finally:
        runtime.close()
    return 0


def format_answer(answer: Answer) -> str:
    lines = [answer.text]
    for c in answer.citations:
        place = ", ".join(filter(None, (c.label, f"s. {c.page}")))
        lines += [f"\n  [{c.number}] {c.title}", f"      {place}", f"      “{c.quote}”", f"      {c.url}"]
        if c.ocr:
            lines.append("      Taranmış sayfadan okundu; PDF'ten doğrulayın.")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
