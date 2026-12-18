import json
from datetime import date

import httpx
import pytest

from answering.answer import CONFLICT_NOTE, HIERARCHY_NOTE, REFUSAL, UNCERTAIN, Assistant
from answering.config import AnswerSettings
from answering.conflicts import Conflict, Side, load_conflicts
from answering.facts import canonical, unsupported_numbers
from answering.llm import (
    AnthropicModel,
    IncompleteReply,
    ModelError,
    OllamaModel,
    OpenAICompatibleModel,
    create_model,
)
from answering.prompt import ANSWER_SCHEMA as SCHEMA
from answering.prompt import ANSWER_SYSTEM as SYSTEM
from answering.prompt import SELECT_SCHEMA
from answering.provisions import MAX_LENGTH, split_into_provisions
from evaluation.answers import Outcome, summarize
from evaluation.dataset import Question
from retrieval.search import Hit


def hit(document_id, label, text, similarity=0.7, ordinal=0, **extra):
    payload = extra | {
        "document_id": document_id,
        "title": f"BELGE {document_id}",
        "label": label,
        "heading": "Başlık",
        "text": text,
        "ordinal": ordinal,
        "page_start": 2,
        "page_end": 3,
        "pdf_url": f"https://ornek.test/{document_id}.pdf",
        "publication_date": "2025-01-01",
        "ocr": False,
    }
    return Hit(f"{document_id}-{label}-{ordinal}", 1.0, similarity, None, payload)


ATTENDANCE = hit(140, "Madde 22", "(1) Öğrenci teorik derslerin en az %70’ine devam etmek zorundadır.")
MONTH = hit(
    140,
    "Madde 9",
    "(1) Muafiyet talebi en geç bir ay içinde yapılır. Başka cümle.",
    document_type="Yönetmelik",
)
WEEKS = hit(
    90, "Madde 5", "(1) Muafiyet için en geç 2 hafta içinde dilekçe verilir.", document_type="Yönerge"
)
CONFLICT = Conflict(
    "Muafiyet süresi",
    (Side(140, "Madde 9", "bir ay"), Side(90, "Madde 5", "2 hafta")),
    (("muaf",), ("ne zaman", "kaç gün")),
    ("itiraz",),
)


class FakeRetriever:
    def __init__(self, *hits):
        self.hits = list(hits)

    def is_related(self, hits):
        return any(h.similarity >= 0.5 for h in hits)

    def article(self, document_id, label):
        return [h for h in self.hits if h.source == (document_id, label)]


class FakePages:
    def find(self, document_id, quote, first, last):
        return last


class FakeModel:
    """İlk çağrıda hüküm seçer, ikincisinde yanıt verir."""

    name = "sahte"

    def __init__(self, selected=(), answer="", found=True):
        self.selection = {"hukumler": list(selected)}
        self.reply = {"gerekce": "", "bilgi_kaynakta_var": found, "yanit": answer}
        self.messages = []

    def complete(self, system, user, schema):
        self.messages.append(user)
        return self.selection if schema is SELECT_SCHEMA else self.reply


def ask(model, hits, question="Devam zorunluluğu nedir?", conflicts=(CONFLICT,), passages=None):
    retriever = FakeRetriever(*(passages or (ATTENDANCE, MONTH, WEEKS)))
    assistant = Assistant(retriever, model, list(conflicts), FakePages(), today=lambda: date(2026, 12, 18))
    return assistant.answer_from(question, hits)


def test_answer_links_to_the_page_of_the_quote():
    answer = ask(FakeModel([2], "En az %70 devam gerekir [1]."), [WEEKS, ATTENDANCE])
    assert answer.text == "En az %70 devam gerekir [1]." and not answer.refused
    (citation,) = answer.citations
    assert (citation.number, citation.document_id, citation.label) == (1, 140, "Madde 22")
    assert citation.quote == "Öğrenci teorik derslerin en az %70’ine devam etmek zorundadır."
    assert citation.url == "https://ornek.test/140.pdf#page=3"


