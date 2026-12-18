"""Anlam ve sözcük aramasını birleştirir (Reciprocal Rank Fusion)."""

from collections import Counter, defaultdict
from dataclasses import dataclass

from qdrant_client import QdrantClient, models

from indexing import sparse
from indexing.embed import Embedder

from .config import SearchSettings

# Büyük değer, iki listede de yer alan sonuçları tek listede birinci olana göre öne çıkarır.
RRF_K = 60


@dataclass(frozen=True)
class Hit:
    chunk_id: str
    score: float  # birleşik sıra puanı; yalnızca aynı sorgu içinde karşılaştırılabilir
    similarity: float | None  # kosinüs benzerliği; anlam aramasında çıkmadıysa boş
    bm25: float | None
    payload: dict

    @property
    def source(self) -> tuple[int, str]:
        return self.payload["document_id"], self.payload["label"]


class Retriever:
    """`embedder` verilmezse yalnızca sözcük araması yapar."""

    def __init__(
        self,
        client: QdrantClient,
        embedder: Embedder | None,
        settings: SearchSettings,
    ):
        self._client = client
        self._embedder = embedder
        self._alias = settings.qdrant_alias
        self._candidates = settings.search_candidates
        self._limit = settings.search_limit
        self._min_similarity = settings.min_similarity
        self._max_per_article = settings.max_chunks_per_article
        self._weights = {"dense": settings.dense_weight, "bm25": settings.bm25_weight}

    def is_related(self, hits: list[Hit]) -> bool:
        """Soru mevzuatla ilgili görünüyor mu? Yalnızca bariz ilgisiz soruları eler.

        İlgili görünen ama mevzuatta yanıtı bulunmayan soruları bu eşik ayıramaz; o karar
        yanıt üretimi aşamasında verilir.
        """
        return max((hit.similarity or 0.0 for hit in hits), default=0.0) >= self._min_similarity

    def search(self, question: str, limit: int | None = None) -> list[Hit]:
        question = " ".join(question.split())
        if not question:
            return []
        rankings = {}
        if self._embedder and self._weights["dense"]:
            rankings["dense"] = self._query("dense", self._embedder.embed([question])[0])
        terms = sparse.query_vector(question)
        if terms.indices and self._weights["bm25"]:
            vector = models.SparseVector(indices=terms.indices, values=terms.values)
            rankings["bm25"] = self._query("bm25", vector)
        return self._spread(self._fuse(rankings))[: limit or self._limit]

    def article(self, document_id: int, label: str) -> list[Hit]:
        """Bir maddenin bütün parçalarını belge sırasıyla getirir."""
        wanted = models.Filter(
            must=[
                models.FieldCondition(key="document_id", match=models.MatchValue(value=document_id)),
                models.FieldCondition(key="label", match=models.MatchValue(value=label)),
            ]
        )
        points, _ = self._client.scroll(self._alias, scroll_filter=wanted, limit=100, with_payload=True)
        hits = [Hit(str(point.id), 0.0, None, None, point.payload) for point in points]
        return sorted(hits, key=lambda hit: hit.payload["ordinal"])

    def _spread(self, hits: list[Hit]) -> list[Hit]:
        """Parçalara bölünmüş tek bir uzun maddenin bütün sonuçları doldurmasını önler."""
        seen: Counter = Counter()
        kept = []
        for hit in hits:
            seen[hit.source] += 1
            if not hit.payload["label"] or seen[hit.source] <= self._max_per_article:
                kept.append(hit)
        return kept

    def _query(self, using: str, query) -> list[models.ScoredPoint]:
        response = self._client.query_points(
            self._alias, query=query, using=using, limit=self._candidates, with_payload=True
        )
        return [point for point in response.points if point.score > 0]

    def _fuse(self, rankings: dict[str, list[models.ScoredPoint]]) -> list[Hit]:
        fused: dict[str, float] = defaultdict(float)
        scores: dict[str, dict[str, float]] = defaultdict(dict)
        payloads = {}
        for name, points in rankings.items():
            for rank, point in enumerate(points, 1):
                fused[point.id] += self._weights[name] / (RRF_K + rank)
                scores[point.id][name] = point.score
                payloads[point.id] = point.payload
        ordered = sorted(fused, key=lambda point_id: (-fused[point_id], str(point_id)))
        return [
            Hit(str(i), fused[i], scores[i].get("dense"), scores[i].get("bm25"), payloads[i]) for i in ordered
        ]
