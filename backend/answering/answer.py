"""Soru → arama → dil modeli → denetim → kaynaklı yanıt.

Dil modeli alıntı yazmaz, yalnızca hüküm numarası seçer; kaynak kartındaki metin her zaman PDF'ten gelir.
Yanıttaki bir sayı seçilen hükümlerde geçmiyorsa yanıt verilmez. Bağlantıları da model değil bu modül üretir.
"""

import re
from dataclasses import dataclass, field, replace

from retrieval.search import Hit, Retriever

from .conflicts import Conflict
from .facts import unsupported_numbers
from .llm import ChatModel
from .pages import PageFinder
from .prompt import ANSWER_SCHEMA, ANSWER_SYSTEM, SELECT_SCHEMA, SELECT_SYSTEM, answer_message, select_message
from .provisions import Provision, split_into_provisions

REFUSAL = "Mevcut Fırat Üniversitesi mevzuatında bu konuya ilişkin bir hüküm bulunamadı."
CONFLICT_NOTE = (
    "Yürürlükteki iki belge bu konuda farklı hüküm içeriyor. Hangisinin uygulandığını ilgili birime sorun:"
)
MAX_PROVISIONS = 12
_PARAGRAPH_NUMBER = re.compile(r"^(\(\d+\)|[a-zçğıöşü]\))\s*")
_MARKER = re.compile(r"\s*\[(\d+(?:\s*,\s*\d+)*)\]")


@dataclass(frozen=True)
class Citation:
    number: int
    document_id: int
    title: str
    label: str
    heading: str
    page: int
    quote: str
    url: str
    publication_date: str
    ocr: bool  # metin taranmış sayfadan okundu; arayüz "PDF'ten doğrulayın" uyarısı gösterir


@dataclass(frozen=True)
class Answer:
    text: str
    citations: list[Citation] = field(default_factory=list)
    refused: bool = False
    # Ölçüm ve günlük için; kullanıcıya gösterilmez.
    reason: str = ""


class Assistant:
    def __init__(self, retriever: Retriever, model: ChatModel, conflicts: list[Conflict], pages: PageFinder):
        self._retriever = retriever
        self._pages = pages
        self._model = model
        self._conflicts = conflicts

    def ask(self, question: str) -> Answer:
        return self.answer_from(question, self._retriever.search(question))

    def answer_from(self, question: str, hits: list[Hit]) -> Answer:
        if not self._retriever.is_related(hits):
            return _refuse("ilgisiz")
        found = {hit.source for hit in hits}
        for conflict in self._conflicts:
            if conflict.is_asked_in(question) and any(side.source in found for side in conflict.sides):
                if passages := conflict.passages(self._retriever):
                    text, citations = self._present(conflict, passages, first_number=1)
                    return Answer(text, citations, reason="celiski")
        return self._generate(question, hits)

    def _generate(self, question: str, hits: list[Hit]) -> Answer:
        chosen = self._select(question, split_into_provisions(_group(hits)))
        if not chosen:
            return _refuse("hukum_secilmedi")
        texts = [
            "\n".join(dict.fromkeys(line for p in group for line in p.full_text.split("\n")))
            for group in chosen
        ]
        titles = [_title(group[0].hit) for group in chosen]
        message = answer_message(question, list(zip(titles, texts, strict=True)))
        reply = self._model.complete(ANSWER_SYSTEM, message, ANSWER_SCHEMA)
        body = str(reply.get("yanit", "")).strip()
        if reply.get("bilgi_kaynakta_var") is not True or not body:
            return _refuse("bilgi_yok")
        if unsupported_numbers(_MARKER.sub("", body), question, *titles, *texts):
            return _refuse("dayanaksiz_sayi")

        text, order = _renumber(body, allowed=list(range(1, len(chosen) + 1)))
        citations = [
            self._cite(new, chosen[old - 1][0].hit, texts[old - 1]) for new, old in enumerate(order, 1)
        ]
        return self._add_conflicts(text, citations)

    def _select(self, question: str, articles: list[list[Provision]]) -> list[list[Provision]]:
        """Modelin seçtiği hükümler, maddelerine göre gruplanmış ve önem sırasına dizilmiş olarak."""
        by_number = {p.number: (index, p) for index, article in enumerate(articles) for p in article}
        listing = [(_title(article[0].hit), [(p.number, p.text) for p in article]) for article in articles]
        reply = self._model.complete(SELECT_SYSTEM, select_message(question, listing), SELECT_SCHEMA)
        groups: dict[int, list[Provision]] = {}
        numbers = [n for n in reply.get("hukumler") or [] if n in by_number]
        for number in list(dict.fromkeys(numbers))[:MAX_PROVISIONS]:
            index, provision = by_number[number]
            groups.setdefault(index, []).append(provision)
        return [sorted(group, key=lambda p: p.number) for group in groups.values()]

    def _add_conflicts(self, text: str, citations: list[Citation]) -> Answer:
        """Yanıt, çelişen iki hükümden yalnızca birini söylüyorsa onu çıkarıp ikisini birlikte gösterir."""
        cited = {(citation.document_id, citation.label) for citation in citations}
        for conflict in self._conflicts:
            stated = [side for side in conflict.sides if side.source in cited and side.stated_in(text)]
            if not stated or not (passages := conflict.passages(self._retriever)):
                continue
            sentences = re.split(r"(?<=[.!?\]])\s+(?=[A-ZÇĞİÖŞÜ])", text)
            rest = " ".join(s for s in sentences if not any(side.stated_in(s) for side in stated))
            rest, order = _renumber(rest, []) if rest else ("", [])
            kept = [replace(citations[old - 1], number=new) for new, old in enumerate(order, 1)]
            notice, added = self._present(conflict, passages, first_number=len(kept) + 1)
            return Answer(f"{rest}\n\n{notice}".strip(), kept + added, reason="celiski")
        return Answer(text, citations)

    def _present(
        self, conflict: Conflict, passages: list[Hit], first_number: int
    ) -> tuple[str, list[Citation]]:
        lines, citations = [CONFLICT_NOTE], []
        for number, (side, hit) in enumerate(zip(conflict.sides, passages, strict=True), first_number):
            quote = _sentence_with(side, hit.payload["text"])
            lines.append(f"- {hit.payload['title']}, {hit.payload['label']}: “{quote}” [{number}]")
            citations.append(self._cite(number, hit, quote))
        return "\n".join(lines), citations

    def _cite(self, number: int, hit: Hit, quote: str) -> Citation:
        payload = hit.payload
        quote = _PARAGRAPH_NUMBER.sub("", quote)
        document_id, first, last = payload["document_id"], payload["page_start"], payload["page_end"]
        page = self._pages.find(document_id, quote, first, last)
        return Citation(
            number=number,
            document_id=document_id,
            title=payload["title"],
            label=payload["label"],
            heading=payload["heading"],
            page=page,
            quote=quote,
            url=f"{payload['pdf_url']}#page={page}",
            publication_date=payload["publication_date"],
            ocr=payload["ocr"],
        )