def test_quote_is_the_selected_provision_not_model_text():
    # Seçim sırası kaynak sırasıdır: [1] Madde 22, [2] Madde 5. Yanıttaki işaretler geçiş sırasına dizilir.
    model = FakeModel([3, 1], "Muafiyet 2 hafta içinde [2]. Devam %70 [1].")
    answer = ask(model, [WEEKS, MONTH, ATTENDANCE], "Devam ve dilekçe?", conflicts=())
    assert answer.text == "Muafiyet 2 hafta içinde [1]. Devam %70 [2]."
    assert [c.label for c in answer.citations] == ["Madde 5", "Madde 22"]
    assert "[1] (1) Muafiyet için" in model.messages[0] and "[3] (1) Öğrenci" in model.messages[0]


@pytest.mark.parametrize(
    "body, expected",
    [("En az %70 [1][9].", "En az %70 [1]."), ("En az %70.", "En az %70. [1]")],
)
def test_wrong_or_missing_source_numbers_are_corrected(body, expected):
    answer = ask(FakeModel([1], body), [ATTENDANCE])
    assert answer.text == expected and answer.citations[0].document_id == 140


@pytest.mark.parametrize(
    "model, reason, text",
    [
        (FakeModel([]), "hukum_secilmedi", REFUSAL),
        (FakeModel([42], "En az %70 [1]."), "hukum_secilmedi", REFUSAL),
        # İlgili hüküm bulundu ama yanıt denetimden geçmedi: "hüküm yok" demek yanlış olurdu.
        (FakeModel([1], "En az %70 [1].", found=False), "bilgi_yok", UNCERTAIN),
        (FakeModel([1], ""), "bilgi_yok", UNCERTAIN),
        (FakeModel([1], "En az %75 [1]."), "dayanaksiz_sayi", UNCERTAIN),
    ],
)
def test_unsupported_answers_are_refused_with_the_right_message(model, reason, text):
    answer = ask(model, [ATTENDANCE])
    assert answer.text == text and answer.refused and not answer.citations
    assert answer.reason == reason


def test_numbers_in_the_question_are_not_evidence():
    answer = ask(FakeModel([1], "Evet, %75 devam yeterlidir [1]."), [ATTENDANCE], "Devam %75 yeterli mi?")
    assert answer.refused and answer.reason == "dayanaksiz_sayi"


TRANSITION = hit(261, "Madde 14", "(1) Asgari puanların 2026 yılında %50'si, 2027 yılında %75'i aranır.")


def test_date_is_given_only_for_time_dependent_provisions():
    model = FakeModel([1], "En az %70 [1].")
    ask(model, [ATTENDANCE])
    assert "BUGÜNÜN TARİHİ" not in model.messages[-1]
    model = FakeModel([1], "Bugün (18.12.2026) puanların %50'si aranır [1].")
    answer = ask(model, [TRANSITION])
    assert "BUGÜNÜN TARİHİ: 18.12.2026" in model.messages[-1]
    assert not answer.refused  # modele verilen tarih yanıtta dayanaksız sayı sayılmaz


def test_unrequested_date_in_the_answer_is_still_unsupported():
    answer = ask(FakeModel([1], "18.12.2026 itibarıyla en az %70 [1]."), [ATTENDANCE])
    assert answer.refused and answer.reason == "dayanaksiz_sayi"


def test_unconfirmed_document_is_flagged_on_its_citation():
    doubtful = hit(189, "Madde 7", "(1) Öğrenci derslerin %80’ine devam eder.", unconfirmed=True)
    answer = ask(FakeModel([1], "En az %80 [1]."), [doubtful])
    assert (
        answer.citations[0].unconfirmed
        and not ask(FakeModel([1], "%70 [1]."), [ATTENDANCE]).citations[0].unconfirmed
    )


def test_unrelated_question_never_reaches_the_model():
    model = FakeModel()
    weak = hit(140, "Madde 22", "metin", similarity=0.3)
    answer = ask(model, [weak])
    assert answer.refused and answer.reason == "ilgisiz" and not model.messages


def test_parts_of_one_article_are_one_source():
    model = FakeModel([2, 1], "Yanıt [1].")
    second, first = hit(1, "Madde 3", "ikinci", ordinal=2), hit(1, "Madde 3", "birinci", ordinal=1)
    ask(model, [second, ATTENDANCE, first], conflicts=())
    assert "[1] birinci\n[2] ikinci\n\n## BELGE 140" in model.messages[0]
    assert "[1] BELGE 1 — Madde 3 — Başlık\nbirinci\nikinci\n\nSORU" in model.messages[1]


