"""Türkçe BM25: sorgu ve belge aynı çözümlemeden geçer, IDF'yi Qdrant hesaplar."""

import re
import unicodedata
import zlib
from collections import Counter
from dataclasses import dataclass

from ingestion.textnorm import turkish_lower

K1 = 1.2
B = 0.75
# Türkçede ekler sona geldiği için sözcüğün ilk harfleri basit bir kök yerine geçer.
# 5, 6 ve 7 denendi; geliştirme sorularında en iyi sonucu 5 verdi (python -m evaluation).
STEM_LENGTH = 5

TOKEN = re.compile(r"\w+(?:[/.]\w+)*")
APOSTROPHE_SUFFIX = re.compile(r"(?<=\w)['’‘`´]\w+")
STOPWORDS = frozenset(
    "ve veya ile bir bu su o da de ki mi mu ne icin gibi olan olarak olup ise ya en cok daha her hangi "
    "nasil nedir midir kac kadar gore ancak ayrica tarafindan uzere".split()
)


@dataclass(frozen=True)
class SparseVector:
    indices: list[int]
    values: list[float]


def analyze(text: str) -> list[str]:
    """Metni arama terimlerine ayırır. "ogrenci" yazan da "öğrenci" geçen maddeyi bulabilir."""
    folded = _fold(turkish_lower(APOSTROPHE_SUFFIX.sub("", text)))
    terms = []
    for token in TOKEN.findall(folded):
        parts = [token] if token[0].isdigit() else re.split(r"[/.]", token)
        terms += [part if part[0].isdigit() else part[:STEM_LENGTH] for part in parts if _is_useful(part)]
    return terms


def _is_useful(token: str) -> bool:
    return bool(token) and token not in STOPWORDS and (len(token) > 1 or token.isdigit())


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.replace("ı", "i"))
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def average_length(texts: list[str]) -> float:
    return sum(len(analyze(text)) for text in texts) / max(1, len(texts))


def document_vector(text: str, avg_length: float) -> SparseVector:
    terms = analyze(text)
    norm = K1 * (1 - B + B * len(terms) / avg_length) if avg_length else K1
    return _vector({term: n * (K1 + 1) / (n + norm) for term, n in Counter(terms).items()})


def query_vector(text: str) -> SparseVector:
    return _vector({term: 1.0 for term in analyze(text)})


def _vector(weights: dict[str, float]) -> SparseVector:
    by_index: dict[int, float] = {}
    for term, weight in weights.items():
        index = zlib.crc32(term.encode())
        by_index[index] = max(weight, by_index.get(index, 0.0))
    return SparseVector(list(by_index), list(by_index.values()))