def _refuse(reason: str) -> Answer:
    return Answer(REFUSAL, refused=True, reason=reason)


def _group(hits: list[Hit]) -> list[list[Hit]]:
    """Aynı maddenin parçaları tek kaynak sayılır."""
    groups: dict[tuple, list[Hit]] = {}
    for hit in hits:
        key = hit.source if hit.payload["label"] else (hit.chunk_id,)
        groups.setdefault(key, []).append(hit)
    return [sorted(parts, key=lambda part: part.payload["ordinal"]) for parts in groups.values()]


def _title(hit: Hit) -> str:
    payload = hit.payload
    return " — ".join(filter(None, (payload["title"], payload["label"], payload["heading"])))


def _renumber(text: str, allowed: list[int]) -> tuple[str, list[int]]:
    """İşaretleri geçiş sırasına göre 1'den numaralar; `allowed` doluysa dışındakileri siler.

    Hiç geçerli işaret kalmazsa yanıtın dayandığı kaynakların hepsini metnin sonuna ekler.
    """
    order: list[int] = []

    def renumber(match: re.Match) -> str:
        kept = []
        for number in (int(n) for n in re.findall(r"\d+", match.group(1))):
            if allowed and number not in allowed:
                continue
            if number not in order:
                order.append(number)
            kept.append(f"[{order.index(number) + 1}]")
        return " " + "".join(kept) if kept else ""

    text = _MARKER.sub(renumber, text).strip()
    if not order and allowed:
        order = list(allowed)
        text += " " + "".join(f"[{number}]" for number in range(1, len(order) + 1))
    return text, order


def _sentence_with(side, text: str) -> str:
    paragraph = next(line for line in text.split("\n") if side.stated_in(line))
    sentences = re.split(r"(?<=[a-zçğıöşü]\.)\s+(?=[A-ZÇĞİÖŞÜ])", paragraph)
    sentence = next((s for s in sentences if side.stated_in(s)), paragraph)
    return _PARAGRAPH_NUMBER.sub("", sentence)