def test_items_keep_their_introduction_and_long_paragraphs_are_split():
    items = hit(5, "Madde 7", "(1) Şu şartlar aranır:\na) Birinci şart.\nb) İkinci şart.\n(2) Diğer.")
    long = hit(5, "Madde 8", " ".join(["Bu cümle yeterince uzun bir örnek cümledir."] * 40))
    first, second = split_into_provisions([[items], [long]])
    assert [p.number for p in first] == [1, 2, 3, 4]
    assert first[1].full_text == "(1) Şu şartlar aranır:\na) Birinci şart." and first[3].intro == ""
    assert len(second) > 1 and all(len(p.text) <= MAX_LENGTH for p in second)


def test_conflicting_provisions_are_both_shown_without_asking_the_model():
    model = FakeModel()
    answer = ask(model, [MONTH], "Muafiyet için ne zaman başvurmalıyım?")
    assert answer.text.startswith(CONFLICT_NOTE) and not model.messages
    assert "bir ay" in answer.text and "2 hafta" in answer.text and "Başka cümle" not in answer.text
    assert [(c.number, c.document_id) for c in answer.citations] == [(1, 140), (2, 90)]
    # Belge türü ve üst norm belirtilir.
    assert "BELGE 140 (Yönetmelik)" in answer.text and "BELGE 90 (Yönerge)" in answer.text
    assert answer.text.endswith(HIERARCHY_NOTE)


def test_conflict_value_split_across_lines_is_still_quoted():
    split = hit(140, "Madde 9", "(1) Muafiyet talebi en geç bir\nay içinde yapılır. Başka cümle.")
    answer = ask(FakeModel(), [split], "Muafiyet için ne zaman başvurmalıyım?", passages=(split, WEEKS))
    assert "“Muafiyet talebi en geç bir ay içinde yapılır.”" in answer.text


def test_model_cannot_pick_one_side_of_a_conflict():
    model = FakeModel([1, 2], "Derse devam edilir [2]. Başvuru 1 ay içinde yapılır [1].")
    answer = ask(model, [MONTH, ATTENDANCE], "Derslerimi saydırabilir miyim?")
    assert answer.text.startswith("Derse devam edilir [1].") and "1 ay içinde" not in answer.text
    assert [(c.number, c.document_id) for c in answer.citations] == [(1, 140), (2, 140), (3, 90)]


def test_conflict_is_ignored_for_other_questions_or_when_resolved():
    assert not CONFLICT.is_asked_in("Muafiyet sonucuna itiraz kaç gün?")
    assert not CONFLICT.is_asked_in("Yemek bursu ne zaman yatar?")
    assert CONFLICT.passages(FakeRetriever(MONTH, hit(90, "Madde 5", "en geç bir ay içinde"))) is None


def test_conflict_file_is_valid():
    conflicts = load_conflicts(AnswerSettings(_env_file=None).conflicts_file)
    asked = [c.topic for c in conflicts if c.is_asked_in("Muafiyet başvurusunu ne zamana kadar yapmalıyım?")]
    assert asked == ["Muafiyet başvurusunun süresi"]
    assert all(len(c.sides) >= 2 for c in conflicts)


def test_numbers_are_compared_regardless_of_spelling():
    assert canonical("On beş (15) GÜN, yirmi dört saat, onbeş") == "15 gün, 24 saat, 15"
    assert canonical("5 (beş) iş günü") == "5 iş günü"
    assert canonical("onur, kırklareli, beşinci") == "onur, kırklareli, beşinci"
    assert unsupported_numbers("Süre 15 gün, oran 2,20", "on beş gün", "2.20") == set()
    assert unsupported_numbers("Süre 20 gün", "on beş gün") == {"20"}


def settings(**values):
    return AnswerSettings(_env_file=None, **values)


def test_ollama_request_and_truncated_reply():
    replies = [
        {"message": {"content": '{"bilgi_kaynakta_var": false}'}, "done_reason": "stop"},
        {"message": {"content": '{"bilgi_kaynakta_v'}, "done_reason": "length"},
    ]
    seen = []

    def handle(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=replies[len(seen) - 1])

    model = OllamaModel(settings(), httpx.MockTransport(handle))
    assert model.complete(SYSTEM, "soru", SCHEMA) == {"bilgi_kaynakta_var": False}
    assert seen[0]["format"] == SCHEMA and seen[0]["options"]["temperature"] == 0
    with pytest.raises(ModelError, match="tamamlayamadı"):
        model.complete(SYSTEM, "soru", SCHEMA)


