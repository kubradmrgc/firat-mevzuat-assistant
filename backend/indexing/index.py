"""Parçaları Qdrant'a yazar.

Her içerik kendi koleksiyonuna yazılır ve ancak eksiksizse takma ad ona çevrilir; indeksleme
yarıda kalırsa arama eski indeksle sürer.
"""

import hashlib
import logging
from collections import Counter
from dataclasses import asdict, dataclass

from qdrant_client import QdrantClient, models

from ingestion.report import read_unconfirmed
from ingestion.store import Registry

from . import sparse
from .chunk import CHUNKER_VERSION, Chunk, chunk_document
from .config import IndexSettings
from .embed import Embedder

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1
UPLOAD_BATCH = 128


class IndexingError(RuntimeError):
    pass


@dataclass(frozen=True)
class IndexSummary:
    collection: str
    documents: int
    chunks: int
    kinds: dict[str, int]
    rebuilt: bool


def open_client(settings: IndexSettings) -> QdrantClient:
    if settings.qdrant_url:
        return QdrantClient(url=settings.qdrant_url, timeout=60)
    settings.qdrant_path.mkdir(parents=True, exist_ok=True)
    return QdrantClient(path=str(settings.qdrant_path))


def load_chunks(registry: Registry, unconfirmed: set[int] = frozenset()) -> list[tuple[Chunk, dict]]:
    """Aramaya açık belgelerin parçalarını, gösterimde kullanılacak belge bilgileriyle verir.

    `unconfirmed`: yürürlüğü teyit edilmemiş belgeler; aranmaya devam eder ama kaynak kartında uyarı çıkar.
    """
    result = []
    for row in registry.searchable():
        parsed = registry.get_parsed(row["sha256"], row["parser_version"])
        chunks = chunk_document(row["id"], row["sha256"], row["title"], parsed.pages)
        if not chunks:
            raise IndexingError(f"{row['id']} numaralı belgeden hiç parça çıkmadı")
        ocr_pages = {page.number for page in parsed.pages if page.method == "ocr"}
        for chunk in chunks:
            payload = _payload(chunk, row, ocr_pages) | {"unconfirmed": row["id"] in unconfirmed}
            result.append((chunk, payload))
    return result


def _payload(chunk: Chunk, row, ocr_pages: set[int]) -> dict:
    payload = asdict(chunk)
    del payload["id"]
    return payload | {
        "title": row["title"],
        "document_type": row["type"],
        "pdf_url": row["pdf_url"],
        "publication_date": row["publication_date"],
        "revision_date": row["revision_date"],
        "senate_decision_no": row["senate_decision_no"],
        "ocr": any(page in ocr_pages for page in range(chunk.page_start, chunk.page_end + 1)),
    }


def build_index(
    settings: IndexSettings, registry: Registry, embedder: Embedder, client: QdrantClient
) -> IndexSummary:
    items = load_chunks(registry, read_unconfirmed(settings.reports_path))
    if not items:
        raise IndexingError("Aramaya açık belge yok. Önce çalıştırın: python -m ingestion")
    alias = settings.qdrant_alias
    collection = f"{alias}-{_fingerprint(items, embedder.model_id)}"
    rebuilt = not _is_complete(client, collection, len(items))
    if rebuilt:
        _write(client, collection, items, embedder)
        if not _is_complete(client, collection, len(items)):
            raise IndexingError("Yazılan parça sayısı beklenenle uyuşmuyor; eski indeks kullanımda kaldı")
    _activate(client, alias, collection)
    return IndexSummary(
        collection=collection,
        documents=len({chunk.document_id for chunk, _ in items}),
        chunks=len(items),
        kinds=dict(Counter(chunk.kind for chunk, _ in items)),
        rebuilt=rebuilt,
    )


def _fingerprint(items: list[tuple[Chunk, dict]], model_id: str) -> str:
    digest = hashlib.sha256(f"{SCHEMA_VERSION}/{CHUNKER_VERSION}/{model_id}".encode())
    for chunk, payload in items:
        digest.update(chunk.id.encode())
        digest.update(repr(sorted(payload.items())).encode())
    digest.update(f"{sparse.K1}/{sparse.B}/{sparse.STEM_LENGTH}/{sorted(sparse.STOPWORDS)}".encode())
    return digest.hexdigest()[:12]


def _is_complete(client: QdrantClient, collection: str, expected: int) -> bool:
    return client.collection_exists(collection) and client.count(collection, exact=True).count == expected


def _write(client, collection: str, items: list[tuple[Chunk, dict]], embedder: Embedder) -> None:
    texts = [chunk.search_text for chunk, _ in items]
    vectors = embedder.embed(texts)
    avg_length = sparse.average_length(texts)
    if client.collection_exists(collection):
        client.delete_collection(collection)
    client.create_collection(
        collection,
        vectors_config={"dense": models.VectorParams(size=len(vectors[0]), distance=models.Distance.COSINE)},
        sparse_vectors_config={"bm25": models.SparseVectorParams(modifier=models.Modifier.IDF)},
    )
    points = []
    for (chunk, payload), text, vector in zip(items, texts, vectors, strict=True):
        bm25 = sparse.document_vector(text, avg_length)
        bm25_vector = models.SparseVector(indices=bm25.indices, values=bm25.values)
        points.append(
            models.PointStruct(id=chunk.id, vector={"dense": vector, "bm25": bm25_vector}, payload=payload)
        )
    for start in range(0, len(points), UPLOAD_BATCH):
        client.upsert(collection, points[start : start + UPLOAD_BATCH], wait=True)


def _activate(client: QdrantClient, alias: str, collection: str) -> None:
    aliases = {item.alias_name: item.collection_name for item in client.get_aliases().aliases}
    if aliases.get(alias) != collection:
        operations = []
        if alias in aliases:
            operations.append(models.DeleteAliasOperation(delete_alias=models.DeleteAlias(alias_name=alias)))
        create = models.CreateAlias(collection_name=collection, alias_name=alias)
        operations.append(models.CreateAliasOperation(create_alias=create))
        client.update_collection_aliases(change_aliases_operations=operations)
    for item in client.get_collections().collections:
        if item.name.startswith(f"{alias}-") and item.name != collection:
            client.delete_collection(item.name)
