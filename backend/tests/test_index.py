import httpx
import pytest
from qdrant_client import QdrantClient, models

from indexing.config import IndexSettings
from indexing.embed import CachedEmbedder, EmbeddingError, OllamaEmbedder
from indexing.index import IndexingError, build_index
from indexing.sparse import analyze, query_vector
from ingestion.models import DocumentHeader, ParsedDocument, ParsedPage
from ingestion.store import Registry


class FakeEmbedder:
    model_id = "fake@1"

    def __init__(self):
        self.texts = []

    def embed(self, texts):
        self.texts += texts
        return [[len(text) % 7 + 1.0, len(text) % 5 + 1.0, 1.0] for text in texts]


ARTICLES = {
    1: "Amaç\nMADDE 1- (1) Yaz okulunda en fazla 15 AKTS ders alınabilir.\nKapsam\n"
    "MADDE 2- (1) Bütün öğrencileri kapsar.\nYürütme\nMADDE 3- (1) Rektör yürütür.",
    2: "Amaç\nMADDE 1- (1) Yemek bursu verilir.\nKapsam\nMADDE 2- (1) Kısmi zamanlı çalışanlar.\n"
    "Yürütme\nMADDE 3- (1) Rektör yürütür.",
}


@pytest.fixture
def index_settings(tmp_path):
    return IndexSettings(_env_file=None, data_dir=tmp_path / "data")


@pytest.fixture
def registry(index_settings):
    store = Registry(index_settings.db_path)
    publish(store, ARTICLES)
    yield store
    store.close()


def publish(store, articles, superseded=()):
    rows = []
    for doc_id, text in articles.items():
        parsed = ParsedDocument([ParsedPage(1, text, "text")], DocumentHeader())
        store.save_parsed(f"sha{doc_id}", 3, parsed)
        rows.append(
            {
                "id": doc_id, "title": f"YÖNERGE {doc_id}", "type": "Yönerge", "categories": "[]",
                "publication_date": "2025-01-01", "revision_date": None, "senate_decision_no": None,
                "revision_no": None, "pdf_url": f"https://ornek/{doc_id}.pdf", "page_count": 1,
                "ocr_pages": 0, "sha256": f"sha{doc_id}", "parser_version": 3, "listed": 1,
                "superseded_by": 1 if doc_id in superseded else None, "superseded_reason": None,
                "last_seen_at": "2026-12-17",
            }
        )  # fmt: skip
    store.publish(rows, set(articles))


@pytest.fixture
def qdrant():
    client = QdrantClient(":memory:")
    yield client
    client.close()


def search(client, text):
    vector = query_vector(text)
    query = models.SparseVector(indices=vector.indices, values=vector.values)
    return [p.payload for p in client.query_points("mevzuat", query=query, using="bm25", limit=3).points]


def test_index_answers_keyword_search_with_source_details(index_settings, registry, qdrant):
    summary = build_index(index_settings, registry, FakeEmbedder(), qdrant)
    assert (summary.documents, summary.chunks, summary.rebuilt) == (2, 6, True)
    best = search(qdrant, "yaz okulunda kaç AKTS alabilirim")[0]
    assert (best["document_id"], best["label"], best["page_start"]) == (1, "Madde 1", 1)
    assert best["pdf_url"] == "https://ornek/1.pdf"


def test_unchanged_index_is_not_rebuilt(index_settings, registry, qdrant):
    build_index(index_settings, registry, FakeEmbedder(), qdrant)
    embedder = FakeEmbedder()
    assert not build_index(index_settings, registry, embedder, qdrant).rebuilt
    assert embedder.texts == []


def test_removed_document_leaves_the_index(index_settings, registry, qdrant):
    build_index(index_settings, registry, FakeEmbedder(), qdrant)
    publish(registry, ARTICLES, superseded={2})
    build_index(index_settings, registry, FakeEmbedder(), qdrant)
    assert {hit["document_id"] for hit in search(qdrant, "yemek bursu Rektör")} == {1}
    assert len(qdrant.get_collections().collections) == 1


def test_failed_build_keeps_the_old_index(index_settings, registry, qdrant):
    build_index(index_settings, registry, FakeEmbedder(), qdrant)
    publish(registry, ARTICLES, superseded={2})

    class Broken(FakeEmbedder):
        def embed(self, texts):
            raise EmbeddingError("kapalı")

    with pytest.raises(EmbeddingError):
        build_index(index_settings, registry, Broken(), qdrant)
    assert search(qdrant, "yemek bursu")[0]["document_id"] == 2


def test_empty_registry_is_an_error(index_settings, qdrant, tmp_path):
    empty = Registry(tmp_path / "bos.sqlite3")
    with pytest.raises(IndexingError):
        build_index(index_settings, empty, FakeEmbedder(), qdrant)
    empty.close()


def test_cache_embeds_each_text_once(tmp_path):
    inner = FakeEmbedder()
    cached = CachedEmbedder(inner, tmp_path / "v.sqlite3", batch_size=2)
    first = cached.embed(["a", "bb", "a", "ccc"])
    assert cached.embed(["ccc", "a"]) == [first[3], first[0]]
    assert inner.texts == ["a", "bb", "ccc"]
    cached.close()


def test_missing_ollama_model_is_explained():
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"models": []}))
    with pytest.raises(EmbeddingError, match="ollama pull bge-m3"):
        OllamaEmbedder("http://ollama", "bge-m3", 1, transport)


@pytest.mark.parametrize(
    ("query", "text"),
    [
        ("ogrenci isleri", "ÖĞRENCİ İŞLERİ"),
        ("öğrencilerin", "öğrencisi"),
        ("AKTS’nin", "AKTS"),
        ("Üniversite'nin", "üniversitesi"),
        ("ISPARTA", "ısparta"),
    ],
)
def test_turkish_variants_share_terms(query, text):
    assert analyze(query) == analyze(text)


def test_numbers_stay_whole_and_stopwords_drop():
    assert analyze("2547 sayılı Kanun ve 2022-2023/17.8") == ["2547", "sayil", "kanun", "2022", "2023/17.8"]