@pytest.mark.parametrize("provider, host", [("gemini", "googleapis.com"), ("groq", "api.groq.com")])
def test_openai_compatible_providers(provider, host):
    def handle(request):
        assert (
            request.url.host.endswith(host)
            and request.url.path.endswith("/openai/chat/completions")
            or (request.url.path.endswith("/openai/v1/chat/completions"))
        )
        assert request.headers["authorization"] == "Bearer anahtar"
        body = json.loads(request.content)
        assert body["model"] == "m" and body["response_format"]["json_schema"]["schema"] == SCHEMA
        reply = {"message": {"content": '{"bilgi_kaynakta_var": true}'}, "finish_reason": "stop"}
        return httpx.Response(200, json={"choices": [reply]})

    chosen = settings(llm_provider=provider, llm_model="m", llm_api_key="anahtar")
    model = OpenAICompatibleModel(chosen, httpx.MockTransport(handle))
    assert model.complete(SYSTEM, "soru", SCHEMA) == {"bilgi_kaynakta_var": True}


def test_claude_request():
    httpx2 = pytest.importorskip("httpx2")

    def handle(request):
        body = json.loads(request.content)
        assert body["model"] == "claude-sonnet-5-5" and body["fallbacks"] == "default"
        assert body["output_config"]["format"]["schema"] == SCHEMA and "temperature" not in body
        reply = {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": body["model"],
            "content": [{"type": "text", "text": '{"bilgi_kaynakta_var": false}'}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
        return httpx2.Response(200, json=reply)

    chosen = settings(llm_provider="anthropic", llm_model="claude-sonnet-5-5", llm_api_key="anahtar")
    model = AnthropicModel(chosen, httpx2.Client(transport=httpx2.MockTransport(handle)))
    assert model.complete(SYSTEM, "soru", SCHEMA) == {"bilgi_kaynakta_var": False}


def test_missing_settings_are_explained():
    with pytest.raises(ModelError, match="LLM_API_KEY"):
        create_model(settings(llm_provider="groq"))
    with pytest.raises(ModelError, match="LLM_BASE_URL"):
        create_model(settings(llm_provider="openai"))


def test_summary_counts():
    inside, outside = Question("a", ((140, "Madde 22"),), "", "dev"), Question("b", (), "", "dev")
    good = ask(FakeModel([1], "En az %70 [1]."), [ATTENDANCE])
    refusal = ask(FakeModel([]), [ATTENDANCE])
    outcomes = [
        Outcome(inside, good, True),
        Outcome(inside, refusal, False),
        Outcome(outside, refusal, False),
    ]
    assert list(summarize(outcomes).values()) == [(1, 1), (1, 2), (0, 1), (1, 1)]


def test_claude_reply_cut_at_the_token_limit_is_reported_as_incomplete():
    httpx2 = pytest.importorskip("httpx2")

    def handle(request):
        body = json.loads(request.content)
        assert body["max_tokens"] >= 8000  # düşünme belirteçleri de bu sınıra sayılır
        reply = {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": body["model"],
            "content": [{"type": "text", "text": '{"bilgi_kay'}],
            "stop_reason": "max_tokens",
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
        return httpx2.Response(200, json=reply)

    chosen = settings(llm_provider="anthropic", llm_model="claude-sonnet-5-5", llm_api_key="anahtar")
    model = AnthropicModel(chosen, httpx2.Client(transport=httpx2.MockTransport(handle)))
    with pytest.raises(IncompleteReply):
        model.complete(SYSTEM, "soru", SCHEMA)


def test_table_rows_stay_with_the_paragraph_that_introduces_them():
    article = hit(
        261,
        "Madde 14",
        "(1) Asgari puanlar aşağıdaki tabloda verilen oranlarda karşılanır.\n"
        "Tarih 01.06.2026- 01.01.2027- 01.01.2028\nPuan oranları %50 %75 %100\n(2) Başka fıkra.",
    )
    provisions = split_into_provisions([[article]])[0]
    assert [p.number for p in provisions] == [1, 2]
    assert provisions[0].text.endswith("%50 %75 %100") and provisions[1].text == "(2) Başka fıkra."
