import pytest
from qdrant_client import QdrantClient, models

from evaluation.dataset import Question, check_answer_key, load_questions
from evaluation.metrics import Result, gate_rates, recall_at
from indexing import sparse
from retrieval.config import SearchSettings
from retrieval.search import Hit, Retriever

SETTINGS = SearchSettings(_env_file=None)

DOCS = [
    (1, "Madde 5", "Yaz okulunda on beş AKTS ders alınabilir", [1.0, 0.0]),
    (2, "Madde 8", "Danışman değişikliği yazılı başvuruyla yapılır", [0.0, 1.0]),
    (3, "Madde 9", "Yemek bursu komisyon kararıyla verilir", [0.6, 0.8]),
]


class FakeEmbedder:
    model_id = "fake"

    def embed(self, texts):
        return [[0.0, 1.0] for _ in texts]


@pytest.fixture
def client():
    db = QdrantClient(":memory:")
    db.create_collection(
        "mevzuat",
        vectors_config={"dense": models.VectorParams(size=2, distance=models.Distance.COSINE)},
        sparse_vectors_config={"bm25": models.SparseVectorParams(modifier=models.Modifier.IDF)},
    )
    for number, label, text, dense in DOCS:
        bm25 = sparse.document_vector(text, 5)
        vector = {"dense": dense, "bm25": models.SparseVector(indices=bm25.indices, values=bm25.values)}
        payload = {"document_id": number, "label": label, "text": text}
        db.upsert("mevzuat", [models.PointStruct(id=number, vector=vector, payload=payload)])
    yield db
    db.close()


def test_result_found_by_both_searches_comes_first(client):
    hits = Retriever(client, FakeEmbedder(), SETTINGS).search("danışman değişikliği")
    assert hits[0].source == (2, "Madde 8")
    assert hits[0].similarity == pytest.approx(1.0) and hits[0].bm25 > 0


def test_meaning_finds_what_words_miss(client):
    hits = Retriever(client, FakeEmbedder(), SETTINGS).search("hocamı bırakmak istiyorum")
    assert hits[0].source == (2, "Madde 8") and hits[0].bm25 is None


def test_keyword_only_mode_and_empty_question(client):
    retriever = Retriever(client, None, SETTINGS)
    assert [hit.source for hit in retriever.search("yemek bursu")] == [(3, "Madde 9")]
    assert retriever.search("   ") == [] and retriever.search("ne ve mi?") == []


def test_one_long_article_cannot_fill_the_results(client):
    for number in range(10, 16):
        vector = {"dense": [0.0, 1.0], "bm25": models.SparseVector(indices=[1], values=[1.0])}
        payload = {"document_id": 7, "label": "Madde 12", "text": "uzun madde"}
        client.upsert("mevzuat", [models.PointStruct(id=number, vector=vector, payload=payload)])
    hits = Retriever(client, FakeEmbedder(), SETTINGS).search("hocam")
    assert [h.source for h in hits].count((7, "Madde 12")) == 2
    assert (3, "Madde 9") in [h.source for h in hits]


def test_unrelated_question_is_detected(client):
    retriever = Retriever(client, FakeEmbedder(), SETTINGS)
    assert retriever.is_related([hit(1, "Madde 1", 0.50)])
    assert not retriever.is_related([hit(1, "Madde 1", 0.49), hit(1, "Madde 2", None)])
    assert not retriever.is_related([])


def hit(document_id, label, similarity=0.5):
    return Hit("x", 1.0, similarity, None, {"document_id": document_id, "label": label})


def test_metrics():
    question = Question("s", ((1, "Madde 5"), (2, "*")), "", "dev")
    outside = Question("s", (), "", "dev")
    results = [
        Result(question, [hit(9, "Madde 1"), hit(2, "Madde 77", 0.9)]),
        Result(question, [hit(1, "Madde 6", 0.3)]),
        Result(outside, [hit(1, "Madde 5", 0.4)]),
    ]
    assert [r.rank for r in results] == [2, None, None]
    assert (recall_at(results, 1), recall_at(results, 2)) == (0.0, 0.5)
    assert gate_rates(results, 0.45) == (0.5, 1.0)


def test_question_file_is_well_formed():
    questions = load_questions()
    assert len(questions) >= 140 and len({q.text for q in questions}) == len(questions)
    assert sum(not q.expected for q in questions) >= 30


def test_answer_key_reports_changed_regulations():
    question = Question("Kaç gün?", ((1, "Madde 5"),), "on beş gün", "dev")
    chunk = type("C", (), {"document_id": 1, "label": "Madde 5", "text": "Süre yirmi\ngündür."})
    assert "ifadesi bulunamadı" in check_answer_key([question], [chunk])[0]
    assert "bulunamadı" in check_answer_key([question], [])[0]
