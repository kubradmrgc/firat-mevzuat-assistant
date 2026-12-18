import json
import threading

from fastapi.testclient import TestClient

from answering.answer import Answer, Citation
from api.app import AnswerCache, RateLimiter, create_app, mask_personal_data
from api.config import ApiSettings

CITATION = Citation(
    number=1,
    document_id=140,
    title="YÖNETMELİK",
    label="Madde 22",
    heading="Devam",
    page=6,
    quote="Öğrenci teorik derslerin en az %70’ine devam etmek zorundadır.",
    url="https://ornek.test/140.pdf#page=6",
    publication_date="2025-01-01",
    ocr=False,
)


class FakeEngine:
    documents = 137
    model_name = "sahte/model"

    def __init__(self, fail=False):
        self.fail = fail
        self.questions = []
        self.threads = set()

    def search(self, question):
        self.threads.add(threading.get_ident())
        self.questions.append(question)
        return []

    def answer_from(self, question, hits):
        self.threads.add(threading.get_ident())
        if self.fail:
            raise RuntimeError("model kapalı")
        return Answer("En az %70 devam gerekir [1].", [CITATION], reason="gizli")

    def close(self):
        pass


def client(engine, dependencies=None, **values):
    settings = ApiSettings(_env_file=None, **values)
    status = dependencies or {"ollama": True, "qdrant": True}
    return TestClient(create_app(settings, lambda: engine, probe=lambda _: status))


def events(response):
    result = []
    for block in response.text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.split("\n") if not line.startswith(":"))
        result.append((fields.get("event"), json.loads(fields["data"])))
    return result


def test_answer_is_streamed_after_progress_events():
    engine = FakeEngine()
    with client(engine) as api:
        response = api.post("/api/ask", json={"question": "  Devam   zorunluluğu nedir? "})
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/event-stream")
    (s1, d1), (s2, d2), (kind, answer) = events(response)
    assert (s1, d1, s2, d2) == ("status", {"stage": "searching"}, "status", {"stage": "writing"})
    assert kind == "answer" and answer["text"] == "En az %70 devam gerekir [1]." and not answer["refused"]
    assert answer["citations"][0]["url"].endswith("#page=6") and "reason" not in answer
    assert answer["conflict"] is False
    assert engine.questions == ["Devam zorunluluğu nedir?"]
    assert len(engine.threads) == 1  # SQLite bağlantıları tek iş parçacığında kalır


def test_same_question_is_answered_from_cache():
    engine = FakeEngine()
    with client(engine) as api:
        api.post("/api/ask", json={"question": "Devam zorunluluğu nedir?"})
        response = api.post("/api/ask", json={"question": "devam zorunluluğu nedir"})
    assert [kind for kind, _ in events(response)] == ["answer"] and len(engine.questions) == 1


def test_errors_are_reported_and_not_cached():
    engine = FakeEngine(fail=True)
    with client(engine) as api:
        first = events(api.post("/api/ask", json={"question": "Devam zorunluluğu nedir?"}))
        api.post("/api/ask", json={"question": "Devam zorunluluğu nedir?"})
    assert first[-1][0] == "error" and "yeniden deneyin" in first[-1][1]["message"]
    assert len(engine.questions) == 2


def test_invalid_and_too_frequent_questions_are_rejected_before_streaming():
    with client(FakeEngine(), rate_limit_per_minute=2, max_question_length=20) as api:
        assert api.post("/api/ask", json={"question": " a "}).status_code == 422
        assert api.post("/api/ask", json={"question": "x" * 21}).status_code == 422
        assert api.post("/api/ask", json={}).status_code == 422
        assert api.post("/api/ask", json={"question": "Soru bir"}).status_code == 200
        assert api.post("/api/ask", json={"question": "Soru iki"}).status_code == 200
        response = api.post("/api/ask", json={"question": "Soru üç"})
    assert response.status_code == 429 and "bir dakika" in response.json()["detail"]


def test_health_and_cors():
    with client(FakeEngine(), allowed_origins=["https://mevzuat.firat.edu.tr"]) as api:
        health = api.get("/api/health")
        assert health.status_code == 200 and health.json()["status"] == "ok"
        assert health.json()["documents"] == 137 and health.json()["model"] == "sahte/model"
        allowed = api.options(
            "/api/ask",
            headers={"Origin": "https://mevzuat.firat.edu.tr", "Access-Control-Request-Method": "POST"},
        )
        other = api.options(
            "/api/ask", headers={"Origin": "https://baska.test", "Access-Control-Request-Method": "POST"}
        )
    assert allowed.headers["access-control-allow-origin"] == "https://mevzuat.firat.edu.tr"
    assert "access-control-allow-origin" not in other.headers


def test_rate_limit_window_moves():
    now = [0.0]
    limiter = RateLimiter(2, clock=lambda: now[0])
    assert limiter.allow("a") and limiter.allow("a") and not limiter.allow("a") and limiter.allow("b")
    now[0] = 60.0
    assert limiter.allow("a")


def test_cache_ignores_spelling_differences_and_evicts_oldest():
    cache = AnswerCache(2)
    assert AnswerCache.key("Devam  ZORUNLULUĞU nedir?") == AnswerCache.key("devam zorunluluğu nedir")
    assert AnswerCache.key("Yüzde on beş mi?") == AnswerCache.key("yüzde 15 mi")
    for question in ("bir soru", "iki soru", "üç soru"):
        cache.put(question, Answer(question))
    assert cache.get("bir soru") is None and cache.get("üç soru").text == "üç soru"


def test_health_fails_when_a_dependency_is_down():
    with client(FakeEngine(), dependencies={"ollama": False, "qdrant": True}) as api:
        response = api.get("/api/health")
    assert response.status_code == 503 and response.json()["dependencies"]["ollama"] is False


def test_full_queue_rejects_new_questions_before_streaming():
    with client(FakeEngine(), max_waiting=0) as api:
        response = api.post("/api/ask", json={"question": "Devam zorunluluğu nedir?"})
    assert response.status_code == 503 and "yoğun" in response.json()["detail"]


def test_personal_data_never_reaches_the_engine():
    assert mask_personal_data("TC 12345678901, tel 0532 123 45 67, a.b@ornek.edu.tr") == (
        "TC [kimlik no], tel [telefon], [e-posta]"
    )
    assert (
        mask_personal_data("2547 sayılı Kanun, 15 gün, 2025-2026") == "2547 sayılı Kanun, 15 gün, 2025-2026"
    )
    engine = FakeEngine()
    with client(engine) as api:
        api.post("/api/ask", json={"question": "12345678901 numaralı öğrenci kaydı nasıl dondurur?"})
    assert engine.questions == ["[kimlik no] numaralı öğrenci kaydı nasıl dondurur?"]
